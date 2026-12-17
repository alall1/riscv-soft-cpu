#!/usr/bin/env python3
"""Synthesize one core with Yosys and report area.

    python3 syn/synth.py pipelined                 # generic gates, prints cell stats
    python3 syn/synth.py pipelined-fwd --target xilinx   # pipelined with forwarding
    python3 syn/synth.py single-cycle --target xilinx
    python3 syn/synth.py pipelined --target ice40 --json
    python3 syn/synth.py pipelined --target ice40 --harness   # for place and route
    python3 syn/synth.py pipelined --target xilinx --system   # cpu_top: core + BRAM memories

The SystemVerilog is first converted with sv2v, because Yosys' own frontend
does not accept enum-typed ports or packages. Only cpu_core is synthesized;
the memories sit outside it (cpu_top.sv is a simulation wrapper), so nothing
in the core can be constant-folded away.

Area: synthesize cpu_core alone (the default). Xilinx runs out of context
(-noiopad), so the counts hold no I/O buffers.

Timing: Yosys has no timing model, so the script reports logic depth only: the
most LUT levels between two flops (or a port and a flop), counting LUT-RAM
reads as one level and carry chains and wide muxes (MUXF7/8) as zero. It is a
proxy for comparing cores, not an Fmax. For Fmax, place and route the
--harness netlist (syn/timing_harness.sv), which registers every core port and
needs only four pins.

System: --system synthesizes cpu_top, the core with its instruction and data
memories as block RAM (the program comes from --program, default the
checksum test), and reports whether both memories mapped to BRAM.

Designs are the core variants: single-cycle, pipelined (stalls on RAW
hazards) and pipelined-fwd (the same RTL with FORWARDING = 1).

Outputs go to syn/out/<design>/<target>[-harness|-system]/ (git-ignored): the sv2v
output, the Yosys log, the netlist (.v and .json), and stat.txt / stat.json.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# variant -> (RTL folder, parameters of cpu_core / cpu_top)
VARIANTS = {
    "single-cycle":  ("single-cycle", {}),
    "pipelined":     ("pipelined", {}),
    "pipelined-fwd": ("pipelined", {"FORWARDING": 1}),
}
DESIGNS = tuple(VARIANTS)

# target -> Yosys synthesis command ({top} is filled in)
TARGETS = {
    "generic": "synth -flatten -top {top}",
    "xilinx": "synth_xilinx -flatten -noiopad -top {top}",  # 7-series LUT6/FF/CARRY4, out of context
    "ice40": "synth_ice40 -top {top}",
    "ecp5": "synth_ecp5 -top {top}",
}

# Files that are not part of the core (they live in cpu_top, the simulation wrapper).
NOT_CORE = {"cpu_top.sv", "instr_memory.sv", "data_memory.sv"}
HARNESS = REPO / "syn" / "timing_harness.sv"
DEFAULT_PROGRAM = REPO / "tests" / "hex" / "checksum_test.mem"

# Cell classes for the summary and the logic-depth walk, by cell-type prefix.
FLOP_PREFIXES = ("FD", "SB_DFF", "TRELLIS_FF", "$_DFF", "$_SDFF", "$_DFFE", "$_SDFFE", "$_SDFFCE")
LUT_PREFIXES = ("LUT", "SB_LUT4")
LUTRAM_PREFIXES = ("RAM32M", "RAM64M", "RAM32X1", "RAM64X1", "RAM128X1", "RAM256X1", "TRELLIS_DPR16X4")
BRAM_PREFIXES = ("RAMB", "SB_RAM40", "DP16KD", "PDPW16KD")
CARRY_PREFIXES = ("CARRY", "SB_CARRY", "CCU2")
# LUT-RAM inputs that reach the read data combinationally (everything else is a write-side input).
LUTRAM_READ_PORTS = ("ADDRA", "ADDRB", "ADDRC", "ADDRD", "A", "DPRA", "RAD")


def core_sources(design: str) -> list[Path]:
    d = REPO / "rtl" / VARIANTS[design][0]
    pkg = d / "cpu_defs_pkg.sv"
    return [pkg] + sorted(p for p in d.glob("*.sv") if p != pkg and p.name not in NOT_CORE)


def system_sources(design: str) -> list[Path]:
    d = REPO / "rtl" / VARIANTS[design][0]
    pkg = d / "cpu_defs_pkg.sv"
    return [pkg] + sorted(p for p in d.glob("*.sv") if p != pkg)


NOP = 0x00000013


def padded_program(program: Path, dest: Path, depth: int = 64) -> Path:
    """Copy a program hex file to dest, padded with NOPs to `depth` words.
    The ROM's NOP fill is simulation-only (see instr_memory.sv), so synthesis
    must get a file that sets every word."""
    words = [l.split("//")[0].strip() for l in Path(program).read_text().splitlines()]
    words = [w for w in words if w]
    if len(words) > depth:
        raise ValueError(f"{program} has {len(words)} words, the ROM holds {depth}")
    dest.write_text("".join(w + "\n" for w in words) + f"{NOP:08x}\n" * (depth - len(words)))
    return dest.resolve()


def out_dir(design: str, target: str, mode: str = "core") -> Path:
    return REPO / "syn" / "out" / design / (target + ("" if mode == "core" else f"-{mode}"))


def synthesize(design: str, target: str = "generic", harness: bool = False,
               system: bool = False, program: Path = DEFAULT_PROGRAM) -> dict:
    """Synthesize cpu_core (default), timing_harness (harness) or cpu_top (system)."""
    if harness and system:
        raise ValueError("choose one of harness and system")
    for tool in ("sv2v", "yosys"):
        if shutil.which(tool) is None:
            raise FileNotFoundError(f"{tool} not found on PATH")

    mode = "harness" if harness else "system" if system else "core"
    out = out_dir(design, target, mode)
    out.mkdir(parents=True, exist_ok=True)
    top = {"core": "cpu_core", "harness": "timing_harness", "system": "cpu_top"}[mode]
    sources = {"core": core_sources(design), "harness": core_sources(design) + [HARNESS],
               "system": system_sources(design)}[mode]

    verilog = out / f"{top}.v"
    with verilog.open("w") as f:
        subprocess.run(["sv2v", "-DSYNTHESIS", *map(str, sources)], stdout=f, check=True)

    script = "; ".join([
        # system: defer elaboration so the program file is set before $readmemh runs
        f"read_verilog -defer {verilog}" if system else f"read_verilog {verilog}",
        *([f'chparam -set PROGRAM_FILE "{padded_program(program, out / "program.mem")}" cpu_top']
          if system else []),
        # variant parameters: on cpu_top in system mode (it passes them down), else on cpu_core
        *[f"chparam -set {k} {v} {'cpu_top' if system else 'cpu_core'}"
          for k, v in VARIANTS[design][1].items()],
        TARGETS[target].format(top=top),
        # the harness keeps the core as its own module during synthesis; merge it
        # afterwards so the stats and the depth walk see one netlist
        "setattr -unset keep_hierarchy; setattr -mod -unset keep_hierarchy; flatten",
        f"tee -q -o {out / 'stat.txt'} stat",
        f"tee -q -o {out / 'stat.json'} stat -json",
        f"write_verilog -noattr {out / 'netlist.v'}",
        f"write_json {out / 'netlist.json'}",
    ])
    subprocess.run(["yosys", "-q", "-l", str(out / "yosys.log"), "-p", script], check=True)
    stat = json.loads((out / "stat.json").read_text())
    stat["logic_depth"] = logic_depth(json.loads((out / "netlist.json").read_text()), top)
    return stat


def _is(t: str, prefixes: tuple[str, ...]) -> bool:
    return t.startswith(prefixes)


def logic_depth(netlist: dict, top: str) -> int | None:
    """Most LUT levels on any combinational path in a mapped netlist, between
    flops, BRAMs and ports. A LUT-RAM read counts as one level. Carry chains,
    wide muxes (MUXF7/8) and inverters count as zero, so a path through a 32-bit
    adder is under-weighted. Compare cores only on the same target. None for the
    generic target, whose gates are not LUTs."""
    mods = netlist["modules"]
    module = mods[top]
    if any(c["type"] in mods and not mods[c["type"]].get("attributes", {}).get("blackbox")
           for c in module["cells"].values()):
        raise ValueError(f"{top} is not flat; logic depth needs a flat netlist")
    cells = module["cells"].values()
    if not any(_is(c["type"], LUT_PREFIXES) for c in cells):
        return None

    driver: dict[int, int] = {}                 # net bit -> combinational cell driving it
    comb: list[tuple[int, list[int]]] = []      # (LUT levels, input bits) per combinational cell
    for c in cells:
        t = c["type"]
        if _is(t, FLOP_PREFIXES) or _is(t, BRAM_PREFIXES) or t.startswith("$"):
            continue                            # sequential (or $scopeinfo): paths start and end here
        dirs = c.get("port_directions", {})
        if _is(t, LUTRAM_PREFIXES):
            weight = 1
            ports = [p for p in c["connections"] if dirs.get(p) == "input"
                     and p.rstrip("0123456789") in LUTRAM_READ_PORTS]
        else:
            weight = 1 if _is(t, LUT_PREFIXES) else 0
            ports = [p for p in c["connections"] if dirs.get(p) == "input"]
        idx = len(comb)
        comb.append((weight, [b for p in ports for b in c["connections"][p] if isinstance(b, int)]))
        for p, bits in c["connections"].items():
            if dirs.get(p) == "output":
                for b in bits:
                    if isinstance(b, int):
                        driver[b] = idx

    depth: list[int | None] = [None] * len(comb)
    for i in range(len(comb)):
        stack = [i]                             # iterative DFS: carry chains are deep
        while stack:
            j = stack[-1]
            if depth[j] is not None:
                stack.pop()
                continue
            fanin = [driver[b] for b in comb[j][1] if b in driver]
            pending = [k for k in fanin if depth[k] is None]
            if pending:
                stack.extend(pending)
                continue
            depth[j] = comb[j][0] + max((depth[k] for k in fanin), default=0)
            stack.pop()
    return max(depth, default=0)


def summary(stat: dict) -> dict:
    """Resource counts for the top design."""
    design = stat["design"]
    cells = design.get("num_cells_by_type", {})

    def count(prefixes: tuple[str, ...]) -> int:
        return sum(n for t, n in cells.items() if _is(t, prefixes))

    flops = sum(n for t, n in cells.items() if "DFF" in t.upper() or _is(t, FLOP_PREFIXES))
    return {
        "cells": design["num_cells"],
        "flops": flops,
        "luts": count(LUT_PREFIXES),
        "lutram": count(LUTRAM_PREFIXES),
        "bram": count(BRAM_PREFIXES),
        "carry": count(CARRY_PREFIXES),
        "logic_depth": stat.get("logic_depth"),
        "by_type": cells,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("design", choices=DESIGNS)
    ap.add_argument("--target", choices=TARGETS, default="generic")
    ap.add_argument("--json", action="store_true", help="print the summary as JSON")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--harness", action="store_true",
                      help="synthesize syn/timing_harness.sv around the core (for place and route, not area)")
    mode.add_argument("--system", action="store_true",
                      help="synthesize cpu_top: the core plus both memories as block RAM")
    ap.add_argument("--program", type=Path, default=DEFAULT_PROGRAM,
                    help="instruction memory contents for --system (hex, one word per line)")
    args = ap.parse_args()

    s = summary(synthesize(args.design, args.target, args.harness, args.system, args.program))
    if args.json:
        print(json.dumps(s, indent=2))
    else:
        name = args.design + (" in timing_harness" if args.harness else " in cpu_top" if args.system else "")
        print(f"{name} ({args.target}): {s['cells']} cells, {s['flops']} flip-flops, "
              f"{s['luts']} LUTs, {s['lutram']} LUT-RAM, {s['bram']} BRAM, {s['carry']} carry")
        if s["logic_depth"] is not None:
            print(f"  logic depth: {s['logic_depth']} LUT levels, carry chains not counted (proxy, not Fmax)")
        for t, n in sorted(s["by_type"].items(), key=lambda kv: -kv[1]):
            print(f"  {t:24s} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
