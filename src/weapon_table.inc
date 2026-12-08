; ============================================================
; weapon_table : one 8-byte row per weapon
;   offsets: W_COOLDOWN W_TTL W_SPEED W_PELLETS W_DAMAGE W_SPREAD W_KICK W_SPRITE
;
; PUMP SHOTGUN : 5 pellet fan, ~26 frame rhythm, heavy damage, kick 2
; AK-47        : single straight round, ~20 frame rhythm, long reach
; DUAL SMG     : single small round, ~8 frame rhythm, very fast
; ============================================================
weapon_table:
        .db 26, 40, 3, 5, 3, 2, 2, 0      ; PUMP SHOTGUN
        .db 20, 90, 5, 1, 2, 0, 1, 0      ; AK-47
        .db  8, 70, 7, 1, 1, 0, 0, 0      ; DUAL SMG

; starting / maximum ammo per weapon
ammo_start:
        .db 40, 90, 180
ammo_max:
        .db 60, 150, 240


; HUD icon tiles (each icon = 2 consecutive 8x8 patterns)
weapon_icon:
        .db TILE_HUD_ICON_PUMP, TILE_HUD_ICON_PUMP+1
        .db TILE_HUD_ICON_AK,   TILE_HUD_ICON_AK+1
        .db TILE_HUD_ICON_SMG,  TILE_HUD_ICON_SMG+1
