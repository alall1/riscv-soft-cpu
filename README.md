# RISC-V Soft CPU

A SystemVerilog implementation of an RV32I soft CPU, built progressively from a single-cycle processor into a 5-stage pipelined processor with control hazard handling, RAW hazard detection, pipeline stalls/flushes, and half-cycle writeback support.

This project was developed to deepen my understanding of computer architecture, digital design, pipelining, datapath/control design, and verification using simulation-driven testing.

---

## Project Highlights

* Implemented an RV32I soft CPU in SystemVerilog.
* Built both a single-cycle CPU and a 5-stage pipelined CPU.
* Designed modular datapath components including the PC, register file, ALU, ALU control, immediate generator, instruction memory, data memory, and pipeline registers.
* Added support for major RV32I instruction groups:

  * R-type arithmetic/logical instructions
  * I-type arithmetic/logical instructions
  * Load instructions
  * Store instructions
  * Branch instructions
  * `jal`
  * `jalr`
  * `lui`
  * `auipc`
  * `ebreak` for simulation halt/debug
* Implemented control hazard handling for branches and jumps resolved in the EX stage.
* Implemented RAW hazard detection with pipeline stalls and bubble insertion.
* Added half-cycle writeback support using a register file write-through bypass, reducing unnecessary stalls for WB-to-ID dependencies.
* Created assembly-level test programs and converted them into instruction-memory hex files using an external assembly-to-hex translator.
* Verified functionality using module-level and CPU-level cocotb testbenches (Verilator), with a Python RV32I reference model as the golden result for every test program.

---

## Architecture Overview

This repository contains two main CPU designs:

1. **Single-cycle CPU**
   A baseline implementation where each instruction completes in one clock cycle.

2. **5-stage pipelined CPU**
   A more realistic CPU design that overlaps instruction execution across five pipeline stages:

   * IF: Instruction Fetch
   * ID: Instruction Decode / Register Read
   * EX: Execute / ALU / Branch Resolution
   * MEM: Data Memory Access
   * WB: Register Writeback

The pipelined CPU was built after the single-cycle CPU so that the single-cycle implementation could serve as a functional reference.

---

## Single-Cycle CPU

<img width="828" height="641" alt="single_cycle_datapath" src="https://github.com/user-attachments/assets/9a2c937d-8083-4d94-ac87-ae8d9345530f" />

