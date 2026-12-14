// 8N1 UART transmitter. Sends data_i when valid_i is high and ready_o is high.
module uart_tx #(
    parameter int CLKS_PER_BIT = 104            // clock / baud rate
) (
    input  logic       clk_i,
    input  logic       rst_i,
    input  logic       valid_i,
    input  logic [7:0] data_i,
    output logic       ready_o,
    output logic       tx_o
);

    localparam int CW = $clog2(CLKS_PER_BIT);

    logic [9:0]    shift_r;                     // stop bit, data (LSB first), start bit
    logic [3:0]    bits_r;                      // bits left to send
    logic [CW-1:0] div_r;

    assign ready_o = (bits_r == 4'd0);
    assign tx_o    = ready_o ? 1'b1 : shift_r[0];

    always_ff @(posedge clk_i) begin
        if (rst_i) begin
            bits_r  <= 4'd0;
            div_r   <= '0;
            shift_r <= '1;
        end else if (ready_o) begin
            if (valid_i) begin
                shift_r <= {1'b1, data_i, 1'b0};
                bits_r  <= 4'd10;
                div_r   <= CW'(CLKS_PER_BIT - 1);
            end
        end else if (div_r == '0) begin
            shift_r <= {1'b1, shift_r[9:1]};
            bits_r  <= bits_r - 4'd1;
            div_r   <= CW'(CLKS_PER_BIT - 1);
        end else begin
            div_r <= div_r - 1'b1;
        end
    end

endmodule
