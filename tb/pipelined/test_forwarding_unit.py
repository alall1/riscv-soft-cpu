"""forwarding_unit: exhaustive over a 4-register space (x0-x3), every enable,
the load flag and the uses flags, against a model written from the rules, plus
named cases for each hazard kind.

The unit sits in ID and decides where each operand will come from once the
instruction reaches EX (its outputs are registered in ID/EX): from the
instruction now in EX (FWD_MEM next cycle) before the one now in MEM (FWD_WB
next cycle), never x0, never a load from MEM, never an operand the
instruction does not read."""

import itertools

import cocotb

from models import DEFS as D
from utils import drive, expect_all, settle

REGS = range(4)     # x0 plus three registers: enough for every match/mismatch pattern


def model(rs, uses, ex_rd, ex_we, ex_load, mem_rd, mem_we) -> int:
    if not uses or rs == 0:
        return D.FWD_NONE
    if ex_we and not ex_load and ex_rd == rs:
        return D.FWD_MEM
    if mem_we and mem_rd == rs:
        return D.FWD_WB
    return D.FWD_NONE


def apply(dut, rs1, rs2, use1, use2, ex_rd, ex_we, ex_load, mem_rd, mem_we):
    drive(dut, id_rs1_addr_i=rs1, id_rs2_addr_i=rs2, id_uses_rs1_i=use1, id_uses_rs2_i=use2,
          ex_rd_addr_i=ex_rd, ex_reg_write_i=ex_we, ex_mem_read_i=ex_load,
          mem_rd_addr_i=mem_rd, mem_reg_write_i=mem_we)


@cocotb.test()
async def exhaustive(dut):
    seen = set()
    for rs1, rs2, use1, use2, ex_rd, ex_we, ex_load, mem_rd, mem_we in itertools.product(
            REGS, REGS, (0, 1), (0, 1), REGS, (0, 1), (0, 1), REGS, (0, 1)):
        apply(dut, rs1, rs2, use1, use2, ex_rd, ex_we, ex_load, mem_rd, mem_we)
        await settle()
        exp1 = model(rs1, use1, ex_rd, ex_we, ex_load, mem_rd, mem_we)
        exp2 = model(rs2, use2, ex_rd, ex_we, ex_load, mem_rd, mem_we)
        seen.update((exp1, exp2))
        expect_all(dut, {"rs1_sel_o": exp1, "rs2_sel_o": exp2},
                   ctx=f"rs1=x{rs1}/{use1} rs2=x{rs2}/{use2} ex: x{ex_rd} we={ex_we} "
                       f"load={ex_load} mem: x{mem_rd} we={mem_we}")
    assert seen == {D.FWD_NONE, D.FWD_MEM, D.FWD_WB}


# Named cases, so a failure reads as the hazard it breaks.
# desc, (rs1 rs2 use1 use2 ex_rd ex_we ex_load mem_rd mem_we), (rs1_sel, rs2_sel)
CASES = [
    ("distance 1 (EX->EX): rs1",              (5, 6, 1, 1, 5, 1, 0, 0, 0),   ("FWD_MEM", "FWD_NONE")),
    ("distance 2 (MEM->EX): rs2",             (5, 6, 1, 1, 0, 0, 0, 6, 1),   ("FWD_NONE", "FWD_WB")),
    ("rs1 at distance 1, rs2 at distance 2",  (5, 6, 1, 1, 5, 1, 0, 6, 1),   ("FWD_MEM", "FWD_WB")),
    ("both operands the same register",       (7, 7, 1, 1, 7, 1, 0, 0, 0),   ("FWD_MEM", "FWD_MEM")),
    ("written at distance 1 and 2: newest",   (9, 9, 1, 1, 9, 1, 0, 9, 1),   ("FWD_MEM", "FWD_MEM")),
    ("load at distance 1 is not a source",    (3, 4, 1, 1, 3, 1, 1, 0, 0),   ("FWD_NONE", "FWD_NONE")),
    ("load at distance 2 comes from WB",      (8, 0, 1, 0, 0, 0, 0, 8, 1),   ("FWD_WB", "FWD_NONE")),
    ("x0 written at distance 1 and 2",        (0, 0, 1, 1, 0, 1, 0, 0, 1),   ("FWD_NONE", "FWD_NONE")),
    ("no write enable",                       (5, 5, 1, 1, 5, 0, 0, 5, 0),   ("FWD_NONE", "FWD_NONE")),
    ("rs fields not read (lui, jal, ...)",    (5, 6, 0, 0, 5, 1, 0, 6, 1),   ("FWD_NONE", "FWD_NONE")),
    ("I-type: rs2 field is immediate bits",   (5, 6, 1, 0, 1, 1, 0, 6, 1),   ("FWD_NONE", "FWD_NONE")),
    ("register 31",                           (31, 30, 1, 1, 31, 1, 0, 30, 1), ("FWD_MEM", "FWD_WB")),
]


@cocotb.test()
async def named_cases(dut):
    for desc, args, (e1, e2) in CASES:
        apply(dut, *args)
        await settle()
        expect_all(dut, {"rs1_sel_o": getattr(D, e1), "rs2_sel_o": getattr(D, e2)}, ctx=desc)
