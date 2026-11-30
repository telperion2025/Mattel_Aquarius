; ===========================================================================
; AQUARIUS SYNTH ROM 1.0 -- clean-room replacement ROM (Stage 9)
; ---------------------------------------------------------------------------
; Written from scratch for the Mattel Aquarius emulator project
; (telperion2025/Mattel_Aquarius).  No instruction sequence, table or string
; in this file is transcribed from any Mattel ROM or third-party
; disassembly: it is an original implementation of a minimal ROM monitor
; designed against the documented Aquarius memory map and I/O port decode
; (docs/aquarius/design-spec.md section 2), which are themselves [C]-marked
; facts of the hardware, not copyrightable ROM expression.
;
; [S] 2026-11-29: original work, clean-room, distributable under the
;     synth/ LICENCE (licence choice [TBD] MIT vs BSD-2).
;
; RAM variable map ($3800+ variable area, below stack):
;   CURROW  $3880  text cursor row    (0-23)
;   CURCOL  $3881  text cursor column (0-39)
;   KLAST   $3882  last scanned key matrix index ($ff = none)
;   KCNT    $3883  debounce scan counter ($ff = already emitted)
;   SHIFTF  $3884  shift-held flag ($01/$00)
;   BUFLEN  $3885  command line buffer length
;   KIDX    $3887  scan column cursor (0-7)
;   LINEBUF $3890  command line buffer (48 bytes)
;   TAPENAME$38C0  tape file name (6 bytes, NUL padded)
;   DATAST  $3900  SAVE/LOAD payload area (1 KB)
;
; Keyboard matrix: 8 columns x 6 rows, scanned with IN A,(C) where
; B = column mask ($7F, $BF, ..., $FE) and C = $FF.  Read returns raw rows
; with pressed keys as 0; the ROM complements.  Internal key index =
; col*6+row, internal col 0 = mask $7F.  Internal col 0 row 4 = SHIFT,
; row 5 = CTRL (never emitted as characters; the scan skips them and keeps
; looking at later columns, so SHIFT held with another key works).
;
; Cassette: pulse train on port $FC (write = level out, read = EAR).
; Each bit = four half-cycles (levels 0,1,0,1); a 0-bit half-cycle is
; ~2080 T (djnz delay 160), a 1-bit half-cycle ~1040 T (delay 80).
; Byte frame = 1 start 0 + 8 data bits MSB first + 2 stop 1s.  Layout:
;   [sync: 12 x $FF + $00][name: 6 bytes][sync][data: 1024 bytes][10 x $00]
;
; Register discipline (every routine here was bitten by one of these):
;   putc/curaddr clobber AF, BC, DE, HL -- callers with live pointers or
;   counters must push/pop around every putc call
;   wbyte/rbyte preserve BC but clobber AF, DE, HL
;   readbit uses B as a pulse counter; rbyte saves the caller's B/BC
;
; Interrupts stay disabled for the whole life of the machine: there is no
; IM1 handler and $0038 falls inside this ROM's code region.
; ===========================================================================

CURROW  EQU $3880
CURCOL  EQU $3881
KLAST   EQU $3882
KCNT    EQU $3883
SHIFTF  EQU $3884
BUFLEN  EQU $3885
KIDX    EQU $3887
LINEBUF EQU $3890
TAPENAME EQU $38C0
DATAST  EQU $3900
DATALEN EQU $0400

    org $0000

; ---------------------------------------------------------------------------
; reset
; ---------------------------------------------------------------------------
reset:
    di                      ; no interrupt handler exists; never re-enabled
    call rst_sp             ; pick SP by RAM size (same 3 bytes as the old
                            ; 'ld sp,$3fe0'; the tail routine keeps every
                            ; pre-existing address stable) [C 2026-11-30]
    xor a
    out ($ff),a             ; software-lock XOR pattern 0 (lock value 0)
    call cls
    ld hl,banner1
    call prstr
    ld hl,banner2
    call prstr
    ld hl,banner3
    call prstr
    call newline

; ---------------------------------------------------------------------------
; main monitor loop
; ---------------------------------------------------------------------------
main:
    call prompt
