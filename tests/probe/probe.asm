; minimal NROM probe ROM used to validate the headless fceux harness
        .inesprg 2
        .ineschr 1
        .inesmir 0
        .inesmap 0
        .org $8000
reset:
        sei
        cld
        ldx #$FF
        txs
        lda #0
        sta $2000
        sta $2001
idle:
        inc $00
        jmp idle
nmi:
        rti
irq:
        rti
        .org $FFFA
        .dw nmi
        .dw reset
        .dw irq
        .incbin "tests/probe/chr.bin"
