import cocotb

from models import NOP, load_hex
from utils import HEX_DIR, drive, expect_all, settle, start_clock, tick

PROGRAM = load_hex(HEX_DIR / "instrmem_test.mem")


def imem(addr: int) -> int:
    idx = addr >> 2
    return PROGRAM[idx] if idx < len(PROGRAM) else NOP


async def respond(dut) -> None:
    """Act as the (combinational) instruction memory: answer imem_addr_o."""
    dut.imem_rdata_i.value = imem(int(dut.imem_addr_o.value))
    await settle()


def fetched(pc: int) -> dict[str, int]:
    return {"pc_o": pc, "imem_addr_o": pc, "pc_plus_4_o": pc + 4, "instr_o": imem(pc), "is_ebreak_o": 0}


async def step(dut, n: int = 1) -> None:
    await tick(dut.clk_i, n)
    await respond(dut)


@cocotb.test()
async def fetch_redirect_stall(dut):
    start_clock(dut.clk_i)
    drive(dut, rst_i=1, pc_stall_i=0, redirect_target_i=20, redirect_taken_i=0, imem_rdata_i=NOP)
    await step(dut)
    dut.rst_i.value = 0
    expect_all(dut, fetched(0), ctx="after reset")

    await step(dut)
    expect_all(dut, fetched(4), ctx="sequential")

    await step(dut)
    expect_all(dut, fetched(8), ctx="sequential")

    dut.redirect_taken_i.value = 1
    await step(dut)
    expect_all(dut, fetched(20), ctx="redirect to 20")

    dut.redirect_taken_i.value = 0
    await step(dut)
    expect_all(dut, fetched(24), ctx="sequential after redirect")

    # pc_stall_i holds the PC
    dut.pc_stall_i.value = 1
    await step(dut, 2)
    expect_all(dut, fetched(24), ctx="stalled")
    dut.pc_stall_i.value = 0
    await step(dut)
    expect_all(dut, fetched(28), ctx="released")


@cocotb.test()
async def ebreak_detect(dut):
    start_clock(dut.clk_i)
    drive(dut, rst_i=1, pc_stall_i=0, redirect_target_i=0, redirect_taken_i=0, imem_rdata_i=0x0010_0073)
    await tick(dut.clk_i)
    expect_all(dut, {"is_ebreak_o": 1, "instr_o": 0x0010_0073}, ctx="ebreak on imem_rdata_i")
