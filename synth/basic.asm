; ---------------------------------------------------------------------------
; SYNTH BASIC -- the language bank of the 16 KB synthetic product.
; [S 2026-11-30, Stage 10C-1]
;
; Stage 10C-1 scope: an interactive expression evaluator with PRINT,
; LET and BYE.  Statements are typed as plain ASCII after
;   CALL A000
; from the Stage 9 monitor; the bank prints its banner and prompts
; "]" until BYE returns to the monitor prompt.
;
; Grammar (all arithmetic 16-bit signed integers, literals 0..32767;
; / truncates toward zero; * wraps mod 2^16 -- float support is the
; 10C-3 concern, see docs/aquarius/stage-10.md):
;   line     := PRINT items | [LET] var '=' expr | BYE
;   items    := item [(';'|',') item]* [separator]      '' ends line
;   item     := '"' (non-quote) * '"' | expr
;   expr     := term (('+'|'-') term)*
;   term     := factor (('*'|'/') factor)*
;   factor   := number | var | '(' expr ')' | ('+'|'-') factor
;   var      := 'A'..'Z'   (26 integer variables, 2 bytes each)
;
; Monitor interface (inter-bank contract; PUTC/PRSTR/NEWLINE are pinned
; by address and verified by the build, GETKEY added 2026-11-30; the
; EQUs below are injected by synth/build.py from the monitor's own
; label table, so they cannot drift):
;   PUTC    prints A (clobbers AF, BC, DE, HL)
;   PRSTR   prints the NUL-terminated string at (HL)
;   NEWLINE prints CR/LF
;   GETKEY  one keyboard scan, A = key char or 0
;
; Workspace in base 4K RAM (documented map, nothing above $3A8F):
;   CURPTR  $3A00  w  parse cursor (into LBUF)
;   WRPTR   $3A02  w  line-input write pointer
;   ERRSP   $3A04  w  exec_line's stack anchor (error unwind)
;   RETSP   $3A06  w  basic entry stack anchor (BYE)
;   VARID   $3A08  b  assignment target (letter index * 2)
;   TMPCUR  $3A0A  w  keyword-match cursor save
;   VARS    $3A10    26 * 2 bytes integer variables A..Z
;   LBUF    $3A50    64-byte line buffer (NUL-terminated)
; ---------------------------------------------------------------------------

CURPTR  EQU $3A00
WRPTR   EQU $3A02
ERRSP   EQU $3A04
RETSP   EQU $3A06
VARID   EQU $3A08
TMPCUR  EQU $3A0A
VARS    EQU $3A10
LBUF    EQU $3A50
; PUTC / PRSTR / NEWLINE / GETKEY EQUs are injected above this line by
; synth/build.py (see the contract check there).

    org $a000

basic:
    ld (RETSP),sp
    ld hl,b_banner
    call PRSTR
b_loop:
    ld hl,b_prompt
    call PRSTR
    call rdline
    call exec_line
    jr b_loop

; ---------------------------------------------------------------------------
; line input: echo, backspace, CR; letters uppercased; NUL-terminates
; ---------------------------------------------------------------------------
rdline:
    ld hl,LBUF
    ld (WRPTR),hl
rl_poll:
    call GETKEY
    or a
    jr z,rl_poll
    cp $0d
    jr z,rl_done
    cp $08
    jr z,rl_bs
    cp $20
    jr c,rl_poll
    cp $7f
    jr nc,rl_poll
    cp 'a'                   ; uppercase letters only
    jr c,rl_store
    cp 'z'+1
    jr nc,rl_store
    and $df
rl_store:
    ld hl,(WRPTR)
    ld (hl),a
    inc hl
    ld (WRPTR),hl
    call PUTC
    jr rl_poll
rl_bs:
    ld hl,(WRPTR)
    ld de,LBUF
    or a
    sbc hl,de
    jr z,rl_poll
    ld hl,(WRPTR)
    dec hl
    ld (WRPTR),hl
    ld a,$08
    call PUTC
    ld a,$20
    call PUTC
    ld a,$08
    call PUTC
    jr rl_poll
rl_done:
    ld hl,(WRPTR)
    ld (hl),$00
    call NEWLINE
    ret

; ---------------------------------------------------------------------------
; statement dispatch
; ---------------------------------------------------------------------------
exec_line:
    ld hl,LBUF
    ld (CURPTR),hl
    ld (ERRSP),sp
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    ret z                    ; empty line
    cp 'P'
    jp z,x_print
    cp 'B'
    jp z,x_bye
    cp 'L'
    jp z,x_let
    jp x_assign

x_print:
    call savecur
    ld a,'P'
    call chkch
    jp nz,x_print_as
    ld a,'R'
    call chkch
    jr nz,x_print_as
    ld a,'I'
    call chkch
    jr nz,x_print_as
    ld a,'N'
    call chkch
    jr nz,x_print_as
    ld a,'T'
    call chkch
    jr nz,x_print_as
    jp do_print
x_print_as:
    call restcur
    jp x_assign

