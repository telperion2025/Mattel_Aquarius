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
; Stage 10C-3: CSAVE/CLOAD in the Mattel token format (in-bank token
; tables; the codec itself is the monitor's WBYTE/RBYTE/WR_SYNC/
; HUNT_SYNC via build-injected EQUs), and the distinct ?OM error for
; store and control-stack overflow.  The program store stays ASCII:
; bodies are tokenized on CSAVE, detokenized on CLOAD, so Mattel
; files round trip through the oracle.  Scratch reuse during tape
; commands: TMPCUR/LIMTMP/STEPTMP are the tokenizer's, VARID holds
; the current tape token and the zero-run counter across inserts.
;
; Grammar (all arithmetic 16-bit signed integers, literals 0..32767;
; / truncates toward zero; * wraps mod 2^16 -- float support is the
; 10C-3 concern, see docs/aquarius/stage-10.md):
;   line     := [number] statement (':' statement)*
;   statement:= PRINT items | [LET] var '=' expr | BYE | NEW | LIST
;             | RUN | GOTO number | IF rel THEN (number|statements)
;             | FOR var '=' expr TO expr [STEP expr] | NEXT [var]
;             | CSAVE '"'name'"' | CLOAD '"'name'"'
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
; LOADTOP: CLOAD-specific store ceiling.  The reader's call chain
; (x_cload -> cl chain -> rbyte/readbit pushes) floors the machine
; stack near $3FCE, and every record expands through the stage window
; [PTOP, PTOP+$3F] and the detok window [PTOP+$40, PTOP+$7F].  Once
; PTOP passes LOADTOP those windows rise into the live stack and the
; detok's cl_sto writes overwrite return addresses mid-record: the
; load degenerates into a silent hunt (observed at record 27 of a
; 40-record load, 2026-11-30).  $3F00 keeps the highest window
; ($3F00 + insert + $7F) clear of the stack floor with ~$40 of slack
; for intra-frame readbit pushes.  Typed-line entry keeps the full
; range to PROGEND: its stack floor is ~$3FDE, and its insert writes
; never come within a record window of SP.  [C 2026-11-30]
LOADTOP EQU $3F00
FRAMESZ EQU $10
; TAPENM: 6-byte tape file name, $00-padded.  Aliases the monitor's
; TAPENAME at $38C0 (base RAM below the program store): the monitor
; is dormant while the bank runs.  [S 2026-11-30]
TAPENM  EQU $38C0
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
    cp 'C'
    jp z,x_cscl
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
    jp nc,b_om              ; control stack full: ?OM [C 2026-11-30]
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
sl_ins:                     ; entry (CLOAD): TMPFR = line number, stack
                            ; holds the body length, CURPTR = body start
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
    jp b_om                 ; program store full: ?OM [C 2026-11-30]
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
; CSAVE / CLOAD: token-format tape, Stage 10C-3.
; CSAVE "NAME" writes [sync][name x6 $00-padded][sync] then per record
; [link w][line# w][tokenized body][$00], links = true next-record
; addresses (last = PTOP, the oracle shape), then 10 x $00.  CLOAD
; "NAME" hunts the name, skips mismatches to their 10-zero gap, and
; inserts each detokenized record through the normal store path (a
; load MERGES over the resident program).  The end rule counts
; consecutive $00 (10 = gap); mid-stream runs are at most 2 (a body
; terminator next to a $00 link low byte).  Byte I/O goes through the
; monitor's WBYTE/RBYTE/WR_SYNC/HUNT_SYNC (build-injected EQUs), so
; the codec timings cannot drift between banks.  [S/C 2026-11-30]
; ---------------------------------------------------------------------------
; C: CSAVE / CLOAD
; 'C'; CSAVE spells S-A-V-E, CLOAD spells L-O-A-D, and the whole
; keyword must be consumed so rdqname sees the quoted name.
x_cscl:
    call savecur
    ld a,'C'
    call chkch
    jp nz,x_as
    call savecur              ; cursor just past 'C'
    ld a,'S'
    call chkch
    jp nz,cscl_load
    ld a,'A'
    call chkch
    jp nz,cscl_load
    ld a,'V'
    call chkch
    jp nz,cscl_load
    ld a,'E'
    call chkch
    jp nz,cscl_load
    jp x_csave
cscl_load:
    call restcur               ; back to just past 'C'
    ld a,'L'
    call chkch
    jp nz,x_as
    ld a,'O'
    call chkch
    jp nz,x_as
    ld a,'A'
    call chkch
    jp nz,x_as
    ld a,'D'
    call chkch
    jp nz,x_as
    jp x_cload

; rdqname: parse "NAME" (1-6 chars) into TAPENM, $00-padded.
; DE walks TAPENM; CURPTR walks the line: the name pointer must not
; share a register with the cursor reload (10C-3 finding).
rdqname:
    call skipsp
    ld hl,(CURPTR)
    ld a,(hl)
    cp '"'
    jp nz,b_err
    inc hl
    ld (CURPTR),hl
    ld de,TAPENM
    ld b,$06
rqn_fill:
    xor a
    ld (de),a
    inc de
    djnz rqn_fill
    ld de,TAPENM
    ld b,$06
rqn_loop:
    ld hl,(CURPTR)
    ld a,(hl)
    or a
    jp z,b_err              ; line ended before the closing quote
    cp '"'
    jr z,rqn_close
    ld (de),a
    inc de
    inc hl
    ld (CURPTR),hl
    djnz rqn_loop
    ld hl,(CURPTR)          ; six chars used: the next one must close
    ld a,(hl)
    cp '"'
    jp nz,b_err
rqn_close:
    ld a,(TAPENM)
    or a
    jp z,b_err              ; empty name
    ld hl,(CURPTR)
    inc hl
    ld (CURPTR),hl
    ret

; CSAVE body: TAPENM set, wbyte preserves BC
x_csave:
    call rdqname
    call wr_sync
    ld hl,TAPENM
    ld b,$06
csn_loop:
    ld a,(hl)
    push hl
    call wbyte
    pop hl
    inc hl
    djnz csn_loop
    call wr_sync
    ld hl,PROG
    ld (CURLINE),hl          ; VCUR: virtual tokenized cursor = PROG
csv_loop:
    push hl
    ld de,(PTOP)
    or a
    sbc hl,de
    pop hl
    jr z,cs_tail
    push hl                  ; the record stays on the stack until
    inc hl                   ; its line fields have been written
    inc hl
    inc hl
    inc hl                   ; body
    ld a,$01
    ld (VARID),a             ; count mode
    push hl                  ; body across the GTARG reset
    ld hl,$0000
    ld (GTARG),hl
    pop hl
    call csv_tok             ; pass 1: count tokenized bytes into GTARG
    ld hl,(GTARG)
    ld de,$0005
    add hl,de
    ld b,h
    ld c,l                   ; BC = reclen (tokenized)
    xor a
    ld (VARID),a             ; write mode
    ; inter-record slack: the reader's per-record work (detokenize +
    ; store insert, O(store) at worst) runs between this record's
    ; terminator and the next record's link, and rbyte only tolerates
    ; a late start if the tape idles through it.  Idling the level is
    ; transparent to any edge-waiting reader, real ROMs included.
    ; ~160kT covers a near-full store's LDIR+relink.  [C 2026-11-30]
    call tpause
    ; the link must live in the TOKENIZED address space (the store is
    ; ASCII, so record addresses drift): CURLINE tracks the record's
    ; virtual tokenized address; link = VCUR + reclen, then VCUR = link.
    ld hl,(CURLINE)          ; VCUR: virtual address of THIS record
    add hl,bc                ; link = virtual next-record address
    ld (CURLINE),hl          ; VCUR = link
    ld a,l
    call wbyte              ; link lo
    ld hl,(CURLINE)
    ld a,h
    call wbyte              ; link hi
    pop hl                   ; the record
    inc hl
    inc hl                  ; line number field
    ld a,(hl)
    push hl
    call wbyte
    pop hl
    inc hl
    ld a,(hl)
    push hl
    call wbyte
    pop hl
    inc hl                  ; body
    call csv_tok             ; pass 2: tokenized bytes to tape
    push hl
    xor a
    call wbyte              ; body terminator
    pop hl
    inc hl                  ; HL = next ASCII record
    jp csv_loop
