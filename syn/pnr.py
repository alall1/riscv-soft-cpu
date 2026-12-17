#!/usr/bin/env python3
"""Place and route one core on the iCEBreaker v1.1b (iCE40UP5K-SG48) with nextpnr-ice40.

    python3 syn/pnr.py pipelined                       # cpu_top (core + BRAM memories), 1 seed
    python3 syn/pnr.py single-cycle --seeds 5          # Fmax spread over 5 placer seeds
    python3 syn/pnr.py pipelined-fwd --harness         # core alone, in the 4-pin timing harness
    python3 syn/pnr.py pipelined --bin                 # also pack a bitstream with icepack
    python3 syn/pnr.py --all --seeds 5 --runtime       # all variants, plus runtime = cycles / Fmax

Synthesis is syn/synth.py --target ice40 (--system by default, or --harness).
The flow per seed is

    netlist.json --nextpnr-ice40 --up5k --package sg48--> pnr-<seed>.asc + report-<seed>.json
                 --icepack (with --bin)--> pnr-<seed>.bin

and the outputs go next to the synthesis outputs, in
syn/out/<design>/ice40-system/ or ice40-harness/ (git-ignored).

Which Fmax to use: --system (the default) is cpu_top, the core with its block
RAM memories, so the memory clock-to-out and setup times are in the paths, as
they will be on the board. --harness times the core with every port
registered; it leaves the RAMs out and is optimistic, most of all for the
single-cycle core. Runtime estimates use --system.

Pins: the top's ports are placed on real iCEBreaker pins (syn/boards/
icebreaker.pcf), so these runs are legal on the board: clk_i on the 12 MHz
oscillator pin, rst_i on the user button, the rest on PMOD/LED pins. The
timing does not depend on which I/O pins are used, because only clock-to-clock
paths are reported.

Placer seeds: nextpnr's result depends on the seed by several percent. Use
--seeds N and compare the median, not the best run, between variants.

The library functions (place_and_route, pack, fmax_of) are meant to be reused,
e.g. by a board top: pass it a netlist, a pcf and a frequency.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synth  # noqa: E402

REPO = synth.REPO
BOARD_PCF = REPO / "syn" / "boards" / "icebreaker.pcf"
DEVICE = ["--up5k", "--package", "sg48"]

# Port of each synthesized top -> board signal name in icebreaker.pcf.
# rst_i is active high in the cores; BTN_N reads 1 when released, so on the
# board a released button holds the core in reset. Fine for timing runs; a
# board top must invert it.
PIN_MAP = {
    "system": {"clk_i": "CLK", "rst_i": "BTN_N", "debug_halt_o": "LEDG_N"},
    "harness": {"clk_i": "CLK", "rst_i": "BTN_N", "scan_i": "P1A1", "scan_o": "P1A2"},
}


def board_pins(pcf: Path = BOARD_PCF) -> dict[str, str]:
    """Signal name -> package pin, from a pcf of set_io lines."""
    pins = {}
    for line in pcf.read_text().splitlines():
        line = line.split("#", 1)[0].split()
        if line[:1] == ["set_io"]:
            args = [a for a in line[1:] if not a.startswith("-")]
            pins[args[0]] = args[1]
    return pins


def write_pcf(port_map: dict[str, str], dest: Path, pcf: Path = BOARD_PCF) -> Path:
    """Write a pcf that places each top port on the board pin of its signal."""
    pins = board_pins(pcf)
    dest.write_text("".join(f"set_io {port} {pins[sig]}  # {sig}\n" for port, sig in port_map.items()))
    return dest


def place_and_route(netlist: Path, pcf: Path, out: Path, freq_mhz: float = 100.0,
                    seed: int = 1, extra: list[str] | None = None) -> dict:
    """Run nextpnr-ice40 on a synthesized ice40 netlist (JSON). Returns the
    parsed report plus the paths of the outputs. freq_mhz is the timing target:
    the placer works harder on paths that miss it, and the achieved Fmax is
    reported either way. Raises CalledProcessError if the design does not fit
    or does not route."""
    if shutil.which("nextpnr-ice40") is None:
        raise FileNotFoundError("nextpnr-ice40 not found on PATH (brew install nextpnr-ice40 icestorm)")
    out.mkdir(parents=True, exist_ok=True)
    asc, report, log = out / f"pnr-{seed}.asc", out / f"report-{seed}.json", out / f"nextpnr-{seed}.log"
    cmd = ["nextpnr-ice40", *DEVICE, "--json", str(netlist), "--pcf", str(pcf),
           "--asc", str(asc), "--report", str(report), "--freq", str(freq_mhz),
           "--seed", str(seed), "--log", str(log), "--quiet", "--timing-allow-fail", *(extra or [])]
    subprocess.run(cmd, check=True)
    r = json.loads(report.read_text())
    r["asc"], r["log"] = str(asc), str(log)
    return r


def pack(asc: Path, bin_path: Path | None = None) -> Path:
    """icepack an .asc into a .bin bitstream (for openFPGALoader -b ice40_generic)."""
    if shutil.which("icepack") is None:
        raise FileNotFoundError("icepack not found on PATH (brew install icestorm)")
    bin_path = bin_path or asc.with_suffix(".bin")
    subprocess.run(["icepack", str(asc), str(bin_path)], check=True)
    return bin_path


def fmax_of(report: dict, clock: str | None = "clk_i") -> float:
    """Achieved Fmax (MHz) of the clock whose net name starts with `clock`, or
    of the design's only clock when `clock` is None."""
    if clock is None and len(report["fmax"]) == 1:
        return next(iter(report["fmax"].values()))["achieved"]
    for net, v in report["fmax"].items():
        if net.startswith(clock):
            return v["achieved"]
    raise KeyError(f"no clock {clock!r} in report: {list(report['fmax'])}")


