// Forwarding unit (forwarding build only): picks the source of each operand of
// the instruction in ID for when it reaches EX, one cycle early.
//
// It sits in ID and its decision is registered in ID/EX, so the EX stage sees
// a ready-made mux select from a flop: no register-number compare sits in
// front of the ALU. This works because the pipeline is in order: the
// instruction now in EX will be in MEM when this one is in EX, and the one now
// in MEM will be in WB. If ID stalls, ID/EX takes a bubble (select FWD_NONE)
// and the decision is made again on the next cycle, against the new EX and MEM.
//
// An operand comes from the newest older instruction that writes its
// register: the one in EX now (FWD_MEM) before the one in MEM now (FWD_WB),
// else the register file read in ID. x0 is never forwarded; operands the
// instruction does not read are not forwarded.
//
// Never forwarded from MEM:
//   * a load: its data reaches the core only during MEM, too late for an EX
//     directly behind it; the hazard unit stalls that instruction one cycle,
//     after which the load is in WB (FWD_WB).
//   * a jal/jalr link: a jump redirects in EX and flushes the two instructions
//     behind it, so the next real instruction reaches EX after the jump has
//     written back. cpu_core therefore forwards only the ALU result from MEM.
// WB -> ID needs nothing here: the register file bypasses the write data.
module forwarding_unit
    import cpu_defs_pkg::*;
(
    // instruction in ID
    input  logic [4:0] id_rs1_addr_i,
    input  logic [4:0] id_rs2_addr_i,
    input  logic       id_uses_rs1_i,
    input  logic       id_uses_rs2_i,

    // instruction in EX (will be in MEM)
    input  logic [4:0] ex_rd_addr_i,
    input  logic       ex_reg_write_i,
    input  logic       ex_mem_read_i,       // load: not a MEM source

    // instruction in MEM (will be in WB)
    input  logic [4:0] mem_rd_addr_i,
    input  logic       mem_reg_write_i,

    // selects for the operand muxes in EX, registered in ID/EX
    output fwd_sel_t   rs1_sel_o,
    output fwd_sel_t   rs2_sel_o
);

    logic to_mem_w;     // EX result usable from MEM next cycle
    logic to_wb_w;      // MEM result usable from WB next cycle

    assign to_mem_w = ex_reg_write_i && !ex_mem_read_i && (ex_rd_addr_i != 5'd0);
    assign to_wb_w  = mem_reg_write_i && (mem_rd_addr_i != 5'd0);

    function automatic fwd_sel_t select(input logic [4:0] rs, input logic uses);
        if (uses && to_mem_w && (rs == ex_rd_addr_i)) begin
            return FWD_MEM;
        end else if (uses && to_wb_w && (rs == mem_rd_addr_i)) begin
            return FWD_WB;
        end
        return FWD_NONE;
    endfunction

    assign rs1_sel_o = select(id_rs1_addr_i, id_uses_rs1_i);
    assign rs2_sel_o = select(id_rs2_addr_i, id_uses_rs2_i);

endmodule
