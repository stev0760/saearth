# Spike 109: what an edit really changes after the cuts, and the tile store

Date: 2026-12-14. Test places: Lock Haven and Cochem (docs/test-places.md). Engine: this
branch on top of `main` at 0bd4180 (generator 36). Step 2 of "Rebuilding only what an
edit touches" (docs/PLAN.md), with the measurements that decide step 3.

**Nothing here was run in game.** The game was never started and no work copy was
touched. Every build ran in a private copy of a library (`local/rust/lib-tilestore`,
copied from `local/rust/library`), one build at a time, while other agents were building
on the same machine: seconds move by tens of seconds between runs.

## 1. What the stages after each cut do after an edit (measured)

A measuring driver (untracked, `local/rust/tilestore/measure.py`) ran the build in
process with a hook at every stage change: the seconds of each stage (the hook's own
time taken out), the files the stage wrote into the output folder, and a digest by
content (`statedigest`) of every name the stage bound or rebound, of the names written
in place (`real`, `heights`, `structures`, `scape`, `biz_plan`), and, at the tiles stage,
of each field of the tiles' context and of each tile's inputs. Each edit was compared
with the build before it, which differed by that edit alone (`main`'s code, before the
tile store). Lock Haven:

Each cell: seconds of the stage; then what changed against the build before (names the
stage bound, by content; output files it wrote that differ, of those it wrote).

