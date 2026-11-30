; ---------------------------------------------------------------------------
; SYNTH BASIC -- the language bank of the 16 KB synthetic product.
; [S 2026-11-30, Stage 10C-2]
;
; Stage 10C-1: interactive expression evaluator with PRINT, LET, BYE.
; Stage 10C-2: program store, line editor (store/replace/delete), LIST,
; NEW, RUN, GOTO, IF/THEN, FOR/NEXT with a control stack, ':' statement
; chaining.  Statements are typed as plain ASCII after
;   CALL A000
; from the Stage 9 monitor; the bank prints its banner and prompts
; "]" until BYE returns to the monitor prompt.
;
; Grammar (all arithmetic 16-bit signed integers, literals 0..32767;
; / truncates toward zero; * wraps mod 2^16 -- float support is the
; 10C-3 concern, see docs/aquarius/stage-10.md):
;   line     := [number] statement (':' statement)*
;   statement:= PRINT items | [LET] var '=' expr | BYE | NEW | LIST
;             | RUN | GOTO number | IF rel THEN (number|statements)
;             | FOR var '=' expr TO expr [STEP expr] | NEXT [var]
;   items    := item [(';'|',') item]* [separator]
;   item     := '"' (non-quote)* '"' | expr
;   expr     := term (('+'|'-') term)*
;   term     := factor (('*'|'/') factor)*
;   factor   := number | var | '(' expr ')' | ('+'|'-') factor
;   rel      := expr [relop expr]      relops: < > <= >= <> =
;   var      := 'A'..'Z'   (26 integer variables, 2 bytes each)
;
; A leading line number stores the line (a bare number deletes it);
; lines without a number run immediately.  A direct GOTO (and IF ...
; THEN number typed directly) runs from the target line to the end of
; the program.  Inside RUN, GOTO sets a pending target that the run
; loop resolves.  Errors unwind to the prompt with the program kept.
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
; Workspace in base 4K RAM (documented map):
;   CURPTR  $3A00  w  parse cursor (into LBUF or a program record body)
;   WRPTR   $3A02  w  line-input write pointer (scratch in store_line)
;   ERRSP   $3A04  w  exec_line's stack anchor (error unwind)
;   RETSP   $3A06  w  basic entry stack anchor (BYE)
;   VARID   $3A08  b  assignment target (letter index * 2)
;   TMPCUR  $3A0A  w  keyword-match cursor save (NEED in store_line)
;   VARS    $3A10    26 * 2 bytes integer variables A..Z
;   LBUF    $3A50    64-byte line buffer (NUL-terminated)
;   CSPTR   $3A44  w  control stack pointer (init CSBASE)
;   PTOP    $3A46  w  program end (first free byte after the records)
;   LIMTMP  $3A48  w  FOR limit scratch
;   STEPTMP $3A4A  w  FOR step scratch
;   TMPFR   $3A4C  w  find/store scratch (line number)
;   CURLINE $3A0C  w  current record (0 = direct mode)
;   GTARG   $3A0E  w  pending GOTO target (0 = none)
;
; Program store: MS-shaped records, physically sorted by line number
;   record := [link w][line# w][ASCII body][$00]
; at PROG; links are absolute next-record addresses, $0000 on the last
; record; PTOP tracks the end.  FOR frames are 16 bytes on the control
; stack CSBASE (7 deep):
;   frame  := [varid b][pad b][line w][cursor w][limit w][step w]
; ---------------------------------------------------------------------------

CURPTR  EQU $3A00
WRPTR   EQU $3A02
ERRSP   EQU $3A04
RETSP   EQU $3A06
VARID   EQU $3A08
TMPCUR  EQU $3A0A
CURLINE EQU $3A0C
GTARG   EQU $3A0E
VARS    EQU $3A10
CSPTR   EQU $3A44
PTOP    EQU $3A46
LIMTMP  EQU $3A48
STEPTMP EQU $3A4A
TMPFR   EQU $3A4C
LBUF    EQU $3A50
CSBASE  EQU $3A90
CSLIMIT EQU $3B00
PROG    EQU $3B00
PROGEND EQU $3FE0
FRAMESZ EQU $10
; PUTC / PRSTR / NEWLINE / GETKEY EQUs are injected above this line by
; synth/build.py (see the contract check there).

    org $a000

basic:
    ld (RETSP),sp
    ld hl,b_banner
    call PRSTR
    ld hl,PROG
    ld (PTOP),hl
    ld hl,CSBASE
    ld (CSPTR),hl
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
; line execution: leading digits store a program line, anything else
; runs immediately; a direct GOTO continues from its target
; ---------------------------------------------------------------------------
exec_line:
    ld hl,LBUF
    ld (CURPTR),hl
    ld (ERRSP),sp
    ld hl,$0000
    ld (GTARG),hl
    ld (CURLINE),hl
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    ret z                    ; empty line
    cp '0'
    jp c,el_stmt
    cp '9'+1
    jp c,store_line          ; leading digits: program line entry
el_stmt:
    call exec_stmt
    ld hl,(GTARG)
    ld a,h
    or l
    ret z                    ; no pending GOTO: back to the prompt
    call find_line
    jp c,b_err               ; missing target
    ld (CURLINE),hl
    ld hl,$0000
    ld (GTARG),hl
    jp run_loop              ; direct GOTO: run from target to the end

; ---------------------------------------------------------------------------
; the run loop: executes record bodies from CURLINE, resolves pending
; GOTOs; processes each record, THEN follows its link
; ---------------------------------------------------------------------------
run_loop:
    ld hl,(CURLINE)
    ld a,h
    or l
    ret z                    ; not running
    ld hl,(CURLINE)
    ld de,$0004
    add hl,de
    ld (CURPTR),hl          ; body
    call exec_stmt
    ld hl,(GTARG)
    ld a,h
    or l
    jp nz,rl_goto
    ; advance: follow the link of the (possibly FOR-restarted) CURLINE
    ld hl,(CURLINE)
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    ld a,h
    or l
    jr z,rl_end             ; that was the last record
    ld (CURLINE),hl
    jp run_loop
rl_goto:
    call find_line
    jp c,b_err              ; missing target
    ld (CURLINE),hl
    ld hl,$0000
    ld (GTARG),hl
    jp run_loop
rl_end:
    ld hl,$0000
    ld (CURLINE),hl
    ret

; ---------------------------------------------------------------------------
; statement dispatch (':' chains statements)
; ---------------------------------------------------------------------------
exec_stmt:
es_top:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    ret z                    ; line exhausted
    cp ':'
    jr z,es_colon
    cp 'P'
    jp z,x_print
    cp 'B'
    jp z,x_bye
    cp 'L'
    jp z,x_letlist
    cp 'N'
    jp z,x_newnext
    cp 'R'
    jp z,x_run
    cp 'G'
    jp z,x_goto
    cp 'I'
    jp z,x_if
    cp 'F'
    jp z,x_for
    jp x_assign
es_colon:
    inc hl
    ld (CURPTR),hl
    jp es_top
es_next:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    ret z                    ; line done
    cp ':'
    jp nz,b_err              ; trailing junk
    inc hl
    ld (CURPTR),hl
    jp es_top

; ---------------------------------------------------------------------------
; keyword matchers: mismatch falls back to assignment (restcur first)
; ---------------------------------------------------------------------------
x_print:
    call savecur
    ld a,'P'
    call chkch
    jp nz,x_as
    ld a,'R'
    call chkch
    jp nz,x_as
    ld a,'I'
    call chkch
    jp nz,x_as
    ld a,'N'
    call chkch
    jp nz,x_as
    ld a,'T'
    call chkch
    jp nz,x_as
    jp do_print

x_bye:
    call savecur
    ld a,'B'
    call chkch
    jp nz,x_as
    ld a,'Y'
    call chkch
    jp nz,x_as
    ld a,'E'
    call chkch
    jp nz,x_as
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jp z,x_bye_ok
    call restcur
    jp x_assign
x_bye_ok:
    ld hl,b_byemsg
    call PRSTR
    ld sp,(RETSP)
    ret                     ; returns through the monitor's CALL chain

; L: LET / LIST
x_letlist:
    call savecur
    ld a,'L'
    call chkch
    jp nz,x_as
    ld a,'E'
    call chkch
    jp z,xll_let
    ld a,'I'
    call chkch
    jp nz,x_as
    ld a,'S'
    call chkch
    jp nz,x_as
    ld a,'T'
    call chkch
    jp nz,x_as
    jp x_list_body
xll_let:
    ld a,'T'
    call chkch
    jp nz,x_as
    jp x_assign

; N: NEW / NEXT
x_newnext:
    call savecur
    ld a,'N'
    call chkch
    jp nz,x_as
    ld a,'E'
    call chkch
    jp nz,x_as
    ld a,'W'
    call chkch
    jp z,xnn_new
    ld a,'X'
    call chkch
    jp nz,x_as
    ld a,'T'
    call chkch
    jp nz,x_as
    jp x_next_body
xnn_new:
    jp x_new_body

; R: RUN
x_run:
    call savecur
    ld a,'R'
    call chkch
    jp nz,x_as
    ld a,'U'
    call chkch
    jp nz,x_as
    ld a,'N'
    call chkch
    jp nz,x_as
    jp x_run_body

; G: GOTO
x_goto:
    call savecur
    ld a,'G'
    call chkch
    jp nz,x_as
    ld a,'O'
    call chkch
    jp nz,x_as
    ld a,'T'
    call chkch
    jp nz,x_as
    ld a,'O'
    call chkch
    jp nz,x_as
    jp x_goto_body

; I: IF
x_if:
    call savecur
    ld a,'I'
    call chkch
    jp nz,x_as
    ld a,'F'
    call chkch
    jp nz,x_as
    jp x_if_body

; F: FOR
x_for:
    call savecur
    ld a,'F'
    call chkch
    jp nz,x_as
    ld a,'O'
    call chkch
    jp nz,x_as
    ld a,'R'
    call chkch
    jp nz,x_as
    jp x_for_body

x_as:
    call restcur
    jp x_assign

; ---------------------------------------------------------------------------
; statement bodies
; ---------------------------------------------------------------------------

; assign := var '=' expr; chains via es_next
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
    jp es_next

; PRINT items: quoted strings print verbatim, expressions print as
; signed decimal; ';' or ',' separates, ':' ends the statement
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
    cp ':'
    jr z,pr_newline
    jp b_err
pr_next:
    inc hl
    ld (CURPTR),hl
    jp do_print
pr_newline:
    call NEWLINE
    jp es_next

; LIST: print "line# body" for every record, then the line must end
x_list_body:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jp nz,b_err
    ld hl,PROG
    ld de,(PTOP)
    or a
    sbc hl,de
    ret z                   ; empty program
    ld hl,PROG
xl_loop:
    ld e,(hl)
    inc hl
    ld d,(hl)
    dec hl                  ; DE = link
    push de
    push hl
    inc hl
    inc hl
    ld a,(hl)
    ld e,a
    inc hl
    ld a,(hl)
    ld d,a
    ex de,hl                ; HL = line number
    call prnum
    ld a,' '
    call PUTC
    pop hl
    ld de,$0004
    add hl,de               ; body
    call PRSTR
    call NEWLINE
    pop hl                  ; the record's link
    ld a,h
    or l
    jr z,xl_done            ; that was the last record
    jp xl_loop
xl_done:
    ret

; NEW: clear program, variables, control stack
x_new_body:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jp nz,b_err
    ld hl,PROG
    ld (PTOP),hl
    ld hl,CSBASE
    ld (CSPTR),hl
    call clr_vars
    ret

; RUN: reset vars/frames, execute from the first record
x_run_body:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jp nz,b_err
    call clr_vars
    ld hl,CSBASE
    ld (CSPTR),hl
    ld hl,(PTOP)
    ld de,PROG
    or a
    sbc hl,de
    ret z                   ; empty program: nothing to run
    ld hl,PROG
    ld (CURLINE),hl
    jp run_loop

; GOTO number: sets the pending target; ends the line
x_goto_body:
    call skipsp
    call f_num
    ld a,h
    or l
    jp z,b_err               ; line 0 invalid
    ld (GTARG),hl
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jp nz,b_err              ; GOTO ends the line
    ret

; IF rel THEN (number | statements); false skips the rest of the line
x_if_body:
    call eval_rel
    ld a,h
    or l
    jr z,xi_false
    call skipsp
    ld a,'T'
    call chkch
    jp nz,b_err
    ld a,'H'
    call chkch
    jp nz,b_err
    ld a,'E'
    call chkch
    jp nz,b_err
    ld a,'N'
    call chkch
    jp nz,b_err
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp '0'
    jp c,xi_stmt
    cp '9'+1
    jp nc,xi_stmt
    jp x_goto_body           ; THEN <number> is a GOTO
xi_stmt:
    jp es_top                ; execute the rest of the line
xi_false:
    call skiptoeol
    ret

; FOR var = a TO b [STEP c]: build a frame, continue the line
x_for_body:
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
    push hl                 ; start value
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
    ld a,'T'
    call chkch
    jp nz,b_err
    ld a,'O'
    call chkch
    jp nz,b_err
    call eval_expr          ; limit
    ld (LIMTMP),hl
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp 'S'
    jr nz,xf_def
    ld a,'S'
    call chkch
    jp nz,b_err
    ld a,'T'
    call chkch
    jp nz,b_err
    ld a,'E'
    call chkch
    jp nz,b_err
    ld a,'P'
    call chkch
    jp nz,b_err
    call eval_expr          ; step
    ld (STEPTMP),hl
    jr xf_frame
xf_def:
    ld hl,$0001
    ld (STEPTMP),hl
xf_frame:
    ld hl,(CSPTR)
    ld de,FRAMESZ
    add hl,de
    ld de,CSLIMIT
    or a
    sbc hl,de
    jp nc,b_err             ; control stack full [TBD ?OM]
    ld hl,(CSPTR)
    ld a,(VARID)
    ld (hl),a
    inc hl
    inc hl                  ; pad byte
    ld de,(CURLINE)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(CURPTR)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(LIMTMP)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(STEPTMP)
    ld (hl),e
    inc hl
    ld (hl),d
    ld hl,(CSPTR)
    ld de,FRAMESZ
    add hl,de
    ld (CSPTR),hl
    jp es_next

; NEXT [var]: step the loop or pop the frame
x_next_body:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp 'A'
    jr c,xn_novar
    cp 'Z'+1
    jr nc,xn_novar
    sub 'A'
    add a,a
    ld (VARID),a
    inc hl
    ld (CURPTR),hl
xn_have:
    ld hl,(CSPTR)
    ld de,CSBASE
    or a
    sbc hl,de
    jp z,b_err              ; no frames at all
    ld hl,(CSPTR)
    ld de,FRAMESZ
    or a
    sbc hl,de               ; HL = top frame
    jr xn_scan
xn_novar:
    ld hl,(CSPTR)
    ld de,CSBASE
    or a
    sbc hl,de
    jp z,b_err              ; NEXT without FOR
    ld hl,(CSPTR)
    ld de,FRAMESZ
    or a
    sbc hl,de               ; HL = top frame
    ld a,(hl)
    ld (VARID),a            ; default: the innermost loop's var
xn_scan:
    ld a,(hl)
    ld e,a
    ld a,(VARID)
    cp e
    jr z,xn_found
    push hl
    ld de,FRAMESZ
    or a
    sbc hl,de
    ld de,CSBASE
    or a
    sbc hl,de
    pop hl
    jp c,b_err              ; no matching frame
    ld de,FRAMESZ
    or a
    sbc hl,de
    jr xn_scan
xn_found:
    ld de,FRAMESZ
    add hl,de
    ld (CSPTR),hl           ; pop frames above (this frame stays)
    ; var += step
    ld a,(VARID)
    ld e,a
    ld d,$00
    ld hl,VARS
    add hl,de               ; HL = &var
    ld c,(hl)
    inc hl
    ld b,(hl)
    push hl                 ; &var.hi
    ld hl,(CSPTR)
    ld de,FRAMESZ
    or a
    sbc hl,de               ; HL = frame
    ld de,$0008
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)               ; DE = step
    ld h,b
    ld l,c                  ; HL = var
    add hl,de
    pop de                  ; DE = &var.hi
    ld a,h
    ld (de),a
    dec de
    ld a,l
    ld (de),a
    ; compare var with the limit; keep the step's sign in bit 7,b
    push hl                 ; var
    ld hl,(CSPTR)
    ld de,FRAMESZ
    or a
    sbc hl,de
    ld de,$0006
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    push de                 ; limit
    ld hl,(CSPTR)
    ld de,FRAMESZ
    or a
    sbc hl,de
    ld de,$0008
    add hl,de
    ld c,(hl)
    inc hl
    ld b,(hl)               ; BC = step
    pop de                  ; DE = limit
    pop hl                  ; HL = var
    call scmp
    jr z,xn_cont            ; var == limit: one more pass
    bit 7,b                 ; keeps C from scmp, clobbers Z
    jr nz,xn_negstep
    ; step >= 0: continue iff var < limit
    jr c,xn_cont
    jr xn_pop
