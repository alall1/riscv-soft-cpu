#!/usr/bin/env python3
"""Build iCEBreaker v1.1b bitstreams of rtl/board/icebreaker_top.sv.

    .venv/bin/python syn/board.py pipelined-fwd                       # 12 MHz
    .venv/bin/python syn/board.py single-cycle --mhz 12 18 24 30      # one bitstream per clock
    .venv/bin/python syn/board.py --all --mhz 12 24 36 48
    openFPGALoader -b ice40_generic syn/out/board/pipelined-fwd/suite-12.000MHz/icebreaker.bin

Each bitstream runs one core through a table of N_CASES test cases in a loop
and checks every run against the reference model (cycle count and a signature
of all stores). A case is one of SLOTS programs (four data-driven kernels from
tests/asm/board_*.s and four random hazard-dense programs from tb/progen.py)
on a data RAM filled with fresh pseudo-random words; see the header of
rtl/board/icebreaker_top.sv for how it runs and what it reports. Clocks other
than 12 MHz come from the iCE40 PLL (12 MHz * (DIVF+1) / 2^DIVQ, 16 to 275
MHz), so the frequency you get is the nearest the PLL can make; the build
prints it and names the output after it.

A bitstream is built whether or not it meets timing at its clock: the point of
a sweep is to find where the hardware starts failing, and the static Fmax is
printed next to it. Beyond the static Fmax the design is out of spec; it may
still pass on your board at room temperature.

Outputs (git-ignored): syn/out/board/<design>/suite-<MHz>MHz/ (placer seed 1)
or suite-s<seed>-<MHz>MHz/ (--seed N, N > 1)
    icebreaker.bin  bitstream     manifest.json  case table summary, PLL, Fmax
    programs.mem, expected.mem    the ROM images (programs; cycles+signature per case)
    netlist.json, nextpnr-1.log, report-1.json, yosys.log
"""

from __future__ import annotations

import argparse
import functools
import json
import random
import subprocess
import sys
from pathlib import Path

SYN = Path(__file__).resolve().parent
sys.path.insert(0, str(SYN))
sys.path.insert(0, str(SYN.parent / "tb"))
import pnr  # noqa: E402
import synth  # noqa: E402
from models import EBREAK, Retired, RV32ISim, expected_cycles, load_hex  # noqa: E402
from progen import random_program  # noqa: E402
from rvasm import encode  # noqa: E402

REPO = synth.REPO
BOARD_RTL = REPO / "rtl" / "board"
OSC_MHZ = 12.0


# ---------------------------------------------------------------------------
# The test suite: programs, per-run data, expected results
# ---------------------------------------------------------------------------
# The board top rotates through SLOTS programs and refills the whole data RAM
# with fresh pseudo-random words before every run. Case k (0 <= k < N_CASES)
# runs program k % SLOTS on data words 64k .. 64k+63 of the xorshift32 stream
# that starts at LFSR_SEED; after case N_CASES-1 the board starts over at case
# 0 and the seed. The expected cycle count and store signature of every case
# are computed here from the reference model and stored in a ROM on the board.
SLOTS = 8                       # programs, 64 words each (power of two)
SLOT_WORDS = 64
DMEM_WORDS = 64
N_CASES = 1024                  # ROM entries: 1024 x 48 bits = 12 iCE40 block RAMs
LFSR_SEED = 0x2545_F491
KERNELS = ("board_mac", "board_filter", "board_sort", "board_bytes")   # tests/asm
PROGEN_SEEDS = (1003, 1007, 1018, 1038)   # picked for data-dependent stores and paths
RUN_OVERHEAD = DMEM_WORDS + 1 + 16  # clocks per run besides the program: data load, ending edge, gap


def rotl1(x: int) -> int:
    return ((x << 1) | (x >> 31)) & 0xFFFF_FFFF


