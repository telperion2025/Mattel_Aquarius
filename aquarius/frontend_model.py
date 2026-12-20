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
  - typing text in for the user (paste a BASIC listing, "Start BASIC"),
    the screen as plain text (copy) and a one-line machine summary for
    the status bar

`aquarius/frontend_tk.py` is a thin view over this model.
"""

import base64
import hashlib
import json
import pathlib
import zlib

from .caq import caq_from_recording, caq_pulses, parse_caq
from .cassette import TapeDeck
from .keyboard import host_key_to_scans
from .machine import AquariusMachine
from .video import TEXT_COLS, TEXT_ROWS, frame_buffer, frame_buffer_colour

RAM_PACK_CHOICES = (0, 16, 32, 48)

# [C 2026-12-20] typed-in text (paste, "Start BASIC"): each key is held
# for TYPE_HOLD_FRAMES and released for TYPE_GAP_FRAMES; RETURN gets
# TYPE_LINE_FRAMES more so BASIC can store the line.  The ROM debounces
# over 4 scans, so a key must be held across several scans; these values
# were measured against the synth24 BASIC (a whole listing still goes in
# with 1/1/4) and carry margin for the real ROM (tests/test_ui_model.py).
# While text is being typed the machine runs at least TYPE_TURBO frames
# per tick so a long listing goes in quickly.
TYPE_HOLD_FRAMES = 2
TYPE_GAP_FRAMES = 1
TYPE_LINE_FRAMES = 6
TYPE_TURBO = 4

ROM_NAMES = {"s1": "Aquarius ROM (S1)", "s2": "Aquarius ROM (S2)",
             "synth": "Synthetic ROM", "synth24": "Built-in Synth ROM"}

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
        self._typing = []
        self._type_key = None
        self._pasting = False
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
        self.tape_name = None
        self.cancel_typing()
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
            "Use File > Load ROM folder",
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
        """One UI tick: `frames` frames unless paused, times `turbo`.

        While keys are going in (typed or pasted) the machine runs frame
        by frame so each key is held and released on time; while pasted
        text is pending it runs at least TYPE_TURBO frames per tick so a
        long listing goes in quickly.
        """
        if self.paused:
            return 0
        n = frames * self.turbo
        if self._type_key is None and not self._typing:
            self.machine.run(n)
            return n
        if self._pasting:
            n = max(n, frames * TYPE_TURBO)
        for _ in range(n):
            self._type_step()
            self.machine.run(1)
        return n

    # ---- Keys and typed-in text ---------------------------------------------
    # [C 2026-12-20] the Aquarius keyboard has no rollover the ROM can use:
    # it debounces one key over several scans, so two keys down at once,
    # or a tap shorter than a few scans, loses characters.  Host keys
    # therefore go through one queue with pasted text: a key pressed while
    # the machine is idle goes straight down (and stays down as long as
    # the host key is held, for games); a key pressed while another is
    # still going in waits its turn, so fast typing loses nothing.
    KEY_BUFFER = 32                 # host keys queued at most

    def key_down(self, ch: str, ctrl: bool = False) -> bool:
        """A host key went down: `ch` (with the Aquarius CTRL key if
        `ctrl`).  Returns False for characters with no Aquarius key."""
        if host_key_to_scans(ch) is None:
            return False
        if self._type_key is None and not self._typing:
            self._press(ch, ctrl)
            self._type_key = [(ch, ctrl), "held", TYPE_HOLD_FRAMES]
        elif len(self._typing) < self.KEY_BUFFER:
            self._typing.append((ch, ctrl))
        return True

    def key_up(self, ch: str) -> None:
        """The host key for `ch` came up: let go once it has been held
        long enough for the ROM to see it."""
        k = self._type_key
        if k is not None and k[1] == "held" and k[0][0] == ch:
            k[1] = "hold"

    def release_keys(self) -> None:
        """Every host key came up (the window lost focus): no stuck keys.
        Pasted text keeps going in."""
        k = self._type_key
        if k is not None and k[1] == "held":
            k[1] = "hold"

    def type_text(self, text: str) -> tuple:
        """Queue `text` to be typed on the emulated keyboard.

        Newlines become RETURN, tabs become spaces; characters with no
        Aquarius key are left out.  Returns (queued, skipped) counts.
        """
        text = (text.replace("\r\n", "\n").replace("\r", "\n")
                .replace("\t", " "))
        queued = skipped = 0
        for ch in text:
            if ch == "\n":
                ch = "\r"
            if host_key_to_scans(ch) is None:
                skipped += 1
                continue
            self._typing.append((ch, False))
            queued += 1
        if queued:
            self._pasting = True
        return queued, skipped

    @property
    def typing(self) -> bool:
        """True while pasted (typed-in) text is still going in."""
        return self._pasting

    @property
    def keys_pending(self) -> bool:
        """True while any key (typed, pasted or held) is still going in."""
        return self._type_key is not None or bool(self._typing)

    @property
    def typing_left(self) -> int:
        return len(self._typing)

    def cancel_typing(self) -> None:
        """Drop queued text and let go of the key going in."""
        if self._type_key is not None:
            self._release(*self._type_key[0])
        self._typing = []
        self._type_key = None
        self._pasting = False

    def _press(self, ch, ctrl) -> None:
        kb = self.machine.bus.keyboard
        if ctrl:
            kb.set_control(True)
        kb.press(ch)

    def _release(self, ch, ctrl) -> None:
        kb = self.machine.bus.keyboard
        kb.release(ch)
        if ctrl:
            kb.set_control(False)

    def _type_step(self) -> None:
        """Advance the key queue by one frame."""
        key = self._type_key
        if key is None:
            if not self._typing:
                self._pasting = False
                return
            ch, ctrl = self._typing.pop(0)
            self._press(ch, ctrl)
            self._type_key = [(ch, ctrl), "hold", TYPE_HOLD_FRAMES]
            return
        key[2] -= 1
        if key[1] == "held":            # host key still down
            key[2] = max(key[2], 0)
            return
        if key[2] > 0:
            return
        if key[1] == "hold":
            self._release(*key[0])
            ch = key[0][0]
            gap = TYPE_GAP_FRAMES + (TYPE_LINE_FRAMES if ch == "\r" else 0)
            self._type_key = [key[0], "gap", gap]
        else:
            self._type_key = None
            if not self._typing:
                self._pasting = False

    def start_basic(self) -> bool:
        """Type CALL A000 at the synth monitor prompt (built-in ROM only)."""
        if self.no_rom or self.rom_variant != "synth24":
            return False
        self.type_text("CALL A000\n")
        return True

    # ---- Text and status ----------------------------------------------------
    def screen_rows(self) -> list:
        """The 40x24 text screen as 24 strings, trailing blanks removed.

        Characters outside printable ASCII (block graphics) become spaces.
        """
        raw = self.machine.bus.screen_text()
        text = "".join(chr(b) if 32 <= b < 127 else " " for b in raw)
        return [text[i:i + TEXT_COLS].rstrip()
                for i in range(0, TEXT_COLS * TEXT_ROWS, TEXT_COLS)]

    def screen_as_text(self) -> str:
        """The screen as copyable text, without trailing blank lines."""
        return "\n".join(self.screen_rows()).strip("\n") + "\n"

    def rom_name(self) -> str:
        if self.no_rom:
            return "No ROM"
        return ROM_NAMES.get(self.rom_variant, self.rom_variant)

    def summary(self) -> str:
        """One line for the status bar: ROM, memory, extras, run state."""
        parts = [self.rom_name()]
        parts.append(f"{self.ram_pack_kb} KB RAM pack" if self.ram_pack_kb
                     else "no RAM pack")
        if self.mini_expander:
            parts.append("Mini Expander")
        if self.cart is not None:
            parts.append("cartridge")
        if self.tape_name is not None:
            parts.append(f"tape {self.tape_name.strip() or '(no name)'}")
        if self.paused:
            parts.append("PAUSED")
        elif self.turbo != 1:
            parts.append(f"speed x{self.turbo}")
        if self.typing:
            parts.append(f"typing ({self.typing_left} left)")
        return " \u00b7 ".join(parts)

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
        self.tape_name = name.decode("ascii", "replace")
        return self.tape_name

    def record_caq(self) -> bytes:
        """Stop-and-eject: the CSAVE recording so far, as .CAQ bytes."""
        return caq_from_recording(self.deck.recorded_pulses())


__all__ = ["AquariusApp", "RomError", "verify_md5", "RAM_PACK_CHOICES",
           "ROM_NAMES"]