cs_tail:
    call tpause               ; the reader's last insert is the largest
    ld b,$0a
cst1:
    xor a                     ; wbyte clobbers AF (exits A=$01 after the
    call wbyte                ; stop bits): re-zero every gap byte [C]
    djnz cst1
    ld hl,$0000
    ld (GTARG),hl             ; csv_tok counted into GTARG; a nonzero
    jp es_next                ; value would look like a pending GOTO to
                              ; el_stmt and fire a stray ?SYNTAX [C]

; tpause: idle the tape level ~160kT so an edge-waiting reader can run
; O(store) work (detokenize + insert + relink) between records and at
; the end gap without slipping a start bit.  [C 2026-11-30]
tpause:
    ld hl,$1800
tp1:
    dec hl
    ld a,h
    or l
    jr nz,tp1
    ret

; twr: tape write dispatch.  VARID = 0 (write mode) -> WBYTE; VARID
; nonzero (count mode) -> bump GTARG and emit nothing.  This gives the
; two-pass CSAVE its tokenized record length before any byte is
; written, so links can live in the tokenized address space.
twr:
    push af
    push hl
    ld a,(VARID)
    or a
    jr nz,twr_count
    pop hl
    pop af
    jp WBYTE
twr_count:
    pop hl
    pop af
    ld hl,(GTARG)
    inc hl
    ld (GTARG),hl
    ret

