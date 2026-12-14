# Loads feeding everything that reads a register in EX. With forwarding, a
# use directly after a load costs one bubble and gets the data from WB; a use
# two instructions later costs nothing. Also checks that the extended value
# (lb/lh/lbu/lhu) is forwarded, not the raw word.
main:
    addi x1, x0, 64         # base
    addi x2, x0, -2
    addi x3, x0, 72
    sw   x2, 0(x1)          # [64] = -2
    sw   x3, 4(x1)          # [68] = 72 (a pointer to [72])
    lui  x4, 0x80001
    addi x4, x4, -128       # x4 = 0x80000f80
    sw   x4, 8(x1)          # [72] = 0x80000f80

    lw   x5, 0(x1)
    addi x6, x5, 10         # load-use on rs1:                    x6 = 8
    lw   x7, 4(x1)
    add  x8, x1, x7         # load-use on rs2:                    x8 = 136
    lw   x9, 0(x1)
    add  x10, x9, x9        # load-use on both operands:          x10 = -4
    lw   x11, 8(x1)
    addi x12, x0, 1
    xor  x12, x11, x12      # use at distance 2, rs1 <- WB:       0x80000f81

    lw   x13, 4(x1)
    lw   x14, 0(x13)        # pointer chase, load address <- load: 0x80000f80

    lb   x15, 8(x1)
    addi x15, x15, 0        # sign-extended byte:                 -128
    lbu  x16, 8(x1)
    add  x16, x16, x0       # zero-extended byte:                 0x80
    lh   x17, 10(x1)
    sub  x17, x0, x17       # rs2 <- loaded half (-32768):        32768
    lhu  x18, 10(x1)
    or   x18, x0, x18       # 0x8000

    lw   x19, 0(x1)
    sw   x19, 12(x1)        # load -> store data:                 [76] = -2
    lw   x20, 4(x1)
    sw   x4, 8(x20)         # load -> store address:              [80] = 0x80000f80
    lbu  x21, 9(x1)
    sb   x21, 3(x20)        # load -> byte store data and address: [75] = 0x0f

    lw   x22, 0(x1)
    bne  x22, x2, fail      # load -> branch rs1, not taken
    lw   x23, 4(x1)
    beq  x3, x23, br_ok     # load -> branch rs2, taken
    jal  x0, fail
br_ok:
    auipc x24, 0
    addi  x24, x24, 24      # address of jr_ok
    sw    x24, 28(x1)
    lw    x25, 28(x1)
    jalr  x26, 0(x25)       # load -> jalr base
    jal   x0, fail
jr_ok:
    lw   x0, 0(x1)          # load into x0 ...
    add  x27, x0, x0        # ... is not forwarded:               x27 = 0
    lw   x28, 4(x1)
    addi x28, x0, 1         # newer ALU write of the loaded register
    add  x29, x28, x28      # rs1 <- MEM (the addi), not the load: x29 = 2
    sw   x29, 20(x1)
    ebreak

fail:
    addi x31, x0, -1
    sw   x31, 24(x1)
    ebreak
