"""Board top (rtl/board/icebreaker_top.sv) in simulation, with a fast UART.

The top is built with a short table of the board suite (syn/board.py), exactly
as for a bitstream but with fewer cases. The test decodes its UART reports
while it runs through the table and past its wrap:

- clean build (FAULT_CASE < 0): every run passes, and every reported run's
  cycle count and signature equal that case's entry in expected.mem;
- fault build: a bit is flipped in every store of case FAULT_CASE, and the top
  must count exactly that case's runs as failed, name it as the first failing
  case, and show a signature that differs from the expected one.

Environment (set by test_runner.test_board_top): EXPECTED_FILE, N_CASES,
FAULT_CASE, CLKS_PER_BIT.
"""

import os
import re
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

CLK_NS = 10
REPORT = re.compile(r"runs=([0-9A-F]{8}) fails=([0-9A-F]{8}) case=([0-9A-F]{4}) cyc=([0-9A-F]{4})/([0-9A-F]{4}) "
                    r"sig=([0-9A-F]{8})/([0-9A-F]{8}) bad=([0-9A-F]{4}) (PASS|FAIL|WAIT)")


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


def runs_of_case(case: int, runs: int, n: int) -> int:
    """How many of runs 0 .. runs-1 ran this case."""
    return 0 if runs <= case else (runs - case + n - 1) // n


@cocotb.test()
async def suite_runs(dut):
    cpb = int(os.environ["CLKS_PER_BIT"])
    n = int(os.environ["N_CASES"])
    fault = int(os.environ["FAULT_CASE"])
    expected = [(int(l[:4], 16), int(l[4:], 16)) for l in Path(os.environ["EXPECTED_FILE"]).read_text().split()]
    assert len(expected) == n
    cocotb.start_soon(Clock(dut.CLK, CLK_NS, "ns").start())
    dut.BTN_N.value = 1
    dut.RX.value = 1

    await uart_line(dut, cpb)                              # first report may be partial or before any run
    runs = 0
    while runs < 2 * n + 2:                                # through the table, its wrap, and into the second pass
        line = (await uart_line(dut, cpb)).strip()
        dut._log.info(line)
        m = REPORT.fullmatch(line)
        assert m, f"bad report {line!r}"
        runs, fails, case, cyc, ecyc, sig, esig, bad = (int(g, 16) for g in m.groups()[:8])
        status = m.group(9)
        if runs == 0:
            continue
        assert case == (runs - 1) % n, f"case {case} after {runs} runs"
        if fault < 0:
            assert fails == 0 and bad == 0xFFFF and status == "PASS", line
            assert (cyc, sig) == expected[case] and (ecyc, esig) == expected[case], line
        else:
            exp_fails = runs_of_case(fault, runs, n)
            assert fails == exp_fails, f"{fails} failed runs, expected {exp_fails}: {line}"
            if exp_fails:
                assert bad == fault and status == "FAIL", line
                assert (ecyc, esig) == expected[fault] and sig != esig, line
            else:
                assert bad == 0xFFFF and status == "PASS", line
    # With no failures after 2n+2 runs, every case has run at least twice and matched its ROM entry.

    if fault < 0:
        assert int(dut.LEDG_N.value) == 0 and int(dut.LEDR_N.value) == 1
        assert int(dut.LED3.value) == 1 and int(dut.LED4.value) == 1 and int(dut.LED5.value) == 0
    else:
        assert int(dut.LEDG_N.value) == 1 and int(dut.LEDR_N.value) == 0
        assert int(dut.LED5.value) == 0

    # the button clears the counters and the failure (checked while it is held: runs restart on release)
    dut.BTN_N.value = 0
    for _ in range(5):
        await RisingEdge(dut.CLK)
    await Timer(1, "ns")
    assert int(dut.LEDG_N.value) == 1 and int(dut.LEDR_N.value) == 1, "counters not cleared"
    dut.BTN_N.value = 1
