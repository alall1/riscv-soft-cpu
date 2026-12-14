// Data memory: word-wide RAM with byte write enables and one synchronous
// read/write port. Written so FPGA synthesis maps it to block RAM.
//
// On an enabled edge it either writes the bytes selected by we_i or, when we_i
// is 0, registers the word at addr_i into rdata_o. rdata_o holds otherwise
// (en_i low, or a write). Reads and writes never share a cycle, which is all
// the core needs, and it keeps synthesis from adding read-during-write bypass
// logic around the RAM on targets whose block RAM has separate read and write
// ports (iCE40, ECP5): with read-first semantics, Yosys added 78 flip-flops and
// a mux on the read data there.
// The core places store data in the right byte lanes and extracts and extends
// load data itself; this memory only sees whole words.
//
// Addresses wrap at DEPTH words.
module data_memory #(
    parameter int DEPTH = 64                        // words, power of two
) (
    input  logic        clk_i,
    input  logic        en_i,
    input  logic [3:0]  we_i,                       // byte write enables
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic [31:0] addr_i,                     // byte address; [1:0] and bits above DEPTH ignored
    /* verilator lint_on UNUSEDSIGNAL */
    input  logic [31:0] wdata_i,
    output logic [31:0] rdata_o
);

    localparam int AW = $clog2(DEPTH);

    (* ram_style = "block" *)
    logic [31:0] mem_r [0:DEPTH-1];
    logic [31:0] rdata_r;
    logic [AW-1:0] word_w;

    assign word_w = addr_i[AW+1:2];

    initial begin
        for (int i = 0; i < DEPTH; i++) begin
            mem_r[i] = 32'h00000000;
        end
    end

    always_ff @(posedge clk_i) begin
        if (en_i) begin
            if (we_i != 4'b0000) begin
                for (int b = 0; b < 4; b++) begin
                    if (we_i[b])
                        mem_r[word_w][8*b +: 8] <= wdata_i[8*b +: 8];
                end
            end else begin
                rdata_r <= mem_r[word_w];
            end
        end
    end

    assign rdata_o = rdata_r;

endmodule
