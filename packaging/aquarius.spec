# PyInstaller spec for the Mattel Aquarius desktop app.
#
# Build (from the repository root):
#     pip install -r packaging/requirements.txt
#     pyinstaller --noconfirm packaging/aquarius.spec
#
# Output: dist/Aquarius/ (Linux, onedir) and dist/Aquarius.app (macOS).
# Only the project's own clean-room ROM (synth/dist/*.b64) is bundled;
# Mattel ROMs, cartridges and tapes are never included.
# [C 2026-12-15] original work.

import pathlib
import sys

ROOT = pathlib.Path(SPECPATH).parent
VERSION = "1.1.0"

datas = [
    (str(ROOT / "synth" / "dist" / "synth24.u2.b64"), "synth/dist"),
    (str(ROOT / "synth" / "dist" / "synth2.u5.b64"), "synth/dist"),
    (str(ROOT / "synth" / "dist" / "synth.u2.b64"), "synth/dist"),
    (str(ROOT / "synth" / "LICENCE"), "synth"),
    (str(ROOT / "docs" / "aquarius" / "manifest.md5"), "docs/aquarius"),
    (str(ROOT / "README.md"), "."),
]

# pygame is optional (audio); bundle it when it is installed.
hiddenimports = []
try:
    import pygame  # noqa: F401
    hiddenimports += ["pygame", "pygame.mixer"]
except ImportError:
    pass

a = Analysis(
    [str(ROOT / "packaging" / "aquarius_app.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    # the build tooling, tests and the pygame frontend are not needed
    excludes=["synth", "tests", "tools", "aquarius.frontend_pygame",
              "unittest", "pydoc"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Aquarius",
    console=False,
    # macOS: let the .app receive file-open events later on
    argv_emulation=False,
)

coll = COLLECT(exe, a.binaries, a.datas, name="Aquarius")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Aquarius.app",
        bundle_identifier="io.github.telperion2025.aquarius",
        version=VERSION,
        info_plist={
            "CFBundleName": "Aquarius",
            "CFBundleDisplayName": "Mattel Aquarius",
            "CFBundleShortVersionString": VERSION,
            "NSHighResolutionCapable": True,
        },
    )
