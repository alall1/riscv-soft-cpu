import cocotb

from utils import design, drive, expect, settle, start_clock, tick


async def init(dut, check_zero: bool = True):
    """No reset port: registers start at zero from the initial block. State carries
    over between tests in the same simulation, so only the first test checks it."""
    start_clock(dut.clk_i)
    drive(dut, reg_write_i=0, rs1_addr_i=0, rs2_addr_i=1, rd_addr_i=0, rd_wdata_i=0x10)
    await tick(dut.clk_i)
    if check_zero:
        expect(dut.rs1_data_o, 0, ctx="initial x0")
        expect(dut.rs2_data_o, 0, ctx="initial x1")


@cocotb.test()
async def read_write(dut):
    await init(dut)

    # write to x0 is ignored
    dut.reg_write_i.value = 1
    await tick(dut.clk_i)
    expect(dut.rs1_data_o, 0, ctx="x0 stays zero")

    # write x1, read it back on port 2
    dut.rd_addr_i.value = 1
    await tick(dut.clk_i)
    expect(dut.rs2_data_o, 0x10, ctx="x1 written")

    # reg_write_i low: x2 must not change
    drive(dut, rd_addr_i=2, rs1_addr_i=2, reg_write_i=0)
    await tick(dut.clk_i)
    expect(dut.rs1_data_o, 0, ctx="x2 not written with reg_write_i=0")


@cocotb.test(skip=design() != "pipelined")
async def wb_bypass(dut):
    """Pipelined reg_file only: a read of the register being written returns the new
    data in the same cycle (the "half-cycle WB" bypass)."""
    await init(dut, check_zero=False)
    drive(dut, reg_write_i=1, rd_addr_i=5, rd_wdata_i=0xCAFE_F00D, rs1_addr_i=5, rs2_addr_i=5)
    await settle()
    expect(dut.rs1_data_o, 0xCAFE_F00D, ctx="bypass rs1 before the write edge")
    expect(dut.rs2_data_o, 0xCAFE_F00D, ctx="bypass rs2 before the write edge")

    # no bypass for x0
    drive(dut, rd_addr_i=0, rs1_addr_i=0)
    await settle()
    expect(dut.rs1_data_o, 0, ctx="no bypass for x0")

    # no bypass when reg_write_i is low
    drive(dut, reg_write_i=0, rd_addr_i=6, rs1_addr_i=6)
    await settle()
    expect(dut.rs1_data_o, 0, ctx="no bypass with reg_write_i=0")
