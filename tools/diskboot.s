; ---------------------------------------------------------------------------
; Boot sectors for the game disk (tools/mkatr.py puts them in sectors 1-3 of a disk that has no DOS on it).
;
; The OS reads the boot sectors to $0700 and calls the code after the 6 byte header. This code follows the sector chain of
; AUTORUN.SYS (the same file DOS would load, in DOS 2's disk format: 125 data bytes a sector, then the next sector's number
; and the byte count), loads its segments like DOS does, runs INITAD after each and finally jumps through RUNAD.
; mkatr.py writes the number of the file's first sector into FIRST below. Nothing here may be longer than 3 sectors (DOS 2 disks reserve sectors 1-3 for boot code).
; ---------------------------------------------------------------------------

        .setcpu "6502"

BUF     = $0900                 ; the sector buffer, after the loader's 3 sectors ($0700-$087F)
DDEVIC  = $0300                 ; the OS's device control block
DUNIT   = $0301
DCOMND  = $0302
DSTATS  = $0303
DBUFLO  = $0304
DBUFHI  = $0305
DTIMLO  = $0306
DBYTLO  = $0308
DBYTHI  = $0309
DAUX1   = $030A
DAUX2   = $030B
SIOV    = $E459
RUNAD   = $02E0
INITAD  = $02E2
PORTB   = $D301
BASICF  = $03F8
COLBK   = $D01A
COLOR4  = $02C8

; zero page, free at boot
ptr     = $80                   ; where the next byte of the segment goes
endp    = $82                   ; its last address
w       = $84                   ; a word read from the file
nsec    = $86                   ; the next sector of the file (0 = none)
pos     = $88                   ; the next byte to hand out of the sector in BUF
cnt     = $89                   ; how many bytes of it are the file's

        .segment "BOOT"

; ---- the boot header: flags, sectors to read, load address, init address ----
        .byte 0
        .byte 0                 ; (mkatr.py writes the sector count: SECTORS)
        .word $0700
        .word entry

entry:  jmp loader              ; $0706: the OS calls this once everything is read
FIRST:  .word 0                 ; $0709: AUTORUN.SYS's first sector (mkatr.py)

loader:
        lda PORTB               ; BASIC off, as the game's own start does: the file loads into the RAM under its ROM
        ora #$02
        sta PORTB
        lda #1
        sta BASICF
        lda FIRST
        sta nsec
        lda FIRST+1
        sta nsec+1
        lda #0
        sta pos
        sta cnt
        sta INITAD
        sta INITAD+1

; ---- one segment at a time: start, end, bytes (a $FFFF where one begins is skipped) ----
segment:
        jsr getw
        bcs finish
        lda w
        and w+1
        cmp #$FF
        beq segment
        lda w
        sta ptr
        lda w+1
        sta ptr+1
        jsr getw
        bcs finish
        lda w
        sta endp
        lda w+1
        sta endp+1
copy:   jsr getb
        bcs finish
        ldy #0
        sta (ptr),y
        lda ptr
        cmp endp
        bne @more
        lda ptr+1
        cmp endp+1
        beq segdone
@more:  inc ptr
        bne copy
        inc ptr+1
        bne copy
segdone:
        lda INITAD+1            ; the segment set an init address: call it, then go on
        beq segment
        jsr callinit
        lda #0
        sta INITAD
        sta INITAD+1
        beq segment
callinit:
        jmp (INITAD)
finish: jmp (RUNAD)

; ---- a word of the file into w; carry set at the end of the file ----
getw:   jsr getb
        bcs @end
        sta w
        jsr getb
        sta w+1
@end:   rts

; ---- the next byte of the file in A; carry set at the end of the file ----
getb:   lda pos
        cmp cnt
        bcc @have
        lda nsec                ; this sector is used up: the next one, if there is one
        ora nsec+1
        beq @eof
        jsr readsec
        lda BUF+125             ; the link: the file number (6 bits) and the next sector's top 2 bits,
        and #$03
        sta nsec+1
        lda BUF+126             ; ... the low byte,
        sta nsec
        lda BUF+127             ; ... and how many of the first 125 bytes are the file's
        sta cnt
        lda #0
        sta pos
        beq getb
@have:  ldx pos
        lda BUF,x
        inc pos
        clc
        rts
@eof:   sec
        rts

; ---- read sector nsec into BUF; on an error the border flashes red and it tries again ----
readsec:
        lda #$31
        sta DDEVIC
        lda #1
        sta DUNIT
        lda #'R'
        sta DCOMND
        lda #$40
        sta DSTATS
        lda #<BUF
        sta DBUFLO
        lda #>BUF
        sta DBUFHI
        lda #8
        sta DTIMLO
        lda #128
        sta DBYTLO
        lda #0
        sta DBYTHI
        lda nsec
        sta DAUX1
        lda nsec+1
        sta DAUX2
        jsr SIOV
        bpl @ok
        lda #$44
        sta COLOR4
        sta COLBK
        jmp readsec
@ok:    rts