def xorshift32(x: int) -> int:
    """The data generator in icebreaker_top.sv (Marsaglia xorshift32, 13/17/5)."""
    x ^= (x << 13) & 0xFFFF_FFFF
    x ^= x >> 17
    x ^= (x << 5) & 0xFFFF_FFFF
    return x


def suite_programs() -> list[tuple[str, list[int]]]:
    """The SLOTS programs: the data-driven kernels, then random hazard-dense
    programs (tb/progen.py) behind a prologue that loads the registers they
    read (x1-x7) from the data RAM, so they start from random values too."""
    progs = [(k, load_hex(REPO / "tests" / "hex" / f"{k}.mem")) for k in KERNELS]
    prologue = [encode("lw", [f"x{r}", f"{4 * (r - 1)}(x0)"]) for r in range(1, 8)]
    for s in PROGEN_SEEDS:
        progs.append((f"progen_{s}", prologue + random_program(s, length=SLOT_WORDS - len(prologue) - 5)))
    assert len(progs) == SLOTS
    for name, words in progs:
        assert len(words) <= SLOT_WORDS, f"{name}: {len(words)} words"
    return progs


class _Recording(RV32ISim):
    def __init__(self, program: list[int]):
        super().__init__(program)
        self.stores: list[tuple[int, int, int]] = []

    def store(self, addr: int, size: int, val: int) -> None:
        super().store(addr, size, val)
        lane = addr & 3
        we = ((1 << size) - 1) << lane
        data = ((val & ((1 << (8 * size)) - 1)) << (8 * lane)) & 0xFFFF_FFFF
        self.stores.append((addr, we, data))


def signature(stores: list[tuple[int, int, int]]) -> int:
    """The signature icebreaker_top folds over the stores of one run: per store,
    rotate left by 1, then XOR the stored bytes (in their lanes), the word
    address << 18 and the byte enables."""
    sig = 0
    for addr, we, data in stores:
        sig = rotl1(sig) ^ data ^ (((addr >> 2) & 0x3FFF) << 18) ^ we
    return sig


def run_case(words: list[int], data: list[int], regs: list[int] | None = None) -> tuple[list[Retired], int]:
    """Run one program on one data RAM image; return its trace (with the final
    ebreak) and store signature."""
    sim = _Recording(words)
    sim.dmem = bytearray(b"".join(w.to_bytes(4, "little") for w in data))
    if regs is not None:
        sim.regs = [0] + list(regs[1:32])
    sim.run()
    return sim.trace + [Retired(sim.pc, EBREAK, 0, (), False, False)], signature(sim.stores)


@functools.lru_cache(maxsize=None)
def suite_cases(n_cases: int = N_CASES) -> tuple[tuple[int, tuple, int], ...]:
    """(slot, trace, signature) of every case. Each case is also run with random
    initial registers, and must give the same trace and stores: the board does
    not clear the register file between runs, so a program that read a register
    before writing it would not be a repeatable test."""
    progs = suite_programs()
    rng = random.Random(0)
    state, cases = LFSR_SEED, []
    for k in range(n_cases):
        data = []
        for _ in range(DMEM_WORDS):
            data.append(state)
            state = xorshift32(state)
        slot = k % SLOTS
        trace, sig = run_case(progs[slot][1], data)
        trace2, sig2 = run_case(progs[slot][1], data, [rng.getrandbits(32) for _ in range(32)])
        if ([r.pc for r in trace], sig) != ([r.pc for r in trace2], sig2):
            raise AssertionError(f"case {k} ({progs[slot][0]}) depends on the initial registers")
        cases.append((slot, tuple(trace), sig))
    return tuple(cases)


def suite_expected(design: str, n_cases: int = N_CASES) -> list[tuple[int, int]]:
    """(cycles, signature) of every case on this core."""
    return [(expected_cycles(list(trace), design), sig) for _, trace, sig in suite_cases(n_cases)]


