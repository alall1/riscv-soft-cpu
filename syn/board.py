#!/usr/bin/env python3
"""Build iCEBreaker v1.1b bitstreams of rtl/board/icebreaker_top.sv.

    python3 syn/board.py pipelined-fwd                       # 12 MHz, fwd_loop_test
    python3 syn/board.py single-cycle --mhz 12 18 24 30      # one bitstream per clock
    python3 syn/board.py --all --mhz 12 24 36 48 --program tests/hex/checksum_test.mem
    openFPGALoader -b icebreaker syn/out/board/pipelined-fwd/fwd_loop_test-12.000MHz/icebreaker.bin

Each bitstream runs one core on one program in a loop and checks every run
against the reference model (cycle count and a signature of all stores); see
the header of rtl/board/icebreaker_top.sv for what it reports. Clocks other
than 12 MHz come from the iCE40 PLL (12 MHz * (DIVF+1) / 2^DIVQ, 16 to 275
MHz), so the frequency you get is the nearest the PLL can make; the build
prints it and names the output after it.

A bitstream is built whether or not it meets timing at its clock: the point of
a sweep is to find where the hardware starts failing, and the static Fmax is
printed next to it. Beyond the static Fmax the design is out of spec; it may
still pass on your board at room temperature.

Outputs (git-ignored): syn/out/board/<design>/<program>-<MHz>MHz/
    icebreaker.bin  bitstream     manifest.json  expected values, PLL, Fmax
    netlist.json, nextpnr-1.log, report-1.json, yosys.log
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

SYN = Path(__file__).resolve().parent
sys.path.insert(0, str(SYN))
sys.path.insert(0, str(SYN.parent / "tb"))
import pnr  # noqa: E402
import synth  # noqa: E402
from models import RV32ISim, expected_cycles, load_hex, program_trace  # noqa: E402

REPO = synth.REPO
BOARD_RTL = REPO / "rtl" / "board"
OSC_MHZ = 12.0
DEFAULT_PROGRAM = REPO / "tests" / "hex" / "fwd_loop_test.mem"


# ---------------------------------------------------------------------------
# Expected results
# ---------------------------------------------------------------------------
def rotl1(x: int) -> int:
    return ((x << 1) | (x >> 31)) & 0xFFFF_FFFF


def store_signature(words: list[int]) -> int:
    """The signature icebreaker_top folds over the stores of one run: per store,
    rotate left by 1, then XOR the stored bytes (in their lanes), the word
    address << 18 and the byte enables."""
    stores: list[tuple[int, int, int]] = []

    class Recording(RV32ISim):
        def store(self, addr: int, size: int, val: int) -> None:
            super().store(addr, size, val)
            lane = addr & 3
            we = ((1 << size) - 1) << lane
            data = ((val & ((1 << (8 * size)) - 1)) << (8 * lane)) & 0xFFFF_FFFF
            stores.append((addr, we, data))

    Recording(words).run()
    sig = 0
    for addr, we, data in stores:
        sig = rotl1(sig) ^ data ^ (((addr >> 2) & 0x3FFF) << 18) ^ we
    return sig


def expected(design: str, program: Path) -> dict:
    words = load_hex(program)
    _, trace = program_trace(words)
    return {"cycles": expected_cycles(trace, design), "signature": store_signature(words),
            "instructions": len(trace) - 1}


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


def top_params(design: str, program: Path, pll: dict, exp: dict) -> dict:
    return {
        "PROGRAM_FILE": f'"{Path(program).resolve()}"',
        "CLK_HZ": round(pll["mhz"] * 1e6),
        "FORWARDING": synth.VARIANTS[design][1].get("FORWARDING", 0),
        "EXP_CYCLES": exp["cycles"],
        "EXP_SIG": exp["signature"],
        "USE_PLL": pll["use_pll"],
        "PLL_DIVR": pll["divr"], "PLL_DIVF": pll["divf"], "PLL_DIVQ": pll["divq"], "PLL_FILTER": pll["filter"],
    }


def build(design: str, program: Path = DEFAULT_PROGRAM, mhz: float = OSC_MHZ, seed: int = 1) -> dict:
    pll = pll_config(mhz)
    exp = expected(design, program)
    out = REPO / "syn" / "out" / "board" / design / f"{Path(program).stem}-{pll['mhz']:.3f}MHz"
    out.mkdir(parents=True, exist_ok=True)

    verilog = out / "icebreaker_top.v"
    with verilog.open("w") as f:
        subprocess.run(["sv2v", "-DSYNTHESIS", *(f"-D{d}" for d in defines(design)),
                        *map(str, sources(design))], stdout=f, check=True)
    params = top_params(design, program, pll, exp)
    script = "; ".join([
        f"read_verilog -defer {verilog}",
        *(f"chparam -set {k} {v} icebreaker_top" for k, v in params.items()),
        "synth_ice40 -top icebreaker_top",
        f"tee -q -o {out / 'stat.txt'} stat",
        f"write_json {out / 'netlist.json'}",
    ])
    subprocess.run(["yosys", "-q", "-l", str(out / "yosys.log"), "-p", script], check=True)

    rep = pnr.place_and_route(out / "netlist.json", pnr.BOARD_PCF, out, freq_mhz=pll["mhz"], seed=seed,
                              extra=["--timing-allow-fail"])
    fmax = pnr.fmax_of(rep, "clk")
    bin_path = pnr.pack(Path(rep["asc"]), out / "icebreaker.bin")
    manifest = {
        "design": design, "program": Path(program).stem, "clock_mhz": pll["mhz"], "pll": pll,
        "expected_cycles": exp["cycles"], "expected_signature": f"{exp['signature']:08X}",
        "instructions": exp["instructions"],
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
    ap.add_argument("--program", type=Path, default=DEFAULT_PROGRAM)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    if not args.all and args.design is None:
        ap.error("give a design or --all")

    for d in (synth.DESIGNS if args.all else (args.design,)):
        for mhz in args.mhz:
            m = build(d, args.program, mhz, args.seed)
            lc = m["utilization"]["ICESTORM_LC"]
            print(f"{d} @ {m['clock_mhz']:.3f} MHz: static Fmax {m['static_fmax_mhz']:.1f} MHz "
                  f"({'meets timing' if m['meets_timing'] else 'OUT OF SPEC'}), LC {lc[0]}/{lc[1]}; "
                  f"expect cyc={m['expected_cycles']:08X} sig={m['expected_signature']}\n  {m['bin']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
