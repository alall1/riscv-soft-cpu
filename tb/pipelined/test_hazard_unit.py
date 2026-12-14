"""hazard_unit, in both builds (FORWARDING comes from the variant: pipelined or
pipelined-fwd). Exhaustive over a 4-register space and every enable, against a
model of each build's rules, plus named cases for each hazard kind.

Without forwarding, ID stalls on a producer in EX or MEM (WB is bypassed by the
register file). With forwarding, ID stalls only on a load in EX. A redirect
always wins: it flushes IF/ID and ID/EX and never stalls."""

import itertools

import cocotb

from utils import design, drive, expect_all, settle

FORWARDING = design() == "pipelined-fwd"
REGS = range(4)


def model(rs1, rs2, use1, use2, ex_rd, ex_we, ex_load, mem_rd, mem_we, redirect):
    def hazard(rs, use):
        if not use or rs == 0:
            return False
        if FORWARDING:
            return bool(ex_load and ex_we and ex_rd == rs)
        return bool((ex_we and ex_rd == rs) or (mem_we and mem_rd == rs))

    stall = hazard(rs1, use1) or hazard(rs2, use2)
    return {
        "pc_stall_o": int(stall and not redirect),
        "if_id_stall_o": int(stall and not redirect),
        "if_id_flush_o": int(redirect),
        "id_ex_flush_o": int(stall or redirect),
    }


def apply(dut, rs1, rs2, use1, use2, ex_rd, ex_we, ex_load, mem_rd, mem_we, redirect,
          wb_rd=0, wb_we=0):
    drive(dut, id_rs1_addr_i=rs1, id_rs2_addr_i=rs2, id_uses_rs1_i=use1, id_uses_rs2_i=use2,
          ex_rd_addr_i=ex_rd, ex_reg_write_i=ex_we, ex_mem_read_i=ex_load,
          mem_rd_addr_i=mem_rd, mem_reg_write_i=mem_we,
          wb_rd_addr_i=wb_rd, wb_reg_write_i=wb_we, redirect_taken_i=redirect)


@cocotb.test()
async def exhaustive(dut):
    stalls = 0
    for args in itertools.product(REGS, REGS, (0, 1), (0, 1), REGS, (0, 1), (0, 1),
                                  REGS, (0, 1), (0, 1)):
        rs1, rs2 = args[0], args[1]
        apply(dut, *args, wb_rd=rs1, wb_we=1)   # WB never matters (write-through register file)
        await settle()
        exp = model(*args)
        stalls += exp["pc_stall_o"]
        expect_all(dut, exp, ctx=f"{'fwd' if FORWARDING else 'stall'} {args}")
    assert stalls > 0


# desc, (rs1 rs2 use1 use2 ex_rd ex_we ex_load mem_rd mem_we redirect),
#       stall without forwarding, stall with forwarding
CASES = [
    ("ALU result in EX, read by rs1",     (5, 0, 1, 0, 5, 1, 0, 0, 0, 0), 1, 0),
    ("ALU result in EX, read by rs2",     (0, 5, 0, 1, 5, 1, 0, 0, 0, 0), 1, 0),
    ("ALU result in MEM",                 (5, 6, 1, 1, 0, 0, 0, 6, 1, 0), 1, 0),
    ("load in EX, read by rs1 (load-use)", (5, 0, 1, 0, 5, 1, 1, 0, 0, 0), 1, 1),
    ("load in EX, store data (rs2)",      (1, 5, 1, 1, 5, 1, 1, 0, 0, 0), 1, 1),
    ("load in MEM",                       (5, 0, 1, 0, 0, 0, 0, 5, 1, 0), 1, 0),
    ("load in EX, rs field not used",     (5, 5, 0, 0, 5, 1, 1, 0, 0, 0), 0, 0),
    ("load into x0, x0 read",             (0, 0, 1, 1, 0, 1, 1, 0, 1, 0), 0, 0),
    ("load in EX, other register",        (5, 6, 1, 1, 7, 1, 1, 0, 0, 0), 0, 0),
    ("load-use under a redirect",         (5, 0, 1, 0, 5, 1, 1, 0, 0, 1), 0, 0),
]


@cocotb.test()
async def named_cases(dut):
    for desc, args, stall_nofwd, stall_fwd in CASES:
        apply(dut, *args)
        await settle()
        stall = stall_fwd if FORWARDING else stall_nofwd
        redirect = args[-1]
        expect_all(dut, {"pc_stall_o": stall, "if_id_stall_o": stall,
                         "if_id_flush_o": redirect, "id_ex_flush_o": int(stall or redirect)},
                   ctx=desc)
