import random

import cocotb

from models import u32
from utils import drive, expect, settle

VECTORS = [
    (0, 4, 4),
    (12, 4, 16),
    (0xFFFF_FFFF, 1, 0),        # wrap-around
]


@cocotb.test()
async def directed(dut):
    for a, b, s in VECTORS:
        drive(dut, a_i=a, b_i=b)
        await settle()
        expect(dut.sum_o, s, ctx=f"a=0x{a:x} b=0x{b:x}")


@cocotb.test()
async def random_vs_model(dut):
    rng = random.Random(0)
    for _ in range(200):
        a, b = rng.getrandbits(32), rng.getrandbits(32)
        drive(dut, a_i=a, b_i=b)
        await settle()
        expect(dut.sum_o, u32(a + b), ctx=f"a=0x{a:x} b=0x{b:x}")
