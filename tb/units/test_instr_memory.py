"""instr_memory: block-RAM ROM loaded from PROGRAM_FILE, synchronous read with enable."""

import cocotb

from models import NOP, load_hex
from utils import HEX_DIR, drive, expect, start_clock, tick

PROGRAM = HEX_DIR / "instrmem_test.mem"     # PROGRAM_FILE the runner builds with
DEPTH = 64


@cocotb.test()
async def fetch(dut):
    start_clock(dut.clk_i)
    words = load_hex(PROGRAM)
    # every loaded word, then the NOP fill after the program; data follows the edge
    for i, exp in enumerate(words + [NOP]):
        drive(dut, en_i=1, addr_i=4 * i)
        await tick(dut.clk_i)
        expect(dut.rdata_o, exp, ctx=f"addr=0x{4 * i:x}")


@cocotb.test()
async def enable_holds_output(dut):
    start_clock(dut.clk_i)
    words = load_hex(PROGRAM)
    drive(dut, en_i=1, addr_i=0)
    await tick(dut.clk_i)
    drive(dut, en_i=0, addr_i=4)
    await tick(dut.clk_i, 3)
    expect(dut.rdata_o, words[0], ctx="en_i low holds the last word")


@cocotb.test()
async def address_wraps(dut):
    start_clock(dut.clk_i)
    words = load_hex(PROGRAM)
    drive(dut, en_i=1, addr_i=4 * DEPTH + 4)    # one word past the end wraps to word 1
    await tick(dut.clk_i)
    expect(dut.rdata_o, words[1], ctx="addr past DEPTH wraps")
