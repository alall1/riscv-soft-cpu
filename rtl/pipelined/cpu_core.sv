// 5-stage pipelined RV32I core (IF, ID, EX, MEM, WB).
// Branches/jumps resolve in EX, but the redirect is registered in EX/MEM and
// acts from MEM: the PC loads the target, and the three younger instructions
// (in IF/ID, ID/EX and EX) are flushed, so a taken branch or jump costs 3
// cycles. Acting a cycle late keeps the ALU/branch compare out of the PC,
// flush and stall logic, which was the critical path when the redirect acted
// from EX (2-cycle penalty). The register file bypasses WB -> ID
// ("half-cycle WB"). RAW hazards depend on FORWARDING:
//
//   * FORWARDING = 0: the instruction in ID stalls until its producers have
//     reached WB (up to 2 bubbles per dependency).
//   * FORWARDING = 1: EX operands are forwarded from MEM (EX/MEM) and WB
//     (MEM/WB); the only stall left is one bubble for a load followed directly
//     by an instruction that reads the loaded register. The forwarding
//     decision is made in ID and registered, so EX only has the operand muxes.
//
// Both builds have the same ports and the same pipeline; only the hazard unit,
// the forwarding unit and two operand muxes differ, so they compare fairly.
//
// Instruction and data memories live outside the core (see cpu_top.sv) and are
// reached through the imem_* / dmem_* ports, so that synthesizing cpu_core alone
// gives the real area/timing of the core. Both memories are synchronous (block
// RAM): a read returns its data on the clock edge after the request.
//
//   * Instruction memory: addressed by the PC register in IF. Its output register
//     is the IF/ID instruction register, so the instruction arrives in ID.
//   * Data memory: loads and stores are issued from EX, straight from the ALU
//     result. The memory's output register stands in for the EX/MEM register,
//     so load data is available in MEM, where it is extracted and extended and
//     then enters MEM/WB as before. Stores are written on the same edge.
module cpu_core
    import cpu_defs_pkg::*;
