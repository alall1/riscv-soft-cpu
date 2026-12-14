import cocotb

from utils import drive, expect, settle

PC_PLUS_4 = 0x04
ALU_RESULT = 0x29       # JALR target, bit 0 must be cleared -> 0x28


@cocotb.test()
async def next_pc_select(dut):
    drive(dut, pc_plus_4_i=PC_PLUS_4, alu_result_i=ALU_RESULT)
    # (pc_plus_imm, branch, branch_cond, jal, jalr, expected pc_next, description)
    vectors = [
        (0x14, 0, 0, 0, 0, 0x04, "sequential"),
        (0x14, 0, 1, 0, 0, 0x04, "branch_cond without branch"),
        (0x14, 1, 0, 0, 0, 0x04, "branch not taken"),
        (0x14, 1, 1, 0, 0, 0x14, "branch taken"),
        (0x20, 1, 1, 0, 1, 0x28, "jalr (bit 0 cleared, wins over branch)"),
        (0x20, 1, 1, 1, 0, 0x20, "jal"),
    ]
    for imm_tgt, br, cond, jal, jalr, exp, desc in vectors:
        drive(dut, pc_plus_imm_i=imm_tgt, branch_i=br, branch_cond_i=cond, jal_i=jal, jalr_i=jalr)
        await settle()
        expect(dut.pc_next_o, exp, ctx=desc)
