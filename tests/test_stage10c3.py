# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-3 tests: token-format CSAVE / CLOAD, ?OM.

The 16 KB product's language bank writes tokenized program records to
tape (CSAVE "NAME") and reads them back (CLOAD "NAME", merging over
the resident program), using the monitor's own byte codec.  A distinct
?OM covers store overflow (CLOAD keeps the stage/detok windows clear
of the reader's stack, LOADTOP) and control-stack overflow.
Design: synth/basic.asm header and docs/aquarius/stage-10.md
"10C-3 design decisions".  [C 2026-11-30]

Media-free: images build from source; tape signals are recorded from
a live machine through the emulator's TapeDeck and played back the
same way, so no ROM or tape files are needed.

Crafted-tape gotchas pinned by these tests [C 2026-11-30]:
- Multi-record crafted data needs a tpause (~160kT steady level 1,
  the stop-bit level) after EACH record, like the ROM's own CSAVE:
  an edge-waiting reader cannot resync inside an active zero-byte
  run, it edge-locks mid-cell and stays one cell behind.
- A $00 link-lo byte right after the second sync also feeds the
  consecutive-zero counter, so the record's own terminator arrives
  with c>1 and is treated as end-gap (record silently skipped).
  Crafted links must be cumulative tokenized addresses (nonzero).
- parse_file_block cuts the data at the first 10-zero run, which
  starts one byte early: the last record's body terminator begins
  the gap run, so data == expected[:-1] for a full save.
- FOUND prints only at cl_done (deferred, per the stage-9 framing
  lesson), so absence of FOUND means the load never completed.
"""
import unittest

from aquarius.machine import AquariusMachine
from aquarius.cassette import (TapeDeck, byte_frame, sync_block, file_block,
                               parse_file_block, END_ZEROS)
from synth.build import build
from synth.tokens import tokenize_body

TPAUSE_T = 160000          # ROM tpause: ~160kT idle, line low (tw_byte)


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


def record_save(lines, name):
    """Type a program into a recorder machine, CSAVE it, return pulses."""
    m = bank_machine()
    deck = TapeDeck()
    deck.attach_recorder(m)      # hook the tape port before CSAVE runs
    for line in lines:
        enter(m, line)
    enter(m, 'CSAVE "%s"' % name, settle=50)
    m.run(400)
    return deck.recorded_pulses()


def crafted_tape(name, records):
    """[(lineno, body_text)] -> full CSAVE-format pulse list.

    Records carry cumulative tokenized-address links (nonzero) and a
    tpause after each one, exactly like the ROM's CSAVE output.
    """
    toks = [(num, tokenize_body(body)) for num, body in records]
    total = 0x3B00 + sum(5 + len(t) for _, t in toks)
    pos = 0x3B00
    pulses = []
    pulses += sync_block()
    for ch in bytes(name) + b"\x00" * (6 - len(name)):
        pulses += byte_frame(ch)
    pulses += sync_block()
    for i, (num, tok) in enumerate(toks):
        pos += 5 + len(tok)
        link = pos if i + 1 < len(toks) else total
        for b in (link.to_bytes(2, "little") + num.to_bytes(2, "little")
                  + tok + b"\x00"):
            pulses += byte_frame(b)
        pulses.append((TPAUSE_T, 0))   # idle low = port high [C 2026-12-12]
    for _ in range(END_ZEROS):
        pulses += byte_frame(0x00)
    return pulses


class TapeCase(unittest.TestCase):

    def setUp(self):
        self.m = bank_machine()
        text = self.m.bus.screen_text().decode("latin1")
        self.assertIn("SYNTH BASIC 0.1", text)

    # helpers -------------------------------------------------------------
    def command_output(self, line, settle=400, max_rows=10):
        enter(self.m, line, settle)
        rows = rows_of(self.m.bus.screen_text().decode("latin1"))
        flat = line.replace(" ", "")
        idx = max(i for i, r in enumerate(rows)
                  if r.startswith("]") and flat in r.replace(" ", ""))
        out = []
        for r in rows[idx + 1:idx + 1 + max_rows]:
            if r.rstrip().startswith("]"):
                break
            if r.strip():
                out.append(r.strip())
        return out

    def cload(self, pulses, name, run_frames=700):
        TapeDeck().play(self.m, pulses)
        enter(self.m, 'CLOAD "%s"' % name, settle=50)
        self.m.run(run_frames)

    def screen(self):
        return " ".join(rows_of(self.m.bus.screen_text().decode("latin1")))

    # round trip ------------------------------------------------------------
    def test_01_csave_cload_round_trip(self):
        prog = ['10 PRINT "HI"', '20 FOR I=1 TO 3', '30 PRINT I',
                '40 NEXT I', '50 IF I<=1 THEN 20', '60 PRINT "DONE"']
        self.cload(record_save(prog, "T"), "T")
        self.assertIn("FOUND: T", self.screen())
        self.assertEqual(self.command_output("LIST"), prog)
        self.assertEqual(self.command_output("RUN"),
                         ["HI", "1", "2", "3", "DONE"])

    def test_02_cload_no_stray_error(self):
        # a stale GTARG after the load used to fire a bogus ?SN ERROR
        self.cload(record_save(['10 PRINT 1'], "T"), "T")
        self.assertEqual(self.command_output("LIST"), ["10 PRINT 1"])
        self.assertNotIn("?SN ERROR", self.screen())

    def test_03_recorded_bytes_match_tokenizer(self):
        prog = ['10 PRINT "HI"', '20 FOR I=1 TO 3', '30 PRINT I']
        pulses = record_save(prog, "T")
        name, data = parse_file_block(pulses)
        self.assertEqual(bytes(name), b"T\x00\x00\x00\x00\x00")
        toks = [(10, 'PRINT "HI"'), (20, "FOR I=1 TO 3"),
                (30, "PRINT I")]
        expected = bytearray()
        total = 0x3B00 + sum(5 + len(tokenize_body(b)) for _, b in toks)
        pos = 0x3B00
        for i, (num, body) in enumerate(toks):
            tok = tokenize_body(body)
            pos += 5 + len(tok)
            link = pos if i + 1 < len(toks) else total
            expected += link.to_bytes(2, "little")
            expected += num.to_bytes(2, "little")
            expected += tok + b"\x00"
        self.assertEqual(data, bytes(expected[:-1]))   # gap-run artifact
        self.assertEqual(expected[-1], 0)

    def test_04_name_skip(self):
        # two files on one tape: CLOAD must skip the wrong name
        first = record_save(['10 PRINT 1'], "AA")
        second = record_save(['10 PRINT 2'], "BB")
        self.cload(first + second, "BB")
        self.assertEqual(self.command_output("LIST"), ["10 PRINT 2"])

    def test_05_cload_merges(self):
        enter(self.m, "10 PRINT 1")
        self.cload(record_save(['20 PRINT 2'], "T"), "T")
        self.assertEqual(self.command_output("LIST"),
                         ["10 PRINT 1", "20 PRINT 2"])

    # tokenizer coverage ------------------------------------------------------
    def test_06_rem_passthrough(self):
        prog = ['10 REM FOR GOTO X', '20 PRINT 5']
        self.cload(record_save(prog, "T"), "T")
        self.assertEqual(self.command_output("LIST"), prog)

    def test_07_quotes_verbatim(self):
        prog = ['10 PRINT "FOR NEXT LIST"']
        self.cload(record_save(prog, "T"), "T")
        self.assertEqual(self.command_output("LIST"), prog)
        self.assertEqual(self.command_output("RUN"), ["FOR NEXT LIST"])

    def test_08_relop_pairs_round_trip(self):
        prog = ['10 IF 2>=1 THEN PRINT 5', '20 IF 1<>2 THEN PRINT 6',
                '30 IF 3<=2 THEN PRINT 7']
        self.cload(record_save(prog, "T"), "T")
        self.assertEqual(self.command_output("LIST"), prog)
        self.assertEqual(self.command_output("RUN"), ["5", "6"])

    # errors ----------------------------------------------------------------
    def test_09_unknown_token_syntax(self):
        data = (b"\x2d\x3b"        # link (nonzero)
                b"\x0a\x00"        # line 10
                b"\xd0\x00")       # body: token $d0, terminator
        self.cload(file_block(b"X", data), "X")
        self.assertIn("?SN ERROR", self.screen())

    def test_10_store_overflow_om(self):
        # 40 x 45-byte records: the load must end in ?OM once the
        # stage/detok windows would meet the reader's stack (LOADTOP)
        records = [(10 * (i + 1), "X" * 40) for i in range(40)]
        self.cload(crafted_tape(b"B", records), "B", run_frames=3000)
        self.assertIn("?OM", self.screen())

    def test_11_body_over_63_syntax(self):
        data = (b"\x2d\x3b" + b"\x0a\x00" + b"A" * 70 + b"\x00")
        self.cload(file_block(b"X", data), "X")
        self.assertIn("?SN ERROR", self.screen())

    def test_12_for_depth_om(self):
        # control stack holds 6 frames ($3A90-$3B00 / 16): the 7th FOR
        # is ?OM.  One FOR per line: a single line cannot hold 7 FORs
        # (64-byte LBUF).
        lines = ["%d FOR %s=1TO2" % (10 * (i + 1), chr(ord("A") + i))
                 for i in range(8)]
        for line in lines:
            enter(self.m, line)
        self.assertEqual(self.command_output("RUN"), ["?OM ERROR IN 70"])  # [C 2026-12-12] errors name the line

    def test_13_csave_name_errors(self):
        self.assertEqual(self.command_output('CSAVE T'), ["?SN ERROR"])
        self.assertEqual(self.command_output('CSAVE ""'), ["?SN ERROR"])
        self.assertEqual(self.command_output('CSAVE "ABCDEFG"'),
                         ["?SN ERROR"])

    def test_14_cload_then_edit(self):
        # the loaded program is ordinary program text: editable
        self.cload(record_save(['10 PRINT 1', '20 PRINT 2'], "T"), "T")
        self.assertEqual(self.command_output("10"), [])
        self.assertEqual(self.command_output("LIST"), ["20 PRINT 2"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
