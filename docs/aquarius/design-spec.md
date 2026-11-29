
# Mattel Aquarius Emulator — Design Specification

Repo: **telperion2025/Mattel_Aquarius** · Status: Design phase · 2026-11-28
Confidence marks: **[C]** confirmed from source · **[S]** strong belief, verify in Phase 0 · **[TBD]** open decision

## 1. Purpose and scope

A from-scratch software emulator of the Mattel Aquarius home computer (Radofin design, released by Mattel Electronics, June 1983), per the Pre-1990 Emulation Campaign doctrine: **Python first**, own emulator not a wrapper, spec before code, ROM user-supplied, macOS/Linux targets.

The emulator serves three consumers:

1. **Pre-1990 campaign** — the Aquarius is a campaign platform (Z80 family, Wave 1 micro tier).
2. **Dead Silicon Season 1, episode 2** — "too cheap": ~20,000 sold in a 4-month production run (June–Oct 1983). The emulator is the episode's live-demo engine and in-browser demo candidate (deadsilicon.net JS port later).
3. **Rogue clone port target** — the Aquarius dossier in the ROGUE repo names it a candidate platform: 40×24 per-cell colour text at the $3000 screen + $3400 colour RAM, 4 KB stock constraint puzzle, and the only AY-3-8910 sound chip on the Rogue list.

Out of scope for v1: Aquarius II ("Chess"), the floppy-disk interface ports (E8–EA), and the CP/M memory-mapper block-switching mode (stub only).

## 2. Platform dossier

Hardware facts that drive the design. Sources: vdSteenoven.com tech pages ([C]) and the archived Aquarius FAQ ([C]); anything unmarked is [S].

| Item | Value | Mark |
|---|---|---|
| CPU | Zilog Z80A at 3.579545 MHz (7.15909 MHz crystal ÷ 2) | [C] |
| RAM | 4 KB stock, expandable to 20 KB (16 KB Mini Expander) and 52 KB via modules | [C] |
| ROM | 8 KB Microsoft BASIC (subset) + 2 KB character-generator ROM | [C] |
| Video | 40×24 text, 16 colours; block graphics 80×72 pixels (2×1 character-cell sub-blocks) | [C] |
| Screen RAM | $3000–$33FF (character matrix, 40×24 = 960 bytes used) | [C] |
| Colour RAM | $3400–$37FF (per-cell colour byte) | [C] |
| System area | $3800–$38FF (BASIC/system variables, 256 bytes) | [C] |
| User RAM | $3900 up; ~1.7 KB free on stock 4 KB machine | [C] |
| Cartridges | Upper 16 K region reserved ($C000–$FFFF); ROM recognisation on boot | [C] |
| Sound | 1-bit speaker shared with cassette output (port $FC); AY-3-8910 + 2 joystick ports only via Mini Expander | [C] |
| Keyboard | 49-key rubber chiclet, 6-row × 8-column matrix scanned via high address bus (A15–A8) | [C] |
| Storage | Cassette, 5-pin DIN, tone format (see §2 cassette note) | [C] |
| Printer | 1200 baud serial, single-bit port $FE (40-column thermal) | [C] |

[C] 2026-11-29, resolved in Stage 7 (docs/aquarius/stage-7.md): master
crystal 7.15909 MHz, Z80 at crystal/2 = 3.579545 MHz, 458 x 262 line
frame at 59.6611 Hz = 59,998 T/frame, per MAME `aquarius.cpp`. The FAQ's
4 MHz and the earlier 3.5 MHz nominal were both placeholders.

### I/O port map [C]

| Port | Function |
|---|---|
| $FC w | Cassette/speaker output (bit D0); read = cassette input (D0) |
| $FD w | CP/M memory mapper (D0); read = vertical sync (D0) |
| $FE w | Serial printer output (D0); read = clear-to-send (D0) |
| $FF w | Software-lock XOR pattern (D0–D7, write-only, scrambles external bus) |
| $FF r | Keyboard row data (D0–D5) |
| $F0–$F7 | Mini Expander: AY-3-8910 at $F7/$F6 and joysticks [C] |

[C] 2026-11-29: resolved – the AY sits at **$F7 (register select, write-only)** and **$F6 (register data, read/write)**; the hand controllers are read through the AY's own I/O registers 14/15. Verified live against the real cart dumps; see docs/aquarius/stage-5.md.
| $E8–$EA | Floppy interface — stub, out of scope v1 |

