// 5-stage pipelined RV32I core (IF, ID, EX, MEM, WB).
// Branches/jumps resolve in EX; RAW hazards stall in ID (no forwarding);
// the register file bypasses WB -> ID ("half-cycle WB").
//
// Instruction and data memories live outside the core (see cpu_top.sv) and are
// reached through the imem_* / dmem_* ports, so that synthesizing cpu_core alone
// gives the real area/timing of the core. Both memories are read combinationally.
module cpu_core
    import cpu_defs_pkg::*;
(
    input  logic        clk_i,
    input  logic        rst_i,

    // instruction memory (IF stage)
    output logic [31:0] imem_addr_o,    // byte address (PC)
    input  logic [31:0] imem_rdata_i,   // instruction at imem_addr_o

    // data memory (MEM stage)
    output logic [31:0] dmem_addr_o,    // byte address
    output logic        dmem_read_o,
    output logic        dmem_write_o,
    output mem_op_t     dmem_op_o,      // access size / signedness (funct3)
    output logic [31:0] dmem_wdata_o,
    input  logic [31:0] dmem_rdata_i,   // sign/zero-extended load data

    output logic        debug_halt_o    // ebreak reached WB
);

    // ------------------------------------------------------------------
    // Hazard unit
    // ------------------------------------------------------------------
    logic        if_id_flush_w;
    logic        id_ex_flush_w;
    logic        pc_stall_w;
    logic        if_id_stall_w;

    // ------------------------------------------------------------------
    // IF
    // ------------------------------------------------------------------
    logic [31:0] if_instr_w;
    logic [31:0] if_pc_w;
    logic [31:0] if_pc_plus_4_w;
    logic        if_is_ebreak_w;

    // ------------------------------------------------------------------
    // ID
    // ------------------------------------------------------------------
    logic [31:0] id_instr_w;
    logic [31:0] id_pc_w;
    logic [31:0] id_pc_plus_4_w;
    logic        id_is_ebreak_w;

    logic [4:0]  id_rs1_addr_w;
    logic [4:0]  id_rs2_addr_w;
    logic        id_uses_rs1_w;
    logic        id_uses_rs2_w;

    logic [31:0] id_rs1_data_w;
    logic [31:0] id_rs2_data_w;
    logic [4:0]  id_rd_addr_w;
    logic [31:0] id_imm_w;

    logic        id_reg_write_w;
    logic        id_alu_src_imm_w;
    logic        id_alu_src_pc_w;
    logic        id_mem_read_w;
    logic        id_mem_write_w;
    logic        id_mem_to_reg_w;
    logic        id_branch_w;
    logic        id_jal_w;
    logic        id_jalr_w;
    logic        id_jump_write_w;
    alu_ctrl_t   id_alu_ctrl_w;
    mem_op_t     id_mem_op_w;

    // ------------------------------------------------------------------
    // EX
    // ------------------------------------------------------------------
    logic [31:0] ex_rs1_data_w;
    logic [31:0] ex_rs2_data_w;
    logic [4:0]  ex_rd_addr_w;
    logic [31:0] ex_imm_w;
    logic [31:0] ex_pc_w;
    logic [31:0] ex_pc_plus_4_w;
    logic        ex_is_ebreak_w;

    logic        ex_reg_write_w;
    logic        ex_alu_src_imm_w;
    logic        ex_alu_src_pc_w;
    logic        ex_mem_read_w;
    logic        ex_mem_write_w;
    logic        ex_mem_to_reg_w;
    logic        ex_branch_w;
    logic        ex_jal_w;
    logic        ex_jalr_w;
    logic        ex_jump_write_w;
    alu_ctrl_t   ex_alu_ctrl_w;
    mem_op_t     ex_mem_op_w;

    logic [31:0] ex_alu_result_w;
    logic [31:0] ex_redirect_target_w;
    logic        ex_redirect_taken_w;

    // ------------------------------------------------------------------
    // MEM
    // ------------------------------------------------------------------
    logic [31:0] mem_alu_result_w;
    logic [31:0] mem_store_data_w;
    logic [31:0] mem_pc_plus_4_w;
    logic [4:0]  mem_rd_addr_w;
    logic        mem_is_ebreak_w;

    logic        mem_reg_write_w;
    logic        mem_mem_read_w;
    logic        mem_mem_write_w;
    logic        mem_mem_to_reg_w;
    logic        mem_jump_write_w;
    mem_op_t     mem_mem_op_w;

    logic [31:0] mem_read_data_w;

    // ------------------------------------------------------------------
    // WB
    // ------------------------------------------------------------------
    logic [31:0] wb_alu_result_w;
    logic [31:0] wb_read_data_w;
    logic [31:0] wb_pc_plus_4_w;
    logic [4:0]  wb_rd_addr_w;
    logic        wb_is_ebreak_w;

    logic        wb_reg_write_w;
    logic        wb_mem_to_reg_w;
    logic        wb_jump_write_w;

    logic [31:0] wb_rd_wdata_w;

    // ==================================================================
    // IF
    // ==================================================================
    if_stage u_if_stage (
        .clk_i             (clk_i),
        .rst_i             (rst_i),
        .pc_stall_i        (pc_stall_w),
        .redirect_target_i (ex_redirect_target_w),
        .redirect_taken_i  (ex_redirect_taken_w),
        .imem_addr_o       (imem_addr_o),
        .imem_rdata_i      (imem_rdata_i),
        .instr_o           (if_instr_w),
        .pc_o              (if_pc_w),
        .pc_plus_4_o       (if_pc_plus_4_w),
        .is_ebreak_o       (if_is_ebreak_w)
    );

    if_id_reg u_if_id_reg (
        .clk_i          (clk_i),
        .rst_i          (rst_i),
        .flush_i        (if_id_flush_w),
        .stall_i        (if_id_stall_w),
        .if_instr_i     (if_instr_w),
        .if_pc_i        (if_pc_w),
        .if_pc_plus_4_i (if_pc_plus_4_w),
        .if_is_ebreak_i (if_is_ebreak_w),
        .id_instr_o     (id_instr_w),
        .id_pc_o        (id_pc_w),
        .id_pc_plus_4_o (id_pc_plus_4_w),
        .id_is_ebreak_o (id_is_ebreak_w)
    );

    // ==================================================================
    // ID
    // ==================================================================
    id_stage u_id_stage (
        .clk_i          (clk_i),
        .rst_i          (rst_i),
        .instr_i        (id_instr_w),
        .wb_rd_wdata_i  (wb_rd_wdata_w),
        .wb_rd_addr_i   (wb_rd_addr_w),
        .wb_reg_write_i (wb_reg_write_w),
        .rs1_addr_o     (id_rs1_addr_w),
        .rs2_addr_o     (id_rs2_addr_w),
        .uses_rs1_o     (id_uses_rs1_w),
        .uses_rs2_o     (id_uses_rs2_w),
        .rs1_data_o     (id_rs1_data_w),
        .rs2_data_o     (id_rs2_data_w),
        .rd_addr_o      (id_rd_addr_w),
        .imm_o          (id_imm_w),
        .reg_write_o    (id_reg_write_w),
        .alu_src_imm_o  (id_alu_src_imm_w),
        .alu_src_pc_o   (id_alu_src_pc_w),
        .mem_read_o     (id_mem_read_w),
        .mem_write_o    (id_mem_write_w),
        .mem_to_reg_o   (id_mem_to_reg_w),
        .branch_o       (id_branch_w),
        .jal_o          (id_jal_w),
        .jalr_o         (id_jalr_w),
        .jump_write_o   (id_jump_write_w),
        .alu_ctrl_o     (id_alu_ctrl_w),
        .mem_op_o       (id_mem_op_w)
    );

    id_ex_reg u_id_ex_reg (
        .clk_i            (clk_i),
        .rst_i            (rst_i),
        .flush_i          (id_ex_flush_w),

        .id_rs1_data_i    (id_rs1_data_w),
        .id_rs2_data_i    (id_rs2_data_w),
        .id_rd_addr_i     (id_rd_addr_w),
        .id_imm_i         (id_imm_w),
        .id_pc_i          (id_pc_w),
        .id_pc_plus_4_i   (id_pc_plus_4_w),
        .id_is_ebreak_i   (id_is_ebreak_w),

        .ex_rs1_data_o    (ex_rs1_data_w),
        .ex_rs2_data_o    (ex_rs2_data_w),
        .ex_rd_addr_o     (ex_rd_addr_w),
        .ex_imm_o         (ex_imm_w),
        .ex_pc_o          (ex_pc_w),
        .ex_pc_plus_4_o   (ex_pc_plus_4_w),
        .ex_is_ebreak_o   (ex_is_ebreak_w),

        .id_reg_write_i   (id_reg_write_w),
        .id_alu_src_imm_i (id_alu_src_imm_w),
        .id_alu_src_pc_i  (id_alu_src_pc_w),
        .id_mem_read_i    (id_mem_read_w),
        .id_mem_write_i   (id_mem_write_w),
        .id_mem_to_reg_i  (id_mem_to_reg_w),
        .id_branch_i      (id_branch_w),
        .id_jal_i         (id_jal_w),
        .id_jalr_i        (id_jalr_w),
        .id_jump_write_i  (id_jump_write_w),
        .id_alu_ctrl_i    (id_alu_ctrl_w),
        .id_mem_op_i      (id_mem_op_w),

        .ex_reg_write_o   (ex_reg_write_w),
        .ex_alu_src_imm_o (ex_alu_src_imm_w),
        .ex_alu_src_pc_o  (ex_alu_src_pc_w),
        .ex_mem_read_o    (ex_mem_read_w),
        .ex_mem_write_o   (ex_mem_write_w),
        .ex_mem_to_reg_o  (ex_mem_to_reg_w),
        .ex_branch_o      (ex_branch_w),
        .ex_jal_o         (ex_jal_w),
        .ex_jalr_o        (ex_jalr_w),
        .ex_jump_write_o  (ex_jump_write_w),
        .ex_alu_ctrl_o    (ex_alu_ctrl_w),
        .ex_mem_op_o      (ex_mem_op_w)
    );

    // ==================================================================
    // EX
    // ==================================================================
    ex_stage u_ex_stage (
        .rs1_data_i        (ex_rs1_data_w),
        .rs2_data_i        (ex_rs2_data_w),
        .imm_i             (ex_imm_w),
        .pc_i              (ex_pc_w),
        .alu_src_imm_i     (ex_alu_src_imm_w),
        .alu_src_pc_i      (ex_alu_src_pc_w),
        .alu_ctrl_i        (ex_alu_ctrl_w),
        .branch_i          (ex_branch_w),
        .jal_i             (ex_jal_w),
        .jalr_i            (ex_jalr_w),
        .alu_result_o      (ex_alu_result_w),
        .redirect_target_o (ex_redirect_target_w),
        .redirect_taken_o  (ex_redirect_taken_w)
    );

    ex_mem_reg u_ex_mem_reg (
        .clk_i            (clk_i),
        .rst_i            (rst_i),

        .ex_alu_result_i  (ex_alu_result_w),
        .ex_store_data_i  (ex_rs2_data_w),
        .ex_pc_plus_4_i   (ex_pc_plus_4_w),
        .ex_rd_addr_i     (ex_rd_addr_w),
        .ex_is_ebreak_i   (ex_is_ebreak_w),

        .mem_alu_result_o (mem_alu_result_w),
        .mem_store_data_o (mem_store_data_w),
        .mem_pc_plus_4_o  (mem_pc_plus_4_w),
        .mem_rd_addr_o    (mem_rd_addr_w),
        .mem_is_ebreak_o  (mem_is_ebreak_w),

        .ex_reg_write_i   (ex_reg_write_w),
        .ex_mem_read_i    (ex_mem_read_w),
        .ex_mem_write_i   (ex_mem_write_w),
        .ex_mem_to_reg_i  (ex_mem_to_reg_w),
        .ex_jump_write_i  (ex_jump_write_w),
        .ex_mem_op_i      (ex_mem_op_w),

        .mem_reg_write_o  (mem_reg_write_w),
        .mem_mem_read_o   (mem_mem_read_w),
        .mem_mem_write_o  (mem_mem_write_w),
        .mem_mem_to_reg_o (mem_mem_to_reg_w),
        .mem_jump_write_o (mem_jump_write_w),
        .mem_mem_op_o     (mem_mem_op_w)
    );

    // ==================================================================
    // MEM
    // ==================================================================
    mem_stage u_mem_stage (
        .alu_result_i (mem_alu_result_w),
        .store_data_i (mem_store_data_w),
        .mem_read_i   (mem_mem_read_w),
        .mem_write_i  (mem_mem_write_w),
        .mem_op_i     (mem_mem_op_w),
        .read_data_o  (mem_read_data_w),
        .dmem_addr_o  (dmem_addr_o),
        .dmem_read_o  (dmem_read_o),
        .dmem_write_o (dmem_write_o),
        .dmem_op_o    (dmem_op_o),
        .dmem_wdata_o (dmem_wdata_o),
        .dmem_rdata_i (dmem_rdata_i)
    );

    mem_wb_reg u_mem_wb_reg (
        .clk_i            (clk_i),
        .rst_i            (rst_i),

        .mem_alu_result_i (mem_alu_result_w),
        .mem_read_data_i  (mem_read_data_w),
        .mem_pc_plus_4_i  (mem_pc_plus_4_w),
        .mem_rd_addr_i    (mem_rd_addr_w),
        .mem_is_ebreak_i  (mem_is_ebreak_w),

        .wb_alu_result_o  (wb_alu_result_w),
        .wb_read_data_o   (wb_read_data_w),
        .wb_pc_plus_4_o   (wb_pc_plus_4_w),
        .wb_rd_addr_o     (wb_rd_addr_w),
        .wb_is_ebreak_o   (wb_is_ebreak_w),

        .mem_reg_write_i  (mem_reg_write_w),
        .mem_mem_to_reg_i (mem_mem_to_reg_w),
        .mem_jump_write_i (mem_jump_write_w),

        .wb_reg_write_o   (wb_reg_write_w),
        .wb_mem_to_reg_o  (wb_mem_to_reg_w),
        .wb_jump_write_o  (wb_jump_write_w)
    );

    // ==================================================================
    // WB
    // ==================================================================
    wb_stage u_wb_stage (
        .alu_result_i (wb_alu_result_w),
        .read_data_i  (wb_read_data_w),
        .pc_plus_4_i  (wb_pc_plus_4_w),
        .mem_to_reg_i (wb_mem_to_reg_w),
        .jump_write_i (wb_jump_write_w),
        .rd_wdata_o   (wb_rd_wdata_w)
    );

    // ==================================================================
    // Hazard unit
    // ==================================================================
    hazard_unit u_hazard_unit (
        .redirect_taken_i (ex_redirect_taken_w),

        .id_rs1_addr_i    (id_rs1_addr_w),
        .id_rs2_addr_i    (id_rs2_addr_w),
        .id_uses_rs1_i    (id_uses_rs1_w),
        .id_uses_rs2_i    (id_uses_rs2_w),

        .ex_rd_addr_i     (ex_rd_addr_w),
        .ex_reg_write_i   (ex_reg_write_w),

        .mem_rd_addr_i    (mem_rd_addr_w),
        .mem_reg_write_i  (mem_reg_write_w),

        .wb_rd_addr_i     (wb_rd_addr_w),
        .wb_reg_write_i   (wb_reg_write_w),

        .if_id_flush_o    (if_id_flush_w),
        .id_ex_flush_o    (id_ex_flush_w),
        .pc_stall_o       (pc_stall_w),
        .if_id_stall_o    (if_id_stall_w)
    );

    assign debug_halt_o = wb_is_ebreak_w;

endmodule
