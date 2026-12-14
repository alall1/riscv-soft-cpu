import cocotb

from models import DEFS as D
from utils import drive, expect_all, settle

# Columns: description, rs1, rs2, imm, pc, alu_src_imm, alu_src_pc, alu_ctrl, branch, jal, jalr,
#          expected (alu_result, redirect_target, redirect_taken)
VECTORS = [
    ("add",                   10,          7,           100,          32,   0, 0, D.ALU_ADD,  0, 0, 0, (17,          0,    0)),
    ("sub",                   10,          7,           100,          32,   0, 0, D.ALU_SUB,  0, 0, 0, (3,           0,    0)),
    ("and",                   0x0000_00F0, 0x0000_000F, 8,            64,   0, 0, D.ALU_AND,  0, 0, 0, (0x0000_0000, 0,    0)),
    ("or",                    0x0000_00F0, 0x0000_000F, 8,            64,   0, 0, D.ALU_OR,   0, 0, 0, (0x0000_00FF, 0,    0)),
    ("xor",                   0x0000_00F0, 0x0000_000F, 8,            64,   0, 0, D.ALU_XOR,  0, 0, 0, (0x0000_00FF, 0,    0)),
    ("sll",                   0x0000_0004, 0x0000_0003, 16,           100,  0, 0, D.ALU_SLL,  0, 0, 0, (0x0000_0020, 0,    0)),
    ("srl",                   0x8000_0000, 0x0000_0004, 16,           100,  0, 0, D.ALU_SRL,  0, 0, 0, (0x0800_0000, 0,    0)),
    ("sra",                   0x8000_0000, 0x0000_0004, 16,           100,  0, 0, D.ALU_SRA,  0, 0, 0, (0xF800_0000, 0,    0)),
    ("slt",                   0xFFFF_FFF0, 0x0000_0001, 20,           200,  0, 0, D.ALU_SLT,  0, 0, 0, (1,           0,    0)),
    ("sltu",                  0xFFFF_FFF0, 0x0000_0001, 20,           200,  0, 0, D.ALU_SLTU, 0, 0, 0, (0,           0,    0)),
    ("addi 25",               10,          123,         25,           300,  1, 0, D.ALU_ADD,  0, 0, 0, (35,          0,    0)),
    ("ori 15",                0x0000_00F0, 123,         0x0000_000F,  300,  1, 0, D.ALU_OR,   0, 0, 0, (0x0000_00FF, 0,    0)),
    ("slli 3",                0x0000_0004, 123,         3,            300,  1, 0, D.ALU_SLL,  0, 0, 0, (0x0000_0020, 0,    0)),
    ("srai 4",                0x8000_0000, 123,         4,            300,  1, 0, D.ALU_SRA,  0, 0, 0, (0xF800_0000, 0,    0)),
    ("lw/sw rs1 + imm",       100,         0,           12,           400,  1, 0, D.ALU_ADD,  0, 0, 0, (112,         0,    0)),
    ("lui 0x12345",           999,         888,         0x1234_5000,  500,  1, 0, D.ALU_LUI,  0, 0, 0, (0x1234_5000, 0,    0)),
    ("auipc 0x12",            999,         888,         0x0001_2000,  0x80, 1, 1, D.ALU_ADD,  0, 0, 0, (0x0001_2080, 0,    0)),
    ("beq taken",             50,          50,          16,           1000, 0, 0, D.ALU_BEQ,  1, 0, 0, (0,           1016, 1)),
    ("beq not taken",         50,          51,          16,           1000, 0, 0, D.ALU_BEQ,  1, 0, 0, (0,           0,    0)),
    ("bne -16 taken",         50,          51,          0xFFFF_FFF0,  1000, 0, 0, D.ALU_BNE,  1, 0, 0, (0,           984,  1)),
    ("blt taken",             0xFFFF_FFF0, 10,          20,           1000, 0, 0, D.ALU_BLT,  1, 0, 0, (0,           1020, 1)),
    ("bltu taken",            10,          0xFFFF_FFF0, 20,           1000, 0, 0, D.ALU_BLTU, 1, 0, 0, (0,           1020, 1)),
    ("bgeu not taken",        10,          0xFFFF_FFF0, 20,           1000, 0, 0, D.ALU_BGEU, 1, 0, 0, (0,           0,    0)),
    ("bge not taken",         50,          51,          24,           1000, 0, 0, D.ALU_BGE,  1, 0, 0, (0,           0,    0)),
    ("bge taken",             51,          50,          24,           1000, 0, 0, D.ALU_BGE,  1, 0, 0, (0,           1024, 1)),
    ("jal 40",                0,           0,           40,           2000, 1, 1, D.ALU_ADD,  0, 1, 0, (2040,        2040, 1)),
    ("jalr 12(rs1)",          3000,        0,           12,           2000, 1, 0, D.ALU_ADD,  0, 0, 1, (3012,        3012, 1)),
    ("jalr odd target",       3001,        0,           12,           2000, 1, 0, D.ALU_ADD,  0, 0, 1, (3013,        3012, 1)),
]


@cocotb.test()
async def execute(dut):
    for desc, rs1, rs2, imm, pc, src_imm, src_pc, ctrl, br, jal, jalr, exp in VECTORS:
        drive(dut, rs1_data_i=rs1, rs2_data_i=rs2, imm_i=imm, pc_i=pc,
              alu_src_imm_i=src_imm, alu_src_pc_i=src_pc, alu_ctrl_i=ctrl,
              branch_i=br, jal_i=jal, jalr_i=jalr)
        await settle()
        expect_all(dut, dict(zip(("alu_result_o", "redirect_target_o", "redirect_taken_o"), exp)),
                   ctx=desc)
