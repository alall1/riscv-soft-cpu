"""data_memory: word-wide block RAM, byte write enables, one synchronous port (read or write)."""

import random

import cocotb

from utils import drive, expect, read_word, settle, start_clock, tick, write_word

DEPTH = 64


async def access(dut, addr, en=1, we=0, wdata=0):
    drive(dut, en_i=en, we_i=we, addr_i=addr, wdata_i=wdata)
    await tick(dut.clk_i)
    drive(dut, en_i=0, we_i=0)


@cocotb.test()
async def byte_enables_and_sync_read(dut):
    start_clock(dut.clk_i)
    drive(dut, en_i=0, we_i=0, addr_i=0, wdata_i=0)
    await settle()
    write_word(dut.mem_r, 8, 0xEEAA_BBFF)

    # read: data appears only after the clock edge
    drive(dut, en_i=1, addr_i=8)
    await settle()
    expect(dut.rdata_o, 0, ctx="no data before the edge")
    await access(dut, 8)
    expect(dut.rdata_o, 0xEEAA_BBFF, ctx="read after edge")

    # each byte enable writes only its lane
    for lane in range(4):
        await access(dut, 8, we=1 << lane, wdata=0x1122_3344)
    expect(read_word(dut.mem_r, 8), 0x1122_3344, what="mem[8]", ctx="four single-byte writes")

    await access(dut, 8, we=0b0011, wdata=0xAAAA_5555)
    expect(read_word(dut.mem_r, 8), 0x1122_5555, what="mem[8]", ctx="low half")
    await access(dut, 8, we=0b1100, wdata=0x6666_AAAA)
    expect(read_word(dut.mem_r, 8), 0x6666_5555, what="mem[8]", ctx="high half")

    # a write does not touch the read data
    await access(dut, 8)
    expect(dut.rdata_o, 0x6666_5555, ctx="read")
    await access(dut, 8, we=0b1111, wdata=0xDEAD_BEEF)
    expect(dut.rdata_o, 0x6666_5555, ctx="rdata_o holds across a write")
    expect(read_word(dut.mem_r, 8), 0xDEAD_BEEF, what="mem[8]", ctx="word write")

    # en_i low: no write, output holds
    drive(dut, en_i=0, we_i=0b1111, addr_i=12, wdata_i=0x0BAD_0BAD)
    await tick(dut.clk_i, 2)
    expect(read_word(dut.mem_r, 12), 0, what="mem[12]", ctx="write with en_i low")
    expect(dut.rdata_o, 0x6666_5555, ctx="output holds with en_i low")

    # address bits [1:0] are ignored (word access)
    await access(dut, 8 + 3)
    expect(dut.rdata_o, 0xDEAD_BEEF, ctx="addr 11 reads word 8")


@cocotb.test()
async def random_against_model(dut):
    start_clock(dut.clk_i)
    rng = random.Random(1)
    model = [0] * DEPTH
    for i in range(DEPTH):
        write_word(dut.mem_r, 4 * i, 0)
    last_read = None
    for _ in range(500):
        addr, we, wdata = 4 * rng.randrange(DEPTH), rng.randrange(16), rng.getrandbits(32)
        mask = sum(0xFF << (8 * b) for b in range(4) if we >> b & 1)
        if we == 0:
            last_read = model[addr >> 2]
        model[addr >> 2] = (model[addr >> 2] & ~mask) | (wdata & mask)
        await access(dut, addr, we=we, wdata=wdata)
        if last_read is not None:
            expect(dut.rdata_o, last_read, ctx=f"addr={addr} we={we:04b}")
        expect(read_word(dut.mem_r, addr), model[addr >> 2], what=f"mem[{addr}]")
