"""Reference models shared by the cocotb testbenches.

* ``DEFS``      - every localparam / enum value in ``cpu_defs_pkg.sv``, parsed from the
                  RTL so the Python side can never drift from the package.
* ``alu_model`` - golden model of ``alu.sv``.
* ``RV32ISim``  - tiny instruction-set simulator for the RV32I subset the cores implement,
                  used as the golden reference for whole-program tests.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

from utils import RTL_DIR

MASK32 = 0xFFFF_FFFF
EBREAK = 0x0010_0073
NOP = 0x0000_0013


# ---------------------------------------------------------------------------
# cpu_defs_pkg.sv
# ---------------------------------------------------------------------------
def parse_cpu_defs(pkg: Path) -> SimpleNamespace:
    """Return every ``NAME = <width>'b<bits>`` constant in the package as an int."""
    text = re.sub(r"//.*", "", pkg.read_text())
    consts = {
        name: int(bits.replace("_", ""), 2)
        for name, bits in re.findall(r"\b([A-Z][A-Z0-9_]*)\s*=\s*\d+'b([01_]+)", text)
    }
    if not consts:
        raise RuntimeError(f"no constants parsed from {pkg}")
    return SimpleNamespace(**consts)


# The pipelined package is a superset of the single-cycle one (adds OPCODE_EBREAK).
DEFS = parse_cpu_defs(RTL_DIR / "pipelined" / "cpu_defs_pkg.sv")


# ---------------------------------------------------------------------------
# Small integer helpers
# ---------------------------------------------------------------------------
def u32(x: int) -> int:
    return x & MASK32


def s32(x: int) -> int:
    x &= MASK32
    return x - (1 << 32) if x & 0x8000_0000 else x


def sext(value: int, bits: int) -> int:
    sign = 1 << (bits - 1)
    return u32((value & (sign - 1)) - (value & sign))


# ---------------------------------------------------------------------------
# ALU
# ---------------------------------------------------------------------------
def alu_model(ctrl: int, a: int, b: int) -> tuple[int, int]:
    """Return ``(result, branch_cond)`` exactly as ``alu.sv`` computes them."""
    d = DEFS
    a, b = u32(a), u32(b)
    sh = b & 0x1F
    results = {
        d.ALU_ADD: u32(a + b),
        d.ALU_SUB: u32(a - b),
        d.ALU_AND: a & b,
        d.ALU_OR: a | b,
        d.ALU_XOR: a ^ b,
        d.ALU_SLL: u32(a << sh),
        d.ALU_SRL: a >> sh,
        d.ALU_SRA: u32(s32(a) >> sh),
        d.ALU_SLT: int(s32(a) < s32(b)),
        d.ALU_SLTU: int(a < b),
        d.ALU_LUI: b,
    }
    conds = {
        d.ALU_BEQ: a == b,
        d.ALU_BNE: a != b,
        d.ALU_BLT: s32(a) < s32(b),
        d.ALU_BGE: s32(a) >= s32(b),
        d.ALU_BLTU: a < b,
        d.ALU_BGEU: a >= b,
    }
    return results.get(ctrl, 0), int(conds.get(ctrl, False))


# ---------------------------------------------------------------------------
# Program loading
# ---------------------------------------------------------------------------
def load_hex(path: Path) -> list[int]:
    """Read a ``$readmemh`` file (one 32-bit word per line)."""
    words = []
    for line in path.read_text().splitlines():
        line = line.split("//")[0].strip()
        if line:
            words.append(int(line, 16))
    return words


