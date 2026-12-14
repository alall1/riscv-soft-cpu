// 32 x 32-bit register file, 2 combinational read ports, 1 synchronous write port.
// x0 is hardwired to zero.
module reg_file (
    input  logic        clk_i,
    input  logic        rst_i,

    input  logic        reg_write_i,
    input  logic [4:0]  rs1_addr_i,
    input  logic [4:0]  rs2_addr_i,
    input  logic [4:0]  rd_addr_i,
    input  logic [31:0] rd_wdata_i,

    output logic [31:0] rs1_data_o,
    output logic [31:0] rs2_data_o
);

    logic [31:0] regs_r [0:31];

    always_ff @(posedge clk_i) begin
        if (rst_i) begin
            for (int i = 0; i < 32; i++) begin
                regs_r[i] <= 32'h00000000;
            end
        end else if (reg_write_i && rd_addr_i != 5'd0) begin
            regs_r[rd_addr_i] <= rd_wdata_i;
        end
    end

    assign rs1_data_o = regs_r[rs1_addr_i];
    assign rs2_data_o = regs_r[rs2_addr_i];

endmodule
