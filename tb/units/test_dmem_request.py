"""dmem_request: byte enables and lane-replicated store data for every size and offset."""

import cocotb

from models import DEFS as D
from utils import drive, expect_all, settle

SIZE = {D.MEM_BYTE: 1, D.MEM_BYTE_U: 1, D.MEM_HALF: 2, D.MEM_HALF_U: 2, D.MEM_WORD: 4}


@cocotb.test()
async def every_size_and_offset(dut):
    rs2 = 0x8899_AABB
    for op, size in SIZE.items():
        for off in range(0, 4, size):               # aligned offsets only
            addr = 0x40 + off
            for rd, wr in ((1, 0), (0, 1), (0, 0)):
                drive(dut, clk_i=0, addr_i=addr, store_data_i=rs2, mem_read_i=rd, mem_write_i=wr, mem_op_i=op)
                await settle()
                we = ((1 << size) - 1) << off if wr else 0
                exp = {"dmem_addr_o": addr, "dmem_en_o": rd | wr, "dmem_we_o": we}
                if wr:
                    # the byte enables pick the lanes; the store data must be in them
                    wdata = int(dut.dmem_wdata_o.value)
                    lanes = (wdata >> (8 * off)) & ((1 << (8 * size)) - 1)
                    assert lanes == rs2 & ((1 << (8 * size)) - 1), \
                        f"op={op} off={off}: wdata=0x{wdata:08x} lanes=0x{lanes:x}"
                expect_all(dut, exp, ctx=f"op={op} off={off} rd={rd} wr={wr}")
