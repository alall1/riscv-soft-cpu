import cocotb

from models import DEFS as D
from utils import drive, expect_all, settle, start_clock, tick

# Register contents preloaded through the WB write port before decoding.
REGS = {1: 0x0000_0111, 2: 0x0000_0222, 3: 0xFFFF_FFF0, 4: 0x0000_0004,
        5: 0x8000_0000, 6: 0x0000_000F, 7: 0x1234_5678}

# Control outputs in the order of the CTRL column string below.
CTRL_FIELDS = ("reg_write_o", "alu_src_imm_o", "alu_src_pc_o", "mem_read_o", "mem_write_o",
               "mem_to_reg_o", "branch_o", "jal_o", "jalr_o", "jump_write_o")

# instr, description, rs1_data, rs2_data, rd_addr, imm, CTRL, alu_ctrl, mem_op (= funct3)
VECTORS = [
    (0x002081b3, "add x3, x1, x2", 0x00000111, 0x00000222,  3, 0x00000000, "1000000000", D.ALU_ADD, D.MEM_BYTE),
    (0x40208233, "sub x4, x1, x2", 0x00000111, 0x00000222,  4, 0x00000000, "1000000000", D.ALU_SUB, D.MEM_BYTE),
    (0x0060f2b3, "and x5, x1, x6", 0x00000111, 0x0000000f,  5, 0x00000000, "1000000000", D.ALU_AND, 0b111),
    (0x0060e333, "or x6, x1, x6", 0x00000111, 0x0000000f,  6, 0x00000000, "1000000000", D.ALU_OR, 0b110),
    (0x0060c3b3, "xor x7, x1, x6", 0x00000111, 0x0000000f,  7, 0x00000000, "1000000000", D.ALU_XOR, D.MEM_BYTE_U),
    (0x00409433, "sll x8, x1, x4", 0x00000111, 0x00000004,  8, 0x00000000, "1000000000", D.ALU_SLL, D.MEM_HALF),
    (0x0042d4b3, "srl x9, x5, x4", 0x80000000, 0x00000004,  9, 0x00000000, "1000000000", D.ALU_SRL, D.MEM_HALF_U),
    (0x4042d533, "sra x10, x5, x4", 0x80000000, 0x00000004, 10, 0x00000000, "1000000000", D.ALU_SRA, D.MEM_HALF_U),
    (0x0011a5b3, "slt x11, x3, x1", 0xfffffff0, 0x00000111, 11, 0x00000000, "1000000000", D.ALU_SLT, D.MEM_WORD),
    (0x0011b633, "sltu x12, x3, x1", 0xfffffff0, 0x00000111, 12, 0x00000000, "1000000000", D.ALU_SLTU, 0b011),
    (0x00a08693, "addi x13, x1, 10", 0x00000111, 0x00000000, 13, 0x0000000a, "1100000000", D.ALU_ADD, D.MEM_BYTE),
    (0xfff0c713, "xori x14, x1, -1", 0x00000111, 0x00000000, 14, 0xffffffff, "1100000000", D.ALU_XOR, D.MEM_BYTE_U),
    (0x0f00e793, "ori x15, x1, 240", 0x00000111, 0x00000000, 15, 0x000000f0, "1100000000", D.ALU_OR, 0b110),
    (0x0ff0f813, "andi x16, x1, 255", 0x00000111, 0x00000000, 16, 0x000000ff, "1100000000", D.ALU_AND, 0b111),
    (0x0001a893, "slti x17, x3, 0", 0xfffffff0, 0x00000000, 17, 0x00000000, "1100000000", D.ALU_SLT, D.MEM_WORD),
    (0xfff1b913, "sltiu x18, x3, -1", 0xfffffff0, 0x00000000, 18, 0xffffffff, "1100000000", D.ALU_SLTU, 0b011),
    (0x00331993, "slli x19, x6, 3", 0x0000000f, 0xfffffff0, 19, 0x00000003, "1100000000", D.ALU_SLL, D.MEM_HALF),
    (0x0032da13, "srli x20, x5, 3", 0x80000000, 0xfffffff0, 20, 0x00000003, "1100000000", D.ALU_SRL, D.MEM_HALF_U),
    (0x4032da93, "srai x21, x5, 3", 0x80000000, 0xfffffff0, 21, 0x00000403, "1100000000", D.ALU_SRA, D.MEM_HALF_U),
    (0xffe08b03, "lb x22, -2(x1)", 0x00000111, 0x00000000, 22, 0xfffffffe, "1101010000", D.ALU_ADD, D.MEM_BYTE),
    (0x00409b83, "lh x23, 4(x1)", 0x00000111, 0x00000004, 23, 0x00000004, "1101010000", D.ALU_ADD, D.MEM_HALF),
    (0x00812c03, "lw x24, 8(x2)", 0x00000222, 0x00000000, 24, 0x00000008, "1101010000", D.ALU_ADD, D.MEM_WORD),
    (0x00c14c83, "lbu x25, 12(x2)", 0x00000222, 0x00000000, 25, 0x0000000c, "1101010000", D.ALU_ADD, D.MEM_BYTE_U),
    (0x01015d03, "lhu x26, 16(x2)", 0x00000222, 0x00000000, 26, 0x00000010, "1101010000", D.ALU_ADD, D.MEM_HALF_U),
    (0x00710423, "sb x7, 8(x2)", 0x00000222, 0x12345678,  8, 0x00000008, "0100100000", D.ALU_ADD, D.MEM_BYTE),
    (0xfe309e23, "sh x3, -4(x1)", 0x00000111, 0xfffffff0, 28, 0xfffffffc, "0100100000", D.ALU_ADD, D.MEM_HALF),
    (0x00512a23, "sw x5, 20(x2)", 0x00000222, 0x80000000, 20, 0x00000014, "0100100000", D.ALU_ADD, D.MEM_WORD),
    (0x00208863, "beq x1, x2, 16", 0x00000111, 0x00000222, 16, 0x00000010, "0000001000", D.ALU_BEQ, D.MEM_BYTE),
    (0xfe209ce3, "bne x1, x2, -8", 0x00000111, 0x00000222, 25, 0xfffffff8, "0000001000", D.ALU_BNE, D.MEM_HALF),
    (0x0011c663, "blt x3, x1, 12", 0xfffffff0, 0x00000111, 12, 0x0000000c, "0000001000", D.ALU_BLT, D.MEM_BYTE_U),
    (0xfe30dae3, "bge x1, x3, -12", 0x00000111, 0xfffffff0, 21, 0xfffffff4, "0000001000", D.ALU_BGE, D.MEM_HALF_U),
    (0x0011ea63, "bltu x3, x1, 20", 0xfffffff0, 0x00000111, 20, 0x00000014, "0000001000", D.ALU_BLTU, 0b110),
    (0xfe30f8e3, "bgeu x1, x3, -16", 0x00000111, 0xfffffff0, 17, 0xfffffff0, "0000001000", D.ALU_BGEU, 0b111),
    (0x12345db7, "lui x27, 0x12345", 0x00000000, 0xfffffff0, 27, 0x12345000, "1100000000", D.ALU_LUI, D.MEM_HALF_U),
    (0x00012e17, "auipc x28, 0x00012", 0x00000222, 0x00000000, 28, 0x00012000, "1110000000", D.ALU_ADD, D.MEM_WORD),
    (0x00c00eef, "jal x29, 12", 0x00000000, 0x00000000, 29, 0x0000000c, "1000000101", D.ALU_ADD, D.MEM_BYTE),
    (0x00408f67, "jalr x30, 4(x1)", 0x00000111, 0x00000004, 30, 0x00000004, "1100000011", D.ALU_ADD, D.MEM_BYTE),
]


