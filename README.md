# RISC-V Soft CPU

A SystemVerilog implementation of an RV32I soft CPU, built progressively from a single-cycle processor into a 5-stage pipelined processor with control hazard handling, RAW hazard detection, pipeline stalls/flushes, half-cycle writeback support, and an optional full forwarding network.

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
* Added a forwarding build of the pipelined core (MEM-to-EX and WB-to-EX forwarding, one-cycle load-use stall), selected with a parameter, so stalling and forwarding can be measured on identical RTL.
* Created assembly-level test programs and converted them into instruction-memory hex files using an external assembly-to-hex translator.
* Verified functionality using module-level and CPU-level cocotb testbenches (Verilator), with a Python RV32I reference model as the golden result for every test program.

---

## Architecture Overview

This repository contains three core variants, all with the same ports:

| Variant | RTL | RAW hazards |
|---------|-----|-------------|
| `single-cycle` | `rtl/single-cycle/` | none (one instruction at a time) |
| `pipelined` | `rtl/pipelined/`, `FORWARDING = 0` | stall in ID until the producer reaches WB |
| `pipelined-fwd` | `rtl/pipelined/`, `FORWARDING = 1` | forward from MEM and WB; stall one cycle only for load-use |

1. **Single-cycle CPU**
   A baseline implementation where each instruction completes in one clock cycle.

2. **5-stage pipelined CPU** (with or without forwarding)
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
  * `ex_mem_read_i` (forwarding build: only a load in EX causes a stall)
  * `mem_rd_addr_i`
  * `mem_reg_write_i`
  * `wb_rd_addr_i`
  * `wb_reg_write_i`

