# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""PyInstaller entry script for the packaged Aquarius app.

Kept outside the package so PyInstaller freezes `aquarius` as a normal
package (relative imports intact).  See packaging/README.md.
"""

from aquarius.app import main

if __name__ == "__main__":
    raise SystemExit(main())
