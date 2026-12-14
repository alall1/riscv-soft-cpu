// IF/ID pipeline register. Flush has priority over stall.
module if_id_reg (
    input  logic        clk_i,
    input  logic        rst_i,

    input  logic        flush_i,
    input  logic        stall_i,

    input  logic [31:0] if_instr_i,
    input  logic [31:0] if_pc_i,
    input  logic [31:0] if_pc_plus_4_i,
    input  logic        if_is_ebreak_i,

    output logic [31:0] id_instr_o,
    output logic [31:0] id_pc_o,
    output logic [31:0] id_pc_plus_4_o,
    output logic        id_is_ebreak_o
);

    always_ff @(posedge clk_i) begin
        if (rst_i || flush_i) begin
            id_instr_o     <= 32'h00000013;     // NOP
            id_pc_o        <= 32'h00000000;
            id_pc_plus_4_o <= 32'h00000000;
            id_is_ebreak_o <= 1'b0;
        end else if (!stall_i) begin
            id_instr_o     <= if_instr_i;
            id_pc_o        <= if_pc_i;
            id_pc_plus_4_o <= if_pc_plus_4_i;
            id_is_ebreak_o <= if_is_ebreak_i;
        end
    end

endmodule
