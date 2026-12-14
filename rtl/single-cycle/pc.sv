// Program counter register (synchronous, active-high reset).
module pc (
    input  logic        clk_i,
    input  logic        rst_i,

    input  logic [31:0] pc_next_i,
    output logic [31:0] pc_o
);

    logic [31:0] pc_r;

    always_ff @(posedge clk_i) begin
        if (rst_i)
            pc_r <= 32'h00000000;
        else
            pc_r <= pc_next_i;
    end

    assign pc_o = pc_r;

endmodule