The single-cycle CPU executes one full instruction per clock cycle, except loads, which take two (see [Memories](#memories-block-ram)). In this design, the instruction fetch, decode, execute, memory, and writeback operations all occur within one long combinational path between clock edges.

### Main Components

* **Program Counter**

  * Holds the current instruction address.
  * Normally increments by 4.
  * Can be redirected for branches and jumps.

* **Instruction Memory**

  * Block RAM ROM, loaded from a hex file with `$readmemh` (in simulation and in synthesis).
  * Synchronous read: the core sends the next PC, and the instruction is in the RAM's output register when the PC gets there.

* **Control Unit**

  * Decodes the opcode.
  * Generates high-level control signals such as `reg_write`, `mem_read`, `mem_write`, `branch`, `jal`/`jalr`, `alu_src_imm`, `alu_src_pc`, and `mem_to_reg`.

* **Register File**

  * Contains 32 RV32I registers.
  * Register `x0` is hardwired to zero.
  * Provides two read ports and one write port.

* **Immediate Generator**

  * Extracts and sign-extends immediates for I-type, S-type, B-type, U-type, and J-type instructions.

* **ALU Control**

  * Uses instruction fields and the main ALU operation control signal to select the exact ALU operation.

* **ALU**

  * Performs arithmetic, logical, comparison, and branch comparison operations.

* **Data Memory**

  * Word-wide block RAM with byte write enables; byte addresses, naturally aligned accesses only.
  * Supports byte, halfword, and word operations: the core places store bytes in their lanes and extracts and extends load bytes itself.

* **Writeback Mux**

  * Selects between ALU result, memory read data, or `PC + 4` for jump link instructions.

The single-cycle design is simpler to reason about, but the clock period is limited by the longest possible instruction path.

---

## Pipelined CPU

<img width="651" height="307" alt="pipelined_datapath" src="https://github.com/user-attachments/assets/553abba3-86ca-40ef-897b-f5faa7cb762d" />


The pipelined CPU divides instruction execution into five stages. Each stage performs part of the instruction, and pipeline registers hold values between stages. This allows multiple instructions to be active at the same time.

For example, while one instruction is in EX, another can be in ID, another can be in IF, and so on.

---

## Pipeline Stages

### 1. IF — Instruction Fetch

The IF stage sends the current PC to the instruction memory. The memory is synchronous, so the instruction comes back on the next edge into the RAM's output register, which is the IF/ID instruction register.

Responsibilities:

* Address instruction memory (and disable it during a stall, so its output holds).
* Compute `PC + 4`.
* Select the next PC.
* Handle redirects from branches and jumps.

The normal next PC is `PC + 4`. If a branch or jump is taken, the PC is redirected to the target address calculated in the EX stage.

---

### 2. ID — Instruction Decode / Register Read

The ID stage decodes the fetched instruction and reads register operands.

Responsibilities:

* Decode instruction fields.
* Generate control signals.
* Read `rs1` and `rs2` from the register file.
* Generate immediates.
* Pass register addresses and control information to the hazard unit.
* Pass decoded instruction data into the ID/EX pipeline register.

The ID stage also outputs metadata such as:

* `rs1_addr_o`
* `rs2_addr_o`
* `uses_rs1_o`
* `uses_rs2_o`

These signals are important because the hazard unit should only stall on true dependencies. For example, not every instruction actually uses both `rs1` and `rs2`.

---

### 3. EX — Execute / ALU / Branch Resolution

The EX stage performs ALU operations and resolves branches and jumps.

Responsibilities:

* Select ALU operands.
* Execute arithmetic/logical operations.
* Calculate branch and jump targets.
* Evaluate branch conditions.
* Generate redirect signals for taken branches and jumps.

For branch instructions, the EX stage determines whether the branch is taken. If it is taken, the pipeline redirects the PC and flushes younger incorrect instructions.

For jump instructions:

* `jal` uses `PC + immediate` as the redirect target.
* `jalr` uses `rs1 + immediate`, with the least significant bit cleared according to the RV32I specification.

---

### 4. MEM — Data Memory Access

The data memory is synchronous, so loads and stores are issued one stage early, from EX, straight from the ALU result (`dmem_request`). Stores are written on the EX/MEM edge. For a load, the RAM's output register holds the word during MEM, where `load_extend` picks the addressed byte or halfword and sign- or zero-extends it into MEM/WB.

Responsibilities:

* Extract and extend load data from the word the memory returned.
* Pass ALU results forward for non-memory instructions.
* Preserve writeback control signals for the WB stage.

The data memory supports these operations (naturally aligned only):

* `lb`
* `lh`
* `lw`
* `sb`
* `sh`
* `sw`

---

### 5. WB — Writeback

The WB stage writes the final result back into the register file.

Possible writeback values include:

* ALU result
* Loaded memory data
* `PC + 4` for `jal` and `jalr`

The writeback stage is also used for debug halt detection. In this design, `ebreak` is detected and carried through the pipeline so the testbench can stop once the instruction reaches the end of the pipeline.

---

## Pipeline Registers

The pipelined CPU uses pipeline registers between each stage:

* `IF/ID`
* `ID/EX`
* `EX/MEM`
* `MEM/WB`

Each pipeline register stores both datapath values and control signals.

For example, the ID/EX register stores:

* Register read values
* Immediate value
* Source/destination register addresses
* ALU control information
* Memory control signals
* Writeback control signals
* Current PC and `PC + 4`

This structure allows each instruction to carry the information it needs as it moves through the pipeline.

---

## Control Hazards

Branches and jumps create control hazards because the CPU may fetch the next sequential instruction before knowing whether the PC should redirect.

In this design, branches and jumps are resolved in the EX stage.

When a redirect is taken:

* The PC is updated to the redirect target.
* The instruction currently in IF/ID is flushed.
* The instruction currently in ID/EX is flushed.

This removes incorrectly fetched instructions from the pipeline.

Simplified behavior:

```systemverilog
if (redirect_taken_i) begin
    if_id_flush_o = 1'b1;
    id_ex_flush_o = 1'b1;
end
```

This is equivalent to a simple predict-not-taken pipeline: the CPU continues fetching sequentially unless EX later determines that a branch or jump should redirect.

---

## RAW Data Hazards

A RAW hazard occurs when an instruction needs to read a register before an older instruction has written the correct value.

Example:

```asm
addi x1, x0, 5
add  x2, x1, x1
```

The `add` instruction depends on the result of the previous `addi`. In a pipeline without forwarding, the value may not be available in the register file yet when the dependent instruction reaches ID.

To handle this, the CPU uses a `hazard_unit`.

---

## Hazard Unit

The hazard unit detects when the instruction in ID depends on an older instruction that has not written back yet.

### Hazard Unit Inputs

Important inputs include:

* `redirect_taken_i`

  * Indicates that a branch or jump redirect occurred.

* ID-stage source register information:

  * `id_rs1_addr_i`
  * `id_rs2_addr_i`
  * `id_uses_rs1_i`
  * `id_uses_rs2_i`

* Destination register and write-enable information from later pipeline stages:

  * `ex_rd_addr_i`
  * `ex_reg_write_i`
  * `mem_rd_addr_i`
  * `mem_reg_write_i`
  * `wb_rd_addr_i`
  * `wb_reg_write_i`

### Hazard Unit Outputs

The hazard unit controls stalls and flushes:

* `pc_stall_o`

  * Freezes the PC.

* `if_id_stall_o`

  * Freezes the IF/ID pipeline register.

* `if_id_flush_o`

  * Clears the IF/ID pipeline register.

* `id_ex_flush_o`

  * Clears the ID/EX pipeline register, inserting a bubble.

---

## RAW Hazard Handling Without Forwarding

Without forwarding, the hazard unit checks whether the instruction in ID needs a register that is waiting to be written by an older instruction in the pipeline.

A simplified RAW hazard condition is:

```systemverilog
raw_hazard_rs1 =
    id_uses_rs1_i &&
    (id_rs1_addr_i != 5'd0) &&
    (
        (ex_reg_write_i  && (ex_rd_addr_i  == id_rs1_addr_i)) ||
        (mem_reg_write_i && (mem_rd_addr_i == id_rs1_addr_i)) ||
        (wb_reg_write_i  && (wb_rd_addr_i  == id_rs1_addr_i))
    );

raw_hazard_rs2 =
    id_uses_rs2_i &&
    (id_rs2_addr_i != 5'd0) &&
    (
        (ex_reg_write_i  && (ex_rd_addr_i  == id_rs2_addr_i)) ||
        (mem_reg_write_i && (mem_rd_addr_i == id_rs2_addr_i)) ||
        (wb_reg_write_i  && (wb_rd_addr_i  == id_rs2_addr_i))
    );

raw_hazard = raw_hazard_rs1 || raw_hazard_rs2;
```

When a RAW hazard is detected:

```systemverilog
pc_stall_o    = 1'b1;
if_id_stall_o = 1'b1;
id_ex_flush_o = 1'b1;
```

This means:

* The PC does not advance.
* The instruction in IF/ID stays in place.
* A bubble is inserted into ID/EX.
* Older instructions continue moving forward until the needed value becomes available.

This prevents the dependent instruction from reading stale register data.

---

## Half-Cycle Writeback Support

The CPU also supports a half-cycle writeback optimization.

Textbooks describe this as writing the register file on the negative edge, so the WB-stage instruction updates the register file halfway through the cycle, before the ID stage reads it. This design gets the same effect without a negative-edge write: the register file still writes on the positive edge, and its read ports bypass the incoming write data when the read address matches the register being written (`rtl/pipelined/reg_file.sv`). That keeps every flop on one clock edge, which matters for FPGA timing.

Conceptually:

```text
First half of cycle:
    WB writes result into register file.

Second half of cycle:
    ID reads updated register value.
```

This creates an effective WB-to-ID bypass without adding an explicit forwarding mux in the ID stage.

### How This Affects the Hazard Unit

The half-cycle writeback itself is implemented in the register file, but the hazard unit must be aware of it.

Without half-cycle writeback, the hazard unit must stall when ID depends on an instruction in MEM/WB.

With half-cycle writeback, the MEM/WB instruction writes early enough that ID can safely read the updated value in the same cycle. Therefore, the hazard unit no longer needs to stall on MEM/WB dependencies.

So the hazard unit changes from checking:

```text
ID/EX
EX/MEM
MEM/WB
```

to checking only:

```text
ID/EX
EX/MEM
```

The MEM/WB comparison is removed because that value is available through the register file by the time ID reads it.

This reduces unnecessary stalls and improves pipeline performance while keeping the datapath simpler than a full forwarding network.

---

## Stall and Flush Priority

Control hazards are given priority over data hazards.

If a branch or jump redirect occurs, the incorrect younger instructions must be flushed regardless of any RAW hazard.

Priority order:

1. Control redirect flush
2. RAW hazard stall
3. Normal pipeline advance

Simplified behavior:

```systemverilog
if (redirect_taken_i) begin
    if_id_flush_o = 1'b1;
    id_ex_flush_o = 1'b1;
end else if (raw_hazard) begin
    pc_stall_o    = 1'b1;
    if_id_stall_o = 1'b1;
    id_ex_flush_o = 1'b1;
end
```

This ensures that incorrect-path instructions are removed before considering data-hazard stalls.

---

## External Assembly-to-Hex Translation Flow

The CPU test programs were written in RV32I assembly and then converted into hex instruction memory files using an external assembly-to-hex translator.

The testing flow was:

```text
RV32I assembly program
        |
        v
Assembly-to-hex translator
        |
        v
Hex instruction memory file
        |
        v
$readmemh loads program into instruction memory
        |
        v
SystemVerilog CPU simulation
```

The generated hex file is loaded by the instruction memory during simulation.

Example memory loading flow:

```systemverilog
initial begin
    $readmemh(PROGRAM_FILE, memory_array);
end
```

This made testing much easier because I could write readable assembly programs instead of manually encoding every instruction by hand.

The translator/compiler flow was especially useful for testing:

* Arithmetic instructions
* Load/store instructions
* Branch offsets
* Jump targets
* RAW hazards
* Control hazards
* `ebreak` termination

---

## Testing Strategy

Testing was a major part of this project. The CPU was verified incrementally instead of only testing the final full system.

### 1. Module-Level Testing

Individual modules were tested first to isolate bugs early.

Examples of tested modules:

* ALU
* ALU control
* Register file
* Immediate generator
* Instruction memory
* Data memory
* IF stage
* ID stage
* EX stage
* MEM stage
* WB stage

This helped verify that each component behaved correctly before integrating it into the full CPU.

---

### 2. Single-Cycle CPU Testing

The single-cycle CPU was tested with assembly programs covering different RV32I instruction types.

Test categories included:

* R-type arithmetic and logic
* I-type arithmetic and logic
* Load/store behavior
* Branch taken and branch not taken behavior
* `jal`
* `jalr`
* `lui`
* `auipc`
* `ebreak`

The single-cycle CPU served as a useful baseline because each instruction completed before the next one started. That made it easier to debug instruction semantics before introducing pipeline hazards.

---

### 3. Pipelined CPU Testing Without Hazards

After building the pipeline skeleton, I first tested programs with no RAW hazards and no taken branches.

This verified that:

* Instructions moved correctly through IF, ID, EX, MEM, and WB.
* Pipeline registers preserved the correct values.
* Control signals flowed through the pipeline correctly.
* Register writes occurred in the correct stage.
* The CPU halted correctly on `ebreak`.

This step was important because pipeline bugs can be difficult to debug if hazards are introduced too early.

---

### 4. Control Hazard Testing

Next, I tested branches and jumps.

The goal was to verify that:

* Branch targets were calculated correctly.
* Taken branches redirected the PC.
* Not-taken branches continued normally.
* `jal` redirected correctly.
* `jalr` redirected correctly and cleared the least significant bit of the target.
* Incorrect-path instructions were flushed.
* Valid instructions after the redirect still completed.

Control hazard tests were intentionally kept small so that the expected pipeline behavior was easy to trace cycle by cycle.

---

### 5. RAW Hazard Testing

After control hazards worked, I tested RAW hazards.

Example hazard pattern:

```asm
addi x1, x0, 5
add  x2, x1, x1
```

The testbench checked that the CPU inserted stalls instead of allowing the dependent instruction to use stale data.

RAW hazard tests included:

* ALU-to-ALU dependencies
* Load/use-style dependencies
* Hazards involving `rs1`
* Hazards involving `rs2`
* Hazards combined with jumps or branches
* Cases where `x0` should not cause a stall

---

### 6. Half-Cycle Writeback Testing

After implementing the half-cycle (write-through) register file writeback, I updated the hazard logic so that MEM/WB dependencies no longer caused stalls.

The goal was to verify that a value written in WB could be read by the ID stage in the same cycle.

This tested the effective WB-to-ID bypass behavior.

The important expected result was:

* Dependencies on ID/EX still stall.
* Dependencies on EX/MEM still stall.
* Dependencies on MEM/WB no longer stall.
* The dependent instruction still reads the correct value.

---

### 7. End-to-End CPU Testbench

The CPU-level testbench loads a program, runs the processor, and stops when the CPU reaches `ebreak`.

The testbench includes:

* Clock generation
* Reset sequencing
* Program execution loop
* Maximum cycle timeout
* Optional trace/debug printing
* Memory checking tasks
* Debug halt detection

Every program in `tests/hex` is also executed on a Python RV32I reference model (`tb/models.py`), and the final data memory and all 32 registers of the RTL are compared against it, alongside hand-checked expected values. See [Running the Tests](#running-the-tests).

---

## Running the Tests

Simulation uses [cocotb](https://www.cocotb.org/) on Verilator; synthesis uses sv2v + Yosys (see [Synthesis](#synthesis)).

```bash
python3 -m venv .venv
.venv/bin/pip install cocotb pytest pytest-xdist
.venv/bin/pytest tb/test_runner.py -n auto          # everything, both cores
.venv/bin/pytest tb/test_runner.py -k pipelined     # one design
.venv/bin/pytest tb/test_runner.py -k cpu_top -s    # whole-program tests, prints cycles/CPI
WAVES=1 .venv/bin/pytest tb/test_runner.py -k "pipelined-cpu_top"    # dump an FST waveform
```

Layout:

* `tb/test_runner.py` builds each DUT with Verilator and runs its cocotb module. It also lints both cores with `verilator -Wall` and checks that Yosys does not prune either core.
* `tb/utils.py` holds shared helpers: clock/reset, `settle()`/`tick()`, `expect()`/`expect_all()`, memory peeking, `run_program()`.
* `tb/models.py` holds the reference models: constants parsed from `cpu_defs_pkg.sv`, an ALU model, and `RV32ISim`, a small RV32I instruction-set simulator.
* `tb/units/` tests leaf modules against both RTL trees, `tb/pipelined/` tests the pipeline stages, and `tb/cpu/` runs every program in `tests/hex` on each core.

Build output goes to `sim_build/` (git-ignored).

---

## RTL Coding Conventions

* Ports are ANSI-style, one per line, with direction, type and width aligned: `input  logic [31:0] addr_i,`.
* Port suffixes: `_i` for inputs, `_o` for outputs. Clock and reset are `clk_i` and `rst_i` (synchronous, active-high).
* Internal signal suffixes: `_r` for anything assigned in an `always_ff` (flops and memories), `_w` for combinational nets.
* Signal names are lower `snake_case`; enum values and parameters are `UPPER_CASE`.
* Packages are imported in the module header (`module alu import cpu_defs_pkg::*; (...)`), not at file scope.
* Instance names use a `u_` prefix (`u_reg_file`, `u_alu`).
* Pipeline signals in `cpu_core` carry the stage that owns them as a prefix (`ex_alu_result_w`, `mem_rd_addr_w`).

---

## Core Interface

Both cores have the same ports, so they (and a later forwarding version) can be swapped in the same wrapper and compared fairly. The instruction and data memories are outside `cpu_core`; `cpu_top.sv` connects them as block RAMs. Both memory buses are synchronous: data comes back one enabled clock edge after the address.

| Port | Dir | Width | Purpose |
|------|-----|-------|---------|
| `clk_i`, `rst_i` | in | 1 | Clock; synchronous active-high reset (clears PC and pipeline registers, not the register file) |
| `imem_addr_o` | out | 32 | Byte address of the instruction wanted next cycle (single-cycle: next PC; pipelined: IF's PC) |
| `imem_en_o` | out | 1 | Instruction read enable; low holds `imem_rdata_i` (load wait / pipeline stall) |
| `imem_rdata_i` | in | 32 | Instruction from the last enabled edge (the RAM's output register) |
| `dmem_addr_o` | out | 32 | Load/store byte address (ALU result); the memory uses the word address |
| `dmem_en_o` | out | 1 | Access enable (load or store) |
| `dmem_we_o` | out | 4 | Byte write enables, already shifted to the address (all 0 for a load) |
| `dmem_wdata_o` | out | 32 | Store data, replicated into every byte lane (`sb`: 4 copies, `sh`: 2) |
| `dmem_rdata_i` | in | 32 | Whole word from the last enabled read; the core extracts and extends |
| `debug_halt_o` | out | 1 | `ebreak` reached (single-cycle: fetched; pipelined: in WB) |

Why the memories are outside the core: synthesis removes any logic that cannot affect an output. With the program in a constant ROM inside the core and only `debug_halt_o` coming out, Yosys reduced the pipelined core to 26 cells. With the buses as ports, the instruction is an unknown input, so the whole decoder and datapath must be kept, and every register value can reach `dmem_wdata_o`/`dmem_addr_o`.

For waveform debugging, the internal signals (`id_*_w`, `ex_*_w`, ...) are still visible in the FST dump.

---

## Synthesis

```bash
python3 syn/synth.py single-cycle                          # cpu_core, generic gates
python3 syn/synth.py pipelined --target xilinx             # cpu_core; also: ice40, ecp5
python3 syn/synth.py pipelined --target ice40 --harness    # cpu_core in a 4-pin timing harness
python3 syn/synth.py pipelined --target xilinx --system    # cpu_top: core + BRAM memories
```

The script converts the SystemVerilog with `sv2v` (Yosys' own frontend rejects enum-typed ports and packages), synthesizes the chosen top, and writes the netlist (`.v` and `.json`) and cell statistics to `syn/out/<design>/<target>[-harness|-system]/`. `--system` loads the instruction memory from `--program` (default `tests/hex/checksum_test.mem`).

### What keeps the core from being optimized away

Synthesis keeps a cell only if it can affect an output. Synthesizing `cpu_core` alone, the memory ports do that:

* `imem_rdata_i` is unknown to synthesis, so every opcode, the whole decoder and every control path must be kept. This is the port that matters most: with the program in a constant ROM, Yosys folded the decoder down to the handful of instructions in the test program.
* `dmem_rdata_i` keeps the load path (extension, writeback mux) alive.
* `dmem_addr_o` and `dmem_wdata_o` make the ALU result and every register value observable, so the ALU and register file are kept.
* `imem_addr_o` makes the PC, branch comparison and target adders observable.
* `imem_en_o`, `dmem_en_o`, `dmem_we_o` keep the stall and load/store control decode; `debug_halt_o` keeps the `ebreak` path.

In `cpu_top` (`--system`) the program is inside the design, but in block RAM, whose contents synthesis does not look through, so nothing is folded either: the flip-flop count of the core is the same alone and in `cpu_top` on every target (checked by a test).

### Area

| Core | Target | Flip-flops | LUTs | LUT RAM | BRAM | Carry |
|------|--------|-----------:|-----:|--------:|-----:|------:|
| Single-cycle | xilinx (7-series) | 34 | 877 | 12 RAM32M | 0 | 44 CARRY4 |
| Pipelined | xilinx (7-series) | 469 | 1209 | 12 RAM32M | 0 | 44 CARRY4 |
| Single-cycle | ice40 | 1058 | 3051 | – | 0 | 122 |
| Pipelined | ice40 | 440 | 1251 | – | 4 SB_RAM40_4K | 122 |
| Single-cycle | ecp5 | 34 | 1957 | 32 DPR16X4 | 0 | 63 CCU2C |
| Pipelined | ecp5 | 469 | 1321 | 32 DPR16X4 | 0 | 63 CCU2C |

These are `cpu_core` alone, out of context (Xilinx runs with `-noiopad`, so I/O buffers are not counted). `cpu_top` adds the two memories: 2 RAMB18E1 on Xilinx, 4 SB_RAM40_4K on iCE40, 2 DP16KD on ECP5, and no flip-flops.

The register file has no reset, so it maps to LUT RAM instead of about 990 flip-flops and a 32-to-1 read mux per port. iCE40 has no LUT RAM and its BRAM reads synchronously, so the single-cycle core (which reads the register file combinationally) gets a flip-flop register file there, while the pipelined core absorbs its ID/EX register into BRAM. The `generic` target has no RAM primitives, so it always builds the register file from flip-flops; do not use it for area.

**Treat LUT counts as ±20%.** ABC's results move a lot with small changes: the same single-cycle core is 877 LUTs alone and 1099 inside `cpu_top` on Xilinx, with identical flip-flops, and three equivalent ways of handling its reset came out at 877, 1126 and 1151. Differences between cores smaller than that are not meaningful from Yosys alone; flip-flop and RAM counts are exact.

### Timing

Yosys has no timing model, so it cannot give Fmax. The script reports a proxy: the most LUT levels on any path between flops, RAMs and ports (a LUT-RAM read counts as one level; carry chains and MUXF7/8 count as zero, so adders are under-weighted). On Xilinx, `cpu_core` is 10 levels single-cycle and 9 pipelined; on iCE40 17 and 14 (the single-cycle core's flip-flop register file adds a 32-to-1 mux).

That the single-cycle core is barely deeper than the pipelined one is real, not a bug: block RAMs register both ends of every memory access, so the single-cycle core's longest path is no longer fetch-to-writeback. It is RAM output → decode → register file → ALU → branch compare → next PC → RAM address, which is roughly the pipelined ID+EX path. What the LUT count misses is that it starts at a BRAM clock-to-out and ends at a BRAM address setup, both slower than a flip-flop's, so expect the single-cycle Fmax to come out lower than the depth suggests.

For a real Fmax, place and route either:

* `--system`: the whole `cpu_top` with BRAMs and 3 pins (`clk_i`, `rst_i`, `debug_halt_o`). This includes the BRAM timing and is the fair single-cycle vs pipelined comparison.
* `--harness`: `syn/timing_harness.sv` around `cpu_core`. Every core input comes from a flop and every core output goes into a flop, so every path is register to register. The 64 input bits are filled from a shift register on one pin and the 103 output bits are folded into a rotating signature register read out on one pin, so it needs 4 pins (`clk_i`, `rst_i`, `scan_i`, `scan_o`) and synthesis still cannot remove any core logic. Use it to time the core without the RAMs' clock-to-out and setup. It adds 271 flip-flops and about 100 LUTs, so take area from the core alone.

---

## Design Decisions

### Branches Resolved in EX

Branches are resolved in the EX stage because the ALU is already available there for comparisons and target calculations.

This keeps the ID stage simpler, but it means taken branches require flushing younger instructions.

---

### Memories: Block RAM

Both memories are written so FPGA synthesis maps them to block RAM: one synchronous port each, word-wide, with byte write enables on the data memory, and the program loaded from a file. `syn/synth.py --system` checks this; the 64-word memories become one RAMB18E1 each on Xilinx, two SB_RAM40_4K each on iCE40, and one DP16KD each on ECP5.

A block RAM gives its data one edge after the address. How each core absorbs that:

* **Pipelined:** no cycle cost. The instruction memory's output register is the IF/ID instruction register (an invalid slot after a flush or reset reads as a NOP through a valid bit, since the RAM's output cannot be reset). Loads and stores are issued from EX, so load data is ready in MEM. Cycle counts are unchanged on every program.
* **Single-cycle:** the instruction memory is addressed with the *next* PC, so one instruction per cycle is kept, but the whole next-PC computation (decode, register read, ALU, branch compare) now ends at a RAM address input instead of the PC register. The data memory cannot return a load in the same cycle, so **loads take two cycles**: the first sends the address and holds the PC, the second writes the data back. The PC resets to -4 and the first cycle after reset is a NOP, because the RAM was fetching address 0 during reset. Each program therefore takes one cycle more, plus one per executed load (`checksum_test` 98 to 106 cycles, `loadstore_test` 21 to 29).

The alternatives for the single-cycle core were a 2-cycle fetch/execute (CPI 2 for everything) or clocking the data memory on the falling edge (CPI 1, but half a clock for the load path, which the Fmax would pay). The two-cycle load is the cheapest in cycles and keeps one clock edge, so Fmax and cycle counts can be compared directly.

Misaligned loads and stores (a halfword on an odd address, a word not on a multiple of 4) are not supported: they are not trapped, they touch the wrong bytes. Simulation stops with an error when one is issued, and the reference model raises. None of the test programs do this, and compiled C does not unless it uses packed structs or casts pointers.

---

### `ebreak` for Simulation Halt

The CPU uses `ebreak` as a clean way to terminate test programs in simulation.

Instead of relying on a fixed cycle count only, test programs end with `ebreak`, and the testbench waits for the `debug_halt_o` signal.

---

### Half-Cycle Writeback Before Full Forwarding

Before implementing a complete forwarding network, I added half-cycle writeback as a simpler optimization.

This reduces stalls for WB-to-ID dependencies without adding new forwarding muxes to the datapath.

A full forwarding implementation can still be added later for paths such as:

* EX/MEM to EX
* MEM/WB to EX
* Load-use hazard handling

---

## Skills Demonstrated

This project demonstrates experience with:

* Computer architecture
* CPU datapath design
* Control unit design
* RV32I instruction encoding and execution
* Pipelined processor design
* Hazard detection
* Pipeline stalls and flushes
* Register file timing
* SystemVerilog RTL design
* Testbench development
* Simulation-based verification
* Debugging with waveforms
* Assembly-level testing
* Hex memory initialization using `$readmemh`
* Modular hardware design

---

## Future Improvements

Potential future extensions include:

* Full forwarding network
* EX/MEM-to-EX forwarding
* MEM/WB-to-EX forwarding
* Load-use hazard forwarding/stall refinement
* Branch prediction
* Instruction/data cache
* CSR support
* More complete RV32I compliance testing
* FPGA synthesis and timing comparison
* Performance comparison between:

  * no forwarding
  * half-cycle writeback
  * full forwarding

---

## Summary

This project started as a single-cycle RV32I CPU and evolved into a 5-stage pipelined soft CPU with realistic pipeline control logic. The most important learning outcomes were understanding how instructions move through a pipeline, how control and data hazards affect correctness, and how hardware timing decisions such as half-cycle writeback can reduce stalls.

The project combines RTL design, computer architecture, assembly-level testing, and simulation-based verification into a complete soft CPU implementation.
