// MEM: data memory access.
module mem_stage
    import cpu_defs_pkg::*;
(
    input  logic        clk_i,

    input  logic [31:0] alu_result_i,       // byte address
    input  logic [31:0] store_data_i,

    // control
    input  logic        mem_read_i,
    input  logic        mem_write_i,
    input  mem_op_t     mem_op_i,

    output logic [31:0] read_data_o
);

    data_memory u_data_mem (
        .clk_i       (clk_i),
        .mem_read_i  (mem_read_i),
        .mem_write_i (mem_write_i),
        .mem_op_i    (mem_op_i),
        .addr_i      (alu_result_i),
        .wdata_i     (store_data_i),
        .rdata_o     (read_data_o)
    );

endmodule
