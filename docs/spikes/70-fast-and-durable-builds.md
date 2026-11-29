# 70: Builds that survive an interruption and rebuild only what changed

Running note: all three items are at a stopping point and committed (f75ce3b,
73c9464, 910813e, and this write-up). Open: a clean timing of step A on an idle
machine, York's numbers for the script path, step B.

Night of 2026-11-28/29, one agent, no game launched (another agent had the game).
Everything here was measured from the command line on the development machine
(24 cores; two other agents were working in the same folder and building at times,
noted beside each timing) unless it says "reasoned".

## 1. A build survives an interruption

Cause (found before this work, by reading): `rpc/server.py` set the stop flag of every
call started over a connection when that connection closed. A computer that sleeps
drops the WebSocket (the keepalive ping times out on wake), so the owner's 90-minute
build was stopped on purpose. The same on every app page reload.

What changed (commit f75ce3b):

- Engine functions carry a `keeps_running` flag in the registry. Set on: `build_map`,
  `fetch_map_data`, `scan_service_spots`, `scan_pickup_spots`, `install_map`,
  `create_work_copy`, `build_base_archive`, `download_addon`, `build_catalog`. These
  keep running when the connection closes. Everything else (short calls: reads, edits,
  lists) is still stopped on close, as before.
- Such work runs once per function and parameters: the same request from any
  connection while it runs joins it (gets its progress and its answer) instead of
  starting it twice. A `cancel` from a request that waits for it stops it; so does
  `stop_build`. When the engine shuts down (the app exits, stdin closes) long work is
  asked to stop, so the engine does not sit headless until a two-hour build ends.
- Every build keeps how it went in `<map>/build/last-run.json` (not part of the
  output): running, finished, stopped, failed with the error's words. A record that
  still says running while no build of the map runs means the engine stopped mid-build
  (`cut_off`). `get_build_status` carries it as `last_run`, and the build panel says it
  in plain words when the last build did not finish.
- The app connects again when the connection drops (up to 20 tries, 1.5 s apart),
  instead of saying "The engine stopped. Close and restart", which would have closed
  the engine and the build with it. The build panel is mounted again with the new
  connection and picks up the running build from `get_build_status` (it already
  followed builds it did not start).

Tested: unit tests over a real WebSocket server (`tests/test_rpc.py`): long work
carries on after its connection closes, a new connection joins it, gets its progress
and answer, and can stop it; a short call is still stopped on close; shutting the
server down stops long work. Not tested: a real sleep and wake of the PC, and the app
reconnecting in a real window (reasoned from the code: the page's `onClose` now calls
`reconnect`, the panel remounts and `load()` sees `building`).

Still open: closing the app window stops the engine (the sidecar exits with its
parent), and with it a running build. Keeping the engine alive after the window closes
is an owner decision (it changes how the app behaves on exit).

## 2. Only rebuild what changed (the script-only path)

Design (commit 73c9464, `engine/src/saearth/build/stages.py`): stored stage results,
keyed by what each stage read. One cut point tonight, `world`, before the shops stage.

- `pipeline._run` is split into `_world` (every stage up to the traffic paths) and
  `_finish` (shops, safe houses, pickups, script, places, findings). `_finish` takes
  the 97 world locals it uses as keyword arguments (`_STATE`, found with `symtable`;
  a test checks that no name in `_finish` falls through to a missing global).
- The world sees a reduced view of the inputs (`world_view`): no `weather`,
  `side_jobs`, `pinned_places`, `start_money`, `weapon_tiers` settings, no `starter` or
  `saving` in the safe-house setting, no hand edits of the layers `pickups`,
  `story_contacts`, `gang_zones`, `pinned_places`, `findings`, and the option
  `side_jobs` blanked. Checked by reading every use of each in the world stages; a
  change to them can therefore never make a stored world wrong.
- The key: a digest of the engine's code and the repository's `data` folder, the
  library versions, and digests of the options, recipe and edits as the world sees
  them; plus every file the world stages opened in the library, the download cache,
  the catalogue and the game folder (Python audit hook, this thread only), each with
  size, modification time and SHA-256. Lock Haven: 155 files (108 of them stock IPLs,
  `gta3.img`, the service scan). Files opened by GDAL or Arrow are not seen; the cache
  keeps those under the SHA-256 of their content and the manifests naming them are
  read by Python, so a changed download still shows (reasoned from `fetch/dem.py`
  and `fetch/overture_buildings.py`).
- Stored: the state (pickle, 676 MB on Lock Haven), a copy of the output folder as it
  was at the cut (about 900 MB), the head's log entries, the data reads and the glue's
  `PICK_BUILDINGS`. 1.5 GB per map in `<map>/build/stages/world`, one entry per map.
- A full build hands its state to `_finish` through the same pickle, so the full and
  the fast path run the same code on the same state.
- `check_build` returns `rebuild` (`scripts` or `full`, why in plain words, the time to
  expect); the build panel shows it under "Build again". `build_map(full=true)` and
  `saearth build --full` rebuild everything. A fast build is not recorded in
  `build-times.json`.

