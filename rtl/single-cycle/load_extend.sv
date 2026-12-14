// Load data: picks the addressed byte/halfword out of the word the data memory
// returned and sign- or zero-extends it.
module load_extend
    import cpu_defs_pkg::*;
(
    input  logic [31:0] rdata_i,                    // whole word from the data memory
    input  logic [1:0]  offset_i,                   // byte address [1:0] of the load
    input  mem_op_t     mem_op_i,
    output logic [31:0] data_o
);

    logic [7:0]  byte_w;
    logic [15:0] half_w;

    assign byte_w = rdata_i[8*offset_i +: 8];
    assign half_w = offset_i[1] ? rdata_i[31:16] : rdata_i[15:0];

    always_comb begin
        unique case (mem_op_i)
            MEM_BYTE:   data_o = {{24{byte_w[7]}}, byte_w};
            MEM_BYTE_U: data_o = {24'b0, byte_w};
            MEM_HALF:   data_o = {{16{half_w[15]}}, half_w};
            MEM_HALF_U: data_o = {16'b0, half_w};
            default:    data_o = rdata_i;           // MEM_WORD
        endcase
    end

endmodule
