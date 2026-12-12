# Legal cleanup: purge bundled media from Git history

**Status: DONE [C 2026-12-12].** History rewritten with git-filter-repo
on `main` and `vibe/stage10-tier1-finish-92704f` (the PR #1 branch), so
PR #1's head ref no longer reaches the old commits. 76 -> 73 commits on
`main` (three media-only commits pruned); both branch tips' trees are
byte-identical to before the rewrite. `tools/check_media_history.sh`
passes on a fresh clone of the pushed remote. A pre-purge bundle backup
is kept outside the repository. Remaining follow-ups: steps 7-8 below
(GitHub Support cache purge; re-clone notices) and the 24-48 h re-check.
(Original status: PRESSING — release blocker.)  
**Objective:** remove every ROM, cartridge, and tape image blob from the
repository's Git history, not just from the current tree.

## Why this is pressing

The media files were removed from `HEAD` in the commit
`Remove bundled ROM media and repair documentation`, but the same blobs
still exist in every earlier commit. GitHub continues to serve them from
the repository's history, and anyone with an older clone still has them.
A new commit does not undo that distribution; only a coordinated history
rewrite plus force-push does.

This is the remaining legal blocker for calling the repository clean.

## Scope

Remove these paths from **all** commits, branches, tags, and refs:

- `resources/roms/` (BASIC/charset ROMs, MAME BIOS zip, cartridge dumps)
- `resources/tapes/` (TOSEC tape/cartridge collection)
- `resources/tech/AqHex-char-set.txt` (raw ROM hex dump, no grant)
- `resources/tech/aquarius-chipinfo.txt` (raw ROM byte tables, unclear provenance)
- `resources/tech/mattpilz-s2-rom-disassembly.html` (unlicensed page copy)

The current tree no longer contains any of these files. Do **not** re-add
media; `.gitignore` covers the usual locations.

## Procedure

**2026-11-29 [C]:** the manual procedure below is now executable.
Run `tools/purge_media_history.sh` (dry run first, then with `--push`);
it performs steps 2-7 itself on a fresh self-made clone, with a bundle
backup, the `tools/check_media_history.sh` verifier (path check plus an
md5 content check against every removed media hash in
`docs/aquarius/manifest.md5`, so renamed copies are caught too), and the
test suite as push gates. The manual commands are retained below as the
reference explanation of exactly what the script does.

1. **Coordinate.** History rewriting changes every commit hash. Tell
   everyone with a clone to stop pushing and re-clone afterwards. Merge
   or close open PRs first; PR refs are separate from branch refs.
2. **Back up.** Create a bundle or tag before rewriting:
   ```sh
   git bundle create ../Mattel_Aquarius-before-purge.bundle --all
   ```
3. **Rewrite.** From a fresh clone, with no uncommitted work:
   ```sh
   pip install git-filter-repo
   git filter-repo \
     --path resources/roms --path resources/tapes \
     --path resources/tech/AqHex-char-set.txt \
     --path resources/tech/aquarius-chipinfo.txt \
     --path resources/tech/mattpilz-s2-rom-disassembly.html \
     --invert-paths
   ```
   `git filter-repo` removes the `origin` remote after rewriting, to prevent
   accidental pushes. Re-add it before pushing:
   ```sh
   git remote add origin https://github.com/telperion2025/Mattel_Aquarius.git
   ```
   Without `git-filter-repo`, the equivalent fallback is:
   ```sh
   git filter-branch --force --index-filter \
     'git rm -r --cached --ignore-unmatch resources/roms resources/tapes resources/tech/AqHex-char-set.txt resources/tech/aquarius-chipinfo.txt resources/tech/mattpilz-s2-rom-disassembly.html' \
     --prune-empty --tag-name-filter cat -- --all
   ```
4. **Verify locally.**
   ```sh
   git log --all --oneline -- resources/roms resources/tapes \
     resources/tech/AqHex-char-set.txt resources/tech/aquarius-chipinfo.txt \
     resources/tech/mattpilz-s2-rom-disassembly.html   # must be empty
   git rev-list --objects --all | grep -E 'resources/(roms|tapes)|AqHex|chipinfo|mattpilz' || echo clean
   ```
5. **Force-push everything.**
   ```sh
   git push --force-with-lease origin main
   git push --force --tags origin
   ```
   Repeat per branch. Do not use a plain `--force` without a lease unless
   the team has explicitly frozen the repository.
6. **Purge local leftovers.**
   ```sh
   git reflog expire --expire=now --all
   git gc --prune=now --aggressive
   ```
7. **Ask GitHub Support to purge cached/unreachable objects** if the old
   blobs remain reachable through commit URLs or cached views. GitHub
   retains unreachable objects for a period; a force-push alone is not
   always sufficient.
8. **Tell collaborators to re-clone**, not pull. Old clones retain the
   blobs and will reintroduce them if pushed.

## What this does not cover

- Forks and mirrors outside this repository's control.
- Cached web pages, search indexes, or third-party archives.
- The third-party reference audit below.

## `resources/tech/` decisions

The technical references were audited and split by permission. Credits are
recorded in `resources/tech/CREDITS.md`; the file-level decisions are:

| File | Decision |
|---|---|
| `aqemu-rom-disassembly.txt` | **Retained with credit.** Kenny Millar's header permits copying/distribution with credit and contact details; the header is intact. |
| `aquarius-faq-digitpress.html` | **Retained with credit.** Copyright Fred Horvat / Sylvain De Chantal; copying allowed if the copyright and contributors sections stay intact and no fee is charged. The file is unmodified. |
| `AqHex-char-set.txt` | **Removed from HEAD; link/description only.** Raw ROM hex dump with no redistribution grant. Source: AqEmu archive. |
| `aquarius-chipinfo.txt` | **Removed from HEAD; link/description only.** Raw ROM byte tables with unclear provenance. Source: AqEmu archive. |
| `mattpilz-s2-rom-disassembly.html` | **Removed from HEAD; link/description only.** Millar's underlying disassembly is freely distributable with credit, but the page markup/scripts and annotations are Matt Pilz's work with no explicit license. |

The retained disassembly is used as a behavioural cross-check by the
disassembler test. If it is ever moved outside the repository, that test
should `skipUnless` the file exists rather than fail.
