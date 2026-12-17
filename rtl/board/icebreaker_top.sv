// iCEBreaker v1.1b (iCE40UP5K-SG48) top: one core with its block RAM memories,
// run over and over on one program, with every run checked on the board.
//
// Each run: hold the core in reset for 4 cycles, release it, and count clock
// edges until debug_halt_o (ebreak), the same count tb/utils.run_program
// makes in simulation. While it runs, every store the core issues is folded
// into a 32-bit signature (store_sig below; syn/board.py computes the expected
// value from the reference model). A run passes when both the cycle count and
// the signature equal the expected values baked in at build time, so a core
// that computes a wrong result, takes a different path or hangs (timeout) at
// this clock fails the run. The data RAM and register file are not cleared
// between runs, so the program must write data before reading it (the
// benchmark programs do).
//
// Reporting, twice a second, over the FTDI UART (115200 8N1, second channel):
//   runs=XXXXXXXX fails=XXXXXXXX cyc=XXXXXXXX/XXXXXXXX sig=XXXXXXXX/XXXXXXXX PASS
// (hex; cyc and sig are last run / expected; PASS, FAIL, or WAIT before the
// first run), and on the LEDs:
//   LEDG_N  green: at least one run, no failures       LEDR_N  red: any failure
//   LED1    heartbeat, about 1 Hz (the clock runs)      LED2    toggles every 65536 runs
//   LED3    last run's cycle count was right            LED4    last run's signature was right
//   LED5    a run timed out (the core never reached ebreak)
// The user button (BTN_N) clears the counters. All logic runs on the core
// clock, including the UART (its divider is set for the built frequency).
module icebreaker_top #(
    parameter string PROGRAM_FILE = "program.mem",
    parameter int    CLK_HZ       = 12_000_000,     // core clock as built
    parameter int    BAUD         = 115_200,
    parameter bit    FORWARDING   = 1'b0,           // pipelined core only
    parameter bit [31:0] EXP_CYCLES = 32'd0,
    parameter bit [31:0] EXP_SIG    = 32'd0,
    parameter int    POR_BITS     = 22,             // power-on wait: 2^POR_BITS clocks (~150 ms at 28 MHz)
    parameter int    REPORT_CLKS  = CLK_HZ / 2,     // clocks between UART reports
    // PLL (see ice40_pll.sv)
    parameter bit       USE_PLL      = 1'b0,
    parameter bit [3:0] PLL_DIVR     = 4'd0,
    parameter bit [6:0] PLL_DIVF     = 7'd0,
    parameter bit [2:0] PLL_DIVQ     = 3'd0,
    parameter bit [2:0] PLL_FILTER   = 3'd1
) (
    input  logic CLK,
    input  logic BTN_N,
    input  logic RX,
    output logic TX,
    output logic LEDR_N,
    output logic LEDG_N,
    output logic LED1,
    output logic LED2,
    output logic LED3,
    output logic LED4,
    output logic LED5
);

    // ------------------------------------------------------------------
    // Clock and power-on reset
    // ------------------------------------------------------------------
    logic clk;
    logic locked_w;

    ice40_pll #(
        .USE_PLL      (USE_PLL),
        .DIVR         (PLL_DIVR),
        .DIVF         (PLL_DIVF),
        .DIVQ         (PLL_DIVQ),
        .FILTER_RANGE (PLL_FILTER)
    ) u_pll (
        .pad_i    (CLK),
        .clk_o    (clk),
        .locked_o (locked_w)
    );

    // Wait 2^POR_BITS clocks after the PLL locks: also covers the time iCE40
    // block RAM needs after configuration before it can be read.
    // power-up values: iCE40 flops start at 0 after configuration
    /* verilator lint_off PROCASSINIT */
    logic [POR_BITS:0] por_r = '0;
    /* verilator lint_on PROCASSINIT */
    logic              rst;

    always_ff @(posedge clk) begin
        if (!locked_w)
            por_r <= '0;
        else if (!por_r[POR_BITS])
            por_r <= por_r + 1'b1;
    end
    assign rst = !por_r[POR_BITS];

    // button (pressed = low), synchronized
    logic [1:0] btn_sync_r;
    always_ff @(posedge clk) btn_sync_r <= {btn_sync_r[0], !BTN_N};
    logic clear_w;
    assign clear_w = btn_sync_r[1];

    // ------------------------------------------------------------------
    // Core and memories
    // ------------------------------------------------------------------
    logic [31:0] imem_addr_w;
    logic        imem_en_w;
    logic [31:0] imem_rdata_w;
    logic [31:0] dmem_addr_w;
    logic        dmem_en_w;
    logic [3:0]  dmem_we_w;
    logic [31:0] dmem_wdata_w;
    logic [31:0] dmem_rdata_w;
    logic        halt_w;
    logic        core_rst_w;