async def write_reg(dut, rd, data):
    drive(dut, wb_rd_addr_i=rd, wb_rd_wdata_i=data, wb_reg_write_i=1)
    await tick(dut.clk_i)
    dut.wb_reg_write_i.value = 0


@cocotb.test()
async def decode(dut):
    start_clock(dut.clk_i)
    drive(dut, rst_i=1, instr_i=0x0000_0013, wb_rd_wdata_i=0, wb_rd_addr_i=0, wb_reg_write_i=0)
    await tick(dut.clk_i)
    dut.rst_i.value = 0

    for rd, data in REGS.items():
        await write_reg(dut, rd, data)

    for instr, desc, rs1, rs2, rd, imm, ctrl, alu_ctrl, mem_op in VECTORS:
        dut.instr_i.value = instr
        await settle()
        expected = {
            "rs1_data_o": rs1, "rs2_data_o": rs2, "rd_addr_o": rd, "imm_o": imm,
            "rs1_addr_o": (instr >> 15) & 0x1F, "rs2_addr_o": (instr >> 20) & 0x1F,
            "alu_ctrl_o": alu_ctrl, "mem_op_o": mem_op,
            **{f: int(bit) for f, bit in zip(CTRL_FIELDS, ctrl)},
        }
        expect_all(dut, expected, ctx=desc)
