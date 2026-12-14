import cocotb

from models import DEFS as D
from utils import drive, expect, read_bytes, settle, start_clock, tick, write_bytes


@cocotb.test()
async def loads_and_stores(dut):
    start_clock(dut.clk_i)
    await settle()
    write_bytes(dut.mem_r, 0, [0xFF, 0xBB, 0xAA, 0xEE])
    drive(dut, mem_read_i=0, mem_write_i=0, mem_op_i=D.MEM_BYTE, addr_i=2, wdata_i=0xA000_AF0F)
    await tick(dut.clk_i)

    # loads (combinational read)
    dut.mem_read_i.value = 1
    for op, addr, exp, name in [
        (D.MEM_BYTE,   2, 0xFFFF_FFAA, "lb"),
        (D.MEM_BYTE_U, 2, 0x0000_00AA, "lbu"),
        (D.MEM_HALF,   2, 0xFFFF_EEAA, "lh"),
        (D.MEM_HALF_U, 2, 0x0000_EEAA, "lhu"),
        (D.MEM_WORD,   0, 0xEEAA_BBFF, "lw"),
    ]:
        drive(dut, mem_op_i=op, addr_i=addr)
        await settle()
        expect(dut.rdata_o, exp, ctx=name)

    # read data is zero when mem_read_i is low
    dut.mem_read_i.value = 0
    await settle()
    expect(dut.rdata_o, 0, ctx="mem_read_i=0")

    # stores (synchronous write)
    dut.mem_write_i.value = 1
    for op, addr, exp_bytes, name in [
        (D.MEM_BYTE, 2, {2: 0x0F}, "sb"),
        (D.MEM_HALF, 2, {2: 0x0F, 3: 0xAF}, "sh"),
        (D.MEM_WORD, 0, {0: 0x0F, 1: 0xAF, 2: 0x00, 3: 0xA0}, "sw"),
    ]:
        drive(dut, mem_op_i=op, addr_i=addr)
        await tick(dut.clk_i)
        mem = read_bytes(dut.mem_r, 0, 4)
        for a, b in exp_bytes.items():
            expect(mem[a], b, what=f"mem[{a}]", ctx=name)
