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
;   FACC    $3A10    MBF float accumulator [exp][m0][m1][m2|sign]
;   FOP     $3A14    MBF float second operand
;   FWRK    $3A18    float work area (16 bytes)
;   FTMP    $3A28    MBF float scratch
;   FPRN    $3A2C    prf digit staging + flags (8 bytes)
;   LOADFL  $3A34    b  store-ceiling mode flag (1 = CLOAD path)
;   RNDSEED $3A36  w  RND LCG seed (cold start $0001) [10C-4b]
;   RNDLAST $3A38    last RND value, 4 bytes (RND(0)) [10C-4b]
;   DATPTR  $3A3C  w  DATA scan cursor (0 = uninitialized) [10C-4d]
;   LBUF    $3A50    64-byte line buffer (NUL-terminated)
;   STOPPED $38C8  b  1 = stopped by STOP, CONT may resume (dormant
;                     monitor system area, like TAPENM) [10C-4g]
;   CONTLN  $38CA  w  resume record (the link of the STOP line) [10C-4g]
;   DEFNL   $38CC  b  DEF FN function letter [10C-5]
;   DEFAL   $38CD  b  DEF FN argument letter [10C-5]
;   DEFBUF  $38D0  48-byte DEF FN expression copy [10C-5]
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
record; PTOP tracks the end.  Vars live in a 26 x 4-byte MBF float
; table directly above PTOP [C 2026-11-30, 10C-4a]: program text owns
; PROG..PTOP, vars PTOP..PTOP+VARSZ, cleared on any program-text
; change (store, replace, delete, CLOAD insert), RUN and NEW.  FOR
; frames are 16 bytes on the control stack CSBASE (7 deep); the
; limit and step fields are pointers into the record text,
; re-evaluated per NEXT as floats (step@ 0 = default step 1):
;   frame  := [varid b][pad b][line w][cursor w][limit@ w][step@ w]
; ---------------------------------------------------------------------------

CURPTR  EQU $3A00
WRPTR   EQU $3A02
ERRSP   EQU $3A04
RETSP   EQU $3A06
VARID   EQU $3A08
TMPCUR  EQU $3A0A
CURLINE EQU $3A0C
GTARG   EQU $3A0E
FACC    EQU $3A10               ; MBF accumulator [exp][m0][m1][m2|sign]
FOP     EQU $3A14               ; MBF second operand
FWRK    EQU $3A18               ; float work: unpack blocks, product, saves
FTMP    EQU $3A28               ; MBF scratch (prf master value, f_num temps)
FPRN    EQU $3A2C               ; prf digit staging + flags (8 bytes)
LOADFL  EQU $3A34               ; 1 while CLOAD inserts (ceiling selection)
RNDSEED EQU $3A36               ; w  LCG seed, cold start $0001 [10C-4b]
RNDLAST EQU $3A38               ; 4B last RND value (RND(0) repeat) [10C-4b]
DATPTR  EQU $3A3C               ; w  DATA scan cursor (0 = uninitialized) [10C-4d]
STRFL   EQU $3A3E               ; b  1 = the value is a string [10C-4e]
SLEN    EQU $3A3F               ; b  string length (strings <= 255)
SPTR    EQU $3A40               ; w  string pointer [10C-4e]
STRTOP  EQU $3A42               ; w  string pool cursor [10C-4e]
CSPTR   EQU $3A44
PTOP    EQU $3A46
VARSZ   EQU $68                 ; 26 x 4-byte float table above PTOP
STRDSZ  EQU 78                  ; 26 x [len][ptr] string descriptors [10C-4e]
ARDSZ   EQU 156                 ; 26 x [base][count][cols] arrays [10C-4e/2-D]
POLOFF  EQU VARSZ+STRDSZ+ARDSZ  ; pool base offset above PTOP [10C-4e]
STRCAP  EQU $3F00               ; pool ceiling, CLOAD-safe [10C-4e]
LIMTMP  EQU $3A48
STEPTMP EQU $3A4A
TMPFR   EQU $3A4C
SAVSTF  EQU $3A4C               ; b  left-operand string flag save [10C-4e]
SAVST2  EQU $3A4D               ; b  relop left-type stash [10C-4e]
CAPPTR  EQU $3A4E               ; w  STR$ capture pointer; 0 = print [10C-4f]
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
; TYPETOP: typed-entry store ceiling.  The var table sits directly
; above PTOP, so a full store would push vars to PROGEND and into the
; typed-entry machine-stack floor (~$3FDE, the monitor's SP).  $3F60
; keeps vars below that floor with ~$7E of stack slack for the
; deepest eval/PUTC chains.  The CLOAD insert path instead uses
; LOADTOP via LOADFL (vars are dead during a load: every insert
; clears the table, and the post-load table top LOADTOP+VARSZ stays
; below the reader stack floor $3FCE).  [C 2026-11-30, 10C-4a]
TYPETOP EQU $3F60
FRAMESZ EQU $10
; TAPENM: 6-byte tape file name, $00-padded.  Aliases the monitor's
; TAPENAME at $38C0 (base RAM below the program store): the monitor
; is dormant while the bank runs.  [S 2026-11-30]
TAPENM  EQU $38C0
STOPPED EQU $38C8               ; b  1 = stopped by STOP; CONT resumes [10C-4g]
CONTLN  EQU $38CA               ; w  resume record (link of the STOP line) [10C-4g]
DEFNL   EQU $38CC               ; b  DEF FN function letter [10C-5]
DEFAL   EQU $38CD               ; b  DEF FN argument letter [10C-5]
DEFBUF  EQU $38D0               ; 48-byte DEF FN expression buffer [10C-5]
VNAME   EQU $38CE               ; w  pname scratch: [c1][c2] [C 2026-12-12]
; Variable-name tables [C 2026-12-12, release listings]: MS-style names
; (letter, then letters/digits, two significant) are interned per kind
; into 26 slots each; the slot is the old letter index, so every table
; keyed by VARID is unchanged.  Entry [c1][c2], c1 = 0 free.  They alias
; the monitor's SAVE/LOAD payload area DATAST ($3900), dormant while the
; bank runs (like TAPENM).
NTNUM   EQU $3900               ; numeric names
NTSTR   EQU $3934               ; string names (A$)
NTARR   EQU $3968               ; array (and DEF FN) names
NTSZ    EQU 156
RDTGT   EQU $399C               ; w  READ target: 0 num var, 1 A$, else &elem
GCB     EQU $399E               ; w  string GC: pool base [C 2026-12-12]
GCDST   EQU $39A0               ; w  next compacted address
GCCUR   EQU $39A2               ; w  scan floor
GCP     EQU $39A4               ; w  current block start
GCE     EQU $39A6               ; w  current block end
GCPTR   EQU $39A8               ; w  &pointer field of the last gc_ref
GCI     EQU $39AA               ; b  ref index 0..51
GCX     EQU $39AB               ; b  extent changed flag
RDKIND  EQU $39AC               ; b  READ target: 0 numeric, 1 string
CLRP    EQU $39AF               ; w  CLOAD buffer cursor [C 2026-12-13]
GCJ     EQU $39AD               ; w  string GC: element index
GCLOW   EQU 64                  ; GC when less pool than this is free
; Memory ceilings [C 2026-12-14, 1.1 RAM pack]: STRCAP, LOADTOP and
; TYPETOP above are the stock 4 KB values.  The live ceilings are these
; words, set once by memcfg at BASIC entry: the stock values, or the
; same values $4000 higher when a 16K+ RAM pack is present and the
; monitor's stack sits at $7FE0 (the stack floors the ceilings guard
; move up with it).  They also live in the dormant DATAST area.
STRCAPV EQU $39B2               ; w  string pool / array ceiling
LOADTOPV EQU $39B4              ; w  CLOAD store ceiling
TYPETOPV EQU $39B6              ; w  typed-entry store ceiling
GCTHRV  EQU $39B8               ; w  STRCAPV-GCLOW: GC trigger
; PUTC / PRSTR / NEWLINE / GETKEY EQUs are injected above this line by
; synth/build.py (see the contract check there).

    org $a000

basic:
    ld (RETSP),sp
    call memcfg             ; ceilings for the RAM present [1.1]
    ld hl,b_banner
    call PRSTR
    ld hl,PROG
    ld (PTOP),hl
    ld de,POLOFF
    add hl,de
    ld (STRTOP),hl          ; string pool base [10C-4e]
    ld hl,CSBASE
    ld (CSPTR),hl
    ld hl,$0001
    ld (RNDSEED),hl          ; cold-start LCG seed [10C-4b]
    ld hl,$0000
    ld (RNDLAST),hl
    ld (RNDLAST+2),hl
    call clr_vars           ; cold start: vars, names, pool, CONT
                             ; [C 2026-12-12]; also zeroes STOPPED
b_loop:
    ld hl,b_prompt
    call PRSTR
    call rdline
    call exec_line
    jr b_loop

; ---------------------------------------------------------------------------
; memcfg: size the program store to the RAM present [C 2026-12-14, 1.1].
; A pack is used only when the entry stack (RETSP) is in it: the
; ceilings guard the stack floor, and the monitor raises SP to $7FE0
; only when its own boot probe found a pack.  The entry stack must be
; in the $7Fxx page: a stack set lower with CALL A000 <sp> (e.g. $7000)
; would sit under the raised ceilings, so it keeps the stock values.
; Stacks at $8000 and up (32/48 KB packs) are above $7F60 and safe.  A non-destructive
; write/read probe at $6000 confirms the RAM (an undecoded window
; ignores writes and reads $FF).  32/48 KB packs get the same 16 KB
; window: the stack, and so the store, ends at $7FFF.
; ---------------------------------------------------------------------------
memcfg:
    ld de,$0000              ; stock offset
    ld a,(RETSP+1)
    cp $7F
    jr c,mc_set              ; stack below the pack's top page: stock
    ld hl,$6000
    ld b,(hl)
    ld a,b
    cpl
    ld (hl),a
    cp (hl)
    ld (hl),b                ; restore the probed byte
    jr nz,mc_set             ; no RAM at $6000
    ld de,$4000              ; 16K pack: ceilings move up 16 KB
mc_set:
    ld hl,STRCAP
    add hl,de
    ld (STRCAPV),hl
    ld hl,LOADTOP
    add hl,de
    ld (LOADTOPV),hl
    ld hl,TYPETOP
    add hl,de
    ld (TYPETOPV),hl
    ld hl,STRCAP-GCLOW
    add hl,de
    ld (GCTHRV),hl
    ret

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
gt_line:               ; (GTARG) number -> CURLINE record; clears GTARG
    call find_line
    jp c,b_ul                ; missing target: ?UL [C 2026-12-13]
    ld (CURLINE),hl
    ld hl,$0000
    ld (GTARG),hl
    ret

exec_line:
    ld hl,LBUF
    ld (CURPTR),hl
    ld (ERRSP),sp
    ld hl,$0000
    ld (GTARG),hl
    ld (CURLINE),hl
    call curch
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
    jp nz,el_goto
    call isdir
    ret z                    ; nothing running: back to the prompt
    jp rl_tail               ; a direct RETURN finished a resumed
                             ; program line: continue the run loop
                             ; from its link.  [C 2026-12-01]
el_goto:
    call gt_line
    jp run_loop              ; direct GOTO: run from target to the end

; ---------------------------------------------------------------------------
; the run loop: executes record bodies from CURLINE, resolves pending
; GOTOs; processes each record, THEN follows its link
; ---------------------------------------------------------------------------
run_loop:
    call isdir
    ret z                    ; not running
    ld hl,(CURLINE)
    ld de,$0004
    add hl,de
    ld (CURPTR),hl          ; body
    call exec_stmt
rl_tail:
    call isdir
    ret z                    ; END/STOP zeroed it: stop here [10C-4c]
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
    call gt_line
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
    ld hl,(STRTOP)           ; [C 2026-12-12] pool nearly full at a
    ld de,(GCTHRV)           ; statement boundary (no string temps
    or a                     ; live): compact it
    sbc hl,de
    call nc,str_gc
    call curch
    or a
    ret z                    ; line exhausted
    cp ':'
    jr z,es_colon
    ld de,kwt_stmt
    call kwt                 ; [10C-4e] table-driven statement keywords
    jp x_assign              ; no keyword: assignment
es_colon:
    call advcur
    jp es_top
es_next:
    call curch
    or a
    ret z                    ; line done
    cp ':'
    jp nz,b_err              ; trailing junk
    call advcur
    jp es_top

; ---------------------------------------------------------------------------
; kwt [10C-4e]: generic keyword-table matcher.  DE = table of
; [len b][chars w][tgt w] entries terminated by len 0; a match leaves
; the cursor past the keyword (kw semantics) and control at the
; entry's target; table exhausted returns NZ with the cursor
; untouched, so the caller falls back to assignment.
kwt:
kwt_l:
    ld a,(de)
    or a
    jr z,kwt_no
    ld b,a                ; B = keyword length
    push de
    inc de
    ld a,(de)
    ld l,a
    inc de
    ld a,(de)
    ld h,a
    call kw
    pop de
    jr z,kwt_hit
    ld a,e
    add a,$05
    ld e,a
    jr nc,kwt_l
    inc d
    jr kwt_l
kwt_no:
    xor a                    ; A=1 with NZ: table exhausted, cursor
    inc a                    ; untouched; caller falls back
    ret
kwt_hit:
    pop hl                ; discard the caller's resume address: the
    inc de                ; handler returns straight to kwt's caller
    inc de
    inc de
    ld a,(de)
    ld l,a
    inc de
    ld a,(de)
    ld h,a
    push hl
    ret

; kwt_stmt: statement keywords -> handlers [10C-4e].  kw matches
; whole keywords only, so entry order carries no shadowing.
kwt_stmt:
    db 3
    dw kws_rem, x_data_h     ; REM: inert, rest of line [C 2026-12-12]
    db 5
    dw kws_print, do_print
    db 4
    dw kws_poke, x_poke_body
    db 3
    dw b_byestr, x_bye_h
    db 3
    dw kws_let, x_assign
    db 4
    dw kws_list, x_list_body
    db 3
    dw kws_new, x_new_body
    db 4
    dw kws_next, x_next_body
    db 6
    dw kws_return, x_return_body
    db 4
    dw kws_read, x_read_body
    db 7
    dw kws_restore, x_restore_body
    db 3
    dw kws_run, x_run_body
    db 5
    dw kws_gosub, x_gosub_body
    db 4
    dw kws_goto, x_goto_body
    db 2
    dw kws_if, x_if_body
    db 5
    dw kws_input, x_input_body
    db 4
    dw kws_data, x_data_h
    db 3
    dw kws_for, x_for_body
    db 3
    dw kws_end, x_end_body
    db 4
    dw kws_stop, x_stop_body
    db 4
    dw kws_cont, x_cont_body
    db 5
    dw kws_csave, x_csave
    db 5
    dw kws_clear, x_clear_body
    db 5
    dw kws_cload, x_cload
    db 3
    dw kws_dim, x_dim_body
    db 3
    dw kws_def, x_def_body
    db 2
    dw kws_on, x_on_body
    db 5
    dw kws_sound, x_sound_body
    db 4
    dw kws_pset, x_pset_body
    db 6
    dw kws_preset, x_preset_body
    db 0

x_dim_body:                 ; DIM A(n) / DIM A(m,n), numeric [10C-4e4/2-D]
    call parse_var
    call curch
    cp '$'                  ; DIM A$(n): string array [C 2026-12-12];
    jr nz,xd_nos            ; elements are [len][ptr][pad], zeroed = ""
    call advcur
    call curch
xd_nos:
    cp '('
    jp nz,b_err
    call advcur
    call eval_or
    call nums
    call ft16               ; HL = first bound n
    bit 7,h
    jp nz,b_err             ; negative bound
    push hl                 ; n
    call curch              ; curch clobbers HL [10C-4e3 lesson]
    cp ')'
    jr z,dim_1d
    cp ','
    jp nz,b_err
    call advcur
    call eval_or
    call nums
    call ft16               ; HL = second bound m
    bit 7,h
    jp nz,b_err
    push hl                 ; m
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    pop de                  ; DE = m
    pop hl                  ; HL = n
    inc hl                  ; rows = n+1
    inc de                  ; cols = m+1
    ld a,h
    or a
    jp nz,b_om              ; rows > 255: beyond any pool [ours]
    ld a,d
    or a
    jp nz,b_om              ; cols > 255 [ours]
    ld b,h
    ld c,l                  ; BC = rows
    ld hl,$0000
xdim_mul:                   ; HL = rows*cols (both <= 255: fits 16 bits)
    ld a,b
    or c
    jr z,dim_alloc
    add hl,de
    jp c,b_om
    dec bc
    jr xdim_mul
dim_1d:
    call advcur             ; past ')'
    pop hl                  ; HL = n
    inc hl                  ; count = n+1, indices 0..n
    ld de,$0000             ; cols = 0: 1-D
dim_alloc:                  ; HL = count, DE = cols
    call dim_mk
    call curch              ; DIM A(2),B$(3) [C 2026-12-12]
    cp ','
    jp nz,es_next
    call advcur
    jp x_dim_body
dim_mk:                     ; allocate VARID's area [C 2026-12-12: a
                            ; subroutine, so ar_sub can auto-DIM]
    ld (STEPTMP),de         ; stash cols (idle in statements)
    ld b,h
    ld c,l                  ; BC = count
    ld a,(VARID)
    call ar_dptr
    inc hl
    inc hl
    ld a,(hl)
    ld e,a
    inc hl
    ld a,(hl)
    or e
    jp nz,b_err             ; re-DIM of a live letter [spec]
    ld h,b                  ; bytes = count*4, overflow -> ?OM
    ld l,c
    add hl,hl
    jp c,b_om
    add hl,hl
    jp c,b_om
    ld de,(STRTOP)          ; DE = base of the element area
    push de
    add hl,de               ; HL = new pool top
    push hl
    ld de,(STRCAPV)
    ld a,h
    cp d
    jr nz,dim_h
    ld a,l
    cp e
    jr z,dim_ok
    jr c,dim_ok
    jp b_om                 ; pool overflow [spec]
dim_h:
    jr c,dim_ok
    jp b_om
dim_ok:
    pop hl                  ; new top
    ld (STRTOP),hl
    ld a,(VARID)
    call ar_dptr
    pop de                  ; base
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld (hl),c
    inc hl
    ld (hl),b               ; descriptor = [base w][count w]
    inc hl
    ld de,(STEPTMP)
    ld (hl),e
    inc hl
    ld (hl),d               ; [cols w]; 0 = 1-D [2-D]
    ld a,(VARID)
    call ar_dptr
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl                ; HL = base; zero the elements (clr_vars
    ld (hl),$00             ; ldir pattern, [C 2026-11-30 lesson]);
    push hl                 ; save the source pointer: HL is the
    ld d,h                  ; scratch for the bytes-1 computation
    ld e,l
    inc de
    ld h,b                  ; BC = bytes-1
    ld l,c
    add hl,hl
    add hl,hl
    dec hl
    ld b,h
    ld c,l
    pop hl                  ; HL = base again [10C-4e4 fix]
    ldir
    ret


x_bye_h:                     ; "BYE" alone exits; trailing text is
    call curch               ; an assignment, ?SYNTAX either way
    or a
    jp z,x_bye_ok
    jp x_assign              ; [10C-4e] was restcur + x_assign
x_bye_ok:
    ld hl,b_byemsg
    call PRSTR
    ld sp,(RETSP)
    ret                     ; returns through the monitor's CALL chain

x_data_h:                    ; DATA is inert at run time [10C-4d]
    jp skiptoeol

; ---------------------------------------------------------------------------
; statement bodies
; ---------------------------------------------------------------------------

; assign := var '=' expr; chains via es_next
x_assign:
    call parse_var           ; [10C-4d] factored
    call curch
    cp '$'                   ; string target? [10C-4e]
    jr z,xa_str
    cp '('
    jr z,xa_arr              ; array target [10C-4e4]
    cp '='
    jp nz,b_err
    call advcur
    call eval_expr          ; FACC = value [10C-4a]
    call nums               ; [10C-4e] a string assigned to a numeric var
    call fsto              ; var = FACC [10C-4d]
    jp es_next
xa_arr:                     ; A(i[,j]) = expr [10C-4e4/2-D]
    call ar_sub              ; HL = &element (VARID set, cursor at '(')
    push hl                 ; target address across the RHS eval;
    call curch              ; b_err resets SP, so live pushes are safe
    cp '='
    jp nz,b_err
    call advcur
    call eval_expr
    call nums
    pop de                  ; DE = &element
    ld hl,FACC
    call fmov4
    jp es_next
xa_str:                      ; A$ = string [10C-4e]
    inc hl
    ld (CURPTR),hl           ; past '$'
    call curch
    cp '('
    jr z,xa_sarr             ; A$(i) = string [C 2026-12-12]
    cp '='
    jp nz,b_err
    call advcur
    call eval_or
    ld a,(STRFL)
    or a
    jp z,b_err              ; a number assigned to A$
    call isdir              ; direct mode: the source is LBUF, copy
    jr z,xa_copy            ; it into the pool [10C-4e]
    call stdesc             ; RUN: zero-copy into the stored records
    jp es_next
xa_copy:
    call s2pool
    call stdesc
    jp es_next
s2pool:                     ; SLEN/SPTR string -> a pool copy (SPTR)
    ld hl,(SPTR)
    push hl                  ; src
    ld a,(SLEN)
    call spool              ; HL = pool block; A survives [10C-4e2 fix]
    ld (SPTR),hl
    ex de,hl                ; DE = dst
    ld c,a                  ; len: set after spool (it clobbers DE)
    pop hl                  ; HL = src
    jp scopy
xa_sarr:
    call ar_sub              ; HL = &element
    push hl
    call curch
    cp '='
    jp nz,b_err
    call advcur
    call eval_or
    ld a,(STRFL)
    or a
    jp z,b_err              ; a number assigned to A$(i)
    call isdir              ; direct mode: copy out of LBUF
    call z,s2pool
    pop hl
    ld a,(SLEN)
    ld (hl),a
    inc hl
    ld de,(SPTR)
    ld (hl),e
    inc hl
    ld (hl),d
    jp es_next

