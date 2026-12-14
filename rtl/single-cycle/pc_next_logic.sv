module pc_next_logic (
    input  logic [31:0] pc_plus_4_i,
    input  logic [31:0] pc_plus_imm_i,
    input  logic        branch_i,
    input  logic        branch_cond_i,
    input  logic        jal_i,
    input  logic        jalr_i,
    input  logic [31:0] alu_result_i,
    output logic [31:0] pc_next_o
);

    always_comb begin
        if (jalr_i) begin
            pc_next_o = alu_result_i & 32'hFFFFFFFE;    // alu_result with bottom bit set to 0
        end else if (jal_i || (branch_i && branch_cond_i)) begin
            pc_next_o = pc_plus_imm_i;
        end else begin
            pc_next_o = pc_plus_4_i;
        end
    end

endmodule
