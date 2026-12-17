# Board test kernel (syn/board.py suite): checksum_test's filter on input data.
# Counts the input words below a threshold (also an input word, signed
# compare) and mixes every word into a checksum by a path that depends on its
# low bit, through a jal/jalr subroutine. Random inputs make every branch go
# both ways and give the shifts random amounts.
# Reads words 0-16, writes words 32-34.
main:
    addi x10, x0, 0         # array base
    addi x11, x0, 16        # length
    lw   x12, 64(x0)        # threshold
    addi x13, x0, 128       # count goes here
    jal  x1, checksum_filter
    sw   x10, 132(x0)
    sw   x16, 136(x0)
    ebreak

checksum_filter:
    addi x5, x10, 0
    addi x6, x11, 0
    addi x7, x0, 0          # checksum
    addi x8, x0, 0          # count
    addi x16, x0, 0         # unsigned max
loop:
    beq  x6, x0, done
    lw   x9, 0(x5)
    blt  x9, x12, below     # load-use into a branch
    jal  x0, checked
below:
    addi x8, x8, 1
checked:
    bgeu x16, x9, not_max
    addi x16, x9, 0
not_max:
    andi x14, x9, 1
    beq  x14, x0, even
    sll  x15, x9, x9        # shift by the word's own low 5 bits
    xor  x7, x7, x15
    jal  x0, mixed
even:
    sra  x15, x9, x6
    add  x7, x7, x15
mixed:
    addi x5, x5, 4
    addi x6, x6, -1
    jal  x0, loop
done:
    sw   x8, 0(x13)
    addi x10, x7, 0
    jalr x0, x1, 0
