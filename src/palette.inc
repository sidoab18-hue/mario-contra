; ============================================================
; mario-contra - palettes (32 bytes -> $3F00-$3F1F), NES layout:
;   $3F00 bg0  $3F04 bg1  $3F08 bg2  $3F0C bg3
;   $3F10 spr0 $3F14 spr1 $3F18 spr2 $3F1C spr3
; Writing the sprite palettes anywhere else is why sprites used to render
; black: an attribute byte selects $3F11+$04*n, never $3F05+$04*n.
;
;   bg0  : sky + ground (light blue back, brown/orange earth, white highlight)
;   spr0 : mario (red, tan, cream on transparency)
;   spr1 : weapons + bullets (steel / brass)
;   spr2 : muzzle flash + hit flash (orange / white)
;   spr3 : hud accents
; ============================================================
palette_data:
        .db $21,$27,$17,$30         ; $3F00 bg0 : sky blue, earth brown, white
        .db $21,$27,$17,$30         ; $3F04 bg1 (bricks share the earth ramp)
        .db $21,$1A,$2A,$30         ; $3F08 bg2 : green foliage
        .db $21,$0F,$27,$30         ; $3F0C bg3
        .db $0F,$16,$27,$18         ; $3F10 spr0 : mario  (transparent,red,tan,cream)
        .db $0F,$30,$10,$2A         ; $3F14 spr1 : weapons/bullets (white, grey, green)
        .db $0F,$27,$16,$30         ; $3F18 spr2 : flash / hit
        .db $0F,$30,$27,$16         ; $3F1C spr3 : hud accents
