// 32 x 32-bit register file, 2 combinational read ports, 1 synchronous write port.
// x0 is hardwired to zero.
//
// No reset on purpose: a resettable array must be built from flip-flops, while an
// unreset one maps to LUT RAM on an FPGA. Registers start at zero through the
// initial block (FPGA bitstreams load initial values); rst_i does not clear them.
//
// "Half-cycle WB": a read of the register being written this cycle returns the
// write data (write-through bypass), so WB -> ID needs no stall. This is a
// combinational bypass mux, not a negedge write.
module reg_file (
    input  logic        clk_i,

    input  logic        reg_write_i,
    input  logic [4:0]  rs1_addr_i,
    input  logic [4:0]  rs2_addr_i,
    input  logic [4:0]  rd_addr_i,
    input  logic [31:0] rd_wdata_i,

    output logic [31:0] rs1_data_o,
    output logic [31:0] rs2_data_o
);

    logic [31:0] regs_r [0:31];
    logic        wr_en_w;

    assign wr_en_w = reg_write_i && (rd_addr_i != 5'd0);

    initial begin
        for (int i = 0; i < 32; i++) begin
            regs_r[i] = 32'h00000000;
        end
    end

    always_ff @(posedge clk_i) begin
        if (wr_en_w) begin
            regs_r[rd_addr_i] <= rd_wdata_i;
        end
    end

    always_comb begin
        // half-cycle WB bypass (replace with the two commented lines below for the non-half-cycle-WB version)
        rs1_data_o = (wr_en_w && (rs1_addr_i == rd_addr_i)) ? rd_wdata_i : regs_r[rs1_addr_i];
        rs2_data_o = (wr_en_w && (rs2_addr_i == rd_addr_i)) ? rd_wdata_i : regs_r[rs2_addr_i];

        // rs1_data_o = regs_r[rs1_addr_i];
        // rs2_data_o = regs_r[rs2_addr_i];
    end

endmodule