m_loop:
    call getkey             ; one matrix scan per call, A=0 if nothing
    or a
    jr z,m_loop
    cp $0d                  ; CR
    jr z,m_cr
    cp $08                  ; backspace
    jr z,m_bs
    cp $20                  ; printable range only
    jr c,m_loop
    cp $80
    jr nc,m_loop
    ld c,a                  ; save char
    ld a,(BUFLEN)
    cp 48
    jr nc,m_loop            ; buffer full: swallow
    inc a
    ld (BUFLEN),a
    dec a
    ld d,$00
    ld e,a
    ld hl,LINEBUF
    add hl,de
    ld (hl),c
    ld a,c
    call putc
    jr m_loop
m_bs:
    ld a,(BUFLEN)
    or a
    jr z,m_loop
    dec a
    ld (BUFLEN),a
    ld a,$08
    call putc
    ld a,$20
    call putc
    ld a,$08
    call putc
    jr m_loop
m_cr:
    ld a,$0a
    call putc
    call doline
    jr main

; ---------------------------------------------------------------------------
; command dispatch.  All commands are >= 3 characters, so BUFLEN >= 3 is
; required before any second/third-letter read (guards against stale buffer
; bytes from a previous longer command).  Cross-block jumps use JP: JR is
; out of range over the whole command section.
; ---------------------------------------------------------------------------
doline:
    ld a,(BUFLEN)
    or a
    ret z
    cp $03
    jp c,badcmd
    ld hl,LINEBUF
    ld a,(hl)
    call upr
    cp 'C'
    jp z,do_c
    cp 'V'
    jp z,do_ver
    cp 'H'
    jp z,do_help
    cp 'P'
    jp z,do_p
    cp 'M'
    jp z,do_mem
    cp 'S'
    jp z,do_save
    cp 'L'
    jp z,do_load
    jp doli2              ; second-stage dispatch, appended at the image
                          ; tail: keeps every pre-existing address (the
                          ; inter-bank contract: PUTC/PRSTR/NEWLINE)
                          ; stable [C 2026-11-30, Stage 10B-2]

do_c:
    inc hl                  ; second letter
    ld a,(hl)
    call upr
    cp 'L'
    jr z,dc_cls             ; CL... (CLS); CALL starts CA, not CL
    cp 'A'
    jp z,dc_call2
    jp badcmd
dc_cls:
    inc hl                  ; third letter, no inc of its own here [C]
    ld a,(hl)
    call upr
    cp 'S'
    jr nz,not_cl
    call cls
    ret
not_cl:
    jp badcmd

do_ver:
    inc hl
    ld a,(hl)
    call upr
    cp 'E'
    jp nz,badcmd
    ld hl,vermsg
    call prstr
    ret

do_help:
    inc hl
    ld a,(hl)
    call upr
    cp 'E'
    jp nz,badcmd
    ld hl,helpmsg
    call prstr
    ret

do_p:
    inc hl
    ld a,(hl)
    call upr
    cp 'E'
    jr z,dp_peek
    cp 'O'
    jr z,dp_poke
    jp badcmd
dp_peek:
    inc hl
    call rdhex4             ; HL = address, DE = end pointer
    ld a,(hl)
    call prhexb
    call newline
    ret
dp_poke:
    inc hl
    call rdhex4             ; HL = address, DE = end pointer
    push hl                 ; keep the address
    ex de,hl                ; HL = parse cursor again
    call rdhex2             ; value in L
    ld a,l
    pop hl
    ld (hl),a
    ret

do_mem:
    inc hl
    call rdhex4             ; HL = start address
    call memdump
    ret

dc_call:
    ; superseded by dc_call2 (appended at the image tail) [C 2026-11-30];
    ; these bytes stay so no later address moves: the inter-bank
    ; contract pins PUTC $0286 / PRSTR $0311 / NEWLINE $0301.
    inc hl
    call rdhex4
    jp (hl)                 ; the callee's RET returns into the monitor


; ---------------------------------------------------------------------------
; SAVE "NAME" -- write name + 1 KB payload from DATAST to tape
; ---------------------------------------------------------------------------
do_save:
    inc hl
    call skplet
    ld a,(hl)
    cp '"'
    jp nz,badcmd
    inc hl
    call rdname
    call wr_sync
    ld hl,TAPENAME
    ld b,$06
dsv_name:
    ld a,(hl)
    inc hl
    call wbyte
    djnz dsv_name
    call wr_sync
    ld hl,DATAST
    ld bc,DATALEN
dsv_data:
    ld a,(hl)
    inc hl
    call wbyte
    dec bc
    ld a,b
    or c
    jr nz,dsv_data
    ld b,$0a