def utilization(report: dict) -> dict[str, tuple[int, int]]:
    """Used and available counts of the resources that matter on the UP5K."""
    u = report["utilization"]
    keep = ("ICESTORM_LC", "ICESTORM_RAM", "ICESTORM_SPRAM", "ICESTORM_DSP", "SB_IO", "SB_GB", "ICESTORM_PLL")
    return {k: (u[k]["used"], u[k]["available"]) for k in keep if k in u}


def critical_path(report: dict) -> dict:
    """Start, end and logic/routing split of the worst clock-to-clock path."""
    for p in report.get("critical_paths", []):
        if p["from"] == p["to"] and p["from"] != "<async>":
            steps = p["path"]
            logic = sum(s["delay"] for s in steps if s["type"] in ("clk-to-q", "logic", "setup"))
            route = sum(s["delay"] for s in steps if s["type"] == "routing")
            return {"from": steps[0]["from"]["cell"], "to": steps[-1]["to"]["cell"],
                    "logic_ns": round(logic, 2), "routing_ns": round(route, 2),
                    "lc_levels": sum(1 for s in steps if s["type"] == "logic")}
    return {}


def run(design: str, mode: str = "system", seeds: int = 1, freq_mhz: float = 100.0,
        make_bin: bool = False, program: Path = synth.DEFAULT_PROGRAM) -> dict:
    """Synthesize one variant for ice40 and place and route it with `seeds` seeds."""
    synth.synthesize(design, "ice40", harness=mode == "harness", system=mode == "system", program=program)
    out = synth.out_dir(design, "ice40", mode)
    pcf = write_pcf(PIN_MAP[mode], out / "pins.pcf")
    runs = []
    for seed in range(1, seeds + 1):
        r = place_and_route(out / "netlist.json", pcf, out, freq_mhz, seed)
        runs.append({"seed": seed, "fmax": fmax_of(r), "crit": critical_path(r)})
        if make_bin:
            runs[-1]["bin"] = str(pack(Path(r["asc"])))
    fmaxes = [x["fmax"] for x in runs]
    res = {"design": design, "mode": mode, "target_mhz": freq_mhz,
           "fmax_median": statistics.median(fmaxes), "fmax_min": min(fmaxes), "fmax_max": max(fmaxes),
           "util": utilization(r), "runs": runs}
    (out / "pnr_summary.json").write_text(json.dumps(res, indent=2))
    return res


