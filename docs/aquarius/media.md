# Media setup: ROMs, cartridges, and tapes

**Status:** current (2026-11-29). This repository does **not** distribute
ROM images, cartridge dumps, tape images, or other copyrighted binaries.
The emulator and the test suite are written to use a user-supplied media
directory. The documented no-ROM shell lets the frontend run on a bare
checkout.

## Required ROM set

| File | Size | MD5 (from `docs/aquarius/manifest.md5`) | Purpose |
|---|---|---|---|
| `aq.u2` | 8192 | `dd606eb15ef56d3b48b59371d53b358b` | BASIC ROM, S1 (default) |
| `aq2.u5` | 2048 | `a5e0b955b12eaa09373caffd28da8666` | Character-generator / charset ROM |

Optional:

| File | Size | MD5 | Purpose |
|---|---|---|---|
| `aq_s2.u2` | 8192 | `c88469aa8d204ea2c80fbfc09df45839` | BASIC ROM, S2 variant |
| `aquarius-mame-bios.zip` | 15286 | `924ee89b84fd73e6547f38c1188b1a54` | Complete MAME `aquarius` BIOS set |
| `nightstalker-1982-mattel.bin` | 16384 | `aba7a0aebf74c46f3e200b0da9d34dc0` | Night Stalker cartridge |
| `tron-deadly-discs-1982-mattel.bin` | 16384 | `1ab15854f4cd5fe275dfbb1250672f82` | TRON Deadly Discs cartridge |
| `TOSEC-Mattel-Aquarius-2012-04-23.zip` | — | `039f0daa07cbc6d500bc14c76d60cde8` | TOSEC tape/cartridge collection |

The hashes above are the values already pinned in
`docs/aquarius/manifest.md5`; obtaining the media is your responsibility.

## Where to put it

The default location is `decoded/roms/` (ignored by Git):

```text
decoded/
  roms/
    aq.u2
    aq2.u5
    aq_s2.u2              # optional
    nightstalker-1982-mattel.bin
    tron-deadly-discs-1982-mattel.bin
```

Any directory works when passed explicitly:

```sh
python3 -m aquarius.frontend_tk /path/to/roms
python3 run_headless.py /path/to/roms/aq_s2.u2 --frames 60 --screen
```

The frontend loader verifies each file against
`docs/aquarius/manifest.md5` by basename before booting.

## Verify before running

```sh
python3 tools/verify_roms.py decoded/roms
```

The tool requires `aq.u2` and `aq2.u5`, verifies any other manifest-listed
files it finds, and exits non-zero on a missing required file or a hash
mismatch. Without the required ROMs the frontend starts in the no-ROM shell
and ROM-dependent tests are skipped.

## Cartridges and tapes

- Cartridges are 16 KB `.bin` dumps mounted through the frontend's
  **File → Mount cartridge** menu.
- Tapes use the `.CAQ` container; mount them through
  **File → Insert tape**. The cassette codec is ROM-derived and does not
  require an external tool.
- Do not commit media. `.gitignore` excludes `roms/`, `cartridges/`,
  `tapes/`, `decoded/`, and `*.caq`.

## Reference material still in the repository

`resources/tech/` contains third-party technical references (ROM
disassembly, chip notes, articles) kept for study. They are not emulator
source and remain subject to their original authors' rights; see
`docs/aquarius/resources.md` for provenance and source URLs.

## Repository history (maintainers)

The media blobs formerly stored under `resources/roms/` and
`resources/tapes/` were removed from the current tree, but they remain in
Git history on the remote. **This is a pressing release blocker.** See
`docs/aquarius/legal-cleanup.md` for the verified purge procedure,
force-push steps, and collaborator instructions. Do not re-add media to the
repository.


## Development-mode media use (2026-11-29 [C])

While the project is in development (0.99, pre-release), obtaining and
using the original ROMs, cartridge dumps, and tapes **locally** is
expected and required, for two purposes:

1. **Final acceptance testing** of the emulator itself (the
   ROM-as-ground-truth test suite; media-dependent tests are written to
   run with user-supplied media and skip on a bare checkout).
2. **Fidelity testing of the synthetic ROM** (design goal, see the
   design spec): the original ROMs serve as the oracle the synthetic
   replacement is compared against for hardware-interface behaviour
   (keyboard scan, cassette codec, boot flow, cartridge latch/XROMCHK).

This doctrine changes nothing about distribution: media is never
committed or distributed, only supplied locally by whoever runs the
tests. The synthetic ROM is the freely distributable outcome.

## Test media inventory

A full census of locateable game/software images (commercial TOSEC
corpus, modern homebrew, BIOS variants), with source items, md5s and
the format-to-test-path map, is in
`docs/aquarius/test-media-inventory.md`.
