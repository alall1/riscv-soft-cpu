module imm_generator
    import cpu_defs_pkg::*;
(
    input  logic [31:0] instr_i,
    output logic [31:0] imm_o
);

    always_comb begin
        case (instr_i[6:0])
            OPCODE_ITYPE,
            OPCODE_LOADS,
            OPCODE_JALR: begin
                imm_o = {{20{instr_i[31]}}, instr_i[31:20]};
            end

            OPCODE_STYPE: begin
                imm_o = {{20{instr_i[31]}}, instr_i[31:25], instr_i[11:7]};
            end

            OPCODE_BTYPE: begin
                imm_o = {{19{instr_i[31]}}, instr_i[31], instr_i[7], instr_i[30:25], instr_i[11:8], 1'b0};
            end

            OPCODE_JAL: begin
                imm_o = {{11{instr_i[31]}}, instr_i[31], instr_i[19:12], instr_i[20], instr_i[30:21], 1'b0};
            end

            OPCODE_LUI,
            OPCODE_AUIPC: begin
                imm_o = {instr_i[31:12], 12'h000};
            end

            default: begin
                imm_o = 32'h00000000;
            end
        endcase
    end

endmodule
