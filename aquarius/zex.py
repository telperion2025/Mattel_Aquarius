# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Minimal CP/M harness for user-supplied ZEXALL/ZEXDOC binaries.

ZEXALL and ZEXDOC are CP/M-80 .com programs.  They exercise the CPU and
report CRC mismatches via BDOS calls.  This module loads a .com at $0100,
traps the CP/M BDOS entry at $0005 and the warm-boot vector at $0000, and
runs the core until the program exits or a step limit is reached.

The binaries are not distributed with this repository; supply them as you
would any other media (see docs/aquarius/media.md).

This is a diagnostic tool, not a fast emulator: ZEXALL takes a long time
in pure Python.  Use `--max-steps` for a bounded smoke run.
"""

import sys
from typing import Optional, TextIO

from .cpu import Bus, Z80

BDOS = 0x0005
WARM_BOOT = 0x0000
LOAD = 0x0100
STACK = 0xF000


def _bdos(cpu: Z80, out: TextIO) -> None:
    """Execute one BDOS function from the register convention."""
    func = cpu.c
    if func == 0:                       # warm boot / terminate
        cpu.pc = WARM_BOOT
    elif func == 2:                     # console output, char in E
        out.write(chr(cpu.e & 0x7F))
    elif func == 9:                     # print $-terminated string at DE
        addr = cpu.get_de()
        chars = []
        for _ in range(0x10000):
            ch = cpu.bus.read(addr)
            addr = (addr + 1) & 0xFFFF
            if ch == 0x24:              # '$'
                break
            chars.append(chr(ch) if 32 <= ch < 127 or ch in (9, 10, 13)
                         else ".")
        out.write("".join(chars))
    else:
        # Unsupported BDOS call: leave A=0 and continue.  ZEXALL only uses
        # functions 0, 2 and 9; a diagnostic is more useful than a crash.
        out.write(f"\n[zex] unsupported BDOS function {func:02X}\n")


def run_com(data: bytes, out: Optional[TextIO] = None,
            max_steps: int = 0) -> tuple:
    """Run a CP/M .com image.  Returns (status, instructions).

    status: 0 = warm boot, 1 = emulator error, 2 = step limit.
    """
    if out is None:
        out = sys.stdout
    if len(data) > 0xFF00 - LOAD:
        raise ValueError("CP/M image too large")

    bus = Bus()
    bus.ram[LOAD:LOAD + len(data)] = data
    cpu = Z80(bus)
    cpu.pc = LOAD
    cpu.sp = STACK

    steps = 0
    while True:
        if cpu.pc == WARM_BOOT:
            return 0, steps
        if cpu.pc == BDOS:
            _bdos(cpu, out)
            if cpu.pc == WARM_BOOT:
                return 0, steps
            cpu.pc = cpu._pop()          # RET from the CALL $0005
            continue
        cpu.step()
        steps += 1
        if max_steps and steps >= max_steps:
            return 2, steps
