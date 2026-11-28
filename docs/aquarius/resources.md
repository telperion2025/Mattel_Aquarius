# Mattel Aquarius â Reference Resource Collection

Research archive for the Aquarius emulator project (see `docs/aquarius/design-spec.md`).
Everything here is third-party material gathered for study and emulator testing;
none of it is part of the from-scratch code. Confidence: all ROMs below are
MD5-verified against known-good dumps.

## Provenance note

Binary files are stored as base64 text (`.b64`) because the bulk commit was made
through a text-only API. Decode locally with:

```sh
python3 tools/decode_resources.py
```

Decoded files appear under `decoded/` and are MD5-verified against
`docs/aquarius/manifest.md5`.

## ROMs (`resources/roms/`)

| File (decoded) | Size | MD5 | What it is |
|---|---|---|---|
| `aq.u2` | 8192 | dd606eb1... | BASIC ROM, S1 variant (MAME `aquarius`); per-file hash is of the MAME set's own ROM content (verified inside the authentic `aquarius.zip`, md5 924ee89b) |
| `aq_s2.u2` | 8192 | c88469aa... | BASIC ROM, S2 variant (MAME; also distributed as `aquarius.rom` by the old AqEmu site) |
| `aq2.u5` | 2048 | a5e0b955... | Character-generator ROM (charset), from the same authentic MAME zip |
| `aquarius-mame-bios.zip` | 15286 | 924ee89b... | Complete MAME `aquarius` BIOS set (the three ROMs above, torrentzipped); hash matches the RetroBIOS catalogue |
| `nightstalker-1982-mattel.bin` | 16384 | aba7a0ae... | Night Stalker cartridge dump |
| `tron-deadly-discs-1982-mattel.bin` | 16384 | 1ab15854... | TRON Deadly Discs cartridge dump |

MAME set also covers the Aquarius II ("Chess"): `aquarius2.zip` (md5 7a5f90f6...)
and variants are catalogued in RetroBIOS but not stored here (out of scope v1).

## Tape images (`resources/tapes/`)

| File (decoded) | What it is |
|---|---|
| `TOSEC-Mattel-Aquarius-2012-04-23.zip` | Full TOSEC Aquarius set: 57 titles, 98 zips of cartridge `.bin` dumps and `.caq`/`.wav` tape images (Mattel, Add On Electronics, K. Baker, PD). Includes Aquarius BASIC (Microsoft), Fileform, Finform-era titles, Millypede in both CAQ and WAV form. |

## Technical references (`resources/tech/`, plain text)

| File | What it is |
|---|---|
| `aquarius-faq-digitpress.html` | The classic Digitpress Aquarius FAQ (history, specs, Aquarius II) |
| `aquarius-chipinfo.txt` | Chip-level info from the old AqEmu site |
| `AqHex-char-set.txt` | Character set / hex tables for the charset ROM |
| `aqemu-rom-disassembly.txt` | Annotated ROM disassembly (AqEmu project) |
| `mattpilz-s2-rom-disassembly.html` | S2 ROM annotated disassembly (aquarius.mattpilz.com) |

## Not stored in-repo (too large for the text-only bulk commit)

These were fetched during the 2026-11-28 resource sweep and delivered alongside
this repo; restore them into `resources/` (or re-fetch from the source URLs):

- `manuals/` â 17 PDF scans (~130 MB): Owner's Manual, Mini Expander manual,
  Extended Microsoft BASIC cartridge instructions, Simplified Instruction
  Cards, Aquarius Guide to Home Computing, and 12 game manuals (AD&D Treasure
  of Tarmin, Astrosmash, Biorhythms, Burger Time, Chess, Melody Chase, Night
  Stalker, Snafu, Space Speller, TRON Deadly Discs, Utopia, Zero In).
- `emulators/` â reference emulator binaries: AqEmu (classicgaming archive
  build), Virtual Aquarius v5 (`vaq5.zip`), AqEmu v1.0.0.2 (Internet Archive
  software item), `netmanyagi_mattel-aquarius.zip` (community software pack).

## Source URLs (for re-fetch)

- BIOS set: https://archive.org/details/aquarius_202403 (MAME-format `qquarius.zip`)
- Hash catalogue: https://abdess.github.io/retrobios/systems/mattel/ (RetroBIOS)
- TOSEC tape set: https://archive.org/details/Mattel_Aquarious_TOSEC_2012_04_23
- Manuals: https://archive.org/details/MattelAquariusManuals Â· https://archive.org/details/mini-expander-manual-aquarius-1982 Â· https://archive.org/details/aquarius-guide-home-computing Â· https://archive.org/details/aquarius-instruction-cards Â· https://archive.org/details/aquariusextendedbasicinstructions Â· Owner's Manual via https://archive.org/details/VariousMachineManuals
- AqEmu archive: https://archive.kontek.net/aqemu.classicgaming.gamespy.com/Files/
- AqEmu v1.0.0.2: https://archive.org/details/mattel-electronics-aquarius-aqemu-v1.0.0.2-emu-pc-emulator_202409
- Tech pages: https://www.vdsteenoven.com/aquarius/ (techinfo, iomap, mempointer, malloc) Â· http://www.digitpress.com/faq/aquarius.htm Â· https://aquarius.mattpilz.com/s2-disassembly.php
- MS-DOS 2.11 for Aquarius: https://archive.org/details/aquarius-ms-dos-2.11
