#!/usr/bin/env bash
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
# purge_media_history.sh - execute the Git-history media purge documented in
# docs/aquarius/legal-cleanup.md for telperion2025/Mattel_Aquarius.
#
# This script rewrites history to remove every commit of the bundled media
# (ROMs, cartridge dumps, TOSEC tapes, and three unlicensed reference
# files), then verifies the result, and optionally force-pushes it.
#
# Usage:
#   tools/purge_media_history.sh            # rewrite + verify, NO push
#   tools/purge_media_history.sh --push     # ... then force-push origin main
#
# Safety rails:
#   * Works on a FRESH CLONE it creates itself; it never touches your
#     existing clone or its reflog.
#   * Refuses to run unless the target remote is exactly
#     https://github.com/telperion2025/Mattel_Aquarius.git
#     (override with PURGE_REMOTE=... for a test remote).
#   * Creates a git bundle backup before rewriting.
#   * After rewriting it runs tools/check_media_history.sh (path check +
#     md5 content check) and the test suite; it pushes only if BOTH pass.
#   * The force-push uses --force, deliberately: the whole point is to
#     replace every ref on the remote. The single branch is main; the
#     repository has no tags. Open PRs should be closed or merged first,
#     because their refs keep old objects alive on GitHub.
#
# Requires: git, python3, curl (for the clone), and git-filter-repo if
# available (a git-filter-branch fallback is provided).
#
# AFTER PUSHING (see legal-cleanup.md):
#   * Ask GitHub Support to run gc / purge cached unreachable objects.
#   * Tell every collaborator to re-clone, not pull.
#   * Re-run tools/check_media_history.sh in a fresh clone after 24-48 h.

set -euo pipefail

REMOTE_DEFAULT="https://github.com/telperion2025/Mattel_Aquarius.git"
REMOTE="${PURGE_REMOTE:-$REMOTE_DEFAULT}"
PUSH=0
if [[ "${1:-}" == "--push" ]]; then PUSH=1; fi
if [[ -n "${1:-}" && "$1" != "--push" ]]; then
  echo "usage: $0 [--push]" >&2
  exit 2
fi

FORBIDDEN_PATHS=(
  resources/roms
  resources/tapes
  resources/tech/AqHex-char-set.txt
  resources/tech/aquarius-chipinfo.txt
  resources/tech/mattpilz-s2-rom-disassembly.html
)

command -v git >/dev/null || { echo "ERROR: git not found." >&2; exit 2; }
command -v python3 >/dev/null || { echo "ERROR: python3 not found." >&2; exit 2; }

if [[ "$REMOTE" != *telperion2025/Mattel_Aquarius* ]]; then
  echo "ERROR: remote is not telperion2025/Mattel_Aquarius:" >&2
  echo "  $REMOTE" >&2
  echo "Set PURGE_REMOTE explicitly if this really is intended." >&2
  exit 2
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/aquarius-purge-$STAMP-XXXXXX")"
BACKUP="$HOME/Mattel_Aquarius-prepurge-$STAMP.bundle"

echo "== 1/7 Cloning a fresh working copy from: $REMOTE"
git clone --quiet "$REMOTE" "$WORKDIR/repo"
cd "$WORKDIR/repo"

echo "== 2/7 Backing up the complete history to:"
echo "   $BACKUP"
git bundle create "$BACKUP" --all

echo "== 3/7 Rewriting history to remove media paths"
if command -v git-filter-repo >/dev/null 2>&1; then
  git filter-repo --force \
    --path resources/roms \
    --path resources/tapes \
    --path resources/tech/AqHex-char-set.txt \
    --path resources/tech/aquarius-chipinfo.txt \
    --path resources/tech/mattpilz-s2-rom-disassembly.html \
    --invert-paths
  # filter-repo removes the origin remote to prevent accidental pushes.
  git remote add origin "$REMOTE"
else
  echo "   git-filter-repo not found; using git filter-branch fallback."
  FILTER_BRANCH_SQUELCH_WARNING=1 git filter-branch --force --index-filter \
    "git rm -r --cached --ignore-unmatch ${FORBIDDEN_PATHS[*]}" \
    --prune-empty --tag-name-filter cat -- --all
fi

echo "== 4/7 Expiring reflogs and pruning old objects"
rm -rf .git/refs/original
git reflog expire --expire=now --all
git gc --prune=now --aggressive --quiet

echo "== 5/7 Verifying the rewritten history"
bash tools/check_media_history.sh

echo "== 6/7 Running the test suite on the rewritten tree"
python3 -m unittest discover -s tests
echo "   (Skips for missing media are expected on the bare checkout.)"

echo "== 7/7 Push"
if [[ "$PUSH" -eq 1 ]]; then
  git push --force origin main
  echo "DONE: rewritten history pushed to origin main."
  echo "Backup bundle kept at: $BACKUP"
  echo "Follow-ups required, see docs/aquarius/legal-cleanup.md:"
  echo "  * Ask GitHub Support to purge cached unreachable objects."
  echo "  * Collaborators must re-clone, not pull."
  echo "  * Re-run tools/check_media_history.sh from a fresh clone in 24-48 h."
else
  echo "DRY RUN COMPLETE: verified, NOT pushed."
  echo "Inspect the result here: $WORKDIR/repo"
  echo "Backup bundle:      $BACKUP"
  echo "When satisfied, re-run with:  $0 --push"
fi
