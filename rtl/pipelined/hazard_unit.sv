// Hazard unit: control-hazard flush and RAW-hazard stall (no forwarding).
// Priority: redirect flush > RAW stall > normal advance.
module hazard_unit (
    input  logic       redirect_taken_i,    // branch/jump taken in EX

    // instruction in ID
    input  logic [4:0] id_rs1_addr_i,
    input  logic [4:0] id_rs2_addr_i,
    input  logic       id_uses_rs1_i,
    input  logic       id_uses_rs2_i,

    // older instructions in EX / MEM / WB
    input  logic [4:0] ex_rd_addr_i,
    input  logic       ex_reg_write_i,

    input  logic [4:0] mem_rd_addr_i,
    input  logic       mem_reg_write_i,

    // unused while half-cycle WB is enabled; kept for the non-half-cycle-WB build
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic [4:0] wb_rd_addr_i,
    input  logic       wb_reg_write_i,
    /* verilator lint_on UNUSEDSIGNAL */

    output logic       if_id_flush_o,
    output logic       id_ex_flush_o,

    output logic       pc_stall_o,
    output logic       if_id_stall_o
);

    logic rs1_hazard_w;
    logic rs2_hazard_w;
    logic raw_stall_w;

    always_comb begin
        rs1_hazard_w = 1'b0;
        rs2_hazard_w = 1'b0;

        if (id_uses_rs1_i && (id_rs1_addr_i != 5'd0)) begin
            rs1_hazard_w =
                   (ex_reg_write_i  && (id_rs1_addr_i == ex_rd_addr_i))
                || (mem_reg_write_i && (id_rs1_addr_i == mem_rd_addr_i));
//              || (wb_reg_write_i  && (id_rs1_addr_i == wb_rd_addr_i));    // uncomment this line and remove semicolon above to disable half-cycle-WB
        end

        if (id_uses_rs2_i && (id_rs2_addr_i != 5'd0)) begin
            rs2_hazard_w =
                   (ex_reg_write_i  && (id_rs2_addr_i == ex_rd_addr_i))
                || (mem_reg_write_i && (id_rs2_addr_i == mem_rd_addr_i));
//              || (wb_reg_write_i  && (id_rs2_addr_i == wb_rd_addr_i));    // uncomment this line and remove semicolon above to disable half-cycle-WB
        end
    end

    assign raw_stall_w   = rs1_hazard_w || rs2_hazard_w;

    assign pc_stall_o    = raw_stall_w && !redirect_taken_i;
    assign if_id_stall_o = raw_stall_w && !redirect_taken_i;

    assign if_id_flush_o = redirect_taken_i;
    assign id_ex_flush_o = redirect_taken_i || raw_stall_w;

endmodule
