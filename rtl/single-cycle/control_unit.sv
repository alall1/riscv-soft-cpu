module control_unit
    import cpu_defs_pkg::*;
(
    input  logic [6:0] opcode_i,

    output logic       reg_write_o,
    output logic       alu_src_imm_o,   // ALU operand B: 0 = rs2, 1 = imm
    output logic       alu_src_pc_o,    // ALU operand A: 0 = rs1, 1 = PC (AUIPC)
    output logic       mem_read_o,
    output logic       mem_write_o,
    output logic       mem_to_reg_o,
    output logic       branch_o,
    output logic       jal_o,
    output logic       jalr_o,
    output logic       jump_write_o,    // write PC + 4 to rd (JAL/JALR)
    output alu_op_t    alu_op_o
);

    always_comb begin
        unique case (opcode_i)
            OPCODE_RTYPE: begin     // R-type instructions
                reg_write_o = 1'b1;
                alu_src_imm_o = 1'b0;
                alu_src_pc_o = 1'b0;
                mem_read_o = 1'b0;
                mem_write_o = 1'b0;
                mem_to_reg_o = 1'b0;
                branch_o = 1'b0;
                jal_o = 1'b0;
                jalr_o = 1'b0;
                jump_write_o = 1'b0;
                alu_op_o = ALUOP_RTYPE;
            end

            OPCODE_ITYPE: begin     // I-type instructions (not loads)
                reg_write_o = 1'b1;
                alu_src_imm_o = 1'b1;
                alu_src_pc_o = 1'b0;
                mem_read_o = 1'b0;
                mem_write_o = 1'b0;
                mem_to_reg_o = 1'b0;
                branch_o = 1'b0;
                jal_o = 1'b0;
                jalr_o = 1'b0;
                jump_write_o = 1'b0;
                alu_op_o = ALUOP_ITYPE;
            end

            OPCODE_LOADS: begin     // I-type instructions (loads)
                reg_write_o = 1'b1;
                alu_src_imm_o = 1'b1;
                alu_src_pc_o = 1'b0;
                mem_read_o = 1'b1;
                mem_write_o = 1'b0;
                mem_to_reg_o = 1'b1;
                branch_o = 1'b0;
                jal_o = 1'b0;
                jalr_o = 1'b0;
                jump_write_o = 1'b0;
                alu_op_o = ALUOP_LOADS;
            end

            OPCODE_STYPE: begin     // S-type instructions
                reg_write_o = 1'b0;
                alu_src_imm_o = 1'b1;
                alu_src_pc_o = 1'b0;
                mem_read_o = 1'b0;
                mem_write_o = 1'b1;
                mem_to_reg_o = 1'b0;
                branch_o = 1'b0;
                jal_o = 1'b0;
                jalr_o = 1'b0;
                jump_write_o = 1'b0;
                alu_op_o = ALUOP_STYPE;
            end

            OPCODE_BTYPE: begin     // B-type instructions
                reg_write_o = 1'b0;
                alu_src_imm_o = 1'b0;
                alu_src_pc_o = 1'b0;
                mem_read_o = 1'b0;
                mem_write_o = 1'b0;
                mem_to_reg_o = 1'b0;
                branch_o = 1'b1;
                jal_o = 1'b0;
                jalr_o = 1'b0;
                jump_write_o = 1'b0;
                alu_op_o = ALUOP_BTYPE;
            end

            OPCODE_JAL: begin       // JAL
                reg_write_o = 1'b1;
                alu_src_imm_o = 1'b0;
                alu_src_pc_o = 1'b0;
                mem_read_o = 1'b0;
                mem_write_o = 1'b0;
                mem_to_reg_o = 1'b0;
                branch_o = 1'b0;
                jal_o = 1'b1;
                jalr_o = 1'b0;
                jump_write_o = 1'b1;
                alu_op_o = ALUOP_ADD;
            end

            OPCODE_JALR: begin      // JALR
                reg_write_o = 1'b1;
                alu_src_imm_o = 1'b1;
                alu_src_pc_o = 1'b0;
                mem_read_o = 1'b0;
                mem_write_o = 1'b0;
                mem_to_reg_o = 1'b0;
                branch_o = 1'b0;
                jal_o = 1'b0;
                jalr_o = 1'b1;
                jump_write_o = 1'b1;
                alu_op_o = ALUOP_JALR;
            end

            OPCODE_LUI: begin     // LUI instruction
                reg_write_o = 1'b1;
                alu_src_imm_o = 1'b1;     // ALU passes imm through (ALU_LUI)
                alu_src_pc_o = 1'b0;
                mem_read_o = 1'b0;
                mem_write_o = 1'b0;
                mem_to_reg_o = 1'b0;
                branch_o = 1'b0;
                jal_o = 1'b0;
                jalr_o = 1'b0;
                jump_write_o = 1'b0;
                alu_op_o = ALUOP_LUI;
            end

            OPCODE_AUIPC: begin     // AUIPC instruction
                reg_write_o = 1'b1;
                alu_src_imm_o = 1'b1;
                alu_src_pc_o = 1'b1;
                mem_read_o = 1'b0;
                mem_write_o = 1'b0;
                mem_to_reg_o = 1'b0;
                branch_o = 1'b0;
                jal_o = 1'b0;
                jalr_o = 1'b0;
                jump_write_o = 1'b0;
                alu_op_o = ALUOP_ADD;
            end

            default: begin          // default case (invalid opcode)
                reg_write_o = 1'b0;
                alu_src_imm_o = 1'b0;
                alu_src_pc_o = 1'b0;
                mem_read_o = 1'b0;
                mem_write_o = 1'b0;
                mem_to_reg_o = 1'b0;
                branch_o = 1'b0;
                jal_o = 1'b0;
                jalr_o = 1'b0;
                jump_write_o = 1'b0;
                alu_op_o = ALUOP_ADD;
            end
        endcase
    end

endmodule
