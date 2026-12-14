import cocotb

from utils import drive, expect, settle

# (alu_result, read_data, pc_plus_4, mem_to_reg, jump_write, expected rd_wdata, description)
VECTORS = [
    (0x1234_5678, 0xAABB_CCDD, 0x0000_0004, 0, 0, 0x1234_5678, "R-type writeback"),
    (0x0000_0020, 0xDEAD_BEEF, 0x0000_0008, 1, 0, 0xDEAD_BEEF, "load writeback"),
    (0x0000_0044, 0xCAFE_BABE, 0x0000_0104, 0, 1, 0x0000_0104, "jal writeback"),
    (0x0000_0088, 0xFEED_FACE, 0x0000_0204, 1, 1, 0x0000_0204, "jump overrides load data"),
    (0xFFFF_FFF0, 0x0000_000F, 0x0000_0304, 0, 0, 0xFFFF_FFF0, "negative ALU result writeback"),
    (0x1111_1111, 0x2222_2222, 0x3333_3333, 1, 0, 0x2222_2222, "mem_to_reg selects read_data"),
    (0x1111_1111, 0x2222_2222, 0x3333_3333, 0, 0, 0x1111_1111, "mem_to_reg selects alu_result"),
    (0x1111_1111, 0x2222_2222, 0x3333_3333, 0, 1, 0x3333_3333, "jump_write selects pc_plus_4"),
]


@cocotb.test()
async def writeback_select(dut):
    for alu, rd, pc4, m2r, jw, exp, desc in VECTORS:
        drive(dut, alu_result_i=alu, read_data_i=rd, pc_plus_4_i=pc4, mem_to_reg_i=m2r, jump_write_i=jw)
        await settle()
        expect(dut.rd_wdata_o, exp, ctx=desc)
