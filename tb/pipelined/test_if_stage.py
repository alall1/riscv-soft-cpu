"""IF stage: the PC drives the (synchronous) instruction memory; stalls disable it."""

import cocotb

from utils import drive, expect_all, start_clock, tick


def fetching(pc: int, en: int = 1) -> dict[str, int]:
    return {"pc_o": pc, "imem_addr_o": pc, "pc_plus_4_o": pc + 4, "imem_en_o": en}


@cocotb.test()
async def fetch_redirect_stall(dut):
    start_clock(dut.clk_i)
    drive(dut, rst_i=1, pc_stall_i=0, redirect_target_i=20, redirect_taken_i=0)
    await tick(dut.clk_i)
    dut.rst_i.value = 0
    expect_all(dut, fetching(0), ctx="after reset")

    await tick(dut.clk_i)
    expect_all(dut, fetching(4), ctx="sequential")

    await tick(dut.clk_i)
    expect_all(dut, fetching(8), ctx="sequential")

    dut.redirect_taken_i.value = 1
    await tick(dut.clk_i)
    expect_all(dut, fetching(20), ctx="redirect to 20")

    dut.redirect_taken_i.value = 0
    await tick(dut.clk_i)
    expect_all(dut, fetching(24), ctx="sequential after redirect")

    dut.pc_stall_i.value = 1
    await tick(dut.clk_i)
    expect_all(dut, fetching(24, en=0), ctx="stall holds PC and disables imem")

    dut.pc_stall_i.value = 0
    await tick(dut.clk_i)
    expect_all(dut, fetching(28), ctx="released")