dsv_tail:
    xor a
    call wbyte
    djnz dsv_tail
    ld hl,savedmsg
    call prstr
    ret

; ---------------------------------------------------------------------------
; LOAD "NAME" -- hunt the tape for the named file, restore 1 KB to DATAST
; ---------------------------------------------------------------------------
do_load:
    inc hl
    call skplet
    ld a,(hl)
    cp '"'
    jp nz,badcmd
    inc hl
    call rdname
    ld hl,loadmsg
    call prstr
dld_try:
    call hunt_sync
    ld hl,TAPENAME
    ld b,$06
dld_name:
    push bc
    push hl
    call rbyte
    pop hl
    pop bc
    cp (hl)
    jr nz,dld_try          ; wrong file: keep hunting
    inc hl
    djnz dld_name
    ; name matched -- no printing here: the tape keeps running and any
    ; screen output costs thousands of T, which slips the cell framing
    ; one bit late (observed 2026-11-29).  All messages print after the
    ; data phase so reading stays continuous. [C 2026-11-29]
    call hunt_sync          ; second sync between name and data
    ld hl,DATAST
    ld bc,DATALEN
dld_data:
    push bc
    push hl
    call rbyte
    ld e,a                  ; stash the loaded byte: pop pair must not lose it [C]
    pop hl
    pop bc
    ld a,e
    ld (hl),a
    inc hl
    dec bc
    ld a,b
    or c
    jr nz,dld_data
    ld hl,foundmsg
    call prstr
    ld hl,TAPENAME
    ld b,$06
dld_show:
    ld a,(hl)
    or a
    jr z,dld_shown         ; typed names cannot contain $00: stop at padding [C]
    push hl
    push bc
    call putc               ; putc clobbers HL and BC [C]
    pop bc
    pop hl
    inc hl
    djnz dld_show
dld_shown:
    call newline
    ret

; ---------------------------------------------------------------------------
; BLOAD addr len -- load a raw machine-code block from the tape to addr.
; [S 2026-11-30, Stage 10B-2] Reads the Add On Electronics code-tape
; framing pinned in 10B-1: [sync][6-byte name][NO second sync][raw data].
; The name is read but NOT compared: the two-tape code blocks are all
; named "######", and any 6-byte name is accepted.  The five $00 bytes
; that follow the name are part of the data stream and land at addr,
; exactly as the real ROM's CLOAD* fill writes them (verified 10B-1:
; fill starts at array-base+7, entry = base+7 runs five NOPs into the
; code).  Termination is by the given length, not the 10-zero rule.
badcmd:
    ld hl,errmsg
    call prstr
    ret

; ---------------------------------------------------------------------------
; parsing helpers
; ---------------------------------------------------------------------------
upr:                        ; uppercase A in place
    cp 'a'
    ret c
    cp 'z'+1
    ret nc
    and $df
    ret

skplet:                     ; at (HL): skip A-Z/a-z, then skip spaces
skp1:
    ld a,(hl)
    call upr
    cp 'A'
    jr c,skp2
    cp 'Z'+1
    jr nc,skp2
    inc hl
    jr skp1
skp2:
    ld a,(hl)               ; reload: the letter test leaves A transformed [C]
    cp ' '
    jr nz,skp3
    inc hl
    jr skp2
skp3:
    ret

rdnib:                      ; hex char in A -> nibble in A, carry = bad
    cp '0'
    jr c,rn_bad
    cp '9'+1
    jr c,rn_ok
    cp 'A'
    jr c,rn_bad
    cp 'F'+1
    jr nc,rn_bad
    sub 'A'-'9'-1
rn_ok:
    sub '0'
    ret                     ; carry clear
rn_bad:
    scf
    ret

rdhex4:                     ; 4 hex digits at (HL) -> address HL, end ptr DE
    call skplet
    ld d,h
    ld e,l
    ld hl,$0000
    ld b,$04
    jr rh_loop
rdhex2:                     ; 2 hex digits at (HL) -> value in HL (0-255)
    call skplet
    ld d,h
    ld e,l
    ld hl,$0000
    ld b,$02
rh_loop:
    ld a,(de)
    call rdnib
    jr c,rh_done
    ld c,a
    push bc                 ; save the digit count: B must be 0 for add hl,bc [C 2026-11-29]
    ld b,$00
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,bc
    pop bc                  ; restore the digit count [C 2026-11-29]
    inc de
    djnz rh_loop            ; count down properly: exactly 4 (or 2) digits [C 2026-11-29]
