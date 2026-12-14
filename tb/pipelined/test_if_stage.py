import cocotb

from models import load_hex, NOP
from utils import HEX_DIR, drive, expect_all, start_clock, tick

PROGRAM = load_hex(HEX_DIR / "instrmem_test.mem")


def imem(addr: int) -> int:
    idx = addr >> 2
    return PROGRAM[idx] if idx < len(PROGRAM) else NOP


def fetched(pc: int) -> dict[str, int]:
    return {"pc_o": pc, "pc_plus_4_o": pc + 4, "instr_o": imem(pc), "is_ebreak_o": 0}


@cocotb.test()
async def fetch_redirect_stall(dut):
    start_clock(dut.clk_i)
    drive(dut, rst_i=1, pc_stall_i=0, redirect_target_i=20, redirect_taken_i=0)
    await tick(dut.clk_i)
    dut.rst_i.value = 0
    expect_all(dut, fetched(0), ctx="after reset")

    await tick(dut.clk_i)
    expect_all(dut, fetched(4), ctx="sequential")

    await tick(dut.clk_i)
    expect_all(dut, fetched(8), ctx="sequential")

    dut.redirect_taken_i.value = 1
    await tick(dut.clk_i)
    expect_all(dut, fetched(20), ctx="redirect to 20")

    dut.redirect_taken_i.value = 0
    await tick(dut.clk_i)
    expect_all(dut, fetched(24), ctx="sequential after redirect")

    # new check (no equivalent in tb_if_stage.sv): pc_stall_i holds the PC
    dut.pc_stall_i.value = 1
    await tick(dut.clk_i, 2)
    expect_all(dut, fetched(24), ctx="stalled")
    dut.pc_stall_i.value = 0
    await tick(dut.clk_i)
    expect_all(dut, fetched(28), ctx="released")
