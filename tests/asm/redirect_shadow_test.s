# Wrong-path instructions in the three slots behind a taken branch or jump.
# The redirect acts from MEM, so slot 1 is in EX and must be killed there
# (no store, no register write, no redirect of its own, no halt), and slots 2
# and 3 are flushed from ID/EX and IF/ID. Every wrong-path store writes 0xBAD
# somewhere the final check reads; every wrong-path write clobbers a register
# the model compares.
main:
    addi x8, x0, 128        # store base
    addi x5, x0, 0x2ad      # "bad" marker (0x2ad)
    addi x1, x0, 7
    addi x2, x0, 7
    addi x20, x0, 0         # path counter

    # 1. taken beq; a store in each shadow slot
    beq  x1, x2, t1
    sw   x5, 0(x8)          # slot 1 (EX: killed)
    sw   x5, 4(x8)          # slot 2 (ID)
    sw   x5, 8(x8)          # slot 3 (IF)
t1:
    addi x20, x20, 1

    # 2. jal; slot 1 a load, slot 2 uses it (load-use stall under the redirect)
    sw   x1, 12(x8)         # [140] = 7
    jal  x0, t2
    lw   x6, 12(x8)         # slot 1: killed load
    add  x7, x6, x6         # slot 2: load-use on a killed load
    sw   x7, 16(x8)         # slot 3
t2:
    addi x20, x20, 2

    # 3. taken bne with a taken branch in slot 1 to a bad target
    bne  x1, x0, t3
    beq  x0, x0, bad        # slot 1: its redirect must be dropped
    addi x21, x0, 99        # slot 2
    addi x22, x0, 99        # slot 3
t3:
    addi x20, x20, 4

    # 4. jal with a jal (link write) in slot 1
    jal  x0, t4
    jal  x23, bad           # slot 1: no link in x23, no redirect
    addi x24, x0, 99
    addi x25, x0, 99
t4:
    addi x20, x20, 8

    # 5. jalr with an ebreak in slot 1 (must not halt)
    auipc x9, 0
    addi x9, x9, 24         # -> t5
    jalr x26, x9, 0
    ebreak                  # slot 1
    sw   x5, 20(x8)         # slot 2
    sw   x5, 24(x8)         # slot 3
t5:
    addi x20, x20, 16

    # 6. a taken branch whose target is another taken branch, and a result
    #    produced just before the branch read right at the target
    addi x10, x0, 5
    beq  x1, x2, t6
    addi x10, x0, 99
t6:
    bne  x10, x0, t7
    addi x10, x0, 98
    addi x10, x0, 97
t7:
    add  x11, x10, x10      # 10
    addi x20, x20, 32

    sw   x20, 28(x8)        # [156] = 63
    sw   x11, 32(x8)        # [160] = 10
    jal  x0, done

bad:
    sw   x5, 36(x8)         # [164] = bad
    addi x20, x0, -1

done:
    ebreak