xn_negstep:
    ; step < 0: continue iff var > limit
    jr c,xn_pop
    jr xn_cont
xn_cont:
    ld hl,(CSPTR)
    ld de,FRAMESZ
    or a
    sbc hl,de               ; HL = frame
    ld de,$0002
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    ld (CURLINE),hl         ; restart in the FOR's record
    ld hl,(CSPTR)
    ld de,FRAMESZ
    or a
    sbc hl,de
    ld de,$0004
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    ld (CURPTR),hl          ; restart after the FOR header
    jp es_top
xn_pop:
    ld hl,(CSPTR)
    ld de,FRAMESZ
    or a
    sbc hl,de
    ld (CSPTR),hl           ; loop finished: pop the frame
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
; relations: expr [relop expr]; true = -1, false = 0; no relop means
; the value itself is the condition
; ---------------------------------------------------------------------------
eval_rel:
    call eval_expr
    push hl
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp '<'
    jr z,er_lt
    cp '>'
    jr z,er_gt
    cp '='
    jr z,er_eq
    pop hl
    ret
er_lt:
    inc hl
    ld a,(hl)
    cp '='
    jr z,er_le
    cp '>'
    jr z,er_ne
    ld (CURPTR),hl          ; HL is already past '<'
    jr er_r_lt