`ifdef CORE_HAS_FORWARDING
    cpu_core #(
        .FORWARDING (FORWARDING)
    ) u_core (
`else
    cpu_core u_core (
`endif
        .clk_i        (clk),
        .rst_i        (core_rst_w),
        .imem_addr_o  (imem_addr_w),
        .imem_en_o    (imem_en_w),
        .imem_rdata_i (imem_rdata_w),
        .dmem_addr_o  (dmem_addr_w),
        .dmem_en_o    (dmem_en_w),
        .dmem_we_o    (dmem_we_w),
        .dmem_wdata_o (dmem_wdata_w),
        .dmem_rdata_i (dmem_rdata_w),
        .debug_halt_o (halt_w)
    );

    instr_memory #(
        .DEPTH        (64),
        .PROGRAM_FILE (PROGRAM_FILE)
    ) u_instr_mem (
        .clk_i   (clk),
        .en_i    (imem_en_w),
        .addr_i  (imem_addr_w),
        .rdata_o (imem_rdata_w)
    );

    data_memory #(
        .DEPTH (64)
    ) u_data_mem (
        .clk_i   (clk),
        .en_i    (dmem_en_w),
        .we_i    (dmem_we_w),
        .addr_i  (dmem_addr_w),
        .wdata_i (dmem_wdata_w),
        .rdata_o (dmem_rdata_w)
    );

    // ------------------------------------------------------------------
    // Run control and checking
    // ------------------------------------------------------------------
    typedef enum logic [1:0] {S_RESET, S_RUN, S_GAP} state_e;
    localparam bit [31:0] TIMEOUT = EXP_CYCLES * 4 + 64;

    state_e      state_r;
    logic [3:0]  step_r;                // reset / gap length
    logic [31:0] cycles_r;
    logic [31:0] sig_r;
    logic [31:0] runs_r;
    logic [31:0] fails_r;
    logic [31:0] last_cycles_r;
    logic [31:0] last_sig_r;
    logic        cyc_ok_r;
    logic        sig_ok_r;
    logic        timed_out_r;

    assign core_rst_w = (state_r != S_RUN);

    // store signature: rotate, then fold in the stored bytes, the word address and the byte enables
    logic [31:0] store_mask_w;
    logic [31:0] sig_next_w;
    assign store_mask_w = {{8{dmem_we_w[3]}}, {8{dmem_we_w[2]}}, {8{dmem_we_w[1]}}, {8{dmem_we_w[0]}}};
    assign sig_next_w   = {sig_r[30:0], sig_r[31]} ^ (dmem_wdata_w & store_mask_w)
                        ^ {dmem_addr_w[15:2], 14'd0, 4'd0} ^ {28'd0, dmem_we_w};

    logic run_end_w;                    // the run ends at this edge (ebreak or timeout)
    logic run_ok_w;
    assign run_end_w = (state_r == S_RUN) && (halt_w || cycles_r == TIMEOUT);
    assign run_ok_w  = halt_w && cycles_r == EXP_CYCLES && sig_r == EXP_SIG;

    always_ff @(posedge clk) begin
        if (rst) begin
            state_r       <= S_RESET;
            step_r        <= '0;
            cycles_r      <= '0;
            sig_r         <= '0;
            runs_r        <= '0;
            fails_r       <= '0;
            last_cycles_r <= '0;
            last_sig_r    <= '0;
            cyc_ok_r      <= 1'b0;
            sig_ok_r      <= 1'b0;
            timed_out_r   <= 1'b0;
        end else begin
            case (state_r)
                S_RESET: begin
                    cycles_r <= '0;
                    sig_r    <= '0;
                    step_r   <= step_r + 1'b1;
                    if (step_r == 4'd3) begin
                        step_r  <= '0;
                        state_r <= S_RUN;
                    end
                end
                S_RUN: begin
                    if (run_end_w) begin
                        state_r       <= S_GAP;
                        runs_r        <= runs_r + 1'b1;
                        fails_r       <= fails_r + {31'd0, !run_ok_w};
                        last_cycles_r <= cycles_r;
                        last_sig_r    <= sig_r;
                        cyc_ok_r      <= halt_w && cycles_r == EXP_CYCLES;
                        sig_ok_r      <= sig_r == EXP_SIG;
                        timed_out_r   <= timed_out_r | !halt_w;
                    end else begin
                        cycles_r <= cycles_r + 1'b1;
                        if (dmem_en_w && dmem_we_w != 4'd0)
                            sig_r <= sig_next_w;
                    end
                end
                default: begin                  // S_GAP
                    step_r <= step_r + 1'b1;
                    if (step_r == 4'd15) begin
                        step_r  <= '0;
                        state_r <= S_RESET;
                    end
                end
            endcase
            if (clear_w) begin
                runs_r      <= '0;
                fails_r     <= '0;
                timed_out_r <= 1'b0;
            end
        end
    end

    // ------------------------------------------------------------------
    // UART report
    // ------------------------------------------------------------------
    // '.' is replaced by the next hex digit of the snapshot, '#' by the next
    // letter of the status word.
    localparam int MSG_LEN = 79;
    localparam bit [8*MSG_LEN-1:0] TEMPLATE =
        "runs=........ fails=........ cyc=......../........ sig=......../........ ####\r\n";

    logic [191:0] snap_r;               // runs, fails, last cycles, expected, last sig, expected
    logic [31:0]  status_r;             // "PASS", "FAIL" or "WAIT"
    logic [6:0]   char_r;               // index into TEMPLATE
    logic [5:0]   digit_r;              // next hex digit of snap_r
    logic [1:0]   letter_r;             // next letter of status_r
    logic         sending_r;
    logic [$clog2(REPORT_CLKS+1)-1:0] wait_r;
    logic [7:0]   tmpl_w;
    logic [3:0]   nibble_w;
    logic [7:0]   char_w;
    logic         tx_ready_w;

    assign tmpl_w   = TEMPLATE[8*(MSG_LEN-1-int'(char_r)) +: 8];
    assign nibble_w = snap_r[4*(47-int'(digit_r)) +: 4];
    always_comb begin
        if (tmpl_w == ".")
            char_w = (nibble_w < 4'd10) ? 8'h30 + {4'd0, nibble_w} : 8'h37 + {4'd0, nibble_w};
        else if (tmpl_w == "#")
            char_w = status_r[8*(3-int'(letter_r)) +: 8];
        else
            char_w = tmpl_w;
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            sending_r <= 1'b0;
            wait_r    <= '0;
            char_r    <= '0;
            digit_r   <= '0;
            letter_r  <= '0;
        end else if (!sending_r) begin
            wait_r <= wait_r + 1'b1;
            if (wait_r == REPORT_CLKS[$bits(wait_r)-1:0]) begin
                wait_r    <= '0;
                sending_r <= 1'b1;
                char_r    <= '0;
                digit_r   <= '0;
                letter_r  <= '0;
                snap_r    <= {runs_r, fails_r, last_cycles_r, EXP_CYCLES, last_sig_r, EXP_SIG};
                status_r  <= (fails_r != 0) ? "FAIL" : (runs_r == 0) ? "WAIT" : "PASS";
            end
        end else if (tx_ready_w) begin          // char_w is accepted at this edge
            if (tmpl_w == ".") digit_r  <= digit_r + 1'b1;
            if (tmpl_w == "#") letter_r <= letter_r + 1'b1;
            char_r <= char_r + 1'b1;
            if (char_r == 7'(MSG_LEN - 1))
                sending_r <= 1'b0;
        end
    end

    uart_tx #(
        .CLKS_PER_BIT ((CLK_HZ + BAUD / 2) / BAUD)
    ) u_uart (
        .clk_i   (clk),
        .rst_i   (rst),
        .valid_i (sending_r),
        .data_i  (char_w),
        .ready_o (tx_ready_w),
        .tx_o    (TX)
    );

    // ------------------------------------------------------------------
    // LEDs
    // ------------------------------------------------------------------
    localparam int HB_BIT = $clog2(CLK_HZ) - 1;      // toggles every 0.5 to 1 s
    /* verilator lint_off PROCASSINIT */
    logic [HB_BIT:0] hb_r = '0;
    /* verilator lint_on PROCASSINIT */
    always_ff @(posedge clk) hb_r <= hb_r + 1'b1;

    assign LEDG_N = !(runs_r != 0 && fails_r == 0);
    assign LEDR_N = !(fails_r != 0);
    assign LED1   = hb_r[HB_BIT];
    assign LED2   = runs_r[16];
    assign LED3   = cyc_ok_r;
    assign LED4   = sig_ok_r;
    assign LED5   = timed_out_r;

    logic unused_w;
    assign unused_w = RX;

endmodule