| Stage | Prop removed (from the streets cut) | Kit item removed (from the streets cut) | One building's height put back (from the terrain cut; see below) |
|---|---|---|---|
| buildings | not run | not run | 43.4 s; 16 of 122 names (`building_meshes`, `building_set`, `built`, `typing`, `street_prepared`, ...) |
| streetscape | not run | not run | 21.4 s; not captured (the segment ends before the next stage) |
| props | 9.9 s; `prop_plan` and its note | 10.2 s; nothing | 7.6 s; nothing |
| zones | 6.4 s; nothing | 6.2 s; nothing | 6.2 s; nothing |
| kit | 11.6 s; `kit_space` only (`kit_plan` the same) | 11.7 s; `kit_plan`, `kit_space` | 11.7 s; nothing |
| ground | 4.6 s; nothing | 5.3 s; nothing | 4.5 s; nothing |
| forest | 9.1 s; nothing | 10.6 s; nothing | 8.9 s; nothing |
| tiles | 14.7 s; 0 of 2,448 files | 17.2 s; 0 of 2,448 files; 0 of 576 tiles' inputs | 15.1 s; 2 of 2,448 files (`sae_t323`, `LODsae323`); 1 of 576 tiles' inputs, and the building meshes' shell |
| ring | 5.5 s; 0 of 44 files | 5.2 s; 0 of 44 | 5.0 s; 0 of 44 |
| models | 3.1 s; 1 of 260 files (`props.json`) | 3.2 s; 1 of 260 (`kit.json`) | 2.8 s; 0 of 260 |
| files | 19.3 s; 7 of 37 (`props00` to `props06.ipl`: the chunks after the prop move up) | 16.3 s; `kit00.ipl` | 15.2 s; `terrain.col` |
| paths (with the world cut's save and load) | 9.5 s; 0 of 64 | 5.6 s; 0 of 64 | 9.4 s; 0 of 64 |
| shops, script, places, findings | 13.2 s; `saearth-map.ini` | 11.6 s; `saearth-map.ini` | 12.5 s; nothing |
| **output files that differ** | **9 of 3,224** | **3 of 3,224** | **3 of 3,224** |
| wall (hook time taken out) | about 114 s | about 111 s | about 158 s |

The height column is the build that put the height back, compared with the build that had it set (the same difference in the other direction); its seconds and the `files` parts below are that build's.

Stored work in those builds: reading the streets cut back 1.8 s, the terrain cut 0.4 s;
storing the streets cut 3.7 s, the world cut (state and an output copy) 2.7 to 3.8 s,
reading it back 0.8 to 4.7 s. The `files` stage in parts (the height row; the others
alike): the edge audit 5.6 s, `terrain.col` written 3.5 s, the traps 1.5 s, the
collision meshes for both 1.1 s, the field-fence copies 1.5 s, the kit note 1.2 s; the
traffic paths themselves take 0.8 s, the rest of "paths" is the world cut.

What this says:

- Below the cut, almost nothing changes. A prop or kit item removed changes its own
  stage's plan, the placement files it lands in and the build's settings file; a
  height changes one tile's two models and the one collision file. Zones, ground,
  forest, tiles, ring, the stand-in models and the traffic paths gave the same output
  for all three edits; the tiles' inputs were the same for 576 of 576 tiles (kit) and
  575 of 576 (height).
- Of the roughly 95 s the placement stages take after a prop or kit edit, about 50 s
  (zones, ground, forest, tiles, ring, the collision half of `files`) is work whose
  output does not change. Of it, the tiles stage is the one part that can be skipped
  without new boundaries: its inputs already cross a process boundary as two objects.
- Early cutoff by *inputs* would not skip the others: the props plan feeds zones, kit,
  forest and paths, and after a height edit `typing`, `built` and `building_set` change
  and feed props, zones, kit, ground and forest, though none of their outputs moved.
  Skipping them needs their outputs compared (run, digest, compare) or their inputs cut
  down to what they read: step 3's typed boundaries.
- Nothing in the `files` stage alone is over 8 s; the edge audit (5.6 s) and the traps
  (1.5 s) read the collision of every tile and are the next candidate for a cutoff once
  the tile keys say which tiles changed.
- The night survey's 83 far-model files sent after removing props was not seen here:
  the ring's 44 files were the same after each of these edits (not looked into further).

## 2. The tile store

`saearth.build.tilestore`, used by `tilework.run_tiles` and the tiles stage. A tile is
made by `make_tile` from the map's `TileContext` and the tile's own `TileInputs`, and
from nothing else: those two objects are all that crosses into a worker process (the
context through a file, the inputs with the task), so whatever else a tile might read
would be missing in the workers. That makes the key complete by construction rather
than by a trace of which array cells a tile reads:

- **shared part** (once per build): the store's format, the generator and engine
  versions, Python, the libraries (`stages.library_versions`, which holds the compiled
  module's digest, `stages._native_digest`), the code digest (every engine source file
  and the repository's `data` folder, as the stored cuts use it), and the strict digest
  of every context field but the output folder: the options, the whole height grid,
  the colours, the stand-in heights and colours, the datum, the ground texturing
  without its images (look grid, tints, shade), the layers' shells, the forest kit, the
  surface grid and plant budget, the facade looks, the atlas plan, the night rules,
  which tiles get a stand-in;
- **the tile's part**: the strict digest of its `TileInputs` (its entries of the road,
  airfield, car park, rail bed, structure, street and building meshes, its business
  fronts and name boards, its trees and its crowns).

`statedigest.strict_digest` is the reuse audit's digest with three changes for a key:
each element is framed by its length (the audit digest let `["ab", "c"]` and
`["a", "bc"]` run together), texts count exactly (the audit's digest counts any
duration as the same), dicts count in their order, and a function counts with its
defaults and the values its closure took. Sets still count in any order: their order
is the process's string hash, which no output may depend on.

What was traced by reading, and what was changed so the key does not change needlessly:
the tiles read from the building meshes' shell only `look_names` (`textured` and
`facades.building_part`); its doors, colours, counts and notes change with any
building edit. The shell now keeps only `look_names` besides the per-tile fields
(`tilework.SHELL_KEEPS`); the output hash did not change. Without this the height edit
made all 576 tiles again. The other shells and the ground arrays are kept whole: none
of them changed with the edits measured (section 1).

