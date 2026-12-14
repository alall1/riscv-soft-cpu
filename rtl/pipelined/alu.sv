module alu
    import cpu_defs_pkg::*;
(
    input  alu_ctrl_t   alu_ctrl_i,
    input  logic [31:0] op_a_i,         // rs1 or PC
    input  logic [31:0] op_b_i,         // rs2 or imm
    output logic [31:0] result_o,
    output logic        branch_cond_o
);

    always_comb begin
        result_o      = 32'h00000000;
        branch_cond_o = 1'b0;

        case (alu_ctrl_i)
            ALU_ADD:  result_o = op_a_i + op_b_i;
            ALU_SUB:  result_o = op_a_i - op_b_i;
            ALU_AND:  result_o = op_a_i & op_b_i;
            ALU_OR:   result_o = op_a_i | op_b_i;
            ALU_XOR:  result_o = op_a_i ^ op_b_i;
            ALU_SLL:  result_o = op_a_i << op_b_i[4:0];
            ALU_SRL:  result_o = op_a_i >> op_b_i[4:0];
            ALU_SRA:  result_o = $signed(op_a_i) >>> op_b_i[4:0];
            ALU_SLT:  result_o = ($signed(op_a_i) < $signed(op_b_i)) ? 32'h00000001 : 32'h00000000;
            ALU_SLTU: result_o = (op_a_i < op_b_i) ? 32'h00000001 : 32'h00000000;
            ALU_BEQ:  branch_cond_o = (op_a_i == op_b_i);
            ALU_BNE:  branch_cond_o = (op_a_i != op_b_i);
            ALU_BLT:  branch_cond_o = ($signed(op_a_i) <  $signed(op_b_i));
            ALU_BGE:  branch_cond_o = ($signed(op_a_i) >= $signed(op_b_i));
            ALU_BLTU: branch_cond_o = (op_a_i <  op_b_i);
            ALU_BGEU: branch_cond_o = (op_a_i >= op_b_i);
            ALU_LUI:  result_o = op_b_i;

            default: begin
                result_o      = 32'h00000000;
                branch_cond_o = 1'b0;
            end
        endcase
    end

endmodule
