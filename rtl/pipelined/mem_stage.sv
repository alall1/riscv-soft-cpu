// MEM: data memory access. The memory itself is outside the core (cpu_top.sv);
// this stage drives the dmem_* bus and returns the load data.
module mem_stage
    import cpu_defs_pkg::*;
(
    input  logic [31:0] alu_result_i,       // byte address
    input  logic [31:0] store_data_i,

    // control
    input  logic        mem_read_i,
    input  logic        mem_write_i,
    input  mem_op_t     mem_op_i,

    output logic [31:0] read_data_o,

    // data memory bus
    output logic [31:0] dmem_addr_o,
    output logic        dmem_read_o,
    output logic        dmem_write_o,
    output mem_op_t     dmem_op_o,
    output logic [31:0] dmem_wdata_o,
    input  logic [31:0] dmem_rdata_i
);

    assign dmem_addr_o  = alu_result_i;
    assign dmem_read_o  = mem_read_i;
    assign dmem_write_o = mem_write_i;
    assign dmem_op_o    = mem_op_i;
    assign dmem_wdata_o = store_data_i;
    assign read_data_o  = dmem_rdata_i;

endmodule
