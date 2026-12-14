"""pytest entry point: builds each DUT with Verilator and runs its cocotb tests.

    .venv/bin/pytest tb/test_runner.py -n auto      # everything (pytest-xdist optional)
    .venv/bin/pytest tb/test_runner.py -k pipelined # one design
    .venv/bin/pytest tb/test_runner.py -k alu       # one module
    WAVES=1 .venv/bin/pytest tb/test_runner.py -k cpu_core   # dump FST waveforms

Build directories and results land in sim_build/ (git-ignored).
"""

from __future__ import annotations

import os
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
    ("pc",            "units.test_pc",            BOTH, {}),
    ("reg_file",      "units.test_reg_file",      BOTH, {}),
    ("pc_next_logic", "units.test_pc_next_logic", ("single-cycle",), {}),
    # pipeline stages
    ("if_stage",  "pipelined.test_if_stage",  ("pipelined",), {"PROGRAM_FILE": HEX / "instrmem_test.mem"}),
    ("id_stage",  "pipelined.test_id_stage",  ("pipelined",), {}),
    ("ex_stage",  "pipelined.test_ex_stage",  ("pipelined",), {}),
    ("mem_stage", "pipelined.test_mem_stage", ("pipelined",), {}),
    ("wb_stage",  "pipelined.test_wb_stage",  ("pipelined",), {}),
    # whole core: every program in tests/hex vs. the reference model
    ("cpu_core",  "cpu.test_cpu_core",        BOTH, {}),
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


@pytest.mark.parametrize("design", BOTH)
def test_lint(design: str) -> None:
    """The full core must lint clean with verilator -Wall."""
    import subprocess

    cmd = ["verilator", "--lint-only", "-Wall", "--top-module", "cpu_core",
           *map(str, rtl_sources(design))]
    res = subprocess.run(cmd, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
