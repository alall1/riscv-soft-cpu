// Data-memory request: turns a load/store into a word-wide access with byte
// write enables. Store data is replicated into every lane it could occupy
// (sb: 4 copies of the byte, sh: 2 copies of the half), so the byte enables
// alone pick the lanes and no shifter is needed.
//
// Only naturally aligned accesses are supported (halfwords on even addresses,
// words on multiples of 4). A misaligned access is not trapped: it touches the
// wrong bytes. Simulation stops with an error when one is issued.
module dmem_request
    import cpu_defs_pkg::*;
(
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic        clk_i,                      // only for the simulation check
    /* verilator lint_on UNUSEDSIGNAL */

    input  logic [31:0] addr_i,                     // byte address (ALU result)
    input  logic [31:0] store_data_i,               // rs2
    input  logic        mem_read_i,
    input  logic        mem_write_i,
    input  mem_op_t     mem_op_i,

    output logic [31:0] dmem_addr_o,
    output logic        dmem_en_o,
    output logic [3:0]  dmem_we_o,
    output logic [31:0] dmem_wdata_o
);

    logic [3:0] size_mask_w;                        // bytes touched, before shifting to the offset
    logic       misaligned_w;

    always_comb begin
        unique case (mem_op_i)
            MEM_BYTE, MEM_BYTE_U: begin
                size_mask_w  = 4'b0001;
                dmem_wdata_o = {4{store_data_i[7:0]}};
                misaligned_w = 1'b0;
            end
            MEM_HALF, MEM_HALF_U: begin
                size_mask_w  = 4'b0011;
                dmem_wdata_o = {2{store_data_i[15:0]}};
                misaligned_w = addr_i[0];
            end
            default: begin                          // MEM_WORD
                size_mask_w  = 4'b1111;
                dmem_wdata_o = store_data_i;
                misaligned_w = (addr_i[1:0] != 2'b00);
            end
        endcase
    end

    assign dmem_addr_o = addr_i;
    assign dmem_en_o   = mem_read_i || mem_write_i;
    assign dmem_we_o   = mem_write_i ? (size_mask_w << addr_i[1:0]) : 4'b0000;

`ifndef SYNTHESIS
    always_ff @(posedge clk_i) begin
        if (dmem_en_o && misaligned_w)
            $error("misaligned %0s at 0x%08x (op %0d) is not supported",
                   mem_write_i ? "store" : "load", addr_i, mem_op_i);
    end
`else
    logic unused_w;
    assign unused_w = misaligned_w;
`endif

endmodule
