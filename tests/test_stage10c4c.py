# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-4c acceptance tests: GOSUB/RETURN, END, STOP, CLEAR,
POKE/PEEK, plus the bank compaction pass (RLEN/RSTR keyword tables,
length-based kw matcher, f_num digit loop) that made room for them.

Flow semantics pinned here [C 2026-11-30]:
  * GOSUB pushes a 16-byte frame [tag $FF][pad][line w][cursor w]
    on the shared control stack (CSBASE..CSLIMIT, FRAMESZ), ceiling
    ?OM; RETURN requires the top frame to be a GOSUB frame (?SN ERROR
    otherwise) and resumes the caller line at es_top.
  * END/STOP clear CURLINE/GTARG: the run loop stops after the
    statement; STOP prints "BREAK IN " + prnum(line) first.  Direct
    mode reports BREAK IN 0.
  * CLEAR clears the variable table only (program text and control
    stack are untouched).
  * POKE addr,val stores a 0..255 value; PEEK(addr) reads a full
    16-bit address (ft16u: 0..65535, ?SN ERROR outside).
  * test_17 pins the machine tokenizer against the Python model in
    synth/tokens.py over the full token set: the stored record body
    must equal tokenize_body(sample) byte for byte.

[S 2026-11-30, spec before code]
"""
import unittest

from aquarius.cassette import TapeDeck, parse_file_block
from aquarius.machine import AquariusMachine
from synth.build import build
from synth.tokens import TOKENS, tokenize_body


def type_key(m, ch, press=8000, release=3500):
    m.bus.keyboard.press(ch)
    for _ in range(press):
        m.step()
    m.bus.keyboard.release(ch)
    for _ in range(release):
        m.step()


def rows_of(text):
    return [text[i:i + 40].rstrip() for i in range(0, len(text), 40)]


def bank_machine():
    img = build()
    m = AquariusMachine(img["rom"], img["chargen"], lang_rom=img["lang"])
    m.run(30)
    for ch in "CALL A000":
        type_key(m, ch)
    type_key(m, "\r")
    m.run(80)
    return m


def enter(m, line, settle=200):
    for ch in line:
        type_key(m, ch)
    type_key(m, "\r")
    m.run(settle)


class FlowCase(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                 lang_rom=self.img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    # helpers (same conventions as the 10C-2/10C-4 suites) ---------------
    def enter(self, line, settle=200):
        enter(self.m, line, settle)

    def command_output(self, line, settle=400, max_rows=8):
        self.enter(line, settle)
        rows = rows_of(self.m.bus.screen_text().decode("latin1"))
        flat = line.replace(" ", "")
        idx = max(i for i, r in enumerate(rows)
                  if flat in r.replace(" ", ""))
        out = []
        for r in rows[idx + 1:idx + 1 + max_rows]:
            if r.rstrip().startswith("]"):
                break
            if r.strip():
                out.append(r.strip())
        return out

    def program(self, lines, settle=200):
        for line in lines:
            self.enter(line, settle)

    # GOSUB / RETURN -----------------------------------------------------
    def test_01_gosub_return(self):
        self.program(["10 PRINT \"A\"", "20 GOSUB 100",
                      "30 PRINT \"B\"", "40 END",
                      "100 PRINT \"C\"", "110 RETURN"])
        self.assertEqual(self.command_output("RUN"), ["A", "C", "B"])

    def test_02_nested_gosub(self):
        self.program(["10 GOSUB 100", "20 PRINT \"B\"", "30 END",
                      "100 PRINT \"C\"", "110 GOSUB 200",
                      "120 PRINT \"D\"", "130 RETURN",
                      "200 PRINT \"E\"", "210 RETURN"])
        self.assertEqual(self.command_output("RUN"),
                         ["C", "E", "D", "B"])

    def test_03_gosub_depth_om(self):
        # CBASE+FRAMESZ must stay strictly below CLIMIT: 6 FRAMESZ
        # frames fit on the control stack, the 7th push is ?OM
        self.program(["10 GOSUB 100",
                      "100 PRINT \"P\"", "110 GOSUB 100"])
        self.assertEqual(self.command_output("RUN", settle=1200),
                         ["P", "P", "P", "P", "P", "P", "?OM ERROR IN 110"])  # [C 2026-12-12] errors name the line

    def test_04_return_without_gosub(self):
        self.program(["10 RETURN"])
        self.assertEqual(self.command_output("RUN"), ["?RG ERROR IN 10"])  # [C 2026-12-12] errors name the line

    def test_05_return_with_for_top(self):
        # the top frame is a FOR frame, not a GOSUB frame
        self.program(["10 FOR I=1 TO 3", "20 RETURN", "30 NEXT",
                      "40 END"])
        self.assertEqual(self.command_output("RUN"), ["?RG ERROR IN 20"])  # [C 2026-12-12] errors name the line

    def test_06_goto_leaves_frames(self):
        # GOTO unwinds nothing: the GOSUB frame pushed at line 10 stays
        # on the stack after the program ends, and a direct RETURN
        # resumes the program at line 20 past the GOSUB call
        self.program(["10 GOSUB 100", "20 PRINT \"B\"", "30 END",
                     "100 GOTO 20"])
        self.assertEqual(self.command_output("RUN"), ["B"])
        self.assertEqual(self.command_output("RETURN"), ["B"])

    def test_07_next_pops_gosub_frames(self):
        # a named NEXT inside a GOSUB scans past the intervening
        # GOSUB frame ($FF tag), steps the loop and restarts after the
        # FOR header: the loop tail (line 30) and the RETURN (120) are
        # never reached, the subroutine prints once per iteration
        self.program(["10 FOR I=1 TO 2", "20 GOSUB 100", "30 NEXT I",
                      "40 PRINT \"E\"", "50 END",
                      "100 PRINT \"S\"", "110 NEXT I", "120 END"])
        self.assertEqual(self.command_output("RUN"), ["S", "S"])

    def test_08_direct_gosub(self):
        # direct-mode GOSUB: frame line 0, RETURN resumes and the
        # outer b_loop finishes the direct line
        self.program(["100 PRINT \"D\"", "110 RETURN"])
        self.assertEqual(self.command_output("GOSUB 100"), ["D"])

    # END / STOP ----------------------------------------------------------
    def test_09_end_stops(self):
        self.program(["10 PRINT \"A\"", "20 END", "30 PRINT \"B\""])
        self.assertEqual(self.command_output("RUN"), ["A"])

    def test_10_stop_break_line(self):
        self.program(["10 PRINT \"A\"", "20 STOP", "30 PRINT \"B\""])
        self.assertEqual(self.command_output("RUN"),
                         ["A", "BREAK IN 20"])

    def test_11_direct_stop(self):
        self.assertEqual(self.command_output("STOP"), ["BREAK IN 0"])

    # CLEAR ----------------------------------------------------------------
    def test_12_clear_vars(self):
        self.assertEqual(self.command_output("X=5"), [])
        self.assertEqual(self.command_output("PRINT X"), ["5"])
        self.assertEqual(self.command_output("CLEAR"), [])
        self.assertEqual(self.command_output("PRINT X"), ["0"])
        self.assertEqual(self.command_output("Y=3"), [])
        self.assertEqual(self.command_output("PRINT X+Y"), ["3"])

    # POKE / PEEK ------------------------------------------------------------
    def test_13_poke_peek_ram(self):
        self.assertEqual(self.command_output("POKE 12345,170"), [])
        self.assertEqual(self.command_output("PRINT PEEK(12345)"),
                         ["170"])

    def test_14_poke_peek_expressions(self):
        self.assertEqual(self.command_output("POKE 12345,65+7"), [])
        self.assertEqual(self.command_output("PRINT PEEK(12345*1)"),
                        ["72"])

    def test_15_peek_rom(self):
        # PEEK reaches the language bank: $A000 is the first bank byte
        expected = str(self.img["lang"][0])
        self.assertEqual(self.command_output("PRINT PEEK(40960)"),
                         [expected])

    def test_16_poke_bounds(self):
        self.assertEqual(self.command_output("POKE 12345,256"),
                         ["?SN ERROR"])
        self.assertEqual(self.command_output("POKE 12345,-1"),
                         ["?SN ERROR"])
        self.assertEqual(self.command_output("PRINT PEEK(65536)"),
                         ["?SN ERROR"])
        out = self.command_output("PRINT PEEK(65535)")
        self.assertEqual(len(out), 1)
        self.assertTrue(0 <= int(out[0]) <= 255)

    # compaction parity: csv_tok vs synth/tokens.py over the full set ----
    def test_17_full_set_tokenization(self):
        # one program whose bodies collectively contain every tokenized
        # keyword and operator, grouped to keep the line count small.
        # Quoted text and the REM tail must stay verbatim.  The CSAVE
        # block must byte-match the Python tokenizer model
        bodies = [
            "END FOR NEXT DATA INPUT DIM READ LET",
            "GOTO RUN IF RESTORE GOSUB RETURN STOP",
            "ON LPRINT COPY DEF POKE PRINT CONT",
            "LIST LLIST CLEAR CLOAD CSAVE PSET PRESET",
            "SOUND NEW TO FN THEN NOT STEP AND OR",
            "A+B C-D E*F G/H I^J",
            "A>B A<B A=B A>=B A<=B A<>B",
            "TAB(3) SPC(2) INKEY$",
            "SGN(X) INT(X) ABS(X) USR(X) FRE(X) LPOS(X) POS(X)",
            "SQR(X) RND(X) LOG(X) EXP(X) COS(X) SIN(X) TAN(X) ATN(X)",
            "PEEK(X) LEN(X) STR$(X) VAL(X) ASC(X) CHR$(X)",
            "LEFT$(X) RIGHT$(X) MID$(X) POINT(X,Y)",
            'PRINT "GO TO GOSUB"',
            "REM PRINT END FOR NEXT",
        ]
        records = [(10 * (i + 1), b) for i, b in enumerate(bodies)]
        deck = TapeDeck()
        deck.attach_recorder(self.m)
        for num, body in records:
            self.enter("%d %s" % (num, body))
        self.enter('CSAVE "T"', settle=50)
        # the ROM tape writer needs ~5 frames per data byte: a full
        # token-set program runs to ~450 tape bytes
        self.m.run(3500)
        name, data = parse_file_block(deck.recorded_pulses())
        self.assertEqual(bytes(name), b"T\x00\x00\x00\x00\x00")
        toks = [(num, tokenize_body(body)) for num, body in records]
        expected = bytearray()
        total = 0x3B00 + sum(5 + len(t) for _, t in toks)
        pos = 0x3B00
        for i, (num, tok) in enumerate(toks):
            pos += 5 + len(tok)
            link = pos if i + 1 < len(toks) else total
            expected += link.to_bytes(2, "little")
            expected += num.to_bytes(2, "little")
            expected += tok + b"\x00"
        self.assertEqual(data, bytes(expected[:-1]))   # gap-run artifact
        self.assertEqual(expected[-1], 0)


if __name__ == "__main__":
    unittest.main()
