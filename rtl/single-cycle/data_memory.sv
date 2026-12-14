// Byte-addressed data memory: synchronous write, combinational read.
module data_memory
    import cpu_defs_pkg::*;
#(
    parameter int DEPTH = 64            // depth in 32-bit words
) (
    input  logic        clk_i,

    input  logic        mem_read_i,
    input  logic        mem_write_i,
    input  mem_op_t     mem_op_i,       // funct3 from instruction
    input  logic [31:0] addr_i,         // byte address
    input  logic [31:0] wdata_i,
    output logic [31:0] rdata_o
);

    logic [7:0] mem_r [0:(4*DEPTH)-1];

    initial begin
        for (int i = 0; i < 4*DEPTH; i++) begin
            mem_r[i] = 8'h00;           // initialize all memory to 0
        end
    end

    always_ff @(posedge clk_i) begin
        if (mem_write_i) begin
            case (mem_op_i)
                MEM_BYTE: begin
                    mem_r[addr_i]     <= wdata_i[7:0];
                end

                MEM_HALF: begin
                    mem_r[addr_i]     <= wdata_i[7:0];
                    mem_r[addr_i + 1] <= wdata_i[15:8];
                end

                MEM_WORD: begin
                    mem_r[addr_i]     <= wdata_i[7:0];
                    mem_r[addr_i + 1] <= wdata_i[15:8];
                    mem_r[addr_i + 2] <= wdata_i[23:16];
                    mem_r[addr_i + 3] <= wdata_i[31:24];
                end

                default: ;
            endcase
        end
    end

    always_comb begin
        rdata_o = 32'h00000000;

        if (mem_read_i) begin
            case (mem_op_i)
                MEM_BYTE:   rdata_o = {{24{mem_r[addr_i][7]}}, mem_r[addr_i]};
                MEM_HALF:   rdata_o = {{16{mem_r[addr_i + 1][7]}}, mem_r[addr_i + 1], mem_r[addr_i]};
                MEM_WORD:   rdata_o = {mem_r[addr_i + 3], mem_r[addr_i + 2], mem_r[addr_i + 1], mem_r[addr_i]};
                MEM_BYTE_U: rdata_o = {24'b0, mem_r[addr_i]};
                MEM_HALF_U: rdata_o = {16'b0, mem_r[addr_i + 1], mem_r[addr_i]};
                default:    rdata_o = 32'h00000000;
            endcase
        end
    end

endmodule
