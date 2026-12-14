import cocotb

from models import DEFS as D
from utils import expect_all, settle

FIELDS = ("reg_write_o", "alu_src_imm_o", "alu_src_pc_o", "mem_read_o", "mem_write_o",
          "mem_to_reg_o", "branch_o", "jal_o", "jalr_o", "jump_write_o", "alu_op_o")

# opcode: (control outputs in FIELDS order, (uses_rs1, uses_rs2))
TRUTH_TABLE = {
    0b0000000:      ((0, 0, 0, 0, 0, 0, 0, 0, 0, 0, D.ALUOP_ADD),   (0, 0)),  # invalid
    D.OPCODE_RTYPE: ((1, 0, 0, 0, 0, 0, 0, 0, 0, 0, D.ALUOP_RTYPE), (1, 1)),
    D.OPCODE_ITYPE: ((1, 1, 0, 0, 0, 0, 0, 0, 0, 0, D.ALUOP_ITYPE), (1, 0)),
    D.OPCODE_LOADS: ((1, 1, 0, 1, 0, 1, 0, 0, 0, 0, D.ALUOP_LOADS), (1, 0)),
    D.OPCODE_STYPE: ((0, 1, 0, 0, 1, 0, 0, 0, 0, 0, D.ALUOP_STYPE), (1, 1)),
    D.OPCODE_BTYPE: ((0, 0, 0, 0, 0, 0, 1, 0, 0, 0, D.ALUOP_BTYPE), (1, 1)),
    D.OPCODE_JAL:   ((1, 0, 0, 0, 0, 0, 0, 1, 0, 1, D.ALUOP_ADD),   (0, 0)),
    D.OPCODE_JALR:  ((1, 1, 0, 0, 0, 0, 0, 0, 1, 1, D.ALUOP_JALR),  (1, 0)),
    D.OPCODE_LUI:   ((1, 1, 0, 0, 0, 0, 0, 0, 0, 0, D.ALUOP_LUI),   (0, 0)),
    D.OPCODE_AUIPC: ((1, 1, 1, 0, 0, 0, 0, 0, 0, 0, D.ALUOP_ADD),   (0, 0)),
    D.OPCODE_EBREAK: ((0, 0, 0, 0, 0, 0, 0, 0, 0, 0, D.ALUOP_ADD),  (0, 0)),
}


@cocotb.test()
async def truth_table(dut):
    has_uses = hasattr(dut, "uses_rs1_o")       # pipelined control unit only
    for opcode, (ctrl, uses) in TRUTH_TABLE.items():
        dut.opcode_i.value = opcode
        await settle()
        expected = dict(zip(FIELDS, ctrl))
        if has_uses:
            expected.update(uses_rs1_o=uses[0], uses_rs2_o=uses[1])
        expect_all(dut, expected, ctx=f"opcode={opcode:07b}")
