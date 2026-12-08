; ============================================================
; mario-contra - audio (NES APU, 2A03)
;   pulse channel 1 = weapon fire (per weapon envelope)
;   pulse channel 2 = SELECT switch blip / dry click
;   triangle       = jump
;   noise          = shotgun boom tail
; All writes are non-blocking: each sfx only *arms* the channel,
; the frame loop returns immediately, so the game never stalls.
; ============================================================

APU_P1_VOL  = $4000
APU_P1_SWEEP= $4001
APU_P1_LO   = $4002
APU_P1_HI   = $4003
APU_P2_VOL  = $4004
APU_P2_SWEEP= $4005
APU_P2_LO   = $4006
APU_P2_HI   = $4007
APU_TRI_LIN = $4008
APU_TRI_LO  = $400A
APU_TRI_HI  = $400B
APU_NOISE_V = $400C
APU_NOISE_L = $400E
APU_NOISE_H = $400F

; ------------------------------------------------------------
audio_init:
        lda #$0F                     ; enable pulse1, pulse2, triangle, noise
        sta APU_STATUS
        lda #$40                     ; 4-step frame counter
        sta $4017                    ; frame counter (APU_FRAME)
        rts

; ------------------------------------------------------------
; sfx_pump : heavy low boom + noise burst (shotgun)
; ------------------------------------------------------------
sfx_pump:
        lda #%10111111               ; duty 50%, constant volume, max
        sta APU_P1_VOL
        lda #%11001100               ; fast downward sweep = "boom"
        sta APU_P1_SWEEP
        lda #$40
        sta APU_P1_LO
        lda #$08                     ; low pitch
        sta APU_P1_HI
        lda #%00111000               ; noise: constant volume, 12.5% ... long
        sta APU_NOISE_V
        lda #$06
        sta APU_NOISE_L
        lda #$08
        sta APU_NOISE_H
        rts

; ------------------------------------------------------------
; sfx_ak : short sharp crack, higher pitch
; ------------------------------------------------------------
sfx_ak:
        lda #%10001111               ; duty 25%, constant volume
        sta APU_P1_VOL
        lda #%10000001               ; mild downward sweep
        sta APU_P1_SWEEP
        lda #$2A
        sta APU_P1_LO
        lda #$09
        sta APU_P1_HI
        rts

; ------------------------------------------------------------
; sfx_smg : lighter, higher, faster decay (dual SMG)
; ------------------------------------------------------------
sfx_smg:
        lda #%01010111               ; duty 12.5%, constant volume
        sta APU_P1_VOL
        lda #%10000010
        sta APU_P1_SWEEP
        lda #$10
        sta APU_P1_LO
        lda #$0A
        sta APU_P1_HI
        rts

; ------------------------------------------------------------
; sfx_switch : two-tone blip on pulse 2 (weapon select)
; ------------------------------------------------------------
sfx_switch:
        lda #%10111111
        sta APU_P2_VOL
        lda #$60
        sta APU_P2_LO
        lda #$0B
        sta APU_P2_HI
        lda #%10000011
        sta APU_P2_SWEEP
        rts

; ------------------------------------------------------------
; sfx_dry : empty magazine click (noise, very short)
; ------------------------------------------------------------
sfx_dry:
        lda #%00110000
        sta APU_NOISE_V
        lda #$0A
        sta APU_NOISE_L
        lda #$08
        sta APU_NOISE_H
        rts

; ------------------------------------------------------------
; sfx_jump : triangle swoop
; ------------------------------------------------------------
sfx_jump:
        lda #%11111111
        sta APU_TRI_LIN
        lda #$80
        sta APU_TRI_LO
        lda #$08
        sta APU_TRI_HI
        rts

; ------------------------------------------------------------
; sfx_hit : dummy hit confirmation on noise
; ------------------------------------------------------------
sfx_hit:
        lda #%00111010
        sta APU_NOISE_V
        lda #$04
        sta APU_NOISE_L
        lda #$08
        sta APU_NOISE_H
        rts
