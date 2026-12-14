import cocotb

from models import DEFS as D
from utils import drive, expect, settle

# (alu_op, funct7, funct3, expected alu_ctrl)
VECTORS = [
    (D.ALUOP_ADD,   0b0000000, 0b000, D.ALU_ADD),     # default
    (D.ALUOP_RTYPE, 0b0000000, 0b000, D.ALU_ADD),
    (D.ALUOP_RTYPE, 0b0100000, 0b000, D.ALU_SUB),
    (D.ALUOP_ITYPE, 0b0100000, 0b000, D.ALU_ADD),     # addi ignores funct7
    (D.ALUOP_LOADS, 0b0100000, 0b000, D.ALU_ADD),
    (D.ALUOP_STYPE, 0b0100000, 0b000, D.ALU_ADD),
    (D.ALUOP_BTYPE, 0b0100000, 0b000, D.ALU_BEQ),
    (D.ALUOP_BTYPE, 0b0100000, 0b001, D.ALU_BNE),
    (D.ALUOP_BTYPE, 0b0100000, 0b100, D.ALU_BLT),
    (D.ALUOP_BTYPE, 0b0100000, 0b101, D.ALU_BGE),
    (D.ALUOP_BTYPE, 0b0100000, 0b110, D.ALU_BLTU),
    (D.ALUOP_BTYPE, 0b0100000, 0b111, D.ALU_BGEU),
    (D.ALUOP_JALR,  0b0100000, 0b111, D.ALU_ADD),
    (D.ALUOP_LUI,   0b0100000, 0b111, D.ALU_LUI),
]


@cocotb.test()
async def decode(dut):
    for alu_op, f7, f3, exp in VECTORS:
        drive(dut, alu_op_i=alu_op, funct7_i=f7, funct3_i=f3)
        await settle()
        expect(dut.alu_ctrl_o, exp, ctx=f"alu_op={alu_op} funct7={f7:07b} funct3={f3:03b}")