rh_done:
    ret

rdname:                     ; at (HL): name chars until closing quote, max 6
    ld de,TAPENAME
    ld b,$06
    xor a
rnclr:
    ld (de),a
    inc de
    djnz rnclr              ; NUL-fill all six
    ld de,TAPENAME
    ld b,$06
rnloop:
    ld a,(hl)
    cp '"'
    jr z,rndone
    or a
    jr z,rndone
    ld (de),a
    inc de
    inc hl
    djnz rnloop
rndone:
    ret

; ---------------------------------------------------------------------------
; screen output
; ---------------------------------------------------------------------------
cls:
    ld hl,$3000
    ld (hl),$20
    ld de,$3001
    ld bc,$03bf
    ldir
    ld hl,$3400
    ld (hl),$70
    ld de,$3401
    ld bc,$03bf
    ldir
    xor a
    ld (CURROW),a
    ld (CURCOL),a
    ld (BUFLEN),a
    ret

curaddr:                    ; HL = CURROW*40 + CURCOL + $3000
    ld a,(CURROW)
    ld l,a
    ld h,$00
    add hl,hl               ; 2r
    add hl,hl               ; 4r
    add hl,hl               ; 8r
    ld b,h
    ld c,l                  ; bc = 8r
    add hl,hl               ; 16r
    add hl,hl               ; 32r
    add hl,bc               ; 40r
    ld a,(CURCOL)
    ld e,a
    ld d,$00
    add hl,de
    ld de,$3000
    add hl,de
    ret

putc:                       ; A = char; clobbers AF/BC/DE/HL
    cp $0a
    jr z,pc_nl
    push af
    call curaddr
    pop af
    ld (hl),a               ; text
    ld a,$70
    ld de,$0400
    add hl,de
    ld (hl),a               ; colour
    ld a,(CURCOL)
    inc a
    cp $28
    jr c,pc_col
    ; wrap to next row
    xor a
    ld (CURCOL),a
    ld a,(CURROW)
    inc a
    cp $18
    jr nz,pc_row
    jr pc_scroll
pc_row:
    ld (CURROW),a
    ret
pc_col:
    ld (CURCOL),a
    ret
pc_nl:
    xor a
    ld (CURCOL),a
    ld a,(CURROW)
    inc a
    cp $18
    jr nz,pc_row2
    jr pc_scroll
pc_row2:
    ld (CURROW),a
    ret
pc_scroll:                   ; move rows 1-23 up, clear row 23
    ld hl,$3028              ; row 1 col 0 [C 2026-11-30] was $3010
                               ; (col 16), which shifted the screen
                               ; left 16 bytes per scroll; colour copy
                               ; below had the matching $3410 bug
    ld de,$3000
    ld bc,$0398
    ldir
    ld hl,$3428
    ld de,$3400
    ld bc,$0398
    ldir
    ld hl,$3398              ; row 23 text base
    ld (hl),$20
    ld de,$3399
    ld bc,$0027
    ldir
    ld hl,$3798              ; row 23 colour base
    ld (hl),$70
    ld de,$3799
    ld bc,$0027
    ldir
    ld a,$17
    ld (CURROW),a
    xor a
    ld (CURCOL),a
    ret

newline:
    ld a,$0a
    jp putc

prompt:
    xor a
    ld (BUFLEN),a
    ld hl,pstr
    call prstr
    ret

prstr:                      ; NUL-terminated string at (HL)
    ld a,(hl)
    or a
    ret z
    push hl                 ; putc clobbers HL [C]
    call putc
    pop hl
    inc hl
    jr prstr

prhexa:                     ; HL = value -> 4 hex digits (putc clobbers HL)
    push hl
    ld a,h
    call prhexb
    pop hl
    push hl
    ld a,l
    call prhexb
    pop hl
    ret
prhexb:                     ; A -> 2 hex digits
    push af
    rrca
    rrca
    rrca
    rrca
    call nibout
    pop af
nibout:
    and $0f
    add a,'0'
    cp '9'+1
    jr c,nb1
    add a,$07
nb1:
    jp putc

memdump:                    ; HL = start: 4 rows x 8 bytes
    ld b,$04
md_row:
    push bc                 ; row counter [C]: putc clobbers BC
    push hl                 ; row base
    call prhexa
    ld a,$20
    call putc
    pop hl
    push hl
    ld b,$08
