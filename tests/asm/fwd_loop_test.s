# A small kernel with a dependency on almost every instruction: fill a table
# with squares, then sum it with a running checksum. Used for the cycle-count
# comparison more than for coverage.
main:
    addi x1, x0, 0          # i
    addi x2, x0, 16         # n
    addi x3, x0, 64         # table base
    addi x4, x3, 0          # pointer
fill:
    addi x5, x1, 0          # square by repeated addition
    addi x6, x0, 0
    addi x7, x1, 0
sq:
    beq  x7, x0, sq_done
    add  x6, x6, x5
    addi x7, x7, -1
    jal  x0, sq
sq_done:
    sw   x6, 0(x4)
    addi x4, x4, 4
    addi x1, x1, 1
    blt  x1, x2, fill

    addi x4, x3, 0
    addi x8, x0, 0          # sum
    addi x9, x0, 0          # checksum
sum:
    lw   x10, 0(x4)
    add  x8, x8, x10        # load-use
    slli x11, x9, 1
    xor  x9, x11, x10
    addi x4, x4, 4
    addi x2, x2, -1
    bne  x2, x0, sum

    sw   x8, 0(x0)
    sw   x9, 4(x0)
    ebreak
