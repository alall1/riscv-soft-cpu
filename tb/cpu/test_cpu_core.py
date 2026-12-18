"""Whole-program tests for cpu_core (single-cycle, pipelined or pipelined-fwd,
chosen by DESIGN).

Each program in tests/hex, and a set of random hazard-dense programs (progen.py),
is loaded into the instruction ROM and run until ebreak. The final data memory and
register file are compared against the RV32ISim reference model, and the cycle
count against the model's timing of this variant (models.expected_cycles), so a
hazard unit that stalls more than it must fails as well as one that stalls too
little. Known-good results from the original SV testbenches are checked as well.

Cycle counts of the hex programs are written to cycles.json in the build
directory; tb/compare_cycles.py tabulates them across the variants.
"""

import json
from pathlib import Path

import cocotb

from models import NOP, expected_cycles, load_hex, program_trace
from progen import random_program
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
    "fwd_alu_test":    {64: 0x1234_5678, 68: 0xFFFF_FFFD, 72: 0xFFFD_5A00, 76: 14, 80: 200,
                        84: 0x0234_5678},
    "fwd_load_test":   {64: 0xFFFF_FFFE, 68: 72, 72: 0x0F00_0F80, 76: 0xFFFF_FFFE,
                        80: 0x8000_0F80, 84: 2, 88: 0},
    "fwd_branch_test": {128: 15, 132: 0xFFFF_FFFC, 136: 0},
    "fwd_loop_test":   {0: sum(i * i for i in range(16)), 4: 0x0000_F51D},
    "redirect_shadow_test": {128: 0, 132: 0, 136: 0, 140: 7, 144: 0, 148: 0, 152: 0,
                             156: 63, 160: 10, 164: 0},
}

RANDOM_SEEDS = range(40)
CYCLES_FILE = Path("cycles.json")     # the simulation runs in the build directory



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


async def run_and_check(dut, name: str, words: list[int], known: dict[int, int]) -> int:
    await settle()     # let $readmemh in the ROM's initial block run first
    load_program(dut, words)
    clear_state(dut)

    ref, trace = program_trace(words)
    cycles = await run_program(dut, max_cycles=5000)
    dut._log.info("%s on %s: %d cycles, %d instructions, CPI %.2f",
                  name, design(), cycles, ref.retired, cycles / max(ref.retired, 1))

    paths = CORE_PATHS[design()]
    dmem = hier(dut, paths["dmem"])
    regs = hier(dut, paths["regs"])

    errors = []
    for addr, exp in known.items():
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
    exp_cycles = expected_cycles(trace, design())
    if cycles != exp_cycles:
        errors.append(f"{cycles} cycles, timing model expects {exp_cycles}")
    assert not errors, f"{name}: " + "; ".join(errors)
    return cycles


@cocotb.test()
@cocotb.parametrize(program=[cocotb.Param(p, name=p) for p in PROGRAMS])
async def program(dut, program):
    words = load_hex(HEX_DIR / f"{program}.mem")
    cycles = await run_and_check(dut, program, words, KNOWN_ANSWERS.get(program, {}))
    results = json.loads(CYCLES_FILE.read_text()) if CYCLES_FILE.exists() else {}
    results[program] = {"cycles": cycles, "instructions": program_trace(words)[0].retired}
    CYCLES_FILE.write_text(json.dumps(results, indent=2, sort_keys=True))


@cocotb.test()
async def random_programs(dut):
    """Random programs where almost every instruction depends on the one or two
    before it (see progen.py)."""
    for seed in RANDOM_SEEDS:
        await run_and_check(dut, f"random seed {seed}", random_program(seed), {})
