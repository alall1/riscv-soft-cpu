// WB: select register file write data.
module wb_stage (
    input  logic [31:0] alu_result_i,
    input  logic [31:0] read_data_i,
    input  logic [31:0] pc_plus_4_i,

    // control
    input  logic        mem_to_reg_i,
    input  logic        jump_write_i,

    output logic [31:0] rd_wdata_o
);

    logic [31:0] mem_or_alu_w;      // mem_to_reg mux output

    mux32 u_mem_to_reg_mux (
        .a_i   (alu_result_i),
        .b_i   (read_data_i),
        .sel_i (mem_to_reg_i),
        .y_o   (mem_or_alu_w)
    );

    mux32 u_jump_write_mux (
        .a_i   (mem_or_alu_w),
        .b_i   (pc_plus_4_i),
        .sel_i (jump_write_i),
        .y_o   (rd_wdata_o)
    );

endmodule
