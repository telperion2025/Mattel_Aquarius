# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10A tests: the Aquarius BASIC token table and format tooling.

The fixture below was captured 2026-11-29 [C] by typing probe lines
into the real S2 BASIC ROM (locally supplied oracle, per the media
doctrine) running in our own emulator and CSAVE-ing; the recording was
decoded with the reference cassette codec.  Every token byte in
synth/tokens.py is pinned by this fixture or the probes recorded in
docs/aquarius/basic-format.md.
"""
import unittest

from synth.tokens import TOKENS, detokenize_body, tokenize_body, walk_program

# Oracle-captured probe program (560 bytes), name "PROBE".
PROBE_HEX = (
    "0b390a008320312c320013391400842058001e391e0085204128312900"
    "263928008620580030393200872058b031003d393c009020582088203130"
    "0045394600912058004b395000920059395a009320a241285829b05800"
    "673964009420333030302c36350072396e009c28312c3129007d3978009d"
    "28312c312900873982009e20312c310093398c009520a035293b58009f39"
    "96009520a335293b5800a839a0004124b0a400b239aa0058b0a6203100c4"
    "39b400812049b03120a1203220a7203300d039be0058b0a24128312900"
    "db39c80058b0b228312900e639d20058b0b328312900f139dc0058b0b428"
    "312900fc39e60058b0b528302900073af00058b0b628302900123afa00"
    "58b0b7283029001d3a040158b0b828302900283a0e0158b0b92834290033"
    "3a180158b0bb283229003e3a220158b0bc28312900493a2c0158b0bd2831"
    "2900543a360158b0be283129005f3a400158b0bf283129006a3a4a0158b0"
    "c028312900783a540158b0c128333030302900843a5e014124b0c3283129"
    "00913a680158b0c42822312229009e3a720158b0c5282241222900af3a7c"
    "014124b0c728224142222c312900c03a86014124b0c828224142222c3129"
    "00d33a90014124b0c928224142222c312c312900e03a9a0158b0ca28312c31"
    "2900ec3aa40158b03120ad203200f83aae0158b03120ae203200023bb801"
    "58b032ac3200323bde038e2052554e20434f4e54204c495354204c4c4953"
    "5420434c45415220434c4f4144204353415645204e4557"
)
PROBE = bytes.fromhex(PROBE_HEX)

# exactly what was typed into the oracle, per line
TYPED = [
    (10, "DATA 1,2"), (20, "INPUT X"), (30, "DIM A(1)"),
    (40, "READ X"), (50, "LET X=1"), (60, "ON X GOTO 10"),
    (70, "LPRINT X"), (80, "COPY"), (90, "DEF FNA(X)=X"),
    (100, "POKE 3000,65"), (110, "PSET(1,1)"), (120, "PRESET(1,1)"),
    (130, "SOUND 1,1"), (140, "PRINT TAB(5);X"),
    (150, "PRINT SPC(5);X"), (160, "A$=INKEY$"), (170, "X=NOT 1"),
    (180, "FOR I=1 TO 2 STEP 3"), (190, "X=FNA(1)"),
    (200, "X=SGN(1)"), (210, "X=INT(1)"), (220, "X=ABS(1)"),
    (230, "X=USR(0)"), (240, "X=FRE(0)"), (250, "X=LPOS(0)"),
    (260, "X=POS(0)"), (270, "X=SQR(4)"), (280, "X=LOG(2)"),
    (290, "X=EXP(1)"), (300, "X=COS(1)"), (310, "X=SIN(1)"),
    (320, "X=TAN(1)"), (330, "X=ATN(1)"), (340, "X=PEEK(3000)"),
    (350, "A$=STR$(1)"), (360, 'X=VAL("1")'), (370, 'X=ASC("A")'),
    (380, 'A$=LEFT$("AB",1)'), (390, 'A$=RIGHT$("AB",1)'),
    (400, 'A$=MID$("AB",1,1)'), (410, "X=POINT(1,1)"),
    (420, "X=1 AND 2"), (430, "X=1 OR 2"), (440, "X=2^2"),
    (990, "REM RUN CONT LIST LLIST CLEAR CLOAD CSAVE NEW"),
]


class TestWalkProgram(unittest.TestCase):

    def test_oracle_capture_lists_to_typed_source(self):
        lines = walk_program(PROBE)
        self.assertEqual(lines, TYPED)

    def test_line_numbers_and_count(self):
        lines = walk_program(PROBE)
        self.assertEqual(len(lines), 45)
        self.assertEqual([ln for ln, _ in lines],
                         [ln for ln, _ in TYPED])

    def test_rejects_machine_code(self):
        # a TOSEC machine-code tape body: links are not RAM pointers
        code = bytes.fromhex("00000000d5c501f7003e07ed7901f6003effed79")
        with self.assertRaises(ValueError):
            walk_program(code)


class TestRoundTrip(unittest.TestCase):

    def test_tokenize_matches_oracle_bytes(self):
        pos = 0
        for lineno, text in TYPED:
            end = PROBE.find(b"\x00", pos + 4)
            if end < 0:
                end = len(PROBE)
            body = PROBE[pos + 4:end]
            self.assertEqual(tokenize_body(text), body,
                             "line %d: tokenizer != oracle bytes" % lineno)
            pos = end + 1

    def test_detokenize_tokenize_idempotent(self):
        for _, text in TYPED:
            again = detokenize_body(tokenize_body(text))
            self.assertEqual(again, text)


class TestTokenTable(unittest.TestCase):

    def test_table_is_complete_and_canonical(self):
        # 62 keywords + 8 operators/comparisons; no collisions
        self.assertEqual(len(TOKENS), len(set(TOKENS.values())))
        self.assertEqual(len(TOKENS), 75)
        # statements $80-$9F, keywords/operators/functions through $CA
        self.assertEqual(sorted(TOKENS)[0], 0x80)

    def test_spot_values(self):
        self.assertEqual(TOKENS[0x95], "PRINT")
        self.assertEqual(TOKENS[0x88], "GOTO")
        self.assertEqual(TOKENS[0xBA], "RND")
        self.assertEqual(TOKENS[0xC6], "CHR$")
        self.assertEqual(TOKENS[0xAD], "AND")


if __name__ == "__main__":
    unittest.main()
