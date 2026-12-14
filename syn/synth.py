#!/usr/bin/env python3
"""Synthesize one core with Yosys and report area.

    python3 syn/synth.py pipelined                 # generic gates, prints cell stats
    python3 syn/synth.py single-cycle --target xilinx
    python3 syn/synth.py pipelined --target ice40 --json

The SystemVerilog is first converted with sv2v, because Yosys' own frontend
does not accept enum-typed ports or packages. Only cpu_core is synthesized;
the memories sit outside it (cpu_top.sv is a simulation wrapper), so nothing
in the core can be constant-folded away.

Outputs go to syn/out/<design>/<target>/ (git-ignored): the sv2v output,
the Yosys log, the netlist, and stat.txt / stat.json.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DESIGNS = ("single-cycle", "pipelined")

# target -> Yosys synthesis command
TARGETS = {
    "generic": "synth -flatten -top cpu_core",
    "xilinx": "synth_xilinx -flatten -top cpu_core",     # 7-series LUT6/FF/CARRY4
    "ice40": "synth_ice40 -top cpu_core",
    "ecp5": "synth_ecp5 -top cpu_core",
}

# Files that are not part of the core (they live in cpu_top, the simulation wrapper).
NOT_CORE = {"cpu_top.sv", "instr_memory.sv", "data_memory.sv"}


def core_sources(design: str) -> list[Path]:
    d = REPO / "rtl" / design
    pkg = d / "cpu_defs_pkg.sv"
    return [pkg] + sorted(p for p in d.glob("*.sv") if p != pkg and p.name not in NOT_CORE)


def synthesize(design: str, target: str = "generic") -> dict:
    for tool in ("sv2v", "yosys"):
        if shutil.which(tool) is None:
            raise FileNotFoundError(f"{tool} not found on PATH")

    out = REPO / "syn" / "out" / design / target
    out.mkdir(parents=True, exist_ok=True)

    verilog = out / "cpu_core.v"
    with verilog.open("w") as f:
        subprocess.run(["sv2v", *map(str, core_sources(design))], stdout=f, check=True)

    script = "; ".join([
        f"read_verilog {verilog}",
        TARGETS[target],
        f"tee -q -o {out / 'stat.txt'} stat",
        f"tee -q -o {out / 'stat.json'} stat -json",
        f"write_verilog -noattr {out / 'netlist.v'}",
    ])
    subprocess.run(["yosys", "-q", "-l", str(out / "yosys.log"), "-p", script], check=True)
    return json.loads((out / "stat.json").read_text())


def summary(stat: dict) -> dict:
    """Total cells and the flip-flop count for the top design."""
    design = stat["design"]
    cells = design.get("num_cells_by_type", {})
    flops = sum(n for t, n in cells.items() if "DFF" in t.upper() or t.startswith("FD"))
    return {"cells": design["num_cells"], "flops": flops, "by_type": cells}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("design", choices=DESIGNS)
    ap.add_argument("--target", choices=TARGETS, default="generic")
    ap.add_argument("--json", action="store_true", help="print the summary as JSON")
    args = ap.parse_args()

    s = summary(synthesize(args.design, args.target))
    if args.json:
        print(json.dumps(s, indent=2))
    else:
        print(f"{args.design} ({args.target}): {s['cells']} cells, {s['flops']} flip-flops")
        for t, n in sorted(s["by_type"].items(), key=lambda kv: -kv[1]):
            print(f"  {t:24s} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
