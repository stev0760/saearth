# Spike 105: install only what changed, hash only what changed, and the gate

Date: 2026-12-13. Test place: Lock Haven (docs/test-places.md). Engine: this branch on
top of `main` at 1d790ba. Step 1 of "Rebuilding only what an edit touches"
(docs/PLAN.md), the parts outside the build pipeline.

**Nothing here was run in game.** The game was never started. Builds ran in a private
copy of a library (`local/rust/lib-delta`), installs into throwaway folders
(`local/rust/delta-workcopy`, `delta-workcopy-full`) that hold only the work-copy marker
and an empty `modloader/` folder: no game files. The installs were timed by calling
`profiles.install` directly, since `install_map` asks for a finished setup (ASI loader,
ModLoader, base archive, plugin) that such a folder does not have.

## What changed

- **Install copies only what changed.** The installed copy keeps its own manifest
  (`saearth-maps/<id>/files.json`: every file with its size and SHA-256, and one hash
  over the list). A new install compares it with the build's manifest, removes the
  files that are gone, copies new and changed files (each to a temporary name, then
  renamed over the old one) and leaves the rest. `installed.json` is removed first and
  written last, so an install that stops halfway leaves the map not installed and the
  next install copies everything. A full copy is made when the record is missing or
  unreadable, or the installed folder does not match it: a file missing or extra,
  another size, or another hash among the files up to 64 KB and a fixed one-in-16
  sample of the larger ones that would be kept. Activating, deactivating and the
  plugin-version refusal are as before.
- **The manifest hashes only what may have changed.** A build that takes the world
  from the stage store reuses the last build's hash of a file that is still its stored
  copy: copied back from the store, not opened for writing by any Python code of this
  build (an audit hook on every thread), and with the size and modification time of
  both the copy and the hint. The hints (`build/hash-hints.json`) sit beside the
  manifest, never in the output, and keep only files that were their stored copy when
  hashed. The manifest's form and `output_sha256` are unchanged. Files are now hashed
  with `hashlib.file_digest`: reading in 8 MB chunks cost a new 8 MB buffer per file,
  and hashing the 3,224 output files took 6.1 s against 0.6 s now (measured, 8 threads,
  files in the disk cache).
- **The gate.** `compare_builds` (CLI `saearth compare`) compares two built folders or
  manifests file by file. `tools/spikes/incremental_gate.py` runs full build A, an
  edit, plain build B and full build C in a private library and says whether B equals
  C.
- **check_build** says what changed since the last build in words, gives the reasons
  for a full build as plain sentences, and whether saved games carry over.

## Measured on Lock Haven

| Run | Before (main, frozen copy) | After (this branch) |
|---|---:|---:|
| Full build | 533 s, `07b9ccb7...` | 577 s, `07b9ccb7...` (same hash) |
| No-change rebuild, wall | 42.6 s, 47.2 s | 44.2 s, 45.5 s |
| of which shops + script + places + findings | 27.8 s | 32.4 s, 35.7 s |
| the rest (start, store restore, finishing) | 14.8 s | 11.8 s, 9.8 s |
| Files hashed by the manifest | 3,224 | 372 |
| Rebuild after a mission title edit | | 47.1 s, 372 hashed |

Other agents were building on the same machine throughout, so stage times move by
several seconds between runs; the stage sums above are from each run's own timings.
The saving is in the finishing step, about 3 to 5 s.

Installs (`profiles.install`, same disk as the library):

| Install | Files copied | Bytes | Seconds |
|---|---:|---:|---:|
| First install, empty copy (full) | 3,224 | 918 MB | 2.7 |
| Same build again (delta) | 0 | 0 | 1.6 to 2.2 |
| After the mission title edit (delta) | 2 | 6.8 KB | 2.0 |
| Same edited build into a new copy (full) | 3,224 | 918 MB | 20.4 |

The two full copies differ by a factor of seven with the same data: the first ran with
the build's files hot in the disk cache and the disk otherwise idle. The delta's two
seconds are spent listing and checking the installed files (about 1,800 small files
are hashed, 36 MB, plus 83 sampled large ones, 53 MB). After the delta install the
work copy equals the fresh full install file for file and byte for byte (3,230 files,
the records included).

The gate (`tools/spikes/incremental_gate.py --skip-a`, after the full build above): a
second mission title edit, plain build B (53.5 s, a scripts rebuild, 372 files hashed,
its manifest equal to a full hash of its folder), then full build C (620.8 s). **B
equals C file by file** (output `6a60bd58...`).

Saves: the mission title edit gave a new save build id (`saves_carry_over: false`), as
check_build said before the build ("carry_over": "no"). A weather mix change, a new
pin and a reviewed finding each kept the save build id (`saves_carry_over: true`, each
rebuild 38 to 40 s), as check_build said before each ("yes"); this is what the list of
save-neutral inputs in `runner.SAVE_NEUTRAL` rests on.

## ModLoader and caching between game runs (read, not tested)

- The game itself reads the loose files at start; nothing of ours caches them. The
  runtime plugin keeps no file cache (`plugin/src`: no cache code, only instruction
  cache flushes).
- The base archive (`modloader/saearth-base/gta3.img`) is the user's own `gta3.img`
  without the stock exterior; it holds nothing of a map and is not touched by an
  install (`setup/baseimg.py`).
- ModLoader 0.3.10's `std.data` plugin caches **merged** data files (its changelog,
  0.2.2: "caching for mergeable data files so it does not need to merge every time the
  game loads"; `std.data.md`: "performs caching of the data files and readmes in the
  modloader directory"). The plugin's strings name a cache directory and "Incompatible
  cache version, a new cache will be generated", but not how it decides a cache is
  stale. No cache folder exists under `modloader/.data/` of either played work copy,
  and their `modloader.log` has no cache lines. Merging happens only when two mods
  give the same mergeable file; our map is the only mod with data files (the base
  archive brings only `gta3.img`), which may be why no cache was ever written. Not
  settled by reading.
- `AutoRefresh = true` in `modloader/.data/config.ini` is about changes while the game
  runs; an install refuses while the game runs.
- A delta install gives each changed file a new modification time (`copyfile`), as a
  full install does for every file, so a cache keyed on size or time sees the change.

**In-game check still needed:** install a build by delta after an edit that changes an
IPL or IDE file (a building removed, say), start the game once (muted, the unattended
runner), and look that the change is there and that `modloader.log` shows the changed
files being read and no stale cache.

## Found on the way (not fixed here)

The stored world state holds absolute paths of the build folder it was made in. A
library copied with `cp -r` resumed a build from the stored world of the original and
wrote the tail's files into the **original** library's `out.partial` (13 files; the
folder was removed again). The stage key does not cover it, so the plan said "scripts".
A full build in the copy fixes it for that copy. The gate script does a full build A
first for this reason. A fix belongs in the pipeline's state (paths relative to the out
folder) or the store's key.
