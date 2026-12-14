// MEM/WB pipeline register.
module mem_wb_reg (
    input  logic        clk_i,
    input  logic        rst_i,

    // datapath
    input  logic [31:0] mem_alu_result_i,
    input  logic [31:0] mem_read_data_i,
    input  logic [31:0] mem_pc_plus_4_i,
    input  logic [4:0]  mem_rd_addr_i,
    input  logic        mem_is_ebreak_i,

    output logic [31:0] wb_alu_result_o,
    output logic [31:0] wb_read_data_o,
    output logic [31:0] wb_pc_plus_4_o,
    output logic [4:0]  wb_rd_addr_o,
    output logic        wb_is_ebreak_o,

    // control
    input  logic        mem_reg_write_i,
    input  logic        mem_mem_to_reg_i,
    input  logic        mem_jump_write_i,

    output logic        wb_reg_write_o,
    output logic        wb_mem_to_reg_o,
    output logic        wb_jump_write_o
);

    always_ff @(posedge clk_i) begin
        if (rst_i) begin
            wb_alu_result_o <= 32'h00000000;
            wb_read_data_o  <= 32'h00000000;
            wb_pc_plus_4_o  <= 32'h00000000;
            wb_rd_addr_o    <= 5'b00000;
            wb_is_ebreak_o  <= 1'b0;

            wb_reg_write_o  <= 1'b0;
            wb_mem_to_reg_o <= 1'b0;
            wb_jump_write_o <= 1'b0;
        end else begin
            wb_alu_result_o <= mem_alu_result_i;
            wb_read_data_o  <= mem_read_data_i;
            wb_pc_plus_4_o  <= mem_pc_plus_4_i;
            wb_rd_addr_o    <= mem_rd_addr_i;
            wb_is_ebreak_o  <= mem_is_ebreak_i;

            wb_reg_write_o  <= mem_reg_write_i;
            wb_mem_to_reg_o <= mem_mem_to_reg_i;
            wb_jump_write_o <= mem_jump_write_i;
        end
    end

endmodule
