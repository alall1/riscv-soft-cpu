#!/usr/bin/env python3
"""Cycle counts of every test program on the three core variants.

    .venv/bin/pytest tb/test_runner.py -k cpu_top -n auto   # writes sim_build/<variant>/cpu_top/cycles.json
    .venv/bin/python tb/compare_cycles.py                   # table from those files
    .venv/bin/python tb/compare_cycles.py --markdown

The numbers are measured in simulation (the cocotb whole-program test checks
each against the timing model in models.expected_cycles). The last column is
that model's count for a forwarding core that also forwards load data from MEM
(no load-use bubble), which was not built; see the README.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TB = Path(__file__).resolve().parent
sys.path.insert(0, str(TB))

from models import expected_cycles, load_hex, program_trace  # noqa: E402
from utils import HEX_DIR, REPO  # noqa: E402

VARIANTS = ("single-cycle", "pipelined", "pipelined-fwd")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--markdown", action="store_true")
    args = ap.parse_args()

    measured = {}
    for v in VARIANTS:
        f = REPO / "sim_build" / v / "cpu_top" / "cycles.json"
        if not f.exists():
            print(f"missing {f}: run the cpu_top tests first", file=sys.stderr)
            return 1
        measured[v] = json.loads(f.read_text())

    head = ["program", "instr", "single-cycle", "pipelined", "pipelined-fwd",
            "fwd saves", "fwd CPI", "fwd-mem (model)"]
    rows = []
    for prog in sorted(measured["pipelined"]):
        _, trace = program_trace(load_hex(HEX_DIR / f"{prog}.mem"))
        n = measured["pipelined"][prog]["instructions"]
        c = {v: measured[v][prog]["cycles"] for v in VARIANTS}
        saved = c["pipelined"] - c["pipelined-fwd"]
        rows.append([prog, n, c["single-cycle"], c["pipelined"], c["pipelined-fwd"],
                     f"{saved} ({100 * saved / c['pipelined']:.0f}%)",
                     f"{c['pipelined-fwd'] / n:.2f}", expected_cycles(trace, "pipelined-fwd-mem")])

    if args.markdown:
        print("| " + " | ".join(head) + " |")
        print("|" + "|".join("---" if i == 0 else "---:" for i in range(len(head))) + "|")
        for r in rows:
            print("| " + " | ".join(f"`{r[0]}`" if i == 0 else str(x) for i, x in enumerate(r)) + " |")
    else:
        widths = [max(len(str(x)) for x in col) for col in zip(head, *rows)]
        for r in [head, *rows]:
            print("  ".join(str(x).rjust(w) if i else str(x).ljust(w) for i, (x, w) in enumerate(zip(r, widths))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
