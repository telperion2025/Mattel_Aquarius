# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Aquarius cassette: ROM-derived tone codec + tape deck (Stage 3).

Everything below is transcribed from the S1 BASIC ROM disassembly
(resources/tech/aqemu-rom-disassembly.txt), not invented:

TAPEBYTE  $1b8a  One start bit (0), 8 data bits MSB-first, 2 stop bits (1).
                Each bit cell ($1bac) is 4 half-cycles written to port $FC
                (B counts 4,3,2,1 -> bit0 of the OUT value gives level
                0,1,0,1), each half-cycle a delay of $40 (64) iterations
                for a 1 bit or $80 (128) for a 0 bit of `dec h; jr nz`
                = 16 T per iteration.
SAVESYNC  $1bbc  12 x $FF then one $00, each as a framed TAPEBYTE.
BYTEREAD  $1bce  Sync search: 6 consecutive $FF bytes followed by $00.
BYTEREAD2 $1b4d  Byte reader: waits for a long (0-tone) period as the start
                bit, then 8 times measures one full tone period by counting
                `inc a; in b,(c); rr b; jr` loops (~36 T per count) and
                comparing with $49 (73): count < $49 -> 1 bit, else 0 bit.
                Note each measured period is preceded by an edge-wait phase
                that consumes another period, so one reader call consumes
                the two periods a written bit cell lasts.
ST_CSAVE  $1c08  Tape file: [16 x $00 gap + ~1 s pause] [sync] [6-byte
                name] [sync] [program bytes BASTART..BASEND].
ST_CLOAD  $1c2b  Loop: [sync] [6 name bytes]; name mismatch -> print
                "Skip: <name>", read 10 consecutive $00, retry; match ->
                "Found: <name>", then [sync] [data bytes stored from
                BASTART until 10 consecutive $00 are read].

