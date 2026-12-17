// Instruction memory: word-wide ROM with one synchronous read port, loaded from
// a hex file with $readmemh. Written so FPGA synthesis maps it to block RAM.
//
// rdata_o is the BRAM output register: it shows the word at the address given
// on the previous enabled clock edge, and holds while en_i is low. It has no
// reset (iCE40 block RAM cannot reset its output), so the core must not use it
// on the first cycle after reset without having asked for it.
//
// Addresses wrap at DEPTH words; there is no out-of-range check, because a mux
// after the RAM would keep its output register from being used.
module instr_memory #(
    parameter int    DEPTH        = 64,             // words, power of two
    parameter string PROGRAM_FILE = "program.mem"
) (
    input  logic        clk_i,
    input  logic        en_i,
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic [31:0] addr_i,                     // byte address; [1:0] and bits above DEPTH ignored
    /* verilator lint_on UNUSEDSIGNAL */
    output logic [31:0] rdata_o
);

    localparam int AW = $clog2(DEPTH);

    (* ram_style = "block", rom_style = "block" *)
    logic [31:0] mem_r [0:DEPTH-1];
    logic [31:0] rdata_r;

    // Words past the end of the program read as NOP. In synthesis the fill is
    // left out: Yosys lets these assignments override the $readmemh contents
    // (the ROM came out all NOPs on the board), so syn/synth.py instead pads
    // the program file to DEPTH words and defines SYNTHESIS.
    initial begin
`ifndef SYNTHESIS
        for (int i = 0; i < DEPTH; i++) begin
            mem_r[i] = 32'h00000013;                // (NOP) addi x0, x0, 0
        end
`endif

        $readmemh(PROGRAM_FILE, mem_r);
    end

    always_ff @(posedge clk_i) begin
        if (en_i)
            rdata_r <= mem_r[addr_i[AW+1:2]];
    end

    assign rdata_o = rdata_r;

endmodule