; PRINT items: quoted strings print verbatim, expressions print as
; signed decimal; ';' or ',' separates, ':' ends the statement
do_print:
    call curch
    or a
    jr z,pr_newline
    cp ':'                   ; PRINT:PRINT [C 2026-12-12]
    jr z,pr_newline
    ld de,kwt_pr
    call kwt               ; TAB(/SPC( as print items [10C-5]; no match
    call eval_or             ; falls through with the cursor untouched
    ld a,(STRFL)             ; string value? [10C-4e]
    or a
    jr nz,pr_sval
    call prf                 ; MS-style: 1=1 prints -1 [10C-4b]
                             ; [C 2026-12-13] no trailing space: the
                             ; S2 oracle prints PRINT 5;-3 as " 5-3"
    jr pr_sep
pr_sval:
    ld hl,(SPTR)
    ld a,(SLEN)
    ld b,a
    or a                    ; [10C-4e2] empty string: nothing to print
    jr z,pr_svd
pr_sv1:
    ld a,(hl)
    push hl
    call putcb
    pop hl
    inc hl
    djnz pr_sv1
pr_svd:
    call fclr
    jr pr_sep
pr_sep:
    call curch
    or a
    jr z,pr_newline
    cp ':'
    jr z,pr_newline
    cp ';'
    jr z,pr_next
    cp ','
    jp nz,do_print           ; juxtaposed items: implicit ';' (MS)
    call pr_zone             ; ',' -> next 14-column zone [C 2026-12-12]
pr_next:
    call curch               ; HL = cursor (pr_zone clobbers it)
    call advcur
    call curch               ; a trailing ';' or ',' keeps the line
    or a                     ; open (MS) [C 2026-12-12]
    jp z,es_next
    cp ':'
    jp z,es_next
    jp do_print
pr_zone:                     ; spaces to the next multiple of 14; past
    ld a,($3881)             ; the last zone a newline.  The S2 oracle
    cp 14                    ; has two zones (cols 0 and 14) on its 38-
                             ; column line: PRINT "A","B","C" puts C on
                             ; the next line [C 2026-12-13, gate 2]
    jp nc,NEWLINE
pz_l:
    ld a,' '
    call putcb
    ld a,($3881)
pz_m:
    sub 14
    jr z,pz_done
    jr nc,pz_m
    jr pz_l
pz_done:
    ret
pr_newline:
    call NEWLINE
    jp es_next

; LIST: print "line# body" for every record, then the line must end
x_list_body:
    call curch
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
    call curch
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
    call curch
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

gt_target:             ; line number -> (GTARG); ends the line [10C-4d]
    call skipsp
    call f_num
    call ft16
    ld a,h
    or l
    jp z,b_err               ; line 0 invalid
    ld (GTARG),hl
    call curch
    or a
    ret z                    ; target ends the line
    cp ':'                   ; [C 2026-12-13] or the statement: MS
    ret z                    ; GOSUB 100:END returns to the ':' (S2
    jp b_err                 ; oracle); GOTO's tail is simply dead

; GOTO number: sets the pending target; ends the line
x_goto_body:
    jp gt_target

; GOSUB n: like GOTO, plus a GOSUB frame for RETURN [10C-4c]
x_gosub_body:
    call gt_target
    ; frame := [$FF tag][pad][line w][cursor w]; FRAMESZ shared
    ; with FOR, same CSLIMIT ceiling and ?OM [10C-4c]
    ld hl,(CSPTR)
    ld de,FRAMESZ
    add hl,de
    ld de,CSLIMIT
    or a
    sbc hl,de
    jp nc,b_om
    ld hl,(CSPTR)
    ld (hl),$ff
    inc hl
    inc hl
    ld de,(CURLINE)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(CURPTR)
    ld (hl),e
    inc hl
    ld (hl),d
    ld hl,(CSPTR)
    ld de,FRAMESZ
    add hl,de
    ld (CSPTR),hl
    ret

; RETURN: pop a GOSUB frame and continue its line via es_top
x_return_body:
    ld hl,(CSPTR)
    ld de,CSBASE
    or a
    sbc hl,de
    jp z,b_rg                ; RETURN without GOSUB: ?RG
    call csdown
    ld a,(hl)
    cp $ff
    jp nz,b_rg               ; top frame is a FOR frame: ?RG
    ld (CSPTR),hl            ; pop
    inc hl
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld (CURLINE),de
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld (CURPTR),de
    jp es_top                ; finish the caller line; run loop
                             ; follows its link.  Direct mode
                             ; (frame line 0) resumes the direct
                             ; line and b_loop finishes it.

; END: stop execution silently; rest of line discarded [10C-4c].
; END is not continuable, so it clears the STOP flag [10C-4g].
x_end_body:
    xor a
    ld (STOPPED),a
x_end_common:
    ld hl,$0000
    ld (CURLINE),hl
    ld (GTARG),hl
    ret

; STOP: like END, prints BREAK IN <lineno> first [10C-4c].  In program
; mode the next record (this line's link) is saved as the CONT resume
; point and STOPPED is set; direct-mode STOP is not continuable [10C-4g]
x_stop_body:
    call isdir
    jr z,xs_direct
    ld hl,(CURLINE)
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld (CONTLN),de          ; resume at the next record (rest of the
    ld a,$01                ; STOP line is discarded, MS behaviour)
    ld (STOPPED),a
    inc hl                  ; lineno at +2
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    jr xs_got
xs_direct:
    xor a
    ld (STOPPED),a          ; direct STOP cannot be continued
    ld hl,$0000
xs_got:
    ld (STEPTMP),hl          ; idle in statements (NEXT is transient)
    ld hl,b_breakmsg
    call PRSTR
    ld hl,(STEPTMP)
    call prnum
    call NEWLINE
    jp x_end_common         ; [10C-4d] shared ending

; CONT: resume after STOP [10C-4g].  No argument; ?SYNTAX when there is
; nothing to continue (ours; MS prints Can't continue).  Resumes at the
; saved record via the run loop; a saved link of 0 (STOP on the last
; line) just returns to the prompt.
x_cont_body:
    call curch
    or a
    jp nz,b_err             ; CONT takes no argument
    ld a,(STOPPED)
    or a
    jp z,b_err              ; not stopped
    xor a
    ld (STOPPED),a
    ld hl,(CONTLN)
    ld a,h
    or l
    ret z                   ; stopped at the end: back to the prompt
    ld (CURLINE),hl
    ld hl,$0000
    ld (GTARG),hl
    jp run_loop

; CLEAR: clear the variables only [10C-4c]
x_clear_body:
    call clr_vars
    jp es_next

; POKE addr,val: two integer contexts of the float engine [10C-4c]
x_poke_body:
    call eval_or
    call ft16u
    push hl                   ; addr
    call skipsp
    ld a,','
    call chkch
    jp nz,b_err
    call eval_or
    call ft16
    ld a,h
    or a
    jp nz,b_err               ; value must be 0..255 [ours: strict]
    ld a,l
    pop hl
    ld (hl),a                 ; ROM writes are bus no-ops
    jp es_next

; RESTORE: back to the first DATA record [10C-4d]
x_restore_body:
    ld hl,$0000
    ld (DATPTR),hl
    jp es_next

; find_data [10C-4d]: HL = start address; scans the stored ASCII
; records for "DATA"; returns HL past the keyword, or ?SYNTAX when
; no DATA fits before PTOP (documented for Out of data).  Raw scan:
; a quoted string or REM containing DATA is a false match (Tier 1
; limitation, documented in stage-10.md).
find_data:
    push hl
    ld de,(PTOP)
    dec de
    dec de
    dec de
    or a
    sbc hl,de               ; carry: candidate+4 fits before PTOP
    pop hl
    jp nc,b_od               ; no DATA left: ?OD [C 2026-12-13]
    push hl                  ; candidate stays on the stack
    ld de,kws_data
    ld b,$04
fd_cl:
    ld a,(de)                ; keyword char
    cp (hl)                  ; vs text char
    jr nz,fd_nxt
    inc hl
    inc de
    djnz fd_cl
    pop de                   ; drop the candidate
    ret                      ; HL is past "DATA"
fd_nxt:
    pop hl                   ; candidate
    inc hl
    jp find_data

; READ var[,var...]: pull the next DATA item into each var [10C-4d]
x_read_body:
    call parse_var
    xor a                   ; target kind [C 2026-12-12]: READ into
    ld (RDKIND),a           ; arrays and string vars, as listings do
    call curch
    cp '$'
    jr nz,xr_t0
    ld a,$01
    ld (RDKIND),a
    call curch
    call advcur             ; past '$'
    call curch
xr_t0:
    cp '('
    jr z,xr_t1
    ld hl,$0000             ; scalar
    jr xr_t2
xr_t1:
    call ar_sub             ; HL = &element (ar_sub steps from HL)
xr_t2:
    ld (RDTGT),hl
    call savecur
    ld hl,(DATPTR)
    ld a,h
    or l
    jr nz,xr_chk
    ld hl,PROG               ; uninitialized: scan from the start
    jr xr_scan
xr_chk:
    ld a,(hl)                ; sitting at a record terminator: the
    or a                    ; previous item ended a DATA line, so
    jr nz,xr_have           ; scan on for the next DATA keyword
xr_scan:
    call find_data
xr_have:
    ld (DATPTR),hl
    ld (CURPTR),hl
    call skipsp
    ld a,(RDKIND)
    or a
    jr nz,xr_str
    call f_num                ; numeric items are number literals
    jr xr_item
xr_str:                       ; string item: "quoted" or bare to ','/EOL;
    call csd                  ; the descriptor points into the record
    cp '"'                    ; (zero-copy, like A$="..." under RUN)
    jr nz,xr_bare
    inc hl
    ld (SPTR),hl
    ld c,$00
xr_q:
    ld a,(hl)
    or a
    jr z,xr_qe
    inc hl
    cp '"'
    jr z,xr_qe
    inc c
    jr xr_q
xr_qe:
    ld (CURPTR),hl            ; past the closing quote
    jr xr_sdone
xr_bare:
    ld (SPTR),hl
    ld c,$00
xr_b:
    ld a,(hl)
    or a
    jr z,xr_be
    cp ','
    jr z,xr_be
    inc hl
    inc c
    jr xr_b
xr_be:
    ld (CURPTR),hl
xr_sdone:
    ld a,c
    ld (SLEN),a
xr_item:
    call curch
    cp ','
    jr nz,xr_noc
    call advcur
    call skipsp
xr_noc:
    ld hl,(CURPTR)
    ld (DATPTR),hl
    ld hl,(RDTGT)             ; store by target kind
    ld a,(RDKIND)
    or a
    jr nz,xr_sto_s
    ld a,h
    or l
    jr nz,xr_arr
    call fsto
    jr xr_next
xr_sto_s:
    ld a,h
    or l
    jr nz,xr_sarr
    call stdesc
    jr xr_next
xr_sarr:
    ld a,(SLEN)
    ld (hl),a
    inc hl
    ld de,(SPTR)
    ld (hl),e
    inc hl
    ld (hl),d
    jr xr_next
xr_arr:
    ex de,hl                  ; DE = &element
    ld hl,FACC
    call fmov4
xr_next:
    call restcur
    call curch
    cp ','
    jp nz,es_next             ; EOL or ':' [C 2026-12-12] (was ret z)
    call advcur
    jp x_read_body

; INPUT var[,var...]: prompt "? " per target, read a line per var
; into LBUF and evaluate it as an expression [10C-4d]
x_input_body:
    call isdir
    jp z,b_err                ; direct mode: LBUF is the direct line
    call curch                ; INPUT "PROMPT";V [C 2026-12-12]
    cp '"'
    jr nz,xi_again
xi_pl:
    inc hl
    ld a,(hl)
    or a
    jp z,b_err
    cp '"'
    jr z,xi_pe
    push hl
    call PUTC
    pop hl
    jr xi_pl
xi_pe:
    inc hl
    ld (CURPTR),hl
    call curch
    cp ';'
    jr z,xi_ps
    cp ','
    jp nz,b_err
xi_ps:
    call advcur
xi_again:
    call parse_var
    call curch
    cp '$'                   ; string target? [10C-4e]
    jr z,xi_str
    call savecur
    ld hl,b_qmsg
    call PRSTR
    call rdline
    ld hl,LBUF
    ld (CURPTR),hl
    call eval_or
    call nums                ; [10C-4e] a string typed into numeric INPUT
    call fsto
    call restcur
    jr xi_cont
xi_str:                      ; INPUT A$: raw line into the pool [10C-4e]
    call advcur
    call curch
    cp '('                   ; INPUT A$(i) not supported [C 2026-12-12]
    jp z,b_err
    call savecur
    ld hl,b_qmsg
    call PRSTR
    call rdline
    ld hl,LBUF
    ld c,$00
xis_l:
    ld a,(hl)
    or a
    jr z,xis_done
    inc hl
    inc c
    jr xis_l
xis_done:
    ld a,c
    ld (SLEN),a
    call spool              ; HL = pool block; A survives [10C-4e2]
    ld (SPTR),hl
    ex de,hl                ; DE = dst
    ld c,a                  ; len
    ld hl,LBUF
    call scopy
    call stdesc
xi_cont:
    call restcur
    call curch
    cp ','
    jr z,xi_more
    jp es_next               ; [10C-4e2] EOL or ':': es_next chains on
xi_more:
    call advcur
    ld hl,b_qmsg
    call PRSTR
    jp xi_again

; IF rel THEN (number | statements); false skips the rest of the line
x_if_body:
    call eval_or             ; full boolean grammar [10C-4b]
    ld a,(STRFL)             ; IF takes a number [10C-4e]
    or a
    jp nz,b_err
    ld a,(FACC)
    or a
    jr z,xi_false
    call skipsp
    ld hl,kws_then
    ld b,4
    call kw
    jp nz,b_err
    call curch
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
    call parse_var           ; [10C-4d] factored
    call curch
    cp '='
    jp nz,b_err
    call advcur
    call eval_expr          ; start -> FACC
    call fsto              ; var = start [10C-4d]
    call skipsp
    ld hl,kws_to
    ld b,2
    call kw
    jp nz,b_err
    ; limit@ points at the limit expression; evaluate to advance only
    ld hl,(CURPTR)
    ld (LIMTMP),hl
    call eval_expr          ; limit (value discarded)
    call skipsp
    ld hl,kws_step
    ld b,4
    call kw
    jr nz,xf_def
    ld hl,(CURPTR)
    ld (STEPTMP),hl         ; step@
    call eval_expr          ; step (value discarded)
    jr xf_frame
xf_def:
    ld hl,$0000
    ld (STEPTMP),hl         ; step@ 0 = default step 1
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
    call curch
    cp 'A'
    jr c,xn_novar
    cp 'Z'+1
    jr nc,xn_novar
    call parse_var           ; VARID = slot [C 2026-12-12]
xn_have:
    ld hl,(CSPTR)
    ld de,CSBASE
    or a
    sbc hl,de
    jp z,b_nf               ; no frames at all: ?NF
    call csdown
    jr xn_scan
xn_novar:
    ld hl,(CSPTR)
    ld de,CSBASE
    or a
    sbc hl,de
    jp z,b_nf               ; NEXT without FOR: ?NF
    call csdown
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
    jp c,b_nf               ; no matching frame: ?NF
    ld de,FRAMESZ
    or a
    sbc hl,de
    jr xn_scan
xn_found:
    ld de,FRAMESZ
    add hl,de
    ld (CSPTR),hl           ; pop frames above (this frame stays)
    ; var += step; the step re-evaluates from the frame's step@
    ; pointer (0 = default 1); its sign stays in bit 7 of B across
    ; the fcmp (BIT preserves carry)
    call csdown
    ld de,$0008
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)               ; DE = step@
    ld a,d
    or e
    jr z,xn_dstep
    ld hl,(CURPTR)
    push hl
    ld (CURPTR),de
    call eval_expr          ; FACC = step
    pop hl
    ld (CURPTR),hl
    jr xn_stepgot
xn_dstep:
    call fone               ; default step 1.0
xn_stepgot:
    ld a,(FACC+3)
    and $80
    ld (STEPTMP),a           ; step sign in RAM [C 2026-11-30]: fcmp's
    ld b,a                   ; fc_both loads B with the left exponent
                             ; for its compare, so the old B-only sign
                             ; never survived to the bit 7,b test
    ld a,(VARID)
    call varptr             ; HL = &var [C 2026-11-30] fmov4 copies
    ld de,FOP               ; (HL) -> (DE), so the old ex de,hl +
    call fmov4              ; ld hl,FOP pair was reversed: it copied
                            ; FOP INTO the variable, zeroing it
    call fadd               ; FACC = var + step
    ld a,(VARID)
    call varptr
    ex de,hl
    ld hl,FACC
    call fmov4              ; var = FACC
    ; the limit re-evaluates at the frame's limit@ pointer
    call csdown
    ld de,$0006
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)               ; DE = limit@
    ld hl,(CURPTR)
    push hl
    ld (CURPTR),de
    call eval_expr          ; FACC = limit
    pop hl
    ld (CURPTR),hl
    ld a,(VARID)
    call varptr             ; HL = &var [C 2026-11-30] fmov4 copies
    ld de,FOP               ; (HL) -> (DE), so the old ex de,hl +
    call fmov4              ; ld hl,FOP pair was reversed: it copied
                            ; FOP INTO the variable, zeroing it
    call fcmp               ; Z: var == limit; C: var < limit
    jr z,xn_cont            ; var == limit: one more pass
    ld a,(STEPTMP)           ; step sign [C 2026-11-30]; BIT keeps C
    bit 7,a
    jr nz,xn_negstep
    ; step >= 0: continue iff var < limit
    jr c,xn_cont
    jr xn_pop
xn_negstep:
    ; step < 0: continue iff var > limit
    jr c,xn_pop
    jr xn_cont
xn_cont:
    call csdown
    ld de,$0002
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    ld (CURLINE),hl         ; restart in the FOR's record
    call csdown
    ld de,$0004
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    ld (CURPTR),hl          ; restart after the FOR header
    jp es_top
xn_pop:
    call csdown
    ld (CSPTR),hl           ; loop finished: pop the frame
    call curch              ; [C 2026-12-12] was ret, which dropped the
    cp ','                  ; rest of the line after a finished loop;
    jp nz,es_next           ; NEXT J,I steps the next var in turn
    call advcur
    jp x_next_body

; ---------------------------------------------------------------------------
; expression evaluator: recursive descent, values in FACC (MBF,
; 4 bytes), the parse cursor in RAM, partial results on the machine
; stack as two words (fpush/fpop/fpopde) [C 2026-11-30, 10C-4a]
; ---------------------------------------------------------------------------
eval_expr:
    call eval_term
e1_loop:
    call fpush
    ld a,(STRFL)             ; left type [10C-4e]
    ld (SAVSTF),a
    or a
    jr z,e1_num
    ld a,(SLEN)              ; left is a string: save the descriptor
    push af
    ld hl,(SPTR)
    push hl
e1_num:
    call curch
    cp '+'
    jr z,e1_add
    cp '-'
    jr z,e1_sub
    call fpop               ; restore FACC; no operator here
    ld a,(SAVSTF)
    or a
    ret z
    pop hl                   ; drop the saved descriptor [10C-4e]
    pop af
    ret
e1_add:
    call advcur
    ld a,(SAVSTF)            ; left type read before the right side
    or a                     ; can nest and rewrite SAVSTF [10C-4e]
    jr nz,e1_sadd
    call eval_term          ; FACC = right
    call nums                ; number + string [10C-4e]
    call fpopde             ; FOP = left
    call fadd               ; FACC = left + right
    jp e1_loop
e1_sadd:                     ; concatenation into the pool [10C-4e]
    call eval_term           ; FACC = right (may nest)
    ld a,(STRFL)
    or a
    jp z,b_err               ; string + number
    pop hl
    ld (TMPFR),hl            ; left ptr
    pop af                   ; A = left len
    call fpop                ; drop the fpushed placeholder FACC
    ld b,a
    ld a,(SLEN)
    add a,b
    jp c,b_om                ; > 255 bytes: not a Tier 1 string
    ld c,a                   ; C = total len
    push bc
    call spool               ; HL = fresh block
    ld (LIMTMP),hl
    ex de,hl                 ; DE = dst
    ld hl,(TMPFR)            ; left src
    ld c,b                   ; left len
    call scopy
    ld hl,(SPTR)             ; right src
    ld a,(SLEN)              ; right len [10C-4e2 fix: C is 0 after
    ld c,a                   ; the left scopy]
    call scopy
    pop bc                   ; C = total, B = left len
    ld a,c
    ld (SLEN),a
    ld hl,(LIMTMP)
    ld (SPTR),hl
    jp e1_loop
e1_sub:
    ld a,(SAVSTF)
    or a
    jp nz,b_err              ; string - x [10C-4e]
    call advcur
    call eval_term
    call nums                ; x - string [10C-4e]
    call fpopde
    call fsub               ; FACC = left - right
    jp e1_loop

eval_term:
    call eval_pow           ; ^ binds tighter than * and / [10C-4b]
t_loop:
    call fpush
    call curch
    cp '*'
    jr z,t_mul
    cp '/'
    jr z,t_div
    call fpop
    ret
t_mul:
    call nums                ; string * x [10C-4e2 fix: check the LEFT
    call advcur              ; type here; t_loop's unconditional check
    call eval_pow            ; rejected any string operand, so even
    call nums                ; A$="HI" died with ?SYNTAX [10C-4e]
    call fpopde
    call fmul               ; FACC = left * right
    jr t_loop
t_div:
    call nums                ; string / x [10C-4e2 fix: LEFT type check]
    call advcur
    call eval_pow
    call nums                ; x / string [10C-4e]
    call fpopde
    call fdiv               ; FACC = left / right
    jr t_loop

; eval_pow: factor [^ factor], right-associative, MS precedence
; (^ binds tighter than * and /, looser than unary minus and
; functions).  Left on the machine stack, right in FACC; fpow is
; the repeated-squaring core.  [S/C 2026-11-30, 10C-4b]
eval_pow:
    call eval_factor
    call curch
    cp '^'
    ret nz
    call nums                ; ^ takes no strings [10C-4e]
    call advcur
    call fpush              ; left operand on the stack [10C-4b]
    call eval_pow           ; right side associates right
    call nums               ; x ^ string [10C-4e2 fix]
    call fpopde             ; FOP = left (base), FACC = right (n)
    jp fpow

eval_factor:
    call curch
    cp '('
    jp z,f_paren
    cp '+'
    jp z,f_plus
    cp '-'
    jp z,f_neg
    cp '.'
    jp z,f_num               ; f_num sits past the fk_ block now [10C-4b]
    cp '"'
    jp z,f_str               ; string literal [10C-4e]
    cp '0'
    jr c,f_var
    cp '9'+1
    jp c,f_num               ; f_num sits past the fk_ block now [10C-4b]
    ; function keywords via kwt_fn [10C-4e]; on mismatch the cursor
    ; is untouched and f_var re-reads the letter as a plain variable
    ld de,kwt_fn
    call kwt
f_var:
    call curch               ; A = the letter again [10C-4e]
    cp 'F'                   ; FNx( user function [10C-5]
    jr nz,fv_name
    inc hl
    ld a,(hl)
    cp 'N'
    jr nz,fv_name
    ld (CURPTR),hl           ; f_fn starts at the 'N'
    jp f_fn
fv_name:
    call pname               ; A = slot [C 2026-12-12]
    ld e,a
    ld d,$00
    call curch
    cp '$'
    jr z,f_vars              ; string variable [10C-4e]
    cp '('
    jr z,f_arr               ; array reference [10C-4e4]
fv_nofn:
    ld a,e
    call varptr             ; HL = &var
    ld de,FACC              ; [C 2026-11-30] was reversed; it only
    call fmov4              ; appeared to work because FACC still held
    jp fclr                 ; the previous statement's value [10C-4e]
f_vars:                     ; string var load [10C-4e]
    inc hl
    ld (CURPTR),hl           ; past '$'
    call curch
    cp '('
    jr z,f_sarr              ; A$(i) [C 2026-12-12]
    ld a,e
    call svarptr
    ld a,(hl)
    ld (SLEN),a
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld (SPTR),de
    jp fss
f_sarr:                     ; A$(i[,j]): element = [len][ptr][pad]
    ld a,(VARID)
    push af
    ld a,e
    ld (VARID),a
    call ar_sub
    pop af
    ld (VARID),a
    ld a,(hl)
    ld (SLEN),a
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld (SPTR),de
    jp fss
f_arr:                      ; A(i[,j]) reference [10C-4e4/2-D]
    ld a,(VARID)             ; [C 2026-12-12] keep the caller's target:
    push af                  ; X=A(1) used to store into A's slot
    ld a,e
    ld (VARID),a             ; array slot
    call ar_sub              ; HL = &element (cursor at '(')
    pop af
    ld (VARID),a
    ld de,FACC
    call fmov4
    jp fclr
f_str:                      ; "..." literal [10C-4e]
    call advcur
    ld (SPTR),hl
    ld c,$00
f_strl:
    ld a,(hl)
    or a
    jp z,b_err              ; unterminated string
    cp '"'
    jr z,f_strd
    inc hl
    inc c
    jr f_strl
f_strd:
    call advcur
    ld a,c
    ld (SLEN),a
    jp fss
f_plus:
    call advcur
    jp eval_pow             ; unary + keeps ^ above it [10C-4b]
f_neg:
    call advcur
    call eval_pow           ; -X^2 = -(X^2), MS precedence [10C-4b]
    call nums               ; unary minus takes no strings [10C-4e]
    call fneg
    jp fclr                 ; numeric result [10C-4e]
f_paren:
    call advcur
    call eval_or             ; full grammar inside parens [10C-4b]
    call skipsp             ; FACC survives the ')' check
    call csd
    cp ')'
    jp nz,b_err
    call advcur
    ret

; ---------------------------------------------------------------------------
; string core [S/C 2026-12-01, 10C-4e].  A string value is the
; descriptor SLEN/SPTR with STRFL=1; zero-copy into the stored
; records in RUN mode, pool copies in direct mode (see stage-10.md).
; ---------------------------------------------------------------------------

fclr:                   ; STRFL = 0 [10C-4e]
    xor a
    ld (STRFL),a
    ret
fss:                    ; STRFL = 1 [10C-4e]
    ld a,$01
    ld (STRFL),a
    ret
nums:                   ; a string where a number is required [10C-4e]
    ld a,(STRFL)
    or a
    ret z
    jp b_err
isdir:                  ; Z = direct mode (CURLINE = 0) [10C-4e]
    ld hl,(CURLINE)
    ld a,h
    or l
    ret
svarptr:                ; A = letter -> HL = &string descriptor [10C-4e]
    ld e,a
    add a,a
    add a,e              ; A*3
    ld e,a
    ld d,$00
    ld hl,(PTOP)
    add hl,de
    ld de,VARSZ            ; descriptors sit above the float vars [10C-4e2 fix]
    add hl,de
    ret

ar_dptr:                ; A = letter idx -> HL = &array descriptor [10C-4e4/2-D]
    add a,a               ; A*6; [base w][count w][cols w] at
    ld e,a                ; PTOP+VARSZ+STRDSZ; cols = 0 means 1-D
    add a,a
    add a,e
    ld e,a                ; [C 2026-12-12] was missing: DE stayed A*2, so
    ld d,$00              ; descriptors 6 bytes long sat 2 apart and a
    ld hl,(PTOP)          ; second array overwrote the first's count
    add hl,de
    ld de,VARSZ+STRDSZ     ; above the string descriptors [10C-4e4]
    add hl,de
    ret

ar_elem:                ; HL = index, VARID set -> HL = &element (1-D) [10C-4e4/2-D]
    bit 7,h
    jp nz,b_err           ; negative index
    ld (FTMP),hl          ; index stash: ar_elem is self-contained,
    ld a,(VARID)          ; no callee here touches FTMP
    call ar_dptr
    ld e,(hl)
    inc hl
    ld d,(hl)             ; DE = base
    inc hl
    ld a,(hl)
    ld c,a
    inc hl
    ld a,(hl)
    ld b,a                ; BC = count
    push de               ; save base: the cols check needs E and the
    inc hl                ; element address below still needs DE
    ld a,(hl)
    ld e,a
    inc hl
    ld a,(hl)
    or e
    pop de                ; pop does not touch flags
    jp nz,b_err           ; 2-D array referenced with one index [2-D]
    ld a,b
    or c
    jp z,b_err            ; undimensioned [spec]
    ld hl,(FTMP)          ; index
    ld a,h
    cp b
    jr nz,ae_cmp
    ld a,l
    cp c
    jp nc,b_bs            ; index >= count: ?BS
    jr ae_in
ae_cmp:
    jr c,ae_in            ; index < count
    jp b_bs
ae_in:
    add hl,hl             ; HL = index*4
    add hl,hl
    add hl,de             ; element address
    ret

; ar_sub: VARID set, cursor at '(' -> HL = &element, for A(i) and
; A(i,j) alike [2-D].  1-D routes through ar_elem; 2-D computes the
; linear index i*cols+j (j < cols and linear < count together prove
; i < rows, since count = rows*cols).
ar_sub:
    push hl               ; [C 2026-12-12] an undimensioned array is
    ld a,(VARID)          ; DIM'd (10) on first use, as in MS BASIC
    call ar_dptr
    inc hl
    inc hl
    ld a,(hl)
    inc hl
    or (hl)
    jr nz,ars_have
    ld hl,$000b
    ld de,$0000
    call dim_mk
ars_have:
    pop hl
    call advcur           ; past '('
    call eval_or
    call nums
    call ft16             ; HL = i
    bit 7,h
    jp nz,b_err
    push hl               ; stash i on the stack: FWRK is float scratch
                          ; and the second eval_or clobbers it
    call curch
    cp ')'
    jr z,ars_1d
    cp ','
    jp nz,b_err
    call advcur
    call eval_or
    call nums
    call ft16             ; HL = j
    bit 7,h
    jp nz,b_err
    ld (FTMP),hl          ; stash j (ar_dptr/curch never touch FTMP)
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    ld a,(VARID)
    call ar_dptr          ; HL = &descriptor
    inc hl
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)             ; BC = count
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)             ; DE = cols
    ld a,d
    or e
    jp z,b_err            ; 1-D array referenced with two indices
    ld hl,(FTMP)          ; HL = j
    or a
    sbc hl,de
    jp nc,b_bs            ; j >= cols: ?BS
    pop hl                ; HL = i
    push hl               ; sbc below clobbers HL: keep i for the loop
    or a
    sbc hl,bc
    jp nc,b_bs            ; i >= count (hence i >= rows too)
    pop hl                ; HL = i again
    ; HL = i*cols by repeated addition; i < count <= pool/4 so the
    ; loop is short and the product cannot overflow 16 bits
    ld b,h
    ld c,l                ; BC = i (counter)
    ld hl,$0000           ; accumulator
ars_mul:
    ld a,b
    or c
    jr z,ars_madd
    add hl,de
    jp c,b_err            ; 16-bit overflow [ours]
    dec bc
    jr ars_mul
ars_madd:
    ld de,(FTMP)          ; DE = j
    add hl,de             ; HL = linear = i*cols + j
    jp c,b_err
    push hl               ; save linear
    ld a,(VARID)
    call ar_dptr
    ld e,(hl)
    inc hl
    ld d,(hl)             ; DE = base
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)             ; BC = count
    pop hl                ; HL = linear
    or a
    sbc hl,bc
    jp nc,b_err           ; linear >= count
    add hl,bc
    add hl,hl             ; *4
    add hl,hl
    add hl,de             ; + base: element address
    ret
ars_1d:
    call advcur           ; past ')'
    pop hl                ; HL = i
    jp ar_elem
spool:                  ; A = len -> HL = fresh pool block; ?OM [10C-4e]
    ld e,a               ; the block is STRTOP..STRTOP+len and
    ld d,$00             ; STRTOP advances past it [10C-4e2 fix]
    ld hl,(STRTOP)
    push hl              ; old top
    add hl,de            ; HL = new top
    ld de,(STRCAPV)
    or a
    sbc hl,de            ; C = 1 while the new top stays below cap
    jp nc,b_om
    add hl,de            ; undo the cap subtraction: HL = new top
    pop de               ; DE = old top (block start)
    ld (STRTOP),hl
    ex de,hl             ; HL = block start, DE = new top
    ret
; ---------------------------------------------------------------------------
; str_gc [C 2026-12-12]: compact the pool.  Live blocks are the 26
; string descriptors and the 26 array element areas that point into
; [pool base, STRTOP).  Blocks move down in address order (ldir is safe
; forward); refs inside a moved block (shared or LEFT$/MID$ zero-copy
; substrings) are relocated with it.  Run only between statements, so
; no temporary string is live.
; ---------------------------------------------------------------------------
str_gc:
    ld hl,(PTOP)
    ld de,POLOFF
    add hl,de
    ld (GCB),hl
    ld (GCDST),hl
    ld (GCCUR),hl
gc_outer:
    ld hl,$ffff
    ld (GCP),hl
    call gc_rst
gc_f:                       ; lowest live start >= GCCUR
    call gc_ref
    jr nc,gc_fn
    ld de,(GCCUR)
    call gc_cmp             ; C: HL < DE
    jr c,gc_fn
    ld de,(GCP)
    call gc_cmp
    jr nc,gc_fn
    ld (GCP),hl
    add hl,bc
    ld (GCE),hl
gc_fn:
    call gc_adv
    jr nz,gc_f
    ld hl,(GCP)
    ld a,h
    and l
    inc a
    jr z,gc_done            ; none left
gc_ext:                     ; widen [GCP,GCE) over refs starting inside
    xor a
    ld (GCX),a
    call gc_rst
gc_e:
    call gc_ref
    jr nc,gc_en
    call gc_in              ; C: GCP <= HL < GCE
    jr nc,gc_en
    add hl,bc               ; HL = this ref's end
    ld de,(GCE)
    call gc_cmp
    jr c,gc_en
    jr z,gc_en
    ld (GCE),hl
    ld a,$01
    ld (GCX),a
gc_en:
    call gc_adv
    jr nz,gc_e
    ld a,(GCX)
    or a
    jr nz,gc_ext
    ld hl,(GCE)             ; move [GCP,GCE) down to GCDST
    ld de,(GCP)
    or a
    sbc hl,de
    ld b,h
    ld c,l
    ld hl,(GCP)
    ld de,(GCDST)
    ldir                    ; BC > 0: every live block has length
    push de                 ; new GCDST
    call gc_rst
gc_r:                       ; relocate refs inside the moved block
    call gc_ref
    jr nc,gc_rn
    call gc_in
    jr nc,gc_rn
    ld de,(GCP)
    or a
    sbc hl,de
    ld de,(GCDST)
    add hl,de               ; new start
    ex de,hl
    ld hl,(GCPTR)
    ld (hl),e
    inc hl
    ld (hl),d
gc_rn:
    call gc_adv
    jr nz,gc_r
    pop hl
    ld (GCDST),hl
    ld hl,(GCE)
    ld (GCCUR),hl
    jp gc_outer
gc_done:
    ld hl,(GCDST)
    ld (STRTOP),hl
    ret

gc_cmp:                     ; unsigned HL vs DE: C if HL < DE, Z if
    push hl                 ; equal; HL kept
    or a
    sbc hl,de
    pop hl
    ret

gc_in:                      ; C if GCP <= HL < GCE; HL kept
    ld de,(GCP)
    call gc_cmp
    ccf
    ret nc
    ld de,(GCE)
    jp gc_cmp

; Ref iterator: GCI 0..25 string descriptors, 26..51 array areas,
; 52..77 the elements (GCJ) of string array GCI-52.
gc_rst:
    xor a
    ld (GCI),a
    ld h,a
    ld l,a
    ld (GCJ),hl
    ret
gc_adv:                     ; next ref; Z when exhausted
    ld a,(GCI)
    cp 52
    jr c,ga_next
    sub 52
    call ga_cnt             ; HL = element count (0: not a string array)
    ld de,(GCJ)
    inc de
    ld (GCJ),de
    or a
    sbc hl,de
    jr c,ga_next
    jr z,ga_next
    or $01                  ; NZ: more elements
    ret
ga_next:
    ld a,(GCI)
    inc a
    ld (GCI),a
    ld hl,$0000
    ld (GCJ),hl
    cp 78
    ret
ga_cnt:                     ; A = array slot -> HL = count, 0 unless A$()
    ld e,a
    ld d,$00
    ld hl,NTARR+1
    add hl,de
    add hl,de
    bit 7,(hl)
    ld hl,$0000
    ret z
    call ar_dptr
    inc hl
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ret

; gc_ref: the ref at (GCI,GCJ) -> HL = start, BC = length, GCPTR =
; &pointer field; C if live in the pool
gc_ref:
    ld a,(GCI)
    cp 26
    jr c,gr_str
    cp 52
    jr c,gr_arr
    sub 52                  ; string array element
    push af
    call ga_cnt
    ld de,(GCJ)
    or a
    sbc hl,de
    pop bc                  ; B = slot (flags kept)
    jr c,gr_none
    jr z,gr_none
    ld a,b
    call ar_dptr
    ld e,(hl)
    inc hl
    ld d,(hl)               ; DE = base
    ld hl,(GCJ)
    add hl,hl
    add hl,hl
    add hl,de               ; HL = &[len][ptr][pad]
    ld c,(hl)
    ld b,$00
    inc hl
    jr gr_ld
gr_none:
    or a
    ret
gr_str:
    call svarptr            ; HL = &[len][ptr]
    ld c,(hl)
    ld b,$00
    inc hl
    jr gr_ld
gr_arr:
    sub 26
    call ar_dptr            ; HL = &[base][count][cols]
    push hl
    inc hl
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)               ; BC = count
    sla c
    rl b
    sla c
    rl b                    ; BC = count * 4 bytes
    pop hl