; csv_tok: HL = ASCII body (NUL-terminated) -> token bytes to tape.
; Comparisons are token PAIRS per the oracle table (<= $B1$B0,
; >= $AF$B0, <> $B1$AF); keywords are longest-match-first from KTAB;
; quoted strings pass verbatim.  Scratch: TMPCUR = source pointer,
; LIMTMP = match start, STEPTMP = entry base (CSAVE-only, the FOR
; scratch is idle here).
csv_tok:
    ld (TMPCUR),hl
ctk_loop:
    ld hl,(TMPCUR)
    ld a,(hl)
    or a
    ret z                    ; HL = NUL position on return
    cp '"'
    jp z,ctk_q
    cp '<'
    jp z,ctk_lt
    cp '>'
    jp z,ctk_gt
    cp '='
    jp z,ctk_eq
    ld (LIMTMP),hl
    ld de,KTAB
ctk_ent:
    ld a,(de)
    or a
    jp z,ctk_lit            ; end of table: literal character
    ld (STEPTMP),de
    ld b,a                   ; keyword length
    inc de
    inc de                   ; keyword chars
    ld hl,(LIMTMP)
ctk_cmp:
    ld a,(de)
    cp (hl)
    jr nz,ctk_miss
    inc de
    inc hl
    djnz ctk_cmp
    ld (TMPCUR),hl           ; past the keyword
    ld de,(STEPTMP)
    inc de                   ; token byte
    ld a,(de)
    cp $8e                   ; REM: the tail is stored verbatim (the
    jr z,ctk_rem             ; oracle tokenizer stops at REM) [C 2026-11-30]
    call twr
    jp ctk_loop
ctk_rem:
    call twr                 ; the REM token itself
ctk_rem1:
    ld hl,(TMPCUR)
    ld a,(hl)
    or a
    ret z
    call twr
    ld hl,(TMPCUR)
    inc hl
    ld (TMPCUR),hl
    jp ctk_rem1
ctk_miss:
    ld de,(STEPTMP)
    ld a,(de)                 ; length
    add a,$02
    add a,e
    ld e,a
    jr nc,ctk_ent
    inc d
    jr ctk_ent
ctk_lit:
    ld hl,(TMPCUR)
    ld a,(hl)
    call twr
    ld hl,(TMPCUR)
    inc hl
    ld (TMPCUR),hl
    jp ctk_loop