er_le:
    inc hl
    ld (CURPTR),hl
    jr er_r_le
er_ne:
    inc hl
    ld (CURPTR),hl
    jr er_r_ne
er_gt:
    inc hl
    ld a,(hl)
    cp '='
    jr z,er_ge
    ld (CURPTR),hl          ; HL is already past '>'
    jr er_r_gt
er_ge:
    inc hl
    ld (CURPTR),hl
    jr er_r_ge
er_eq:
    inc hl
    ld (CURPTR),hl
    jr er_r_eq
er_r_lt:
    call eval_expr
    ex (sp),hl
    pop de
    call scmp
    jr c,er_c1
    jr er_false
er_c1:
    jr nz,er_true
    jr er_false
er_r_le:
    call eval_expr
    ex (sp),hl
    pop de
    call scmp
    jr c,er_true
    jr z,er_true
    jr er_false
er_r_eq:
    call eval_expr
    ex (sp),hl
    pop de
    call scmp
    jr z,er_true
    jr er_false
er_r_ne:
    call eval_expr
    ex (sp),hl
    pop de
    call scmp
    jr z,er_false
    jr er_true
er_r_ge:
    call eval_expr
    ex (sp),hl
    pop de
    call scmp
    jr c,er_false
    jr er_true
er_r_gt:
    call eval_expr
    ex (sp),hl
    pop de
    call scmp
    jr c,er_false
    jr nz,er_true
    jr er_false
