// Single-cycle RV32I core.
//
// Instruction and data memories live outside the core (see cpu_top.sv) and are
// reached through the imem_* / dmem_* ports, so that synthesizing cpu_core alone
// gives the real area/timing of the core. Both memories are synchronous (block
// RAM): a read returns its data on the clock edge after the request.
//
//   * Instruction memory: addressed with the next PC, so the instruction for the
//     new PC is in the RAM's output register when the PC register updates. This
//     keeps one instruction per cycle, but puts the whole next-PC computation
//     (decode, register read, ALU, branch compare) in front of the RAM address.
//   * Data memory: a load cannot get its data in the cycle it issues, so loads
//     take two cycles. Cycle 1 sends the address and holds the PC; cycle 2 writes
//     the returned data to the register file and moves on. Stores and every
//     other instruction still take one cycle.
module cpu_core
    import cpu_defs_pkg::*;
(
    input  logic        clk_i,
    input  logic        rst_i,

    // instruction memory (synchronous read)
    output logic [31:0] imem_addr_o,    // byte address (next PC)
    output logic        imem_en_o,      // read enable; low holds imem_rdata_i
    input  logic [31:0] imem_rdata_i,   // word at imem_addr_o from the last enabled edge

    // data memory (synchronous)
    output logic [31:0] dmem_addr_o,    // byte address
    output logic        dmem_en_o,      // access enable (load or store)
    output logic [3:0]  dmem_we_o,      // byte write enables (0 for a load)
    output logic [31:0] dmem_wdata_o,   // store data, in its byte lanes
    input  logic [31:0] dmem_rdata_i,   // whole word at dmem_addr_o from the last enabled edge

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
    logic [31:0] mem_rdata_w;           // extended load data
    logic        fetch_valid_r;
    logic        load_wait_r;           // second cycle of a load: data is back
    logic        load_stall_w;          // first cycle of a load: hold the PC
    logic        reg_write_en_w;        // reg_write, suppressed in a load's first cycle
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
    pc #(
        .RESET_PC  (32'hFFFFFFFC)
    ) u_pc (
        .clk_i     (clk_i),
        .rst_i     (rst_i),
        .stall_i   (load_stall_w),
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

    // instruction fetch: ask for the next PC's instruction now, so it is in the
    // RAM's output register when the PC moves there. While a load waits, the
    // RAM is disabled and keeps the current instruction.
    assign imem_addr_o = pc_next_w;
    assign imem_en_o   = !load_stall_w;
    assign instr_w     = fetch_valid_r ? imem_rdata_i : 32'h00000013;

    // The RAM's output register cannot be reset, so the first cycle after reset
    // (PC = RESET_PC = -4) has no valid instruction and runs a NOP instead, so
    // the next PC is -4 + 4 = 0, the address the RAM was reading during reset.
    // (Gating only the state-changing controls instead of the whole instruction
    // came out larger after synthesis: 1126 vs 877 LUTs on Xilinx. A reset mux on
    // imem_addr_o, with PC reset to 0, came out at 1151.)
    always_ff @(posedge clk_i) begin
        if (rst_i) fetch_valid_r <= 1'b0;
        else       fetch_valid_r <= 1'b1;
    end

    // two-cycle loads
    assign load_stall_w   = mem_read_w && !load_wait_r;
    assign reg_write_en_w = reg_write_w && !load_stall_w;

    always_ff @(posedge clk_i) begin
        if (rst_i)
            load_wait_r <= 1'b0;
        else
            load_wait_r <= load_stall_w;
    end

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
        .reg_write_i (reg_write_en_w),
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

    // data memory access: a load issues in its first cycle only
    dmem_request u_dmem_request (
        .clk_i        (clk_i),
        .addr_i       (alu_result_w),
        .store_data_i (rs2_data_w),
        .mem_read_i   (load_stall_w),
        .mem_write_i  (mem_write_w),
        .mem_op_i     (mem_op_w),
        .dmem_addr_o  (dmem_addr_o),
        .dmem_en_o    (dmem_en_o),
        .dmem_we_o    (dmem_we_o),
        .dmem_wdata_o (dmem_wdata_o)
    );

    // second cycle of a load: the RAM's output register holds the word
    load_extend u_load_extend (
        .rdata_i  (dmem_rdata_i),
        .offset_i (alu_result_w[1:0]),
        .mem_op_i (mem_op_w),
        .data_o   (mem_rdata_w)
    );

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
