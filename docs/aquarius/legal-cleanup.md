# Legal cleanup: purge bundled media from Git history

**Status: PRESSING — release blocker.**  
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

The current tree already has no files in these directories. Do **not**
re-add media; `.gitignore` covers the usual locations.

## Procedure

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
   git filter-repo --path resources/roms --path resources/tapes --invert-paths
   ```
   Without `git-filter-repo`, the equivalent fallback is:
   ```sh
   git filter-branch --force --index-filter \
     'git rm -r --cached --ignore-unmatch resources/roms resources/tapes' \
     --prune-empty --tag-name-filter cat -- --all
   ```
4. **Verify locally.**
   ```sh
   git log --all --oneline -- resources/roms resources/tapes   # must be empty
   git rev-list --objects --all | grep -E 'resources/(roms|tapes)' || echo clean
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

## Related audit: `resources/tech/` (separate decision)

These files are not part of the purge, but their licensing/provenance
should be settled before a public release:

| File | Status |
|---|---|
| `aqemu-rom-disassembly.txt` | Kenny Millar's header explicitly permits copying/distribution with credit and contact details; keep the header intact. |
| `aquarius-faq-digitpress.html` | Copyright Fred Horvat / Sylvain De Chantal; copying allowed if the copyright and contributors sections stay intact and no fee is charged. Verify those sections remain. |
| `AqHex-char-set.txt` | A hex dump of the Aquarius ROM ("By Kenny Millar") with no redistribution grant; effectively a second copy of the ROM. Treat as high risk. |
| `aquarius-chipinfo.txt` | Appears to be a raw ROM byte dump with no header/license; provenance needs verification. Treat as high risk. |
| `mattpilz-s2-rom-disassembly.html` | A web page wrapping Millar's disassembly; the underlying text is freely distributable, but the page markup/scripts and any added annotations are Matt Pilz's work with no explicit license. Prefer linking to the live page. |

The disassembly is used as a behavioural cross-check by the disassembler
test. If a file is removed or moved outside the repo, make that test
`skipUnless` the file exists rather than failing.
