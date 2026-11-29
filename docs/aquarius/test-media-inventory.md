# Test media inventory: every locateable Aquarius game/software image

**Status:** current (2026-11-29). This is the testing media census for the
0.99 phase: what exists, where it comes from, what md5 it has, and how
each format maps onto the emulator's test paths. Per the
development-mode doctrine (`media.md`), media is used **locally for
testing only** and is never committed or distributed. Only this
inventory (names, hashes, source URLs) lives in the repository.

All archives below were downloaded and md5-verified against their
archive.org metadata on 2026-11-29.

## Sources

| Source (archive.org item) | Contents | Archive md5 |
|---|---|---|
| `Mattel_Aquarious_TOSEC_2012_04_23` | TOSEC 2012-04-23 set, 57 titles (see corpus A) | `039f0daa07cbc6d500bc14c76d60cde8` (matches `manifest.md5`) |
| `mattel-electronics-aquarius-games-complete` | "~Mattel Electronics Aquarius Games (Complete)~" zip | `678807bfd9c110837da0ed711ad7e647` |
| `pack-roms-mattel-aquarius` | "ROMs Mattel Aquarious.rar" (same corpus, RAR-packed) | `e958c5c171558e34952a7dd5f3411132` |
| `itchio_homebrew_crawl_aquarius` | 2023 itch.io homebrew crawl (see corpus B) | `7abcdb4f27c14804ed365f156f5814e1` / `4266db7d5c4728e4158dd5a8c6ac9cc8` |
| `aquariworm` | Aquariworm homebrew cart ROM + cassette scans | `AWorm.rom` md5 below |
| `aquarius_202403` | MAME `aquarius` BIOS zip (`aq.u2`, `aq2.u5`, `aq_s2.u2`) | `924ee89b84fd73e6547f38c1188b1a54` (matches `manifest.md5`) |

Direct download base: `https://archive.org/download/<item>/<file>`.

## Corpus A — TOSEC 2012-04-23 (the commercial corpus)

55 files: 44 `.caq` tape images, 2 `.wav` tape recordings (Millypede
both tapes), 13 Mattel-era `.bin` dumps (16 KB each) plus one 8 KB
`.bin`. Titles: 3D Battle Zone, AD&D, Alien Quest, Aliens, Aquarius
BASIC, Aquarius Logo, Astrosmash, Biorhythms, Bounder, Breakout, Chess
(proto), Chuckman, Cute Cubes, D-Fenders, Ed-On, Fileform (+alt),
Gridbug, Macho Man, Mazantics, Melody Chase, Millypede (CAQ + WAV),
Mould, N-Vaders, Night Stalker, Pack Mr., Postman Pot, Snafu,
Stalactites, Torment, Tron - Deadly Discs, Utopia, Window (PD),
Zero-In.

Verified identities inside this corpus:

- `Aquarius BASIC (1982)(Microsoft).bin` = md5 `c88469aa8d204ea2c80fbfc09df45839`
  = our `aq_s2.u2` (the S2 BASIC ROM, 8 KB).
- `Night Stalker (1982)(Mattel).bin` = md5 `aba7a0aebf74c46f3e200b0da9d34dc0`
  and `Tron - Deadly Discs (1982)(Mattel).bin` = md5 `1ab15854f4cd5fe275dfbb1250672f82`
  = the two cartridge dumps already pinned in `manifest.md5`. The other
  16 KB Mattel `.bin` files (AD&D, Astrosmash, Chess proto, Fileform,
  Melody Chase, Snafu, Utopia, Zero-In, Aquarius Logo) are the same kind
  of raw cartridge dump — usable via the Stage 4 cart path once each
  cart's XOR key law is derived (per-cart key from its own checksum,
  `legal-cleanup`-adjacent notes in `stage-4.md`).

The `mattel-electronics-aquarius-games-complete` zip is a **byte-identical
subset** of the TOSEC corpus (every md5 matches; it adds no title). The
RAR pack likewise duplicates it. One canonical copy is enough.

