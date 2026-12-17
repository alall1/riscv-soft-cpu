# Board test kernel (syn/board.py suite): fwd_loop_test's table-then-checksum
# loop, on input data. On the board the data RAM holds random words at the
# start of every run; each table entry is a repeated addition whose addend is
# the top 12 bits of an input word (signed) and whose loop count is its low 4
# bits, so both the values and the number of iterations change from run to run.
# Reads words 0-15, writes words 32-47 and 48-49.
main:
    addi x1, x0, 0          # input offset
    addi x2, x0, 64         # end of input (16 words)
    addi x3, x0, 128        # table base
fill:
    lw   x5, 0(x1)
    andi x7, x5, 15         # loop count (load-use)
    srai x5, x5, 20         # addend
    addi x6, x0, 0
mac:
    beq  x7, x0, mac_done
    add  x6, x6, x5
    addi x7, x7, -1
    jal  x0, mac
mac_done:
    add  x4, x3, x1
    sw   x6, 0(x4)
    addi x1, x1, 4
    blt  x1, x2, fill

    addi x4, x3, 0
    addi x2, x0, 16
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

    sw   x8, 192(x0)
    sw   x9, 196(x0)
    ebreak