ctk_lt:
    inc hl
    ld a,(hl)
    cp '='
    jr z,ctk_le
    cp '>'
    jr z,ctk_ne
    ld a,$b1                 ; <
    call twr
    jp ctk_loop
ctk_le:
    inc hl
    ld (TMPCUR),hl
    ld a,$b1                 ; <= pair
    call twr
    ld a,$b0
    call twr
    jp ctk_loop
ctk_ne:
    inc hl
    ld (TMPCUR),hl
    ld a,$b1                 ; <> pair
    call twr
    ld a,$af
    call twr
    jp ctk_loop
ctk_gt:
    inc hl
    ld a,(hl)
    cp '='
    jr nz,ctk_gtonly
    inc hl
    ld (TMPCUR),hl
    ld a,$af                 ; >= pair
    call twr
    ld a,$b0
    call twr
    jp ctk_loop
ctk_gtonly:
    ld (TMPCUR),hl
    ld a,$af                 ; >
    call twr
    jp ctk_loop
ctk_eq:
    inc hl
    ld (TMPCUR),hl
    ld a,$b0                 ; =
    call twr
    jp ctk_loop
ctk_q:
    ld a,'\"'
    call twr               ; the opening quote
    ld hl,(TMPCUR)
    inc hl
    ld (TMPCUR),hl
ctk_q1:
    ld a,(hl)
    or a
    ret z                    ; unterminated quote: stop at NUL
    cp '"'
    jr z,ctk_qend
    call twr
    ld hl,(TMPCUR)
    inc hl
    ld (TMPCUR),hl
    jp ctk_q1
ctk_qend:
    ld a,'"'
    call twr               ; the closing quote
    ld hl,(TMPCUR)
    inc hl
    ld (TMPCUR),hl
    jp ctk_loop

; ---------------------------------------------------------------------------
; tokenizer/detokenizer tables (token bytes pinned empirically, 10A-1)
; forward entry: [len][token][chars], longest match first
; ---------------------------------------------------------------------------
KTAB:
    db 5,$9b,"CSAVE"
    db 5,$9a,"CLOAD"
    db 5,$95,"PRINT"
    db 4,$88,"GOTO"
    db 4,$97,"LIST"
    db 4,$82,"NEXT"
    db 4,$a7,"STEP"
    db 4,$a5,"THEN"
    db 3,$81,"FOR"
    db 3,$87,"LET"
    db 3,$9f,"NEW"
    db 3,$89,"RUN"
    db 3,$ad,"AND"
    db 2,$ae,"OR"
    db 3,$a6,"NOT"
    db 2,$8a,"IF"
    db 2,$a1,"TO"
    db 1,$a8,'+'
    db 1,$a9,'-'
    db 1,$aa,'*'
    db 1,$ab,'/'
    db 1,$ac,'^'

