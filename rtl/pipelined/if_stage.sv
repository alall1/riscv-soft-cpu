// IF: instruction fetch.
module if_stage (
    input  logic        clk_i,
    input  logic        rst_i,

    input  logic        pc_stall_i,         // from hazard unit

    input  logic [31:0] redirect_target_i,  // from EX
    input  logic        redirect_taken_i,   // from EX

    // instruction memory (outside the core)
    output logic [31:0] imem_addr_o,
    input  logic [31:0] imem_rdata_i,

    output logic [31:0] instr_o,
    output logic [31:0] pc_o,
    output logic [31:0] pc_plus_4_o,
    output logic        is_ebreak_o
);

    logic [31:0] pc_w;
    logic [31:0] pc_next_w;
    logic [31:0] pc_plus_4_w;

    pc u_pc (
        .clk_i     (clk_i),
        .rst_i     (rst_i),
        .stall_i   (pc_stall_i),
        .pc_next_i (pc_next_w),
        .pc_o      (pc_w)
    );

    adder u_pc_plus_4 (
        .a_i   (pc_w),
        .b_i   (32'h00000004),
        .sum_o (pc_plus_4_w)
    );

    mux32 u_pc_mux (
        .a_i   (pc_plus_4_w),
        .b_i   (redirect_target_i),
        .sel_i (redirect_taken_i),
        .y_o   (pc_next_w)
    );

    assign imem_addr_o = pc_w;
    assign instr_o     = imem_rdata_i;

    assign pc_o        = pc_w;
    assign pc_plus_4_o = pc_plus_4_w;
    assign is_ebreak_o = (instr_o == 32'h00100073);

endmodule
