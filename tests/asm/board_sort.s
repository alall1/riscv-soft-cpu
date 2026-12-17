# Board test kernel (syn/board.py suite): insertion sort, signed, of the 16
# input words in place. Each run's random data takes its own path through the
# loops (from 0 to 120 element moves), and every move is a load feeding a
# branch and a store; later loads read words the sort stored just before.
# Sorts words 0-15 in place.
main:
    addi x1, x0, 4          # i (byte offset), from the second word
    addi x2, x0, 64         # end
outer:
    lw   x3, 0(x1)          # key
    addi x4, x1, -4         # j
inner:
    blt  x4, x0, place
    lw   x5, 0(x4)
    bge  x3, x5, place      # load-use into a branch
    sw   x5, 4(x4)
    addi x4, x4, -4
    jal  x0, inner
place:
    sw   x3, 4(x4)
    addi x1, x1, 4
    blt  x1, x2, outer
    ebreak
