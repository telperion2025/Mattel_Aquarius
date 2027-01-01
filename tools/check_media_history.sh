#!/usr/bin/env bash
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
# check_media_history.sh - verify a Mattel_Aquarius clone contains no bundled
# media anywhere in its Git history.
#
# Two checks:
#   1. PATH CHECK: no commit in history ever touches the removed resource
#      paths (see docs/aquarius/legal-cleanup.md).
#   2. CONTENT CHECK: no blob anywhere in the history is byte-identical to
#      a removed media file, even if it was committed under a different
#      name or path. Every blob is md5-summed and compared against the
#      removed-file md5s derived from docs/aquarius/manifest.md5.
#
# Exit codes: 0 = clean, 1 = media found (printed), 2 = usage/setup error.
#
# Usage: run from inside any clone of the repository:
#   bash tools/check_media_history.sh
# No arguments needed. Requires git and python3.

set -euo pipefail

if [[ ! -d .git ]]; then
  echo "ERROR: not inside a Git clone (no .git found)." >&2
  echo "Run from the repository root." >&2
  exit 2
fi
if [[ ! -f docs/aquarius/manifest.md5 ]]; then
  echo "ERROR: docs/aquarius/manifest.md5 not found in working tree." >&2
  exit 2
fi

FORBIDDEN_PATHS=(
  resources/roms
  resources/tapes
  resources/tech/AqHex-char-set.txt
  resources/tech/aquarius-chipinfo.txt
  resources/tech/mattpilz-s2-rom-disassembly.html
)

status=0

# ---- Check 1: path check -------------------------------------------------
path_hits=$(git rev-list --all --objects -- | awk '{print $2}' | \
  grep -E '^(resources/roms|resources/tapes)/|^(resources/tech/(AqHex-char-set\.txt|aquarius-chipinfo\.txt|mattpilz-s2-rom-disassembly\.html))$' | sort -u || true)
if [[ -n "$path_hits" ]]; then
  echo "FAIL (path): removed paths still present in history:"
  echo "$path_hits"
  status=1
else
  echo "PASS (path): no removed paths in history."
fi

# ---- Check 2: content check ----------------------------------------------
# Derive the md5s of REMOVED media from the manifest. Retained reference
# files (aqemu-rom-disassembly.txt, aquarius-faq-digitpress.html) stay in
# the repository, so their md5s must be excluded or they cause false hits.
python3 - docs/aquarius/manifest.md5 <<'PYEOF' || status=1
import hashlib
import subprocess
import sys

REMOVED = (
    "resources/roms/",
    "resources/tapes/",
    "resources/tech/AqHex-char-set.txt",
    "resources/tech/aquarius-chipinfo.txt",
    "resources/tech/mattpilz-s2-rom-disassembly.html",
)

target_md5s = set()
for line in open(sys.argv[1]):
    line = line.strip()
    if not line or line.startswith("#"):
        continue
    parts = line.split()
    if len(parts) != 2:
        continue
    md5, path = parts
    if path.startswith(REMOVED):
        target_md5s.add(md5)

if not target_md5s:
    print("ERROR: derived an empty removed-media md5 set from the manifest;")
    print("refusing to pass. Check the manifest and REMOVED paths.")
    sys.exit(2)

hits = []
# Walk every object reachable from any ref plus all packed/unpacked loose
# objects; hash blobs and compare.
listing = subprocess.run(
    ["git", "cat-file", "--batch-all-objects", "--batch-check=%(objectname) %(objecttype)"],
    capture_output=True, text=True, check=True,
).stdout
blobs = [l.split()[0] for l in listing.splitlines()
         if l.split()[1] == "blob"]
for sha in blobs:
    data = subprocess.run(
        ["git", "cat-file", "blob", sha], capture_output=True, check=True,
    ).stdout
    if hashlib.md5(data).hexdigest() in target_md5s:
        hits.append(sha)

if hits:
    print(f"FAIL (content): {len(hits)} blob(s) in history match removed media md5s:")
    for sha in hits:
        print(f"  {sha}")
    sys.exit(1)
print(f"PASS (content): no blob in history matches any of the "
      f"{len(target_md5s)} removed-media md5s ({len(blobs)} blobs hashed).")
PYEOF

if [[ "$status" -ne 0 ]]; then
  echo "RESULT: history still contains removed media."
  exit 1
fi
echo "RESULT: history is clean."
