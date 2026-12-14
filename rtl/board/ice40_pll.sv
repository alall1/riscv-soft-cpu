// Core clock for the iCEBreaker: the 12 MHz oscillator pin, either straight
// (USE_PLL = 0) or through the iCE40 PLL. The divider values come from
// syn/board.py (Fout = 12 MHz * (DIVF + 1) / (2^DIVQ * (DIVR + 1))).
//
// SYNTHESIS is defined by syn/board.py; in simulation the PLL is a wire and
// locked_o is high, so the board top can be simulated at any clock.
module ice40_pll #(
    parameter bit       USE_PLL      = 1'b0,
    parameter bit [3:0] DIVR         = 4'd0,
    parameter bit [6:0] DIVF         = 7'd0,
    parameter bit [2:0] DIVQ         = 3'd0,
    parameter bit [2:0] FILTER_RANGE = 3'd1
) (
    input  logic pad_i,                         // the oscillator pin (package pin 35)
    output logic clk_o,
    output logic locked_o
);

`ifdef SYNTHESIS
    if (USE_PLL) begin : g_pll
        SB_PLL40_PAD #(
            .FEEDBACK_PATH ("SIMPLE"),
            .DIVR          (DIVR),
            .DIVF          (DIVF),
            .DIVQ          (DIVQ),
            .FILTER_RANGE  (FILTER_RANGE)
        ) u_pll (
            .PACKAGEPIN    (pad_i),
            .PLLOUTGLOBAL  (clk_o),
            .LOCK          (locked_o),
            .RESETB        (1'b1),
            .BYPASS        (1'b0)
        );
    end else begin : g_direct
        assign clk_o    = pad_i;
        assign locked_o = 1'b1;
    end
`else
    assign clk_o    = pad_i;
    assign locked_o = 1'b1;
`endif

endmodule
