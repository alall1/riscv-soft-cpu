"""load_extend: byte/half selection and sign/zero extension for every offset."""

import cocotb

from models import DEFS as D, sext
from utils import drive, expect, settle

OPS = {D.MEM_BYTE: (1, True), D.MEM_BYTE_U: (1, False), D.MEM_HALF: (2, True),
       D.MEM_HALF_U: (2, False), D.MEM_WORD: (4, False)}


@cocotb.test()
async def every_size_and_offset(dut):
    for word in (0x8899_AABB, 0x1122_7F80, 0xFFFF_0000):
        for op, (size, signed) in OPS.items():
            for off in range(0, 4, size):
                drive(dut, rdata_i=word, offset_i=off, mem_op_i=op)
                await settle()
                val = (word >> (8 * off)) & ((1 << (8 * size)) - 1)
                exp = sext(val, 8 * size) & 0xFFFF_FFFF if signed else val
                expect(dut.data_o, exp, ctx=f"word=0x{word:08x} op={op} off={off}")