; reverse table: [len][token][keyword chars], full 75-entry
; Mattel set so an oracle file LISTs faithfully (10A-1 pins)
RTAB:
    db 3,$80,'E','N','D'
    db 3,$81,'F','O','R'
    db 4,$82,'N','E','X','T'
    db 4,$83,'D','A','T','A'
    db 5,$84,'I','N','P','U','T'
    db 3,$85,'D','I','M'
    db 4,$86,'R','E','A','D'
    db 3,$87,'L','E','T'
    db 4,$88,'G','O','T','O'
    db 3,$89,'R','U','N'
    db 2,$8a,'I','F'
    db 7,$8b,'R','E','S','T','O','R','E'
    db 5,$8c,'G','O','S','U','B'
    db 6,$8d,'R','E','T','U','R','N'
    db 3,$8e,'R','E','M'
    db 4,$8f,'S','T','O','P'
    db 2,$90,'O','N'
    db 6,$91,'L','P','R','I','N','T'
    db 4,$92,'C','O','P','Y'
    db 3,$93,'D','E','F'
    db 4,$94,'P','O','K','E'
    db 5,$95,'P','R','I','N','T'
    db 4,$96,'C','O','N','T'
    db 4,$97,'L','I','S','T'
    db 5,$98,'L','L','I','S','T'
    db 5,$99,'C','L','E','A','R'
    db 5,$9a,'C','L','O','A','D'
    db 5,$9b,'C','S','A','V','E'
    db 4,$9c,'P','S','E','T'
    db 6,$9d,'P','R','E','S','E','T'
    db 5,$9e,'S','O','U','N','D'
    db 3,$9f,'N','E','W'
    db 4,$a0,'T','A','B','('
    db 2,$a1,'T','O'
    db 2,$a2,'F','N'
    db 4,$a3,'S','P','C','('
    db 6,$a4,'I','N','K','E','Y','$'
    db 4,$a5,'T','H','E','N'
    db 3,$a6,'N','O','T'
    db 4,$a7,'S','T','E','P'
    db 1,$a8,'+'
    db 1,$a9,'-'
    db 1,$aa,'*'
    db 1,$ab,'/'
    db 1,$ac,'^'
    db 3,$ad,'A','N','D'
    db 2,$ae,'O','R'
    db 1,$af,'>'
    db 1,$b0,'='
    db 1,$b1,'<'
    db 3,$b2,'S','G','N'
    db 3,$b3,'I','N','T'
    db 3,$b4,'A','B','S'
    db 3,$b5,'U','S','R'
    db 3,$b6,'F','R','E'
    db 4,$b7,'L','P','O','S'
    db 3,$b8,'P','O','S'
    db 3,$b9,'S','Q','R'
    db 3,$ba,'R','N','D'
    db 3,$bb,'L','O','G'
    db 3,$bc,'E','X','P'
    db 3,$bd,'C','O','S'
    db 3,$be,'S','I','N'
    db 3,$bf,'T','A','N'
    db 3,$c0,'A','T','N'
    db 4,$c1,'P','E','E','K'
    db 3,$c2,'L','E','N'
    db 4,$c3,'S','T','R','$'
    db 3,$c4,'V','A','L'
    db 3,$c5,'A','S','C'
    db 4,$c6,'C','H','R','$'
    db 5,$c7,'L','E','F','T','$'
    db 6,$c8,'R','I','G','H','T','$'
    db 4,$c9,'M','I','D','$'
    db 5,$ca,'P','O','I','N','T'
    db 0


; CLOAD body: TAPENM set
x_cload:
    call rdqname
    ld hl,(CURPTR)
    push hl                  ; cl_detok reuses CURPTR as its insert body
    jp cl_try                ; pointer: restore before es_next [C 2026-11-30]
cl_try:
    call hunt_sync
    ld hl,TAPENM
    ld b,$06
cln_loop:
    push hl
    push bc
    call rbyte
    pop bc
    pop hl
    ld a,(hl)
    or a
    jr z,cln_pad             ; our padding: accept $00 or $20
    cp e                     ; e = the tape byte (rbyte contract)
    jp nz,cl_skip
    inc hl
    djnz cln_loop
    jr cl_matched
cln_pad:
    ld a,e
    or a
    jr z,cln_padok
    cp $20
    jp nz,cl_skip
cln_padok:
    inc hl
    djnz cln_loop
cl_matched:
    call hunt_sync           ; second sync between name and data
    ld c,$00                 ; consecutive-$00 run counter
cl_rec:
    call rbyte               ; link lo (ignored)
    call clc
    jp z,cl_done
    call rbyte               ; link hi
    call clc
    jp z,cl_done
    call rbyte               ; line lo
    call clc
    jp z,cl_done
    ld a,e
    ld (TMPFR),a
    call rbyte               ; line hi
    call clc
    jp z,cl_done
    ld a,e
    ld hl,TMPFR
    inc hl
    ld (hl),a
    ; stage the RAW tokenized body above PTOP first: the detokenizer's
    ; RTAB walk can exceed one tape bit cell, which slips rbyte's start
    ; bit (observed on tokens late in the table, 2026-11-30).  Staging
    ; keeps the tape loop down to rbyte + clc + a store; all expansion
    ; then runs from RAM with the tape paused mid-byte.  [C 2026-11-30]
    ld hl,(PTOP)
    ld (GTARG),hl           ; stage cursor (detok cursor afterwards)
    ld hl,(PTOP)
    ld de,$003f
    add hl,de
    ld (TMPCUR),hl          ; stage limit = PTOP + 63