What is stored, per tile, under `stages/tiles/<2 hex>/<key>.tile` (one pickle written
under a name of its own and renamed): the model files the tile wrote, named from its
records (each part with its split suffix and its stand-in), and its `TileResult` (the
collision models, records, notes, counts) with the flat-ground pass's seconds set to 0
(a duration for the log only). A build computes every key in the parent (under a
second for 576), copies the stored tiles into the output folder on 8 threads while the
missing ones are made (in this process when there are at most 8, else in the pool), and
folds every result in tile order as before. Every tile made is stored. After the stage
the store keeps the entries of this build and of the build before it (one step back:
undoing an edit finds its tiles) and removes the rest; its index keeps each context
field's digest, and the build log says how many tiles came from the store and, when
the shared part changed, which fields changed.

The store lives in the map's stored work, so `--full` (which clears the stored work)
makes every tile again, and the reuse audit's fresh run, which builds through a store of
its own, makes every tile too.

**The audit.** With `SAEARTH_REUSE_AUDIT=1` every tile that would be taken from the store
is made again in a folder of its own (in the pool) and compared with the stored entry:
the file names and bytes, the file names its records give, and the strict digest of its
result without the seconds; any difference fails the build (`TileAuditError`, naming
the tile). It runs on every build that reuses tiles, also one that starts from no cut
(a road edit), which the cut audit does not cover. Unit tests check that a stored entry
whose files no longer match what its inputs make fails the audit (one process and the
pool) and is taken as it is without the audit.

Why a whole-array key and not each tile's slice of the arrays with a margin: the
tiles read the height, colour, stand-in, look, tint, shade and surface grids at their
own nodes, at the skirts' edge nodes, and, through the road verges
(`texturing.road_mesh` -> `draped_look`) and the crowns (`groundcover.lod_canopy`), at
points of their own geometry that can lie past the tile's square; the margin would have
to come from each tile's geometry. None of the edits measured changed any of these
arrays. The edits that do (a service spot, a forecourt or a stand-in pad graded into the
ground, a building removed by a river) make every tile again with this key: correct,
and as slow as today. Slicing them is left, with the readers above to trace (section 6).

**Found on the way: a timed note in the context.** The first gate chain's kit edit
made all 576 tiles again (B still equalled C). The store's per-field digests, kept for
this, showed over three full builds in one process that only `tex` differed: the ground
texturing's note ends with the seconds it took ("...; 3.4 s"), and a cold first build
in a process takes longer than the next ones. The gate runs A, B and C in one process
and each gate is a new one, so the kit edit's B (cold) met C's tiles (warm). Before the
fix the prop edit's B had found all its tiles, presumably because the rounded seconds
happened to match (inferred, not measured). No tile reads the note; the tiles' texturing now leaves it out with its
images (`tilework.without_textures`), and the output hash did not change. The other
timed notes of the stages (the building classes, the facades, the forest) are not in the
context. The strict digest is what showed it: the reuse audit's digest counts any
duration as the same and would have keyed it as equal.

## 3. Gate

