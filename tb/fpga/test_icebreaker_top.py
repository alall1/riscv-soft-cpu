"""Board top (rtl/board/icebreaker_top.sv) in simulation, with a fast UART.

The expected cycle count and store signature are built in from the reference
model (syn/board.py), exactly as for a bitstream. The test lets the top run the
program several times and decodes its UART report: every run must pass, which
checks the board's cycle counter against the simulation's count
(utils.run_program) and its store signature against the model.

Environment (set by test_runner.test_board_top): EXP_CYCLES, EXP_SIG, CLKS_PER_BIT.
"""

import os
import re

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

CLK_NS = 10


async def uart_line(dut, clks_per_bit: int, max_chars: int = 200) -> str:
    """Receive characters from TX until a newline."""
    line = ""
    for _ in range(max_chars):
        await FallingEdge(dut.TX)                          # start bit
        await Timer(CLK_NS * clks_per_bit * 3 // 2, "ns")  # middle of bit 0
        byte = 0
        for i in range(8):
            byte |= int(dut.TX.value) << i
            await Timer(CLK_NS * clks_per_bit, "ns")
        assert int(dut.TX.value) == 1, "missing stop bit"
        ch = chr(byte)
        if ch == "\n":
            return line
        line += ch
    raise AssertionError(f"no newline in {max_chars} characters: {line!r}")


@cocotb.test()
async def runs_pass(dut):
    exp_cycles = int(os.environ["EXP_CYCLES"])
    exp_sig = int(os.environ["EXP_SIG"])
    cpb = int(os.environ["CLKS_PER_BIT"])
    cocotb.start_soon(Clock(dut.CLK, CLK_NS, "ns").start())
    dut.BTN_N.value = 1
    dut.RX.value = 1

    await uart_line(dut, cpb)                              # first report may be partial or before any run
    for _ in range(2):
        line = (await uart_line(dut, cpb)).strip()
        dut._log.info(line)
        m = re.fullmatch(r"runs=([0-9A-F]{8}) fails=([0-9A-F]{8}) cyc=([0-9A-F]{8})/([0-9A-F]{8}) "
                         r"sig=([0-9A-F]{8})/([0-9A-F]{8}) (PASS|FAIL|WAIT)", line)
        assert m, f"bad report {line!r}"
        runs, fails, cyc, ecyc, sig, esig = (int(g, 16) for g in m.groups()[:6])
        assert (ecyc, esig) == (exp_cycles, exp_sig), "expected values in the report differ from the build"
        assert runs >= 1 and fails == 0 and m.group(7) == "PASS", line
        assert cyc == exp_cycles and sig == exp_sig, line
    assert int(dut.LEDG_N.value) == 0 and int(dut.LEDR_N.value) == 1
    assert int(dut.LED3.value) == 1 and int(dut.LED4.value) == 1 and int(dut.LED5.value) == 0

    # the button clears the counters (checked while it is held: runs restart on release)
    dut.BTN_N.value = 0
    for _ in range(5):
        await RisingEdge(dut.CLK)
    await Timer(1, "ns")
    assert int(dut.LEDG_N.value) == 1, "runs not cleared"
    dut.BTN_N.value = 1