Measured on a copy of Lock Haven in a scratch library (`local/fastlib`, code
snapshots so the other agents' edits could not change a comparison):

| Build | Code | Seconds | Output SHA-256 |
|---|---|---|---|
| A, full | before (HEAD 739990b) | 1095 | 3b518455... |
| B1, full | split + store | 1240 (York building alongside) | 3b518455..., manifest and log identical to A |
| D1, full | + street and water fixes + threaded hashing | 1167 (York building alongside) | 3b518455..., manifest and log identical to A |
| D2, after the script changes below, took the stored world | same | **47** (whole CLI run) | 235d665c... |
| D3, `--full` with the same inputs as D2 | same | 1084 | 235d665c..., manifest and log identical to D2, `outhash.py compare`: SAME |

D2's stage times: shops 5.6 s, script 19.5 s, places 0.2 s, findings 7.8 s; the rest
is starting Python, checking the key, copying the stored folder back and hashing the
output. The changes between D1 and D2 (`local/fastlib/scriptedits.py`): weather mix
changed, a pin added, a starter house chosen, a new short story generated (three
missions), one zone given to another gang. `check_build` said `scripts` before and
after them.

York, the same script changes on a copy whose world was stored by its D1 build:
`check_build` said `scripts`, the build took 82 s (shops 10.1, script 29.8, findings
29.3 s) against 2402 s for the full build. Its output was not compared with a full
build of the same inputs (that is a 40-minute run not made tonight); Lock Haven's
was, above.

Two mistakes found by the runs and fixed before D1: a starter house chosen on a map
with no safe-house setting left an empty section in the world's view, which counted
as a world change (now an emptied section is dropped: `house_settings` reads both
the same); and the download cache, reached through a link in the scratch library,
was not counted as an input (the cache and catalogue are now roots of their own).

A build that stops or fails after the world is stored keeps it: build B1c failed in
the findings stage (the first version of the `_near_any` fix, see 3) and its stored
world from 03:53 was still there afterwards. A build stopped before the cut keeps
nothing new (the previous stored world stays, and is used if still valid).

Not done tonight: more cut points (a stop in the middle of the buildings stage still
loses that work), per-tile rebuilds for a changed building or road, and making the
York and dense-city script path under a minute (York measured 82 s; the dense city's
shops, script and findings stages alone took about 200 s in `build-times.json`). Safe-house picks and
garage choices are world inputs (the garage replaces a building's shape), so they
rebuild in full.

## 3. Full-build speed

### Step A: profile and fix (commit 910813e)

Profile: Lock Haven, cProfile, from the start to the props stage (`local/fastlib/prof.py`),
721 s under the profiler. Top by own time:

| Function | Calls | Own s | With callees s |
|---|---|---|---|
| `streetscape._near_any` | 2,156 | 75.8 | 84.1 |
| `roadride.SurfaceSampler.top` (one point per call) | 560,336 | 37.1 | 53.3 |
| `waterexit.trap_report` (cell-by-cell search) | 18 | 32.3 | 66.4 |
| `_propspace.clearance` (from `_walk_beside`) | 647,124 | 21.6 | 48.4 |
| `numpy.cross` on 3-vectors (facades, bridges) | 1,377,429 | 19.9 | 60.0 |

Also seen: the streetscape is built twice in the buildings stage (a probe that finds
high doors with no stair, 2 x about 180 s under the profiler); both are needed on
Lock Haven and York (108 and 284 doors move), so it stays.

Fixed, each with a test against the old computation bit for bit:

- `_near_any`: the cell hash was rebuilt over all centres on every call, and the
  long-stair search called it per door with every other door. Now built once per call
  with numpy, points measured a cell at a time over the same 3 x 3 cells. A first
  version measured every pair in a box and asked for 923 GB on the streetscape
  measure (442,472 x 279,894 points); the build stopped there, nothing was written.
- `waterexit`: the swim-distance search ran one ring at a time over the grid. Same
  output, but the banks stage (which calls it 18 times) took about twice as long on
  both maps (60 to 138 s on Lock Haven, 192 to 382 s on York; a whole-grid pass per
  ring of a long swim costs more than the cell-by-cell search). Taken back out in the
  commit after 910813e.
- `cross3` in place of `np.cross` for float64 3-vectors and rows (same products in
  the same order).
- Manifest output hashing and the store copies on 8 threads; the game files' digests
  remembered in the engine process by size and time.

Output: Lock Haven D1 above, same hash, manifest and log as A. York, full builds
of an unchanged copy: before (snapB) 80664e91..., after (D1) 80664e91..., manifests
and logs identical.

Gain, measured (both runs shared the machine with another build and the other
agents, so only large differences mean anything):

| Stage | York before | York after | Lock Haven A | Lock Haven D1 |
|---|---|---|---|---|
| buildings | 752 s | 499 s (-34 %) | 203 s | 219 s |
| streetscape | 512 s | 271 s (-47 %) | 114 s | 97 s (-15 %) |
| banks (swim search, now reverted) | 192 s | 382 s | 60 s | 138 s |
| whole build | 2719 s | 2402 s (-12 %) | 1095 s | 1167 s |

The street fix scales with the number of doors (it removed a cost that grew with
doors times doors), so it pays most on big towns: York's buildings and streetscape
together went from 1264 s to 770 s. With the swim search reverted the banks stage
goes back to its old time; that run was not repeated tonight.

### Step B: several cores

Not done. Reasoned, not tried: the tile loop is about 330 lines of closures over the
whole world state (heights, road, building and street meshes, props); on Windows a
worker is a new process that must be sent that state (676 MB pickled on Lock Haven,
several GB on the dense city) once per worker, which the dense city's 5.7 GB peak
cannot take on 8 workers. It needs the per-tile work cut out into a function of the
tile's own inputs first.
