// ID: decode, register read, immediate generation.
module id_stage
    import cpu_defs_pkg::*;
(
    input  logic        clk_i,
    input  logic        rst_i,

    input  logic [31:0] instr_i,

    // register file write port (from WB)
    input  logic [31:0] wb_rd_wdata_i,
    input  logic [4:0]  wb_rd_addr_i,
    input  logic        wb_reg_write_i,

    // to hazard unit
    output logic [4:0]  rs1_addr_o,
    output logic [4:0]  rs2_addr_o,
    output logic        uses_rs1_o,
    output logic        uses_rs2_o,

    // datapath (to ID/EX)
    output logic [31:0] rs1_data_o,
    output logic [31:0] rs2_data_o,
    output logic [4:0]  rd_addr_o,
    output logic [31:0] imm_o,

    // control (to ID/EX)
    output logic        reg_write_o,
    output logic        alu_src_imm_o,
    output logic        alu_src_pc_o,
    output logic        mem_read_o,
    output logic        mem_write_o,
    output logic        mem_to_reg_o,
    output logic        branch_o,
    output logic        jal_o,
    output logic        jalr_o,
    output logic        jump_write_o,
    output alu_ctrl_t   alu_ctrl_o,
    output mem_op_t     mem_op_o
);

    alu_op_t alu_op_w;

    reg_file u_reg_file (
        .clk_i       (clk_i),
        .rst_i       (rst_i),
        .reg_write_i (wb_reg_write_i),
        .rs1_addr_i  (instr_i[19:15]),
        .rs2_addr_i  (instr_i[24:20]),
        .rd_addr_i   (wb_rd_addr_i),
        .rd_wdata_i  (wb_rd_wdata_i),
        .rs1_data_o  (rs1_data_o),
        .rs2_data_o  (rs2_data_o)
    );

    imm_generator u_imm_gen (
        .instr_i (instr_i),
        .imm_o   (imm_o)
    );

    control_unit u_control_unit (
        .opcode_i      (instr_i[6:0]),
        .reg_write_o   (reg_write_o),
        .alu_src_imm_o (alu_src_imm_o),
        .alu_src_pc_o  (alu_src_pc_o),
        .mem_read_o    (mem_read_o),
        .mem_write_o   (mem_write_o),
        .mem_to_reg_o  (mem_to_reg_o),
        .branch_o      (branch_o),
        .jal_o         (jal_o),
        .jalr_o        (jalr_o),
        .jump_write_o  (jump_write_o),
        .alu_op_o      (alu_op_w),
        .uses_rs1_o    (uses_rs1_o),
        .uses_rs2_o    (uses_rs2_o)
    );

    alu_control u_alu_control (
        .alu_op_i   (alu_op_w),
        .funct3_i   (instr_i[14:12]),
        .funct7_i   (instr_i[31:25]),
        .alu_ctrl_o (alu_ctrl_o)
    );

    assign mem_op_o   = mem_op_t'(instr_i[14:12]);
    assign rd_addr_o  = instr_i[11:7];
    assign rs1_addr_o = instr_i[19:15];
    assign rs2_addr_o = instr_i[24:20];

endmodule