Cassette format [C, corrected 2026-11-29 from the ROM disassembly + in-emulator
measurement -- the original 0.6/1.2 ms mark/space figures below were wrong]:
one start bit (0), 8 data bits MSB-first, 2 stop bits (1); each bit is 4
half-cycles on port $FC (levels 0,1,0,1), half-cycle a $40 (1 bit, ~1051 T)
or $80 (0 bit, ~2075 T) delay loop.  SAVESYNC writes 12 x $FF then one $00;
the loader requires 6 consecutive $FF sync bytes.  File format:
[16 x $00 gap + ~1 s pause][sync][6-byte name][sync][data], data ends on
10 consecutive $00.  Full detail: docs/aquarius/stage-3.md.
(Superseded original: "start bit 0, 8 data bits, 2 stop bits; mark = 2
cycles at 0.6 ms, space = 2 cycles at 1.2 ms; BASIC writes 16 sync bytes
of $FF, loader requires 6 consecutive sync bytes".) The software lock XORs CPU↔external-bus data with the $FF pattern; pattern gated to 0 during I/O operations.

## 3. Architecture

Reuse the proven Jupiter Ace / TRS-80 Model III architecture: the **Z80 core is the shared campaign asset**, now vendored at `z80/core.py` in this repo (TBD #1 resolved 2026-11-29). Aquarius-specific layers sit on top.

```
┌──────────────────────────────────────────┐
│ Frontends: tkinter (primary), pygame,    │
│ headless test harness                    │
├──────────────────────────────────────────┤
│ aquarius machine                         │
│  ├─ memory: ROM / screen+colour RAM /    │
│  │   system RAM / user RAM / cart slot   │
│  ├─ video: 40×24 text, 16-colour         │
│  │   palette, 2×1 block graphics         │
│  ├─ ports: $FC cassette+speaker, $FD     │
│  │   vsync, $FE printer, $FF lock/keys,  │
│  │   $F0-$F7 AY-3-8910 + joysticks       │
│  ├─ cassette codec (tone save/load)      │
│  └─ clock scheduler (per-instruction T)  │
├──────────────────────────────────────────┤
│ z80 core (shared campaign asset)         │
└──────────────────────────────────────────┘
```

Module layout (see `aquarius/__init__.py`):

```
aquarius/
  __init__.py
  cpu.py        # thin binding to shared Z80 core (or re-export)
  memory.py     # 64K map, cart slot, software-lock XOR on external bus
  video.py      # character matrix + colour matrix → frame surface
  ports.py      # I/O port decode
  sound.py      # 1-bit click channel + AY-3-8910 (Mini Expander)
  ay38910.py    # from-scratch AY core (also a campaign asset candidate)
  cassette.py   # .WAV-out tone writer + edge-measuring loader, .CAQ/.BIN
  keyboard.py # 8x6 matrix, host-key mapping, ROM-driven scan acceptance
  machine.py   # wiring, reset, vsync timing
  frontend_tk.py
  frontend_pygame.py
tests/          # headless scripted runs, per-stage acceptance
docs/           # this spec, plus phase notes
```

## 4. Video model

- 40×24 character matrix at $3000 (960 bytes; bytes beyond 960 within $3000–$33FF are plain RAM to BASIC) [C].
- Colour matrix at $3400, one colour byte per cell; byte encodes foreground/background from the 16-colour palette [C] — exact nibble order to be pinned by ROM disassembly and screen observation in Phase 1 [TBD #2].

[C] 2026-11-29, closed in Stage 7: the ROM's own boot fill of colour RAM is $06 screen-wide = black foreground on cyan background, so high nibble = fg, low nibble = bg. Block-graphics codes ($80-$FF) are chargen glyphs, not inverse video; inverse is done by swapping the colour nibbles.
- Character generator: 256 glyphs from the 2 KB charset ROM; glyphs above ASCII are the Aquarius block/graphics set, giving the 80×72 block-graphics mode as 2×1 sub-cells per character [C].
- Renderer produces a flat framebuffer (e.g. 320×240-upscaled surface); frontends only blit. Per-cell dirty tracking for speed.
- Vertical sync exposed at $FD bit 0; active scan ~12.8 ms, vsync 3.6 ms PAL / 2.8 ms NTSC [C] — used by BASIC's WAIT loops. The scheduler now computes the level from the current T-state (low for the first 2.8 ms of each frame) and holds the frame INT until accepted.

## 5. Sound

- Base machine: single 1-bit output shared with cassette (port $FC) [C]. `AudioEngine` mixes it with the AY into 16-bit mono samples; pygame.mixer is the optional host sink and a silent no-op is used without a device.
- Mini Expander: full AY-3-8910 emulation (3 square voices, noise, envelope, hand controllers on the chip's I/O regs 14/15; select at $F7, data at $F6) [C, Stage 5 complete 2026-11-29]. This is a reusable campaign asset (Intellivision ecosystem, MSX, later) — write `ay38910.py` as an independent, importable module [S].

## 6. Cassette and file formats

- Tone codec per §2: software-generated WAV out (write), edge-interval measuring loader (read), so real BASIC SAVE/LOAD routines do the work — the proven Ace methodology (ROM round-trip as acceptance).
- Container: support `.CAQ` (Aquarius tape image) and raw `.BIN` cart images [S]. Virtual tape deck in frontends: mount, auto-play, record blank tape, listing + progress.

## 7. Software lock

The $FF XOR scrambler matters for cartridge games: pattern generated from cartridge data on boot [C]. v1 implements the XOR behaviour on the external (cart) bus path; pattern-generation-from-cart-ROM acceptance deferred to a real cart image test [TBD #3].

[C] 2026-11-29: TBD #3 closed in Stage 4. The pattern is the per-cart key the ROM derives at boot from the cart's own $E003–$E00F header checksum (XROMCHK signature, then weighted checksum XOR'd with $E00F); the header window stays plain, the rest of the cart is XOR-scrambled with the key. Verified live against Night Stalker (key $86) and TRON: Deadly Discs (key $3A) — see docs/aquarius/stage-4.md.

## 8. Frontends

- **tkinter primary** (house standard, per the Ace): ROM verify on load, RAM-pack sizes (4/20/52 KB), Mini Expander toggle, cart slot mount, tape deck with auto-play, state snapshots (CPU/RAM/expansion/AY/tape), screenshots, optional audio, pause/turbo, Monitor window (memory/registers/disassembly).
- **pygame** secondary for the Dead Silicon capture pass.
- **Headless harness**: scripted runs, SVG/PNG frame captures, tape round-trips — the Gorillas/Rogue pipeline reuse.
- ROM never committed; loader verifies user-supplied ROM by hash and falls back to a documented "no ROM" shell [TBD #4: pin the MD5 once Andrew supplies the dump].

[C] 2026-11-29, closed in Stage 8 (docs/aquarius/stage-8.md): the MD5s were pinned long since (docs/aquarius/manifest.md5) and the shell now exists as specified -- a real machine model (floating bus 0xFF, pc pinned at $38) with an emulator-side banner, and ROMs load + verify at runtime via File > Load ROM directory.

## 9. Shakedown ladder (house style)

- **Phase 0 — Core + memory map**: Z80 core over the Aquarius map, ROM boots to `READY`/BASIC prompt. Acceptance: boot screenshot matches reference.
- **Phase 1 — Video**: charset ROM rendering, colour matrix, POKE-based screen tests, vsync port readable.
- **Phase 2 — Keyboard**: ROM-driven matrix scan; typed BASIC commands execute (PRINT, POKE).
- **Phase 3 — Cassette**: BASIC SAVE→tape→LOAD round trip through the tone codec; .CAQ load.
- **Phase 4 — Sound + Mini Expander**: 1-bit click tests; AY-3-8910 register acceptance; joysticks.
- **Phase 5 — Cartridges**: cart slot, software lock XOR, at least one preserved game ROM boots (user-supplied).
- **Phase 6 — Frontend completion**: tkinter deck/monitor/snapshots, GUI self-tests, shakedown on Zeus.

Performance doctrine: pure Python first; if real-time 3.58 MHz falls short, Numba/Cython on the hot Z80 core before any language escalation.

## 10. Testing and acceptance

- Every phase closes on green headless tests plus one observable acceptance target (the ladder above).
- Cross-checks: known BASIC behaviour (free RAM ~1.7 KB reported), the annotated S2 ROM disassembly (aquarius.mattpilz.com) as behavioural reference reading only — no copied source.
- Deterministic core (fixed T-states per instruction) so test scripts are reproducible.

## 11. Relations

- **pre-1990-emulation**: Z80 family entry; update `docs/11-progress-tracker.md` when the family state changes.
- **youtube-retro-series**: Dead Silicon S1E2 demo engine; episode assets stay in the dashboard repo's `Youtube Season 1/` folder, referencing this repo.
- **rogue**: candidate second/third Rogue port; the 4 KB constraint and colour text map are the interesting puzzle; this spec's video model is what the port would target.
- **z80 asset**: shared core with jupiter_ace and TRS-80 Model III projects [C, TBD #1 resolved 2026-11-29: vendored at `z80/core.py`].

## 12. Open decisions

1. Z80 core sharing mechanism: **[C] resolved 2026-11-29** — vendored at
   `z80/core.py`, shared with the Jupiter Ace / TRS-80 projects by convention.
2. Colour-byte nibble order and exact palette values: **[C] resolved Stage 7**
   — high nibble foreground, low nibble background; palette in
   `aquarius/video.py`.
3. Software-lock pattern-from-cart generation timing: **[C] resolved Stage 4**
   — cart `$E003-$E00F` checksum key.
4. ROM MD5 pinning: **[C] resolved** — `docs/aquarius/manifest.md5`.
5. Clock rate 3.5 vs 4 MHz: **[C] resolved Stage 7** — 3.579545 MHz,
   59,998 T/frame.