md_byte:
    ld a,(hl)
    push hl
    push bc
    call prhexb
    pop bc
    pop hl
    inc hl
    push hl
    push bc
    ld a,$20
    call putc
    pop bc
    pop hl
    djnz md_byte            ; B counts the row's 8 bytes
    call newline
    pop hl                  ; row base
    ld de,$08
    add hl,de
    pop bc                  ; row counter
    djnz md_row
    ret

; ---------------------------------------------------------------------------
; keyboard scan (one pass per call; A = ASCII or 0)
; ---------------------------------------------------------------------------
getkey:
    ; shift flag from internal column 0 (mask $7F), row bit 4
    ld b,$7f
    ld c,$ff
    in a,(c)
    cpl
    and $3f
    bit 4,a
    jr z,gk_ns
    ld a,$01
    jr gk_ss
gk_ns:
    xor a
gk_ss:
    ld (SHIFTF),a
    ; main matrix scan
    xor a
    ld (KIDX),a
gk_col:
    ld a,(KIDX)
    ld d,$00
    ld e,a
    ld hl,COLMASKS
    add hl,de
    ld b,(hl)
    ld c,$ff
    in a,(c)
    cpl
    and $3f
    jr z,gk_next
    ; a key is down in this column: find its row
    ld c,a
    ld e,$00
gk_row:
    ld a,c
    rra
    ld c,a
    jr c,gk_hit
    inc e
    jr gk_row
gk_hit:
    ; index = KIDX*6 + row
    ld a,(KIDX)
    add a,a                  ; 2c
    ld d,a
    add a,a                  ; 4c
    add a,d                  ; 6c
    add a,e                  ; + row
    cp $04                   ; SHIFT / CTRL matrix positions are not
    jr z,gk_skip             ; characters: keep scanning later columns [C]
    cp $05
    jr z,gk_skip
    ld e,a
    ld a,(KLAST)
    cp e
    jr nz,gk_new
    ; same key as last scan: debounce
    ld a,(KCNT)
    cp $ff
    jr z,gk_ret0             ; already emitted
    inc a
    jr z,gk_zero             ; wrapped: treat as emitted [C]
    ld (KCNT),a
    cp $05
    jr c,gk_ret0
    ; stable for 5 scans: emit
gk_emit:
    ld a,$ff
    ld (KCNT),a
    ld a,(KLAST)
    ld d,$00
    ld e,a
    ld hl,NAT
    ld a,(SHIFTF)
    or a
    jr z,gk_t1
    ld hl,SHF
gk_t1:
    add hl,de
    ld a,(hl)
    cp $ff                   ; SHIFT sentinel
    jr z,gk_ret0
    cp $fe                   ; CTRL sentinel
    jr z,gk_ret0
    ret
gk_zero:
    ld a,$ff
    ld (KCNT),a
gk_ret0:
    xor a
    ret
gk_new:
    ld a,e
    ld (KLAST),a
    xor a
    ld (KCNT),a
    jr gk_ret0
gk_skip:
gk_next:
    ld a,(KIDX)
    inc a
    cp $08
    jr z,gk_empty
    ld (KIDX),a
    jp gk_col                ; JP: the scan body grew past JR range [C]
gk_empty:
    ld a,$ff
    ld (KLAST),a
    xor a
    ret

; ---------------------------------------------------------------------------
; tape writer
; ---------------------------------------------------------------------------
whalf:                      ; D = half-cycle loop count
    ld b,d
whd:
    djnz whd
    ret

wbit:                       ; A = 0 or 1: four half-cycles 0,1,0,1
    push bc                 ; whalf uses B as its delay counter [C 2026-11-29]
    push af
    ld d,$a0                ; 160 counts ~ 2080 T: 0-bit half
    or a
    jr z,wb1
    ld d,$50                ; 80 counts ~ 1040 T: 1-bit half
wb1:
    xor a
    out ($fc),a
    call whalf
    ld a,$01
    out ($fc),a
    call whalf
    xor a
    out ($fc),a
    call whalf
    ld a,$01
    out ($fc),a
    call whalf
    pop af
    pop bc                   ; restore caller's counter [C 2026-11-29]
    ret

wbyte:                      ; A = byte: start 0, 8 bits MSB first, 2 stop 1s
    push bc                 ; callers count in B/BC: preserve it [C]
    push af
    xor a
    call wbit
    pop af
    ld b,$08