def benchmark_cycles() -> dict[str, dict[str, int]]:
    """Measured cycles per program per variant, from the cocotb runs."""
    cyc = {}
    for v in synth.DESIGNS:
        f = REPO / "sim_build" / v / "cpu_top" / "cycles.json"
        if not f.exists():
            raise FileNotFoundError(f"{f} missing: run .venv/bin/pytest tb/test_runner.py -k cpu_top first")
        cyc[v] = {p: d["cycles"] for p, d in json.loads(f.read_text()).items()}
    return cyc


def print_runtime(results: dict[str, dict]) -> None:
    cyc = benchmark_cycles()
    designs = list(results)
    print("\nEstimated runtime in µs (measured cycles / median Fmax):")
    head = ["program", *designs]
    rows = []
    for prog in sorted(cyc[designs[0]]):
        rows.append([prog, *(f"{cyc[d][prog] / results[d]['fmax_median']:.2f} ({cyc[d][prog]})" for d in designs)])
    widths = [max(len(str(x)) for x in col) for col in zip(head, *rows)]
    for r in [head, *rows]:
        print("  ".join(str(x).rjust(w) if i else str(x).ljust(w) for i, (x, w) in enumerate(zip(r, widths))))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("design", nargs="?", choices=synth.DESIGNS)
    ap.add_argument("--all", action="store_true", help="all three variants")
    ap.add_argument("--harness", action="store_true", help="time the core in syn/timing_harness.sv instead of cpu_top")
    ap.add_argument("--seeds", type=int, default=1, help="placer seeds 1..N (default 1)")
    ap.add_argument("--freq", type=float, default=100.0, help="timing target in MHz (default 100)")
    ap.add_argument("--bin", action="store_true", help="pack each placed design into a .bin")
    ap.add_argument("--program", type=Path, default=synth.DEFAULT_PROGRAM, help="imem contents for cpu_top")
    ap.add_argument("--runtime", action="store_true", help="print cycles / Fmax for every test program")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if not args.all and args.design is None:
        ap.error("give a design or --all")

    designs = synth.DESIGNS if args.all else (args.design,)
    mode = "harness" if args.harness else "system"
    results = {}
    for d in designs:
        try:
            results[d] = run(d, mode, args.seeds, args.freq, args.bin, args.program)
        except subprocess.CalledProcessError:
            log = synth.out_dir(d, "ice40", mode)
            print(f"{d}: nextpnr failed (does not fit or does not route); see {log}/nextpnr-*.log", file=sys.stderr)
            return 1
    if args.json:
        print(json.dumps(results, indent=2))
        return 0
    for d, r in results.items():
        lc, ram = r["util"]["ICESTORM_LC"], r["util"]["ICESTORM_RAM"]
        spread = f" (min {r['fmax_min']:.1f}, max {r['fmax_max']:.1f}, {len(r['runs'])} seeds)" if len(r["runs"]) > 1 else ""
        print(f"{d} [{mode}]: Fmax {r['fmax_median']:.1f} MHz{spread}; "
              f"LC {lc[0]}/{lc[1]} ({100 * lc[0] / lc[1]:.0f}%), BRAM {ram[0]}/{ram[1]}")
        c = r["runs"][0]["crit"]
        if c:
            print(f"  critical path (seed 1): {c['from']} -> {c['to']}, {c['lc_levels']} LC levels, "
                  f"logic {c['logic_ns']} ns + routing {c['routing_ns']} ns")
    if args.runtime:
        print_runtime(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
