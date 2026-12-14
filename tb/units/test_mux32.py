import cocotb

from utils import drive, expect, settle


@cocotb.test()
async def select(dut):
    drive(dut, a_i=0x0000_0000, b_i=0xFFFF_FFFF)
    for sel, exp in [(0, 0x0000_0000), (1, 0xFFFF_FFFF)]:
        dut.sel_i.value = sel
        await settle()
        expect(dut.y_o, exp, ctx=f"sel={sel}")