`tools/spikes/incremental_gate.py --skip-a` for each edit, chained (each gate's full
build C is the next one's A), from the final code of this branch (e698239). The gate
now records B's stage times and the build log's tile-store line. Edits: a street prop
removed (`edit remove-prop`), a kit item removed (`edit remove-kit`), one building's
height (`edit building --height-m 14`), a name board's text (`signs edit --text`), a
road's lanes (`edit road --lanes-forward 2`), and a second building's height together
with a second kit item.

**Before and after, Lock Haven.** Two chains run back to back with the same steps (a
full build, then a plain build after each of the three edits, in this order, each in a
new process), first with `main`'s code (a frozen copy of 0bd4180), then with this
branch. One run each; other agents were building beside them, so the walls move by
about 10 s on their own:

| Edit | Before: wall s (tiles stage s) | After: wall s (tiles stage s) | Gate B of section 3 (after) |
|---|---:|---:|---:|
| prop removed | 111.2 (17.1) | 112.4 (10.7) | 102.9 |
| kit item removed | 112.0 (18.0) | 101.9 (5.3) | 103.6 |
| building height | 165.9 (15.6) | 157.5 (5.9) | 151.2 (height + kit; Cochem 150.6) |
| full build | 256.6 (16.5) | 221.5 (18.3) | 207.7 to 235.5 |

What is measured for sure is the tiles stage: about 16 to 18 s made, 5 to 6 s taken from
the store (once 10.7 s, the first rebuild after the full build that wrote the store).
That is 10 to 12 s off an edit rebuild of 100 to 165 s; the walls agree within their
noise. Storing every tile costs a full build about 1 to 2 s (tiles stage 17.8 to 19.2 s
in the gates' full builds against 14.7 to 17.2 s before).

**(a) Full builds** (each chain's first A): Lock Haven `3e88131e...caa1b3`, Cochem
`5b24a16d...9ad8bc5`, the references. Lock Haven also gave it in two earlier full builds
of this branch (before the timed-note fix, and with the measuring hooks).

**(b) Plain build B against full build C** (seconds; one build at a time, other agents
building beside):

| Map | Edit | Plan (estimate s) | B carried on as | B s | tiles stage in B, s | Tiles | C s | B = C |
|---|---|---|---|---:|---:|---|---:|---|
| Lock Haven | prop removed | placements (124) | placements | 102.9 | 5.8 | 576 from the store | 226.5 | yes |
| Lock Haven | kit item removed | placements (115) | placements | 103.6 | 5.9 | 576 from the store | 219.9 | yes |
| Lock Haven | building height, **audit on** | buildings (173) | buildings | 412.5 | 24.9 | 575 from the store, 1 made; 575 made again and compared | 235.5 | yes |
| Lock Haven | name board text | buildings (182) | buildings | 160.6 | 6.3 | 576 from the store | 230.7 | yes |
| Lock Haven | road lanes | full (228) | full | 233.8 | 23.4 | 576 made (road meshes and ground looks changed) | 225.1 | yes |
| Lock Haven | height + kit item | buildings (177) | buildings | 151.2 | 6.5 | 575 from the store, 1 made | 207.7 | yes |
| Cochem | prop removed | placements (104) | placements | 96.3 | 4.1 | 576 from the store | 208.5 | yes |
| Cochem | kit item removed | placements (104) | placements | 92.0 | 4.3 | 576 from the store | 210.0 | yes |
| Cochem | building height | buildings (161) | buildings | 150.6 | 5.2 | 575 from the store, 1 made | 210.7 | yes |
| Cochem | name board text | buildings (161) | buildings | 152.7 | 4.2 | 576 from the store | 211.4 | yes |
| Cochem | road lanes | full (206) | full | 215.2 | 15.4 | 576 made | 217.0 | yes |
| Cochem | height + kit item, **audit on** | buildings (162) | buildings | 371.8 | 20.1 | 575 from the store, 1 made; 575 made again and compared | 211.1 | yes |

Every B's manifest also equalled a fresh hash of its folder. The two audited builds
passed both audits: every reused tile made again equalled its stored entry, and the cut
audit's fresh run of every stage gave the same state and output. The name board's
text changes no tile model (its letters are in the tile's own sign texture, written by
the models stage), so all 576 came from the store. Outputs that can be checked against
`main`: the prop and height edits gave the same hashes as `main`'s builds of the same
edits in section 1 (`ad414094...`, `ca13a1b8...`).

**(c)** `python tools/dev.py check` passes (lint, types, 2,632 tests passed, 16 skipped).

## 4. Disk

Measured on the stored work the last full builds left (MB):

| Map | terrain cut | streets cut | world cut (state and output copy) | tiles | build output |
|---|---:|---:|---:|---:|---:|
| Lock Haven | 366 | 665 | 1,640 | 943 (986 MB by the build's count) | 883 |
| Cochem | 324 | 552 | 1,013 | 551 (576) | 502 |

The tile store holds about what the tiles write (the models folder is most of the output)
plus their collision and records. It keeps the last two builds' entries, so after an
edit that changes every tile (a road) it holds two sets until the next build (1,972 MB on
Lock Haven, 1,151 MB on Cochem). Stored work and output together: about 4.5 GB for Lock
Haven, 3 GB for Cochem. The tile files duplicate the world cut's output copy; a store of
content shared by both (the design's object store) would save that much.

## 5. What stays slow, and what a 30-second edit would take

From the stage times of the plain builds with the store (section 3) and the parts of
section 1 (measured; the sums are arithmetic on them):

- **After a prop or kit edit (about 100 s):** props 10, zones 6, kit 12, ground 5,
  forest 10, tiles 5 to 7 (copying 576 stored tiles, about 900 MB), ring 5 to 6,
  models 3, files 16 (edge audit 6, `terrain.col` 3.5, traps 1.5, collision meshes 1 to
  2, fence copies and kit note 2.5), the world cut stored and read back about 5 to 8,
  the tail (shops, script, places, findings) 12, reading the streets cut 2, finishing
  and the manifest a few seconds.
- **After a height or name-board edit:** the same plus buildings 41 to 46, streetscape
  13 to 21 and the streets cut stored and read back (about 6).

What a 30-second prop or building edit would take (inference from these numbers, not
tried):

1. The placement stages whose output did not change (zones, ground, forest, ring, the
   collision half of `files`: about 35 s) skipped by comparing what they read: their
   inputs cut down to what each reads (step 3's typed boundaries); by inputs alone they
   would still run, since the props plan, `typing` and `built` change.
2. Props and kit per region (about 20 s now): their plans are each one pass over the
   map where an earlier placement blocks a later one; per region with a halo is a
   change of output and a generator bump (decision 0018; step 5 of the design).
3. The buildings and streetscape per building (about 55 to 65 s now): the same kind of
   change (step 4), the owner's decision.
4. The tail's 12 s (the script stage's 8 s is most of it) and the stored cuts' 10 to 15 s
   of pickling and copying: a tail made again only where its inputs changed, and the
   world cut's state kept in memory by a long-running engine (the app) instead of
   written and read back.

Without 2 and 3 (output changes), a prop edit bottoms out at about 45 to 50 s (props,
kit, tail, cuts) and a building edit at about 110 s.

## 6. Not done, not verified

- **The per-tile key takes the whole map's arrays** (heights, colours, ground looks,
  surface grid), not each tile's slice with a margin (section 2). Complete, but an edit
  that changes the heights anywhere (a service spot, forecourt or stand-in pad graded
  into the ground, a building removed by a river) makes every tile again. Slicing needs
  the reach of `gl.tile_skirts`, `gl.ground_tile`, `draped_look` (road verges past the
  tile edge), `groundcover.lod_canopy` and `col_materials` traced, a margin from each
  tile's own geometry, and a check that poisons every array outside the slices in one
  build and compares the output hash. Not done.
- **The other shells** (road, structure, street, car park, rail bed meshes) are keyed
  whole. None changed with the edits measured; a kit edit that changes the wires or
  fences of `structures` would change its shell and make every tile again.
- **Hidden inputs, checked empirically on one build**: a full build in one process
  (`SAEARTH_BUILD_WORKERS=1`, every tile made in the build thread under the open-files
  hook) opened no file in the tiles stage but its own model files, read back to store
  them; by reading, nothing on the tile path keeps a module-level cache. A tile that
  read an environment variable or a file through a C library would not be seen.
- **Not tried**: a service-spot or look edit (expected to make every tile or every
  tile with buildings again), a building removed, Linux, the packaged engine (its code
  digest is the executable's hash; the store follows it), a build stopped while tiles
  are being stored (each entry is written under its own name and renamed, so a cut-short
  entry is never read; an unreadable one is made again: unit-tested).
- **Install**: unchanged by this branch; after a prop or kit edit B changed 3 to 9
  files (section 1), so a delta install copies those.
- **Nothing in game.** The outputs equal `main`'s builds of the same inputs byte for
  byte, so nothing here can look different in game.

Left under `local/rust/` (untracked): `lib-tilestore` (the private library with both
maps, their stored cuts and tile stores), `tilestore/` (the measuring driver
`measure.py`, `diff.py`, `twice.py`, the gate and timing chain scripts, every gate
report and log, the instrumented runs' JSON and manifests), the frozen copy of `main`'s code is in the worktree's `local/main-src` only.
