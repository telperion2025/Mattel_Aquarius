# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Frontend model for the Aquarius (design-spec §8).

GUI-independent harness that carries every behaviour the tkinter
frontend needs, so it can be acceptance-tested headless (the house
rule: no GUI code in the tested path):

  - ROM loading with md5 verification against docs/aquarius/manifest.md5
  - machine configuration: RAM-pack size, Mini Expander, cart slot
  - frame loop control: pause, turbo (frames-per-tick multiplier)
  - screenshots: the greyscale text framebuffer encoded as PNG
  - state snapshots: state() + RAM/packs/AY/lock, saved as JSON
  - virtual tape deck: mount a .CAQ (auto-plays into the next CLOAD),
    record a CSAVE back to .CAQ bytes

`aquarius/frontend_tk.py` is a thin view over this model.
"""

import base64
import hashlib
import json
import pathlib
import zlib

from .caq import caq_from_recording, caq_pulses, parse_caq
from .cassette import TapeDeck
from .machine import AquariusMachine
from .video import TEXT_COLS, TEXT_ROWS, frame_buffer, frame_buffer_colour

RAM_PACK_CHOICES = (0, 16, 32, 48)

# Repository root; the default manifest lives with the repo's docs
# (module-relative, so it resolves regardless of the ROM directory or the
# caller's working directory).
ROOT = pathlib.Path(__file__).resolve().parent.parent
_DEFAULT_MANIFEST = ROOT / "docs" / "aquarius" / "manifest.md5"


def verify_md5(data: bytes, expected: str) -> bool:
    return hashlib.md5(data).hexdigest() == expected.lower()


def _pack_json(obj) -> str:
    """Compact, compressed base64 for potentially large snapshot sub-states."""
    raw = json.dumps(obj, separators=(",", ":")).encode()
    return base64.b64encode(zlib.compress(raw, 9)).decode()


def _unpack_json(text: str):
    return json.loads(zlib.decompress(base64.b64decode(text)))


def _load_manifest(manifest=None) -> dict:
    """basename -> md5 from the manifest (default: docs/aquarius/manifest.md5)."""
    if manifest is None:
        manifest = _DEFAULT_MANIFEST
    manifest = pathlib.Path(manifest)
    try:
        text = manifest.read_text()
    except OSError as e:
        raise RomError(f"cannot read manifest {manifest}: {e}") from e
    expected = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) == 2:
            expected[pathlib.Path(parts[1]).name] = parts[0].lower()
    return expected


def _load_verified(rom_dir: pathlib.Path, name: str, expected: dict) -> bytes:
    path = rom_dir / name
    if not path.exists():
        raise RomError(f"missing ROM image: {path}")
    data = path.read_bytes()
    want = expected.get(name)
    if want and not verify_md5(data, want):
        raise RomError(
            f"{name}: md5 {hashlib.md5(data).hexdigest()} does not "
            f"match manifest {want}")
    return data


ROM_VARIANTS = ("s1", "s2", "synth", "synth24")
_ROM_FILES = {"s1": "aq.u2", "s2": "aq_s2.u2", "synth": "synth.u2",
              "synth24": "synth24.u2"}
# [C 2026-11-29] Stage 9: "synth" selects the project's own clean-room
# ROM images (synth.u2 + synth2.u5, built by synth/build.py, distributed
# as .b64 under synth/dist/ and decoded into the ROM directory).
# [C 2026-12-12] Stage 10: "synth24" is the 24 KB product: monitor
# (low 8 KB, $0000) + 16 KB language bank (mapped $A000-$DFFF).  It was
# "synth20" (12 KB bank, $A000-$CFFF) from 10C-4e2 until the 1.0
# release fixes outgrew the bank (Andrew, 2026-12-12).
_CHARGEN_FILES = {"s1": "aq2.u5", "s2": "aq2.u5", "synth": "synth2.u5",
                  "synth24": "synth2.u5"}


def detect_rom_variant(rom_dir, default: str = "s1") -> str:
    """The ROM variant a folder holds: `default` if its files are there,
    else real S1, then S2, then synthetic.

    [C 2026-12-15] packaging: File > Load ROM directory used to keep the
    running variant, so a user on the built-in synth24 could not load
    their own aq.u2.  Falls back to `default` when nothing matches.
    """
    rom_dir = pathlib.Path(rom_dir)
    order = ((default,) if default in ROM_VARIANTS else ()) \
        + ("s1", "s2", "synth24", "synth")
    for variant in order:
        if ((rom_dir / _ROM_FILES[variant]).exists()
                and (rom_dir / _CHARGEN_FILES[variant]).exists()):
            return variant
    return default


class RomError(Exception):
    """ROM image missing or failed manifest verification."""


class AquariusApp:
    """One configured Aquarius plus its tape deck and run controls."""

    def __init__(self, rom_basic: bytes, chargen: bytes,
                 ram_pack_kb: int = 0, cart: bytes = None,
                 mini_expander: bool = False,
                 no_rom: bool = False, rom_variant: str = "s1",
                 rom_dir=None, lang_rom: bytes = None) -> None:
        # [C] Stage 8 (design-spec §8 TBD #4): with no_rom=True the app
        # runs the documented no-ROM shell -- a real machine model
        # (floating bus, pc pinned at $38) plus an emulator-side banner
        # drawn directly into text RAM, NOT via any ROM.  Loading ROMs
        # later (reconfigure_roms) turns it into a normal machine.
        self.no_rom = no_rom
        self.rom_basic = rom_basic
        self.lang_rom = lang_rom        # [C 2026-11-29] Stage 10: BASIC bank
        self.rom_dir = rom_dir          # [C 2026-11-29] Stage 9: remembered for variant switching
        self.chargen = chargen
        self.rom_variant = rom_variant
        self.ram_pack_kb = ram_pack_kb
        self.cart = cart
        self.mini_expander = mini_expander
        self.paused = False
        self.turbo = 1                  # frames per tick multiplier
        self.audio_enabled = False
        self.audio = None
        self.reset()

    # ---- Construction / verification -------------------------------------
    @classmethod
    def from_directory(cls, rom_dir, ram_pack_kb: int = 0,
                       mini_expander: bool = False,
                       manifest=None, rom_variant: str = "s1") -> "AquariusApp":
        """Load + verify the decoded ROM set from `rom_dir`.

        `manifest` is an md5 manifest file (path) with lines of
        "<md5>  <path>"; entries are matched by basename against the
        ROM files.  Raises RomError if a file is missing or its hash
        disagrees with the manifest.  `rom_variant` selects `aq.u2`
        (S1, default) or `aq_s2.u2` (S2).
        """
        if rom_variant not in ROM_VARIANTS:
            raise ValueError(
                f"rom_variant must be one of {', '.join(ROM_VARIANTS)}")
        rom_dir = pathlib.Path(rom_dir)
        expected = _load_manifest(manifest)
        rom = _load_verified(rom_dir, _ROM_FILES[rom_variant], expected)
        chargen = _load_verified(rom_dir, _CHARGEN_FILES[rom_variant], expected)
        # [C 2026-12-12] the 24 KB product carries its own 16 KB
        # language bank above the 8 KB monitor half
        lang_rom = None
        if rom_variant == "synth24":
            if len(rom) != 24576:     # [C 2026-12-12] was 16384 vs 20480
                raise RomError(
                    f"synth24.u2 must be exactly 24576 bytes, got {len(rom)}")
            lang_rom = rom[8192:]
            rom = rom[:8192]
        return cls(rom, chargen, ram_pack_kb=ram_pack_kb,
                   mini_expander=mini_expander, rom_variant=rom_variant,
                   rom_dir=rom_dir, lang_rom=lang_rom)

    # ---- Machine ----------------------------------------------------------
    def reset(self) -> None:
        self.machine = AquariusMachine(
            self.rom_basic, self.chargen, ram_pack_kb=self.ram_pack_kb,
            cart=self.cart, mini_expander=self.mini_expander,
            no_rom=self.no_rom, rom_variant=self.rom_variant,
            lang_rom=self.lang_rom)
        self.deck = TapeDeck()
        self.deck.attach_recorder(self.machine)
        if self.no_rom:
            self._draw_shell_banner()
        if self.audio_enabled:
            self._attach_audio()

    def _attach_audio(self) -> None:
        from .sound import AudioEngine
        self.audio = AudioEngine(self.machine.bus)
        self.machine.audio = self.audio

    def enable_audio(self):
        """Attach an AudioEngine and return it (idempotent)."""
        if self.audio is None:
            self.audio_enabled = True
            self._attach_audio()
        return self.audio

    def disable_audio(self) -> None:
        self.audio_enabled = False
        if self.audio is not None:
            self.audio.drain()
        self.audio = None
        self.machine.audio = None

    def _draw_shell_banner(self) -> None:
        """Emulator-side banner for the no-ROM shell (documented: this is
        not machine behaviour -- it is written straight into text RAM by
        the emulator, since there is no ROM to render anything)."""
        bus = self.machine.bus
        lines = (
            "NO ROM IMAGE LOADED",
            "",
            "Use File > Load ROM directory",
            "to load and verify the decoded",
            "ROM set (aq.u2 / aq2.u5).",
            "",
            "Machine model: floating bus,",
            "CPU pc pinned at $0038.",
        )
        screen, colour = 0x3000, 0x3400
        for i in range(960):
            bus.write(colour + i, 0x06)            # black on cyan
        top = 8
        for r, line in enumerate(lines):
            c0 = (40 - len(line)) // 2
            for i, ch in enumerate(line):
                bus.write(screen + (top + r) * 40 + c0 + i, ord(ch))

    def reconfigure_roms(self, rom_dir, manifest=None,
                         rom_variant=None) -> None:
        """Load + verify a ROM set at runtime; leaves shell mode."""
        if rom_variant is None:
            rom_variant = self.rom_variant
        if rom_variant not in ROM_VARIANTS:
            raise ValueError(
                f"rom_variant must be one of {', '.join(ROM_VARIANTS)}")
        rom_dir = pathlib.Path(rom_dir)
        expected = _load_manifest(manifest)
        rom = _load_verified(rom_dir, _ROM_FILES[rom_variant], expected)
        chargen = _load_verified(rom_dir, _CHARGEN_FILES[rom_variant], expected)
        lang_rom = None                   # [C 2026-11-29] Stage 10
        if rom_variant == "synth24":
            if len(rom) != 24576:     # [C 2026-12-12] was 16384 vs 20480
                raise RomError(
                    f"synth24.u2 must be exactly 24576 bytes, got {len(rom)}")
            lang_rom = rom[8192:]
            rom = rom[:8192]
        self.rom_basic = rom
        self.lang_rom = lang_rom          # [C 2026-11-29] Stage 10
        self.chargen = chargen
        self.rom_variant = rom_variant
        self.rom_dir = rom_dir          # [C 2026-11-29] Stage 9
        self.no_rom = False
        self.reset()

    def mount_cart(self, cart: bytes) -> None:
        self.cart = bytes(cart) if cart is not None else None
        self.reset()

    def reconfigure(self, ram_pack_kb: int = None,
                    mini_expander: bool = None) -> None:
        if ram_pack_kb is not None:
            if ram_pack_kb not in RAM_PACK_CHOICES:
                raise ValueError("ram_pack_kb must be one of "
                                 + ", ".join(map(str, RAM_PACK_CHOICES)))
            self.ram_pack_kb = ram_pack_kb
        if mini_expander is not None:
            self.mini_expander = mini_expander
        self.reset()

    def tick(self, frames: int = 1) -> int:
        """One UI tick: `frames` frames unless paused, times `turbo`."""
        if self.paused:
            return 0
        self.machine.run(frames * self.turbo)
        return frames * self.turbo

    # ---- Screen / capture ---------------------------------------------------
    def frame_pixels(self) -> bytes:
        """Greyscale capture (legacy contract)."""
        return frame_buffer(self.machine.bus)

    def frame_pixels_colour(self) -> bytes:
        """RGB capture: fg/bg colours per cell, block graphics rendered."""
        return frame_buffer_colour(self.machine.bus)

    def screenshot_png(self) -> bytes:
        from .png import rgb_png
        return rgb_png(TEXT_COLS * 8, TEXT_ROWS * 8,
                       self.frame_pixels_colour())

    def screenshot(self, path) -> None:
        pathlib.Path(path).write_bytes(self.screenshot_png())

    # ---- Snapshots -----------------------------------------------------------
    def snapshot(self) -> dict:
        m = self.machine
        snap = {
            "version": 2,
            "cpu": m.state(),
            "ram": base64.b64encode(bytes(m.bus.ram)).decode(),
            "software_lock": m.bus.software_lock,
            "expansion": [base64.b64encode(p).decode()
                          for p in m.bus.expansion_state()],
            "tape": _pack_json(m.bus.tape_state()),
            "deck": _pack_json(self.deck.state()),
        }
        if m.bus.ay is not None:
            snap["ay"] = m.bus.ay.state()
        return snap

    def restore_snapshot(self, snap: dict) -> None:
        m = self.machine
        # Snapshot state is at an instruction boundary; pending host audio
        # from before the restore would be stale, so discard it.
        if self.audio is not None:
            self.audio.drain()
        if "expansion" in snap and len(snap["expansion"]) != \
                len(m.bus.expansion_state()):
            raise ValueError(
                f"snapshot has {len(snap['expansion'])} expansion packs, "
                f"machine has {len(m.bus.expansion_state())}")
        m.restore(snap["cpu"])
        m.bus.ram[:] = base64.b64decode(snap["ram"])
        m.bus.software_lock = snap.get("software_lock", 0)
        if "expansion" in snap:
            m.bus.restore_expansion(
                [base64.b64decode(p) for p in snap["expansion"]])
        if "tape" in snap:
            m.bus.restore_tape_state(_unpack_json(snap["tape"]))
        if "deck" in snap:
            self.deck.restore(_unpack_json(snap["deck"]))
        if "ay" in snap and m.bus.ay is not None:
            m.bus.ay.restore(snap["ay"])
        elif "ay_regs" in snap and m.bus.ay is not None:
            # v1 snapshots only carried the register file.
            for r, v in enumerate(snap["ay_regs"]):
                m.bus.ay.address_w(r)
                m.bus.ay.data_w(v)

    def save_snapshot(self, path) -> None:
        pathlib.Path(path).write_text(json.dumps(self.snapshot()))

    def load_snapshot(self, path) -> None:
        self.restore_snapshot(json.loads(pathlib.Path(path).read_text()))

    # ---- Tape deck -------------------------------------------------------------
    def insert_caq(self, caq: bytes) -> str:
        """Mount a .CAQ tape; it plays into the next CLOAD the ROM
        performs (auto-play).  Returns the tape's program name."""
        name, payload = parse_caq(caq)
        self.deck.play(self.machine, caq_pulses(caq))
        return name.decode("ascii", "replace")

    def record_caq(self) -> bytes:
        """Stop-and-eject: the CSAVE recording so far, as .CAQ bytes."""
        return caq_from_recording(self.deck.recorded_pulses())


__all__ = ["AquariusApp", "RomError", "verify_md5", "RAM_PACK_CHOICES"]
