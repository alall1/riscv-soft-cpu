// cpu_core plus its instruction ROM and data RAM, both synchronous block RAMs.
//
// Used for simulation, and as the top level for a full-system build: with the
// memories in BRAM, synthesis cannot see through the program, so nothing in the
// core is folded away, and only clk_i, rst_i and debug_halt_o need pins.
// Synthesize cpu_core alone to measure the core without the memories.
module cpu_top #(
    parameter string PROGRAM_FILE = "program_file.mem",
    parameter int    IMEM_DEPTH   = 64,     // words
    parameter int    DMEM_DEPTH   = 64,     // words
    parameter bit    FORWARDING   = 1'b0    // pipelined core: forward instead of stalling
) (
    input  logic clk_i,
    input  logic rst_i,
    output logic debug_halt_o
);

    logic [31:0] imem_addr_w;
    logic        imem_en_w;
    logic [31:0] imem_rdata_w;

    logic [31:0] dmem_addr_w;
    logic        dmem_en_w;
    logic [3:0]  dmem_we_w;
    logic [31:0] dmem_wdata_w;
    logic [31:0] dmem_rdata_w;

    cpu_core #(
        .FORWARDING (FORWARDING)
    ) u_core (
        .clk_i        (clk_i),
        .rst_i        (rst_i),
        .imem_addr_o  (imem_addr_w),
        .imem_en_o    (imem_en_w),
        .imem_rdata_i (imem_rdata_w),
        .dmem_addr_o  (dmem_addr_w),
        .dmem_en_o    (dmem_en_w),
        .dmem_we_o    (dmem_we_w),
        .dmem_wdata_o (dmem_wdata_w),
        .dmem_rdata_i (dmem_rdata_w),
        .debug_halt_o (debug_halt_o)
    );

    instr_memory #(
        .DEPTH        (IMEM_DEPTH),
        .PROGRAM_FILE (PROGRAM_FILE)
    ) u_instr_mem (
        .clk_i   (clk_i),
        .en_i    (imem_en_w),
        .addr_i  (imem_addr_w),
        .rdata_o (imem_rdata_w)
    );

    data_memory #(
        .DEPTH (DMEM_DEPTH)
    ) u_data_mem (
        .clk_i   (clk_i),
        .en_i    (dmem_en_w),
        .we_i    (dmem_we_w),
        .addr_i  (dmem_addr_w),
        .wdata_i (dmem_wdata_w),
        .rdata_o (dmem_rdata_w)
    );

endmodule