The `FORWARDING` parameter selects the stall rules: this section describes the stalling build (`FORWARDING = 0`); see [Forwarding](#forwarding-pipelined-fwd) for the other.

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

## Forwarding (`pipelined-fwd`)

`cpu_core` and `cpu_top` in `rtl/pipelined/` take a `FORWARDING` parameter (default 0). With `FORWARDING = 1`:

* **Paths.** Each EX operand has a 3-to-1 mux: the value read in ID, the ALU result of the instruction in MEM (EX/MEM), or the writeback value of the instruction in WB (MEM/WB). The newest producer wins (MEM before WB). x0 is never forwarded. WB-to-ID stays in the register file's write-through bypass.
* **Everything that reads a register in EX is covered**, because all of them sit behind those two muxes: ALU operands, branch compares, the `jalr` base, load/store addresses and store data.
* **Load-use: one bubble.** Loads issue from EX and the data is in the RAM's output register during MEM. An instruction directly behind a load (in ID while the load is in EX) stalls one cycle and then gets the data from WB. An instruction two behind a load needs no stall.
* **Not forwarded from MEM:** load data (see above), and `jal`/`jalr` links. A jump redirects in EX and flushes the two slots behind it, so the next real instruction reaches EX after the jump has written back. MEM therefore forwards only the ALU result, which keeps `load_extend` and the PC+4 mux out of the forwarding path.
* **The decision is made in ID and registered.** `forwarding_unit` compares the ID instruction's source registers with the destinations of the instructions now in EX and MEM (which will be in MEM and WB when it gets to EX) and stores the two 2-bit selects in ID/EX. EX then only has the muxes, not the 5-bit compares in front of the ALU. A first version that compared in EX was 2 LUT levels deeper on Xilinx (11 vs 9) and about 170 LUTs larger.
* **Hazard unit.** With `FORWARDING = 1`, `hazard_unit` stalls only when the instruction in EX is a load whose destination the ID instruction reads. Redirect flushes keep priority.

Why a parameter and not a third folder: the two pipelined builds differ in the hazard unit, the forwarding unit, two operand muxes and four flip-flops; the other 24 files are the same. A copy would mean making every future fix twice (the problem `single-cycle/` and `pipelined/` already have), and the parameter guarantees that the measured difference is forwarding and nothing else. In the stalling build the select registers are constant and synthesis removes them: its flip-flop count is unchanged at 469.

### Cycle counts

Measured in simulation, from reset to `ebreak` in WB (`.venv/bin/python tb/compare_cycles.py` after the `cpu_top` tests). `fwd-mem (model)` is the timing model's count for a forwarding core that also forwards load data straight from MEM, which removes the load-use bubble but puts RAM output, `load_extend`, the forwarding mux, the ALU and the next RAM address in one cycle; it was not built.

| program | instr | single-cycle | pipelined | pipelined-fwd | fwd saves | fwd CPI | fwd-mem (model) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `branch_test` | 9 | 10 | 25 | 25 | 0 (0%) | 2.78 | 25 |
| `checksum_test` | 98 | 106 | 194 | 151 | 43 (22%) | 1.54 | 144 |
| `ctrlhazard_test` | 53 | 54 | 67 | 67 | 0 (0%) | 1.26 | 67 |
| `fwd_alu_test` | 45 | 46 | 94 | 49 | 45 (48%) | 1.09 | 49 |
| `fwd_branch_test` | 46 | 47 | 108 | 74 | 34 (31%) | 1.61 | 74 |
| `fwd_load_test` | 48 | 67 | 99 | 70 | 29 (29%) | 1.46 | 56 |
| `fwd_loop_test` | 729 | 746 | 1227 | 1081 | 146 (12%) | 1.48 | 1065 |
| `itype_test` | 13 | 14 | 35 | 17 | 18 (51%) | 1.31 | 17 |
| `jump_test` | 8 | 9 | 18 | 18 | 0 (0%) | 2.25 | 18 |
| `loadstore_test` | 21 | 29 | 39 | 26 | 13 (33%) | 1.24 | 25 |
| `nohazard_test` | 17 | 18 | 21 | 21 | 0 (0%) | 1.24 | 21 |
| `rawhazard_test` | 7 | 8 | 19 | 13 | 6 (32%) | 1.86 | 13 |
| `rtype_test` | 14 | 15 | 34 | 18 | 16 (47%) | 1.29 | 18 |
| `utype_test` | 4 | 5 | 9 | 8 | 1 (11%) | 2.00 | 8 |

* Forwarding removes 12-51% of the cycles of every program with data dependencies and none from `branch_test`, `jump_test`, `ctrlhazard_test` and `nohazard_test`, which have none. Once forwarding is in, the 2-cycle taken-branch/jump penalty is the largest remaining cost (`branch_test` CPI 2.78, `jump_test` 2.25).
* The single-cycle core needs the fewest cycles on every program (CPI 1, 2 for loads). A pipelined core is only faster if its clock is faster by more than its CPI; that needs place and route, which this repo does not have yet (see [Timing](#timing)).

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

### 6. Forwarding Testing

* `tb/pipelined/test_forwarding_unit.py`: exhaustive over 4 registers and every enable, load and uses flag, against a model of the rules, plus named cases (distance 1 and 2, both operands, newest producer wins, load not a MEM source, x0, unused rs fields).
* `tb/pipelined/test_hazard_unit.py`: exhaustive over the same space for both builds (stall rules with and without forwarding, redirect priority), plus named cases.
* `tests/asm/fwd_alu_test.s`, `fwd_load_test.s`, `fwd_branch_test.s`, `fwd_loop_test.s`: hand-written programs where almost every instruction depends on the previous one or two (EX-EX, MEM-EX, load-use on rs1/rs2/both, load to store data and address, load to branch and `jalr`, sign-extended loads, pointer chasing, x0, branch operands, `jalr` targets, links).
* `tb/progen.py`: 40 random programs per core variant built from a pool of 7 registers, so dependencies at distance 1 and 2 are the norm, with forward-only branches and jumps.
* Every whole-program run checks memory and all 32 registers against the reference model **and** the exact cycle count against a timing model of the variant (`models.expected_cycles`), so a hazard unit that stalls too much fails as surely as one that stalls too little.

Ten deliberate bugs (forwarding priority swapped, x0 forwarded from MEM or WB, no WB forwarding, store data not forwarded, load data missing from the WB path, no load-use stall, over-stalling, and two that only the unit tests can see) were each caught by these tests.

### 7. Half-Cycle Writeback Testing

After implementing the half-cycle (write-through) register file writeback, I updated the hazard logic so that MEM/WB dependencies no longer caused stalls.

The goal was to verify that a value written in WB could be read by the ID stage in the same cycle.

This tested the effective WB-to-ID bypass behavior.

The important expected result was:

* Dependencies on ID/EX still stall.
* Dependencies on EX/MEM still stall.
* Dependencies on MEM/WB no longer stall.
* The dependent instruction still reads the correct value.

---

### 8. End-to-End CPU Testbench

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
.venv/bin/pytest tb/test_runner.py -n auto          # everything, all three variants
.venv/bin/pytest tb/test_runner.py -k pipelined-fwd # one variant
.venv/bin/pytest tb/test_runner.py -k cpu_top -s    # whole-program tests, prints cycles/CPI
.venv/bin/python tb/compare_cycles.py               # cycle table across the variants (after the cpu_top tests)
.venv/bin/python tb/rvasm.py tests/asm/foo.s        # assemble a program into tests/hex/foo.mem
WAVES=1 .venv/bin/pytest tb/test_runner.py -k "pipelined-fwd-cpu_top"    # dump an FST waveform
```

Layout:

* `tb/test_runner.py` builds each DUT with Verilator and runs its cocotb module. Its `VARIANTS` table maps each core variant to an RTL folder and parameters. It also lints all three cores with `verilator -Wall`, checks that Yosys does not prune any of them, and checks that every `tests/asm/*.s` assembles to its `tests/hex/*.mem`.
* `tb/rvasm.py` is a small RV32I assembler for the test programs (the hex files used to come from an external tool, so nothing kept them in step with the sources).
* `tb/progen.py` generates the random hazard-dense programs.
* `tb/utils.py` holds shared helpers: clock/reset, `settle()`/`tick()`, `expect()`/`expect_all()`, memory peeking, `run_program()`.
* `tb/models.py` holds the reference models: constants parsed from `cpu_defs_pkg.sv`, an ALU model, `RV32ISim`, a small RV32I instruction-set simulator that also records the executed trace, and `expected_cycles`, the timing model of each variant.
* `tb/units/` tests leaf modules against both RTL trees, `tb/pipelined/` tests the pipeline stages and the hazard and forwarding units, and `tb/cpu/` runs every program in `tests/hex` and the random programs on each core variant.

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

All three core variants have the same ports, so they can be swapped in the same wrapper and compared fairly. The instruction and data memories are outside `cpu_core`; `cpu_top.sv` connects them as block RAMs. Both memory buses are synchronous: data comes back one enabled clock edge after the address.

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
python3 syn/synth.py pipelined-fwd --target xilinx         # the forwarding build (FORWARDING = 1)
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

| Core | Target | Flip-flops | LUTs | LUT RAM | BRAM | Carry | Logic depth |
|------|--------|-----------:|-----:|--------:|-----:|------:|------:|
| Single-cycle | xilinx (7-series) | 34 | 877 | 12 RAM32M | 0 | 44 CARRY4 | 10 |
| Pipelined | xilinx (7-series) | 469 | 1199 | 12 RAM32M | 0 | 44 CARRY4 | 8 |
| Pipelined + fwd | xilinx (7-series) | 473 | 1282 | 12 RAM32M | 0 | 44 CARRY4 | 9 |
| Single-cycle | ice40 | 1058 | 3051 | – | 0 | 122 | 17 |
| Pipelined | ice40 | 440 | 1245 | – | 4 SB_RAM40_4K | 122 | 14 |
| Pipelined + fwd | ice40 | 444 | 1415 | – | 4 SB_RAM40_4K | 122 | 16 |
| Single-cycle | ecp5 | 34 | 1957 | 32 DPR16X4 | 0 | 63 CCU2C | 9 |
| Pipelined | ecp5 | 469 | 1562 | 32 DPR16X4 | 0 | 63 CCU2C | 8 |
| Pipelined + fwd | ecp5 | 473 | 1562 | 32 DPR16X4 | 0 | 63 CCU2C | 10 |

These are `cpu_core` alone, out of context (Xilinx runs with `-noiopad`, so I/O buffers are not counted). `cpu_top` adds the two memories: 2 RAMB18E1 on Xilinx, 4 SB_RAM40_4K on iCE40, 2 DP16KD on ECP5, and no flip-flops.

The register file has no reset, so it maps to LUT RAM instead of about 990 flip-flops and a 32-to-1 read mux per port. iCE40 has no LUT RAM and its BRAM reads synchronously, so the single-cycle core (which reads the register file combinationally) gets a flip-flop register file there, while the pipelined core absorbs its ID/EX register into BRAM. The `generic` target has no RAM primitives, so it always builds the register file from flip-flops; do not use it for area.

Forwarding costs 4 flip-flops (the two registered selects) and, on the LUT counts, +83 on Xilinx and +170 on iCE40; on ECP5 the two builds came out identical. Those differences are inside the noise described next, so the honest summary is "a few percent of area, 1-2 LUT levels".

**Treat LUT counts as ±20%.** ABC's results move a lot with small changes. The stalling pipelined core is logically the same on `main` and with this change, and came out at 1321 LUTs and 1562 LUTs on ECP5. the same single-cycle core is 877 LUTs alone and 1099 inside `cpu_top` on Xilinx, with identical flip-flops, and three equivalent ways of handling its reset came out at 877, 1126 and 1151. Differences between cores smaller than that are not meaningful from Yosys alone; flip-flop and RAM counts are exact.

### Timing

Yosys has no timing model, so it cannot give Fmax. The script reports a proxy: the most LUT levels on any path between flops, RAMs and ports (a LUT-RAM read counts as one level; carry chains and MUXF7/8 count as zero, so adders are under-weighted). See the last column of the area table. On Xilinx the single-cycle core is 10 levels, pipelined 8 to 9 (it varies by one between equivalent netlists), pipelined with forwarding 9; on iCE40 17, 14 and 16 (the single-cycle core's flip-flop register file adds a 32-to-1 mux). Forwarding adds a 3-to-1 mux in front of the ALU, and with it the operand path into the data RAM address and the branch compare.

That the single-cycle core is barely deeper than the pipelined one is real, not a bug: block RAMs register both ends of every memory access, so the single-cycle core's longest path is no longer fetch-to-writeback. It is RAM output → decode → register file → ALU → branch compare → next PC → RAM address, which is roughly the pipelined ID+EX path. What the LUT count misses is that it starts at a BRAM clock-to-out and ends at a BRAM address setup, both slower than a flip-flop's, so expect the single-cycle Fmax to come out lower than the depth suggests.

For a real Fmax, place and route either:

* `--system`: the whole `cpu_top` with BRAMs and 3 pins (`clk_i`, `rst_i`, `debug_halt_o`). This includes the BRAM timing and is the fair single-cycle vs pipelined comparison.
* `--harness`: `syn/timing_harness.sv` around `cpu_core`. Every core input comes from a flop and every core output goes into a flop, so every path is register to register. The 64 input bits are filled from a shift register on one pin and the 103 output bits are folded into a rotating signature register read out on one pin, so it needs 4 pins (`clk_i`, `rst_i`, `scan_i`, `scan_o`) and synthesis still cannot remove any core logic. Use it to time the core without the RAMs' clock-to-out and setup. It adds 271 flip-flops and about 100 LUTs, so take area from the core alone.

### Place and route (iCEBreaker, iCE40UP5K-SG48)

```bash
brew install nextpnr-ice40 icestorm                          # nextpnr-ice40 0.11.1, icestorm 1.2
python3 syn/pnr.py pipelined                                 # cpu_top, 1 placer seed
python3 syn/pnr.py --all --seeds 5 --runtime                 # all variants, runtime = cycles / Fmax
python3 syn/pnr.py --all --seeds 5 --harness                 # core alone in the timing harness
```

`syn/pnr.py` runs `synth.py --target ice40` (`--system` unless `--harness`), then `nextpnr-ice40 --up5k --package sg48` once per placer seed, and reports the median, min and max Fmax, utilization and the worst path. Ports go on real iCEBreaker pins from the official pcf (`syn/boards/icebreaker.pcf`), so every run is a legal board placement. The timing target defaults to 100 MHz so the placer works on every path; the achieved Fmax is reported either way. Outputs are in `syn/out/<design>/ice40-{system,harness}/`.

Results (nextpnr-ice40 0.11.1, Yosys 0.68, seeds 1-5, Fmax in MHz as median (min-max)):

| Variant | Fmax, cpu_top | Fmax, harness | Logic cells | BRAM | Worst path (seed 1) |
|---|---:|---:|---:|---:|---|
| Single-cycle | 13.7 (13.6-14.1) | 13.8 (13.4-14.1) | 4079 / 5280 (77%) | 4 / 30 | fetch → decode → register file → ALU → register file write, 17 LC levels |
| Pipelined | 19.2 (18.9-19.6) | 19.6 (19.4-20.4) | 1604 / 5280 (30%) | 8 / 30 | EX operand select → ALU/branch → redirect into IF/ID PC, 43 LC levels with the carry chain |
| Pipelined + fwd | 17.1 (16.6-17.5) | 17.3 (17.0-17.6) | 1758 / 5280 (33%) | 8 / 30 | MEM/WB → forwarding mux → ALU/branch → redirect into IF/ID, 16 LC levels |

All three fit with room to spare. The seed spread is about ±3%, far smaller than the differences between variants. Routing is 60-75% of every worst path.

Estimated runtime = measured cycles / median `cpu_top` Fmax, in µs (cycles in brackets):

| Program | Single-cycle | Pipelined | Pipelined + fwd |
|---|---:|---:|---:|
| `fwd_loop_test` | **54.3** (746) | 63.9 (1227) | 63.1 (1081) |
| `checksum_test` | **7.7** (106) | 10.1 (194) | 8.8 (151) |
| `fwd_load_test` | 4.9 (67) | 5.2 (99) | **4.1** (70) |
| `fwd_branch_test` | **3.4** (47) | 5.6 (108) | 4.3 (74) |
| `loadstore_test` | 2.1 (29) | 2.0 (39) | **1.5** (26) |
| `ctrlhazard_test` | 3.9 (54) | **3.5** (67) | 3.9 (67) |

`python3 syn/pnr.py --all --seeds 5 --runtime` prints every program. What the numbers say:

* **The single-cycle core is the fastest on both real kernels** (`fwd_loop_test`, `checksum_test`). Pipelining buys only 1.40x in clock (19.2 vs 13.7 MHz) while costing 1.64x in cycles on `fwd_loop_test`; forwarding wins back cycles (1.45x) but loses 11% of the clock, so the two pipelined builds end up within 1% of each other on the loop.
* **The pipeline does not cut the critical path where it should.** A 5-stage pipeline should clock at 2-3x a single-cycle core; this one gets 1.4x because a whole EX stage plus the PC update sits in one cycle: operand select (and, with forwarding, the forwarding mux fed from the WB result mux), the 32-bit ALU and branch compare, and then the redirect that steers the PC and IF/ID registers. Registering the redirect (one more cycle of branch penalty) or computing the branch target and compare apart from the ALU would take that path apart; it is the change that decides whether the pipelined core is worth having.
* **Forwarding costs more clock than it saves on loops.** Its operand mux sits on the critical path; it pays off only on code with back-to-back dependencies and few taken branches (`fwd_alu_test`, `loadstore_test`).
* The harness and `cpu_top` give nearly the same Fmax, so the memory timing is not what limits any of the cores.
* The single-cycle core is 2.5x the logic cells of the pipelined one: iCE40 has no LUT RAM, so its combinationally read register file is 992 flip-flops and two 32-to-1 muxes.

### Running on the iCEBreaker

`rtl/board/icebreaker_top.sv` puts one core and its BRAM memories on the board and runs a table of test cases over and over, checking every run on the board. The clock comes from the iCE40 PLL, so the same design can be built at many frequencies.

**The test.** The table has 1024 cases, built by `syn/board.py`. Case *k* runs one of 8 programs (*k* mod 8) on a data RAM that the board refills with 64 fresh pseudo-random words (xorshift32) before every run, while the core is held in reset:

* four data-driven kernels, `tests/asm/board_*.s`: a multiply-by-repeated-addition table with data-dependent loop counts (`board_mac`), a threshold filter and checksum through a `jal`/`jalr` subroutine (`board_filter`), an in-place insertion sort of 16 signed words (`board_sort`), and sub-word loads and stores with every ALU operation and data-dependent shift amounts (`board_bytes`);
* four random hazard-dense programs from `tb/progen.py`, behind a prologue that loads their registers from the random data.

So every run computes on new operands (random operands exercise the adder's long carry chains and every shift distance, which fixed data never does), takes its own path through the branches and loops, and does not depend on anything an earlier run left behind: `syn/board.py` runs every case on the reference model twice, with zero and with random initial registers, and refuses to build if the results differ. Each run counts clock edges until `ebreak` (the same count the simulation makes) and folds every store into a 32-bit signature; it passes when both equal that case's entry in a ROM of expected values (16-bit cycles, 32-bit signature) computed from the reference model. All 1024 signatures are distinct. After case 1023 the table starts over, so a soak repeats the 1024 cases; it does not keep finding new data.

`tb/fpga/test_icebreaker_top.py` simulates the top with a 16-case table: every run must pass through the table and past its wrap, and a build with a fault injected (`FAULT_CASE`: bit 0 of every store flipped in one case) must report exactly that case's runs as failed. Both are part of the pytest suite, with `test_board_suite_table` for the full table.

```bash
.venv/bin/python syn/board.py pipelined --mhz 12 24 36            # one bitstream per clock
.venv/bin/python syn/board.py --all --mhz 12 16.5 20.25 24 27.75 31.5 36 42 48
openFPGALoader -b ice40_generic syn/out/board/pipelined/suite-24.000MHz/icebreaker.bin
python3 syn/board_monitor.py --manifest syn/out/board/pipelined/suite-24.000MHz/manifest.json
python3 syn/board_sweep.py --seconds 120 --soak 600               # flash and test every built clock, low to high
.venv/bin/python syn/board_paired.py pipelined-fwd 27.75          # same placement, new test vs. old test
```

Each build directory has `icebreaker.bin`, the ROM images (`programs.mem`, `expected.mem`) and a `manifest.json` with the clock, PLL settings, static Fmax and the case table's cycle statistics. Bitstreams are built whatever their timing: above the static Fmax they are out of spec on purpose, so the sweep can find where the hardware fails. Board utilization: single-cycle 98% of the logic cells (5100-5180 of 5280: it barely fits), pipelined 50%, pipelined + fwd 53%; 17 / 21 / 21 of the 30 block RAMs (the expected-value ROM is 12 of them).

**What you should see** after flashing a 12 MHz build:

* `LED1` on the snap-off board blinks about once a second (the clock runs). `LED2` toggles every 65,536 runs, every few seconds.
* The green LED (`LEDG_N`) is on and the red one off: at least one run, no failures. `LED3` (cycle count right) and `LED4` (signature right) are on; `LED5` (a run timed out) is off.
* On the second FTDI channel (`/dev/cu.usbserial-…1`, 115200 8N1), twice a second:
  `runs=0000A2A8 fails=00000000 case=02A7 cyc=0057/0057 sig=0073AC6A/0073AC6A bad=FFFF PASS`
  (hex; this is case 679 on the pipelined core). `case` is the last run's case; `cyc` and `sig` are measured / expected, of the first failing run once there is one (frozen from then on), else of the last run; `bad` is the first failing case (`FFFF`: none). `board_monitor.py` names the failing case's program.
* The user button (`BTN_N`) clears the counters and the recorded failure.

**What to measure and how:**

1. **The real clock.** `board_monitor.py --manifest …` measures runs per second on the host; a run takes the program's cycles plus 81 (64 to load the data, 1 ending edge, a 16-cycle gap), and the manifest has the mean over the table, so that gives the frequency the board actually ran at, a check on the PLL.
2. **The highest clock that passes.** Flash the sweep from low to high for each core and watch each for at least a couple of minutes (millions of runs, thousands of passes through the table); `syn/board_sweep.py` does this and soaks the highest passing clock. Failure looks like the red LED, `fails` counting up, `LED3`/`LED4` going out, or `LED5` (a hang). If the UART output itself turns to garbage, the checker logic is failing too and that build tells you nothing beyond "too fast".
3. **Placement luck.** Every bitstream is placed and routed on its own, and placements differ: nextpnr's static Fmax moves 5-10% between builds of the same design, and on the board the edge moves with it, so a single sweep is not monotonic (see below). `syn/board_paired.py` places one design once and writes two ROM sets into it (`suite`: this test; `control`: `fwd_loop_test` in every slot, which is the old single-program test), so the two bitstreams differ only in block RAM contents. Use it to tell a weak test from a lucky placement.
4. **Runtime.** Hardware runtime = cycles / highest passing clock. Below it is given as the mean over the 1024 cases, and for `fwd_loop_test` to compare with the static estimate in [Place and route](#place-and-route-icebreaker-ice40up5k-sg48).

**Measured on one iCEBreaker v1.1b** (room temperature; `syn/board_sweep.py`, PLL steps of 0.75 MHz near the edge, 2 minutes per clock, then 10 minutes at the highest passing clock; extra 2-minute probes and paired builds after that). Every passing run matched the simulation's cycle count and store signature exactly.

| Core | Highest pass (soak) | Failed at | Old test passed | Mean case runtime | `fwd_loop_test` runtime | Static Fmax |
|---|---:|---|---:|---:|---:|---:|
| Single-cycle | 18.00 MHz (0 fails / 31.2M runs) | 18.75 (1.1% of runs), 19.5 (8%; 15% in a second placement), 20.25 (1 run in 7.1M) | 19.50 MHz | 14.8 µs (266 cycles) | **41.4 µs** | 12.5-13.7 MHz |
| Pipelined | 27.75 MHz (0 fails / 34.3M runs) | 27.0 in one placement (24% of runs); another 27.0 placement and two 27.75 placements passed | 27.75 MHz | 14.6 µs (406 cycles) | 44.2 µs | 18.4-19.8 MHz |
| Pipelined + fwd | 24.00 MHz (0 fails / 34.5M runs) | 24.0 in one placement (2.7%; another placement passed), 27.75 (6-13%, two placements) | 27.75 MHz | **14.1 µs** (338 cycles) | 45.0 µs | 15.6-17.2 MHz |

Same placement, only the ROMs swapped (`syn/board_paired.py`, 2 minutes each):

| Build | Old test (`fwd_loop_test` only) | New test |
|---|---|---|
| Single-cycle @ 19.5 MHz | PASS, 2.9M runs | **FAIL**, 15% of runs (first: `board_mac`, signature wrong) |
| Pipelined + fwd @ 27.75 MHz | PASS, 2.9M runs | **FAIL**, 6% of runs (first: `progen_1018`, 70 cycles instead of 71, signature right) |
| Pipelined + fwd @ 24.0 MHz | PASS, 2.5M runs | PASS, 7.0M runs |
| Pipelined @ 27.0 MHz | PASS, 2.5M runs | PASS, 6.7M runs |
| Pipelined @ 27.75 MHz | PASS, 2.6M runs | PASS, 6.9M runs |

* **The old test overstated two of the three cores.** On the same placement, the single-cycle core at 19.5 MHz and the forwarding core at 27.75 MHz pass the old test and fail 15% and 6% of the new test's runs. The old numbers for those two (19.5 and 27.75 MHz) were not real: they were "fwd_loop_test's data at this clock", and that data misses the slow paths. For the forwarding core the first failures are in the random hazard-dense programs and come out a cycle or more short with the right stores, so the failing path is most likely in the stall/forwarding control (a load-use stall missed or added), which a loop with one fixed dependency pattern never reaches. For single-cycle they are in `board_mac`, whose random 12-bit addends make the adder's carry chain long.
* **The stalling pipelined core's edge did not move** (it passes both tests at 27.0 and 27.75 when placed well); its sweep stopped early only because the 27.0 build was a bad placement.
* **Placement matters about as much as the test.** Builds of one core at one clock range ±5% in static Fmax and, on the board, from 0 to 24% failed runs. One sweep with one placement per clock gives a lower bound with noise of a clock step or two, not a crisp Fmax. To compare cores properly, place several seeds per clock and take the best that soaks clean.
* **Ranking.** On the mixed suite the three cores are within 5% of each other on mean case runtime (forwarding 14.1, pipelined 14.6, single-cycle 14.8 µs), which is inside the placement noise: call it a tie. On `fwd_loop_test` alone the single-cycle core is still fastest (41.4 vs 44.2 and 45.0 µs). The forwarding core lost the most clock (27.75 to 24.0 MHz): part of its large margin over the static estimate under the old test came from the old test not reaching its slow paths. Hardware over static, per passing build, is now 1.54x for forwarding (24.0 vs 15.6), 1.45x pipelined (27.75 vs 19.1) and 1.33x single-cycle (18.0 vs 13.5).
* The 10-minute soaks at the highest passing clocks ran on these placements: single-cycle 18.0 (sweep build), pipelined 27.75 (sweep build), forwarding 24.0 (the paired build's suite bitstream; the sweep's own 24.0 build failed). The sweep also soaked pipelined 26.25 (0 / 32.4M) and forwarding 23.25 (0 / 33.4M).
* **What this still does not cover.** 1024 cases repeat; there is no data the table did not contain, no temperature or voltage variation, one board. It is a room-temperature, this-board result with no guard band; do not quote it as a spec.

`openFPGALoader -b ice40_generic` writes the SPI flash, so the last build flashed starts again at power-up. Use `-b ice40_generic`: on this board and openFPGALoader version `-b icebreaker` did not program it.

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

This reduces stalls for WB-to-ID dependencies without adding new forwarding muxes to the datapath. The forwarding build keeps it, so its forwarding muxes only need the MEM and WB sources (see [Forwarding](#forwarding-pipelined-fwd)).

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

* Shorten the pipelined core's EX → PC redirect path (see [Place and route](#place-and-route-icebreaker-ice40up5k-sg48)): it limits the pipelined builds to 17-19 MHz, which is why they lose to the single-cycle core on runtime
* Load data forwarded from MEM (no load-use bubble; see the `fwd-mem` column in [Cycle counts](#cycle-counts))
* Branch prediction or earlier branch resolution (the 2-cycle redirect penalty is the largest cost left with forwarding)
* Instruction/data cache
* CSR support
* More complete RV32I compliance testing

---

## Summary

This project started as a single-cycle RV32I CPU and evolved into a 5-stage pipelined soft CPU with realistic pipeline control logic. The most important learning outcomes were understanding how instructions move through a pipeline, how control and data hazards affect correctness, and how hardware timing decisions such as half-cycle writeback can reduce stalls.

The project combines RTL design, computer architecture, assembly-level testing, and simulation-based verification into a complete soft CPU implementation.