def write_suite(design: str, out: Path, n_cases: int = N_CASES) -> dict:
    """Write the ROM images (programs.mem, expected.mem) to out; return what
    the board top's parameters and the manifest need."""
    assert n_cases % SLOTS == 0
    out.mkdir(parents=True, exist_ok=True)
    progs = suite_programs()
    words = []
    for _, w in progs:
        words += w + [synth.NOP] * (SLOT_WORDS - len(w))
    (out / "programs.mem").write_text("".join(f"{w:08x}\n" for w in words))
    exp = suite_expected(design, n_cases)
    if max(c for c, _ in exp) >= 1 << 16:
        raise ValueError("a case takes more than 65535 cycles; the ROM stores 16-bit counts")
    (out / "expected.mem").write_text("".join(f"{c:04x}{s:08x}\n" for c, s in exp))
    cycles = [c for c, _ in exp]
    per_prog = {}
    for slot, (name, _) in enumerate(progs):
        cs = cycles[slot::SLOTS]
        per_prog[name] = {"min": min(cs), "max": max(cs), "mean": sum(cs) / len(cs)}
    return {
        "programs_file": (out / "programs.mem").resolve(), "expected_file": (out / "expected.mem").resolve(),
        "n_cases": n_cases, "max_cycles": max(cycles), "mean_cycles": sum(cycles) / len(cycles),
        "mean_run_clocks": sum(cycles) / len(cycles) + RUN_OVERHEAD,
        "distinct_signatures": len({s for _, s in exp}), "per_program": per_prog,
    }


# ---------------------------------------------------------------------------
# PLL
# ---------------------------------------------------------------------------
def pll_config(mhz: float) -> dict:
    """iCE40 PLL settings for the frequency nearest `mhz` from the 12 MHz
    oscillator (SIMPLE feedback). 12 MHz bypasses the PLL. Limits from the
    iCE40 sysCLOCK PLL guide (as icepll uses them): PFD 10-133 MHz,
    VCO 533-1066 MHz, output 16-275 MHz."""
    if abs(mhz - OSC_MHZ) < 1e-6:
        return {"use_pll": 0, "divr": 0, "divf": 0, "divq": 0, "filter": 1, "mhz": OSC_MHZ}
    best = None
    for divr in range(16):
        pfd = OSC_MHZ / (divr + 1)
        if not 10 <= pfd <= 133:
            continue
        for divf in range(128):
            vco = pfd * (divf + 1)
            if not 533 <= vco <= 1066:
                continue
            for divq in range(1, 7):
                out = vco / 2 ** divq
                if 16 <= out <= 275 and (best is None or abs(out - mhz) < abs(best["mhz"] - mhz)):
                    filt = next(i for i, lim in enumerate((17, 26, 44, 66, 101), 1) if pfd < lim) if pfd < 101 else 6
                    best = {"use_pll": 1, "divr": divr, "divf": divf, "divq": divq, "filter": filt, "mhz": out}
    if best is None:
        raise ValueError(f"the PLL cannot make {mhz} MHz")
    return best


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def sources(design: str) -> list[Path]:
    d = REPO / "rtl" / synth.VARIANTS[design][0]
    return synth.core_sources(design) + [d / "instr_memory.sv", d / "data_memory.sv",
                                         BOARD_RTL / "uart_tx.sv", BOARD_RTL / "ice40_pll.sv",
                                         BOARD_RTL / "icebreaker_top.sv"]


def defines(design: str) -> list[str]:
    return ["CORE_HAS_FORWARDING"] if synth.VARIANTS[design][0] == "pipelined" else []


