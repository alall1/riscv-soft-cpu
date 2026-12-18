#!/usr/bin/env python3
"""Flash a clock sweep onto the iCEBreaker and find each core's highest passing clock.

    python3 syn/board_sweep.py                              # all cores, every built clock, 60 s each
    python3 syn/board_sweep.py pipelined --seconds 120
    python3 syn/board_sweep.py --soak 900                   # also soak the highest passing clock
    python3 syn/board_sweep.py pipelined --seed 2           # the builds of placer seed 2

For each core it flashes the bitstreams in syn/out/board/<core>/suite-*MHz/
from the lowest clock up (build them with syn/board.py), runs
syn/board_monitor.py on each for --seconds, and stops at the first clock that
fails. Results are appended to syn/out/board/sweep.jsonl and summarized at the
end. Uses openFPGALoader -b ice40_generic (writes the SPI flash).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

SYN = Path(__file__).resolve().parent
BOARD_OUT = SYN / "out" / "board"
DESIGNS = ("single-cycle", "pipelined", "pipelined-fwd")
VERDICT = re.compile(r"verdict: (\w+): (\d+) runs, (\d+) failed, (\d+) garbled lines; (.*)")
CLOCK = re.compile(r"clock\s+([\d.]+) MHz")


def builds(design: str, program: str, seed: int = 1) -> list[Path]:
    dirs = [d for d in (BOARD_OUT / design).glob(f"{program}-*MHz") if (d / "icebreaker.bin").exists()
            and json.loads((d / "manifest.json").read_text()).get("seed", 1) == seed]
    return sorted(dirs, key=lambda d: json.loads((d / "manifest.json").read_text())["clock_mhz"])


def test(build: Path, seconds: float) -> dict:
    man = json.loads((build / "manifest.json").read_text())
    subprocess.run(["openFPGALoader", "-b", "ice40_generic", str(build / "icebreaker.bin")],
                   check=True, capture_output=True)
    time.sleep(1)
    out = subprocess.run([sys.executable, str(SYN / "board_monitor.py"), "--seconds", str(seconds),
                          "--manifest", str(build / "manifest.json")], capture_output=True, text=True).stdout
    v = VERDICT.search(out)
    clocks = CLOCK.findall(out)
    res = {"design": man["design"], "program": man["program"], "clock_mhz": man["clock_mhz"],
           "static_fmax_mhz": man["static_fmax_mhz"], "seconds": seconds,
           "seed": man.get("seed", 1), "commit": man.get("commit"),
           "measured_clock_mhz": float(clocks[-1]) if clocks else None}
    if v:
        status, runs, fails, garbled, first = v.groups()
        res.update(status=status, runs=int(runs), fails=int(fails), garbled=int(garbled), first_failure=first)
    else:
        res.update(status="NO-REPORT", runs=0, fails=None, garbled=None, first_failure=None)
    res["mean_cycles"] = man["mean_cycles"]
    res["passed"] = res["status"] == "PASS" and res["garbled"] == 0
    res["tail"] = out.strip().splitlines()[-4:]
    with (BOARD_OUT / "sweep.jsonl").open("a") as f:
        f.write(json.dumps(res) + "\n")
    print(f"  {res['clock_mhz']:7.3f} MHz: {res['status']:9s} runs {res['runs']:>10} fails {res['fails']} "
          f"measured clock {res['measured_clock_mhz']}; {res['first_failure']}", flush=True)
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("designs", nargs="*", choices=DESIGNS, default=list(DESIGNS))
    ap.add_argument("--program", default="suite")
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--min-mhz", type=float, nargs="+", default=[0],
                    help="start at this clock (one value, or one per design)")
    ap.add_argument("--soak", type=float, default=0, help="seconds to re-run the highest passing clock")
    ap.add_argument("--seed", type=int, default=1, help="use the builds of this placer seed (syn/board.py --seed)")
    args = ap.parse_args()

    summary = {}
    designs = args.designs or list(DESIGNS)
    mins = args.min_mhz * len(designs) if len(args.min_mhz) == 1 else args.min_mhz
    for d, lo in zip(designs, mins):
        print(f"{d}:", flush=True)
        best, first_fail = None, None
        for b in builds(d, args.program, args.seed):
            if json.loads((b / "manifest.json").read_text())["clock_mhz"] < lo:
                continue
            r = test(b, args.seconds)
            if not r["passed"]:
                first_fail = r
                break
            best = (b, r)
        soak = test(best[0], args.soak) if best and args.soak else None
        summary[d] = {"highest_pass": best[1] if best else None, "first_fail": first_fail, "soak": soak}

    print("\nsummary:")
    for d, s in summary.items():
        hp, ff = s["highest_pass"], s["first_fail"]
        line = f"  {d:14s} highest pass {hp['clock_mhz']:.3f} MHz" if hp else f"  {d:14s} no clock passed"
        if hp:
            line += f" (mean run {hp['mean_cycles']:.0f} cycles -> {hp['mean_cycles'] / hp['clock_mhz']:.2f} us)"
        line += f", first fail {ff['clock_mhz']:.3f} MHz ({ff['status']})" if ff else ", no failure up to the top clock"
        if s["soak"]:
            line += f"; soak {s['soak']['status']} {s['soak']['runs']} runs"
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
