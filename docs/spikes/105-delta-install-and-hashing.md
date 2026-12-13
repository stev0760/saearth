# Spike 105: install only what changed, faster hashing, moved libraries, and the gate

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
- **The manifest still hashes every output file**, now with `hashlib.file_digest`:
  reading in 8 MB chunks cost a new 8 MB buffer per file, and hashing the 3,224 output
  files took 6.1 s against 0.6 s now (measured, 8 threads, files in the disk cache). A
  first version skipped files the build could show it had not written (a write watch,
  hints with modification times); it saved well under a second on top of this, had a
  known hole (a native writer that puts an old modification time back) and was taken
  out again. The manifest's form and `output_sha256` are unchanged.
- **Stored work keeps its paths relative.** The stored world state held two absolute
  paths into the output folder of the library it was built in (`models`, `maps`;
  found by searching the stored state of Lock Haven). The stage store now pickles every
  absolute path inside the output folder or one of its roots (library, cache, catalog,
  game folder) as a tag and a relative path, and binds it to the folders of the build
  that loads it. Stores of the old form are not used (one full build).
- **The gate.** `compare_builds` (CLI `saearth compare`) compares two built folders or
  manifests file by file. `tools/spikes/incremental_gate.py` runs full build A, an
  edit, plain build B and full build C in a private library and says whether B equals
  C.
- **check_build** says what changed since the last build in words, gives the reasons
  for a full build as plain sentences, and whether saved games carry over.

## Measured on Lock Haven

| Run | Before (main, frozen copy) | After (this branch, final) |
|---|---:|---:|
| Full build | 533 s, `07b9ccb7...` | 481 s, `07b9ccb7...` (same hash) |
| No-change rebuild, wall | 42.6 s, 47.2 s | 34.3 s, 35.2 s |
| of which shops + script + places + findings | 27.8 s | 25.6 s, 25.5 s |
| the rest (start, store restore, finishing) | 14.8 s | 8.7 s, 9.7 s |

Other agents were building on the same machine throughout, so whole-build times move
by tens of seconds and stage times by several seconds between runs; the full-build
difference is not attributed to anything. The stage sums are from each run's own
timings. What was isolated: hashing the output went from 6.1 s to 0.6 s.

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

The gate (`tools/spikes/incremental_gate.py --skip-a`, after the full build above, the
map's recipe and edit log first put back to the unedited ones): a mission title edit,
plain build B (34.4 s, a scripts rebuild, its manifest equal to a fresh hash of its
folder), then full build C (481.0 s). **B equals C file by file** (output
`288a36b0...`, the same as the same edit gave in an earlier run). The first version of
this branch passed the same gate with a second title edit (B 53.5 s, C 620.8 s).

A moved library on real data: the library copy was copied again (`cp -r`) after the
full build, and a plain build in the new copy took the stored world (a scripts
rebuild, 35 s, same output hash) and wrote nothing in the copy it came from (no file there newer than the
start of that build, no `out.partial`).

Saves: the mission title edit gave a new save build id (`saves_carry_over: false`), as
check_build said before the build ("carry_over": "no"). A weather mix change, a new
pin and a reviewed finding each kept the save build id (`saves_carry_over: true`, each
rebuild 38 to 40 s), as check_build said before each ("yes"); this is what the list of
save-neutral inputs in `rebuildplan.SAVE_NEUTRAL` rests on (measured with the first
version of this branch; the save logic did not change since).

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

## Found on the way, and fixed

A library copied with `cp -r` resumed a build from the stored world of the original
and wrote the tail's files into the **original** library's `out.partial` (13 files;
the folder was removed again; no build was running in that library, its last run
record says it finished an hour before). The cause was the two absolute paths in the
stored state, above. Fixed in the stage store (format 2); tested by a unit test that
builds in one library, copies it and resumes in the copy with every write watched
(the test fails without the fix), and on Lock Haven as above. Paths kept as plain
strings in the state would not be rebound; the search of the stored Lock Haven state
found none.
