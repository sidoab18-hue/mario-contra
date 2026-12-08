; ============================================================
; mario-contra - palettes (32 bytes -> $3F00-$3F1F)
;   $3F00 backdrop / bg0..3 / spr0..3 / spr1..3 / spr2..3
;   palette 0 = mario + dummies (skin/red/black)
;   palette 1 = weapons + bullets (metal / brass)
;   palette 2 = muzzle flash + hit (orange)
; ============================================================
palette_data:
        .db $0F,$01,$11,$21         ; bg : black, deep blue, blue, pale blue
        .db $0F,$16,$27,$18         ; spr0: mario  (black, red, tan, cream)
        .db $0F,$30,$10,$2A         ; spr1: weapons/steel + brass
        .db $0F,$27,$16,$30         ; spr2: flash orange / hit white
        .db $0F,$0F,$0F,$0F         ; spare