wby1:
    rlca
    push af
    and $01
    call wbit
    pop af
    djnz wby1
    ld a,$01
    call wbit
    call wbit
    pop bc
    ret

wr_sync:                    ; 12 x $FF then $00
    ld b,$0c
wrs1:
    ld a,$ff
    call wbyte
    djnz wrs1
    xor a
    call wbyte
    ret

; ---------------------------------------------------------------------------
; tape reader
; ---------------------------------------------------------------------------
readbit:                    ; consume one 4-half-bit cell -> A = 0 or 1
rb_a:                       ; wait for level 0 (first half)
    in a,($fc)
    or a
    jr nz,rb_a
rb_b:                       ; wait for level 1 (second half)
    in a,($fc)
    or a
    jr z,rb_b
rb_c:                       ; wait for level 0 (third half)
    in a,($fc)
    or a
    jr nz,rb_c
    ld b,$00                ; count the fourth (low) half's duration
rb_d:
    in a,($fc)
    or a
    jr nz,rb_done
    inc b
    jr rb_d
rb_done:
    ld a,b
    cp $22                  ; short half = 1-bit (34 decimal)
    sbc a,a                 ; A = $ff if short, $00 if long
    and $01
    ret

rbyte:                      ; one framed byte -> A (and E)
    push bc                 ; callers count in B/BC: preserve it [C]
    call readbit            ; start bit (0)
    ld e,$00
    ld b,$08
rb_bits:
    push bc                 ; readbit uses B as pulse counter [C]
    call readbit            ; A = bit
    pop bc
    sla e
    or e
    ld e,a
    djnz rb_bits
    push bc
    call readbit            ; stop 1
    pop bc
    push bc
    call readbit            ; stop 1
    pop bc
    ld a,e
    pop bc
    ret

hunt_sync:                  ; 6 consecutive $FF then the whole FF run + $00
    ld b,$06
hs_loop:
    call rbyte
    cp $ff
    jr nz,hs_reset
    djnz hs_loop
hs_tail:                    ; writer emits 12 FF: consume the remaining run
    call rbyte
    cp $ff
    jr z,hs_tail
    ret                     ; the $00 terminator is consumed here [C]
hs_reset:
    ld b,$06
    jr hs_loop

; ---------------------------------------------------------------------------
; data tables
; ---------------------------------------------------------------------------
COLMASKS:
    db $7f,$bf,$df,$ef,$f7,$fb,$fd,$fe

; natural key table, index = col*6+row (sentinels: $ff SHIFT, $fe CTRL)
NAT:
    db '2','w','1','q',$ff,$fe          ; col 0
    db '3','e','s','z',' ','a'          ; col 1
    db '5','t','4','r','d','x'          ; col 2
    db '6','y','g','v','c','f'          ; col 3
    db '8','i','7','u','h','b'          ; col 4
    db '9','o','k','m','n','j'          ; col 5
    db '-','/','0','p','l',','          ; col 6
    db '=',$08,':',$0d,';','.'          ; col 7

; shift key table, same layout
SHF:
    db '"','W','!','Q',$ff,$fe          ; col 0
    db '#','E','S','Z',' ','A'          ; col 1
    db '%','T','$','R','D','X'          ; col 2
    db '&','Y','G','V','C','F'          ; col 3
    db '(','I',$27,'U','H','B'          ; col 4
    db ')','O','K','M','N','J'          ; col 5
    db '_','^','?','P','L','<'          ; col 6
    db '+',$5c,'*',$0d,'@','>'          ; col 7 (backslash as $5c)

; ---------------------------------------------------------------------------
; strings
; ---------------------------------------------------------------------------
banner1:
    db "AQUARIUS SYNTH ROM 1.0",$0a,$00
banner2:
    db "CLEAN-ROOM REPLACEMENT ROM",$0a,$00
banner3:
    db "TYPE HELP FOR COMMANDS",$0a,$00
vermsg:
    db "SYNTH ROM 1.0 2026-11-29",$0a,$00
helpmsg:
    db "CLS VER HELP PEEK POKE",$0a,"MEM CALL SAVE LOAD",$0a
    db "BLOAD addr len",$0a,"CALL addr [sp]",$0a,$00
errmsg:
    db "?SYNTAX",$0a,$00
pstr:
    db "> ",$00
loadmsg:
    db "LOADING...",$0a,$00
