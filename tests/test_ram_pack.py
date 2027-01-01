# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""1.1: the synthetic BASIC uses a 16 KB RAM pack.

1.0 shipped with the program store, string pool and CLOAD buffer capped
inside the stock 4 KB ($3B00-$3F60, about 1.1 KB).  At BASIC entry
memcfg now sizes those ceilings to the RAM present: stock values on a
bare machine, the same values $4000 higher when a 16K+ pack is fitted
and the monitor's stack sits at $7FE0.  [C 2026-12-14]

All synthetic images, no user media needed.
"""
import unittest

from aquarius.cassette import TapeDeck, file_block
from aquarius.machine import AquariusMachine
from synth.build import build
from synth.tokens import tokenize_body
from tools.type_in import screen_rows, type_in, type_key

STRCAPV, LOADTOPV, TYPETOPV, GCTHRV = 0x39B2, 0x39B4, 0x39B6, 0x39B8

_IMG = None


def img():
    global _IMG
    if _IMG is None:
        _IMG = build()
    return _IMG


def boot(pack_kb, before_entry=None):
    i = img()
    m = AquariusMachine(i["rom"], i["chargen"], lang_rom=i["lang"],
                        ram_pack_kb=pack_kb)
    m.run(30)
    if before_entry:
        before_entry(m)
    for ch in "CALL A000\r":
        type_key(m, ch)
    m.run(80)
    return m


def word(m, addr):
    return m.bus.read(addr) | (m.bus.read(addr + 1) << 8)


def rows(m):
    return [r for r in screen_rows(m) if r]


def program_image(lines, base=0x3901):
    """MS-format tokenized program, as the real ROM CSAVEs it."""
    out = bytearray()
    addr = base
    for num, body in lines:
        tok = tokenize_body(body)
        addr += 4 + len(tok) + 1
        out += addr.to_bytes(2, "little") + num.to_bytes(2, "little")
        out += tok + b"\x00"
    return bytes(out + b"\x00\x00")


# about 2 KB of program text: too big for the stock store, easy for a pack
BIG = [(10 * n, 'PRINT "LINE %03d OF THE BIG RAM PACK TEST"' % n)
       for n in range(1, 50)] + [(900, 'PRINT "DONE"')]


def cload_big(m):
    TapeDeck().play(m, file_block(b"BIG\x00\x00\x00", program_image(BIG)))
    type_in(m, ['CLOAD "BIG"'], settle=50)
    for _ in range(60):
        m.run(100)
        if rows(m)[-1] == "]":
            return
    raise AssertionError("CLOAD did not return to the prompt")


class Ceilings(unittest.TestCase):

    def test_stock_machine_keeps_1_0_ceilings(self):
        m = boot(0)
        self.assertEqual([word(m, a) for a in
                          (STRCAPV, LOADTOPV, TYPETOPV, GCTHRV)],
                         [0x3F00, 0x3F00, 0x3F60, 0x3EC0])

    def test_16k_pack_raises_ceilings(self):
        m = boot(16)
        self.assertEqual([word(m, a) for a in
                          (STRCAPV, LOADTOPV, TYPETOPV, GCTHRV)],
                         [0x7F00, 0x7F00, 0x7F60, 0x7EC0])

    def test_larger_packs_use_the_16k_window(self):
        for kb in (32, 48):
            m = boot(kb)
            self.assertEqual(word(m, STRCAPV), 0x7F00, kb)

    def test_probe_leaves_pack_ram_intact(self):
        m = boot(16, before_entry=lambda m: m.bus.write(0x6000, 0x5A))
        self.assertEqual(m.bus.read(0x6000), 0x5A)

    def test_pack_ignored_when_stack_is_in_base_ram(self):
        # entered with the stack below the pack: the ceilings guard that
        # stack, so they must stay at the stock values
        i = img()
        m = AquariusMachine(i["rom"], i["chargen"], lang_rom=i["lang"],
                            ram_pack_kb=16)
        m.run(30)
        for ch in "CALL A000 3FE0\r":
            type_key(m, ch)
        m.run(80)
        self.assertEqual(word(m, STRCAPV), 0x3F00)

    def test_pack_ignored_when_stack_is_low_in_the_pack(self):
        # CALL A000 7000: the stack is in the pack but below the raised
        # ceilings ($7F00 up), so the store would grow into it; keep the
        # stock ceilings
        i = img()
        m = AquariusMachine(i["rom"], i["chargen"], lang_rom=i["lang"],
                            ram_pack_kb=16)
        m.run(30)
        for ch in "CALL A000 7000\r":
            type_key(m, ch)
        m.run(80)
        self.assertEqual(word(m, STRCAPV), 0x3F00)


class UsesThePack(unittest.TestCase):

    def test_big_array_needs_the_pack(self):
        stock = boot(0)
        type_in(stock, ["DIM A(2000)"], settle=60)
        self.assertIn("?OM ERROR", rows(stock))
        m = boot(16)
        type_in(m, ["DIM A(2000)", "A(2000)=7", "PRINT A(2000)"], settle=60)
        self.assertEqual(rows(m)[-2:], [" 7", "]"])

    def test_big_string_pool(self):
        # 100 x ~43-byte strings: about 4.3 KB of live pool
        prog = ['A$="ABCDEFGHIJABCDEFGHIJABCDEFGHIJABCDEFGHIJ"',
                "DIM S$(99)",
                "FOR I=0 TO 99:S$(I)=A$+STR$(I):NEXT",
                "PRINT S$(99)"]
        stock = boot(0)
        type_in(stock, prog[:3], settle=600)
        self.assertIn("?OM ERROR", rows(stock))
        m = boot(16)
        type_in(m, prog, settle=600)
        self.assertNotIn("?OM ERROR", rows(m))
        # 43 characters wrap at the 40-column edge
        self.assertEqual(rows(m)[-3:],
                         ["ABCDEFGHIJ" * 4, " 99", "]"])

    def test_cload_big_program_stock_is_om(self):
        m = boot(0)
        cload_big(m)
        self.assertIn("?OM ERROR", rows(m))

    def test_cload_big_program_with_pack(self):
        m = boot(16)
        cload_big(m)
        self.assertIn("FOUND: BIG", rows(m))
        self.assertNotIn("?OM ERROR", rows(m))
        type_in(m, ["RUN"], settle=300)
        self.assertEqual(rows(m)[-3:],
                         ["LINE 049 OF THE BIG RAM PACK TEST", "DONE", "]"])

    def test_bye_returns_to_monitor(self):
        m = boot(16)
        type_in(m, ["BYE"], settle=60)
        self.assertEqual(rows(m)[-1][:1], ">")


if __name__ == "__main__":
    unittest.main()
