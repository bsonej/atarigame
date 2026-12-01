; The boot bank of the cartridge (ROM banks 0 and 15, identical: whichever the cartridge shows at power-up). The OS finds the
; header at $BFFA, runs cart_run, and this copies the game into RAM from the other banks and starts it. After that the
; game runs from RAM like the .xex does; ROM is read only for the title picture and song (bank 1, always showing except
; while a level is being copied) and for the levels.
;
; The stub that does the copying runs from RAM, as it switches banks. Its table, built by tools/mkcart.py, is a list of
; chunks: bank, address in the ROM window, destination, length (each 7 bytes), ended by a bank of $FF.
        .include "bootdata.inc"          ; BOOT_RUN, BOOT_HOME and the macro that writes the table (made by tools/mkcart.py)
        .import __STUB_LOAD__, __STUB_RUN__, __STUB_SIZE__

CARTBANK = $D500                         ; a write to $D500+bank shows that 8 KB bank at $A000 (Atarimax 128 KB: banks 0-15)
SRC      = $80                           ; zero page, free until the game starts
DST      = $82
LEN      = $84

        .segment "CODE"
cart_init:
        rts                              ; nothing to do before the run vector

cart_run:
        cld
        ldx #0
@c:     lda __STUB_LOAD__,x
        sta __STUB_RUN__,x
        inx
        cpx #<__STUB_SIZE__
        bne @c
        jmp __STUB_RUN__

        .segment "STUB"
stub:
        ldx #0
@next:  lda chunks,x
        cmp #$FF
        beq @go
        tay
        sta CARTBANK,y                   ; show the chunk's bank (what is written does not matter)
        lda chunks+1,x
        sta SRC
        lda chunks+2,x
        sta SRC+1
        lda chunks+3,x
        sta DST
        lda chunks+4,x
        sta DST+1
        lda chunks+5,x
        sta LEN
        lda chunks+6,x
        sta LEN+1
        ldy #0
@page:  lda LEN+1
        beq @tail
@pb:    lda (SRC),y
        sta (DST),y
        iny
        bne @pb
        inc SRC+1
        inc DST+1
        dec LEN+1
        jmp @page
@tail:  lda LEN
        beq @done
@tb:    lda (SRC),y
        sta (DST),y
        iny
        cpy LEN
        bne @tb
@done:  txa
        clc
        adc #7
        tax
        jmp @next
@go:    ldy #BOOT_HOME
        sta CARTBANK,y
        jmp BOOT_RUN

chunks:
        .include "bootchunks.inc"
        .byte $FF

        .segment "HEADER"
        .word cart_run                   ; $BFFA: run address
        .byte 0                          ; $BFFC: a cartridge is here
        .byte 4                          ; $BFFD: it can be started (and does not boot a disk)
        .word cart_init                  ; $BFFE: init address
