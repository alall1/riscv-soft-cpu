// Simulation top: cpu_core plus its instruction ROM and data RAM.
// Synthesize cpu_core (not this wrapper) to measure the core itself.
module cpu_top
    import cpu_defs_pkg::*;
#(
    parameter string PROGRAM_FILE = "program_file.mem",
    parameter int    IMEM_DEPTH   = 64,     // words
    parameter int    DMEM_DEPTH   = 64      // words
) (
    input  logic clk_i,
    input  logic rst_i,
    output logic debug_halt_o
);

    logic [31:0] imem_addr_w;
    logic [31:0] imem_rdata_w;

    logic [31:0] dmem_addr_w;
    logic        dmem_read_w;
    logic        dmem_write_w;
    mem_op_t     dmem_op_w;
    logic [31:0] dmem_wdata_w;
    logic [31:0] dmem_rdata_w;

    cpu_core u_core (
        .clk_i        (clk_i),
        .rst_i        (rst_i),
        .imem_addr_o  (imem_addr_w),
        .imem_rdata_i (imem_rdata_w),
        .dmem_addr_o  (dmem_addr_w),
        .dmem_read_o  (dmem_read_w),
        .dmem_write_o (dmem_write_w),
        .dmem_op_o    (dmem_op_w),
        .dmem_wdata_o (dmem_wdata_w),
        .dmem_rdata_i (dmem_rdata_w),
        .debug_halt_o (debug_halt_o)
    );

    instr_memory #(
        .DEPTH        (IMEM_DEPTH),
        .PROGRAM_FILE (PROGRAM_FILE)
    ) u_instr_mem (
        .addr_i  (imem_addr_w),
        .instr_o (imem_rdata_w)
    );

    data_memory #(
        .DEPTH (DMEM_DEPTH)
    ) u_data_mem (
        .clk_i       (clk_i),
        .mem_read_i  (dmem_read_w),
        .mem_write_i (dmem_write_w),
        .mem_op_i    (dmem_op_w),
        .addr_i      (dmem_addr_w),
        .wdata_i     (dmem_wdata_w),
        .rdata_o     (dmem_rdata_w)
    );

endmodule
