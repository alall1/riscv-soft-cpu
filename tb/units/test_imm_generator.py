import cocotb

from utils import expect, settle

# (instruction, expected immediate, description)
VECTORS = [
    (0x0000_0013, 0x0000_0000, "addi x0, x0, 0"),
    (0x0050_0013, 0x0000_0005, "addi x0, x0, 5"),
    (0xFFE0_0013, 0xFFFF_FFFE, "addi x0, x0, -2"),
    (0xFF80_2003, 0xFFFF_FFF8, "lw x0, -8(x0)"),
    (0xFE00_2823, 0xFFFF_FFF0, "sw x0, -16(x0)"),
    (0x0000_1463, 0x0000_0008, "bne x0, x0, 8"),
    (0x0180_006F, 0x0000_0018, "jal x0, 24"),
    (0x0180_0067, 0x0000_0018, "jalr x0, 24(x0)"),
    (0x1234_5037, 0x1234_5000, "lui x0, 0x12345"),
    (0x1234_5017, 0x1234_5000, "auipc x0, 0x12345"),
]


@cocotb.test()
async def immediates(dut):
    for instr, imm, desc in VECTORS:
        dut.instr_i.value = instr
        await settle()
        expect(dut.imm_o, imm, ctx=desc)
