// EX/MEM pipeline register.
module ex_mem_reg
    import cpu_defs_pkg::*;
(
    input  logic        clk_i,
    input  logic        rst_i,

    // datapath
    input  logic [31:0] ex_alu_result_i,
    input  logic [31:0] ex_store_data_i,
    input  logic [31:0] ex_pc_plus_4_i,
    input  logic [4:0]  ex_rd_addr_i,
    input  logic        ex_is_ebreak_i,

    output logic [31:0] mem_alu_result_o,
    output logic [31:0] mem_store_data_o,
    output logic [31:0] mem_pc_plus_4_o,
    output logic [4:0]  mem_rd_addr_o,
    output logic        mem_is_ebreak_o,

    // control
    input  logic        ex_reg_write_i,
    input  logic        ex_mem_read_i,
    input  logic        ex_mem_write_i,
    input  logic        ex_mem_to_reg_i,
    input  logic        ex_jump_write_i,
    input  mem_op_t     ex_mem_op_i,

    output logic        mem_reg_write_o,
    output logic        mem_mem_read_o,
    output logic        mem_mem_write_o,
    output logic        mem_mem_to_reg_o,
    output logic        mem_jump_write_o,
    output mem_op_t     mem_mem_op_o
);

    always_ff @(posedge clk_i) begin
        if (rst_i) begin
            mem_alu_result_o <= 32'h00000000;
            mem_store_data_o <= 32'h00000000;
            mem_pc_plus_4_o  <= 32'h00000000;
            mem_rd_addr_o    <= 5'b00000;
            mem_is_ebreak_o  <= 1'b0;

            mem_reg_write_o  <= 1'b0;
            mem_mem_read_o   <= 1'b0;
            mem_mem_write_o  <= 1'b0;
            mem_mem_to_reg_o <= 1'b0;
            mem_jump_write_o <= 1'b0;
            mem_mem_op_o     <= MEM_WORD;
        end else begin
            mem_alu_result_o <= ex_alu_result_i;
            mem_store_data_o <= ex_store_data_i;
            mem_pc_plus_4_o  <= ex_pc_plus_4_i;
            mem_rd_addr_o    <= ex_rd_addr_i;
            mem_is_ebreak_o  <= ex_is_ebreak_i;

            mem_reg_write_o  <= ex_reg_write_i;
            mem_mem_read_o   <= ex_mem_read_i;
            mem_mem_write_o  <= ex_mem_write_i;
            mem_mem_to_reg_o <= ex_mem_to_reg_i;
            mem_jump_write_o <= ex_jump_write_i;
            mem_mem_op_o     <= ex_mem_op_i;
        end
    end

endmodule
