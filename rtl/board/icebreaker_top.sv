// iCEBreaker v1.1b (iCE40UP5K-SG48) top: one core with its block RAM memories,
// run over and over on a suite of programs and data, with every run checked on
// the board.
//
// The test is a table of N_CASES cases, built by syn/board.py. Case k runs
// program k % SLOTS (the instruction ROM holds SLOTS programs of 64 words) on a
// data RAM freshly filled with 64 pseudo-random words: the next 64 outputs of a
// xorshift32 generator that restarts at LFSR_SEED with case 0. So every run
// computes on new data, takes its own path through the program's branches and
// loops, and does not depend on what an earlier run left behind (the programs
// do not read a register before writing it; syn/board.py checks that). After
// the last case the table starts over.
//
// Each run: hold the core in reset for 64 cycles while the data RAM is filled,
// release it, and count clock edges until debug_halt_o (ebreak), the same count
// tb/utils.run_program makes in simulation. Every store the core issues is
// folded into a 32-bit signature (sig_next_w below). The run passes when both
// the cycle count and the signature equal that case's entry in the expected-
// value ROM (EXPECTED_FILE: 16-bit cycles, 32-bit signature, from the
// reference model), so a core that computes a wrong result, takes a different
// path or hangs (timeout) at this clock fails the run.
//
// Reporting, twice a second, over the FTDI UART (115200 8N1, second channel):
//   runs=XXXXXXXX fails=XXXXXXXX case=XXXX cyc=XXXX/XXXX sig=XXXXXXXX/XXXXXXXX bad=XXXX PASS
// (hex). case is the last run's case. cyc and sig are measured / expected: of
// the first failing run once there is one (they stay put after that), else of
// the last run. bad is the first failing case, FFFF if none. The status is
// PASS, FAIL, or WAIT before the first run. LEDs:
//   LEDG_N  green: at least one run, no failures       LEDR_N  red: any failure
//   LED1    heartbeat, about 1 Hz (the clock runs)      LED2    toggles every 65536 runs
//   LED3    last run's cycle count was right            LED4    last run's signature was right
//   LED5    a run timed out (the core never reached ebreak)
// The user button (BTN_N) clears the counters and the first failure. All logic
// runs on the core clock, including the UART (its divider is set for the built
// frequency).
//
// FAULT_CASE >= 0 builds in a fault for tests: in that case, bit 0 of every
// store's data is flipped on its way to the RAM and the signature, as a core
// computing a wrong result would.
module icebreaker_top #(
    parameter string PROGRAM_FILE  = "programs.mem",   // SLOTS x 64 words
    parameter string EXPECTED_FILE = "expected.mem",   // N_CASES x {cycles[15:0], signature[31:0]}
    parameter int    N_CASES      = 1024,             // multiple of SLOTS, at most 65535
    parameter int    SLOTS        = 8,                // power of two
    parameter bit [31:0] LFSR_SEED = 32'h2545_F491,
    parameter int    TIMEOUT      = 4096,             // cycles before a run counts as hung
    parameter int    FAULT_CASE   = -1,
    parameter int    CLK_HZ       = 12_000_000,     // core clock as built
    parameter int    BAUD         = 115_200,
    parameter bit    FORWARDING   = 1'b0,           // pipelined core only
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
    localparam int SLOT_BITS = $clog2(SLOTS);
    localparam int CASE_BITS = $clog2(N_CASES);
    localparam int DMEM_WORDS = 64;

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

    // The program slot is the ROM's top address bits, held for the whole run:
    // wiring only, so the core's fetch path is the same as with a single program.
    logic [CASE_BITS-1:0] case_r;
    logic [31:0] rom_addr_w;
    assign rom_addr_w = {{(24 - SLOT_BITS){1'b0}}, case_r[SLOT_BITS-1:0], imem_addr_w[7:0]};

    instr_memory #(
        .DEPTH        (64 * SLOTS),
        .PROGRAM_FILE (PROGRAM_FILE)
    ) u_instr_mem (
        .clk_i   (clk),
        .en_i    (imem_en_w),
        .addr_i  (rom_addr_w),
        .rdata_o (imem_rdata_w)
    );

    // Data RAM port: the loader while the core is in reset, else the core.
    logic        loading_r;
    logic [5:0]  load_idx_r;
    logic [31:0] lfsr_r;
    logic [31:0] store_data_w;          // the core's store data (with the test fault, if built in)
    logic        ram_en_w;
    logic [3:0]  ram_we_w;
    logic [31:0] ram_addr_w;
    logic [31:0] ram_wdata_w;

    generate
        if (FAULT_CASE >= 0) begin : g_fault
            assign store_data_w = dmem_wdata_w ^ {31'd0, case_r == CASE_BITS'(FAULT_CASE)};
        end else begin : g_no_fault
            assign store_data_w = dmem_wdata_w;
        end
    endgenerate

    assign ram_en_w    = loading_r | dmem_en_w;
    assign ram_we_w    = loading_r ? 4'hF : dmem_we_w;
    assign ram_addr_w  = loading_r ? {24'd0, load_idx_r, 2'b00} : dmem_addr_w;
    assign ram_wdata_w = loading_r ? lfsr_r : store_data_w;

    data_memory #(
        .DEPTH (DMEM_WORDS)
    ) u_data_mem (
        .clk_i   (clk),
        .en_i    (ram_en_w),
        .we_i    (ram_we_w),
        .addr_i  (ram_addr_w),
        .wdata_i (ram_wdata_w),
        .rdata_o (dmem_rdata_w)
    );

    // xorshift32 (13, 17, 5): one new word per clock
    logic [31:0] xs1_w, xs2_w, lfsr_next_w;
    assign xs1_w       = lfsr_r ^ (lfsr_r << 13);
    assign xs2_w       = xs1_w ^ (xs1_w >> 17);
    assign lfsr_next_w = xs2_w ^ (xs2_w << 5);

    // Expected values: {cycles, signature} per case, read one clock after case_r changes
    (* ram_style = "block", rom_style = "block" *)
    logic [47:0] exp_rom_r [0:N_CASES-1];
    logic [47:0] exp_r;
    initial $readmemh(EXPECTED_FILE, exp_rom_r);
    always_ff @(posedge clk) exp_r <= exp_rom_r[case_r];

    logic [15:0] exp_cycles_w;
    logic [31:0] exp_sig_w;
    assign exp_cycles_w = exp_r[47:32];
    assign exp_sig_w    = exp_r[31:0];

    // ------------------------------------------------------------------
    // Run control and checking
    // ------------------------------------------------------------------
    typedef enum logic [1:0] {S_LOAD, S_RUN, S_GAP} state_e;

    state_e      state_r;
    logic [3:0]  gap_r;
    logic [31:0] cycles_r;
    logic [31:0] sig_r;
    logic [31:0] runs_r;
    logic [31:0] fails_r;
    logic [15:0] last_case_r;
    logic [15:0] show_cycles_r;         // reported: first failing run, else last run
    logic [15:0] show_exp_cycles_r;
    logic [31:0] show_sig_r;
    logic [31:0] show_exp_sig_r;
    logic [15:0] bad_case_r;
    logic        failed_r;
    logic        cyc_ok_r;
    logic        sig_ok_r;
    logic        timed_out_r;

    assign core_rst_w = (state_r != S_RUN);

    // store signature: rotate, then fold in the stored bytes, the word address and the byte enables
    logic [31:0] store_mask_w;
    logic [31:0] sig_next_w;
    assign store_mask_w = {{8{dmem_we_w[3]}}, {8{dmem_we_w[2]}}, {8{dmem_we_w[1]}}, {8{dmem_we_w[0]}}};
    assign sig_next_w   = {sig_r[30:0], sig_r[31]} ^ (store_data_w & store_mask_w)
                        ^ {dmem_addr_w[15:2], 14'd0, 4'd0} ^ {28'd0, dmem_we_w};

    logic run_end_w;                    // the run ends at this edge (ebreak or timeout)
    logic cyc_ok_w;
    logic sig_ok_w;
    assign run_end_w = (state_r == S_RUN) && (halt_w || cycles_r == TIMEOUT);
    assign cyc_ok_w  = halt_w && cycles_r == {16'd0, exp_cycles_w};
    assign sig_ok_w  = sig_r == exp_sig_w;

    always_ff @(posedge clk) begin
        if (rst) begin
            state_r           <= S_LOAD;
            loading_r         <= 1'b1;
            load_idx_r        <= '0;
            lfsr_r            <= LFSR_SEED;
            case_r            <= '0;
            gap_r             <= '0;
            cycles_r          <= '0;
            sig_r             <= '0;
            runs_r            <= '0;
            fails_r           <= '0;
            last_case_r       <= '0;
            show_cycles_r     <= '0;
            show_exp_cycles_r <= '0;
            show_sig_r        <= '0;
            show_exp_sig_r    <= '0;
            bad_case_r        <= 16'hFFFF;
            failed_r          <= 1'b0;
            cyc_ok_r          <= 1'b0;
            sig_ok_r          <= 1'b0;
            timed_out_r       <= 1'b0;
        end else begin
            case (state_r)
                S_LOAD: begin                   // core in reset; write one data word per clock
                    cycles_r   <= '0;
                    sig_r      <= '0;
                    lfsr_r     <= lfsr_next_w;
                    load_idx_r <= load_idx_r + 1'b1;
                    if (load_idx_r == 6'(DMEM_WORDS - 1)) begin
                        loading_r <= 1'b0;
                        state_r   <= S_RUN;
                    end
                end
                S_RUN: begin
                    if (run_end_w) begin
                        state_r     <= S_GAP;
                        runs_r      <= runs_r + 1'b1;
                        fails_r     <= fails_r + {31'd0, !(cyc_ok_w && sig_ok_w)};
                        last_case_r <= 16'(case_r);
                        cyc_ok_r    <= cyc_ok_w;
                        sig_ok_r    <= sig_ok_w;
                        timed_out_r <= timed_out_r | !halt_w;
                        if (!failed_r) begin
                            show_cycles_r     <= cycles_r[15:0];
                            show_exp_cycles_r <= exp_cycles_w;
                            show_sig_r        <= sig_r;
                            show_exp_sig_r    <= exp_sig_w;
                            if (!(cyc_ok_w && sig_ok_w)) begin
                                failed_r   <= 1'b1;
                                bad_case_r <= 16'(case_r);
                            end
                        end
                    end else begin
                        cycles_r <= cycles_r + 1'b1;
                        if (dmem_en_w && dmem_we_w != 4'd0)
                            sig_r <= sig_next_w;
                    end
                end
                default: begin                  // S_GAP: next case
                    gap_r <= gap_r + 1'b1;
                    if (gap_r == 4'd0) begin
                        if (case_r == CASE_BITS'(N_CASES - 1)) begin
                            case_r <= '0;
                            lfsr_r <= LFSR_SEED;
                        end else begin
                            case_r <= case_r + 1'b1;
                        end
                    end
                    if (gap_r == 4'd15) begin
                        gap_r     <= '0;
                        loading_r <= 1'b1;
                        state_r   <= S_LOAD;
                    end
                end
            endcase
            if (clear_w) begin
                runs_r      <= '0;
                fails_r     <= '0;
                failed_r    <= 1'b0;
                bad_case_r  <= 16'hFFFF;
                timed_out_r <= 1'b0;
            end
        end
    end

    // ------------------------------------------------------------------
    // UART report
    // ------------------------------------------------------------------
    // '.' is replaced by the next hex digit of the snapshot, '#' by the next
    // letter of the status word.
    localparam int MSG_LEN = 90;
    localparam bit [8*MSG_LEN-1:0] TEMPLATE =
        "runs=........ fails=........ case=.... cyc=..../.... sig=......../........ bad=.... ####\r\n";

    logic [191:0] snap_r;               // runs, fails, case, cycles/expected, sig/expected, bad case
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
                snap_r    <= {runs_r, fails_r, last_case_r, show_cycles_r, show_exp_cycles_r,
                              show_sig_r, show_exp_sig_r, bad_case_r};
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
