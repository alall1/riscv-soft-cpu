// Timing harness for measuring cpu_core on an FPGA with place and route.
//
// The bare core has 166 data pins (64 in, 102 out), with no flops on most of
// them, so a timing report on it is either I/O-constraint driven or impossible
// to place on a small part. This wrapper fixes both:
//
//   * every core input comes from a flop and every core output goes into a flop,
//     so all timing paths through the core are register to register and the
//     reported Fmax is the core's own;
//   * the inputs are filled from a shift register fed by scan_i, and the outputs
//     are folded into a rotating signature register (a MISR) whose top bit is
//     scan_o. Every output bit reaches scan_o and every input bit comes from a
//     pin, so synthesis cannot constant-fold or remove any core logic, and the
//     design needs only 4 pins (clk_i, rst_i, scan_i, scan_o).
//
// The MISR rotates before XORing, so two core outputs that happen to be equal
// land in different bits and do not cancel each other.
//
// Use it for timing only. Its own flops and XORs add area, so take area numbers
// from cpu_core alone (syn/synth.py without --harness).
//
// Caveat: the memories are not in the path. For the single-cycle core the real
// critical path is PC -> imem -> decode -> ALU -> dmem -> register file; here it
// is cut at imem_addr_o/imem_rdata_i and dmem_*, so its Fmax is optimistic by
// the two memory read times. The pipelined core's stages are cut the same way,
// but each memory read sits in its own stage there, so the error is smaller.
module timing_harness
    import cpu_defs_pkg::*;
(
    input  logic clk_i,
    input  logic rst_i,
    input  logic scan_i,
    output logic scan_o
);

    localparam int OpW  = $bits(mem_op_t);
    localparam int InW  = 32 + 32;                          // imem_rdata, dmem_rdata
    localparam int OutW = 32 + 32 + 1 + 1 + OpW + 32 + 1;   // see core_out_w

    // ------------------------------------------------------------------
    // Inputs: shift register from scan_i, registered into the core
    // ------------------------------------------------------------------
    logic [InW-1:0] in_r;
    logic           rst_r;              // reset also comes from a flop, not a pin

    always_ff @(posedge clk_i) begin
        in_r  <= {in_r[InW-2:0], scan_i};
        rst_r <= rst_i;
    end

    // ------------------------------------------------------------------
    // Core
    // ------------------------------------------------------------------
    logic [31:0] imem_addr_w;
    logic [31:0] dmem_addr_w;
    logic        dmem_read_w;
    logic        dmem_write_w;
    mem_op_t     dmem_op_w;
    logic [31:0] dmem_wdata_w;
    logic        debug_halt_w;

    // keep_hierarchy: optimize the core on its own, as in the area run, so the
    // harness flops cannot be absorbed into it (e.g. into a RAM's address register)
    (* keep_hierarchy *)
    cpu_core u_core (
        .clk_i        (clk_i),
        .rst_i        (rst_r),
        .imem_addr_o  (imem_addr_w),
        .imem_rdata_i (in_r[31:0]),
        .dmem_addr_o  (dmem_addr_w),
        .dmem_read_o  (dmem_read_w),
        .dmem_write_o (dmem_write_w),
        .dmem_op_o    (dmem_op_w),
        .dmem_wdata_o (dmem_wdata_w),
        .dmem_rdata_i (in_r[63:32]),
        .debug_halt_o (debug_halt_w)
    );

    // ------------------------------------------------------------------
    // Outputs: registered, then folded into a rotating signature
    // ------------------------------------------------------------------
    logic [OutW-1:0] core_out_w;
    logic [OutW-1:0] out_r;
    logic [OutW-1:0] misr_r;

    assign core_out_w = {imem_addr_w, dmem_addr_w, dmem_read_w, dmem_write_w,
                         OpW'(dmem_op_w), dmem_wdata_w, debug_halt_w};

    always_ff @(posedge clk_i) begin
        out_r  <= core_out_w;
        misr_r <= {misr_r[OutW-2:0], misr_r[OutW-1]} ^ out_r;
    end

    assign scan_o = misr_r[OutW-1];

endmodule