cl_stage:
    call rbyte
    call clc
    jp z,cl_done
    ld a,e
    or a
    jr z,cl_stage0          ; zero: terminator or end-gap continuation
    ld hl,(GTARG)
    ld (hl),a
    inc hl
    ld (GTARG),hl
    ld de,(TMPCUR)
    or a
    sbc hl,de
    jr c,cl_stage
    jp b_err                ; raw body over 63 bytes: malformed
cl_stage0:
    ld hl,(GTARG)
    ld (hl),$00              ; terminate the stage: the zero itself is
    ld a,c                   ; not staged, and stale nonzero bytes from
    cp $02                   ; earlier detok windows follow the body
    jr c,cl_chk             ; c==1: first zero after a body = terminator
    jp cl_rec               ; c>=2: end-gap run.  Nothing was staged, so
    nop                     ; detoking here would read RAM at PTOP as an
    nop                     ; empty-body record, and its O(store) insert,
    nop                     ; with no tape idle to hide behind, would
    nop                     ; stall the reader mid-gap and shift its bit
    nop                     ; phase.  Count and keep reading.  [C 2026-11-30]
cl_chk:
    ; a real record is about to be detokenized and inserted: the
    ; stage and detok windows must stay below the CLOAD reader's
    ; stack floor (see LOADTOP).  PROGEND alone is not a safe limit
    ; on this path.  [C 2026-11-30]
    ld hl,(PTOP)
    ld de,LOADTOP
    or a
    sbc hl,de
    jp c,cl_detok           ; PTOP < LOADTOP: windows stay clear of SP
    jp b_om                 ; store would collide with the reader stack
cl_detok:
    ; expand the staged body above PTOP, NOT into LBUF: LBUF is the
    ; input line the command came from, and detoking over it would
    ; destroy the text es_next still has to check.  The stage is
    ; [PTOP, PTOP+$3F]; the ASCII expansion goes to [PTOP+$40,
    ; PTOP+$7F].  Both sit above PTOP, so sl_ins's LDDR/LIR never
    ; touches them.  [C 2026-11-30]
    ld hl,(PTOP)
    ld de,$0040
    add hl,de
    ld (WRPTR),hl
    ld b,$00                 ; quote flag
    ld hl,(PTOP)
    ld (GTARG),hl
cl_dloop:
    ld hl,(GTARG)
    ld a,(hl)
    or a
    jp z,cl_bend
    ld a,b
    or a
    jr nz,cl_dascii         ; inside quotes: verbatim
    ld a,(hl)
    cp $80
    jr nc,cl_dtoken
cl_dascii:
    ld hl,(GTARG)
    ld a,(hl)
    cp '"'
    jr nz,cl_dstq
    ld a,b
    xor $01
    ld b,a
cl_dstq:
    ld a,(hl)
    call cl_sto
    jp cl_dadv
cl_dtoken:
    ld hl,(GTARG)
    ld a,(hl)
    cp $8e                   ; REM: keyword then verbatim tail
    jr z,cl_drem
    ld (VARID),a
    ld hl,RTAB
    ld (TMPCUR),hl
cl_tent:
    ld hl,(TMPCUR)
    ld a,(hl)
    or a
    jp z,b_err               ; token not in the table: cannot LIST it
    inc hl
    ld e,(hl)                ; entry token
    ld a,(VARID)
    cp e
    jr z,cl_tmatch
    ld de,(TMPCUR)
    ld a,(de)                ; length
    ld l,a
    ld h,$00
    add hl,de               ; HL = entry + len
    inc hl
    inc hl                   ; HL = next entry (entry + len + 2)
    ld (TMPCUR),hl
    jp cl_tent