def top_params(design: str, suite: dict, pll: dict, fault_case: int = -1) -> dict:
    return {
        "PROGRAM_FILE": '"%s"' % suite["programs_file"],
        "EXPECTED_FILE": '"%s"' % suite["expected_file"],
        "N_CASES": suite["n_cases"],
        "SLOTS": SLOTS,
        "LFSR_SEED": LFSR_SEED,
        "TIMEOUT": 2 * suite["max_cycles"] + 64,
        "CLK_HZ": round(pll["mhz"] * 1e6),
        "FORWARDING": synth.VARIANTS[design][1].get("FORWARDING", 0),
        "USE_PLL": pll["use_pll"],
        "PLL_DIVR": pll["divr"], "PLL_DIVF": pll["divf"], "PLL_DIVQ": pll["divq"], "PLL_FILTER": pll["filter"],
        **({"FAULT_CASE": fault_case} if fault_case >= 0 else {}),     # (Yosys chparam takes no negative numbers)
    }


def build(design: str, mhz: float = OSC_MHZ, seed: int = 1) -> dict:
    pll = pll_config(mhz)
    # seed 1 keeps the plain name; other placer seeds get their own build
    tag = "" if seed == 1 else f"s{seed}-"
    out = REPO / "syn" / "out" / "board" / design / f"suite-{tag}{pll['mhz']:.3f}MHz"
    suite = write_suite(design, out)

    verilog = out / "icebreaker_top.v"
    with verilog.open("w") as f:
        subprocess.run(["sv2v", "-DSYNTHESIS", *(f"-D{d}" for d in defines(design)),
                        *map(str, sources(design))], stdout=f, check=True)
    params = top_params(design, suite, pll)
    script = "; ".join([
        f"read_verilog -defer {verilog}",
        "chparam " + " ".join(f"-set {k} {v}" for k, v in params.items()) + " icebreaker_top",  # one call: each chparam re-elaborates
        "synth_ice40 -top icebreaker_top",
        f"tee -q -o {out / 'stat.txt'} stat",
        f"write_json {out / 'netlist.json'}",
    ])
    subprocess.run(["yosys", "-q", "-l", str(out / "yosys.log"), "-p", script], check=True)

    rep = pnr.place_and_route(out / "netlist.json", pnr.BOARD_PCF, out, freq_mhz=pll["mhz"], seed=seed)
    fmax = pnr.fmax_of(rep, None)
    bin_path = pnr.pack(Path(rep["asc"]), out / "icebreaker.bin")
    manifest = {
        "design": design, "program": "suite", "clock_mhz": pll["mhz"], "pll": pll, "seed": seed,
        "commit": subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                                 capture_output=True, text=True).stdout.strip(),
        "programs": [n for n, _ in suite_programs()], "lfsr_seed": f"{LFSR_SEED:08X}",
        "n_cases": suite["n_cases"], "max_cycles": suite["max_cycles"], "mean_cycles": suite["mean_cycles"],
        "mean_run_clocks": suite["mean_run_clocks"], "distinct_signatures": suite["distinct_signatures"],
        "per_program_cycles": suite["per_program"],
        "static_fmax_mhz": fmax, "meets_timing": fmax >= pll["mhz"],
        "utilization": pnr.utilization(rep), "bin": str(bin_path),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("design", nargs="?", choices=synth.DESIGNS)
    ap.add_argument("--all", action="store_true", help="all three variants")
    ap.add_argument("--mhz", type=float, nargs="+", default=[OSC_MHZ], help="core clocks (default 12)")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    if not args.all and args.design is None:
        ap.error("give a design or --all")

    for d in (synth.DESIGNS if args.all else (args.design,)):
        for mhz in args.mhz:
            m = build(d, mhz, args.seed)
            lc = m["utilization"]["ICESTORM_LC"]
            print(f"{d} @ {m['clock_mhz']:.3f} MHz: static Fmax {m['static_fmax_mhz']:.1f} MHz "
                  f"({'meets timing' if m['meets_timing'] else 'OUT OF SPEC'}), LC {lc[0]}/{lc[1]}; "
                  f"{m['n_cases']} cases, {m['mean_cycles']:.0f} cycles per run on average\n  {m['bin']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
