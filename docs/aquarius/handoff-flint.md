# Hand-off brief: Mattel Aquarius emulator (for Flint 40B / Opencode)

Audience: a local coding model working in this repo. Read this before writing code.
The design spec is `docs/aquarius/design-spec.md` — the brief below only scopes
and sequences the work; the spec remains authoritative for hardware detail.

## Ground rules

1. **Do not rewrite the Z80 core.** Copy `z80/core.py` verbatim from
   `telperion2025/jupiter_ace` (same file as TRS-80 Model III's Stage 0 core,
   hardened through two complete emulators: all 252 documented opcodes, CB/ED/
   DD/FD/DDCB/FDCB blocks, X/Y flag bits, SLL, IXH/IXL/IYH/IYL, LD A,I/R rules,
   BIT n,(HL) flag sources, OUT (C),0, IM0/1/2, NMI, delayed EI, per-opcode
   T-state timing). Bring `tests/test_z80_core.py` / `tests/test_z80_regress.py`
   along and keep them green — unchanged — in this repo.
2. **Bus-agnostic core, Aquarius-specific bus.** The core takes a `Bus` object.
   All Aquarius personality lives in the bus / machine layer, never in the core.
3. **Spec before code, small stages.** Each stage ends with a committed
   `docs/aquarius/stage-N.md` (what/why/tests) and a green test suite. Commit
   small; never mix core changes with feature work.
4. **Never hand-type ROM bytes.** ROMs decode from `resources/roms/*.b64` via
   `python3 tools/decode_resources.py` (MD5-verified against
   `docs/aquarius/manifest.md5`). Tests should refuse to run if decode fails.
5. Python 3, stdlib + (later) pygame only. macOS/Linux. No wrappers, no external
   emulator cores.

## Stage 0 — Z80 core transplant (acceptance: core tests green)

- Copy `z80/` and its tests from jupiter_ace unchanged. Run pytest. Done when
  all core tests pass without modification.

## Stage 1 — Memory map + bus, boot to BASIC (acceptance: "AQUARIUS..." banner + "READY" on a headless text render)

- Load order: `aq.u2` at $0000-$1FFF (BASIC, S1), `aq2.u5` at $2000-$27FF (charset ROM, bus-visible).
- RAM: $2800-$3FFF base 4K (bank-selectable to $3000-$3FFF via the 6821 PIA
  later; keep it simple first). Cart slot at $A000-$BFFF (16K carts like
  nightstalker use $A000-$DFFF per spec — follow spec section on cart mapping).
- The VDP (TMS9928A) is NOT memory-mapped; it hangs off I/O ports $00-$07
  (write reg / read reg / VRAM write / VRAM read, per spec). Stage 1 may stub
  the VDP with a raw VRAM dump + text-layer decode instead of a real renderer —
  the acceptance test reads the name table, not pixels.
- The Aquarius keyboard is a 6821 PIA scan matrix on ports $40-$47 (spec table).
  Minimal key scan for Stage 1: return "no keys pressed" cleanly.
- Acceptance: run 1M cycles, decode VDP text layer, assert the boot banner text.

## Stage 2 — Keyboard + real TMS9928A render (acceptance: type a BASIC line, see it echoed)

## Stage 3 — AY-3-8910 PSG stub + cassette (CAQ load: acceptance: a TOSEC .caq BASIC program loads and RUNs)

- CAQ format and baud handling per spec; source images in
  `resources/tapes/TOSEC-...zip` (decode via tools script).

## Stage 4 — Carts (Night Stalker / TRON boot to gameplay attract mode)

## Known pitfalls for a small model

- **X/Y flag bits** and `OUT (C),0` matter: BASIC ROMs probe hardware. Don't
  "simplify" the core.
- The S2 BASIC ROM (`aq_s2.u2`) is an alternative boot; make the ROM set
  configurable but default to S1 (`aq.u2`).
- VDP VRAM is 16K with quirks (name table at $0000 in text mode, per spec) —
  implement the exact mode tables, don't invent them.
- If a test fails, fix the machine layer first; the core is presumed correct.
