// Word-addressed instruction ROM, loaded from a hex file with $readmemh.
module instr_memory #(
    parameter int    DEPTH        = 64,
    parameter string PROGRAM_FILE = "program.mem"
) (
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic [31:0] addr_i,     // byte address (PC); [1:0] ignored (word aligned)
    /* verilator lint_on UNUSEDSIGNAL */
    output logic [31:0] instr_o
);

    localparam int AW = $clog2(DEPTH);

    logic [31:0] mem_r [0:DEPTH-1];

    initial begin
        for (int i = 0; i < DEPTH; i++) begin
            mem_r[i] = 32'h00000013;    // (NOP) addi x0, x0, 0
        end

        $readmemh(PROGRAM_FILE, mem_r);
    end

    always_comb begin
        if (32'(addr_i[31:2]) < DEPTH)  // verifying PC is in-range
            instr_o = mem_r[addr_i[AW+1:2]];
        else
            instr_o = 32'h00000013;     // (NOP) addi x0, x0, 0
    end

endmodule
