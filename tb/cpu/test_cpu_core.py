"""Whole-program tests for cpu_core (single-cycle or pipelined, chosen by DESIGN).

Each program in tests/hex is loaded into the instruction ROM, run until ebreak, and
the final data memory and register file are compared against the RV32ISim reference
model. Known-good results from the original SV testbenches are checked as well.
"""

import cocotb

from models import NOP, RV32ISim, load_hex
from utils import CORE_PATHS, HEX_DIR, design, hier, read_word, run_program, settle

PROGRAMS = sorted(p.stem for p in HEX_DIR.glob("*.mem") if p.stem != "instrmem_test")

# Hand-checked results: {program: {byte address: word}}. The first two are the checks
# from the old tb_cpu_core.sv files; the rest were cross-checked against the model.
KNOWN_ANSWERS = {
    "checksum_test":   {124: 0x0000_0003, 128: 0xFFFF_FF82, 132: 0x0000_0003},
    "rawhazard_test":  {64: 0x0000_0008},
    "branch_test":     {0: 0x0000_0001},
    "ctrlhazard_test": {64: 0x0000_000D, 68: 0x0000_0017, 72: 0x0000_002A},
    "itype_test":      {0: 0xFFFF_FFF8, 4: 0x0000_0001, 8: 0x0000_0001},
    "jump_test":       {0: 0x0000_0003, 4: 0x0000_0000},
    "loadstore_test":  {0: 0x0000_FD0F, 4: 0x0001_00F7},
    "nohazard_test":   {64: 0x0000_000F, 68: 0x0000_000D, 72: 0x0000_00F5},
    "rtype_test":      {0: 0xFFFF_FFFD, 4: 0x0000_0001, 8: 0x0000_0001},
    "utype_test":      {0: 0x1234_5000, 4: 0x1234_5004},
}


def load_program(dut, words):
    imem = hier(dut, CORE_PATHS[design()]["imem"])
    depth = len(imem)
    assert len(words) <= depth, f"program has {len(words)} words, ROM holds {depth}"
    for i, w in enumerate(words + [NOP] * (depth - len(words))):
        imem[i].value = w


def clear_state(dut):
    """Zero data memory and the register file. Neither is cleared by rst_i, and
    every program in this simulation runs on the same instance."""
    paths = CORE_PATHS[design()]
    for key in ("dmem", "regs"):
        arr = hier(dut, paths[key])
        for i in range(len(arr)):
            arr[i].value = 0


@cocotb.test()
@cocotb.parametrize(program=[cocotb.Param(p, name=p) for p in PROGRAMS])
async def program(dut, program):
    await settle()     # let $readmemh in the ROM's initial block run first
    words = load_hex(HEX_DIR / f"{program}.mem")
    load_program(dut, words)
    clear_state(dut)

    ref = RV32ISim(words).run()
    cycles = await run_program(dut, max_cycles=1000)
    dut._log.info("%s on %s: %d cycles, %d instructions, CPI %.2f",
                  program, design(), cycles, ref.retired, cycles / max(ref.retired, 1))

    paths = CORE_PATHS[design()]
    dmem = hier(dut, paths["dmem"])
    regs = hier(dut, paths["regs"])

    errors = []
    for addr, exp in KNOWN_ANSWERS.get(program, {}).items():
        act = read_word(dmem, addr)
        if act != exp:
            errors.append(f"known answer mem[{addr}]=0x{act:08x} expected=0x{exp:08x}")
    for addr in range(0, len(ref.dmem), 4):
        act, exp = read_word(dmem, addr), ref.word(addr)
        if act != exp:
            errors.append(f"mem[{addr}]=0x{act:08x} model=0x{exp:08x}")
    for r in range(32):
        act, exp = int(regs[r].value), ref.regs[r]
        if act != exp:
            errors.append(f"x{r}=0x{act:08x} model=0x{exp:08x}")
    assert not errors, f"{program}: " + "; ".join(errors)
