// Program counter register (synchronous, active-high reset) with stall.
module pc #(
    parameter logic [31:0] RESET_PC = 32'h00000000
) (
    input  logic        clk_i,
    input  logic        rst_i,

    input  logic        stall_i,        // hold the current PC
    input  logic [31:0] pc_next_i,
    output logic [31:0] pc_o
);

    logic [31:0] pc_r;

    always_ff @(posedge clk_i) begin
        if (rst_i)
            pc_r <= RESET_PC;
        else if (!stall_i)
            pc_r <= pc_next_i;
    end

    assign pc_o = pc_r;

endmodule