#(
    parameter bit FORWARDING = 1'b0
) (
    input  logic        clk_i,
    input  logic        rst_i,

    // instruction memory (synchronous read, issued from IF)
    output logic [31:0] imem_addr_o,    // byte address (PC)
    output logic        imem_en_o,      // read enable; low holds imem_rdata_i
    input  logic [31:0] imem_rdata_i,   // word at imem_addr_o from the last enabled edge

    // data memory (synchronous, issued from EX)
    output logic [31:0] dmem_addr_o,    // byte address
    output logic        dmem_en_o,      // access enable (load or store)
    output logic [3:0]  dmem_we_o,      // byte write enables (0 for a load)
    output logic [31:0] dmem_wdata_o,   // store data, in its byte lanes
    input  logic [31:0] dmem_rdata_i,   // whole word at dmem_addr_o from the last enabled edge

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
    logic [31:0] if_pc_w;
    logic [31:0] if_pc_plus_4_w;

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
    fwd_sel_t    id_rs1_sel_w;
    fwd_sel_t    id_rs2_sel_w;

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
    /* verilator lint_off UNUSEDSIGNAL */
    fwd_sel_t    ex_rs1_sel_w;      // operand forwarding selects (used with FORWARDING only)
    fwd_sel_t    ex_rs2_sel_w;
    /* verilator lint_on UNUSEDSIGNAL */
    logic [31:0] ex_rs1_fwd_w;      // operands after forwarding
    logic [31:0] ex_rs2_fwd_w;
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
    logic [31:0] mem_pc_plus_4_w;
    logic [4:0]  mem_rd_addr_w;
    logic        mem_is_ebreak_w;

    logic        mem_reg_write_w;
    logic        mem_mem_to_reg_w;
    logic        mem_jump_write_w;
    mem_op_t     mem_mem_op_w;

    logic        mem_redirect_taken_w;  // redirect registered out of EX; also kills EX
    logic [31:0] mem_redirect_target_w;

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
        .redirect_target_i (mem_redirect_target_w),
        .redirect_taken_i  (mem_redirect_taken_w),
        .imem_addr_o       (imem_addr_o),
        .imem_en_o         (imem_en_o),
        .pc_o              (if_pc_w),
        .pc_plus_4_o       (if_pc_plus_4_w)
    );

    if_id_reg u_if_id_reg (
        .clk_i          (clk_i),
        .rst_i          (rst_i),
        .flush_i        (if_id_flush_w),
        .stall_i        (if_id_stall_w),
        .if_pc_i        (if_pc_w),
        .if_pc_plus_4_i (if_pc_plus_4_w),
        .imem_rdata_i   (imem_rdata_i),
        .id_instr_o     (id_instr_w),
        .id_pc_o        (id_pc_w),
        .id_pc_plus_4_o (id_pc_plus_4_w)
    );

    assign id_is_ebreak_w = (id_instr_w == 32'h00100073);

    // ==================================================================
    // ID
    // ==================================================================
    id_stage u_id_stage (
        .clk_i          (clk_i),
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

    // operand forwarding, decided in ID and registered in ID/EX (see forwarding_unit)
    if (FORWARDING) begin : g_forwarding_unit
        forwarding_unit u_forwarding_unit (
            .id_rs1_addr_i   (id_rs1_addr_w),
            .id_rs2_addr_i   (id_rs2_addr_w),
            .id_uses_rs1_i   (id_uses_rs1_w),
            .id_uses_rs2_i   (id_uses_rs2_w),
            .ex_rd_addr_i    (ex_rd_addr_w),
            .ex_reg_write_i  (ex_reg_write_w),
            .ex_mem_read_i   (ex_mem_read_w),
            .mem_rd_addr_i   (mem_rd_addr_w),
            .mem_reg_write_i (mem_reg_write_w),
            .rs1_sel_o       (id_rs1_sel_w),
            .rs2_sel_o       (id_rs2_sel_w)
        );
    end else begin : g_no_forwarding_unit
        assign id_rs1_sel_w = FWD_NONE;
        assign id_rs2_sel_w = FWD_NONE;
    end

    id_ex_reg u_id_ex_reg (
        .clk_i            (clk_i),
        .rst_i            (rst_i),
        .flush_i          (id_ex_flush_w),

        .id_rs1_data_i    (id_rs1_data_w),
        .id_rs2_data_i    (id_rs2_data_w),
        .id_rs1_sel_i     (id_rs1_sel_w),
        .id_rs2_sel_i     (id_rs2_sel_w),
        .id_rd_addr_i     (id_rd_addr_w),
        .id_imm_i         (id_imm_w),
        .id_pc_i          (id_pc_w),
        .id_pc_plus_4_i   (id_pc_plus_4_w),
        .id_is_ebreak_i   (id_is_ebreak_w),

        .ex_rs1_data_o    (ex_rs1_data_w),
        .ex_rs2_data_o    (ex_rs2_data_w),
        .ex_rs1_sel_o     (ex_rs1_sel_w),
        .ex_rs2_sel_o     (ex_rs2_sel_w),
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
    // operand muxes: the selects come from ID/EX
    if (FORWARDING) begin : g_forwarding
        // From MEM only the ALU result is forwarded (never a load or a jump
        // link, see forwarding_unit); from WB the full writeback value.
        always_comb begin
            unique case (ex_rs1_sel_w)
                FWD_MEM: ex_rs1_fwd_w = mem_alu_result_w;
                FWD_WB:  ex_rs1_fwd_w = wb_rd_wdata_w;
                default: ex_rs1_fwd_w = ex_rs1_data_w;
            endcase
            unique case (ex_rs2_sel_w)
                FWD_MEM: ex_rs2_fwd_w = mem_alu_result_w;
                FWD_WB:  ex_rs2_fwd_w = wb_rd_wdata_w;
                default: ex_rs2_fwd_w = ex_rs2_data_w;
            endcase
        end
    end else begin : g_no_forwarding
        assign ex_rs1_fwd_w = ex_rs1_data_w;
        assign ex_rs2_fwd_w = ex_rs2_data_w;
    end

    ex_stage u_ex_stage (
        .rs1_data_i        (ex_rs1_fwd_w),
        .rs2_data_i        (ex_rs2_fwd_w),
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

    // data memory request: issued here so the data is back in MEM. An
    // instruction killed by a redirect in MEM issues nothing.
    dmem_request u_dmem_request (
        .clk_i        (clk_i),
        .addr_i       (ex_alu_result_w),
        .store_data_i (ex_rs2_fwd_w),
        .mem_read_i   (ex_mem_read_w  && !mem_redirect_taken_w),
        .mem_write_i  (ex_mem_write_w && !mem_redirect_taken_w),
        .mem_op_i     (ex_mem_op_w),
        .dmem_addr_o  (dmem_addr_o),
        .dmem_en_o    (dmem_en_o),
        .dmem_we_o    (dmem_we_o),
        .dmem_wdata_o (dmem_wdata_o)
    );

    ex_mem_reg u_ex_mem_reg (
        .clk_i            (clk_i),
        .rst_i            (rst_i),
        .flush_i          (mem_redirect_taken_w),

        .ex_alu_result_i  (ex_alu_result_w),
        .ex_pc_plus_4_i   (ex_pc_plus_4_w),
        .ex_rd_addr_i     (ex_rd_addr_w),
        .ex_is_ebreak_i   (ex_is_ebreak_w),

        .mem_alu_result_o (mem_alu_result_w),
        .mem_pc_plus_4_o  (mem_pc_plus_4_w),
        .mem_rd_addr_o    (mem_rd_addr_w),
        .mem_is_ebreak_o  (mem_is_ebreak_w),

        .ex_redirect_taken_i   (ex_redirect_taken_w),
        .ex_redirect_target_i  (ex_redirect_target_w),
        .mem_redirect_taken_o  (mem_redirect_taken_w),
        .mem_redirect_target_o (mem_redirect_target_w),

        .ex_reg_write_i   (ex_reg_write_w),
        .ex_mem_to_reg_i  (ex_mem_to_reg_w),
        .ex_jump_write_i  (ex_jump_write_w),
        .ex_mem_op_i      (ex_mem_op_w),

        .mem_reg_write_o  (mem_reg_write_w),
        .mem_mem_to_reg_o (mem_mem_to_reg_w),
        .mem_jump_write_o (mem_jump_write_w),
        .mem_mem_op_o     (mem_mem_op_w)
    );

    // ==================================================================
    // MEM
    // ==================================================================
    // the memory's output register holds the loaded word; pick and extend the
    // addressed byte/half (the address and op come from EX/MEM)
    load_extend u_load_extend (
        .rdata_i  (dmem_rdata_i),
        .offset_i (mem_alu_result_w[1:0]),
        .mem_op_i (mem_mem_op_w),
        .data_o   (mem_read_data_w)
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
    hazard_unit #(
        .FORWARDING (FORWARDING)
    ) u_hazard_unit (
        .redirect_taken_i (mem_redirect_taken_w),

        .id_rs1_addr_i    (id_rs1_addr_w),
        .id_rs2_addr_i    (id_rs2_addr_w),
        .id_uses_rs1_i    (id_uses_rs1_w),
        .id_uses_rs2_i    (id_uses_rs2_w),

        .ex_rd_addr_i     (ex_rd_addr_w),
        .ex_reg_write_i   (ex_reg_write_w),
        .ex_mem_read_i    (ex_mem_read_w),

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