gr_ld:
    ld (GCPTR),hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                  ; HL = start
    ld a,b
    or c
    ret z                   ; unused (NC from or)
    ld de,(GCB)
    call gc_cmp
    ccf
    ret nc                  ; below the pool: record text or LBUF
    ld de,(STRTOP)
    jp gc_cmp               ; C: below STRTOP, live

stdesc:                 ; SLEN/SPTR -> the VARID descriptor [10C-4e]
    ld a,(VARID)
    call svarptr
    ex de,hl
    ld a,(SLEN)
    ld (de),a
    inc de
    ld hl,(SPTR)
    ld a,l
    ld (de),a
    inc de
    ld a,h
    ld (de),a
    ret
spar:                   ; "(string)" argument -> SLEN/SPTR [10C-4e]
    call curch
    cp '('
    jp nz,b_err
    call advcur
    call eval_or
    ld a,(STRFL)
    or a
    jp z,b_err              ; numeric argument to a string function
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    jp fclr
scopy:                  ; HL = src, DE = dst, C = count [10C-4e]
    ld a,c
    or a                   ; [10C-4e2] count 0: nothing to copy (a
    ret z                  ; dec-based loop would run 256 times)
sc_l:
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    dec c
    jr nz,sc_l
    ret
stcmp:                  ; A = left len, HL = left ptr; right = SLEN/
    ld b,a               ; SPTR.  fcmp-shaped flags: C = left <
    ld a,(SLEN)          ; right, Z = equal. [10C-4e]
    ld c,a
    ld de,(SPTR)
st_l:
    ld a,b
    or c
    ret z                   ; both exhausted: equal
    ld a,b
    or a
    jr z,st_lt              ; left is a proper prefix
    ld a,c
    or a
    jr z,st_gt              ; right is a proper prefix
    ld a,(hl)
    push hl
    ex de,hl
    cp (hl)
    pop hl
    jr c,st_lt
    jr nz,st_gt
    inc hl
    inc de
    dec b
    dec c
    jr st_l
st_lt:
    ld a,$ff               ; NZ
    or a
    scf                    ; C survives: `or a` would clear it, so
    ret                    ; scf must come last [10C-4e2 fix]
st_gt:
    ld a,$ff               ; NZ, C = 0 [10C-4e2 fix]
    or a
    ret
flen:                   ; LEN(s) [10C-4e]
    call spar
    ld a,(SLEN)
    ld l,a
    ld h,$00
    jp fl16

fasc:                   ; ASC(s) [10C-4e]
    call spar
    ld a,(SLEN)
    or a
    jp z,b_err          ; ASC(""): no first byte [10C-4e]
    ld hl,(SPTR)
    ld a,(hl)
    ld l,a
    ld h,$00
    jp fl16

sparc:                  ; "(string" then ',' or ')' [10C-4e3]:
    call curch          ; like spar, but LEFT$(A$,2) style calls
    cp '('              ; leave the cursor at the comma for the
    jp nz,b_err         ; numeric argument
    call advcur
    call eval_or
    ld a,(STRFL)
    or a
    jp z,b_err
    call curch
    cp ','
    jr z,spc_done
    cp ')'
    jp nz,b_err
    call advcur
spc_done:
    jp fclr

snumarg:                ; ",expr)" -> A clamped 0..255 [10C-4e3]
    call curch          ; negative -> 0, >= 256 -> $FF
    cp ','
    jp nz,b_err
    call advcur
    call eval_or
    call nums
    call ft16
    push hl             ; curch clobbers HL (cursor) [10C-4e3 fix]
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    pop hl
    bit 7,h
    jr z,sna_pos
    xor a               ; negative: 0
    ret
sna_pos:
    ld a,h
    or a
    jr z,sna_ok
    ld a,$ff            ; >= 256: clamp
    ret
sna_ok:
    ld a,l
    ret

fleft:                  ; LEFT$(s,n): keep the first n [10C-4e3]
    call sparc
    call snumarg
    ld c,a
    ld a,(SLEN)
    cp c                ; len < n: keep the whole string
    jr c,fsl_done
    ld a,c
    ld (SLEN),a
fsl_done:
    jp fss

fright:                 ; RIGHT$(s,n): keep the last n [10C-4e3]
    call sparc
    call snumarg
    ld c,a
    ld a,(SLEN)
    cp c                ; n >= len: the whole string
    jr c,fsl_done
    sub c               ; skip len-n bytes
    ld e,a
    ld d,$00
    ld hl,(SPTR)
    add hl,de
    ld (SPTR),hl
    ld a,c
    ld (SLEN),a
    jp fss

fchrl:                  ; CHR$(n): one pool byte [10C-4e3]
    call fk_paren
    call ft16
    ld a,h
    or a
    jp nz,b_err         ; negative or > 255
    ld a,l
    call spool
    ld (SPTR),hl
    ld (hl),a
    ld a,$01
    ld (SLEN),a
    jp fss

fmid:                   ; MID$(s,start[,len]) [10C-4e3]
    call sparc          ; SLEN/SPTR set; cursor at ','
    call curch
    cp ','
    jp nz,b_err
    call advcur
    call eval_or
    call nums
    call ft16
    push hl             ; start (b_err resets SP, so a parse
    call curch          ; error with these pushes live is safe)
    cp ','
    jr nz,fmi_nolen
    call advcur
    call eval_or
    call nums
    call ft16
    push hl             ; len
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    jr fmi_compute
fmi_nolen:
    cp ')'
    jp nz,b_err
    call advcur
    ld hl,$0100         ; sentinel 256: the whole tail
    push hl
fmi_compute:            ; DE = start, HL = len on entry... pop order:
    pop hl              ; len (last pushed)
    pop de              ; start
    ld a,d
    or e
    jp z,b_err          ; start 0: ours rejects (MS: ?FC) [10C-4e]
    bit 7,d
    jr nz,fms_empty     ; negative start
    ld a,d
    or a
    jr nz,fms_empty     ; start > 255: past the end
    ld a,e
    dec a               ; 0-based offset
    ld e,a
    ld d,$00
    ld a,(SLEN)
    cp e
    jr c,fms_empty      ; offset past the end
    sub e               ; A = remaining bytes
    ld c,a
    push hl             ; len
    ld hl,(SPTR)
    add hl,de
    ld (SPTR),hl
    pop hl              ; len
    bit 7,h
    jr nz,fms_empty     ; negative len: empty
    ld a,h
    or a
    jr nz,fmi_whole     ; len >= 256 (sentinel): the whole tail
    ld a,l
    cp c                ; len vs remaining
    jr c,fmi_uselen
    ld a,c              ; len >= remaining: the whole tail
fmi_uselen:
    ld (SLEN),a
    jp fss
fmi_whole:
    ld a,c
    ld (SLEN),a
    jp fss
fms_empty:
    xor a
    ld (SLEN),a
    jp fss

fval:                   ; VAL(s): leading numeric from a string [10C-4f]
    call sparc            ; string in SPTR/SLEN, cursor past ')'
    ld a,(SLEN)
    or a
    jr z,fv_zero          ; empty string: 0
    ld hl,(SPTR)
    ld b,a
fv_sk1:                  ; MS skips leading spaces [10C-4f]
    ld a,(hl)
    cp ' '
    jr nz,fv_chk
    inc hl
    djnz fv_sk1
    jp fv_zero            ; all spaces: 0
fv_chk:
    cp '-'
    jr z,fv_num
    cp '.'
    jr z,fv_num
    cp '0'
    jr c,fv_zero
    cp '9'+1
    jr nc,fv_zero
fv_num:
    ld (SPTR),hl          ; src past the skipped spaces
    ld a,b                ; remaining length
    ld (SLEN),a
    inc a                 ; +1 for the NUL [10C-4f]
    push hl               ; src
    call spool            ; HL = block, STRTOP advances, A survives
    ld (SPTR),hl          ; park the block
    dec a
    ld c,a                ; count
    pop hl                ; src
    ld de,(SPTR)
    call scopy
    ld hl,(STRTOP)
    dec hl                ; block + len
    ld (hl),$00           ; NUL terminator
    ld hl,(CURPTR)
    push hl               ; the real cursor, past ')' [4e3 lesson:
    ld hl,(SPTR)          ; b_err resets SP, so live pushes are safe]
    ld (CURPTR),hl        ; parse from the block
    call f_num            ; FACC = value; stops at the first
    pop hl                 ; non-numeric char (leading-numeric)
    ld (CURPTR),hl
    ld hl,(SPTR)
    ld (STRTOP),hl        ; roll the scratch block back [spec]
    jp fclr
fv_zero:
    call fzero
    jp fclr

fstr:                   ; STR$(expr): the printed form as a string [10C-4f]
    call fk_paren         ; "(expr)" -> FACC, cursor past ')'
    call nums
    ld a,15               ; max prf output: sign + d.dddddE+nn
    call spool            ; HL = block; A survives
    ld (SPTR),hl
    ld (CAPPTR),hl        ; capture on
    call prf              ; -> the block via putc_v
    ld hl,(CAPPTR)        ; end = block + count (read before clear)
    ld de,(SPTR)
    ld (STRTOP),hl        ; trim: STRTOP = block+count, no leak
    xor a                 ; clear carry for the 16-bit subtract
    sbc hl,de             ; HL = count
    ld a,l
    ld (SLEN),a
    ld hl,$0000
    ld (CAPPTR),hl        ; capture off
    jp fss