Full md5 list (path is inside `Mattel Aquarious [TOSEC]/Various/`):

```
0e7c55a973f94e06767b6077f94d18f0  3D Battle Zone (1984)(Add On Electronics)(Tape 1 of 2).caq
8f800c9b65b1b12697bd6d862f7b7fd2  3D Battle Zone (1984)(Add On Electronics)(Tape 2 of 2).caq
d0deffb195d1d3fa3a2ba9a301ff671d  Advanced Dungeons & Dragons (1982)(Mattel).bin
c61d8afdbd58c05e71f615018ca6bced  Alien Quest (19xx)(-)(Tape 1 of 2).caq
779ffd816646399a2e2c53a84764d9d3  Alien Quest (19xx)(-)(Tape 2 of 2).caq
9c7d503c4c7c466763e172ce79cc6113  Aliens (1983)(Add On Electronics)(Tape 1 of 2).caq
ff3427868e62afa0fb97f4a65c3febcc  Aliens (1983)(Add On Electronics)(Tape 2 of 2).caq
c88469aa8d204ea2c80fbfc09df45839  Aquarius BASIC (1982)(Microsoft).bin
fda17bf5f2e0dc5cc78879c6ee2cfe4c  Aquarius Logo (1982)(Mattel).bin
045e9a70b1d62c0a104a9739528dd02a  Astrosmash (1982)(Mattel).bin
064ce3d5a5652b4658e8b68dcb590099  Biorhythms (1983)(Mattel).bin
e2ee7ab0f8ad89d268f58520265e9535  Bounder (1984)(Add On Electronics)(Tape 1 of 2).caq
00cfbdfd4ec2b4454d910976e2cb0614  Bounder (1984)(Add On Electronics)(Tape 2 of 2).caq
6f1056d6a0f3a94b5665c2a38156372c  Breakout (1983)(Add On Electronics)(Tape 1 of 2).caq
1384e7161bc8ef6b20bbf7e7378c1833  Breakout (1983)(Add On Electronics)(Tape 2 of 2).caq
4d41df193e455d142bcf264d8360d4a0  Chess (1982)(Mattel)(proto).bin
3c04b4ac18b49dff020763c82480bd9e  Chuckman (1983)(Add On Electronics)(Tape 1 of 2).caq
a14912d4346a19e47b4c182f1f746e13  Chuckman (1983)(Add On Electronics)(Tape 2 of 2).caq
70495a7dfac656449e7bf37381d13902  Cute Cubes (19xx)(K. Baker)(Tape 1 of 2).caq
73a8ca88cf4031b75849928ace8ff3c5  Cute Cubes (19xx)(K. Baker)(Tape 2 of 2).caq
1ea9ef0da40ae75bf54738e6c9fb4b5f  D-Fenders (1983)(Add On Electronics)(Tape 1 of 2).caq
cfc684340290e59da18069e43d4cb276  D-Fenders (1983)(Add On Electronics)(Tape 2 of 2).caq
10ee2f14f697258725a56e77dcee2ba1  Ed-On (1983)(Add On Electronics)(Tape 1 of 2).caq
76f6d91417e829296a06f06e0ad0207a  Ed-On (1983)(Add On Electronics)(Tape 2 of 2).caq
aae015b91357f35e3ef3cb425b157675  Fileform (1982)(Mattel).bin
3823ba0bcae8546bf1b5f12e8e4249c1  Fileform (1982)(Mattel)[a].bin
38364a37ec9cf3812cc191db84c08552  Gridbug (1983)(Add On Electronics)(Tape 1 of 2).caq
0dc09efe24019aa70e80ae894fcaf158  Gridbug (1983)(Add On Electronics)(Tape 2 of 2).caq
ef080bd39a8c7700f4b8d9a0243c29f4  Macho Man (19xx)(K. Baker)(Tape 1 of 2).caq
2bb1a1a44ef8269fb50d42bce78354a5  Macho Man (19xx)(K. Baker)(Tape 2 of 2).caq
72fced6097f98da5b167935521b8b097  Mazantics (1984)(Add On Electronics)(Tape 1 of 2).caq
06f8a02aa7b0eacb4488c88a289313cf  Mazantics (1984)(Add On Electronics)(Tape 2 of 2).caq
d671fa68b189230d41ceb48358c5819c  Melody Chase (1982)(Mattel).bin
5e07a9c66604a34d56b2f7a5e5e30818  Millypede (1983)(Add On Electronics)(Tape 1 of 2)[CAQ].caq
2c85d26f9ed18a0f19a4cc59d74f6ca1  Millypede (1983)(Add On Electronics)(Tape 1 of 2)[WAV].wav
d5f8f6e4b42f6541b770236e7113f07f  Millypede (1983)(Add On Electronics)(Tape 2 of 2)[CAQ].caq
ecb8abd72c395df43eb07ffb0340f0bc  Millypede (1983)(Add On Electronics)(Tape 2 of 2)[WAV].wav
24d048489c40ca0b8bc9158032037aaa  Mould (19xx)(-)(Tape 1 of 2).caq
27dd881a30b0344fe624844c79aaea93  Mould (19xx)(-)(Tape 2 of 2).caq
b93b9a941b6408ddbfccfe6c893cb1f9  N-Vaders (1983)(Add On Electronics)(Tape 1 of 2).caq
ad07373fd88a9ffb8d15d9e7ce8171f8  N-Vaders (1983)(Add On Electronics)(Tape 2 of 2).caq
aba7a0aebf74c46f3e200b0da9d34dc0  Night Stalker (1982)(Mattel).bin
b35ad651484d873c02e305da44a98ce5  Pack Mr. (1983)(Add On Electronics)(Tape 1 of 2).caq
04c32eb263f0ebc043307ecfa563755a  Pack Mr. (1983)(Add On Electronics)(Tape 2 of 2).caq
ddc927031e45b892aca8a680359c03c7  Postman Pot (1984)(Add On Electronics)(Tape 1 of 2).caq
bd7c54af4677dd46c66fbe8619f7939d  Postman Pot (1984)(Add On Electronics)(Tape 2 of 2).caq
be9401f863b151ee7400fb466c03be67  Snafu (1982)(Mattel).bin
c8808b2f3ac46743fefc4e41996a8230  Stalactites (1984)(K. Baker)(Tape 1 of 2).caq
ca8c8b13020ea367cf14204c5c0ccdb6  Stalactites (1984)(K. Baker)(Tape 2 of 2).caq
28d2d6092dc75655c6ea4de3fbb36611  Torment (19xx)(-)(Tape 1 of 2).caq
edc5ec2fe08bf35d1403ed02810f9e43  Torment (19xx)(-)(Tape 2 of 2).caq
1ab15854f4cd5fe275dfbb1250672f82  Tron - Deadly Discs (1982)(Mattel).bin
ac9cb55ef156dd19165a67f81c7d4030  Utopia (1982)(Mattel).bin
d54031c6db0627553676791958e8f82c  Window (2000)(-)(PD).caq
8cce3189525386168fa5ddd170f2de38  Zero-In (1983)(Mattel).bin
```