# ---------------------------------------------------------------------------
# Instruction-set simulator
# ---------------------------------------------------------------------------
class RV32ISim:
    """Architectural model of the RV32I subset implemented by the cores.

    Memory sizes match the RTL defaults (64-word instruction ROM, 256-byte data RAM).
    Execution stops *before* ``ebreak`` retires, which is the architectural state both
    cores expose when ``debug_halt_o`` rises.
    """

    def __init__(self, program: list[int], imem_words: int = 64, dmem_bytes: int = 256):
        self.imem = (program + [NOP] * imem_words)[:imem_words]
        self.dmem = bytearray(dmem_bytes)
        self.regs = [0] * 32
        self.pc = 0
        self.retired = 0

    # -- memory ---------------------------------------------------------
    def _check(self, addr: int, size: int) -> None:
        if addr < 0 or addr + size > len(self.dmem):
            raise IndexError(f"data access 0x{addr:08x}+{size} outside {len(self.dmem)}-byte RAM")
        if addr % size:
            raise ValueError(f"misaligned {size}-byte access at 0x{addr:08x}: the cores do not support it")

    def load(self, addr: int, size: int, signed: bool) -> int:
        self._check(addr, size)
        val = int.from_bytes(self.dmem[addr:addr + size], "little")
        return sext(val, 8 * size) if signed else val

    def store(self, addr: int, size: int, val: int) -> None:
        self._check(addr, size)
        self.dmem[addr:addr + size] = (val & ((1 << (8 * size)) - 1)).to_bytes(size, "little")

    def word(self, addr: int) -> int:
        return self.load(addr, 4, signed=False)

    # -- execution ------------------------------------------------------
    def fetch(self) -> int:
        idx = self.pc >> 2
        return self.imem[idx] if idx < len(self.imem) else NOP

    def step(self) -> bool:
        """Execute one instruction. Return False (without retiring) on ``ebreak``."""
        d = DEFS
        ins = self.fetch()
        if ins == EBREAK:
            return False

        op = ins & 0x7F
        rd = (ins >> 7) & 0x1F
        f3 = (ins >> 12) & 0x7
        rs1 = self.regs[(ins >> 15) & 0x1F]
        rs2 = self.regs[(ins >> 20) & 0x1F]
        f7 = ins >> 25

        imm_i = sext(ins >> 20, 12)
        imm_s = sext(((ins >> 25) << 5) | ((ins >> 7) & 0x1F), 12)
        imm_b = sext(((ins >> 31) << 12) | (((ins >> 7) & 1) << 11)
                     | (((ins >> 25) & 0x3F) << 5) | (((ins >> 8) & 0xF) << 1), 13)
        imm_u = ins & 0xFFFF_F000
        imm_j = sext(((ins >> 31) << 20) | (((ins >> 12) & 0xFF) << 12)
                     | (((ins >> 20) & 1) << 11) | (((ins >> 21) & 0x3FF) << 1), 21)

        next_pc = u32(self.pc + 4)
        wb = None

        if op == d.OPCODE_RTYPE:
            ctrl = {
                (0x00, 0): d.ALU_ADD, (0x20, 0): d.ALU_SUB, (0x00, 4): d.ALU_XOR,
                (0x00, 6): d.ALU_OR, (0x00, 7): d.ALU_AND, (0x00, 1): d.ALU_SLL,
                (0x00, 5): d.ALU_SRL, (0x20, 5): d.ALU_SRA, (0x00, 2): d.ALU_SLT,
                (0x00, 3): d.ALU_SLTU,
            }[(f7, f3)]
            wb = alu_model(ctrl, rs1, rs2)[0]
        elif op == d.OPCODE_ITYPE:
            ctrl = {0: d.ALU_ADD, 4: d.ALU_XOR, 6: d.ALU_OR, 7: d.ALU_AND,
                    2: d.ALU_SLT, 3: d.ALU_SLTU, 1: d.ALU_SLL,
                    5: d.ALU_SRA if f7 == 0x20 else d.ALU_SRL}[f3]
            wb = alu_model(ctrl, rs1, imm_i)[0]
        elif op == d.OPCODE_LOADS:
            size, signed = {0: (1, True), 1: (2, True), 2: (4, False),
                            4: (1, False), 5: (2, False)}[f3]
            wb = self.load(u32(rs1 + imm_i), size, signed)
        elif op == d.OPCODE_STYPE:
            self.store(u32(rs1 + imm_s), {0: 1, 1: 2, 2: 4}[f3], rs2)
        elif op == d.OPCODE_BTYPE:
            ctrl = {0: d.ALU_BEQ, 1: d.ALU_BNE, 4: d.ALU_BLT, 5: d.ALU_BGE,
                    6: d.ALU_BLTU, 7: d.ALU_BGEU}[f3]
            if alu_model(ctrl, rs1, rs2)[1]:
                next_pc = u32(self.pc + imm_b)
        elif op == d.OPCODE_JAL:
            wb, next_pc = u32(self.pc + 4), u32(self.pc + imm_j)
        elif op == d.OPCODE_JALR:
            wb, next_pc = u32(self.pc + 4), u32(rs1 + imm_i) & ~1 & MASK32
        elif op == d.OPCODE_LUI:
            wb = imm_u
        elif op == d.OPCODE_AUIPC:
            wb = u32(self.pc + imm_u)
        else:
            raise ValueError(f"unsupported instruction 0x{ins:08x} at pc 0x{self.pc:08x}")

        if wb is not None and rd != 0:
            self.regs[rd] = wb
        self.pc = next_pc
        self.retired += 1
        return True

    def run(self, max_steps: int = 10_000) -> "RV32ISim":
        for _ in range(max_steps):
            if not self.step():
                return self
        raise TimeoutError(f"no ebreak within {max_steps} instructions")
