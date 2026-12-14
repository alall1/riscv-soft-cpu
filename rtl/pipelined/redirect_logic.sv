// Branch / jump redirect decision (resolved in EX).
module redirect_logic (
    input  logic [31:0] pc_plus_imm_i,
    input  logic        branch_i,
    input  logic        branch_cond_i,
    input  logic        jal_i,
    input  logic        jalr_i,
    input  logic [31:0] alu_result_i,
    output logic [31:0] redirect_target_o,
    output logic        redirect_taken_o
);

    always_comb begin
        if (jalr_i) begin
            redirect_target_o = alu_result_i & 32'hFFFFFFFE;   // alu_result with bottom bit set to 0
            redirect_taken_o  = 1'b1;
        end else if (jal_i || (branch_i && branch_cond_i)) begin
            redirect_target_o = pc_plus_imm_i;
            redirect_taken_o  = 1'b1;
        end else begin
            redirect_target_o = 32'h00000000;
            redirect_taken_o  = 1'b0;
        end
    end

endmodule