## Corpus B — modern homebrew (freely downloaded from itch.io via the
archive.org crawl, 2023)

| Title | File | Size | md5 | Format |
|---|---|---|---|---|
| AQUATRIS | `aquatris.rom` | 8192 | `afe286189ade27558c8238d7a2600fe5` | cart ROM |
| Infernal City | `city.caq` / `_city.caq` | 28817 / 147 | `cf2f8208a898f543e78341e949174ae3` / `201da4e036967e6c487df139d6037a9f` | CAQ (+CSAVE fragment?) |
| La Ville infernale | `ville.caq` / `_ville.caq` / `la ville infernale.wav` | 29303 / 147 | `b38980f5a5e5a59f3c1ffbadd56c2d91` / `684d21a6a9b706ba8109d9f6323689d0` / `1b4d5de6e2425815f127f7774c3ab8c0` | CAQ + WAV |
| S&Bert | `S&Bert.caq` | 1542 | `9fcd83c769fb84c9c3018c4d9824c9be` | CAQ |
| Bombyx | `Bombyx.caq` | 26079 | `7780124382f36a0d1c18dd34c4f51b47` | CAQ |
| Aquarius Lander | `LANDER` (+ .bas, .SCR) | — | (BASIC source + screens, not an image) | loads via tape deck |
| Le jardin des œufs 0.9 | `jardin_ntsc.bin` / `jardin_pal.bin` | 16384 | `c2b97ea620ce9c2bbe727d70526f0d80` / `35bfdca500c801856bbd9bbf5652a809` | cart ROM (NTSC/PAL) |
| Le jardin des œufs 0.95 | `jardin.bin` / `garden.bin` | 16384 | `d892437c22c71efec7153d711c548a9b` / `523575f40c2201fd09e7faf63a1c1aed` | cart ROM (FR/EN) |
| aquaYeti | `aquaYeti.bin` | 8000 | `36cd11a3f254e2df929f11a65b9a5403` | cart ROM |
| (ASM SDK demo) | `example01.rom` + `library/*.bas` | 8192 | `01d3484d3c73a0e21043a1e153ed6f11` | cart ROM + BASIC library |
| Aquariworm | `AWorm.rom` | 16384 | `9540e368b72fcb8986e72c9ab538d4de` | cart ROM (item `aquariworm`) |

