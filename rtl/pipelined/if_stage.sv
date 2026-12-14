// IF: instruction fetch.
module if_stage #(
    parameter string PROGRAM_FILE = "program_file.mem"
) (
    input  logic        clk_i,
    input  logic        rst_i,

    input  logic        pc_stall_i,         // from hazard unit

    input  logic [31:0] redirect_target_i,  // from EX
    input  logic        redirect_taken_i,   // from EX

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

    instr_memory #(
        .PROGRAM_FILE (PROGRAM_FILE)
    ) u_instr_mem (
        .addr_i  (pc_w),
        .instr_o (instr_o)
    );

    assign pc_o        = pc_w;
    assign pc_plus_4_o = pc_plus_4_w;
    assign is_ebreak_o = (instr_o == 32'h00100073);

endmodule
