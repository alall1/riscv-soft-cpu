"""Helpers shared by the cocotb testbenches (clock/reset, checks, memory peeking)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Iterable

from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer

REPO = Path(__file__).resolve().parents[1]
RTL_DIR = REPO / "rtl"
HEX_DIR = REPO / "tests" / "hex"

CLK_PERIOD_NS = 10

# Hierarchical paths (from the cpu_top toplevel) of the state the tests inspect.
CORE_PATHS = {
    "single-cycle": {
        "imem": "u_instr_mem.mem_r",
        "dmem": "u_data_mem.mem_r",
        "regs": "u_core.u_reg_file.regs_r",
    },
    "pipelined": {
        "imem": "u_instr_mem.mem_r",
        "dmem": "u_data_mem.mem_r",
        "regs": "u_core.u_id_stage.u_reg_file.regs_r",
    },
}
CORE_PATHS["pipelined-fwd"] = CORE_PATHS["pipelined"]


def design() -> str:
    """Which core variant this simulation was built from ('single-cycle', 'pipelined'
    or 'pipelined-fwd')."""
    return os.environ.get("DESIGN", "single-cycle")


def hier(root: Any, path: str) -> Any:
    """Resolve a dotted hierarchical path below ``root``."""
    obj = root
    for part in path.split("."):
        obj = getattr(obj, part)
    return obj


# ---------------------------------------------------------------------------
# Timing
# ---------------------------------------------------------------------------
def start_clock(clk: Any, period_ns: int = CLK_PERIOD_NS) -> None:
    Clock(clk, period_ns, unit="ns").start()


async def settle(ns: int = 1) -> None:
    """Let combinational logic (and NBAs after a clock edge) propagate."""
    await Timer(ns, unit="ns")


async def tick(clk: Any, n: int = 1) -> None:
    """Advance ``n`` rising edges, then step 1 ns past the last one (like ``@(posedge clk); #1``)."""
    for _ in range(n):
        await RisingEdge(clk)
    await settle()


async def reset(dut: Any, cycles: int = 2, clk: str = "clk_i", rst: str = "rst_i") -> None:
    """Hold the synchronous active-high reset for ``cycles`` rising edges."""
    getattr(dut, rst).value = 1
    for _ in range(cycles):
        await RisingEdge(getattr(dut, clk))
    await settle()
    getattr(dut, rst).value = 0


# ---------------------------------------------------------------------------
# Driving and checking
# ---------------------------------------------------------------------------
def drive(dut: Any, **signals: int) -> None:
    """Assign several DUT inputs at once: ``drive(dut, a_i=1, b_i=2)``."""
    for name, value in signals.items():
        getattr(dut, name).value = value


def val(sig: Any) -> int:
    return int(sig.value)


def expect(sig_or_value: Any, expected: int, what: str = "", ctx: str = "") -> None:
    """Assert a signal (or int) equals ``expected``; report both in hex on failure."""
    actual = sig_or_value if isinstance(sig_or_value, int) else int(sig_or_value.value)
    name = what or getattr(sig_or_value, "_name", "value")
    prefix = f"{ctx}: " if ctx else ""
    assert actual == expected, f"{prefix}{name}=0x{actual:x} expected=0x{expected:x}"


def expect_all(dut: Any, expected: dict[str, int], ctx: str = "") -> None:
    """Check many outputs at once; reports every mismatch, not just the first."""
    errors = []
    for name, exp in expected.items():
        act = int(getattr(dut, name).value)
        if act != exp:
            errors.append(f"{name}=0x{act:x} expected=0x{exp:x}")
    assert not errors, f"{ctx}: " + ", ".join(errors)


# ---------------------------------------------------------------------------
# Memory / register-file peeking
# ---------------------------------------------------------------------------
def read_word(mem: Any, addr: int) -> int:
    """32-bit word at byte address ``addr`` (word aligned) of a word-wide memory array."""
    assert addr % 4 == 0, f"unaligned word address 0x{addr:x}"
    return int(mem[addr >> 2].value)


def write_word(mem: Any, addr: int, value: int) -> None:
    assert addr % 4 == 0, f"unaligned word address 0x{addr:x}"
    mem[addr >> 2].value = value


# ---------------------------------------------------------------------------
# Whole-program execution
# ---------------------------------------------------------------------------
async def run_program(dut: Any, max_cycles: int = 500) -> int:
    """Reset the core, run until ``debug_halt_o`` (ebreak), return cycles after reset.

    Same semantics as the old SV ``run_program`` task: the halt flag is sampled
    before each rising edge and every edge after reset is counted.
    """
    start_clock(dut.clk_i)
    await reset(dut)
    cycles = 0
    await ReadOnly()
    while not int(dut.debug_halt_o.value):
        if cycles >= max_cycles:
            raise TimeoutError(f"no ebreak within {max_cycles} cycles")
        await RisingEdge(dut.clk_i)
        await ReadOnly()
        cycles += 1
    return cycles