foundmsg:
    db "FOUND: ",$00
savedmsg:
    db "SAVED.",$0a,$00

; ===========================================================================
; Stage 10B-2 additions [S 2026-11-30].  All new code is appended at the
; image tail: the language-bank contract pins PUTC $0286 / PRSTR $0311 /
; NEWLINE $0301 by address, so no earlier byte may move.  doline reaches
; doli2 through its tail jp.
; ===========================================================================

; second-stage command dispatch (letters after 'L')
doli2:
    ld a,(LINEBUF)
    call upr
    cp 'B'
    jp z,do_bload
    jp badcmd

; BLOAD addr len -- load a raw machine-code block from the tape to addr.
; Reads the Add On Electronics code-tape framing pinned in 10B-1:
; [sync][6-byte name][NO second sync][raw data].  The name is read but
; NOT compared: the two-tape code blocks are all named "######", and
; any 6-byte name is accepted.  The five $00 bytes that follow the name
; are part of the data stream and land at addr, exactly as the real
; ROM's CLOAD* fill writes them (verified 10B-1: the fill starts at
; array-base+7 and the entry at base+7 runs five NOPs into the code).
; Termination is by the given length, not the 10-zero rule.
do_bload:
    inc hl
    call rdhex4             ; HL = target address, DE = parse cursor
    push hl
    ex de,hl                ; HL = parse cursor again
    call rdhex4             ; HL = byte length
    push hl
    ld hl,loadmsg
    call prstr              ; prstr clobbers HL/BC: target+length are on the stack [C]
    call hunt_sync
    ld b,$06
dbl_name:
    push bc
    call rbyte
    pop bc
    djnz dbl_name
    pop bc                  ; BC = length
    pop hl                  ; HL = target
dbl_data:
    push bc
    push hl
    call rbyte
    ld e,a                  ; stash the loaded byte: the pop pair must not lose it [C]
    pop hl
    pop bc
    ld a,e
    ld (hl),a
    inc hl
    dec bc
    ld a,b
    or c
    jr nz,dbl_data
    ld hl,foundmsg
    call prstr
    call newline
    ret

; CALL addr [sp] -- jump to addr; with the optional second argument the
; stack pointer is set first.  Large ML programs (e.g. tape-loaded
; games) keep their code well above $3FE0 and need SP above it; the
; monitor's own SP is unusable for them.
dc_call2:
    inc hl
    call rdhex4             ; HL = target address, DE = parse cursor
    push hl                 ; target: rdhex4 destroys BC (ld b,$04) [C]
    ; second argument only if the cursor is still inside the typed line
    ; (BUFLEN guard: stale bytes from a previous longer command are
    ; never parsed [C])
    ld a,(BUFLEN)
    ld c,a
    ld b,$00
    ld hl,LINEBUF
    add hl,bc               ; HL = end of the typed line (exclusive)
    dec hl                  ; end-1: cursor >= end means no argument
    or a
    sbc hl,de               ; carry: end-1 < cursor -> nothing typed there
    jr c,dcc_go
    ex de,hl                ; HL = parse cursor
    call rdhex4             ; HL = stack pointer value, DE clobbered
    pop de                  ; DE = target (off the old stack, balanced)
    ld sp,hl                ; SP = value: the callee does not return here
    ex de,hl                ; HL = target
    jp (hl)
dcc_go:
    pop hl
    jp (hl)                 ; the callee's RET returns into the monitor

; rst_sp -- boot stack selection.  Raise the stack above any tape-loaded
; program when a 16K+ RAM pack is present: the Add On Electronics code
; tapes fill $396B-$4DDB, which covers $3FE0, so BLOAD into that range
; would clobber the monitor stack (verified 2026-11-30).  An undecoded
; expansion window ignores writes and reads $FF, so a write/read probe
; at $6000 detects the pack.  [S 2026-11-30, Stage 10B-2]
rst_sp:
    ld sp,$3fe0             ; stack at top of the base 4K, grows down
    ld a,$aa
    ld ($6000),a
    ld a,($6000)
    cp $aa
    ret nz
    ld sp,$7fe0             ; top of the 16K pack window ($4000-$7FFF)
    ret

; GETKEY -- contract entry for the language bank (Stage 10C): one
; keyboard scan, A = key char or 0.  The bank builds line input on
; top of this poll.  [S 2026-11-30, Stage 10C-1]
b_getkey:
    call getkey
    ret
