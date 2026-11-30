# 0011: The app downloads ModLoader and an ASI loader, with consent

Date: 2026-11-26. Status: accepted for the principle by the owner on 2026-11-26 ("the
proposed user convenience options should be used"). The pinned versions and the
choice of loader below are the implementer's; the loader choice still needs the
in-game check listed at the end.

## Decision

In Setup, when the work copy has no ModLoader or no ASI loader, the app offers to
download it. The user first sees exactly what: the file name and size, the version
and author, the project's own release page, the licence, what goes into the work copy,
and the SHA-256 the file must have. Only after "Yes, download and install" does the
engine download, check and install it. The manual path (the user downloads the zip
and picks it) stays as "Or install a file you downloaded yourself" and works offline.

How (`saearth.setup.addons`, engine function `download_addon`):

- One exact release per add-on, pinned in a small table in the engine package
  (`ADDONS` in `engine/src/saearth/setup/addons.py`): URL, version, size in bytes and
  SHA-256. Nothing is looked up at run time: no "latest", no GitHub API, no token. A
  newer upstream release is adopted by a reviewed change to that table.
- A file whose size or SHA-256 differs is deleted and refused with a plain message
  (what happened, that nothing was installed, where to get the file by hand). A
  download that grows past the pinned size is stopped while it arrives.
- The file is kept in the library cache (`<library>/cache/addons/<id>/<sha256>/`) and
  hashed again before every use, so a second work copy or a retry downloads nothing.
- One replaceable network function (`addons.http_download`), User-Agent
  `saearth-engine` (since 0.7.7 the engine's common `SAndboxEarth/<version>` one),
  nothing else about the user. Tests use hand-made zips with their
  own pins; the test of the real pins runs only with `SAEARTH_NETWORK_TESTS` set.
- Installing reads only the expected members (ModLoader: `modloader.asi` and the
  `modloader/` folder; Ultimate ASI Loader: `dinput8.dll`) and writes them into the
  work copy only (a folder with the work-copy marker, not inside or around the game
  folder). Every member name must be a plain relative path (no absolute paths, drive
  letters, `..`, `:` streams, device names, trailing dots or spaces, control
  characters); symlink entries are skipped; an archive that unpacks to more than
  256 MB, or one member over 64 MB, is refused. The same rules now also apply to a
  zip the user picks by hand.
- The download can be stopped (the RPC `cancel` notification; the unfinished file is
  removed).
- MCP does not get `download_addon`: an agent cannot give the user's consent to
  download and run third-party programs. The CLI has it (`saearth setup download
  modloader|asi_loader`), since there the user types the command themselves.

## Pinned releases (checked 2026-11-26)

| Add-on | Version | File | Bytes | SHA-256 | Licence |
|---|---|---|---|---|---|
| ModLoader (Denilson das Mercês Amorim, LINK/2012) | v0.3.10 (2026-08-08) | https://github.com/thelink2012/modloader/releases/download/v0.3.10/modloader.zip | 2,691,555 | `3bb0e3d656a55d8c0a7ce98876033e2b9b672e8b7b5596f8044ccaa8f38dc403` | MIT (repo `LICENSE`); the zip also carries the Boost, cereal, tinympl and utf8-cpp licences of its bundled code in `modloader/.data/licenses/` |
| Ultimate ASI Loader (ThirteenAG), 32-bit, no PDB | v9.7.4 (2026-08-16) | https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases/download/v9.7.4/Ultimate-ASI-Loader-NoPDB.zip | 928,310 | `14b3a1ad018899571ac9aa01482977f3c6d49e6cba99f552d01c5acacd1315e1` | MIT (repo `license`) |

Both hashes were computed here from the downloaded files and match the digests GitHub
publishes for the release assets. The ModLoader file is byte-identical to the
`local/tools/downloads/modloader-v0.3.10.zip` the dev machine has used since
2026-11-23. The Ultimate ASI Loader zip holds one file, `dinput8.dll` (2,407,648
bytes, SHA-256 `ec2f4824eca58dd40f425756a4a7cec77b8e381f21d11d7c846ec4b339b617ab`).

Why v9.7.4 and not v10: v10.0.0 came out on 2026-10-21 and had five more releases in
five weeks, the newest three days old (v10.0.5, 2026-11-23). v9.7.4 is the last of the
v9 line, three months old, with no follow-up fix. A move to v10 should wait until its
releases settle, and go with an in-game check.

## Which ASI loader, and why

Recommended: **Ultimate ASI Loader** (as `dinput8.dll`).

- Licence: plainly MIT, on the project's own GitHub releases, with published asset
  digests.
- It adds one file and replaces no game file. The 32-bit no-PDB zip holds only that
  file.
- Maintained; Silent's own mod page points to it for the newer game executables.

Considered: **Silent's ASI Loader**.

- It replaces the game's `vorbisFile.dll`, and both release zips also carry the
  game's original `vorbisFile.dll` renamed to `vorbisHooked.dll`. That is a Rockstar
  file (SHA-256 `a0892347...`, identical to the one in this install). The app would be
  fetching a redistributed game file from a third party.
- Licence unclear for an automatic download. The author's own 1.3 package (from
  silent.rockstarvision.com, linked from his mod page) says in its ReadMe that it is
  under "Silent's License": source for learning only. The GitHub repository
  GTAmodding/ASI-Loader carries an MIT licence "Copyright (c) 2013-2025 Silent". But
  its release binaries are rebuilds (1.3: 98,304 bytes, not the author's 53,760),
  plus two patched versions by fastman92, and the repository says "for education
  purposes only".

The premise "Silent's loader is in use on the dev machine and works" needs a
correction. The install on the dev machine has a `vorbisFile.dll` of 18,944 bytes
(SHA-256 `a31cbc43...`, dated 2005) next to the original `vorbisHooked.dll`. It
matches none of the Silent releases above (53,760, 98,304 or 135,680 bytes). So it is
a vorbisFile-style loader of unknown origin. Setup now describes it by its files ("an
ASI loader: vorbisFile.dll with vorbisHooked.dll, the kind Silent's ASI Loader is")
instead of naming it Silent's.

Setup still recognises and accepts any loader that is already in the game folder (and
so in the work copy), and still installs Silent's loader from a zip the user picks.

## Not verified

- In game: Ultimate ASI Loader v9.7.4 as `dinput8.dll` on the 1.0 US exe, loading
  ModLoader v0.3.10 and `saearth.asi`. The game was not launched for this decision.
  This is the check to make before the recommendation is final. Test it on a work copy
  without the vorbisFile-style loader, so only one loader runs.
- What happens when both kinds of loader are present (a user who has Silent's and
  also installs Ultimate ASI Loader). The app does not offer the download then, but a
  user could add one by hand.
