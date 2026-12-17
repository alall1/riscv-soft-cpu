# Board test kernel (syn/board.py suite): sub-word loads and stores and every
# ALU operation on random operands. Per input word: signed and unsigned byte and
# halfword loads (each byte lane), shifts by data-dependent amounts, signed and
# unsigned compares, and byte/halfword/word stores of the results. Random
# operands exercise the adder's long carry chains and the shifter's every
# distance, which fixed data does not.
# Reads words 0-15, writes words 32-47 and 63.
main:
    addi x1, x0, 0          # input offset
    addi x2, x0, 128        # output pointer
    addi x3, x0, 32         # end (8 words)
    addi x20, x0, 0         # accumulator
loop:
    lb   x4, 0(x1)
    lbu  x5, 1(x1)
    lh   x6, 2(x1)
    lhu  x7, 0(x1)
    lw   x8, 32(x1)
    lbu  x18, 3(x1)
    add  x9, x4, x8
    sub  x10, x6, x5
    sll  x11, x8, x4
    srl  x12, x8, x5
    sra  x13, x8, x6
    slt  x14, x8, x7
    sltu x15, x8, x9
    or   x16, x11, x12
    and  x17, x13, x16
    xor  x20, x20, x9
    add  x20, x20, x10
    sub  x20, x20, x17
    add  x20, x20, x14
    add  x20, x20, x15
    sb   x9, 0(x2)
    sb   x18, 1(x2)
    sh   x10, 2(x2)
    sw   x17, 4(x2)
    addi x1, x1, 4
    addi x2, x2, 8
    blt  x1, x3, loop
    sw   x20, 252(x0)
    ebreak
