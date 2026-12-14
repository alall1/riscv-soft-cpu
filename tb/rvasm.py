#!/usr/bin/env python3
"""Minimal two-pass assembler for the RV32I subset the cores implement.

    python3 tb/rvasm.py tests/asm/fwd_alu_test.s              # writes tests/hex/fwd_alu_test.mem
    python3 tb/rvasm.py tests/asm/*.s                         # regenerate every hex file
    python3 tb/rvasm.py tests/asm/foo.s -o /tmp/foo.mem

Syntax: one instruction per line, ``label:`` (alone or before an instruction),
``#`` or ``//`` comments, registers ``x0``-``x31`` or ABI names, decimal or
0x immediates, ``imm(reg)`` for loads, stores and jalr. Pseudo-instructions:
``nop``, ``mv``, ``li`` (12-bit only), ``j``, ``ret``. Branch and jal targets
are labels or numeric byte offsets.

Output is a ``$readmemh`` file, one 8-digit word per line, which is what the
hex files in tests/hex hold. The encoder functions (``encode``) are also used
by the testbenches to build random programs.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ABI = ["zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2", "s0", "s1",
       "a0", "a1", "a2", "a3", "a4", "a5", "a6", "a7",
       "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11",
       "t3", "t4", "t5", "t6"]
REGS = {**{f"x{i}": i for i in range(32)}, **{n: i for i, n in enumerate(ABI)}, "fp": 8}

# name: (opcode, funct3, funct7)
R_OPS = {
    "add": (0x33, 0, 0x00), "sub": (0x33, 0, 0x20), "sll": (0x33, 1, 0x00),
    "slt": (0x33, 2, 0x00), "sltu": (0x33, 3, 0x00), "xor": (0x33, 4, 0x00),
    "srl": (0x33, 5, 0x00), "sra": (0x33, 5, 0x20), "or": (0x33, 6, 0x00),
    "and": (0x33, 7, 0x00),
}
I_OPS = {"addi": 0, "slti": 2, "sltiu": 3, "xori": 4, "ori": 6, "andi": 7}
SHIFT_OPS = {"slli": (1, 0x00), "srli": (5, 0x00), "srai": (5, 0x20)}
LOAD_OPS = {"lb": 0, "lh": 1, "lw": 2, "lbu": 4, "lhu": 5}
STORE_OPS = {"sb": 0, "sh": 1, "sw": 2}
BRANCH_OPS = {"beq": 0, "bne": 1, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}

EBREAK = 0x0010_0073
NOP = 0x0000_0013


class AsmError(ValueError):
    pass


# ---------------------------------------------------------------------------
# Field encoders
# ---------------------------------------------------------------------------
def _check(value: int, bits: int, signed: bool = True, what: str = "immediate") -> int:
    lo, hi = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)
    if not lo <= value <= hi:
        raise AsmError(f"{what} {value} does not fit in {bits} bits")
    return value & ((1 << bits) - 1)


def r_type(op: int, f3: int, f7: int, rd: int, rs1: int, rs2: int) -> int:
    return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def i_type(op: int, f3: int, rd: int, rs1: int, imm: int) -> int:
    return (_check(imm, 12) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def s_type(f3: int, rs1: int, rs2: int, imm: int) -> int:
    imm = _check(imm, 12)
    return ((imm >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | ((imm & 0x1F) << 7) | 0x23


def b_type(f3: int, rs1: int, rs2: int, off: int) -> int:
    if off % 2:
        raise AsmError(f"branch offset {off} is odd")
    imm = _check(off, 13, what="branch offset")
    return (((imm >> 12) & 1) << 31) | (((imm >> 5) & 0x3F) << 25) | (rs2 << 20) | (rs1 << 15) \
        | (f3 << 12) | (((imm >> 1) & 0xF) << 8) | (((imm >> 11) & 1) << 7) | 0x63


def u_type(op: int, rd: int, imm20: int) -> int:
    return (_check(imm20, 20, signed=False, what="upper immediate") << 12) | (rd << 7) | op


def j_type(rd: int, off: int) -> int:
    if off % 2:
        raise AsmError(f"jump offset {off} is odd")
    imm = _check(off, 21, what="jump offset")
    return (((imm >> 20) & 1) << 31) | (((imm >> 1) & 0x3FF) << 21) | (((imm >> 11) & 1) << 20) \
        | (((imm >> 12) & 0xFF) << 12) | (rd << 7) | 0x6F


# ---------------------------------------------------------------------------
# Operand parsing
# ---------------------------------------------------------------------------
def reg(tok: str) -> int:
    try:
        return REGS[tok.strip().lower()]
    except KeyError:
        raise AsmError(f"unknown register {tok!r}") from None


def num(tok: str) -> int:
    try:
        return int(tok.strip(), 0)
    except ValueError:
        raise AsmError(f"bad number {tok!r}") from None


def mem_operand(tok: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(-?\w*)\s*\(\s*(\w+)\s*\)\s*", tok)
    if not m:
        raise AsmError(f"expected imm(reg), got {tok!r}")
    return (num(m.group(1)) if m.group(1) else 0), reg(m.group(2))


def target(tok: str, labels: dict[str, int], pc: int) -> int:
    """Byte offset from ``pc`` to a label, or a literal offset."""
    tok = tok.strip()
    if tok in labels:
        return labels[tok] - pc
    try:
        return int(tok, 0)
    except ValueError:
        raise AsmError(f"unknown label {tok!r}") from None


# ---------------------------------------------------------------------------
# Instructions
# ---------------------------------------------------------------------------
def encode(mnemonic: str, ops: list[str], labels: dict[str, int] | None = None, pc: int = 0) -> int:
    """Encode one instruction. ``ops`` are the comma-separated operand strings."""
    m = mnemonic.lower()
    labels = labels or {}

    def need(n: int) -> None:
        if len(ops) != n:
            raise AsmError(f"{m} takes {n} operands, got {len(ops)}")

    if m in R_OPS:
        need(3)
        op, f3, f7 = R_OPS[m]
        return r_type(op, f3, f7, reg(ops[0]), reg(ops[1]), reg(ops[2]))
    if m in I_OPS:
        need(3)
        return i_type(0x13, I_OPS[m], reg(ops[0]), reg(ops[1]), num(ops[2]))
    if m in SHIFT_OPS:
        need(3)
        f3, f7 = SHIFT_OPS[m]
        return r_type(0x13, f3, f7, reg(ops[0]), reg(ops[1]), _check(num(ops[2]), 5, signed=False, what="shamt"))
    if m in LOAD_OPS:
        need(2)
        imm, rs1 = mem_operand(ops[1])
        return i_type(0x03, LOAD_OPS[m], reg(ops[0]), rs1, imm)
    if m in STORE_OPS:
        need(2)
        imm, rs1 = mem_operand(ops[1])
        return s_type(STORE_OPS[m], rs1, reg(ops[0]), imm)
    if m in BRANCH_OPS:
        need(3)
        return b_type(BRANCH_OPS[m], reg(ops[0]), reg(ops[1]), target(ops[2], labels, pc))
    if m == "lui":
        need(2)
        return u_type(0x37, reg(ops[0]), num(ops[1]))
    if m == "auipc":
        need(2)
        return u_type(0x17, reg(ops[0]), num(ops[1]))
    if m == "jal":
        if len(ops) == 1:
            ops = ["x1", ops[0]]
        need(2)
        return j_type(reg(ops[0]), target(ops[1], labels, pc))
    if m == "jalr":
        if len(ops) == 1:                               # jalr rs1
            return i_type(0x67, 0, 1, reg(ops[0]), 0)
        if len(ops) == 2:                               # jalr rd, imm(rs1)
            imm, rs1 = mem_operand(ops[1])
            return i_type(0x67, 0, reg(ops[0]), rs1, imm)
        need(3)                                         # jalr rd, rs1, imm
        return i_type(0x67, 0, reg(ops[0]), reg(ops[1]), num(ops[2]))
    if m == "ebreak":
        need(0)
        return EBREAK
    # pseudo-instructions
    if m == "nop":
        need(0)
        return NOP
    if m == "mv":
        need(2)
        return i_type(0x13, 0, reg(ops[0]), reg(ops[1]), 0)
    if m == "li":
        need(2)
        return i_type(0x13, 0, reg(ops[0]), 0, num(ops[1]))
    if m == "j":
        need(1)
        return j_type(0, target(ops[0], labels, pc))
    if m == "ret":
        need(0)
        return i_type(0x67, 0, 0, 1, 0)
    raise AsmError(f"unknown instruction {mnemonic!r}")


def _split(line: str) -> tuple[list[str], str | None]:
    """Strip comments; return (labels on this line, instruction text or None)."""
    line = re.split(r"#|//", line, maxsplit=1)[0].strip()
    labels = []
    while True:
        m = re.match(r"^([A-Za-z_.][\w.]*)\s*:\s*(.*)$", line)
        if not m:
            break
        labels.append(m.group(1))
        line = m.group(2)
    return labels, (line or None)


def assemble(text: str) -> list[int]:
    """Assemble source text into a list of 32-bit words (code starts at address 0)."""
    labels: dict[str, int] = {}
    insns: list[tuple[int, int, str]] = []   # (line number, pc, text)
    pc = 0
    for n, line in enumerate(text.splitlines(), 1):
        names, ins = _split(line)
        for name in names:
            if name in labels:
                raise AsmError(f"line {n}: duplicate label {name!r}")
            labels[name] = pc
        if ins:
            insns.append((n, pc, ins))
            pc += 4

    words = []
    for n, pc, ins in insns:
        mnemonic, _, rest = ins.partition(" ")
        ops = [o.strip() for o in rest.split(",")] if rest.strip() else []
        try:
            words.append(encode(mnemonic, ops, labels, pc))
        except AsmError as e:
            raise AsmError(f"line {n}: {ins}: {e}") from None
    return words


def to_mem(words: list[int]) -> str:
    return "".join(f"{w:08x}\n" for w in words)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", nargs="+", type=Path)
    ap.add_argument("-o", "--output", type=Path, help="output file (one source only); default tests/hex/<name>.mem")
    args = ap.parse_args()
    if args.output and len(args.sources) != 1:
        ap.error("-o needs exactly one source")
    hex_dir = Path(__file__).resolve().parents[1] / "tests" / "hex"
    for src in args.sources:
        out = args.output or hex_dir / (src.stem + ".mem")
        out.write_text(to_mem(assemble(src.read_text())))
        print(f"{src} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
