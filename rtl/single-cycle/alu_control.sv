module alu_control
    import cpu_defs_pkg::*;
(
    input  alu_op_t     alu_op_i,
    input  logic [2:0]  funct3_i,
    input  logic [6:0]  funct7_i,
    output alu_ctrl_t   alu_ctrl_o
);

    always_comb begin
        alu_ctrl_o = ALU_ADD;

        case (alu_op_i)
            ALUOP_RTYPE: begin  // R-type ops
                case ({funct7_i, funct3_i})
                    {7'b0000000, 3'b000}: alu_ctrl_o = ALU_ADD;
                    {7'b0100000, 3'b000}: alu_ctrl_o = ALU_SUB;
                    {7'b0000000, 3'b100}: alu_ctrl_o = ALU_XOR;
                    {7'b0000000, 3'b110}: alu_ctrl_o = ALU_OR;
                    {7'b0000000, 3'b111}: alu_ctrl_o = ALU_AND;
                    {7'b0000000, 3'b001}: alu_ctrl_o = ALU_SLL;
                    {7'b0000000, 3'b101}: alu_ctrl_o = ALU_SRL;
                    {7'b0100000, 3'b101}: alu_ctrl_o = ALU_SRA;
                    {7'b0000000, 3'b010}: alu_ctrl_o = ALU_SLT;
                    {7'b0000000, 3'b011}: alu_ctrl_o = ALU_SLTU;
                    default: alu_ctrl_o = ALU_ADD;
                endcase
            end

            ALUOP_ITYPE: begin  // I-type ops (not loads)
                case (funct3_i)
                    3'b000: alu_ctrl_o = ALU_ADD;
                    3'b100: alu_ctrl_o = ALU_XOR;
                    3'b110: alu_ctrl_o = ALU_OR;
                    3'b111: alu_ctrl_o = ALU_AND;
                    3'b001: begin
                        if (funct7_i == 7'b0000000) alu_ctrl_o = ALU_SLL;
                        else alu_ctrl_o = ALU_ADD;
                    end
                    3'b101: begin
                        if (funct7_i == 7'b0000000) alu_ctrl_o = ALU_SRL;
                        else if (funct7_i == 7'b0100000) alu_ctrl_o = ALU_SRA;
                        else alu_ctrl_o = ALU_ADD;
                    end
                    3'b010: alu_ctrl_o = ALU_SLT;
                    3'b011: alu_ctrl_o = ALU_SLTU;

                    default: alu_ctrl_o = ALU_ADD;
                endcase
            end

            ALUOP_LOADS,        // I-type load ops
            ALUOP_STYPE: begin  // S-type ops
                alu_ctrl_o = ALU_ADD;
            end

            ALUOP_BTYPE: begin  // B-type ops
                case (funct3_i)
                    3'b000: alu_ctrl_o = ALU_BEQ;
                    3'b001: alu_ctrl_o = ALU_BNE;
                    3'b100: alu_ctrl_o = ALU_BLT;
                    3'b101: alu_ctrl_o = ALU_BGE;
                    3'b110: alu_ctrl_o = ALU_BLTU;
                    3'b111: alu_ctrl_o = ALU_BGEU;
                    default: alu_ctrl_o = ALU_BEQ;
                endcase
            end

            ALUOP_JALR: begin   // JALR
                alu_ctrl_o = ALU_ADD;
            end

            ALUOP_LUI: begin    // LUI (result = imm)
                alu_ctrl_o = ALU_LUI;
            end

            default: begin
                alu_ctrl_o = ALU_ADD;
            end

        endcase
    end

endmodule
