# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10 release gate 2: the Tier 1 set against the real S2 ROM.

[C 2026-12-13] Each case is a short program typed through the emulated
keyboard and RUN.  The expected screen lines are the real Mattel S2
ROM's output (oracle doctrine), captured in our emulator and pinned
here so the synthetic BASIC is checked on every checkout; with the
locally supplied ROMs present, the pins are re-verified against the
real ROM itself.  Comparison ignores letter case: the oracle prints
"Break in 10" and "?UL Error in 10", ours "BREAK IN 10" and
"?UL ERROR IN 10" (our messages are upper case throughout).

Fixes this gate drove: six-digit rounding and the MS fixed/E rule in
PRINT (1E+06, 1.23457E+08, 1E-05), E-notation literals, two comma
zones on the 38-column line, the MS error codes ?UL ?/0 ?BS ?RG ?NF
(and ?OD ?OV ?SN), and GOSUB n:stmt.

Media: the oracle half skips without decoded/roms/aq_s2.u2 and aq2.u5
(never committed, docs/aquarius/media.md).
"""
import unittest
from pathlib import Path

from aquarius.machine import AquariusMachine
from synth.build import build
from tools.type_in import boot_basic, type_in, screen_rows

ROOT = Path(__file__).resolve().parent.parent
ROMS = ROOT / "decoded" / "roms"
HAVE_ROMS = (ROMS / "aq_s2.u2").exists() and (ROMS / "aq2.u5").exists()

CASES = [
    (['10 PRINT 1+2*3-4/2', '20 PRINT 2^10;-3^2;7/3'],
     [' 5', ' 1024-9 2.33333']),
    (['10 A=5:LET B=A*2:PRINT A;B', '20 PRINT A=5;A<>5;A<6;A>=5;A<=4'],
     [' 5 10', '-1 0-1-1 0']),
    (['10 FOR I=1 TO 10 STEP 3:PRINT I;:NEXT', '20 FOR J=5 TO 1 STEP -2:PRINT J;:NEXT J:PRINT'],
     [' 1 4 7 10 5 3 1']),
    (['10 GOSUB 50:PRINT "B":END', '50 PRINT "A":RETURN'],
     ['A', 'B']),
    (['10 GOTO 30', '20 PRINT "NO"', '30 PRINT "YES"'],
     ['YES']),
    (['10 IF 1 THEN PRINT "T"', '20 IF 0 THEN PRINT "F"', '30 IF 2>1 THEN 50', '40 PRINT "X"', '50 PRINT "E"'],
     ['T', 'E']),
    (['10 READ A,B$,C', '20 PRINT A;B$;C', '30 RESTORE:READ D:PRINT D', '40 DATA 7,HELLO,-2.5'],
     [' 7HELLO-2.5', ' 7']),
    (['10 DIM A(3,2):A(3,2)=9:A(1,1)=4', '20 PRINT A(3,2);A(1,1);A(0,0)'],
     [' 9 4 0']),
    (['10 POKE 12500,77:PRINT PEEK(12500)'],
     [' 77']),
    (['10 PRINT 1 AND 3;1 OR 2;NOT 0;NOT -1', '20 PRINT 5 AND 0,3 OR 4'],
     [' 1 3-1 0', ' 0             7']),
    (['10 PRINT INT(3.7);INT(-3.2);ABS(-5);SGN(0);SGN(9);SQR(16)'],
     [' 3-4 5 0 1 4']),
    (['10 A$="HELLO WORLD"', '20 PRINT LEN(A$);LEFT$(A$,3);RIGHT$(A$,2);MID$(A$,4,3)', '30 PRINT VAL("12.5");ASC("A");CHR$(66);STR$(42)'],
     [' 11HELLDLO', ' 12.5 65B 42']),
    (['10 A$="AB"+"CD":B$=A$+A$:PRINT B$;LEN(B$)'],
     ['ABCDABCD 8']),
    (['10 PRINT 1/3;100000*10;.001;1E10;-0.5'],
     [' .333333 1E+06 1E-03 1E+10-.5']),
    (['10 PRINT 123456789;1E-5;3.14159;2/3*3'],
     [' 1.23457E+08 1E-05 3.14159 2']),
    (['10 X=RND(1):PRINT X>=0 AND X<1'],
     ['-1']),
    (['10 PRINT "A","B","C"', '20 PRINT "X";:PRINT "Y"'],
     ['A             B', 'C', 'XY']),
    (['10 FOR I=1 TO 3:FOR J=1 TO 2:PRINT I*J;:NEXT J,I:PRINT'],
     [' 1 2 2 4 3 6']),
    (['10 A=1:A=A+1:PRINT A:CLEAR:PRINT A'],
     [' 2', ' 0']),
    (['10 PRINT "S":STOP:PRINT "T"'],
     ['S', 'Break in 10']),
    (['10 END:PRINT "Z"'],
     []),
    (['10 GOTO 99'],
     ['?UL Error in 10']),
    (['10 PRINT 1/0'],
     ['?/0 Error in 10']),
    (['10 DIM A(2):PRINT A(3)'],
     ['?BS Error in 10']),
    (['10 RETURN'],
     ['?RG Error in 10']),
    (['10 NEXT'],
     ['?NF Error in 10']),
    (['10 PRINT 1:REM IGNORED:PRINT 2', '20 PRINT 3'],
     [' 1', ' 3']),
    (['10 X$=INKEY$:PRINT LEN(X$)'],
     [' 0']),
    (['10 PRINT ASC("Z")-ASC("A");CHR$(65)+CHR$(90)', '20 PRINT "A"<"B";"B"="B";"AB">"A"'],
     [' 25AZ', '-1-1-1']),
    (['10 FOR I=1 TO 0:PRINT "IN":NEXT:PRINT "OUT";I'],
     ['IN', 'OUT 2']),
]

IMG = None


def img():
    global IMG
    if IMG is None:
        IMG = build()
    return IMG


def norm(rows):
    return [r.upper() for r in rows]


def run_ours(prog):
    m = boot_basic(img())
    type_in(m, prog)
    type_in(m, ["RUN"], settle=120)
    rows = [r for r in screen_rows(m) if r.strip()]
    i = max(k for k, r in enumerate(rows) if r == "] RUN")
    out = rows[i + 1:]
    if out and out[-1] == "]":
        out = out[:-1]
    return out


def boot_real():
    m = AquariusMachine((ROMS / "aq_s2.u2").read_bytes(),
                        (ROMS / "aq2.u5").read_bytes(), rom_variant="s2")
    m.run(90)
    kb = m.bus.keyboard
    kb.key_down(45)          # RETURN at the S2 title screen
    m.run(12)
    kb.key_up(45)
    m.run(30)
    return m


def run_real(prog, gap=14):
    m = boot_real()
    kb = m.bus.keyboard
    for line in prog + ["RUN"]:
        for ch in line + "\r":
            kb.press(ch)
            m.run(gap)
            kb.release(ch)
            m.run(gap)
    m.run(120)
    t = m.bus.screen_text().decode("latin1")
    rows = [t[i + 1:i + 40].rstrip() for i in range(0, len(t), 40)]
    rows = [r for r in rows if r.strip()]
    i = max(k for k, r in enumerate(rows) if r.strip() == "RUN")
    out = rows[i + 1:]
    return out[:out.index("Ok")] if "Ok" in out else out


class Gate2Synth(unittest.TestCase):
    """Ours against the pinned oracle output (media-free)."""

    def test_cases(self):
        for prog, want in CASES:
            with self.subTest(prog=prog):
                self.assertEqual(norm(run_ours(prog)), norm(want))


@unittest.skipUnless(HAVE_ROMS, "decoded S2 ROMs not supplied")
class Gate2Oracle(unittest.TestCase):
    """The pins themselves, re-read from the real S2 ROM."""

    def test_pins(self):
        for prog, want in CASES:
            with self.subTest(prog=prog):
                self.assertEqual(run_real(prog), want)


if __name__ == "__main__":
    unittest.main()
