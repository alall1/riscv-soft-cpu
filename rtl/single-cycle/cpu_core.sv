// Single-cycle RV32I core.
//
// Instruction and data memories live outside the core (see cpu_top.sv) and are
// reached through the imem_* / dmem_* ports, so that synthesizing cpu_core alone
// gives the real area/timing of the core. Both memories are read combinationally.
module cpu_core
    import cpu_defs_pkg::*;
(
    input  logic        clk_i,
    input  logic        rst_i,

    // instruction memory
    output logic [31:0] imem_addr_o,    // byte address (PC)
    input  logic [31:0] imem_rdata_i,   // instruction at imem_addr_o

    // data memory
    output logic [31:0] dmem_addr_o,    // byte address
    output logic        dmem_read_o,
    output logic        dmem_write_o,
    output mem_op_t     dmem_op_o,      // access size / signedness (funct3)
    output logic [31:0] dmem_wdata_o,
    input  logic [31:0] dmem_rdata_i,   // sign/zero-extended load data

    output logic        debug_halt_o    // ebreak reached
);

    // datapath
    logic [31:0] pc_w;                  // current PC
    logic [31:0] pc_next_w;             // next PC
    logic [31:0] pc_plus_4_w;
    logic [31:0] pc_plus_imm_w;
    logic [31:0] instr_w;               // current instruction
    logic [31:0] rs1_data_w;            // register file read data
    logic [31:0] rs2_data_w;
    logic [31:0] mem_rdata_w;           // data memory read data (loads)
    logic [31:0] mem_or_alu_w;          // mem_to_reg mux output
    logic [31:0] rd_wdata_w;            // register file write data (jump_write mux output)
    logic [31:0] imm_w;
    logic [31:0] alu_op_a_w;            // ALU operand A (rs1 or PC)
    logic [31:0] alu_op_b_w;            // ALU operand B (rs2 or imm)
    logic [31:0] alu_result_w;
    logic        branch_cond_w;

    // control
    logic        reg_write_w;
    logic        alu_src_imm_w;
    logic        alu_src_pc_w;
    logic        mem_read_w;
    logic        mem_write_w;
    logic        mem_to_reg_w;
    logic        branch_w;
    logic        jal_w;
    logic        jalr_w;
    logic        jump_write_w;
    alu_op_t     alu_op_w;
    alu_ctrl_t   alu_ctrl_w;
    mem_op_t     mem_op_w;

    assign debug_halt_o = (instr_w == 32'h00100073);   // stop simulation @ ebreak

    // program counter
    pc u_pc (
        .clk_i     (clk_i),
        .rst_i     (rst_i),
        .pc_next_i (pc_next_w),
        .pc_o      (pc_w)
    );

    // PC + 4
    adder u_pc_plus_4 (
        .a_i   (pc_w),
        .b_i   (32'h00000004),
        .sum_o (pc_plus_4_w)
    );

    // PC + imm (branch / JAL target)
    adder u_pc_plus_imm (
        .a_i   (pc_w),
        .b_i   (imm_w),
        .sum_o (pc_plus_imm_w)
    );

    pc_next_logic u_pc_next_logic (
        .pc_plus_4_i   (pc_plus_4_w),
        .pc_plus_imm_i (pc_plus_imm_w),
        .branch_i      (branch_w),
        .branch_cond_i (branch_cond_w),
        .jal_i         (jal_w),
        .jalr_i        (jalr_w),
        .alu_result_i  (alu_result_w),
        .pc_next_o     (pc_next_w)
    );

    // instruction fetch
    assign imem_addr_o = pc_w;
    assign instr_w     = imem_rdata_i;

    control_unit u_control_unit (
        .opcode_i      (instr_w[6:0]),
        .reg_write_o   (reg_write_w),
        .alu_src_imm_o (alu_src_imm_w),
        .alu_src_pc_o  (alu_src_pc_w),
        .mem_read_o    (mem_read_w),
        .mem_write_o   (mem_write_w),
        .mem_to_reg_o  (mem_to_reg_w),
        .branch_o      (branch_w),
        .jal_o         (jal_w),
        .jalr_o        (jalr_w),
        .jump_write_o  (jump_write_w),
        .alu_op_o      (alu_op_w)
    );

    alu_control u_alu_control (
        .alu_op_i   (alu_op_w),
        .funct3_i   (instr_w[14:12]),
        .funct7_i   (instr_w[31:25]),
        .alu_ctrl_o (alu_ctrl_w)
    );

    reg_file u_reg_file (
        .clk_i       (clk_i),
        .rst_i       (rst_i),
        .reg_write_i (reg_write_w),
        .rs1_addr_i  (instr_w[19:15]),
        .rs2_addr_i  (instr_w[24:20]),
        .rd_addr_i   (instr_w[11:7]),
        .rd_wdata_i  (rd_wdata_w),
        .rs1_data_o  (rs1_data_w),
        .rs2_data_o  (rs2_data_w)
    );

    imm_generator u_imm_gen (
        .instr_i (instr_w),
        .imm_o   (imm_w)
    );

    // ALU operand A: rs1 or PC (AUIPC)
    mux32 u_alu_src_pc_mux (
        .a_i   (rs1_data_w),
        .b_i   (pc_w),
        .sel_i (alu_src_pc_w),
        .y_o   (alu_op_a_w)
    );

    // ALU operand B: rs2 or imm
    mux32 u_alu_src_imm_mux (
        .a_i   (rs2_data_w),
        .b_i   (imm_w),
        .sel_i (alu_src_imm_w),
        .y_o   (alu_op_b_w)
    );

    alu u_alu (
        .alu_ctrl_i    (alu_ctrl_w),
        .op_a_i        (alu_op_a_w),
        .op_b_i        (alu_op_b_w),
        .result_o      (alu_result_w),
        .branch_cond_o (branch_cond_w)
    );

    assign mem_op_w = mem_op_t'(instr_w[14:12]);

    // data memory access
    assign dmem_addr_o  = alu_result_w;
    assign dmem_read_o  = mem_read_w;
    assign dmem_write_o = mem_write_w;
    assign dmem_op_o    = mem_op_w;
    assign dmem_wdata_o = rs2_data_w;
    assign mem_rdata_w  = dmem_rdata_i;

    // writeback: ALU result or load data
    mux32 u_mem_to_reg_mux (
        .a_i   (alu_result_w),
        .b_i   (mem_rdata_w),
        .sel_i (mem_to_reg_w),
        .y_o   (mem_or_alu_w)
    );

    // writeback: previous mux or PC + 4 (JAL/JALR link)
    mux32 u_jump_write_mux (
        .a_i   (mem_or_alu_w),
        .b_i   (pc_plus_4_w),
        .sel_i (jump_write_w),
        .y_o   (rd_wdata_w)
    );

endmodule
