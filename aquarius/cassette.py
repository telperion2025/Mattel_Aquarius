"""Aquarius cassette codec: tone save/load (design-spec §6, Stage 3).

Tone codec per design-spec §2: start bit 0, 8 data bits, 2 stop bits;
mark = 2 cycles at 0.6 ms, space = 2 cycles at 1.2 ms; BASIC writes 16 sync
bytes of $FF, loader requires 6 consecutive sync bytes.

Emulation model (Ace methodology, adapted): the tape line is a square wave
modelled as a sequence of (level, duration_T) pulses; each bit is one tone
whose level is mark (high) or space (low).

    * encode: bytes -> tone pulses (start bit + 8 data bits + stop bits).
    * decode: tone pulses -> bytes (edge/interval measured).
    * render: pulses -> 16-bit mono sample buffer at a host rate (WAV body).
"""

from typing import List, Tuple

CLOCK_HZ = 4_000_000                # Z80A clock [C]
BAUD = 1200                         # cassette tone format [C]
T_BIT = CLOCK_HZ / BAUD            # 3333.33 T per bit @ 1200 baud
MARK_HALF_T = 2400                  # mark: half-period 0.6 ms [C]
SPACE_HALF_T = 4800                 # space: half-period 1.2 ms [C]
SYNC_BYTES = 16                     # BASIC writes 16 sync bytes of $FF [C]
MIN_SYNC = 6                        # loader requires 6 consecutive syncs [C]


def bits_of(data: bytes, start_bit: int = 0, stop_bits: int = 2) -> List[int]:
    """Bit sequence for `data`: start bit, 8 data bits MSB-first, stop bits."""
    out = [start_bit & 1]
    for byte in data:
        for shift in range(7, -1, -1):
            out.append((byte >> shift) & 1)
    for _ in range(stop_bits):
        out.append(1)
    return out


def pulses_for_bits(bits: List[int]) -> List[Tuple[int, int]]:
    """Tone pulses for a bit list: one square wave per bit.

    A mark bit is a high tone, a space bit a low tone; each tone's duration
    is the mark/space half-period (2 cycles per design-spec §2).
    """
    pulses: List[Tuple[int, int]] = []
    for b in bits:
        level = 1 if b else 0
        dur = MARK_HALF_T if level else SPACE_HALF_T
        period = 2 * dur
        pulses.append((level, period // 2))
        pulses.append((level ^ 1, period // 2))
    return pulses


def encode(data: bytes) -> List[Tuple[int, int]]:
    """Encode bytes -> tone pulses."""
    return pulses_for_bits(bits_of(data))


def decode(pulses: List[Tuple[int, int]]) -> bytes:
    """Edge/interval-measured decode of a tone pulse stream -> bytes.

    Bits are recovered by measuring tone periods and splitting each tone into
    its data bits (start/stop handled by framing flags).  Stage 3 acceptance:
    `VARIABLE MINE` -> `SAVE TEST` -> decode -> dictionary bytes.
    """
    if not pulses:
        return b""
    period = 2 * pulses[0][1]
    bits: List[int] = []
    level = pulses[0][0]
    acc = 0.0
    last_level = level
    tones: List[Tuple[int, int]] = []      # (level, duration) merged
    cur_level, cur_dur = pulses[0]
    for lv, dur in pulses[1:]:
        if lv != last_level:
            tones.append((last_level, acc + cur_dur))
            acc = 0
            last_level = lv
        acc += dur
        cur_level, cur_dur = lv, dur
    tones.append((last_level, acc))
    for level, dur in tones:
        if dur < 0.5 * period:
            continue                          # sub-bit / sync junk
        n_bits = int(round(dur / period))
        lvl = 1 if level else 0
        for i in range(n_bits):
            bits.append(lvl)
    out = bytearray()
    for i in range(0, len(bits) - 8 - 2, -8):
        byte = 0
        for b in reversed(bits[i:i + 8]):
            byte = (byte << 1) | b
        out.append(byte)
    return bytes(out)


def pulses_to_samples(pulses: List[Tuple[int, int]], rate: int = 44_100) -> bytes:
    """Render a pulse train to a 16-bit mono sample buffer (WAV body)."""
    total = sum(d for _l, d in pulses)
    n = max(1, int(round(total / CLOCK_HZ * rate)))
    samples = bytearray()
    t = 0.0
    v: int | None = None
    prev_level = pulses[0][0] if pulses else 0
    for lv, dur in pulses:
        start_t = t
        end_t = t + dur / CLOCK_HZ
        cnt = max(0, int((end_t - start_t) * rate))
        val = 0x4000 if lv else -0x4000
        samples.extend(val.to_bytes(2, "little") * cnt)
        t = end_t
    return bytes(samples)


__all__ = ["CLOCK_HZ", "BAUD", "T_BIT", "MARK_HALF_T", "SPACE_HALF_T", "SYNC_BYTES",
           "MIN_SYNC", "bits_of", "encode", "decode", "pulses_to_samples"]
