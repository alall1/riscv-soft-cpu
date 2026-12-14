import cocotb

from models import NOP, load_hex
from utils import HEX_DIR, expect, settle

PROGRAM = HEX_DIR / "instrmem_test.mem"     # PROGRAM_FILE the runner builds with


@cocotb.test()
async def fetch(dut):
    words = load_hex(PROGRAM)
    # every loaded word, then the NOP fill after the program
    for i, exp in enumerate(words + [NOP]):
        dut.addr_i.value = 4 * i
        await settle()
        expect(dut.instr_o, exp, ctx=f"addr=0x{4 * i:x}")


@cocotb.test()
async def out_of_range_is_nop(dut):
    dut.addr_i.value = 4 * 64       # one past DEPTH
    await settle()
    expect(dut.instr_o, NOP, ctx="addr past DEPTH")
