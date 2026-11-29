# Mattel Aquarius — Reference Resource Collection

Research archive for the Aquarius emulator project (see
`docs/aquarius/design-spec.md`). Everything here is third-party material
gathered for study and emulator testing; none of it is part of the
from-scratch emulator code.

**No ROM images, cartridge dumps, or tape images are distributed with this
repository.** The expected files and their MD5 hashes are documented in
`docs/aquarius/manifest.md5` and `docs/aquarius/media.md`; supply your own
copies.

## ROM and tape media (user-supplied)

The emulator needs `aq.u2` (8 KB BASIC ROM) and `aq2.u5` (2 KB charset
ROM). Optional S2 BASIC, cartridge dumps, and tape images are listed in
`docs/aquarius/media.md` with their hashes. Place them under
`decoded/roms/` by default and verify them with:

```sh
python3 tools/verify_roms.py decoded/roms
```

The expected hash catalogue for the full historical set is kept in
`docs/aquarius/manifest.md5`:

| File | Size | MD5 | What it is |
|---|---|---|---|
| `aq.u2` | 8192 | `dd606eb15ef56d3b48b59371d53b358b` | BASIC ROM, S1 variant |
| `aq_s2.u2` | 8192 | `c88469aa8d204ea2c80fbfc09df45839` | BASIC ROM, S2 variant |
| `aq2.u5` | 2048 | `a5e0b955b12eaa09373caffd28da8666` | Character-generator ROM |
| `aquarius-mame-bios.zip` | 15286 | `924ee89b84fd73e6547f38c1188b1a54` | Complete MAME `aquarius` BIOS set |
| `nightstalker-1982-mattel.bin` | 16384 | `aba7a0aebf74c46f3e200b0da9d34dc0` | Night Stalker cartridge dump |
| `tron-deadly-discs-1982-mattel.bin` | 16384 | `1ab15854f4cd5fe275dfbb1250672f82` | TRON Deadly Discs cartridge dump |
| `TOSEC-Mattel-Aquarius-2012-04-23.zip` | — | `039f0daa07cbc6d500bc14c76d60cde8` | TOSEC cartridge/tape collection |

MAME also catalogues the Aquarius II ("Chess") set (`aquarius2.zip`,
md5 `7a5f90f6...`); it is out of scope for v1 and is not used here.

## Technical references retained with credit

These are reference reading only, not emulator source. Full credit and
permission notes live in `resources/tech/CREDITS.md`.

| File | What it is | Credit / terms |
|---|---|---|
| `aqemu-rom-disassembly.txt` | Annotated Aquarius ROM disassembly | Kenny Millar, 2000. Header permits copying/distribution with credit and contact details; kept intact. |
| `aquarius-faq-digitpress.html` | The classic Digitpress Aquarius FAQ | Copyright 2000 Fred Horvat and Sylvain De Chantal. Copying allowed if copyright/contributors sections remain intact and no fee is charged; file is unmodified. |

## External technical references (not stored)

These are linked rather than redistributed because their licensing or
provenance does not permit a clean in-repo copy:

| Reference | Description | Link |
|---|---|---|
| AqEmu character-set hex dump (`AqHex-char-set.txt`) | Kenny Millar's hex dump of the Aquarius ROM; effectively a second ROM copy and carries no redistribution grant. | [AqEmu archive](https://archive.kontek.net/aqemu.classicgaming.gamespy.com/Files/) |
| AqEmu chip/ROM tables (`aquarius-chipinfo.txt`) | Old AqEmu chip and ROM byte tables; provenance/license unclear. | [AqEmu archive](https://archive.kontek.net/aqemu.classicgaming.gamespy.com/Files/) |
| Matt Pilz S2 disassembly viewer | Web viewer of Millar's S2 disassembly; the page markup/scripts and annotations are Matt Pilz's work with no explicit redistribution license. | [aquarius.mattpilz.com/s2-disassembly.php](https://aquarius.mattpilz.com/s2-disassembly.php) |

## Reference material not stored in-repo

Fetched during the 2026-11-28 resource sweep and deliberately kept outside
the repository:

- `manuals/` — 17 PDF scans (~130 MB): Owner's Manual, Mini Expander
  manual, Extended Microsoft BASIC cartridge instructions, Simplified
  Instruction Cards, Aquarius Guide to Home Computing, and 12 game manuals
  (AD&D Treasure of Tarmin, Astrosmash, Biorhythms, Burger Time, Chess,
  Melody Chase, Night Stalker, Snafu, Space Speller, TRON Deadly Discs,
  Utopia, Zero In).
- `emulators/` — reference emulator binaries: AqEmu (classicgaming archive
  build), Virtual Aquarius v5 (`vaq5.zip`), AqEmu v1.0.0.2 (Internet
  Archive software item), and `netmanyagi_mattel-aquarius.zip` (community
  software pack).

## Source URLs (for re-fetch)

- BIOS set: https://archive.org/details/aquarius_202403 (MAME-format)
- Hash catalogue: https://abdess.github.io/retrobios/systems/mattel/ (RetroBIOS)
- TOSEC tape set: https://archive.org/details/Mattel_Aquarious_TOSEC_2012_04_23
- Manuals: https://archive.org/details/MattelAquariusManuals ·
  https://archive.org/details/mini-expander-manual-aquarius-1982 ·
  https://archive.org/details/aquarius-guide-home-computing ·
  https://archive.org/details/aquarius-instruction-cards ·
  https://archive.org/details/aquariusextendedbasicinstructions ·
  https://archive.org/details/VariousMachineManuals
- AqEmu archive: https://archive.kontek.net/aqemu.classicgaming.gamespy.com/Files/
- AqEmu v1.0.0.2: https://archive.org/details/mattel-electronics-aquarius-aqemu-v1.0.0.2-emu-pc-emulator_202409
- Tech pages: https://www.vdsteenoven.com/aquarius/ (techinfo, iomap,
  mempointer, malloc) · http://www.digitpress.com/faq/aquarius.htm ·
  https://aquarius.mattpilz.com/s2-disassembly.php
- MS-DOS 2.11 for Aquarius: https://archive.org/details/aquarius-ms-dos-2.11
