// IF: instruction fetch.
//
// The PC register addresses the instruction memory. The memory is synchronous,
// so the instruction comes back on the next cycle, out of the RAM's own output
// register, which serves as the IF/ID instruction register (see if_id_reg).
// A stall holds both the PC and that output register (imem_en_o low).
module if_stage (
    input  logic        clk_i,
    input  logic        rst_i,

    input  logic        pc_stall_i,         // from hazard unit

    input  logic [31:0] redirect_target_i,  // from EX/MEM (registered EX decision)
    input  logic        redirect_taken_i,   // from EX/MEM

    // instruction memory (outside the core)
    output logic [31:0] imem_addr_o,
    output logic        imem_en_o,

    output logic [31:0] pc_o,
    output logic [31:0] pc_plus_4_o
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
    assign imem_en_o   = !pc_stall_i;

    assign pc_o        = pc_w;
    assign pc_plus_4_o = pc_plus_4_w;

endmodule
