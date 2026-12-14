import cocotb

from models import DEFS as D
from utils import drive, expect, read_bytes, settle, start_clock, tick

BYTE, HALF, WORD, BYTE_U, HALF_U = D.MEM_BYTE, D.MEM_HALF, D.MEM_WORD, D.MEM_BYTE_U, D.MEM_HALF_U


async def write_mem(dut, addr, data, op):
    drive(dut, alu_result_i=addr, store_data_i=data, mem_op_i=op, mem_read_i=0, mem_write_i=1)
    await tick(dut.clk_i)
    dut.mem_write_i.value = 0


async def read_mem(dut, addr, op, expected):
    drive(dut, alu_result_i=addr, store_data_i=0, mem_op_i=op, mem_read_i=1, mem_write_i=0)
    await settle()
    expect(dut.read_data_o, expected, ctx=f"read addr={addr} op={op}")
    dut.mem_read_i.value = 0


def check_bytes(dut, addr, expected: bytes):
    actual = read_bytes(dut.u_data_mem.mem_r, addr, len(expected))
    assert actual == expected, f"mem[{addr}:{addr + len(expected)}]={actual.hex()} expected={expected.hex()}"


@cocotb.test()
async def loads_and_stores(dut):
    start_clock(dut.clk_i)
    drive(dut, alu_result_i=0, store_data_i=0, mem_read_i=0, mem_write_i=0, mem_op_i=WORD)
    await settle(10)

    await write_mem(dut, 0, 0x1234_5678, WORD)
    check_bytes(dut, 0, bytes([0x78, 0x56, 0x34, 0x12]))
    await read_mem(dut, 0, WORD, 0x1234_5678)
    await read_mem(dut, 0, BYTE, 0x0000_0078)
    await read_mem(dut, 0, BYTE_U, 0x0000_0078)
    await read_mem(dut, 1, HALF, 0x0000_3456)
    await read_mem(dut, 1, HALF_U, 0x0000_3456)

    await write_mem(dut, 8, 0xFFFF_FF80, BYTE)
    check_bytes(dut, 8, bytes([0x80]))
    await read_mem(dut, 8, BYTE, 0xFFFF_FF80)
    await read_mem(dut, 8, BYTE_U, 0x0000_0080)

    await write_mem(dut, 12, 0x0000_FF80, HALF)
    check_bytes(dut, 12, bytes([0x80, 0xFF]))
    await read_mem(dut, 12, HALF, 0xFFFF_FF80)
    await read_mem(dut, 12, HALF_U, 0x0000_FF80)

    await write_mem(dut, 16, 0x0000_7F80, HALF)
    check_bytes(dut, 16, bytes([0x80, 0x7F]))
    await read_mem(dut, 16, HALF, 0x0000_7F80)
    await read_mem(dut, 16, HALF_U, 0x0000_7F80)

    await write_mem(dut, 20, 0xDEAD_BEEF, WORD)
    await read_mem(dut, 20, WORD, 0xDEAD_BEEF)
    await read_mem(dut, 20, BYTE, 0xFFFF_FFEF)
    await read_mem(dut, 20, BYTE_U, 0x0000_00EF)
    await read_mem(dut, 22, HALF, 0xFFFF_DEAD)
    await read_mem(dut, 22, HALF_U, 0x0000_DEAD)

    await write_mem(dut, 20, 0x0000_00AA, BYTE)
    check_bytes(dut, 20, bytes([0xAA, 0xBE, 0xAD, 0xDE]))
    await read_mem(dut, 20, WORD, 0xDEAD_BEAA)

    await write_mem(dut, 24, 0x1122_3344, WORD)
    await read_mem(dut, 24, WORD, 0x1122_3344)

    # mem_write_i low: no write even with data and address driven across an edge
    drive(dut, alu_result_i=24, store_data_i=0xAABB_CCDD, mem_op_i=WORD, mem_read_i=0, mem_write_i=0)
    await tick(dut.clk_i)
    await read_mem(dut, 24, WORD, 0x1122_3344)

    await write_mem(dut, 28, 0x0000_1234, HALF)
    await read_mem(dut, 28, WORD, 0x0000_1234)

    await write_mem(dut, 30, 0x0000_ABCD, HALF)
    check_bytes(dut, 28, bytes([0x34, 0x12, 0xCD, 0xAB]))
    await read_mem(dut, 28, WORD, 0xABCD_1234)

    await write_mem(dut, 36, 0x0102_0304, WORD)
    await read_mem(dut, 36, WORD, 0x0102_0304)
    await read_mem(dut, 37, BYTE, 0x0000_0003)
    await read_mem(dut, 38, BYTE, 0x0000_0002)
    await read_mem(dut, 39, BYTE, 0x0000_0001)