x_bye:
    call savecur
    ld a,'B'
    call chkch
    jp nz,x_bye_as
    ld a,'Y'
    call chkch
    jr nz,x_bye_as
    ld a,'E'
    call chkch
    jr nz,x_bye_as
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jr z,x_bye_ok
    call restcur
    jp x_assign
x_bye_ok:
    ld hl,b_byemsg
    call PRSTR
    ld sp,(RETSP)
    ret                     ; returns through the monitor's CALL chain
x_bye_as:
    call restcur
    jp x_assign

x_let:
    call savecur
    ld a,'L'
    call chkch
    jp nz,x_let_as
    ld a,'E'
    call chkch
    jr nz,x_let_as
    ld a,'T'
    call chkch
    jr nz,x_let_as
    jp x_assign
x_let_as:
    call restcur
    jp x_assign

; assign := var '=' expr ; result stored, no trailing junk allowed
x_assign:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp 'A'
    jp c,b_err
    cp 'Z'+1
    jp nc,b_err
    sub 'A'
    add a,a
    ld (VARID),a
    inc hl
    ld (CURPTR),hl
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp '='
    jp nz,b_err
    inc hl
    ld (CURPTR),hl
    call eval_expr
    push hl                 ; the value; the store below rebuilds HL
    ld a,(VARID)
    ld e,a
    ld d,$00
    ld hl,VARS
    add hl,de
    pop de                  ; DE = value, HL = target
    ld a,e
    ld (hl),a
    inc hl
    ld a,d
    ld (hl),a
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jp nz,b_err
    ret

; PRINT items: quoted strings print verbatim, expressions print as
; signed decimal; ';' or ',' separates, a trailing separator keeps
; the cursor on the line (no newline)
do_print:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jr z,pr_newline
    cp '"'
    jr z,pr_str
    call eval_expr
    call prnum
    jr pr_sep
pr_str:
    inc hl
    ld (CURPTR),hl
pr_s1:
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jp z,b_err             ; unterminated string
    cp '"'
    jr z,pr_s2
    push hl
    call PUTC
    pop hl
    inc hl
    ld (CURPTR),hl
    jr pr_s1
pr_s2:
    inc hl
    ld (CURPTR),hl
pr_sep:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jr z,pr_newline
    cp ';'
    jr z,pr_next
    cp ','
    jr z,pr_next
    jp b_err
pr_next:
    inc hl
    ld (CURPTR),hl
    jp do_print
pr_newline:
    call NEWLINE
    ret

; ---------------------------------------------------------------------------
; expression evaluator: recursive descent, values in HL (16-bit
; signed), the parse cursor in RAM, partial results on the machine
; stack
; ---------------------------------------------------------------------------
eval_expr:
    call eval_term
e1_loop:
    push hl
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp '+'
    jr z,e1_add
    cp '-'
    jr z,e1_sub
    pop hl
    ret
e1_add:
    inc hl
    ld (CURPTR),hl
    call eval_term
    ex (sp),hl             ; HL = acc, (sp) = term
    pop de
    add hl,de
    jr e1_loop
e1_sub:
    inc hl
    ld (CURPTR),hl
    call eval_term
    ex (sp),hl
    pop de
    or a
    sbc hl,de
    jr e1_loop

eval_term:
    call eval_factor
t_loop:
    push hl
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp '*'
    jr z,t_mul
    cp '/'
    jr z,t_div
    pop hl
    ret
t_mul:
    inc hl
    ld (CURPTR),hl
    call eval_factor
    ex (sp),hl
    pop de
    call smul
    jr t_loop
t_div:
    inc hl
    ld (CURPTR),hl
    call eval_factor
    ex (sp),hl
    pop de
    call sdiv
    jr t_loop

eval_factor:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp '('
    jr z,f_paren
    cp '+'
    jr z,f_plus
    cp '-'
    jr z,f_neg
    cp '0'
    jr c,f_var
    cp '9'+1
    jr c,f_num
f_var:
    cp 'A'
    jp c,b_err
    cp 'Z'+1
    jp nc,b_err
    sub 'A'
    add a,a
    ld e,a
    ld d,$00               ; DE = VARS offset
    ld hl,(CURPTR)
    inc hl
    ld (CURPTR),hl
    ld hl,VARS
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ret
f_plus:
    inc hl
    ld (CURPTR),hl
    jr eval_factor
f_neg:
    inc hl
    ld (CURPTR),hl
    call eval_factor
    call neghl
    ret
f_paren:
    inc hl
    ld (CURPTR),hl
    call eval_expr
    push hl                 ; the value; the ')' check reloads HL
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp ')'
    jp nz,b_err
    inc hl
    ld (CURPTR),hl
    pop hl
    ret

f_num:                      ; literal 0..32767, else ?SYNTAX
    ld de,$0000            ; DE = accumulator