cl_tmatch:
    ld de,(TMPCUR)
    ld a,(de)                ; length
    ld l,a                   ; counter in L: D is DE's high byte, and
    inc de                   ; `ld d,a' would destroy the pointer
    inc de                   ; keyword chars
cl_tm1:
    ld a,(de)
    push de
    call cl_sto
    pop de
    inc de
    dec l
    jr nz,cl_tm1
    jp cl_dadv
cl_drem:
    ld a,'R'
    call cl_sto
    ld a,'E'
    call cl_sto
    ld a,'M'
    call cl_sto
cl_drem1:
    ld hl,(GTARG)
    inc hl
    ld (GTARG),hl
    ld a,(hl)
    or a
    jr z,cl_bend
    call cl_sto
    jr cl_drem1
cl_dadv:
    ld hl,(GTARG)
    inc hl
    ld (GTARG),hl
    jp cl_dloop
cl_bend:
    ld a,c                   ; keep the zero-run counter across insert
    ld (VARID),a
    ld hl,(WRPTR)
    ld (hl),$00
    ld de,(PTOP)
    ld a,e
    add a,$40
    ld e,a
    jr nc,cb1
    inc d
cb1:
    or a
    sbc hl,de                ; HL = body length
    ld b,h
    ld c,l
    ld hl,(PTOP)
    ld de,$0040
    add hl,de
    ld (CURPTR),hl           ; body start = PTOP+$40
    ; enter sl_ins with store_line's fall-through stack layout: the
    ; body length on top, the continuation underneath (a plain `call'
    ; would wedge the return address between the two and misalign
    ; every pop inside sl_ins).  [C 2026-11-30]
    ld hl,cl_ret
    push hl                  ; continuation UNDER the body length
    push bc                  ; body length on top (sl_ins contract)
    jp sl_ins
cl_ret:
    ld a,(VARID)
    ld c,a
    jp cl_rec
cl_done:
    ld hl,b_found
    call PRSTR
    ld hl,TAPENM
    ld b,$06
cl_show:
    ld a,(hl)
    or a
    jr z,cl_shown
    push hl
    push bc
    call PUTC
    pop bc
    pop hl
    inc hl
    djnz cl_show
cl_shown:
    call NEWLINE
    pop hl                   ; the input cursor saved at x_cload entry
    ld (CURPTR),hl
    ld hl,$0000
    ld (GTARG),hl             ; cl_detok used GTARG as its cursor; clear
    jp es_next               ; it or el_stmt treats it as a pending GOTO
cl_skip:
    ld c,$00                 ; skip to this file's gap, hunt the next
cl_sk1:
    call rbyte
    call clc
    jp z,cl_try
    jr cl_sk1

; clc: A = stream byte, C = run counter; Z set when the run hits 10
clc:
    or a
    jr z,clc_zero
    ld c,$00                 ; nonzero: reset the run, flags stay NZ
    ret
clc_zero:
    inc c
    ld a,$0a
    cp c
    ret                      ; Z iff the run reached 10

; cl_sto: store A at (WRPTR), advance; ?OM past the detok window
cl_sto:
    push hl
    push de
    push bc
    ld hl,(WRPTR)
    ld (hl),a
    inc hl
    ld (WRPTR),hl
    ld de,(PTOP)
    ld a,e
    add a,$7f
    ld e,a
    jr nc,cs1
    inc d
cs1:
    or a
    sbc hl,de
    jr c,cl_sto_ok
    jr z,cl_sto_ok
    pop bc
    pop de
    pop hl
    jp b_om                 ; detok window past PTOP+$7F: store full
cl_sto_ok:
    pop bc
    pop de
    pop hl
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
    jr b_err_p
b_om:                        ; ?OM: store or control-stack overflow
    ld hl,b_ommsg
b_err_p:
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
b_ommsg:
    db "?OM",$0d,$0a,$00
b_found:
    db "FOUND: ",$00
