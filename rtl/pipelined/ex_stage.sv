// EX: ALU, branch/jump resolution.
module ex_stage
    import cpu_defs_pkg::*;
(
    input  logic [31:0] rs1_data_i,
    input  logic [31:0] rs2_data_i,
    input  logic [31:0] imm_i,
    input  logic [31:0] pc_i,

    // control
    input  logic        alu_src_imm_i,      // operand B: 0 = rs2, 1 = imm
    input  logic        alu_src_pc_i,       // operand A: 0 = rs1, 1 = PC
    input  alu_ctrl_t   alu_ctrl_i,
    input  logic        branch_i,
    input  logic        jal_i,
    input  logic        jalr_i,

    output logic [31:0] alu_result_o,
    output logic [31:0] redirect_target_o,
    output logic        redirect_taken_o
);

    logic [31:0] alu_op_a_w;
    logic [31:0] alu_op_b_w;
    logic        branch_cond_w;
    logic [31:0] pc_plus_imm_w;

    mux32 u_alu_src_imm_mux (
        .a_i   (rs2_data_i),
        .b_i   (imm_i),
        .sel_i (alu_src_imm_i),
        .y_o   (alu_op_b_w)
    );

    mux32 u_alu_src_pc_mux (
        .a_i   (rs1_data_i),
        .b_i   (pc_i),
        .sel_i (alu_src_pc_i),
        .y_o   (alu_op_a_w)
    );

    alu u_alu (
        .alu_ctrl_i    (alu_ctrl_i),
        .op_a_i        (alu_op_a_w),
        .op_b_i        (alu_op_b_w),
        .result_o      (alu_result_o),
        .branch_cond_o (branch_cond_w)
    );

    adder u_pc_plus_imm (
        .a_i   (pc_i),
        .b_i   (imm_i),
        .sum_o (pc_plus_imm_w)
    );

    redirect_logic u_redirect_logic (
        .pc_plus_imm_i     (pc_plus_imm_w),
        .branch_i          (branch_i),
        .branch_cond_i     (branch_cond_w),
        .jal_i             (jal_i),
        .jalr_i            (jalr_i),
        .alu_result_i      (alu_result_o),
        .redirect_target_o (redirect_target_o),
        .redirect_taken_o  (redirect_taken_o)
    );

endmodule
