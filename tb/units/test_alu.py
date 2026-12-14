import random

import cocotb

from models import DEFS as D, alu_model
from utils import drive, expect, settle

# (alu_ctrl, op_a, op_b, output checked, expected) - vectors from the original tb_alu.sv
VECTORS = [
    (D.ALU_ADD,  0x0000_0001, 0x0000_0003, "result_o", 0x0000_0004),
    (D.ALU_SUB,  0x0000_0001, 0x0000_0003, "result_o", 0xFFFF_FFFE),
    (D.ALU_AND,  0x0000_0001, 0x0000_0003, "result_o", 0x0000_0001),
    (D.ALU_OR,   0x0000_0001, 0x0000_0003, "result_o", 0x0000_0003),
    (D.ALU_XOR,  0x0000_0001, 0x0000_0003, "result_o", 0x0000_0002),
    (D.ALU_SLL,  0x0000_0001, 0x0000_0003, "result_o", 0x0000_0008),
    (D.ALU_SRL,  0xFFFF_FF11, 0x0000_0002, "result_o", 0x3FFF_FFC4),
    (D.ALU_SRA,  0xFFFF_FF11, 0x0000_0002, "result_o", 0xFFFF_FFC4),
    (D.ALU_SLT,  0x0000_0001, 0x0000_0003, "result_o", 0x0000_0001),
    (D.ALU_SLT,  0xFFFF_FFFE, 0x0000_0003, "result_o", 0x0000_0001),   # -2 < 3 (signed)
    (D.ALU_SLTU, 0xFFFF_FFFE, 0x0000_0003, "result_o", 0x0000_0000),
    (D.ALU_BEQ,  0xFFFF_FFFE, 0x0000_0001, "branch_cond_o", 0),
    (D.ALU_BNE,  0xFFFF_FFFE, 0x0000_0001, "branch_cond_o", 1),
    (D.ALU_BLT,  0xFFFF_FFFE, 0x0000_0001, "branch_cond_o", 1),
    (D.ALU_BGE,  0xFFFF_FFFE, 0x0000_0001, "branch_cond_o", 0),
    (D.ALU_BLTU, 0xFFFF_FFFE, 0x0000_0001, "branch_cond_o", 0),
    (D.ALU_BGEU, 0xFFFF_FFFE, 0x0000_0001, "branch_cond_o", 1),
    (D.ALU_LUI,  0xFFFF_FFFE, 0xFFFF_0000, "result_o", 0xFFFF_0000),
]

ALL_CTRLS = [v for k, v in vars(D).items() if k.startswith("ALU_")]


@cocotb.test()
async def directed(dut):
    for ctrl, a, b, out, exp in VECTORS:
        drive(dut, alu_ctrl_i=ctrl, op_a_i=a, op_b_i=b)
        await settle()
        expect(getattr(dut, out), exp, ctx=f"ctrl={ctrl} a=0x{a:x} b=0x{b:x}")


@cocotb.test()
async def random_vs_model(dut):
    rng = random.Random(1)
    corner = [0, 1, 0x7FFF_FFFF, 0x8000_0000, 0xFFFF_FFFF, 31, 32]
    for _ in range(2000):
        ctrl = rng.choice(ALL_CTRLS)
        a = rng.choice(corner) if rng.random() < 0.3 else rng.getrandbits(32)
        b = rng.choice(corner) if rng.random() < 0.3 else rng.getrandbits(32)
        drive(dut, alu_ctrl_i=ctrl, op_a_i=a, op_b_i=b)
        await settle()
        res, cond = alu_model(ctrl, a, b)
        ctx = f"ctrl={ctrl} a=0x{a:x} b=0x{b:x}"
        expect(dut.result_o, res, ctx=ctx)
        expect(dut.branch_cond_o, cond, ctx=ctx)
