"""Random hazard-dense RV32I programs for the whole-core tests.

Every instruction reads and writes a pool of only seven registers (x1-x7, and
x0 now and then), so almost every instruction depends on one of the two before
it: EX->EX, MEM->EX, load-use, load -> store data, load -> branch and so on, in
combinations nobody would write by hand. Control flow only goes forward
(branches, jal, and jalr through an auipc-computed address), so every program
terminates at its final ebreak.

Loads and stores use x8 (= 64, set once) or x9 (recomputed from x8 just before
some accesses, so the address itself is forwarded) as the base, with aligned
offsets, so every access is legal on the cores.
"""

from __future__ import annotations

import random

from rvasm import BRANCH_OPS, LOAD_OPS, R_OPS, STORE_OPS, encode

POOL = [f"x{i}" for i in range(1, 8)]
BASE = "x8"         # data base address, never overwritten
ADDR = "x9"         # forwarded address register

I_ALU = ["addi", "slti", "sltiu", "xori", "ori", "andi"]
SHIFTS = ["slli", "srli", "srai"]
SIZE = {"lb": 1, "lbu": 1, "lh": 2, "lhu": 2, "lw": 4, "sb": 1, "sh": 2, "sw": 4}


def random_program(seed: int, length: int = 56) -> list[int]:
    """At least ``length`` body words (at most length + 2), plus 2 setup words and the
    ebreak: 61 words or fewer by default, within the 64-word ROM."""
    rng = random.Random(seed)

    def src() -> str:
        return "x0" if rng.random() < 0.05 else rng.choice(POOL)

    def dst() -> str:
        return "x0" if rng.random() < 0.05 else rng.choice(POOL)

    def mem_off(size: int) -> int:
        return rng.randrange(0, 64, size)

    body: list[tuple[str, list[str]] | tuple[str, str, int]] = []
    while sum(3 if item[0] == "jalr" else 1 for item in body) < length:
        kind = rng.choices(
            ["r", "i", "shift", "lui", "auipc", "load", "store", "addr", "branch", "jal", "jalr"],
            weights=[18, 12, 4, 2, 2, 16, 10, 4, 10, 3, 3])[0]
        if kind == "r":
            body.append((rng.choice(list(R_OPS)), [dst(), src(), src()]))
        elif kind == "i":
            body.append((rng.choice(I_ALU), [dst(), src(), str(rng.randint(-2048, 2047))]))
        elif kind == "shift":
            body.append((rng.choice(SHIFTS), [dst(), src(), str(rng.randint(0, 31))]))
        elif kind == "lui":
            body.append(("lui", [dst(), str(rng.randrange(1 << 20))]))
        elif kind == "auipc":
            body.append(("auipc", [dst(), str(rng.randrange(1 << 20))]))
        elif kind == "load":
            op = rng.choice(list(LOAD_OPS))
            base = rng.choice([BASE, ADDR])
            body.append((op, [dst(), f"{mem_off(SIZE[op])}({base})"]))
        elif kind == "store":
            op = rng.choice(list(STORE_OPS))
            base = rng.choice([BASE, ADDR])
            body.append((op, [src(), f"{mem_off(SIZE[op])}({base})"]))
        elif kind == "addr":
            body.append(("addi", [ADDR, BASE, str(rng.randrange(0, 64, 4))]))
        elif kind == "branch":
            # forward, skipping 0-3 instructions: ("branch", mnemonic, skip)
            body.append(("branch", rng.choice(list(BRANCH_OPS)), rng.randint(0, 3), src(), src()))
        elif kind == "jal":
            body.append(("jal", dst(), rng.randint(0, 3)))
        else:
            body.append(("jalr", dst(), rng.randint(0, 2)))

    # Lay the program out; jalr expands to auipc + addi + jalr. Branch and jump
    # targets are item boundaries, so nothing lands inside an expansion.
    setup = [("addi", [BASE, "x0", "64"]), ("addi", [ADDR, "x0", "64"])]
    words: list[int] = [encode(m, ops) for m, ops in setup]
    addr = [len(setup) * 4]
    for item in body:
        addr.append(addr[-1] + (12 if item[0] == "jalr" else 4))
    end = addr[-1]                                  # address of the ebreak

    def item_target(i: int, skip: int) -> int:
        return addr[min(i + 1 + skip, len(body))]

    for i, item in enumerate(body):
        pc = addr[i]
        assert pc == len(words) * 4
        if item[0] == "branch":
            _, op, skip, a, b = item
            words.append(encode(op, [a, b, str(item_target(i, skip) - pc)]))
        elif item[0] == "jal":
            _, rd, skip = item
            words.append(encode("jal", [rd, str(item_target(i, skip) - pc)]))
        elif item[0] == "jalr":
            _, rd, skip = item
            tmp = rng.choice(POOL)
            words.append(encode("auipc", [tmp, "0"]))
            words.append(encode("addi", [tmp, tmp, str(item_target(i, skip) - pc)]))
            words.append(encode("jalr", [rd, f"0({tmp})"]))
        else:
            words.append(encode(item[0], item[1]))
    assert len(words) * 4 == end
    words.append(encode("ebreak", []))
    return words