er_true:
    ld hl,$ffff
    ret
er_false:
    ld hl,$0000
    ret

; scmp: signed compare of HL vs DE; Z if equal, C if HL < DE
scmp:
    ld a,h
    xor d
    bit 7,a
    jr nz,sc1               ; different signs
    or a
    sbc hl,de
    ret
sc1:
    bit 7,h
    jr nz,sc_neg            ; HL negative: HL < DE
    or a                    ; A = h^d != 0: NZ, clears C
    ret
sc_neg:
    or a                    ; NZ
    scf                     ; C
    ret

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
; program store: [link w][line# w][body NUL] records at PROG
; ---------------------------------------------------------------------------
; bodylen: HL record -> DE = body length (no NUL); clobbers A,HL,BC
bodylen:
    ld bc,$0004
    add hl,bc
    ld de,$0000
bl1:
    ld a,(hl)
    or a
    jr z,bl2
    inc hl
    inc de
    jp bl1
bl2:
    ret

; relink: walk PROG by PTOP, rewrite each link = next record address
relink:
    ld hl,PROG
rlk_loop:
    push hl
    ld de,(PTOP)
    or a
    sbc hl,de               ; C if record < PTOP (records to do)
    pop hl
    ret nc
    push hl
    call bodylen
    ld hl,$0005
    add hl,de               ; HL = record length
    ex (sp),hl
    pop bc                   ; BC = record length, HL = record
    ld d,h
    ld e,l                  ; DE = record's link field
    add hl,bc                ; HL = next record address
    push hl
    push de                  ; save the link field address
    ld de,(PTOP)
    or a
    sbc hl,de               ; C if next < PTOP: a real successor
    pop de
    pop hl
    jr c,rlk_link
    ld a,$00                ; last record: link $0000
    ld (de),a
    inc de
    ld (de),a
    ret
rlk_link:
    ld a,l
    ld (de),a
    ld a,h
    inc de
    ld (de),a
    jp rlk_loop

; find_line: (GTARG) number -> HL record; C set if missing
find_line:
    ld hl,(PTOP)
    ld de,PROG
    or a
    sbc hl,de
    jr nz,fl_go
    scf
    ret                      ; empty program: missing
fl_go:
    ld hl,(GTARG)
    ld (TMPFR),hl
    ld hl,PROG
fl_loop:
    ld e,(hl)
    inc hl
    ld d,(hl)
    dec hl                  ; DE = link
    push de
    push hl
    inc hl
    inc hl
    ld a,(hl)
    ld e,a
    inc hl
    ld a,(hl)
    ld d,a                   ; DE = line number
    ld hl,(TMPFR)
    call scmp                ; HL target vs DE lineno
    pop hl
    pop de                   ; HL = record, DE = link
    ret z                    ; found
    jr nc,fl_next            ; target > lineno: keep walking
    scf
    ret                      ; target < lineno: missing
fl_next:
    ld a,d
    or e
    jr z,fl_missing
    ex de,hl
    jp fl_loop
fl_missing:
    scf
    ret

; sl_delnum: delete the record whose number is (TMPFR), if present
sl_delnum:
    ld hl,(TMPFR)
    ld (GTARG),hl
    call find_line
    ret c
    push hl
    call bodylen
    ld hl,$0005
    add hl,de
    ld (GTARG),hl            ; record length
    pop hl                   ; HL = record
    ld de,(GTARG)
    add hl,de                ; HL = src start
    ld de,(PTOP)
    or a
    sbc hl,de                ; HL = srcstart - PTOP (<= 0)
    call neghl               ; HL = count = PTOP - srcstart
    ld b,h
    ld c,l
    ld a,b
    or c
    jr z,sd_noshift
    ; LDDR: HL = src end, DE = dst end = src end - reclen
    ld hl,(PTOP)
    dec hl                   ; HL = src end
    ld d,h
    ld e,l
    ld hl,(GTARG)            ; HL = reclen
    or a
    sbc hl,de                ; HL = reclen - src end (negative)
    call neghl               ; HL = dst end
    ex de,hl                 ; HL = src end, DE = dst end
    lddr
sd_noshift:
    ld hl,(PTOP)
    ld de,(GTARG)
    or a
    sbc hl,de
    ld (PTOP),hl
    call relink
    ret

; store_line: CURPTR at the leading number; number + body = record
store_line:
    call f_num
    ld a,h
    or l
    jp z,b_err               ; line number 0 invalid
    ld (TMPFR),hl
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jp z,sl_delete           ; bare number: delete the line
    ; body length
    ld hl,(CURPTR)
    ld de,$0000
sl_len:
    ld a,(hl)
    or a
    jr z,sl_len_done
    inc hl
    inc de
    jp sl_len
sl_len_done:
    push de                  ; body length
    call sl_delnum           ; replace = delete + insert
    ; find the insertion point: the first record with number greater
    ; than TMPFR, or the end of the list
    ld hl,(PTOP)
    ld de,PROG
    or a
    sbc hl,de
    ld hl,PROG
    jp z,sl_at               ; empty program: insert at PROG
sl_find:
    ld e,(hl)
    inc hl
    ld d,(hl)
    dec hl
    push de
    push hl
    call bodylen
    ld hl,$0005
    add hl,de                ; HL = record length
    ex (sp),hl
    pop bc                   ; BC = record length, HL = record
    pop de                   ; DE = link
    push hl
    push de
    push bc
    inc hl
    inc hl
    ld a,(hl)
    ld e,a
    inc hl
    ld a,(hl)
    ld d,a                   ; DE = lineno
    ld hl,(TMPFR)
    call scmp                ; HL number vs DE lineno
    pop bc
    pop de
    pop hl
    jr c,sl_at               ; number < lineno: insert before it
    ld a,d
    or e
    jr z,sl_after            ; link == 0: insert after this record
    ex de,hl
    jp sl_find
sl_after:
    add hl,bc                ; record + length
sl_at:
    ld (WRPTR),hl            ; insertion address
    pop bc                    ; body length
    push bc
    ld hl,$0005
    add hl,bc
    ld (TMPCUR),hl           ; NEED = 5 + body length
    ; room: PTOP + NEED <= PROGEND
    ld hl,(PTOP)
    ld de,(TMPCUR)
    add hl,de
    ld de,PROGEND
    or a
    sbc hl,de
    jr c,sl_room
    jr z,sl_room
    pop bc
    jp b_err                 ; program store full [TBD ?OM]
sl_room:
    ; shift [WRPTR, PTOP) up by NEED; LDDR: HL = src end, DE = dst end
    ld hl,(PTOP)
    ld de,(WRPTR)
    or a
    sbc hl,de                ; HL = count
    ld b,h
    ld c,l
    ld a,b
    or c
    jr z,sl_write
    ld hl,(PTOP)
    dec hl                   ; HL = src end
    ld d,h
    ld e,l                   ; DE = src end
    ld hl,(TMPCUR)           ; HL = NEED
    add hl,de                ; HL = dst end = src end + NEED
    ex de,hl                 ; HL = src end, DE = dst end
    lddr
sl_write:
    ld hl,(WRPTR)
    ld (hl),$00
    inc hl
    ld (hl),$00              ; link placeholder
    inc hl
    ld de,(TMPFR)
    ld (hl),e
    inc hl
    ld (hl),d                ; line number
    ld de,(WRPTR)
    ld hl,$0004
    add hl,de
    ex de,hl                 ; DE = dst
    ld hl,(CURPTR)
    pop bc                    ; body length
    ld a,b
    or c
    jr z,sl_term
    ldir
sl_term:
    ex de,hl                 ; DE ended at the destination either way
    ld (hl),$00
    ld hl,(PTOP)
    ld de,(TMPCUR)
    add hl,de
    ld (PTOP),hl
    call relink
    ret
sl_delete:
    ld hl,(TMPFR)
    ld (GTARG),hl
    call find_line
    ret c                     ; not present: nothing to do
    push hl
    call bodylen
    ld hl,$0005
    add hl,de
    ld (GTARG),hl             ; reclen
    pop hl
    ld de,(GTARG)
    add hl,de                 ; HL = src start
    ld de,(PTOP)
    or a
    sbc hl,de
    call neghl                ; HL = count
    ld b,h
    ld c,l
    ld a,b
    or c
    jr z,sld2_noshift
    ld hl,(PTOP)
    dec hl                   ; HL = src end
    ld d,h
    ld e,l
    ld hl,(GTARG)            ; HL = reclen
    or a
    sbc hl,de
    call neghl               ; HL = dst end
    ex de,hl                 ; HL = src end, DE = dst end
    lddr
sld2_noshift:
    ld hl,(PTOP)
    ld de,(GTARG)
    or a
    sbc hl,de
    ld (PTOP),hl
    call relink
    ret

; ---------------------------------------------------------------------------
; cursor helpers, small utilities, error exit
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

skiptoeol:
    ld hl,(CURPTR)
se1:
    ld a,(hl)
    or a
    jr z,se2
    inc hl
    jr se1
se2:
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

clr_vars:
    ld hl,VARS
    ld (hl),$00
    inc hl
    ld de,VARS
    inc de
    ld bc,$0033             ; 51 bytes
    ldir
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
