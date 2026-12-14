// ID/EX pipeline register. Flush inserts a bubble (all control deasserted).
module id_ex_reg
    import cpu_defs_pkg::*;
(
    input  logic        clk_i,
    input  logic        rst_i,

    input  logic        flush_i,

    // datapath
    input  logic [31:0] id_rs1_data_i,
    input  logic [31:0] id_rs2_data_i,
    input  fwd_sel_t    id_rs1_sel_i,       // operand forwarding selects (FWD_NONE without forwarding)
    input  fwd_sel_t    id_rs2_sel_i,
    input  logic [4:0]  id_rd_addr_i,
    input  logic [31:0] id_imm_i,
    input  logic [31:0] id_pc_i,
    input  logic [31:0] id_pc_plus_4_i,
    input  logic        id_is_ebreak_i,

    output logic [31:0] ex_rs1_data_o,
    output logic [31:0] ex_rs2_data_o,
    output fwd_sel_t    ex_rs1_sel_o,
    output fwd_sel_t    ex_rs2_sel_o,
    output logic [4:0]  ex_rd_addr_o,
    output logic [31:0] ex_imm_o,
    output logic [31:0] ex_pc_o,
    output logic [31:0] ex_pc_plus_4_o,
    output logic        ex_is_ebreak_o,

    // control
    input  logic        id_reg_write_i,
    input  logic        id_alu_src_imm_i,
    input  logic        id_alu_src_pc_i,
    input  logic        id_mem_read_i,
    input  logic        id_mem_write_i,
    input  logic        id_mem_to_reg_i,
    input  logic        id_branch_i,
    input  logic        id_jal_i,
    input  logic        id_jalr_i,
    input  logic        id_jump_write_i,
    input  alu_ctrl_t   id_alu_ctrl_i,
    input  mem_op_t     id_mem_op_i,

    output logic        ex_reg_write_o,
    output logic        ex_alu_src_imm_o,
    output logic        ex_alu_src_pc_o,
    output logic        ex_mem_read_o,
    output logic        ex_mem_write_o,
    output logic        ex_mem_to_reg_o,
    output logic        ex_branch_o,
    output logic        ex_jal_o,
    output logic        ex_jalr_o,
    output logic        ex_jump_write_o,
    output alu_ctrl_t   ex_alu_ctrl_o,
    output mem_op_t     ex_mem_op_o
);

    always_ff @(posedge clk_i) begin
        if (rst_i || flush_i) begin
            ex_rs1_data_o    <= 32'h00000000;
            ex_rs2_data_o    <= 32'h00000000;
            ex_rs1_sel_o     <= FWD_NONE;
            ex_rs2_sel_o     <= FWD_NONE;
            ex_rd_addr_o     <= 5'b00000;
            ex_imm_o         <= 32'h00000000;
            ex_pc_o          <= 32'h00000000;
            ex_pc_plus_4_o   <= 32'h00000000;
            ex_is_ebreak_o   <= 1'b0;

            ex_reg_write_o   <= 1'b0;
            ex_alu_src_imm_o <= 1'b0;
            ex_alu_src_pc_o  <= 1'b0;
            ex_mem_read_o    <= 1'b0;
            ex_mem_write_o   <= 1'b0;
            ex_mem_to_reg_o  <= 1'b0;
            ex_branch_o      <= 1'b0;
            ex_jal_o         <= 1'b0;
            ex_jalr_o        <= 1'b0;
            ex_jump_write_o  <= 1'b0;
            ex_alu_ctrl_o    <= ALU_ADD;
            ex_mem_op_o      <= MEM_WORD;
        end else begin
            ex_rs1_data_o    <= id_rs1_data_i;
            ex_rs2_data_o    <= id_rs2_data_i;
            ex_rs1_sel_o     <= id_rs1_sel_i;
            ex_rs2_sel_o     <= id_rs2_sel_i;
            ex_rd_addr_o     <= id_rd_addr_i;
            ex_imm_o         <= id_imm_i;
            ex_pc_o          <= id_pc_i;
            ex_pc_plus_4_o   <= id_pc_plus_4_i;
            ex_is_ebreak_o   <= id_is_ebreak_i;

            ex_reg_write_o   <= id_reg_write_i;
            ex_alu_src_imm_o <= id_alu_src_imm_i;
            ex_alu_src_pc_o  <= id_alu_src_pc_i;
            ex_mem_read_o    <= id_mem_read_i;
            ex_mem_write_o   <= id_mem_write_i;
            ex_mem_to_reg_o  <= id_mem_to_reg_i;
            ex_branch_o      <= id_branch_i;
            ex_jal_o         <= id_jal_i;
            ex_jalr_o        <= id_jalr_i;
            ex_jump_write_o  <= id_jump_write_i;
            ex_alu_ctrl_o    <= id_alu_ctrl_i;
            ex_mem_op_o      <= id_mem_op_i;
        end
    end

endmodule