Homebrew value for testing: these are modern cart ROMs and CAQs by
living authors, publicly distributed on itch.io — ideal compatibility
targets, and (unlike corpus A) candidates for licence-cleared test
fixtures **if** the authors grant permission ([TBD], per-author ask;
do not assume).

## BIOS set note (hash discrepancy, 2026-11-29 [C])

The MAME `aquarius.zip` (item `aquarius_202403`, zip md5 matches our
manifest) contains `aq.u2` = `2ba1b5a59a9d6f00f8a1da270f4d6557`,
`aq2.u5` = `2f72017325ac24c074d7cdd5d00173a7`, `aq_s2.u2` =
`c88469aa8d204ea2c80fbfc09df45839`. The first two **differ** from the
manifest's `aq.u2` = `dd606eb1…` / `aq2.u5` = `a5e0b955…`; only
`aq_s2.u2` matches. This is the same bad-dump vs good-dump split the
2026-11-29 manifest correction found (the old manifest accidentally
carried the MAME hashes). The manifest's hashes remain the project's
ground truth; the MAME pair is retained here only as an identified
variant. Both sets can be tested locally against the ROM md5 verifier.

## Format → test-path map

- `.caq` — CAQ container, loads through `caq.py` / the frontend tape
  deck (Stage 6). Directly testable now.
- `.wav` — audio of a real tape; rendering/sampling audio in is a
  frontend concern ([TBD] per stage-3). Useful later as a codec
  round-trip oracle.
- Mattel `.bin` (16 KB) — raw cartridge dumps; mount via the cart path
  (Stage 4 laws; per-cart XOR key derived from the dump itself).
- Homebrew `.rom`/`.bin` (8-16 KB) — raw cart ROMs, typically no
  Mattel latch/XROMCHK scrambling; mount at $C000 plain. Verify per
  title (a bad mount crashes like a wrong-key Mattel cart).
- `Aquarius BASIC (1982)(Microsoft).bin` (8 KB) — the S2 BASIC ROM
  itself, not a cart.

## How this feeds Stage 9

`stage-9.md` fidelity testing needs exactly this spread: the real ROMs
as oracle, CAQs to prove tape cross-compatibility in both directions,
Mattel carts to prove the latch law survives the synthetic boot, and
homebrew carts as latch-free cart-path checks.
