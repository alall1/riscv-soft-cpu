import cocotb

from utils import expect, start_clock, tick


@cocotb.test()
async def reset_and_advance(dut):
    """The old tb_pc.sv only drove stimulus; this one checks the PC."""
    has_stall = hasattr(dut, "stall_i")     # pipelined PC only
    start_clock(dut.clk_i)
    if has_stall:
        dut.stall_i.value = 0

    dut.rst_i.value = 1
    dut.pc_next_i.value = 0x40
    await tick(dut.clk_i)
    expect(dut.pc_o, 0, ctx="reset")

    dut.rst_i.value = 0
    for nxt in (4, 8, 12):
        dut.pc_next_i.value = nxt
        await tick(dut.clk_i)
        expect(dut.pc_o, nxt, ctx=f"pc_next=0x{nxt:x}")

    if has_stall:
        dut.stall_i.value = 1
        dut.pc_next_i.value = 0x100
        await tick(dut.clk_i, 2)
        expect(dut.pc_o, 12, ctx="stall holds PC")

        dut.rst_i.value = 1
        await tick(dut.clk_i)
        expect(dut.pc_o, 0, ctx="reset wins over stall")