fink:                   ; INKEY$: non-blocking key poll [10C-4f]
    call GETKEY           ; one matrix scan, A = 0 if no key
    or a
    jp z,fms_empty        ; no key: the empty string (jp: out of jr range)
    push af
    ld a,$01
    call spool            ; HL = 1-byte block
    ld (SPTR),hl
    pop af
    ld (hl),a
    ld a,$01
    ld (SLEN),a
    jp fss

; ---------------------------------------------------------------------------
; Tier 2 [10C-5, spec in stage-10.md]: trig + LOG/EXP, DEF FN, ON..GOTO,
; TAB(/SPC(, SOUND, PSET/PRESET/POINT, USR.  Semantics are ours where MS is
; underdetermined (documented in stage-10.md).  MBF constants below use the
; standard 4-byte Microsoft Binary Format (hidden leading mantissa bit).
; ---------------------------------------------------------------------------

f2op:                     ; FOP = FACC [10C-5]
    ld hl,FACC
    ld de,FOP
    jp fmov4
op2f:                     ; FACC = FOP [10C-5]
    ld hl,FOP
    ld de,FACC
    jp fmov4

i2f:                      ; HL (signed) -> FACC [10C-5]
    bit 7,h
    jr z,i2f_abs
    call neghl
    ld a,$80
    jr i2f_go
i2f_abs:
    xor a
i2f_go:
    ld (FPRN+7),a         ; $80 = negative (idle outside f_int)
    ld a,l
    ld (FWRK),a
    ld a,h
    ld (FWRK+1),a
    xor a
    ld (FWRK+2),a
    ld (FWRK+3),a
    call fl32             ; FACC = |x|
    ld a,(FPRN+7)
    or a
    ret z
    jp fneg

; EXP(x) = e^x: k = round(x*log2e), r = x - k*ln2, e^r by Horner over
; 1/12..1/2 then 1 + r*acc, scaled by 2^k through the exponent byte [10C-5]
fexp:
    call fk_paren
    ld a,(FACC)
    or a
    jp z,fone
    call fsave            ; FTMP = x
    ld hl,c_log2e
    ld de,FOP
    call fmov4
    call fmul             ; FACC = x*log2e
    ld a,(FACC+3)
    bit 7,a
    jr z,fexp_p
    ld hl,c_mhalf
    jr fexp_h
fexp_p:
    ld hl,c_phalf
fexp_h:
    ld de,FOP
    call fmov4
    call fadd             ; FACC = x*log2e +/- 0.5
    call ft16             ; HL = k
    push hl
    call i2f              ; FACC = k
    ld hl,c_ln2
    ld de,FOP
    call fmov4
    call fmul             ; FACC = k*ln2
    call f2op             ; FOP = k*ln2
    call fload            ; FACC = x
    call fsub             ; FACC = k*ln2 - x
    call fneg             ; FACC = r = x - k*ln2
    call fsave            ; FTMP = r
    ld hl,c_expt+40       ; &1/12
    ld de,FACC
    call fmov4            ; acc = 1/12
    ld hl,c_expt+40
    ld (FPRN+5),hl        ; walking const pointer (FPRN+5 idle here)
    ld b,10               ; consts 1/11 .. 1/2
fexp_l:
    push bc
    ld de,FOP
    ld hl,FTMP
    call fmov4            ; FOP = r
    call fmul             ; FACC = acc*r
    ld hl,(FPRN+5)
    dec hl
    dec hl
    dec hl
    dec hl
    ld (FPRN+5),hl
    ld de,FOP
    call fmov4            ; FOP = const
    call fadd             ; FACC = acc*r + const
    pop bc
    djnz fexp_l
    ld de,FOP
    ld hl,FTMP
    call fmov4            ; FOP = r
    call fmul             ; FACC = acc*r
    ld hl,c_one
    ld de,FOP
    call fmov4
    call fadd             ; FACC = 1 + r*acc
    ld de,FOP
    ld hl,FTMP
    call fmov4            ; FOP = r
    call fmul             ; FACC = r*(1 + r*acc)
    ld hl,c_one
    ld de,FOP
    call fmov4
    call fadd             ; FACC = 1 + r + r^2*acc = e^r
    pop hl                ; k
    ld a,(FACC)
    add a,l               ; exponent += k (mod 256 handles the sign)
    ld (FACC),a
    ret

; LOG(x) = ln x: split x = m*2^k (m in [1,2) via exponent byte 128), then
; ln x = k*ln2 + 2*z*(1 + z^2*(1/3 + z^2*(1/5 + ...))), z = (m-1)/(m+1)
flog:
    call fk_paren
    ld a,(FACC+3)
    bit 7,a
    jp nz,b_err           ; log of a negative
    ld a,(FACC)
    or a
    jp z,b_err            ; log(0)
    ld a,(FACC)
    sub $81
    ld l,a
    sbc a,a
    ld h,a                ; HL = k = e-129, signed
    push hl
    ld a,$81
    ld (FACC),a           ; FACC = m = frac*2 in [1,2) (mantissa is [0.5,1))
    call f2op             ; FOP = m
    ld hl,c_one
    ld de,FACC
    call fmov4
    call fsub             ; FACC = m - 1
    call fsave            ; FTMP = m-1
    call op2f             ; FACC = m
    ld hl,c_one
    ld de,FOP
    call fmov4
    call fadd             ; FACC = m + 1
    ld de,FOP
    ld hl,FTMP
    call fmov4            ; FOP = m-1
    call fdiv             ; FACC = (m-1)/(m+1) = z
    call fsave            ; FTMP = z
    ld hl,c_atnt+32       ; &1/19
    ld de,FACC
    call fmov4            ; acc = 1/19
    ld hl,c_atnt+32
    ld (FPRN+5),hl
    ld b,8                ; consts 1/17 .. 1/3
flog_l:
    push bc
    call fpush            ; fs: [acc]
    call fload            ; FACC = z
    call f2op             ; FOP = z
    call fmul             ; FACC = z^2
    call f2op             ; FOP = z^2
    call fpop             ; FACC = acc
    call fmul             ; FACC = acc * z^2
    ld hl,(FPRN+5)
    dec hl
    dec hl
    dec hl
    dec hl
    ld (FPRN+5),hl
    ld de,FOP
    call fmov4            ; FOP = const
    call fadd             ; FACC = z^2*acc + const
    pop bc
    djnz flog_l
    call fpush            ; fs: [S]
    call fload            ; FACC = z
    call f2op             ; FOP = z
    call fmul             ; FACC = z^2
    call f2op             ; FOP = z^2
    call fpop             ; FACC = S
    call fmul             ; FACC = S * z^2
    ld hl,c_one
    ld de,FOP
    call fmov4
    call fadd             ; FACC = 1 + z^2*S
    call f2op             ; FOP = 1 + z^2*S
    call fload            ; FACC = z
    call fmul             ; FACC = z*(1 + z^2*S)
    ld hl,c_two
    ld de,FOP
    call fmov4
    call fmul             ; FACC = ln m
    call fsave            ; FTMP = ln m
    pop hl                ; k
    ld a,h
    or l
    jr z,flog_done
    push hl
    call i2f              ; FACC = k
    ld hl,c_ln2
    ld de,FOP
    call fmov4
    call fmul             ; FACC = k*ln2
    ld de,FOP
    ld hl,FTMP
    call fmov4            ; FOP = ln m
    call fadd             ; FACC = k*ln2 + ln m
    pop hl                ; balance
flog_done:
    ret

; SIN: reduce mod 2pi into [-pi/4, pi/4] with a sign flag, then Horner
; sin x = x*(1 - x^2*(1/6 - x^2*(1/120 - x^2*(1/5040 - x^2/362880))))
fsin:
    call fk_paren
fsin_core:                 ; preserves FTMP (callers keep values there)
    ld hl,(FTMP)
    push hl
    ld hl,(FTMP+2)
    push hl
    xor a
    ld (FPRN+7),a         ; negate flag
fsin_m:
    ld hl,c_2pi
    ld de,FOP
    call fmov4
    call fcmp             ; C set when FOP < FACC (i.e. FACC > 2pi)
    jr nc,fsin_mn
    call f2op             ; FOP = x
    ld hl,c_2pi
    ld de,FACC
    call fmov4
    call fsub             ; FACC = x - 2pi
    jr fsin_m
fsin_mn:
    ld a,(FACC+3)
    bit 7,a
    jr z,fsin_q
    ld hl,c_2pi
    ld de,FOP
    call fmov4
    call fadd             ; x + 2pi
    jr fsin_mn
fsin_q:
    ld hl,c_pi
    ld de,FOP
    call fmov4
    call fcmp
    jr nc,fsin_q2         ; x <= pi
    call f2op             ; FOP = x
    ld hl,c_pi
    ld de,FACC
    call fmov4
    call fsub             ; FACC = x - pi; sin x = -sin(x-pi)
    ld a,(FPRN+7)
    xor $01
    ld (FPRN+7),a
fsin_q2:                  ; x in (pi/2, pi]: sin x = sin(pi - x)
    ld hl,c_pi2
    ld de,FOP
    call fmov4
    call fcmp
    jr nc,fsin_t
    ld hl,c_pi
    ld de,FOP
    call fmov4
    call fsub             ; FACC = FOP - FACC = pi - x
fsin_t:                   ; x in [0, pi/2]: Horner on x^2 over 1/3!..1/15!
    call fpush            ; fs: [x]
    call f2op             ; FOP = x
    call fmul             ; FACC = x^2
    call fsave            ; FTMP = x^2 (const loads below clobber FOP)
    ld hl,c_sint+24       ; &1/15!
    ld de,FACC
    call fmov4            ; acc = 1/15!
    ld hl,c_sint+24
    ld (FPRN+5),hl
    ld b,6                ; consts 1/13! .. 1/3!
fsin_l:
    push bc
    ld hl,FTMP
    ld de,FOP
    call fmov4            ; FOP = x^2
    call fmul             ; FACC = acc * x^2 = t
    call fpush            ; fs: [x, t]
    ld hl,(FPRN+5)
    dec hl
    dec hl
    dec hl
    dec hl
    ld (FPRN+5),hl
    ld de,FOP
    call fmov4            ; FOP = const
    call fpop             ; FACC = t
    call fsub             ; FACC = FOP - FACC = const - t = new acc
    pop bc
    djnz fsin_l
    ld hl,FTMP
    ld de,FOP
    call fmov4            ; FOP = x^2
    call fmul             ; FACC = acc * x^2
    call fneg
    ld hl,c_one
    ld de,FOP
    call fmov4
    call fadd             ; FACC = 1 - x^2*acc = S
    call fsave            ; FTMP = S
    call fpop             ; FACC = x
    ld de,FOP
    ld hl,FTMP
    call fmov4            ; FOP = S
    call fmul             ; FACC = x*S = sin x
    ld a,(FPRN+7)
    or a
    jr z,fsin_rx
    call fneg
fsin_rx:
    pop hl
    ld (FTMP+2),hl
    pop hl
    ld (FTMP),hl
    ret

fcos:                     ; COS(x) = SIN(x + pi/2) [10C-5]
    call fk_paren
    ld hl,c_pi2
    ld de,FOP
    call fmov4
    call fadd
    jp fsin_core

ftan:                     ; TAN(x) = SIN(x)/COS(x) [10C-5]
    call fk_paren
    call fpush            ; fs: [x]
    call fsin_core        ; FACC = sin x
    call fsave            ; FTMP = sin x
    call fpop             ; FACC = x
    ld hl,c_pi2
    ld de,FOP
    call fmov4
    call fadd
    call fsin_core        ; FACC = cos x
    ld de,FOP
    ld hl,FTMP
    call fmov4            ; FOP = sin x
    call fdiv             ; FACC = sin/cos
    ret

; ATN(x): shrink twice via z = x/(1+sqrt(1+x^2)), Taylor on z, unscale [10C-5]
fatn:
    call fk_paren
    ld a,(FACC+3)
    ld (FPRN+7),a         ; sign bit
    and $7f
    ld (FACC+3),a         ; |x|
    xor a
    ld (FPRN+4),a         ; complement flag (FPRN+5/6 are the Horner ptr)
    ld hl,c_one
    ld de,FOP
    call fmov4
    call fcmp
    jr nc,fatn_sh         ; |x| <= 1
    ld hl,c_one
    ld de,FOP
    call fmov4
    call fdiv             ; FACC = FOP/FACC = 1/x
    ld a,$01
    ld (FPRN+4),a
fatn_sh:
    ld b,2
fatn_sl:                  ; z = x/(1+sqrt(1+x^2)); x kept on the float
    push bc               ; stack (fsqr clobbers FTMP)
    call fpush            ; fs: [x]
    call f2op             ; FOP = x
    call fmul             ; x^2
    ld hl,c_one
    ld de,FOP
    call fmov4
    call fadd             ; 1 + x^2
    call f_sqr            ; sqrt(1+x^2) (fsqr is the keyword wrapper)
    ld hl,c_one
    ld de,FOP
    call fmov4
    call fadd             ; FACC = 1 + sqrt(1+x^2)
    call fsave            ; FTMP = 1+sqrt (fsqr already ran)
    call fpop             ; FACC = x
    call f2op             ; FOP = x
    call fload            ; FACC = 1+sqrt
    call fdiv             ; FACC = FOP/FACC = z
    pop bc
    djnz fatn_sl
    call fpush            ; fs: [z]
    call f2op             ; FOP = z
    call fmul             ; FACC = z^2
    call fsave            ; FTMP = z^2 (const loads below clobber FOP)
    ld hl,c_atnt+24       ; &1/15
    ld de,FACC
    call fmov4            ; acc = 1/15
    ld hl,c_atnt+24
    ld (FPRN+5),hl
    ld b,6                ; consts 1/13 .. 1/3
fatn_l:
    push bc
    ld hl,FTMP
    ld de,FOP
    call fmov4            ; FOP = z^2
    call fmul             ; FACC = acc * z^2 = t
    call fpush            ; fs: [z, t]
    ld hl,(FPRN+5)
    dec hl
    dec hl
    dec hl
    dec hl
    ld (FPRN+5),hl
    ld de,FOP
    call fmov4            ; FOP = const
    call fpop             ; FACC = t
    call fsub             ; FACC = const - t = new acc
    pop bc
    djnz fatn_l
    ld hl,FTMP
    ld de,FOP
    call fmov4            ; FOP = z^2
    call fmul             ; FACC = acc * z^2
    call fneg
    ld hl,c_one
    ld de,FOP
    call fmov4
    call fadd             ; FACC = 1 - z^2*acc = S
    call fsave            ; FTMP = S
    call fpop             ; FACC = z
    ld de,FOP
    ld hl,FTMP
    call fmov4            ; FOP = S
    call fmul             ; FACC = z*S = atn z
    ld hl,c_four
    ld de,FOP
    call fmov4
    call fmul             ; * 4 (two shrink steps)
    ld a,(FPRN+4)
    or a
    jr z,fatn_sg
    ld hl,c_pi2
    ld de,FOP
    call fmov4
    call fsub             ; FACC = FOP - FACC = pi/2 - atn(1/x)
fatn_sg:
    ld a,(FPRN+7)
    bit 7,a
    ret z
    jp fneg

; DEF FNx(y)=expr: store fn letter, arg letter, 48-byte copy of the expr
x_def_body:
    call curch
    cp 'F'
    jp nz,b_err
    call advcur
    call curch
    cp 'N'
    jp nz,b_err
    call advcur
    call curch
    call parse_var        ; VARID = fn letter
    ld a,(VARID)
    ld (DEFNL),a
    call curch
    cp '('
    jp nz,b_err
    call advcur
    call pname               ; arg slot [C 2026-12-12]
    ld (DEFAL),a
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    call curch
    cp '='
    jp nz,b_err
    call advcur
    ld hl,(CURPTR)
    ld de,DEFBUF
    ld b,47
x_def_cp:
    ld a,(hl)
    or a
    jr z,x_def_done
    cp ':'                ; the body ends at ':' (MS) [C 2026-12-12]
    jr z,x_def_done
    ld (de),a
    inc hl
    inc de
    djnz x_def_cp
x_def_done:
    ld (CURPTR),hl        ; consume the expression text
    xor a
    ld (de),a
    jp es_next

; FNx(arg): bind the arg var, eval the stored expression, restore [10C-5]
f_fn:
    ld a,(VARID)
    push af               ; caller's VARID (x_assign stores via VARID)
    call advcur           ; past 'N'
    call curch
    call parse_var        ; VARID = fn letter
    ld a,(VARID)
    ld hl,DEFNL
    cp (hl)
    jp nz,b_err           ; undefined FN
    call curch
    cp '('
    jp nz,b_err
    call advcur
    call eval_or
    call nums             ; FACC = arg value
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    ld a,(DEFAL)
    ld (VARID),a
    call varptr           ; HL = &arg var
    push hl               ; stack: [&var] (floats must stay on top)
    ld de,FOP
    call fmov4            ; FOP = old arg value
    call fpush            ; fs: [&var, arg]
    call fpop             ; FACC = arg value
    call fsto             ; arg var = arg value
    call op2f             ; FACC = old
    call fpush            ; fs: [&var, old]
    ld hl,(CURPTR)
    push hl               ; stack: [&var, old, curptr]
    ld hl,DEFBUF
    ld (CURPTR),hl
    call eval_expr        ; FTMP is NOT safe across this (SQR/POW)
    call nums
    pop hl
    ld (CURPTR),hl        ; stack: [&var, old]
    call fsave            ; FTMP = fn result
    call fpop             ; FACC = old arg value
    pop de                ; DE = &arg var
    ld hl,FACC
    call fmov4            ; arg var = old value
    call fload            ; FACC = fn result
    pop af
    ld (VARID),a          ; restore the caller's target letter
    jp fclr

; ON expr GOTO n1,n2,... : n-th line number; n < 1 or past the list is
; ?SYNTAX (ours; MS says Illegal function call) [10C-5]
x_on_body:
    call eval_or
    call nums
    call ft16             ; HL = n
    push hl
    call skipsp
    call curch
    cp 'G'
    jp nz,b_err
    call advcur
    call curch
    cp 'O'
    jp nz,b_err
    call advcur
    call curch
    cp 'T'
    jp nz,b_err
    call advcur
    call curch
    cp 'O'
    jp nz,b_err
    call advcur
    pop hl                ; n
    ld a,h
    or l
    jp z,b_err            ; ON 0
    dec hl                ; entries to skip
    push hl
x_on_skip:                ; counter lives on the stack (ft16 clobbers HL)
    pop hl
    ld a,h
    or l
    jr z,x_on_go
    push hl
    call skipsp
    call f_num
    call ft16
    call skipsp
    ld a,','
    call chkch
    jp nz,b_err
    pop hl
    dec hl
    push hl
    jr x_on_skip
x_on_go:
    call skipsp
    call f_num
    call ft16             ; HL = target line
    ld a,h
    or l
    jp z,b_err
    ld (GTARG),hl
x_on_tail:                ; discard the rest of the list
    call skipsp
    call curch
    cp ','
    jr nz,x_on_end
    call advcur
    call skipsp
    call f_num
    call ft16
    jr x_on_tail
x_on_end:
    call curch
    or a
    jp nz,b_err
    jp es_next

; SOUND pitch,dur: AY-3-8910 channel A tone via ports $F7 (select) / $F6
; (data); dur is accepted but the tone stays on [10C-5, ours]
x_sound_body:
; SOUND(duration,period) [C 2026-12-12, release listings]: the base
; Aquarius has no AY (that is the Mini Expander), so SOUND drives the
; 1-bit speaker on port $FC: `duration` square-wave cycles, each half
; `period` delay-loop counts.  Blocking, like the stock machine.  The
; parentheses are optional.  (Was: AY channel A left sounding.)
    call curch
    cp '('
    push af               ; Z: parenthesised
    jr nz,xs_np
    call advcur
xs_np:
    call eval_or
    call nums
    call ft16u            ; duration (cycles)
    push hl
    call skipsp
    ld a,','
    call chkch
    jp nz,b_err
    call eval_or
    call nums
    call ft16u            ; period
    ex de,hl              ; DE = period
    pop bc                ; BC = cycles
    pop af
    jr nz,xs_go
    push bc
    push de
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    pop de
    pop bc
xs_go:
    ld a,d
    or e
    jp z,es_next          ; period 0: silence
xs_cyc:
    ld a,b
    or c
    jp z,es_next
    ld a,$01
    out ($fc),a
    call xs_wait
    xor a
    out ($fc),a
    call xs_wait
    dec bc
    jr xs_cyc
xs_wait:                  ; DE loop counts; DE kept
    push de
xs_w:
    dec de
    ld a,d
    or e
    jr nz,xs_w
    pop de
    ret

; PSET/PRESET(x,y) [C 2026-12-12, release listings]: the Aquarius 80 x 72
; grid, 2 x 3 pixels per character cell, drawn with the chargen's
; mosaic codes $A0-$BF/$E0-$FF (bits 5 and 7 set; bit 0 top-left, 1
; top-right, 2 middle-left, 3 middle-right, 4 bottom-left, 6
; bottom-right).  A cell that holds a non-mosaic character is taken as
; empty ($A0) first.  (Was: an 80 x 24 grid ORing raw bits into the
; character code, which drew punctuation.)
x_pset_body:
    call pp_cell          ; HL = &cell, C = mask, A = mosaic code
    or c
    ld (hl),a
    jp es_next
x_preset_body:
    call pp_cell
    ld b,a
    ld a,c
    cpl
    and b
    ld (hl),a
    jp es_next

; pp_cell: "(x,y)" at the cursor -> HL = &cell, C = pixel mask, A =
; the cell's mosaic code (non-mosaic characters read as $A0)
pp_cell:
    call curch
    cp '('
    jp nz,b_err
    call advcur
    call eval_or
    call nums
    call ft16u            ; x
    ld a,h
    or a
    jp nz,b_err
    ld a,l
    cp 80
    jp nc,b_err
    push hl
    call skipsp
    ld a,','
    call chkch
    jp nz,b_err
    call eval_or
    call nums
    call ft16u            ; y
    ld a,h
    or a
    jp nz,b_err
    ld a,l
    cp 72
    jp nc,b_err
    push hl
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    pop bc                ; C = y
    ld b,$00              ; B = row (y / 3), C = y mod 3
pp_div:
    ld a,c
    cp 3
    jr c,pp_dd
    sub 3
    ld c,a
    inc b
    jr pp_div
pp_dd:
    ld a,c
    add a,a               ; 2 * (y mod 3)
    pop de                ; E = x
    ld c,a
    ld a,e
    and $01
    add a,c               ; A = pixel index 0..5
    push de
    ld e,a
    ld d,$00
    ld hl,pp_masks
    add hl,de
    ld c,(hl)             ; C = mask
    pop de
    srl e                 ; E = x / 2
    ld hl,$3000
    ld a,b
    or a
pp_row:
    jr z,pp_rd
    push de
    ld de,40
    add hl,de
    pop de
    dec b
    jr pp_row
pp_rd:
    ld d,$00
    add hl,de             ; HL = &cell
    ld a,(hl)
    ld b,a
    and $a0
    cp $a0
    ld a,b
    ret z                 ; already a mosaic code
    ld a,$a0
    ret
pp_masks:
    db $01,$02,$04,$08,$10,$40

; POINT(x,y): -1 when the pixel is set, 0 otherwise [10C-5]
fpoint:
    call skipsp
    call pp_cell
    and c
    jr z,fpoint_0
    ld hl,c_mone          ; POINT set: -1 (MS convention)
    ld de,FACC
    call fmov4
    ret
fpoint_0:
    call fzero
    ret

; USR(addr): call the ML routine at addr; it returns its result in FACC
fusr:
    call fk_paren
    call ft16u
    ld de,usr_ret
    push de
    push hl
    ret                   ; jp (hl), with usr_ret beneath on the stack
usr_ret:
    ret

; TAB(n)/SPC(n) as PRINT items [10C-5]
kwt_pr:
    db 4
    dw kws_tab_p, pr_tab
    db 4
    dw kws_spc_p, pr_spc
    db 0

pr_tab:                   ; TAB(n): spaces up to column n (CURCOL $3881);
    call eval_or          ; n <= current column prints a newline (MS)
    call nums
    call ft16u
    ld a,l                ; save n: advcur clobbers HL
    push af
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    pop af
    ld hl,$3881
    ld c,(hl)
    sub c                 ; A = n - col
    jr c,pr_tab_nl
    jp z,pr_sep
    ld b,a
pr_tab_l:
    ld a,' '
    call putcb
    djnz pr_tab_l
    jp pr_sep
pr_tab_nl:
    call NEWLINE
    jp pr_sep

pr_spc:                   ; SPC(n): n spaces
    call eval_or
    call nums
    call ft16u
    ld a,l                ; save n: advcur clobbers HL
    push af
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    pop af
    or a
    jp z,pr_sep
    ld b,a
pr_spc_l:
    ld a,' '
    call putcb
    djnz pr_spc_l
    jp pr_sep

; MBF constants [10C-5]
c_one:   db $81,$00,$00,$00
c_two:   db $82,$00,$00,$00
c_four:  db $83,$00,$00,$00
c_phalf: db $80,$00,$00,$00
c_mhalf: db $80,$00,$00,$80
c_ln2:   db $80,$18,$72,$31
c_log2e: db $81,$3b,$aa,$38
c_pi:    db $82,$db,$0f,$49
c_pi2:   db $81,$db,$0f,$49
c_pi4:   db $80,$db,$0f,$49
c_2pi:   db $83,$db,$0f,$49
c_mone:  db $81,$00,$00,$80
c_expt:                   ; 1/2! .. 1/12!, ascending; Horner starts at +40
    db $80,$00,$00,$00
    db $7e,$ab,$aa,$2a
    db $7c,$ab,$aa,$2a
    db $7a,$89,$88,$08
    db $77,$61,$0b,$36
    db $74,$01,$0d,$50
    db $71,$01,$0d,$50
    db $6e,$1d,$ef,$38
    db $6b,$7e,$f2,$13
    db $67,$2b,$32,$57
    db $64,$c7,$76,$0f
c_sint:                   ; 1/3! .. 1/15!, ascending; Horner starts at +24
    db $7e,$ab,$aa,$2a
    db $7a,$89,$88,$08
    db $74,$01,$0d,$50
    db $6e,$1d,$ef,$38
    db $67,$2b,$32,$57
    db $60,$31,$92,$30
    db $58,$9f,$3f,$57
c_atnt:                   ; 1/3 .. 1/19 odd, ascending; Horner starts at +32/+24
    db $7f,$ab,$aa,$2a
    db $7e,$cd,$cc,$4c
    db $7e,$25,$49,$12
    db $7d,$39,$8e,$63
    db $7d,$8c,$2e,$3a
    db $7d,$d9,$89,$1d
    db $7d,$89,$88,$08
    db $7c,$f1,$f0,$70
    db $7c,$36,$94,$57

putc_v:                 ; PUTC with optional STR$ capture [10C-4f]
    push af
    push hl
    ld hl,(CAPPTR)
    ld a,h
    or l
    jr z,putc_v_pass
    ex (sp),hl            ; keep CAPPTR on the stack; drop the
    pop hl                 ; caller's HL (putc_v owns HL here)
    pop af                 ; A = the char
    ld (hl),a
    inc hl
    ld (CAPPTR),hl
    ret
putc_v_pass:
    pop hl
    pop af
    cp $0b                ; CHR$(11) clears the screen, as on the
    jp z,CLS              ; stock machine [C 2026-12-12]
    jp PUTC

; kwt_fn: function keywords -> handlers [10C-4e]
kwt_fn:
    db 3
    dw kws_int, fint
    db 3
    dw kws_abs, fabs
    db 3
    dw kws_sgn, fsgn
    db 3
    dw kws_sqr, fsqr
    db 3
    dw kws_rnd, frnd
    db 4
    dw kws_peek, fpeek
    db 3
    dw kws_len, flen
    db 3
    dw kws_asc, fasc
    db 5
    dw kws_left_d, fleft
    db 6
    dw kws_right_d, fright
    db 4
    dw kws_chr_d, fchrl
    db 4
    dw kws_mid_d, fmid
    db 3
    dw kws_val, fval
    db 4
    dw kws_str_d, fstr
    db 6
    dw kws_inkey_d, fink
    db 3
    dw kws_sin, fsin
    db 3
    dw kws_cos, fcos
    db 3
    dw kws_tan, ftan
    db 3
    dw kws_atn, fatn
    db 3
    dw kws_log, flog
    db 3
    dw kws_exp, fexp
    db 3
    dw kws_usr, fusr
    db 5
    dw kws_point, fpoint
    db 0

fint:
    call fk_paren
    jp f_int
fabs:
    call fk_paren
    ld a,(FACC+3)
    and $7f                ; clear the sign bit: |x|
    ld (FACC+3),a
    ret
fsgn:
    call fk_paren
    jp f_sgn
fsqr:
    call fk_paren
    jp f_sqr
frnd:
    call curch
    cp '('
    jr z,frnd_arg
    call rnd_next           ; bare RND advances the LCG
    ret
frnd_arg:
    call advcur
    call eval_or
    call nums               ; RND takes a numeric argument [10C-4e]
    call curch
    cp ')'
    jp nz,b_err
    call advcur
    ld a,(FACC)
    or a
    jr z,fk_rnd_zero
    call ft16               ; HL = n (signed word)
    bit 7,h
    jr nz,fk_rnd_neg
    call rnd_next           ; n > 0: advance
    ret
fk_rnd_neg:
    ld (RNDSEED),hl         ; n < 0: reseed with the word, then advance
    call rnd_next
    ret
fk_rnd_zero:
    ld hl,RNDLAST           ; RND(0): repeat the last value
    ld de,FACC
    call fmov4
    ret
; PEEK(addr): a full expression; unsigned 16-bit address [10C-4c]
fpeek:
    call fk_paren
    call ft16u
    ld a,(hl)
    ld l,a
    ld h,$00
    jp fl16

fk_paren:                   ; parse "(expr)" after a keyword; reuses
    call skipsp             ; f_paren, which expects to sit on the '('
    call csd
    cp '('
    jp nz,b_err
    call f_paren
    ld a,(STRFL)            ; function arguments are numeric [10C-4e]
    or a
    ret z
    jp b_err

; f_int: FACC = floor(x); ft32 truncates toward zero, so a negative
; non-integer needs one more decrement.  fl32 is positive-only, so a
; negative x works on |x| and re-applies the sign; the sign travels
; in FPRN+7 (idle in expressions).  [10C-4b]
f_int:
    ld a,(FACC)
    or a
    ret z
    call fsave              ; FTMP = x
    ld a,(FACC+3)
    and $80
    ld (FPRN+7),a           ; sign stash: 0 or $80
    jr z,fi_abs
    call fneg               ; work on |x|
fi_abs:
    call ft32               ; DE:HL = trunc(|x|)
    ld (FWRK),hl
    ld (FWRK+2),de
    call fl32               ; FACC = trunc(|x|); FWRK keeps trunc
    ld a,(FPRN+7)
    or a
    call nz,fneg            ; FACC = trunc(x), signed
    call mv_to
    call fcmp               ; Z iff x is integral (fcmp leaves FWRK
    ret z                   ; alone; fsub would have destroyed it)
    ld a,(FPRN+7)
    or a
    ret z                   ; positive: floor = trunc
    ld hl,fi_mone           ; negative fractional: FACC already holds
    ld de,FOP               ; the signed trunc, and fl32 is not
    call fmov4              ; idempotent (it consumes FWRK), so just
    call fadd               ; add -1: FACC = trunc - 1
    ret

fi_mone:                    ; -1.0 [exp][m0][m1][m2|sign]
    db $81,$00,$00,$80

; f_sgn: FACC = -1 / 0 / 1 by the sign of FACC [10C-4b]
f_sgn:
    ld a,(FACC)
    or a
    ret z
    ld a,(FACC+3)
    bit 7,a
    jr nz,fs_neg
    call fone
    ret
fs_neg:
    ld hl,fi_mone
    ld de,FACC
    jp fmov4

; f_sqr: Newton iteration; g0 = 2^ceil((e+128)/2 - 129) with a pure
; power-of-two mantissa lands within a factor of two of sqrt(x), so
; 12 fixed iterations converge [10C-4b]
f_sqr:
    ld a,(FACC)
    or a
    ret z                   ; SQR(0) = 0
    ld a,(FACC+3)
    bit 7,a
    jp nz,b_err             ; negative: ?SYNTAX
    call fsave              ; FTMP = x
    ld a,(FTMP)             ; g0 exp = 64 + e/2 (+1 when e odd)
    srl a
    adc a,$40
    ld (FACC),a             ; g0 = 2^(g0exp-152), mantissa 1/2
    xor a
    ld (FACC+1),a
    ld (FACC+2),a
    ld (FACC+3),a
    ld b,$0c                ; 12 iterations
fs1:
    push bc
    call fpush              ; stack: g
    call mv_to
    call fdiv               ; FACC = x/g
    call fpopde             ; FOP = g
    call fadd               ; FACC = x/g + g
    ld a,(FACC)
    dec a
    ld (FACC),a             ; halve: next g
    pop bc
    djnz fs1
    ret

; fpow: FACC = x^n, FOP = x; n truncated to a signed 16-bit word
; (|n| >= 32768 -> ?SYNTAX via ft16); repeated squaring with the
; running exponent in FPRN+4/5 and the invert flag in FPRN+7, both
; idle outside prf [10C-4b]
fpow:
    call ft16               ; HL = n; FOP = x survives
    ld b,h
    ld c,l
    ld a,(FOP)
    or a
    jr nz,fw_xok
    ld a,b                  ; x = 0: 0^0 = 1, 0^n>0 = 0, 0^n<0 error
    or c
    jr z,fw_xzero0
    bit 7,b
    jp nz,b_err             ; 0^-n: ?SYNTAX [10C-4b]
    call fzero
    ret
fw_xzero0:
    jp fone
fw_xok:
    ld hl,FOP
    ld de,FTMP
    call fmov4              ; base = x
    ld hl,fw_one_c
    ld de,FPRN
    call fmov4              ; result = 1.0
    bit 7,b
    jr z,fw_pos
    ld a,c                  ; n < 0: |n| = -n, invert at the end
    cpl
    ld c,a
    ld a,b
    cpl
    ld b,a
    inc bc
    ld a,$01
    ld (FPRN+7),a
    jr fw_stash
fw_pos:
    xor a
    ld (FPRN+7),a
fw_stash:
    ld a,b
    ld (FPRN+5),a
    ld a,c
    ld (FPRN+4),a
fw_loop:
    ld a,(FPRN+4)
    ld b,a
    ld a,(FPRN+5)
    or b
    jr z,fw_end             ; exponent exhausted
    ld a,(FPRN+4)
    bit 0,a
    jr z,fw_even
    call mv_to
    call mv_pa
    call fmul
    ld hl,FACC
    ld de,FPRN
    call fmov4              ; result = result * base
fw_even:
    call mv_to
    call mv_ta
    call fmul               ; base = base * base
    call mv_at
    ld a,(FPRN+5)           ; n >>= 1 (16-bit)
    srl a
    ld (FPRN+5),a
    ld a,(FPRN+4)
    rra
    ld (FPRN+4),a
    jr fw_loop
fw_end:
    call mv_pa
    ld a,(FPRN+7)
    or a
    ret z
    ld hl,fw_one_c
    ld de,FOP
    call fmov4              ; n < 0: FACC = 1/result
    call fdiv
    ret

fw_one_c:                    ; 1.0
    db $81,$00,$00,$00

; rnd_lcg: BC = seed -> HL = (seed*25173 + 13849) mod 2^16; shift-add
; keeps the product exact in a word where the float path would round
; (seed*25173 exceeds the 24-bit mantissa) [10C-4b]
rnd_lcg:
    ld hl,$0000             ; accumulator
    ld de,$6255             ; addend = 25173 << 0
    ld a,$10
rl1:
    bit 0,c
    jr z,rl2
    add hl,de
rl2:
    srl b                   ; seed >>= 1
    rr c
    ex de,hl
    add hl,hl               ; addend <<= 1
    ex de,hl
    dec a
    jr nz,rl1
    ld de,$3619             ; + 13849 (was mistyped $3629)
    add hl,de
    ret

; rnd_next: advance the LCG, FACC = seed/2^16 in [0,1); store the
; value in RNDLAST for RND(0) [10C-4b]
rnd_next:
    ld hl,(RNDSEED)
    ld b,h                  ; rnd_lcg takes its seed in BC (HL would
    ld c,l                  ; be clobbered as the accumulator) [10C-4b]
    call rnd_lcg
    ld (RNDSEED),hl
    ld a,h
    or l
    jp z,fzero
    call fl16               ; FACC = seed
    ld a,(FACC)
    sub $10
    ld (FACC),a            ; / 2^16
    ld hl,FACC
    ld de,RNDLAST
    jp fmov4

f_num:                      ; literal [digits][. digits] -> FACC
                            ; (positive; unary minus is f_neg's job)
                            ; [10C-4c] float accumulator: FACC =
                            ; FACC*10 + digit per digit, exact below
                            ; 2^24 and round-to-nearest beyond it
                            ; (MS-style literal parsing), ?SYNTAX at
                            ; 2^30 (exp >= $A1, ours); the fraction
                            ; divides by 10 per post-point digit
                            ; (f_n3).  Flags in
                            ; FPRN+4 (seen digit; fpow scratch, idle),
                            ; FPRN+5 (seen point), FPRN+6 (count).
    call fzero
    xor a
    ld (FPRN+4),a
    ld (FPRN+5),a
    ld (FPRN+6),a
    ld (FPRN+7),a          ; decimal exponent (E part) [C 2026-12-13]
f_num_entry:               ; [10C-4f] a leading '-' negates the result
    call csd               ; (VAL); expression literals never reach
    cp '-'                 ; f_num on a '-', so this is VAL-only
    jr nz,f_n1
    call advcur
    call f_num
    jp fneg
f_n1:
    call csd
    sub '0'
    jp c,f_nchk
    cp $0a
    jp nc,f_nchk
    push af                 ; the digit rides in A (fmul/fadd clobber
                            ; DE) [10C-4e2]
    call mv_at
    call mv_ca
    call mv_to
    call fmul               ; FACC = val * 10
    call mv_at
    pop af
    ld l,a
    ld h,$00
    call fl16               ; FACC = digit (fl16 clobbers B only)
    call mv_to
    call fadd               ; FACC = product + digit
    ld a,(FACC)
    cp $a1
    jp nc,b_err             ; past 2^30: literal too large [ours]
    ld hl,(CURPTR)
    call advcur
    ld a,$01
    ld (FPRN+4),a
    ld a,(FPRN+5)
    or a
    jp z,f_n1
    ld a,(FPRN+6)
    inc a
    ld (FPRN+6),a
    jp f_n1
f_nchk:
    call csd
    cp '.'
    jp nz,f_nend
    ld a,(FPRN+5)
    or a
    jp nz,f_nend
    call advcur
    ld a,$01
    ld (FPRN+5),a
    jp f_n1
f_nend:
    ld a,(FPRN+4)
    or a
    jp z,b_err             ; no digits at all
    ; [C 2026-12-13] gate 2: an exponent part E[+|-]digits, as the S2
    ; oracle reads 1E10 and 1E-5.  An E not followed by a digit is
    ; left alone (it starts a name).
    call csd
    cp 'E'
    jr nz,f_nsc
    inc hl
    ld a,(hl)
    ld b,$00                ; exponent sign
    cp '+'
    jr z,f_ne1
    cp '-'
    jr nz,f_ne2
    inc b
f_ne1:
    inc hl
    ld a,(hl)
f_ne2:
    sub '0'
    jr c,f_nsc
    cp $0a
    jr nc,f_nsc
    ld c,$00                ; exponent value
f_ne3:
    ld a,(hl)
    sub '0'
    jr c,f_ne4
    cp $0a
    jr nc,f_ne4
    ld d,a
    ld a,c
    cp $0d
    jr nc,f_ne3c            ; past 2 digits' worth: hold (overflows anyway)
    add a,a
    ld e,a
    add a,a
    add a,a
    add a,e
    add a,d
    ld c,a                  ; C = C*10 + digit
f_ne3c:
    inc hl
    jr f_ne3
f_ne4:
    ld (CURPTR),hl
    ld a,c
    dec b
    jr nz,f_ne5
    cpl
    inc a                   ; (NEG; asm.py has no NEG)
f_ne5:
    ld (FPRN+7),a
f_nsc:                      ; scale by 10^(E - fraction digits)
    call f_net
    jp z,fclr               ; numeric literal [10C-4e]
    call fsc10
    jp fclr                 ; numeric literal [10C-4e]
; fsc10 [C 2026-12-13]: FACC *= 10^C (B = 0) or /= 10^C (B = 1), C > 0.
; 10^C is built exactly (through 10^10) and applied in ONE multiply or
; divide, so the result is rounded once, not once per digit.
fsc10:
    push bc
    call fpush              ; the value (clobbers BC/DE/HL)
    ld hl,$0006             ; [ret-of-fpush gone] SP: lo, hi, bc
    add hl,sp
    dec hl
    dec hl
    ld c,(hl)
    inc hl
    ld b,(hl)               ; BC back from under the float
    push bc
    ld hl,pf_cone
    ld de,FACC
    call fmov4              ; FACC = 1
    pop bc
fs_l:                       ; FACC = 10^C; fmul clobbers BC and the
    push bc                 ; FPRN scratch, so the count rides the stack
    call mv_co
    call fmul
    pop bc
    dec c
    jr nz,fs_l
    ld a,b                  ; direction
    pop bc                  ; FOP = the pushed value
    pop de
    ld (FOP),bc
    ld (FOP+2),de
    pop bc                  ; the saved BC
    or a
    jp z,fmul               ; value * 10^C
    jp fdiv                 ; value / 10^C
f_net:                      ; A = C = |E - digits|, B = 1 if negative;
    ld a,(FPRN+6)           ; Z when zero
    ld b,a
    ld a,(FPRN+7)
    sub b
    ld b,$00
    bit 7,a
    jr z,f_nt1
    cpl
    inc a                   ; (NEG; asm.py has no NEG)
    inc b
f_nt1:
    ld c,a
    or a
    ret

; ---------------------------------------------------------------------------
; boolean layers [S/C 2026-11-30, 10C-4b]: MS precedence
;   OR < AND < NOT < relops < +- < */ < ^
; Comparisons yield -1/0 (er_true); AND/OR/NOT are 16-bit
; two's-complement BITWISE on ft16 of each operand (|v| >= 2^15 is
; ?SYNTAX via ft16), the word converted back signed by fl16s.  NOT
; is right-associative, AND/OR chain left-associatively like the
; +- layer.  [C 2026-11-30]
; ---------------------------------------------------------------------------
eval_or:
    call eval_and
eo_loop:
    call fpush
    call curch
    cp 'O'
    jr nz,eo_ret
    inc hl
    ld a,(hl)
    cp 'R'
    jr nz,eo_ret
    inc hl
    ld (CURPTR),hl          ; consume OR
    call eval_and           ; FACC = right
    call fpopde             ; FOP = left (loop level: fpopde pops its
                            ; own return, so it must sit at the loop
                            ; frame, not inside a helper) [10C-4b]
    call bw_words           ; HL = left word, DE = right word
    call bw_or
    call fl16s
    jr eo_loop
eo_ret:
    call fpop
    ret

eval_and:
    call eval_not
ea_loop:
    call fpush
    call curch
    cp 'A'
    jr nz,ea_ret
    inc hl
    ld a,(hl)
    cp 'N'
    jr nz,ea_ret
    inc hl
    ld a,(hl)
    cp 'D'
    jr nz,ea_ret
    inc hl
    ld (CURPTR),hl          ; consume AND
    call eval_not           ; FACC = right
    call fpopde             ; FOP = left (loop level, see eo_loop)
    call bw_words           ; HL = left word, DE = right word
    call bw_and
    call fl16s
    jr ea_loop
ea_ret:
    call fpop
    ret

eval_not:                   ; NOT is right-associative and prefix-only
    call curch
    cp 'N'
    jr nz,en_rel
    inc hl
    ld a,(hl)
    cp 'O'
    jr nz,en_rel
    inc hl
    ld a,(hl)
    cp 'T'
    jr nz,en_rel
    inc hl
    ld (CURPTR),hl          ; consume NOT
    call eval_not
    call ft16               ; HL = operand word
    ld a,h
    cpl
    ld h,a
    ld a,l
    cpl
    ld l,a                  ; word complement = bitwise NOT
    call fl16s
    ret
en_rel:
    jp eval_rel

; bw_words: shared bitwise-chain conversion; on entry FACC = right
; and FOP = left (both floats).  Returns HL = left word, DE = right
; word.  [C 2026-11-30, 10C-4b]
bw_words:
    call ft16
    push hl                 ; right word
    call mv_oa
    call ft16               ; HL = left word
    pop de                  ; DE = right word
    ret

; bw_and / bw_or: HL = HL AND/OR DE, byte-wise [10C-4b]
bw_and:
    ld a,h
    and d
    ld h,a
    ld a,l
    and e
    ld l,a
    ret
bw_or:
    ld a,h
    or d
    ld h,a
    ld a,l
    or e
    ld l,a
    ret

; fl16s: signed HL -> FACC (boolean results carry bit 15);
; unsigned conversion would turn -1 into 65535 [10C-4b]
fl16s:
    bit 7,h
    jp z,fl16               ; fl16 sits far below now [10C-4b]
    push hl
    call neghl
    call fl16
    call fneg
    pop hl
    ret

; ---------------------------------------------------------------------------
; relations: expr [relop expr]; true = -1.0 (MS), false = 0.0; no relop
; means the value itself is the condition (nonzero = true)
; [C 2026-11-30, 10C-4a; -1 result 10C-4b]
; ---------------------------------------------------------------------------
eval_rel:
    call eval_expr
    call fpush             ; the left operand; arms fpopde it
    ld a,(STRFL)           ; left type [10C-4e]
    ld (SAVSTF),a
    or a
    jr z,er_numl
    ld a,(SLEN)
    ld c,a
    ld b,$00
    push bc                 ; left len as a word (fpopde pairs)
    ld hl,(SPTR)
    push hl                 ; left ptr
er_numl:
    call curch
    cp '<'
    jr z,er_lt
    cp '>'
    jr z,er_gt
    cp '='
    jr z,er_eq
    call fpop
    ld a,(SAVSTF)           ; no relop: a string value passes through
    or a                    ; as itself (PRINT A$) [10C-4e]
    ret z
    pop bc                  ; drop the pushed descriptor
    pop de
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
    call advcur
    jr er_r_le
er_ne:
    call advcur
    jr er_r_ne
er_gt:
    inc hl
    ld a,(hl)
    cp '='
    jr z,er_ge
    ld (CURPTR),hl          ; HL is already past '>'
    jr er_r_gt
er_ge:
    call advcur
    jr er_r_ge
er_eq:
    call advcur
    jr er_r_eq
er_r_lt:
    call er_do
    jr c,er_true
    jr er_false
er_r_le:
    call er_do
    jr c,er_true
    jr z,er_true
    jr er_false
er_r_eq:
    call er_do
    jr z,er_true
    jr er_false
er_r_ne:
    call er_do
    jr z,er_false
    jr er_true
er_r_ge:
    call er_do
    jr c,er_false
    jr er_true
er_r_gt:
    call er_do
    jr c,er_false
    jr z,er_false
    jr er_true
; er_do [10C-4e]: shared relop tail: right expr -> FACC, left -> FOP,
; compare.  Entered by "call er_do" with the left operand's fpush'd
; float on top of the stack, so the return address sits ABOVE the
; float: shuffle it below, then fcmp's ret carries the flags straight
; back to the arm's continuation.
er_do:
    pop hl                ; the arm's continuation
    pop bc                ; left float, word 0
    pop de                ; left float, word 1
    push hl               ; continuation goes below the float
    push de
    push bc
    ld a,(SAVSTF)         ; stash the left type: the right side's
    ld (SAVST2),a         ; own eval chain rewrites SAVSTF [10C-4e]
    call eval_expr
    call fpopde           ; FOP = left (ptr/len words for strings)
    jp rel_cmp

rel_cmp:                ; fcmp for numbers, stcmp for strings [10C-4e]
    ld a,(STRFL)          ; right type
    or a
    jr nz,rel_sr
    ld a,(SAVST2)        ; left type
    or a
    jp nz,b_err          ; number rel string
    jp fcmp
rel_sr:
    ld a,(SAVST2)
    or a
    jp z,b_err           ; string rel number
    pop hl               ; the arm's continuation [10C-4e2 fix]
    pop af               ; drop the fpushed placeholder FACC
    pop af
    push hl
    ld a,(FOP+2)         ; left len (a word, pushed as such)
    ld hl,(FOP)          ; left ptr
    jp stcmp

er_true:
    call fone               ; comparisons yield -1.0, MS style [10C-4b]
    call fneg
    jp fclr                ; numeric result [10C-4e]
er_false:
    call fzero             ; the re-port lost this: a false comparison
    jp fclr                ; printed the right operand [10C-4e2 fix]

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
    call putcb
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
; MBF float core [C 2026-11-30, 10C-4a].  A float in RAM is
; [exp][m0][m1][m2|sign]: exponent excess-128, sign = bit 7 of the
; third mantissa byte, 23 stored mantissa bits with an implicit
; leading 1 at the 0.5 weight (normalized 0.5 <= m < 1), exp 0 =
; exact zero.  value = M24 * 2^(exp-152), M24 = 2^23 | stored bits.
; All routines clobber AF,BC,DE,HL.  (FACC,FOP) carry (right,left):
; fadd FACC+FOP, fsub FOP-FACC, fmul FACC*FOP, fdiv FOP/FACC, so
; fpopde delivers the left operand naturally.  Division by zero and
; raw exponent $FF are ?SYNTAX [S]; same-sign subtract cannot
; overflow, fcmp is non-destructive.
; ---------------------------------------------------------------------------

;
; shared tails [C 2026-12-01, 10C-4e2 compaction pass 4]
; ---------------------------------------------------------------------------
putcb:                  ; PUTC with BC preserved [10C-4e2]
    push bc              ; through putc_v: STR$ capture [10C-4f]
    call putc_v
    pop bc
    ret
csdown:                 ; HL = CSPTR - FRAMESZ (one frame down),
    ld hl,(CSPTR)         ; flags as sbc [10C-4e2]
    ld de,FRAMESZ
    or a
    sbc hl,de
    ret
csd:                    ; HL = cursor, A = char at it (no skip) [10C-4e2]
    ld hl,(CURPTR)
    ld a,(hl)
    ret
mv_co:                  ; FOP = 10.0 [10C-4e2]
    ld hl,pf_cten
    ld de,FOP
    jp fmov4
tmadv:                  ; advance the TMPCUR record cursor [10C-4e2]
    ld hl,(TMPCUR)
    inc hl
    ld (TMPCUR),hl
    ret
advcur:                 ; HL = cursor: advance it one char [10C-4e2]
    inc hl
    ld (CURPTR),hl
    ret
mv_to:                  ; FOP = FTMP [10C-4e2]
    ld hl,FTMP
    ld de,FOP
    jp fmov4
mv_at:                  ; FTMP = FACC [10C-4e2]
    ld hl,FACC
    ld de,FTMP
    jp fmov4
mv_ca:                  ; FACC = 10.0 [10C-4e2]
    ld hl,pf_cten
    ld de,FACC
    jp fmov4
mv_pa:                  ; FACC = FPRN [10C-4e2]
    ld hl,FPRN
    ld de,FACC
    jp fmov4
mv_oa:                  ; FACC = FOP [10C-4e2]
    ld hl,FOP
    ld de,FACC
    jp fmov4
mv_ta:                  ; FACC = FTMP [10C-4e2]
    ld hl,FTMP
    ld de,FACC
    jp fmov4

fmov4:
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    ld a,(hl)
    ld (de),a
    ret

fsave:                  ; FACC -> FTMP
    call mv_at
    ret

fload:                  ; FTMP -> FACC
    call mv_ta
    ret

fzero:                  ; FACC = 0
    xor a
    ld (FACC),a
    ld (FACC+1),a
    ld (FACC+2),a
    ld (FACC+3),a
    ret

fone:                   ; FACC = 1.0
    xor a
    ld (FACC+1),a
    ld (FACC+2),a
    ld a,$81
    ld (FACC),a
    xor a
    ld (FACC+3),a
    ret

fneg:                  ; FACC = -FACC (zero stays zero)
    ld a,(FACC+3)
    xor $80
    ld (FACC+3),a
    ret

fpush:                 ; push FACC below the return address:
                        ; after return, [SP] = lo word, [SP+2] = hi
    pop hl               ; our return address
    ld bc,(FACC)         ; lo word
    ld de,(FACC+2)       ; hi word
    push de
    push bc
    push hl
    ret

fpop:                  ; FACC = pop; consumes the pushed float
    pop hl               ; return address
    pop bc               ; lo word
    pop de               ; hi word
    ld (FACC),bc
    ld (FACC+2),de
    jp (hl)

fpopde:                ; FOP = pop; FACC untouched
    pop hl
    pop bc               ; lo word
    pop de               ; hi word
    ld (FOP),bc
    ld (FOP+2),de
    jp (hl)

fsto:                 ; FACC -> the VARID variable [10C-4d]
    ld a,(VARID)
    call varptr
    ex de,hl
    ld hl,FACC
    jp fmov4

parse_var:             ; var name at cursor -> VARID; cursor past [10C-4d]
    call pname
    ld (VARID),a
    ret
; pname [C 2026-12-12]: MS names -- a letter, then letters/digits, two
; significant; a name ends where a reserved word starts, so FORI=ATOB
; reads A.  Kind from the next char: '$' string, '(' array, else
; numeric.  Interns (c1,c2) into that kind's table: A = slot.  VARID
; is NOT touched: f_var runs inside assignment RHS/subscripts, where
; VARID still holds the target.
pname:
    call curch
    cp 'A'
    jp c,b_err
    cp 'Z'+1
    jp nc,b_err
    ld (VNAME),a
    xor a
    ld (VNAME+1),a
    inc hl
pn_l:
    call isresv            ; Z: a reserved word starts here
    jr z,pn_end
    ld a,(hl)
    call isaln
    jr nc,pn_end
    ld a,(VNAME+1)
    or a
    jr nz,pn_skip          ; third+ chars are not significant
    ld a,(hl)
    ld (VNAME+1),a
pn_skip:
    inc hl
    jr pn_l
pn_end:
    ld (CURPTR),hl
    call curch
    ld de,NTNUM
    cp '$'
    jr nz,pn_k1
    ld de,NTSTR
pn_sp:                      ; A$( is a string array: the array table,
    inc hl                  ; flagged by bit 7 of c2
    ld a,(hl)
    cp ' '
    jr z,pn_sp
    cp '('
    jr nz,pn_k2
    ld a,(VNAME+1)
    or $80
    ld (VNAME+1),a
    ld de,NTARR
    jr pn_k2
pn_k1:
    cp '('
    jr nz,pn_k2
    ld de,NTARR
pn_k2:
    ld b,$00                ; slot
pn_s:
    ld a,(de)
    or a
    jr z,pn_new             ; first free entry: allocate it
    ld hl,VNAME
    cp (hl)
    jr nz,pn_nx
    inc de
    ld a,(de)
    dec de
    inc hl
    cp (hl)
    jr z,pn_hit
pn_nx:
    inc de
    inc de
    inc b
    ld a,b
    cp 26
    jr nz,pn_s
    jp b_om                 ; 27th name of a kind
pn_new:
    ld hl,(VNAME)           ; L = c1, H = c2
    ex de,hl
    ld (hl),e
    inc hl
    ld (hl),d
pn_hit:
    ld a,b
    ret

isresv:                 ; Z if a reserved word starts at HL; HL kept
    ld de,rsvtab
ir_w:
    ld a,(de)
    or a
    jr z,ir_no
    ld b,a
    inc de
    push hl
ir_c:
    ld a,(de)
    cp (hl)
    jr nz,ir_miss
    inc de
    inc hl
    djnz ir_c
    pop hl
    xor a
    ret
ir_miss:
    pop hl
    ld a,e
    add a,b
    ld e,a
    jr nc,ir_w
    inc d
    jr ir_w
ir_no:
    inc a                   ; A = 1, NZ
    ret

isaln:                  ; C if A is a letter or digit
    cp '0'
    jr c,ia_no
    cp '9'+1
    ret c
    cp 'A'
    jr c,ia_no
    cp 'Z'+1
    ret
ia_no:
    or a
    ret

; words that end a name (the MS cruncher would have tokenized them)
rsvtab:
    db 4,"THEN"
    db 4,"STEP"
    db 4,"GOTO"
    db 5,"GOSUB"
    db 2,"TO"
    db 3,"AND"
    db 2,"OR"
    db 0

varptr:                ; A = letter index -> HL = PTOP + A*4
    add a,a
    add a,a
    ld e,a
    ld d,$00
    ld hl,(PTOP)
    add hl,de
    ret

; unpack the float at (HL) into the 5-byte block at (DE):
; [exp][m0][m1][m2|implicit][sign]
funpk:
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    ld a,(hl)
    ld b,a               ; m2|sign
    and $7f
    add a,$80            ; restore the implicit leading 1
    ld (de),a
    inc de
    xor a
    bit 7,b
    jr z,funpk1
    inc a
funpk1:
    ld (de),a
    ret

fadd:                  ; FACC = FACC + FOP
    ld a,(FOP)
    or a
    ret z               ; + 0
    ld a,(FACC)
    or a
    jp z,fa_copyop      ; 0 + FOP
    ld hl,FACC
    ld de,FWRK
    call funpk          ; block 1
    ld hl,FOP
    ld de,FWRK+5
    call funpk          ; block 2
    ; keep the larger exponent in block 1
    ld a,(FWRK)
    ld b,a
    ld a,(FWRK+5)
    cp b
    jr c,fa_noswap         ; E2 < E1: block 1 already larger; equal
                           ; falls through to a harmless swap
    ld hl,FWRK
    ld de,FWRK+5
    ld c,$05
fa_swap:
    ld a,(de)
    ld b,(hl)
    ld (hl),a
    ld a,b
    ld (de),a
    inc hl
    inc de
    dec c
    jr nz,fa_swap
fa_noswap:
    ; align M2 down by d = E1-E2 (24-bit M2 at FWRK+6..8 lo..hi)
    ld a,(FWRK)
    ld c,a
    ld a,(FWRK+5)
    ld b,a
    ld a,c
    sub b
    cp $18
    jr nc,fa_zm2
    ld b,a
    or a
    jr z,fa_sign
fa_sh:
    ld a,(FWRK+8)
    srl a
    ld (FWRK+8),a
    ld a,(FWRK+7)
    rra
    ld (FWRK+7),a
    ld a,(FWRK+6)
    rra
    ld (FWRK+6),a
    djnz fa_sh
    jr fa_sign
fa_zm2:                 ; d >= 24: the shifted operand vanishes
    xor a
    ld (FWRK+6),a
    ld (FWRK+7),a
    ld (FWRK+8),a
fa_sign:
    ld a,(FWRK+4)
    ld b,a
    ld a,(FWRK+9)
    xor b
    and $01
    jr nz,fa_sub
    ; same sign: M1 + M2, sign = S1
    ld a,(FWRK+3)
    ld b,a               ; M1 hi
    ld a,(FWRK+2)
    ld c,a               ; M1 mid
    ld a,(FWRK+1)
    ld d,a               ; M1 lo
    ld hl,FWRK+6         ; M2 lo,mid,hi
    ld a,d
    add a,(hl)
    ld d,a
    inc hl
    ld a,c
    adc a,(hl)
    ld c,a
    inc hl
    ld a,b
    adc a,(hl)
    ld b,a
    jr nc,fa_store
    ; 25th bit: shift right once, bump the exponent
    rr b
    rr c
    rr d
    ld a,(FWRK)
    inc a
    cp $ff
    jp z,b_ov            ; exponent overflow: ?OV [C 2026-12-13]
    ld (FWRK),a
fa_store:
    ld a,d
    ld (FWRK+1),a
    ld a,c
    ld (FWRK+2),a
    ld a,b
    ld (FWRK+3),a
    jr fa_pack
fa_sub:
    ; opposite signs: M1 - M2; a borrow flips the sign and negates
    ; M1 (24-bit two's complement gives |M2-M1|)
    ld a,(FWRK+3)
    ld b,a
    ld a,(FWRK+2)
    ld c,a
    ld a,(FWRK+1)
    ld d,a
    ld hl,FWRK+6
    ld a,d
    sub (hl)
    ld d,a
    inc hl
    ld a,c
    sbc a,(hl)
    ld c,a
    inc hl
    ld a,b
    sbc a,(hl)
    ld b,a
    jr nc,fa_sb1
    ld a,(FWRK+4)
    xor $01
    ld (FWRK+4),a
    ld a,d
    cpl
    ld d,a
    ld a,c
    cpl
    ld c,a
    ld a,b
    cpl
    ld b,a
    inc d
    jr nz,fa_sb1
    inc c
    jr nz,fa_sb1
    inc b
fa_sb1:
    ld a,b
    or c
    or d
    jr z,fa_zero
    ld a,d
    ld (FWRK+1),a
    ld a,c
    ld (FWRK+2),a
    ld a,b
    ld (FWRK+3),a
fa_norm1:
    ; shift the 24-bit mantissa LEFT one place: LOW byte first so the
    ; carry flows up the chain (hi-first order feeds each byte's bit 0
    ; from the byte ABOVE it and scrambles the value) [C 2026-11-30]
    ld a,(FWRK+3)
    bit 7,a
    jr nz,fa_pack
    ld a,(FWRK+1)
    add a,a
    ld (FWRK+1),a
    ld a,(FWRK+2)
    rla
    ld (FWRK+2),a
    ld a,(FWRK+3)
    rla
    ld (FWRK+3),a
    ld a,(FWRK)
    dec a
    jr z,fa_zero         ; underflow to zero
    ld (FWRK),a
    jr fa_norm1
fa_zero:
    jp fzero
fa_pack:
    ld a,(FWRK)
    ld (FACC),a
    ld a,(FWRK+1)
    ld (FACC+1),a
    ld a,(FWRK+2)
    ld (FACC+2),a
    ld a,(FWRK+3)
    and $7f
    ld b,a
    ld a,(FWRK+4)
    or a
    jr z,fa_p1
    ld a,b
    or $80
    ld b,a
fa_p1:
    ld a,b
    ld (FACC+3),a
    ret
fa_copyop:
    call mv_oa
    ret

fsub:                  ; FACC = FOP - FACC
    call fneg
    jp fadd

fmul:                  ; FACC = FACC * FOP
    ld a,(FACC)
    or a
    ret z
    ld a,(FOP)
    or a
    jp z,fm_zero
    ld hl,FACC
    ld de,FWRK
    call funpk
    ld hl,FOP
    ld de,FWRK+5
    call funpk
    ; result sign = S1 xor S2 into block 1's slot
    ld a,(FWRK+4)
    ld b,a
    ld a,(FWRK+9)
    xor b
    and $01
    ld (FWRK+4),a
    ; P = M1 * M2, 48 bits at FWRK+10..15 (lo..hi), shift-add over
    ; 24 M2 bits; M1 lives in C(lo),D(mid),E(hi)
    xor a
    ld (FWRK+10),a
    ld (FWRK+11),a
    ld (FWRK+12),a
    ld (FWRK+13),a
    ld (FWRK+14),a
    ld (FWRK+15),a
    ld a,(FWRK+1)
    ld c,a
    ld a,(FWRK+2)
    ld d,a
    ld a,(FWRK+3)
    ld e,a
    ld b,$18
fm_loop:
    ; P <<= 1 (48-bit at FWRK+10..15)
    ld hl,FWRK+10
    sla (hl)
    inc hl
    rl (hl)
    inc hl
    rl (hl)
    inc hl
    rl (hl)
    inc hl
    rl (hl)
    inc hl
    rl (hl)
    ; M2's current MSB set: P += M1 (24-bit add into P's low half)
    ld a,(FWRK+8)
    bit 7,a
    jr z,fm_noadd
    ld hl,FWRK+10
    ld a,(hl)
    add a,c
    ld (hl),a
    inc hl
    ld a,(hl)
    adc a,d
    ld (hl),a
    inc hl
    ld a,(hl)
    adc a,e
    ld (hl),a
    inc hl
    ld a,(hl)
    adc a,$00
    ld (hl),a
    inc hl
    ld a,(hl)
    adc a,$00
    ld (hl),a
    inc hl
    ld a,(hl)
    adc a,$00
    ld (hl),a
fm_noadd:
    ; M2 <<= 1 (24-bit at FWRK+6..8)
    ld hl,FWRK+6
    sla (hl)
    inc hl
    rl (hl)
    inc hl
    rl (hl)
    djnz fm_loop
    ; normalize to 24 bits: mantissa m = P bits 47..24 (bytes
    ; FWRK+13..15) when bit 47 is set, adj = 0; when bit 47 is clear
    ; the product is < 0.5, so shift m LEFT once (bit 47 comes from
    ; bit 46, the new LSB from byte +12's bit 7) and adj = 1.
    ; Shifting P right instead would halve the product twice.
    ; round the product to the nearest 24-bit mantissa before
    ; normalizing: a truncated product makes repeated *10 scaling
    ; drift below 1 and mangles E-form output.  [C 2026-11-30]
    ld a,(FWRK+15)
    bit 7,a
    jr nz,fm_rA
    ; bit 47 clear: mantissa = P bits 23..46; dropped bits 0..22,
    ; half = 2^22 = bit 6 of +12
    ld a,(FWRK+12)
    bit 6,a
    jr z,fm_rB
    ld a,(FWRK+12)
    add a,$80             ; +1 at the mantissa LSB (P bit 23)
    ld (FWRK+12),a
    jr nc,fm_rB
    ld hl,FWRK+13
    inc (hl)
    jr nz,fm_rB
    inc hl
    inc (hl)
    jr nz,fm_rB
    inc hl
    inc (hl)
    jr nz,fm_rB
    ; carried into bit 47: the rounded product is 2^47 exactly:
    ; mantissa 0x800000, adj 0
    ld a,$80
    ld (FWRK+13),a
    xor a
    ld (FWRK+14),a
    ld (FWRK+15),a
    jp fm_adj0
fm_rB:
    ld a,(FWRK+12)
    add a,a              ; C = old bit 23 of P
    ld a,(FWRK+13)
    rla
    ld (FWRK+13),a
    ld a,(FWRK+14)
    rla
    ld (FWRK+14),a
    ld a,(FWRK+15)
    rla
    ld (FWRK+15),a
    ld a,$01
    ld (FWRK+9),a
    jr fm_e
fm_rA:
    ; bit 47 set: mantissa = P bits 24..47; dropped bits 0..23,
    ; half = 2^23 = bit 7 of +12
    ld a,(FWRK+12)
    bit 7,a
    jr z,fm_adj0
    ld hl,FWRK+13
    inc (hl)
    jr nz,fm_adj0
    inc hl
    inc (hl)
    jr nz,fm_adj0
    inc hl
    inc (hl)
    jr nz,fm_adj0
    ; carry out of bit 47: rounded up to 2^48: mantissa 0x800000,
    ; adj $FF (the exp computation subtracts C from D)
    ld a,$80
    ld (FWRK+13),a
    xor a
    ld (FWRK+14),a
    ld (FWRK+15),a
    ld a,$ff
    ld (FWRK+9),a
    jr fm_e
fm_adj0:
    xor a
    ld (FWRK+9),a
fm_e:
    ; exp = E1 + E2 - $80 - adjust, kept as a 16-bit E:D so the
    ; ADD's carry (normal: E1+E2 >= $100) is not mistaken for
    ; overflow.  Overflow iff exp16 >= $100; zero iff exp16 <= 0.
    ld a,(FWRK)
    ld b,a
    ld a,(FWRK+5)
    add a,b
    ld d,a
    sbc a,a
    cpl
    inc a                 ; A = 1 if the add carried else 0
    ld e,a                ; E:D = E1 + E2
    ld a,(FWRK+9)
    ld c,a                ; C = adjust
    ld a,d
    sub $80
    ld d,a
    jr nc,fm_e1
    dec e
fm_e1:
    ld a,d
    sub c
    ld d,a
    jr nc,fm_e2
    dec e
fm_e2:
    ld a,e
    bit 7,a
    jr nz,fm_zero         ; exp16 negative: underflow to zero
    ld a,d
    or a
    jp z,fm_zero
    ld a,e
    or a
    jp nz,fm_ovf          ; exp16 >= $100
    ld a,d
    ld (FACC),a
    ld a,(FWRK+13)
    ld (FACC+1),a
    ld a,(FWRK+14)
    ld (FACC+2),a
    ld a,(FWRK+15)
    and $7f
    ld b,a
    ld a,(FWRK+4)
    or a
    jr z,fm_p1
    ld a,b
    or $80
    ld b,a
fm_p1:
    ld a,b
    ld (FACC+3),a
    ret
fm_zero:
    jp fzero
fm_ovf:
    jp b_ov                 ; ?OV [C 2026-12-13]

fdiv:                  ; FACC = FOP / FACC
    ld a,(FACC)
    or a
    jp z,b_dz           ; division by zero: ?/0 [C 2026-12-13]
    ld a,(FOP)
    or a
    jp z,fd_zero
    ld hl,FOP
    ld de,FWRK
    call funpk
    ld hl,FACC
    ld de,FWRK+5
    call funpk
    ; result sign
    ld a,(FWRK+4)
    ld b,a
    ld a,(FWRK+9)
    xor b
    and $01
    ld (FWRK+4),a
    ; Q = floor(M1 * 2^24 / M2) by shift-subtract long division:
    ; numerator M1 << 24 into bytes +13..15, remainder R at +1..3,
    ; quotient bits fill the numerator area from bit 0 as it shifts
    xor a
    ld (FWRK+10),a
    ld (FWRK+11),a
    ld (FWRK+12),a
    ld (FWRK+9),a        ; pending quotient bit
    ld a,(FWRK+1)
    ld (FWRK+13),a
    ld a,(FWRK+2)
    ld (FWRK+14),a
    ld a,(FWRK+3)
    ld (FWRK+15),a
    xor a
    ld (FWRK+1),a
    ld (FWRK+2),a
    ld (FWRK+3),a
    ld b,$30
fd_loop:
    ; shift the 48-bit area left, ORing the pending bit into the LSB.
    ; `or e' would CLEAR the carry from `add a,a' and sever the byte
    ; chain, so the pending test uses BIT (flags-except-Z untouched)
    ; and SET (no flags) instead.  [C 2026-11-30]
    ld a,(FWRK+9)
    ld e,a
    ld a,(FWRK+10)
    add a,a
    ld (FWRK+10),a
    bit 0,e
    jr z,fd_w1
    ld hl,FWRK+10
    set 0,(hl)
fd_w1:
    ld a,(FWRK+11)
    rla
    ld (FWRK+11),a
    ld a,(FWRK+12)
    rla
    ld (FWRK+12),a
    ld a,(FWRK+13)
    rla
    ld (FWRK+13),a
    ld a,(FWRK+14)
    rla
    ld (FWRK+14),a
    ld a,(FWRK+15)
    rla
    ld (FWRK+15),a     ; C = old bit 47
    ; R = R << 1 | bit 47 (low byte first: the new bit enters at
    ; bit 0 of +1, not bit 0 of the high byte)
    ld a,(FWRK+1)
    rla
    ld (FWRK+1),a
    ld a,(FWRK+2)
    rla
    ld (FWRK+2),a
    ld a,(FWRK+3)
    rla
    ld (FWRK+3),a
    jr c,fd_sub           ; R overflowed 24 bits: R' >= 2^24 > M2,
                           ; subtract (mod-2^24 gives the right bits)
    ; R >= M2 ?
    ld a,(FWRK+3)
    ld d,a
    ld a,(FWRK+8)
    cp d
    jr c,fd_sub
    jr nz,fd_q0
    ld a,(FWRK+2)
    ld d,a
    ld a,(FWRK+7)
    cp d
    jr c,fd_sub
    jr nz,fd_q0
    ld a,(FWRK+1)
    ld d,a
    ld a,(FWRK+6)
    cp d
    jr c,fd_sub
    jr nz,fd_q0
    jr fd_sub            ; equal: subtract (R becomes 0)
fd_q0:
    xor a
    ld (FWRK+9),a
    jr fd_next
fd_sub:
    ld hl,FWRK+6
    ld a,(FWRK+1)
    sub (hl)
    ld (FWRK+1),a
    inc hl
    ld a,(FWRK+2)
    sbc a,(hl)
    ld (FWRK+2),a
    inc hl
    ld a,(FWRK+3)
    sbc a,(hl)
    ld (FWRK+3),a
    ld a,$01
    ld (FWRK+9),a
fd_next:
    dec b
    jp nz,fd_loop          ; the body exceeds djnz range
    ; the pending bit is applied by fd_qdone's final W shift itself:
    ; applying it here too would enter it twice, one bit apart
    ; [C 2026-11-30]
fd_qdone:
    ; the loop leaves quotient bit j at register position j-1 with the
    ; final bit pending: one more W shift (losing the stale bit 47)
    ; completes Q = floor(M1 * 2^24 / M2) in W, bits 0..24.
    ld a,(FWRK+9)
    ld e,a
    ld a,(FWRK+10)
    add a,a
    ld (FWRK+10),a
    bit 0,e
    jr z,fd_w2
    ld hl,FWRK+10
    set 0,(hl)
fd_w2:
    ld a,(FWRK+11)
    rla
    ld (FWRK+11),a
    ld a,(FWRK+12)
    rla
    ld (FWRK+12),a
    ld a,(FWRK+13)
    rla
    ld (FWRK+13),a
    ld a,(FWRK+14)
    rla
    ld (FWRK+14),a
    ld a,(FWRK+15)
    rla
    ld (FWRK+15),a
    ld a,(FWRK+13)
    and $01
    jr nz,fd_hi
    ; Q bit 24 clear: quotient < 1; the fraction lives in R
    ; (+1..3): round up iff 2R >= M2  [C 2026-11-30]
    ld a,(FWRK+1)
    add a,a
    ld (FWRK+1),a
    ld a,(FWRK+2)
    rla
    ld (FWRK+2),a
    ld a,(FWRK+3)
    rla
    ld (FWRK+3),a
    jr c,fd_rinc
    ld a,(FWRK+3)
    ld b,a
    ld a,(FWRK+8)
    cp b
    jr c,fd_rinc
    jr nz,fd_rkeep
    ld a,(FWRK+2)
    ld b,a
    ld a,(FWRK+7)
    cp b
    jr c,fd_rinc
    jr nz,fd_rkeep
    ld a,(FWRK+1)
    ld b,a
    ld a,(FWRK+6)
    cp b
    jr c,fd_rinc          ; 2R > M2
    jr fd_rinc            ; equal: half rounds up
fd_rkeep:
    jr fd_qnorm
fd_rinc:
    ld hl,FWRK+10
    inc (hl)
    jr nz,fd_qnorm
    inc hl
    inc (hl)
    jr nz,fd_qnorm
    inc hl
    inc (hl)
    jr nz,fd_qnorm
    ; rounded up to exactly 2^24: mantissa 0x800000, adj = 1
    xor a
    ld (FWRK+10),a
    ld (FWRK+11),a
    ld a,$80
    ld (FWRK+12),a
    ld a,$01
    ld (FWRK+9),a
    jp fd_exp
fd_hi:
    ; Q bit 24 set: quotient in [1,2); the 24-bit mantissa is the
    ; 25-bit Q shifted right once (not just the low bytes), adj = 1;
    ; a dropped half (Q bit 0) rounds up  [C 2026-11-30]
    ld a,(FWRK+10)
    bit 0,a
    jr z,fd_h1
    ld a,$01
    ld (FWRK+9),a
    jr fd_h2
fd_h1:
    xor a
    ld (FWRK+9),a
fd_h2:
    ld a,(FWRK+13)
    rrca                  ; C = Q bit 24
    ld a,(FWRK+12)
    rra
    ld (FWRK+12),a
    ld a,(FWRK+11)
    rra
    ld (FWRK+11),a
    ld a,(FWRK+10)
    rra
    ld (FWRK+10),a
    ld a,(FWRK+9)
    or a
    jr z,fd_h3
    ; round the dropped half up
    ld hl,FWRK+10
    inc (hl)
    jr nz,fd_h3
    inc hl
    inc (hl)
    jr nz,fd_h3
    inc hl
    inc (hl)
    jr nz,fd_h3
    ; carried to 2^24: mantissa 0x800000, adj = 2
    xor a
    ld (FWRK+10),a
    ld (FWRK+11),a
    ld a,$80
    ld (FWRK+12),a
    ld a,$02
    ld (FWRK+9),a
    jp fd_exp
fd_h3:
    ld a,$01
    ld (FWRK+9),a        ; exponent adjust
    jr fd_exp
fd_qnorm:
    xor a
    ld (FWRK+9),a
fd_exp:
    ; E = E1 - E2 + $80 + adjust as a 16-bit D:E so a borrow from
    ; E1-E2 (normal whenever the quotient < 1) is not mistaken for
    ; underflow.  Overflow iff exp16 >= $100; zero iff exp16 <= 0.
    ld a,(FWRK)
    ld b,a               ; E1
    ld a,(FWRK+5)
    ld c,a               ; E2
    ld a,b
    sub c
    ld e,a               ; low byte of E1-E2
    sbc a,a
    ld d,a               ; $FF if borrow, else $00
    ld a,e
    add a,$80
    ld e,a
    ld a,d
    adc a,$00
    ld d,a               ; D:E = E1-E2+$80
    ld a,(FWRK+9)
    ld c,a               ; adjust
    ld a,e
    add a,c
    ld e,a
    ld a,d
    adc a,$00
    ld d,a               ; D:E = exp16
    ld a,d
    bit 7,a
    jr nz,fd_zero        ; negative: underflow
    or a
    jr nz,fd_ovf         ; >= $100
    ld a,e
    or a
    jp z,fd_zero
    ld (FACC),a
    ld a,(FWRK+10)
    ld (FACC+1),a
    ld a,(FWRK+11)
    ld (FACC+2),a
    ld a,(FWRK+12)
    and $7f
    ld b,a
    ld a,(FWRK+4)
    or a
    jr z,fd_p1
    ld a,b
    or $80
    ld b,a
fd_p1:
    ld a,b
    ld (FACC+3),a
    ret
fd_zero:
    jp fzero
fd_ovf:
    jp b_err

; fcmp: Z if FOP == FACC, C if FOP < FACC; non-destructive, byte-wise
fcmp:
    ld a,(FOP)
    or a
    jr nz,fc_lnz
    ld a,(FACC)
    or a
    jr z,fc_eq           ; both zero
    ld a,(FACC+3)
    bit 7,a
    jr nz,fc_nc          ; right negative: 0 > r
    jr fc_c              ; right positive: 0 < r
fc_lnz:
    ld a,(FACC)
    or a
    jr nz,fc_both
    ld a,(FOP+3)
    bit 7,a
    jr z,fc_nc           ; left positive, right zero
    jr fc_c              ; left negative: l < 0
fc_both:
    ld a,(FOP+3)
    ld b,a
    ld a,(FACC+3)
    xor b
    bit 7,a
    jr nz,fc_sdiff
    ; same sign: compare exponents, then mantissa bytes
    ld a,(FOP)
    ld b,a               ; b = left exponent
    ld a,(FACC)
    cp b                 ; A = right exponent; carry: left > right
    jr c,fc_magg
    jr nz,fc_magl
    ld a,(FOP+3)
    and $7f
    ld b,a
    ld a,(FACC+3)
    and $7f
    cp b
    jr c,fc_magg
    jr nz,fc_magl
    ld a,(FOP+2)
    ld b,a
    ld a,(FACC+2)
    cp b
    jr c,fc_magg
    jr nz,fc_magl
    ld a,(FOP+1)
    ld b,a
    ld a,(FACC+1)
    cp b
    jr c,fc_magg
    jr nz,fc_magl
    jr fc_eq
fc_magl:                ; |left| < |right|
    ld a,(FOP+3)
    bit 7,a
    jr nz,fc_gt          ; both negative: l > r
    jr fc_c
fc_magg:                ; |left| > |right|
    ld a,(FOP+3)
    bit 7,a
    jr nz,fc_c           ; both negative: l < r
    jr fc_gt
fc_sdiff:               ; left negative, right positive: l < r
    ld a,(FOP+3)
    bit 7,a
    jr nz,fc_c
    jr fc_gt
fc_eq:
    xor a
    ret
fc_gt:
    ld a,$01
    or a
    ret
fc_c:
    ld a,$01
    or a                   ; NZ, clears C
    scf                    ; set C, NZ survives
    ret
fc_nc:
    ld a,$01
    or a
    ret

; fl16: unsigned HL -> FACC
fl16:
    call fzero
    ld a,h
    or l
    ret z
    ld b,$00
fl1:
    bit 7,h
    jr nz,fl2
    add hl,hl
    inc b
    jr fl1
fl2:
    ld a,$90
    sub b
    ld (FACC),a
    ld a,h
    and $7f
    ld (FACC+3),a
    ld a,l
    ld (FACC+2),a
    xor a
    ld (FACC+1),a
    ret

; ft16: FACC -> HL truncated signed; ?SYNTAX if |v| >= 32768
ft16:
    ld a,(FACC)
    or a
    jr z,ft_z
    cp $90
    jp nc,b_err
    ld c,a
    ld a,$98
    sub c               ; shift count = 152 - e
    ld b,a
    ld a,(FACC+3)
    and $7f
    add a,$80           ; M24 hi with the implicit bit
    ld c,a
    ld a,(FACC+2)
    ld d,a              ; mid
    ld a,(FACC+1)
    ld e,a              ; lo
ft1:
    srl c
    rr d
    rr e
    djnz ft1
    ld h,d
    ld l,e
    ld a,(FACC+3)
    bit 7,a
    ret z
    jp neghl
ft_z:
    ld hl,$0000
    ret

; ft16u: FACC -> HL unsigned 0..65535; ?SYNTAX if v < 0 or
; v >= 65536 (POKE/PEEK addresses above $7FFF are normal: the bank
; itself sits at $A000) [10C-4c]
ft16u:
    ld a,(FACC+3)
    and $80
    jp nz,b_err            ; negative
    ld a,(FACC)
    or a
    jr z,ft_z
    cp $91
    jp nc,b_err
    ld c,a
    ld a,$98
    sub c
    ld b,a
    ld a,(FACC+3)
    and $7f
    add a,$80
    ld c,a
    ld a,(FACC+2)
    ld d,a
    ld a,(FACC+1)
    ld e,a
    jp ft1                 ; sign already checked: returns as-is

; fl32: 32-bit N at FWRK (lo..hi) -> FACC (positive)
fl32:
    ld a,(FWRK)
    or a
    jr nz,fl3_0
    ld a,(FWRK+1)
    or a
    jr nz,fl3_0
    ld a,(FWRK+2)
    or a
    jr nz,fl3_0
    ld a,(FWRK+3)
    or a
    jr nz,fl3_0
    jp fzero
fl3_0:
    ld b,$00
fl3_1:
    ld a,(FWRK+3)
    bit 7,a
    jr nz,fl3_2
    ld hl,FWRK          ; N <<= 1
    ld a,(hl)
    add a,a
    ld (hl),a
    inc hl
    ld a,(hl)
    rla
    ld (hl),a
    inc hl
    ld a,(hl)
    rla
    ld (hl),a
    inc hl
    ld a,(hl)
    rla
    ld (hl),a
    inc b
    jr fl3_1
fl3_2:
    ; e = $A0 - shifts; M24 = N >> 8 (exact while shifts >= 8)
    ld a,$a0
    sub b
    ld (FACC),a
    ld a,(FWRK+1)
    ld (FACC+1),a
    ld a,(FWRK+2)
    ld (FACC+2),a
    ld a,(FWRK+3)
    and $7f
    ld (FACC+3),a
    ret

; ft32: FACC -> DE:HL truncated signed; ?SYNTAX if |v| >= 2^31
ft32:
    ld a,(FACC)
    or a
    jr z,ft3_z
    cp $a0
    jp nc,b_err
    ; load M24 into DE:HL = [0, m2|implicit, m1, m0]
    ld a,(FACC+3)
    and $7f
    add a,$80
    ld e,a
    ld d,$00
    ld a,(FACC+2)
    ld h,a
    ld a,(FACC+1)
    ld l,a
    ld a,(FACC)
    cp $99               ; e > 152: shift left e-152 times
    jr c,ft3_right
    sub $98
    ld b,a
    jr ft3_l
ft3_right:
    ld a,$98
    ld b,a
    ld a,(FACC)
    ld c,a
    ld a,b
    sub c               ; shift count = 152 - e
    ld b,a
    or a
    jr z,ft3_sign
ft3_r:
    srl d
    rr e
    rr h
    rr l
    djnz ft3_r
    jr ft3_sign
ft3_l:
    add hl,hl
    rl e
    rl d
    djnz ft3_l
ft3_sign:
    ld a,(FACC+3)
    bit 7,a
    ret z
    ld a,l
    cpl
    ld l,a
    ld a,h
    cpl
    ld h,a
    ld a,e
    cpl
    ld e,a
    ld a,d
    cpl
    ld d,a
    inc l
    jr nz,ft3_done
    inc h
    jr nz,ft3_done
    inc e
    jr nz,ft3_done
    inc d
ft3_done:
    ret
ft3_z:
    ld de,$0000
    ld hl,$0000
    ret

; ---------------------------------------------------------------------------
; float printing, MS style [S 2026-11-30]: leading space for
; non-negative, '-' for negative; zero prints " 0"; values >= 1e8
; or < 0.01 (nonzero) print d[.ddddd]E±nn; others print fixed with
; integers undotted, fractions trimmed of trailing zeros, at most
; six significant digits past the integer part, and no '0' before a
; leading '.' [TBD: exact digit behaviour vs the S2 oracle, pin
; when media available]
; ---------------------------------------------------------------------------
prf:
    ld a,(FACC)
    or a
    jr nz,pf_sign
    ld a,' '
    call putc_v
    ld a,'0'
    call putc_v
    ret
pf_sign:
    ld a,(FACC+3)
    bit 7,a
    jr z,pf_pos
    ld a,'-'
    call putc_v
    call fneg
    jr pf_class
pf_pos:                         ; MS style: a leading space for positives
    ld a,' '
    call putc_v
pf_class:
    ; [C 2026-12-13] gate 2, MS rules as the S2 oracle prints them:
    ; scale |v| into [1e5, 1e6), round to six digits, then print fixed
    ; when the leading digit's power P is -2..5, else d.dddddE+xx.
    call fpush                 ; |v| kept: the loops below only find k
    xor a
    ld (FPRN+7),a              ; scale count k (signed)
pf_up:                         ; v < 1e5: v *= 10, k--
    call fsave
    ld hl,pf_c1e5
    ld de,FOP
    call fmov4
    call fcmp                  ; C|Z iff v >= 1e5
    jr c,pf_dn0
    jr z,pf_dn0
    call fload
    call mv_co
    call fmul
    ld hl,FPRN+7
    dec (hl)
    jr pf_up
pf_dn0:
    call fload
pf_dn:                         ; v >= 1e6: v /= 10, k++
    call fsave
    ld hl,pf_c1e6
    ld de,FOP
    call fmov4
    call fcmp                  ; C|Z iff v >= 1e6
    jr c,pf_dv
    jr nz,pf_rnd
pf_dv:
    call mv_to
    call mv_ca
    call fdiv                  ; FACC = v / 10
    ld hl,FPRN+7
    inc (hl)
    jr pf_dn
pf_rnd:                        ; FACC = |v| * 10^-k in ONE rounding
    pop bc                     ; (fsc10); repeated *10 drifted by up
    pop de                     ; to half a unit at the sixth digit
    ld (FACC),bc               ; (RND's .595428 printed .595429)
    ld (FACC+2),de
    ld a,(FPRN+7)
    or a
    jr z,pf_r1
    ld b,$01                   ; k > 0: divide by 10^k
    ld c,a
    bit 7,a
    jr z,pf_r0
    cpl
    inc a
    ld c,a
    dec b                      ; k < 0: multiply by 10^-k
pf_r0:
    call fsc10
pf_r1:
    ld hl,pf_chalf
    ld de,FOP
    call fmov4
    call fadd                  ; v + 0.5
    call ft32                  ; DE:HL = six-digit mantissa
    ld a,e
    cp $0f
    jr c,pf_six                ; < $0F0000
    jr nz,pf_carry
    ld a,h
    cp $42
    jr c,pf_six
    jr nz,pf_carry
    ld a,l
    cp $40
    jr c,pf_six
pf_carry:                      ; rounded up to 1000000: 100000, k++
    ld hl,FPRN+7
    inc (hl)
    ld de,$0001
    ld hl,$86a0
pf_six:
    ld a,$06
pf_dg:                         ; six digits into FPRN+0..5
    push af
    call pf_udiv10             ; A = remainder (clobbers BC)
    add a,'0'
    ld b,a
    pop af
    dec a
    push de
    push hl
    ld hl,FPRN
    ld e,a
    ld d,$00
    add hl,de
    ld (hl),b
    pop hl
    pop de
    or a
    jr nz,pf_dg
    ld a,$06                   ; n = significant digits (trailing zeros
pf_tz:                         ; dropped, at least one)
    ld (FPRN+6),a
    cp $01
    jr z,pf_fmt
    ld hl,FPRN-1
    ld e,a
    ld d,$00
    add hl,de
    ld a,(hl)
    cp '0'
    jr nz,pf_fmt
    ld a,(FPRN+6)
    dec a
    jr pf_tz
pf_fmt:
    ld a,(FPRN+7)
    add a,$05
    ld (FPRN+7),a              ; P = power of the leading digit
    add a,$02
    cp $08
    jr nc,pf_eform             ; outside -2..5: E form
    ld a,(FPRN+7)
    bit 7,a
    jr nz,pf_fxneg
    ld c,$00                   ; P >= 0: integer digits 0..P
pf_fx1:
    call pf_dig
    ld a,(FPRN+7)
    cp c
    jr z,pf_fx2
    inc c
    jr pf_fx1
pf_fx2:
    inc c
    ld a,(FPRN+6)
    dec a
    cp c
    ret c                      ; no fraction digits
    ld a,'.'
    call putcb
    jr pf_tl
pf_fxneg:                      ; P = -1 or -2: .d or .0d
    ld a,'.'
    call putcb
    ld a,(FPRN+7)
    inc a
    jr z,pf_fn1
    ld a,'0'
    call putcb
pf_fn1:
    ld c,$00
pf_tl:                         ; digits C..n-1
    ld a,(FPRN+6)
    dec a
    cp c
    ret c
    call pf_dig
    inc c
    jr pf_tl
; pf_udiv10: DE:HL / 10 -> DE:HL, remainder in A (clobbers BC)
pf_udiv10:
    ld b,$20
    xor a
    ld c,a                     ; remainder
pf_ud1:
    ld a,l
    add a,a
    ld l,a
    ld a,h
    rla
    ld h,a
    ld a,e
    rla
    ld e,a
    ld a,d
    rla
    ld d,a                     ; C = old bit 31
    ld a,c
    rla                        ; rem*2 + bit 31: rla folds the C the
                               ; 32-bit shift just produced; `add a,a'
                               ; would destroy it [C 2026-11-30]
    cp $0a
    jr c,pf_ud2
    sub $0a
    set 0,l
pf_ud2:
    ld c,a
    djnz pf_ud1
    ld a,c
    ret

pf_dig:                        ; print digit C (keeps C)
    ld hl,FPRN
    ld e,c
    ld d,$00
    add hl,de
    ld a,(hl)
    jp putcb
pf_eform:
    ld c,$00
    call pf_dig
    ld c,$01
    ld a,(FPRN+6)
    cp $02
    jr c,pf_etail
    ld a,'.'
    call putcb
    call pf_tl
pf_etail:
    ld a,'E'
    call putc_v
    ld a,(FPRN+7)
    ld c,a
    bit 7,a
    jr z,pf_e4
    ld a,'-'
    call putcb
    ld a,c
    cpl
    inc a
    ld c,a
    jr pf_e5
pf_e4:
    ld a,'+'
    call putcb
pf_e5:                         ; two exponent digits, tens first
    ld a,c
    ld b,$00
pf_e6:
    cp $0a
    jr c,pf_e7
    sub $0a
    inc b
    jr pf_e6
pf_e7:
    add a,'0'
    ld (FPRN+7),a
    ld a,b
    add a,'0'
    call putcb
    ld a,(FPRN+7)
    call putcb
    ret

; float constants (MBF: [exp][m0][m1][m2|sign])
pf_cten:                       ; 10.0
    db $84,$00,$00,$20
pf_cone:                       ; 1.0
    db $81,$00,$00,$00
pf_c1e5:                       ; 1e5 [C 2026-12-13]
    db $91,$00,$50,$43
pf_c1e6:                       ; 1e6
    db $94,$00,$24,$74
pf_chalf:                      ; 0.5
    db $80,$00,$00,$00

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
    call ft16
    ld a,h
    or l
    jp z,b_err               ; line number 0 invalid
    ld (TMPFR),hl
    call curch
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
    ; room: PTOP + NEED + VARSZ <= ceiling (LOADTOP on the CLOAD
    ; path, TYPETOP for typed entry; vars live above PTOP) [10C-4a]
    ld hl,(PTOP)
    ld de,(TMPCUR)
    add hl,de
    ld de,VARSZ
    add hl,de
    ld a,(LOADFL)
    or a
    jr z,sl_typ
    ld de,(LOADTOPV)
    jr sl_cmp
sl_typ:
    ld de,(TYPETOPV)
sl_cmp:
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
    call cv_ins            ; program text changed: vars invalid [10C-4a]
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
    call cv_ins            ; program text changed: vars invalid [10C-4a]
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
; rdqname: parse "NAME" (1-6 chars) into TAPENM, $00-padded.
; DE walks TAPENM; CURPTR walks the line: the name pointer must not
; share a register with the cursor reload (10C-3 finding).
rdqname:
    call curch
    cp '"'
    jp nz,b_err
    call advcur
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
    call csd
    or a
    jp z,b_err              ; line ended before the closing quote
    cp '"'
    jr z,rqn_close
    ld (de),a
    inc de
    call advcur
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
    call advcur
    ret

; CSAVE body: TAPENM set, wbyte preserves BC
x_csave:
    call rdqname
    call tw_sync
    ld hl,TAPENM
    ld b,$06
csn_loop:
    ld a,(hl)
    push hl
    call tw_byte
    pop hl
    inc hl
    djnz csn_loop
    call tw_sync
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
    call tw_byte              ; link lo
    ld hl,(CURLINE)
    ld a,h
    call tw_byte              ; link hi
    pop hl                   ; the record
    inc hl
    inc hl                  ; line number field
    ld a,(hl)
    push hl
    call tw_byte
    pop hl
    inc hl
    ld a,(hl)
    push hl
    call tw_byte
    pop hl
    inc hl                  ; body
    call csv_tok             ; pass 2: tokenized bytes to tape
    push hl
    xor a
    call tw_byte              ; body terminator
    pop hl
    inc hl                  ; HL = next ASCII record
    jp csv_loop
cs_tail:
    call tpause               ; the reader's last insert is the largest
    ld b,$0a
cst1:
    xor a                     ; wbyte clobbers AF (exits A=$01 after the
    call tw_byte              ; stop bits): re-zero every gap byte [C]
    djnz cst1
    ld hl,$0000
    ld (GTARG),hl             ; csv_tok counted into GTARG; a nonzero
    jp es_next                ; value would look like a pending GOTO to
                              ; el_stmt and fire a stray ?SYNTAX [C]

; bk_hunt [C 2026-12-13, gate 1]: a sync hunt that aligns on cells.
; The monitor's hunt_sync reads whole 11-cell frames from wherever the
; reader happens to start and never slips a cell, so a tape whose
; first sync it meets mid-frame (the real ROM's CSAVE output, after
; the CLOAD line is typed while the leader runs) stays misaligned.
; Here: in an $FF run the only 0 cells are start bits, so wait for a 0
; cell, then require 8 data + 2 stop 1-cells; six such frames, then
; consume the rest of the run through the $00 terminator.
bk_hunt:
bh_restart:
    ld c,$06
bh_wait0:
    push bc
    call READBIT
    pop bc
    or a
    jr nz,bh_wait0
    ld b,$0a
bh_ones:
    push bc
    call READBIT
    pop bc
    or a
    jr z,bh_restart
    djnz bh_ones
    dec c
    jr nz,bh_wait0
bh_tail:
    call rbyte
    cp $ff
    jr z,bh_tail
    ret

; tw_byte / tw_sync: the monitor's wbyte / wr_sync, then drop the tape
; line to level 0 until the next byte.  The cassette input inverts, so
; a low line reads HIGH at the port, the same as silence, and merges
; with the next start cell's leading high half.  Leaving the line at
; the level wbyte ends on (1) during CSAVE's slow work (the count pass,
; keyword matching between body bytes, tpause) stretched the last stop
; cell's final half by up to ~200kT; a reader timing that half (the
; Mattel ROM's CALCLAG in its (h3,h4) phase) took it for a start bit,
; and the monitor's readbit blocked through it.  The bank-side wrapper
; keeps the monitor image unchanged.  [C 2026-12-12]
tw_byte:
    call wbyte
    xor a
    out ($fc),a
    ret
tw_sync:
    call wr_sync
    xor a
    out ($fc),a
    ret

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
    jp tw_byte
twr_count:
    pop hl
    pop af
    ld hl,(GTARG)
    inc hl
    ld (GTARG),hl
    ret

; csv_tok: HL = ASCII body (NUL-terminated) -> token bytes to tape.
; Comparisons are token PAIRS per the oracle table (<= $B1$B0,
; >= $AF$B0, <> $B1$AF); keywords are longest-match-first over the
; full packed keyword set (RLEN/RSTR) [10C-4c];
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
    ; keyword scan [10C-4c]: the full 75-entry set, longest match
    ; first: seven passes by length, entries walked in token order
    ; with a running RSTR offset.  FPRN+4 = index, FPRN+7 = pass
    ; length (fpow/INT scratch, idle during CSAVE tokenization).
    ld a,$07
    ld (FPRN+7),a
ctk_p:
    xor a
    ld (FPRN+4),a           ; entry index
    ld hl,$0000
    ld (STEPTMP),hl         ; RSTR offset
ctk_e:
    ld a,(FPRN+4)
    cp $4b
    jr z,ctk_np
    ld e,a
    ld d,$00
    push de
    ld hl,RLEN
    add hl,de
    ld a,(hl)               ; len(idx)
    ld b,a
    pop de
    ld a,(FPRN+7)
    cp b
    jr nz,ctk_sk
    ld hl,(STEPTMP)
    ld de,RSTR
    add hl,de               ; HL = keyword chars
    ld de,(LIMTMP)          ; the text
ctk_c:
    ld a,(hl)               ; keyword char
    ex de,hl                ; HL = text, DE = keyword chars
    cp (hl)
    ex de,hl
    jr nz,ctk_sk
    inc hl
    inc de
    djnz ctk_c
    ld (TMPCUR),de           ; past the keyword
    ld a,(FPRN+4)
    add a,$80                ; token byte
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
    call tmadv
    jp ctk_rem1
ctk_sk:
    ld a,(FPRN+4)
    ld e,a
    ld d,$00
    ld hl,RLEN
    add hl,de
    ld a,(hl)               ; len(idx)
    ld e,a
    ld d,$00                ; DE = len
    ld hl,(STEPTMP)
    add hl,de
    ld (STEPTMP),hl         ; offset += len(idx)
    ld a,(FPRN+4)
    inc a
    ld (FPRN+4),a
    jp ctk_e
ctk_np:
    ld a,(FPRN+7)
    dec a
    jr z,ctk_lit             ; no keyword: literal character
    ld (FPRN+7),a
    jp ctk_p
ctk_lit:
    ld hl,(TMPCUR)
    ld a,(hl)
    call twr
    call tmadv
    jp ctk_loop
ctk_lt:
    inc hl
    ld a,(hl)
    cp '='
    jr z,ctk_le
    cp '>'
    jr z,ctk_ne
    ld (TMPCUR),hl           ; past the '<': without this store the
                             ; loop re-tokenized the same '<' forever
                             ; (bare '<' hung CSAVE).  [C 2026-12-01]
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
    call tmadv
ctk_q1:
    ld a,(hl)
    or a
    ret z                    ; unterminated quote: stop at NUL
    cp '"'
    jr z,ctk_qend
    call twr
    call tmadv
    jp ctk_q1
ctk_qend:
    ld a,'"'
    call twr               ; the closing quote
    call tmadv
    jp ctk_loop

; ---------------------------------------------------------------------------
; keyword tables [10C-4c]: 75 entries, token = $80 + index into RLEN;
; the keywords concatenate in token order in RSTR (the old
; [len][token][chars] RTAB was 413 bytes, this is 337; KTAB is gone).
; The detokenizer indexes directly; the CSAVE tokenizer scans these
; longest-first, so the whole 75-keyword Mattel set tokenizes
; (total parity with synth/tokens.py).
; ---------------------------------------------------------------------------
RLEN:
    db 3, 3, 4, 4, 5, 3, 4, 3, 4, 3, 2, 7, 5, 6, 3, 4, 2, 6, 4, 3, 4, 5, 4, 4, 5, 5, 5, 5, 4, 6, 5, 3, 4, 2, 2, 4, 6, 4, 3, 4, 1, 1, 1, 1, 1, 3, 2, 1, 1, 1, 3, 3, 3, 3, 3, 4, 3, 3, 3, 3, 3, 3, 3, 3, 3, 4, 3, 4, 3, 3, 4, 5, 6, 4, 5
RSTR:
kws_end:
    db "END"
kws_for:
    db "FOR"
kws_next:
    db "NEXT"
kws_data:
    db "DATA"
kws_input:
    db "INPUT"
kws_dim:
    db "DIM"
kws_read:
    db "READ"
kws_let:
    db "LET"
kws_goto:
    db "GOTO"
kws_run:
    db "RUN"
kws_if:
    db "IF"
kws_restore:
    db "RESTORE"
kws_gosub:
    db "GOSUB"
kws_return:
    db "RETURN"
kws_rem:
    db "REM"
kws_stop:
    db "STOP"
kws_on:
    db "ON"
kws_lprint:
    db "LPRINT"
kws_copy:
    db "COPY"
kws_def:
    db "DEF"
kws_poke:
    db "POKE"
kws_print:
    db "PRINT"
kws_cont:
    db "CONT"
kws_list:
    db "LIST"
kws_llist:
    db "LLIST"
kws_clear:
    db "CLEAR"
kws_cload:
    db "CLOAD"
kws_csave:
    db "CSAVE"
kws_pset:
    db "PSET"
kws_preset:
    db "PRESET"
kws_sound:
    db "SOUND"
kws_new:
    db "NEW"
kws_tab_p:
    db "TAB("
kws_to:
    db "TO"
kws_fn:
    db "FN"
kws_spc_p:
    db "SPC("
kws_inkey_d:
    db "INKEY$"
kws_then:
    db "THEN"
kws_not:
    db "NOT"
kws_step:
    db "STEP"
kws_plus:
    db "+"
kws_minus:
    db "-"
kws_star:
    db "*"
kws_slash:
    db "/"
kws_caret:
    db "^"
kws_and:
    db "AND"
kws_or:
    db "OR"
kws_gt:
    db ">"
kws_eq:
    db "="
kws_lt:
    db "<"
kws_sgn:
    db "SGN"
kws_int:
    db "INT"
kws_abs:
    db "ABS"
kws_usr:
    db "USR"
kws_fre:
    db "FRE"
kws_lpos:
    db "LPOS"
kws_pos:
    db "POS"
kws_sqr:
    db "SQR"
kws_rnd:
    db "RND"
kws_log:
    db "LOG"
kws_exp:
    db "EXP"
kws_cos:
    db "COS"
kws_sin:
    db "SIN"
kws_tan:
    db "TAN"
kws_atn:
    db "ATN"
kws_peek:
    db "PEEK"
kws_len:
    db "LEN"
kws_str_d:
    db "STR$"
kws_val:
    db "VAL"
kws_asc:
    db "ASC"
kws_chr_d:
    db "CHR$"
kws_left_d:
    db "LEFT$"
kws_right_d:
    db "RIGHT$"
kws_mid_d:
    db "MID$"
kws_point:
    db "POINT"

; CLOAD body: TAPENM set
x_cload:
    call rdqname
    ld a,$01
    ld (LOADFL),a            ; inserts use LOADTOP while loading [10C-4a]
    ld hl,(CURPTR)
    push hl                  ; cl_detok reuses CURPTR as its insert body
    jp cl_try                ; pointer: restore before es_next [C 2026-11-30]
cl_try:
    call bk_hunt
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
    call bk_hunt           ; second sync between name and data
    ; Two-phase load [C 2026-12-13, gate 1].  A real S2 CSAVE writes
    ; the record stream with no idle between records, so detoking and
    ; inserting a record while the tape runs slips the reader's bit
    ; phase (our own CSAVE hides this with tpause; the oracle's tape
    ; does not).  Phase 1 buffers the raw stream, phase 2 expands it
    ; from RAM with the tape no longer needed.
    ld hl,(PTOP)
    ld de,$0080
    add hl,de
    ld (CLRP),hl             ; buffer write cursor, above the windows
    ld c,$00                 ; consecutive-$00 run counter
cl_buf:
    call rbyte               ; A = E = tape byte
    ld hl,(CLRP)
    ld (hl),a
    inc hl
    ld (CLRP),hl
    call clc
    jr z,cl_bufend           ; 10 x $00: end of the file
    ld de,(LOADTOPV)
    or a
    sbc hl,de
    jr c,cl_buf
    jp cl_om                 ; stream larger than free RAM
cl_bufend:
    ; slide the buffer up so it ends at LOADTOP: the store then grows
    ; from below towards records it has already consumed.
    ld hl,(PTOP)
    ld de,$0080
    add hl,de
    ex de,hl                 ; DE = buffer start
    ld hl,(CLRP)
    or a
    sbc hl,de                ; HL = buffer length
    ld b,h
    ld c,l
    ld hl,(LOADTOPV)
    or a
    sbc hl,bc
    push hl                  ; new buffer start
    ld hl,(CLRP)
    dec hl                   ; source end
    ld de,(LOADTOPV)
    dec de                   ; destination end (above the source)
    lddr
    pop hl
    ld (CLRP),hl             ; record read cursor
cl_rec:
    ld hl,(CLRP)
    ld e,(hl)                ; link lo
    inc hl
    ld a,(hl)                ; link hi
    inc hl
    or e
    jp z,cl_done             ; link $0000: end of program
    ld e,(hl)
    inc hl
    ld d,(hl)                ; line number
    inc hl
    ld (TMPFR),de
    ld (GTARG),hl            ; body (zero-terminated, in the buffer)
    ; the detok window [PTOP+$40, PTOP+$7F] and the insert itself must
    ; stay below the unread records
    ld de,(PTOP)
    ld a,e
    add a,$80
    ld e,a
    jr nc,clr1
    inc d
clr1:
    or a
    sbc hl,de
    jp c,cl_om               ; store has reached the unread records
    ld hl,(GTARG)            ; raw body over 63 bytes: malformed
    ld b,$40                 ; (the detok window holds one record)
clr2:
    ld a,(hl)
    or a
    jr z,cl_detok
    inc hl
    djnz clr2
    call clr_vars
    jp b_err
cl_detok:
    ; expand the buffered body above PTOP, NOT into LBUF: LBUF is the
    ; input line the command came from, and detoking over it would
    ; destroy the text es_next still has to check.  The ASCII expansion
    ; goes to [PTOP+$40, PTOP+$7F], above PTOP, so sl_ins's LDDR/LDIR
    ; never touches it.  [C 2026-11-30, buffered 2026-12-13]
    ld hl,(PTOP)
    ld de,$0040
    add hl,de
    ld (WRPTR),hl
    ld b,$00                 ; quote flag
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
    sub $80
    jp c,b_err               ; below $80: not a token byte
    cp $4b                   ; 75 entries
    jp nc,b_err              ; token not in the table: cannot LIST it
    ld (VARID),a             ; entry index [10C-4c]
    push bc                  ; B is cl_dloop's in-quote flag: keep it
    ld b,$00                 ; i
    ld hl,$0000              ; offset into RSTR
cl_dw:
    ld a,(VARID)
    cp b
    jr z,cl_dgot
    push hl
    ld a,b
    ld e,a
    ld d,$00
    ld hl,RLEN
    add hl,de
    ld a,(hl)                ; len(i)
    ld e,a
    ld d,$00
    pop hl
    add hl,de                ; offset += len(i)
    inc b
    jr cl_dw
cl_dgot:
    ld de,RSTR
    add hl,de                ; HL = keyword chars
    ld (TMPCUR),hl
    ld a,(VARID)
    ld e,a
    ld d,$00
    ld hl,RLEN
    add hl,de
    ld a,(hl)                ; len(idx)
    ld l,a
    ld h,$00
    ld de,(TMPCUR)           ; keyword chars
    pop bc                   ; quote flag back for cl_dloop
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
    ld hl,(GTARG)
    inc hl
    ld (CLRP),hl             ; next record follows the terminator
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
    jp cl_rec
cl_om:
    call clr_vars            ; inserts skipped it: leave a valid table
    jp b_om
cl_done:
    call clr_vars            ; inserts skip it while LOADFL is set
    ld hl,b_found
    call PRSTR
    ld hl,TAPENM
    ld b,$06
cl_show:
    ld a,(hl)
    or a
    jr z,cl_shown
    push hl
    call putcb
    pop hl
    inc hl
    djnz cl_show
cl_shown:
    call NEWLINE
    pop hl                   ; the input cursor saved at x_cload entry
    ld (CURPTR),hl
    ld hl,$0000
    ld (GTARG),hl             ; cl_detok used GTARG as its cursor; clear
    xor a                     ; it or el_stmt treats it as a pending GOTO
    ld (LOADFL),a            ; CLOAD over: typed ceiling applies again
    jp es_next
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
curch:                ; skip spaces; A = cursor char, HL = cursor [10C-4d]
    call skipsp
    call csd
    ret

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
    call advcur
    ret

; kw [10C-4c]: HL = keyword chars, B = length; Z = matched (cursor
; advanced past it), NZ = not matched and the cursor untouched.  The
; keyword text lives in the packed RSTR table (labeled substrings),
; so no separate keyword strings exist.  Self-contained: the compare
; position lives in DE, no TMPCUR save at the call sites.
kw:
    push hl
    ld de,(CURPTR)
kw_l:
    ld a,(hl)
    ex de,hl                ; HL = text, DE = keyword
    cp (hl)                 ; keyword char in A vs the text char
    ex de,hl                ; back: HL = keyword, DE = text
    jr nz,kw_no
    inc hl
    inc de
    djnz kw_l
    ld (CURPTR),de
    pop hl
    xor a
    ret
kw_no:
    pop hl
    ld a,$01
    or a
    ret

cv_ins:                       ; after an insert: a CLOAD in flight keeps
    ld a,(LOADFL)            ; its buffered records above PTOP intact and
    or a                     ; clears once at cl_done [C 2026-12-13]
    ret nz
clr_vars:
    ld hl,(PTOP)            ; the var table is PTOP..PTOP+VARSZ [10C-4a]
    ld (hl),$00
    ld de,(PTOP)            ; ldir propagates the zero forward: HL must
    inc de                  ; stay at the start byte, DE = start+1.  An
    ld bc,POLOFF-1          ; vars+descs+arrays [10C-4e]; ldir lesson
    ldir                    ; copied every byte onto itself, so the
                             ; table was never cleared.  [C 2026-11-30]
    ld hl,NTNUM             ; variable-name tables [C 2026-12-12]
    ld (hl),$00
    ld de,NTNUM+1
    ld bc,NTSZ-1
    ldir
    ld hl,(PTOP)            ; string pool cursor [10C-4e]
    ld de,POLOFF
    add hl,de
    ld (STRTOP),hl
    ld hl,$0000
    ld (DATPTR),hl          ; data cursor invalid too [10C-4d]
    xor a
    ld (STOPPED),a          ; RUN/NEW/CLEAR/edit kill CONT [10C-4g]
    ret

b_err:                       ; reached by call/jp/jr alike; SP unwinds
    xor a
    ld (LOADFL),a            ; no load in flight after an error [10C-4a]
    ld hl,b_errmsg
    jr b_err_p
b_om:                        ; ?OM: store or control-stack overflow
    ld hl,b_ommsg
    jr b_errx
; [C 2026-12-13] gate 2: the S2 oracle names these errors; the codes
; are Microsoft's two-letter ones (?SN is everything else)
b_ul:
    ld hl,b_ulmsg            ; GOTO/GOSUB/THEN to a missing line
    jr b_errx
b_dz:
    ld hl,b_dzmsg            ; division by zero
    jr b_errx
b_bs:
    ld hl,b_bsmsg            ; subscript out of range
    jr b_errx
b_rg:
    ld hl,b_rgmsg            ; RETURN without GOSUB
    jr b_errx
b_nf:
    ld hl,b_nfmsg            ; NEXT without FOR
    jr b_errx
b_od:
    ld hl,b_odmsg            ; READ past the last DATA
    jr b_errx
b_ov:
    ld hl,b_ovmsg            ; float overflow
b_errx:
    xor a
    ld (LOADFL),a
b_err_p:
    push hl                 ; [C 2026-12-12] MS shape: the message
    ld a,($3881)            ; starts on a fresh line and names the
    or a                    ; running line: ?SYNTAX IN 20
    call nz,NEWLINE
    pop hl
    call PRSTR
    xor a
    ld (CAPPTR),a           ; an error inside STR$ capture: print again
    ld (CAPPTR+1),a
    call isdir
    jr z,b_err_nl
    ld hl,b_inmsg
    call PRSTR
    ld hl,(CURLINE)
    inc hl
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    call prnum
b_err_nl:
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
    db "?SN ERROR",$00       ; [C 2026-12-13] MS form, as the S2 oracle
b_ommsg:
    db "?OM ERROR",$00
b_ulmsg:
    db "?UL ERROR",$00
b_dzmsg:
    db "?/0 ERROR",$00
b_bsmsg:
    db "?BS ERROR",$00
b_rgmsg:
    db "?RG ERROR",$00
b_nfmsg:
    db "?NF ERROR",$00
b_odmsg:
    db "?OD ERROR",$00
b_ovmsg:
    db "?OV ERROR",$00
b_inmsg:
    db " IN ",$00
b_found:
    db "FOUND: ",$00
b_breakmsg:
    db "BREAK IN ",$00
b_qmsg:
    db "? ",$00
b_byestr:
    db "BYE"
