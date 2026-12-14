// IF/ID pipeline register. Flush has priority over stall.
//
// The instruction itself is held in the instruction memory's output register
// (imem_rdata_i), which loads on the same edges as this register (the IF stage
// disables the memory when stalled). That register cannot be reset or flushed,
// so a valid bit is kept here instead, and an invalid slot reads as a NOP.
module if_id_reg (
    input  logic        clk_i,
    input  logic        rst_i,

    input  logic        flush_i,
    input  logic        stall_i,

    input  logic [31:0] if_pc_i,
    input  logic [31:0] if_pc_plus_4_i,
    input  logic [31:0] imem_rdata_i,       // instruction memory output register

    output logic [31:0] id_instr_o,
    output logic [31:0] id_pc_o,
    output logic [31:0] id_pc_plus_4_o
);

    logic        valid_r;
    logic [31:0] pc_r;
    logic [31:0] pc_plus_4_r;

    always_ff @(posedge clk_i) begin
        if (rst_i || flush_i) begin
            valid_r     <= 1'b0;
            pc_r        <= 32'h00000000;
            pc_plus_4_r <= 32'h00000000;
        end else if (!stall_i) begin
            valid_r     <= 1'b1;
            pc_r        <= if_pc_i;
            pc_plus_4_r <= if_pc_plus_4_i;
        end
    end

    assign id_instr_o     = valid_r ? imem_rdata_i : 32'h00000013;     // NOP when invalid
    assign id_pc_o        = pc_r;
    assign id_pc_plus_4_o = pc_plus_4_r;

endmodule
