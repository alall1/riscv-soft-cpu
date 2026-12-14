// 32-bit 2:1 mux. y_o = sel_i ? b_i : a_i
module mux32 (
    input  logic [31:0] a_i,    // selected when sel_i = 0
    input  logic [31:0] b_i,    // selected when sel_i = 1
    input  logic        sel_i,
    output logic [31:0] y_o
);

    assign y_o = sel_i ? b_i : a_i;

endmodule
