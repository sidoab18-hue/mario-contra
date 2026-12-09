; ============================================================
; mario-contra - NMI, main loop, controller, vectors
;   V1 (proof build) == V2 (final build): every routine keeps its
;   address; tools/checks/check_stability.py enforces this.
; ============================================================
nmi:
        pha
        txa
        pha
        tya
        pha
        lda #1
        sta nmi_ready
        inc frame_count
        inc vblank_ticks
        lda #1
        sta vblank_win        ; PPU writes are legal from here ...
        jsr vblank_service
        lda #0
        sta vblank_win        ; ... to here
        pla
        tay
        pla
        tax
        pla
        rti

irq:
        rti

; ------------------------------------------------------------
game_init:
        jsr audio_init
        jsr weapon_init
        jsr player_init
        jsr targets_init
        jsr bullet_clear_all
        jsr ppu_upload_palettes
        jsr ppu_build_level
        jsr hud_draw_full
        jsr oam_build
        jsr ppu_enable
        rts

; ------------------------------------------------------------
; read_pad : 8-button read, MSB first (A,B,SELECT,START,UP,DOWN,LEFT,RIGHT)
; ------------------------------------------------------------
PAD_SH = $F3
read_pad:
        lda pad_cur
        sta pad_prev
        lda #1
        sta JOY1
        lda #0
        sta JOY1
        ldx #8
        lda #0
        sta PAD_SH
@shift:
        lda JOY1
        and #%00000001
        sta tmp0
        lda PAD_SH
        asl
        ora tmp0
        sta PAD_SH
        dex
        bne @shift
        lda PAD_SH
        sta pad_cur
        eor pad_prev
        sta pad_new               ; new presses = cur XOR prev
        rts

; ------------------------------------------------------------
main_loop:
        inc loop_passes
        bne @lp_done
        inc loop_passes_hi
@lp_done:
        jsr wait_frame
        jsr read_pad
        jsr player_tick
        jsr weapon_select
        jsr weapon_tick
        jsr bullets_tick
        jsr targets_tick
        jsr hud_tick
        jsr oam_build
        jmp main_loop

; ------------------------------------------------------------
wait_frame:
        lda #0
        sta nmi_ready
@w:     lda nmi_ready
        beq @w
        rts
