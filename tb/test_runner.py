"""pytest entry point: builds each DUT with Verilator and runs its cocotb tests.

    .venv/bin/pytest tb/test_runner.py -n auto      # everything (pytest-xdist optional)
    .venv/bin/pytest tb/test_runner.py -k pipelined # one design
    .venv/bin/pytest tb/test_runner.py -k alu       # one module
    WAVES=1 .venv/bin/pytest tb/test_runner.py -k cpu_top    # dump FST waveforms

Build directories and results land in sim_build/ (git-ignored).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from cocotb_tools.runner import get_runner

TB_DIR = Path(__file__).resolve().parent
REPO = TB_DIR.parent
RTL = REPO / "rtl"
HEX = REPO / "tests" / "hex"
BUILD = REPO / "sim_build"

BOTH = ("single-cycle", "pipelined")

# (toplevel, test module (relative to tb/), designs it runs on, extra parameters)
TESTS = [
    # leaf modules: run against each RTL tree that contains them
    ("adder",         "units.test_adder",         BOTH, {}),
    ("mux32",         "units.test_mux32",         BOTH, {}),
    ("alu",           "units.test_alu",           BOTH, {}),
    ("alu_control",   "units.test_alu_control",   BOTH, {}),
    ("control_unit",  "units.test_control_unit",  BOTH, {}),
    ("imm_generator", "units.test_imm_generator", BOTH, {}),
    ("instr_memory",  "units.test_instr_memory",  BOTH, {"PROGRAM_FILE": HEX / "instrmem_test.mem"}),
    ("data_memory",   "units.test_data_memory",   BOTH, {}),
    ("dmem_request",  "units.test_dmem_request",  BOTH, {}),
    ("load_extend",   "units.test_load_extend",   BOTH, {}),
    ("pc",            "units.test_pc",            BOTH, {}),
    ("reg_file",      "units.test_reg_file",      BOTH, {}),
    ("pc_next_logic", "units.test_pc_next_logic", ("single-cycle",), {}),
    # pipeline stages
    ("if_stage",  "pipelined.test_if_stage",  ("pipelined",), {}),
    ("id_stage",  "pipelined.test_id_stage",  ("pipelined",), {}),
    ("ex_stage",  "pipelined.test_ex_stage",  ("pipelined",), {}),
    ("wb_stage",  "pipelined.test_wb_stage",  ("pipelined",), {}),
    # whole core: every program in tests/hex vs. the reference model
    ("cpu_top",   "cpu.test_cpu_core",        BOTH, {}),
]


def rtl_sources(design: str) -> list[Path]:
    d = RTL / design
    pkg = d / "cpu_defs_pkg.sv"
    return [pkg] + sorted(p for p in d.glob("*.sv") if p != pkg)


def sv_param(value) -> str:
    return f'"{value}"' if isinstance(value, (str, Path)) else str(value)


CASES = [
    pytest.param(design, top, module, params, id=f"{design}-{top}")
    for top, module, designs, params in TESTS
    for design in designs
]


@pytest.mark.parametrize("design,toplevel,test_module,params", CASES)
def test_rtl(design: str, toplevel: str, test_module: str, params: dict) -> None:
    waves = bool(int(os.environ.get("WAVES", "0")))
    build_dir = BUILD / design / toplevel
    runner = get_runner("verilator")
    runner.build(
        sources=rtl_sources(design),
        hdl_toplevel=toplevel,
        build_dir=build_dir,
        parameters={k: sv_param(v) for k, v in params.items()},
        build_args=["-Wall", "-Wno-DECLFILENAME", "-Wno-UNUSEDPARAM"],
        timescale=("1ns", "1ps"),
        waves=waves,
    )
    runner.test(
        hdl_toplevel=toplevel,
        test_module=test_module,
        build_dir=build_dir,
        test_dir=build_dir,
        extra_env={"DESIGN": design, "PYTHONPATH": str(TB_DIR)},
        waves=waves,
    )


@pytest.mark.parametrize("top", ("cpu_core", "cpu_top"))
@pytest.mark.parametrize("design", BOTH)
def test_lint(design: str, top: str) -> None:
    """The core and its simulation top must lint clean with verilator -Wall."""
    cmd = ["verilator", "--lint-only", "-Wall", "--top-module", top,
           *map(str, rtl_sources(design))]
    res = subprocess.run(cmd, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


@pytest.mark.skipif(not (shutil.which("sv2v") and shutil.which("yosys")), reason="needs sv2v and yosys")
@pytest.mark.parametrize("design", BOTH)
def test_synth_not_pruned(design: str) -> None:
    """Synthesizing cpu_core alone must keep the datapath: at least the 31x32
    register file plus the PC in flops (the generic target has no RAM cells, so
    the register file becomes flops), and thousands of logic cells. Before the
    memories moved out of the core, Yosys reduced the pipelined core to 26 cells."""
    sys.path.insert(0, str(REPO / "syn"))
    import synth

    s = synth.summary(synth.synthesize(design, "generic"))
    assert s["flops"] >= 31 * 32 + 31, s
    assert s["cells"] >= 3000, s


@pytest.mark.skipif(not (shutil.which("sv2v") and shutil.which("yosys")), reason="needs sv2v and yosys")
@pytest.mark.parametrize("design", BOTH)
def test_synth_harness_keeps_core(design: str) -> None:
    """The timing harness must contain the whole core and nothing it can fold
    away: its flops are the core's plus 64 input, 1 reset, 103 output and 103
    signature flops, and its LUTs at least the core's. On Xilinx the core alone
    must have no I/O buffers (out-of-context area)."""
    sys.path.insert(0, str(REPO / "syn"))
    import synth

    core = synth.summary(synth.synthesize(design, "xilinx"))
    harness = synth.summary(synth.synthesize(design, "xilinx", harness=True))
    assert not any(t.endswith("BUF") for t in core["by_type"]), core["by_type"]
    assert harness["flops"] == core["flops"] + 64 + 1 + 103 + 103, (core, harness)
    assert harness["luts"] >= core["luts"], (core, harness)
    assert harness["lutram"] == core["lutram"], (core, harness)
    assert core["logic_depth"] and harness["logic_depth"], (core, harness)


@pytest.mark.skipif(not (shutil.which("sv2v") and shutil.which("yosys")), reason="needs sv2v and yosys")
@pytest.mark.parametrize("target,bram,per_memory", [("xilinx", "RAMB18E1", 1), ("ice40", "SB_RAM40_4K", 2)])
@pytest.mark.parametrize("design", BOTH)
def test_synth_memories_are_bram(design: str, target: str, bram: str, per_memory: int) -> None:
    """In cpu_top both memories must map to block RAM (64x32 is one RAMB18 on
    Xilinx, two 256x16 SB_RAM40_4K on iCE40), and none of the core's flops may
    be optimized away now that the program is in the design."""
    sys.path.insert(0, str(REPO / "syn"))
    import synth

    system = synth.summary(synth.synthesize(design, target, system=True))
    core = synth.summary(synth.synthesize(design, target))
    assert system["by_type"].get(bram, 0) == core["by_type"].get(bram, 0) + 2 * per_memory, system["by_type"]
    assert system["flops"] == core["flops"], (core, system)
