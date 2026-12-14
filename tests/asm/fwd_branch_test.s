# Branch compares and jump targets fed by results still in the pipeline, and
# the link register of jal/jalr used right after the jump lands.
main:
    addi x1, x0, 5
    addi x2, x0, 0
loop:
    add  x2, x2, x1         # x2 += x1
    addi x1, x1, -1
    bne  x1, x0, loop       # rs1 <- MEM, taken 4 times:          x2 = 15

    addi x3, x0, 9
    addi x4, x0, 9
    beq  x3, x4, t1         # rs1 <- WB, rs2 <- MEM, taken
    addi x31, x31, 1
t1:
    addi x5, x0, -1
    blt  x5, x0, t2         # rs1 <- MEM, signed, taken
    addi x31, x31, 1
t2:
    bltu x5, x3, bad        # rs1 <- WB, 0xffffffff < 9 unsigned: not taken
    bgeu x5, x4, t3         # rs1 <- register file, taken
    addi x31, x31, 1
t3:
    addi x6, x0, 3
    bge  x6, x5, t4         # rs1 <- MEM, 3 >= -1, taken
    addi x31, x31, 1
t4:
    slt  x7, x5, x6         # x7 = 1
    beq  x7, x0, bad        # rs1 <- MEM, not taken

    jal  x8, l1             # link used right after the jump
l1:
    addi x9, x8, 0          # x9 = address of l1
    auipc x10, 0
    addi x10, x10, 16       # x10 = address of l2
    jalr x11, 0(x10)        # jalr base <- MEM
    addi x31, x31, 1
l2:
    sub  x12, x11, x10      # link of jalr, x12 = -4
    addi x13, x10, 24       # x13 = l2 + 24
    jalr x0, -4(x13)        # jalr base <- MEM, target l2 + 20
    addi x31, x31, 1
    addi x31, x31, 1
    addi x14, x0, 77        # jalr lands here (l2 + 20)
l3:
    addi x15, x0, 2
loop2:
    addi x15, x15, -1
    blt  x0, x15, loop2     # rs2 <- MEM, taken once

    addi x16, x0, 128
    sw   x2, 0(x16)
    sw   x12, 4(x16)
    sw   x31, 8(x16)
    ebreak

bad:
    addi x31, x0, -1
    ebreak
