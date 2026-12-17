"""pytest entry point: builds each DUT with Verilator and runs its cocotb tests.

    .venv/bin/pytest tb/test_runner.py -n auto      # everything (pytest-xdist optional)
    .venv/bin/pytest tb/test_runner.py -k "pipelined-fwd"  # one variant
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

# Verilator's generated makefile runs helper scripts with whatever `python3` is
# first on PATH, under the PYTHONPATH cocotb sets for this interpreter. Put this
# interpreter's directory first, so a different system python3 (Homebrew links
# a newer one when another formula depends on it) cannot break the builds.
os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")

# Core variants: name -> (RTL folder, parameters of the top level). The two
# pipelined variants are the same RTL; FORWARDING switches the hazard handling.
VARIANTS = {
    "single-cycle":  ("single-cycle", {}),
    "pipelined":     ("pipelined", {}),
    "pipelined-fwd": ("pipelined", {"FORWARDING": 1}),
}
BOTH = ("single-cycle", "pipelined")    # one variant per RTL folder, for leaf modules
CORES = tuple(VARIANTS)

# (toplevel, test module (relative to tb/), variants it runs on, extra parameters).
# The variant's parameters are applied only to top levels that take FORWARDING.
HAS_FORWARDING_PARAM = {"cpu_top", "cpu_core", "hazard_unit"}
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
    ("hazard_unit",     "pipelined.test_hazard_unit",     ("pipelined", "pipelined-fwd"), {}),
    ("forwarding_unit", "pipelined.test_forwarding_unit", ("pipelined",), {}),
    # whole core: every program in tests/hex, plus random hazard-dense programs,
    # vs. the reference model (results and exact cycle counts)
    ("cpu_top",   "cpu.test_cpu_core",        CORES, {}),
]


def rtl_sources(variant: str) -> list[Path]:
    d = RTL / VARIANTS[variant][0]
    pkg = d / "cpu_defs_pkg.sv"
    return [pkg] + sorted(p for p in d.glob("*.sv") if p != pkg)


def sv_param(value) -> str:
    return f'"{value}"' if isinstance(value, (str, Path)) else str(value)


def top_params(variant: str, top: str, extra: dict | None = None) -> dict:
    params = dict(VARIANTS[variant][1]) if top in HAS_FORWARDING_PARAM else {}
    params.update(extra or {})
    return params


CASES = [
    pytest.param(design, top, module, top_params(design, top, params), id=f"{design}-{top}")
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
@pytest.mark.parametrize("design", CORES)
def test_lint(design: str, top: str) -> None:
    """The core and its simulation top must lint clean with verilator -Wall."""
    gparams = [f"-G{k}={v}" for k, v in top_params(design, top).items()]
    cmd = ["verilator", "--lint-only", "-Wall", "--top-module", top, *gparams,
           *map(str, rtl_sources(design))]
    res = subprocess.run(cmd, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


@pytest.mark.skipif(not (shutil.which("sv2v") and shutil.which("yosys")), reason="needs sv2v and yosys")
@pytest.mark.parametrize("design", CORES)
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
@pytest.mark.parametrize("design", CORES)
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
@pytest.mark.parametrize("design", CORES)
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


def test_hex_matches_asm() -> None:
    """Every tests/asm/*.s assembles (tb/rvasm.py) to its tests/hex/*.mem, so the
    hex files cannot drift from their sources. Regenerate with
    `python3 tb/rvasm.py tests/asm/*.s`."""
    sys.path.insert(0, str(TB_DIR))
    from rvasm import assemble, to_mem

    for src in sorted((REPO / "tests" / "asm").glob("*.s")):
        mem = HEX / f"{src.stem}.mem"
        expected = "".join(line.strip().lower() + "\n" for line in mem.read_text().splitlines() if line.strip())
        assert to_mem(assemble(src.read_text())) == expected, f"{mem.name} does not match {src.name}"


@pytest.mark.parametrize("program", ("fwd_loop_test", "checksum_test", "loadstore_test"))
@pytest.mark.parametrize("design", CORES)
def test_board_top(design: str, program: str) -> None:
    """The iCEBreaker top (rtl/board/icebreaker_top.sv), with the expected
    cycle count and store signature from the reference model as for a
    bitstream, must report every run as passing over its UART. A slow clock
    divider (10 clocks per UART bit) and a short power-on wait keep it fast."""
    sys.path.insert(0, str(REPO / "syn"))
    import board

    exp = board.expected(design, HEX / f"{program}.mem")
    cpb = 10
    build_dir = BUILD / design / f"icebreaker_top-{program}"
    params = {
        "PROGRAM_FILE": sv_param(HEX / f"{program}.mem"),
        "CLK_HZ": 115_200 * cpb, "BAUD": 115_200, "POR_BITS": 3, "REPORT_CLKS": 3000,
        "FORWARDING": VARIANTS[design][1].get("FORWARDING", 0),
        "EXP_CYCLES": exp["cycles"], "EXP_SIG": exp["signature"],
    }
    runner = get_runner("verilator")
    runner.build(
        sources=board.sources(design),
        hdl_toplevel="icebreaker_top",
        build_dir=build_dir,
        parameters={k: str(v) for k, v in params.items()},
        defines={d: 1 for d in board.defines(design)},
        build_args=["-Wall", "-Wno-DECLFILENAME", "-Wno-UNUSEDPARAM"],
        timescale=("1ns", "1ps"),
    )
    runner.test(
        hdl_toplevel="icebreaker_top",
        test_module="fpga.test_icebreaker_top",
        build_dir=build_dir,
        test_dir=build_dir,
        extra_env={"DESIGN": design, "PYTHONPATH": str(TB_DIR), "EXP_CYCLES": str(exp["cycles"]),
                   "EXP_SIG": str(exp["signature"]), "CLKS_PER_BIT": str(cpb)},
    )


@pytest.mark.skipif(not (shutil.which("sv2v") and shutil.which("yosys")), reason="needs sv2v and yosys")
@pytest.mark.parametrize("folder", ("single-cycle", "pipelined"))
def test_synth_rom_holds_program(folder: str, tmp_path: Path) -> None:
    """Synthesis must put the program in the instruction ROM, with NOPs after
    it. Yosys once let the simulation-only NOP fill override $readmemh, so the
    board ran a ROM of NOPs; this reads the ROM's init value back as Yosys
    sees it, through the same sv2v defines and program padding as syn/."""
    sys.path.insert(0, str(REPO / "syn"))
    sys.path.insert(0, str(TB_DIR))
    import json

    import synth
    from models import load_hex

    program = HEX / "fwd_loop_test.mem"
    words = load_hex(program)
    padded = synth.padded_program(program, tmp_path / "program.mem")
    verilog = tmp_path / "instr_memory.v"
    with verilog.open("w") as f:
        subprocess.run(["sv2v", "-DSYNTHESIS", str(RTL / folder / "instr_memory.sv")], stdout=f, check=True)
    netlist = tmp_path / "rom.json"
    subprocess.run(["yosys", "-q", "-p", f'read_verilog -defer {verilog}; '
                    f'chparam -set PROGRAM_FILE "{padded}" instr_memory; hierarchy -top instr_memory; '
                    f'proc; opt_clean; memory_collect; write_json {netlist}'], check=True)
    cells = json.loads(netlist.read_text())["modules"]["instr_memory"]["cells"]
    mem = next(c for c in cells.values() if c["type"].startswith("$mem"))
    init = int(mem["parameters"]["INIT"], 2)
    rom = [(init >> (32 * i)) & 0xFFFF_FFFF for i in range(int(mem["parameters"]["SIZE"], 2))]
    assert rom == words + [synth.NOP] * (len(rom) - len(words))
