; ---------------------------------------------------------------------------
; Stage 10: the language bank of the 16 KB synthetic product.
;
; Mapped at $A000-$BFFF (the machine's second cartridge window), entered
; from the Stage 9 monitor with CALL A000.  This file currently holds
; the entry stub: the Stage 10C BASIC interpreter grows here.
;
; Monitor interface (fixed entry points in the 8 KB monitor image,
; documented as the inter-bank contract; do not renumber without
; updating both products):
;   PUTC    $0286   print A, handles cursor and scroll
;   PRSTR   $0311   print NUL-terminated string at (HL)
;   NEWLINE $0301   CR/LF
; The monitor's CALL command pushes a return address, so RET here
; returns to the monitor prompt.
;
; [S 2026-11-29] stage-10.md; stub implemented [C 2026-11-29].
; ---------------------------------------------------------------------------
    org $a000

PUTC    EQU $0286
PRSTR   EQU $0311
NEWLINE EQU $0301

basic:
    ld hl,b_msg1
    call PRSTR
    ld hl,b_msg2
    call PRSTR
    ld hl,b_msg3
    call PRSTR
    ret

b_msg1:
    db "SYNTH BASIC 0.1",$0a,$00
b_msg2:
    db "STAGE 10C INTERPRETER NOT YET IMPLEMENTED",$0a,$00
b_msg3:
    db "RETURNING TO MONITOR",$0a,$00
