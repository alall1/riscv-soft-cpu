# ALU results forwarded to EX: from MEM (distance 1), from WB (distance 2),
# on rs1, rs2 and both at once, plus the cases a forwarding unit gets wrong:
# the newest of several writes, x0 as a destination, lui/auipc results, shift
# amounts, and store addresses and data.
# The stalling core runs it too (with bubbles); results must be identical.
main:
    addi x1, x0, 7          # x1 = 7
    addi x2, x1, 1          # rs1 <- MEM                          x2 = 8
    add  x3, x2, x1         # rs1 <- MEM (x2), rs2 <- WB (x1)     x3 = 15
    sub  x4, x1, x3         # rs1 <- register file, rs2 <- MEM    x4 = -8
    xor  x5, x4, x4         # both operands <- MEM, same register x5 = 0
    or   x5, x5, x3         # rs1 <- MEM, rs2 <- WB               x5 = 15
    and  x5, x3, x5         # rs1 <- register file, rs2 <- MEM    x5 = 15

# newest write wins: MEM holds the newest x6, WB an older one
    addi x6, x0, 1
    addi x6, x6, 2          # x6 = 3
    addi x6, x6, 4          # x6 = 7
    add  x7, x6, x6         # must use 7 (MEM), not 3 (WB):       x7 = 14

# WB wins over the register file: x8 = 100 is in the register file, 200 in WB
    addi x8, x0, 100
    addi x9, x0, 1
    addi x8, x0, 200
    addi x9, x9, 1          # x9 = 2
    add  x10, x0, x8        # rs2 <- WB:                          x10 = 200

# x0 written with a non-zero value is never forwarded
    addi x0, x0, 55
    add  x11, x0, x0        # x11 = 0
    addi x0, x11, 9
    sub  x11, x11, x0       # x11 = 0
    or   x12, x0, x11       # x12 = 0

# lui / auipc results forwarded
    lui   x13, 0x12345
    addi  x13, x13, 0x678   # x13 = 0x12345678
    auipc x14, 0
    sub   x14, x14, x13     # rs1 <- MEM (auipc), rs2 <- WB

# shift amounts and comparison operands forwarded
    addi x15, x0, 4
    sll  x16, x13, x15      # rs2 <- MEM                          0x23456780
    srl  x17, x16, x15      # rs1 <- MEM, rs2 <- WB               0x02345678
    addi x18, x0, -16
    sra  x18, x18, x15      # x18 = -1
    slt  x19, x18, x17      # rs1 <- MEM                          1
    sltu x20, x18, x19      # rs1 <- WB, rs2 <- MEM               0
    slti x21, x18, 0        # 1
    sltiu x22, x21, 2       # 1

# store address and data forwarded
    addi x23, x0, 64
    sw   x13, 0(x23)        # address <- MEM
    addi x24, x0, -3
    sw   x24, 4(x23)        # data <- MEM, address <- register file
    addi x25, x23, 8
    addi x26, x0, 0x5a
    sb   x26, 1(x25)        # data <- MEM, address <- WB
    sh   x24, 2(x25)        # data <- register file
    sw   x7, 12(x23)
    sw   x10, 16(x23)
    sw   x17, 20(x23)

    ebreak