Tone calibration [C]: the writer's half-cycle is 64*16 = 1024 T (1 bit) or
128*16 = 2048 T (0 bit) plus ~16 T of OUT/LD overhead.  The reader's
decision threshold is 73 counts * ~36 T = ~2628 T per measured period, so
any half-cycle pair totalling clearly below 2628 T reads as 1 and clearly
above reads as 0.  HALF_T_ONE/HALF_T_ZERO sit comfortably either side
(2080 / 4144 T); the codec does not need cycle-exact timing.
"""

from typing import List, Optional, Tuple

CLOCK_HZ = 3_500_000              # NTSC Aquarius Z80 clock [C]

# Tone half-cycle lengths in T-states [C, calibrated from the ROM]
HALF_T_ONE = 1040                 # 1 bit:  64 * 16 T + OUT overhead
HALF_T_ZERO = 2072                # 0 bit: 128 * 16 T + OUT overhead
PERIOD_ONE = 2 * HALF_T_ONE       # 2080 T  < threshold
PERIOD_ZERO = 2 * HALF_T_ZERO    # 4144 T  > threshold
READER_THRESHOLD_T = 0x49 * 36    # reader cut-off: 73 counts * ~36 T [C]

# Block layout constants [C, ROM]
GAP_ZEROS = 16                    # ST_CSAVE leading gap of $00 bytes
GAP_PAUSE_T = 0x1F40 * 16         # ~1 s SLEEPBC pause after the gap
SYNC_FF = 12                      # SAVESYNC writes 12 x $FF ...
SYNC_TAIL = 1                     # ... then one $00
NAME_LEN = 6                      # program names are 6 bytes
END_ZEROS = 10                    # ST_CLOAD data end: 10 consecutive $00

Pulse = Tuple[int, int]           # (duration_T, level)


# --------------------------------------------------------------------------
# Synthesis: bytes -> tone pulses
# --------------------------------------------------------------------------

def bit_cell(bit: int) -> List[Pulse]:
    """One bit cell: 4 half-cycles at level 0,1,0,1 (ROM $1bac)."""
    dur = HALF_T_ONE if bit else HALF_T_ZERO
    return [(dur, 0), (dur, 1), (dur, 0), (dur, 1)]


def byte_frame(byte: int) -> List[Pulse]:
    """One byte as written by TAPEBYTE $1b8a: start 0, 8 data bits
    MSB-first, 2 stop bits (all as bit cells)."""
    out: List[Pulse] = bit_cell(0)
    for shift in range(7, -1, -1):
        out.extend(bit_cell((byte >> shift) & 1))
    out.extend(bit_cell(1))
    out.extend(bit_cell(1))
    return out


def sync_block() -> List[Pulse]:
    """SAVESYNC $1bbc: 12 x $FF then one $00."""
    out: List[Pulse] = []
    for _ in range(SYNC_FF):
        out.extend(byte_frame(0xFF))
    out.extend(byte_frame(0x00))
    return out


def gap_block(pause: bool = True) -> List[Pulse]:
    """ST_CSAVE inter-file gap: 16 x $00 bytes then a ~1 s pause."""
    out: List[Pulse] = []
    for _ in range(GAP_ZEROS):
        out.extend(byte_frame(0x00))
    if pause:
        out.append((GAP_PAUSE_T, 0))
    return out


def file_block(name: bytes, data: bytes, gap: bool = False,
               end_zeros: int = END_ZEROS) -> List[Pulse]:
    """One complete CSAVE-format tape file.

    name is truncated/padded with $00 to 6 bytes.  end_zeros $00 bytes are
    appended after the data because ST_CLOAD's data loop only terminates on
    END_ZEROS consecutive $00 bytes read from tape [C, ROM $1d51].
    """
    if len(name) > NAME_LEN:
        name = name[:NAME_LEN]
    name = bytes(name) + b"\x00" * (NAME_LEN - len(name))
    out: List[Pulse] = []
    if gap:
        out.extend(gap_block())
    out.extend(sync_block())
    for b in name:
        out.extend(byte_frame(b))
    out.extend(sync_block())
    for b in data:
        out.extend(byte_frame(b))
    for _ in range(end_zeros):
        out.extend(byte_frame(0x00))
    return out


def half_cycles(pulses: List[Pulse]) -> List[Pulse]:
    """Merge runs of equal level into single half-cycles."""
    out: List[Pulse] = []
    for dur, lv in pulses:
        lv &= 1
        if out and out[-1][1] == lv:
            out[-1] = (out[-1][0] + dur, lv)
        else:
            out.append((dur, lv))
    return out


def periods(pulses: List[Pulse]) -> List[int]:
    """Full tone periods (rising-edge to rising-edge) in T-states."""
    hcs = half_cycles(pulses)
    return [hcs[i][0] + hcs[i + 1][0] for i in range(0, len(hcs) - 1, 2)]


# --------------------------------------------------------------------------
# Reference decoder: tone pulses -> bytes (models the ROM reader)
#
# CALCLAG ($1b62) emulated at half-cycle granularity, on PORT levels: the
# cassette input stage inverts (aquarius.ports.tape_input_bit), so a bit
# cell written 0,1,0,1 reads 1,0,1,0 [S 2026-12-12].  CALCLAG waits for
# port 0, waits for port 1 (a rising edge), then counts one 1-half plus the
# following 0-half and exits at the next rising edge.  Each call therefore
# consumes one whole bit cell (4 halves).  On the inverted input every
# rising edge-to-edge pair is (h1,h2) or (h3,h4) of ONE cell, so the reader
# is phase-proof: wherever it enters, it measures a pure cell pair.  (On a
# non-inverted input half of the entry points measure the cross-cell pair
# (h4,h1'), which is how ST_CLOAD wedged after printing a 5-6 character
# "Found:" name; see docs/aquarius/stage-10.md.)
# --------------------------------------------------------------------------

def _calclag(hcs: List[Pulse], pos: int) -> Tuple[int, int]:
    """One CALCLAG call.  Returns (measured_period_T, next_pos).

    `hcs` carries tape levels (as written); the reader sees port levels.
    """
    from .ports import tape_input_bit
    n = len(hcs)
    while pos < n and tape_input_bit(hcs[pos][1]) == 1:   # wait input 0
        pos += 1
    while pos < n and tape_input_bit(hcs[pos][1]) == 0:   # wait input 1
        pos += 1
    if pos + 1 >= n:
        raise ValueError("waveform exhausted")
    measured = hcs[pos][0] + hcs[pos + 1][0]  # 1-half + following 0-half
    return measured, pos + 2


def read_byte_wave(hcs: List[Pulse], pos: int) -> Tuple[int, int]:
    """One BYTEREAD2 frame: hunt the start bit (long pair), read 8 bits.

    Returns (byte, next_pos).  Bits are MSB-first; a measured period below
    READER_THRESHOLD_T is a 1 bit (short = high tone).
    """
    while True:
        measured, pos = _calclag(hcs, pos)
        if measured >= READER_THRESHOLD_T:
            break                             # start bit found (0 tone)
    byte = 0
    for _ in range(8):
        measured, pos = _calclag(hcs, pos)
        byte = (byte << 1) | (1 if measured < READER_THRESHOLD_T else 0)
    return byte, pos


def decode_stream(pulses: List[Pulse]) -> bytes:
    """Decode a well-formed tone stream into its framed bytes.

    Models BYTEREAD/BYTEREAD2 over the whole tape: sync search (6 x $FF
    then $00), then frames.  Stops when the waveform runs out.
    """
    hcs = half_cycles(pulses)
    pos = 0
    out = bytearray()
    while True:
        try:
            b, pos = read_byte_wave(hcs, pos)
        except ValueError:
            break
        out.append(b)
    return bytes(out)


def parse_file_block(pulses: List[Pulse]) -> Tuple[bytes, bytes]:
    """Parse one CSAVE-format file: (name, data).

    [sync] [6-byte name] [sync] [data ... until 10 consecutive $00].
    """
    stream = decode_stream(pulses)
    sync_at = stream.find(b"\xff" * 6)
    if sync_at < 0:
        raise ValueError("no sync found")
    i = stream.find(b"\x00", sync_at + 6)
    if i < 0:
        raise ValueError("sync tail missing")
    name = stream[i + 1:i + 7]
    j = stream.find(b"\xff" * 6, i + 7)
    if j < 0:
        raise ValueError("second sync missing")
    k = j + stream[j:].find(b"\x00", 6) + 1   # after the second sync tail
    rest = stream[k:]
    end = rest.find(b"\x00" * END_ZEROS)
    data = rest[:end] if end >= 0 else rest
    return name, data


# --------------------------------------------------------------------------
# Tape deck: record $FC OUTs, play pulses into the EAR line
# --------------------------------------------------------------------------

class TapeDeck:
    """Virtual cassette deck.

    Record mode captures every port $FC write (level = bit 0 of the OUT
    value) with its T-state stamp; the recorded waveform can then be played
    into another machine's EAR line.  Play mode mounts a pulse list on the
    bus; playback is armed by the first tape-port read, which is the
    moment the ROM's CLOAD actually starts sampling (nothing else reads
    $FC), so the tape starts when the machine "presses PLAY".
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._events: List[Tuple[int, int]] = []   # (tstates, level)
        self._last_level: Optional[int] = None

    # ---- snapshot --------------------------------------------------------
    def state(self) -> dict:
        return {
            "events": [list(e) for e in self._events],
            "last_level": self._last_level,
        }

    def restore(self, state: dict) -> None:
        self._events = [(int(t), int(lv) & 1)
                        for t, lv in state.get("events", [])]
        self._last_level = state.get("last_level")

    # ---- record ----------------------------------------------------------

    def attach_recorder(self, machine) -> None:
        """Capture every $FC write on `machine` into this deck."""
        machine.bus.cassette_sink = lambda bus, lv: self.record(lv, bus.tstates)

    def record(self, level: int, tstates: int) -> None:
        level &= 1
        if self._last_level is None:
            self._events.append((tstates, level))
            self._last_level = level
        elif level != self._last_level:
            self._events.append((tstates, level))
            self._last_level = level

    def recorded_pulses(self, end_zeros: int = END_ZEROS) -> List[Pulse]:
        """Recorded waveform as (duration_T, level) pulses.

        `end_zeros` framed $00 bytes are appended so a CLOAD playing this
        recording terminates its data loop the way it would on a real tape
        (where the next file's gap follows).
        """
        if not self._events:
            return []
        out: List[Pulse] = []
        for i, (t, lv) in enumerate(self._events):
            end = self._events[i + 1][0] if i + 1 < len(self._events) else t
            out.append((end - t, lv))
        # [C 2026-11-30, 10C-3] a 0-duration trailing pulse is skipped by
        # playback tick(), which merges the final two low halves and
        # shifts the reader's bit phase by one cell.  Extend it to one
        # frame's worth of its level so the last half-cycle is real.
        if out and out[-1][0] == 0:
            out[-1] = (59998, out[-1][1])
        for _ in range(end_zeros):
            out.extend(byte_frame(0x00))
        return out

    # ---- play ------------------------------------------------------------

    def play(self, machine, pulses: List[Pulse]) -> None:
        """Mount `pulses` as the tape input of `machine`."""
        machine.bus.set_tape_input(pulses)


__all__ = [
    "CLOCK_HZ", "HALF_T_ONE", "HALF_T_ZERO", "PERIOD_ONE", "PERIOD_ZERO",
    "READER_THRESHOLD_T", "GAP_ZEROS", "SYNC_FF", "NAME_LEN", "END_ZEROS",
    "Pulse", "bit_cell", "byte_frame", "sync_block", "gap_block",
    "file_block", "half_cycles", "periods", "_calclag", "read_byte_wave",
    "decode_stream", "parse_file_block", "TapeDeck",
]