f_n1:
    ld hl,(CURPTR)
    ld a,(hl)
    sub '0'
    jr c,f_nend
    cp $0a
    jr nc,f_nend
    ld c,a
    ld b,$00               ; BC = digit
    ex de,hl               ; HL = accumulator
    add hl,hl              ; x2
    jr c,f_over
    ld d,h
    ld e,l                 ; DE = 2*accumulator
    add hl,hl              ; x4
    jr c,f_over
    add hl,hl              ; x8
    jr c,f_over
    add hl,de              ; x10 = x8 + x2
    jr c,f_over
    add hl,bc              ; +digit
    jr c,f_over
    bit 7,h
    jr nz,f_over           ; literal must fit a positive signed 16-bit
    ex de,hl               ; DE = new accumulator
    ld hl,(CURPTR)
    inc hl
    ld (CURPTR),hl
    jr f_n1
f_nend:
    ex de,hl               ; HL = value
    ret
f_over:
    jp b_err

; ---------------------------------------------------------------------------
; arithmetic: signed 16-bit mul/div on top of unsigned primitives
; ---------------------------------------------------------------------------
smul:                       ; HL *= DE (mod 2^16, wrap documented)
    ld a,h
    xor d
    push af                ; result sign
    bit 7,h
    jr z,sm1
    call neghl
sm1:
    bit 7,d
    jr z,sm2
    ld a,e
    cpl
    ld e,a
    ld a,d
    cpl
    ld d,a
    inc de
sm2:
    call umul
    pop af
    bit 7,a
    ret z
    call neghl
    ret

sdiv:                       ; HL /= DE, truncate toward zero; rem lost
    ld a,h
    xor d
    push af                ; quotient sign
    bit 7,h
    jr z,sd1
    call neghl
sd1:
    bit 7,d
    jr z,sd2
    ld a,e
    cpl
    ld e,a
    ld a,d
    cpl
    ld d,a
    inc de
sd2:
    ld a,d
    or e
    jp z,b_err             ; division by zero
    call udiv16
    pop af
    bit 7,a
    ret z
    call neghl
    ret

umul:                       ; HL = HL * DE mod 2^16; clobbers AF,BC
    ld b,h
    ld c,l                 ; BC = multiplier
    ld hl,$0000
    ld a,$10
um1:
    srl b
    rr c                   ; multiplier bit -> carry
    jr nc,um2
    add hl,de
um2:
    sla e
    rl d                   ; DE = addend << 1 (mod 2^16, correct for
    dec a                  ; the low product word)
    jr nz,um1
    ret

udiv16:                     ; HL / DE -> HL = quotient, BC = remainder
    ld bc,$0000
    ld a,$10
ud1:
    push af                ; compare clobbers A, counter saved
    add hl,hl               ; dividend bit -> carry
    rl c
    rl b                   ; into the partial remainder
    ld a,b
    cp d
    jr c,ud3
    jr nz,ud2
    ld a,c
    cp e
    jr c,ud3
ud2:
    ld a,c                 ; BC >= DE: subtract, set quotient bit
    sub e
    ld c,a
    ld a,b
    sbc a,d
    ld b,a
    set 0,l
ud3:
    pop af
    dec a
    jr nz,ud1
    ret

; ---------------------------------------------------------------------------
; number printing: signed decimal via repeated divide by ten
; ---------------------------------------------------------------------------
prnum:                       ; print HL as signed decimal
    bit 7,h
    jr z,pn1
    push hl
    ld a,'-'
    call PUTC
    pop hl
    call neghl               ; 0x8000 stays 0x8000 after negate, so
pn1:                         ; -32768 prints its low bits naturally
    ld b,$00
pn2:
    push bc
    ld de,$000a
    call udiv16              ; HL = quotient, BC = digit
    ld a,c
    add a,'0'
    pop bc
    push af                  ; stack the digit character
    inc b
    ld a,h
    or l
    jr nz,pn2
pn3:
    pop af
    push bc
    call PUTC
    pop bc
    djnz pn3
    ret

neghl:
    ld a,l
    cpl
    ld l,a
    ld a,h
    cpl
    ld h,a
    inc hl
    ret

; ---------------------------------------------------------------------------
; cursor helpers and error exit
; ---------------------------------------------------------------------------
skipsp:
    ld hl,(CURPTR)
sk1:
    ld a,(hl)
    cp ' '
    jr nz,sk2
    inc hl
    jr sk1
sk2:
    ld (CURPTR),hl
    ret

savecur:
    ld hl,(CURPTR)
    ld (TMPCUR),hl
    ret
restcur:
    ld hl,(TMPCUR)
    ld (CURPTR),hl
    ret

chkch:                       ; A = expected char; Z and advance on match
    ld hl,(CURPTR)
    cp (hl)
    ret nz
    inc hl
    ld (CURPTR),hl
    ret

b_err:                       ; reached by call/jp/jr alike; SP unwinds
    ld hl,b_errmsg
    call PRSTR
    call NEWLINE
    ld sp,(ERRSP)
    ret                     ; back into b_loop

; ---------------------------------------------------------------------------
; strings
; ---------------------------------------------------------------------------
b_banner:
    db "SYNTH BASIC 0.1"
    db $0d,$0a,$00
b_prompt:
    db "] ",$00
b_byemsg:
    db "BYE"
    db $0d,$0a,$00
b_errmsg:
    db "?SYNTAX",$0d,$0a,$00
