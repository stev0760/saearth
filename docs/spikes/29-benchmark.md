# Spike 29: a canned frame-rate benchmark, stock map against Lock Haven

Date: 2026-11-26/27 (night). Machine: the dev machine (RTX 4080 SUPER, 24 threads,
32 GB), 2560 x 1440 full screen, draw distance 1.8, the game's frame limiter off. These
settings were read from the game at every route start and never changed. Game: stock
1.0 US exe, ModLoader, our ASI plugin, DXVK 1.10.3 (`d3d9.dll` beside the exe). Every
frame-rate figure below was **measured** in unattended, muted runs through
`tools/spikes/run_unattended.py`. Results are in `local/bench/<label>/results.json` and
`results.md`; logs, frame-time files and pictures are in `local/shots/bench-<label>-*`.
Each statement is marked **measured**, **seen** (in a picture), **read** (gta-reversed,
files) or **inferred** (my reasoning).

The owner asked for a baseline: how the unmodified stock world runs on this machine,
measured the same way as our maps, with three runs averaged. Stability matters more than
frame rate, and fps drops are a cost to report, not a target. This job only measured;
no map or generation code was changed.

## Summary

- **Measured:** the stock world averages 110 to 123 fps on every route. Lock Haven
  averages 82 to 111. The slowest Lock Haven routes are the town (downtown 81.6,
  densest 83.9, residential 92.3), about 30 % below stock downtown Los Santos (121.2).
  The side town, motorway and forest road are within 5 to 15 % of their stock
  counterparts.
- **Measured:** runs repeat well. On 12 of 13 routes the per-run averages differ by
  0.4 to 4.7 %. The one larger spread (Lock Haven downtown, 8.5 %) comes from run 1, which
  started while another agent's map builds were loading the machine (23.6 % CPU before
  launch).
- **Measured:** no run crashed (no `FAULT` in any log: 8 timed runs, two of them the disturbed first
  Lock Haven attempt, and 5 look runs).
  Long frames are rare in both worlds: 0 to 9 frames over 33 ms per route across three
  runs, and a worst single frame of 64 ms (stock Ganton) or 69 ms (Lock Haven residential).
- **Measured, and it affects how every number reads:** the game presents frames in
  pairs, a short one and a long one, and a pair rarely takes less than about 16.7 ms.
  The stock routes sit close to that ceiling (about 120 frames a second), so the stock
  baseline measures the pacing more than the world's cost. Lock Haven's town is the
  first scene here where the pair takes longer (about 25 ms).
- **Not obtained:** the comparison without DXVK. With `d3d9.dll` renamed away, the game
  stopped at game state 4 (the intro movie) for over five minutes and never reached the
  menu. That run was stopped and the DLL put back (md5 checked). Details below.

## The tool

    python tools/dev.py py tools/spikes/benchmark.py run --world stock --copy local/tmp-e2e/work-copy
    python tools/dev.py py tools/spikes/benchmark.py run --world lock-haven --copy local/work-copy
        [--runs 3] [--warmup] [--routes a,b] [--look] [--label NAME]
    python tools/dev.py py tools/spikes/benchmark.py compare local/bench/<label>/results.json
    python tools/dev.py py tools/spikes/benchmark.py via --nodes <gta3.img or folder> \
        [--zones info.zon] X0 Y0 X1 Y1 ...        (route design aid)

- **Routes** are in `tools/spikes/benchmark_routes.json`, per world, with the settings
  every run shares: 22 m/s (79 km/h), camera 5 m above the ground, 4 degrees down,
  12:00, weather 1. A route is a polyline along road centrelines. It was traced once from
  the world's own vehicle path nodes (`via`: shortest road path through rough waypoints,
  with out-and-back spurs removed, cut at 1.7 km; `trace`: follow the straightest road)
  and is frozen in the file. The file holds simplified polylines (a few to forty points
per route) traced from the install's path nodes; no game file is copied.
- **Plugin command `bench`** (`plugin/src/main.cpp`; documented in `plugin/README.md`):
  `bench <name> <m/s> <height> <pitch> <every_ms> x0 y0 x1 y1 ...`. It sets the time and
  fades the screen in, then holds the camera at the start for 3 s of game time and takes
  a picture `<name>_start`. Then it moves a fixed camera along the route at constant
  speed (game time), looking 60 m ahead along the route. The camera follows the ground
  under it, which is queried every fourth frame from at most 30 m above the last ground
  found. The player is carried, frozen, 4 m above the camera. From the start of the move
  to the end, every Present appends its interval since the one before (QueryPerformanceCounter,
  stamped in the existing Present hook) to a buffer reserved beforehand. No pictures are
  taken in the timed part unless `every_ms` > 0 (look runs only). Once a second of game
  time it samples streaming memory, the visible render list, draws and triangles. At the
  end it logs a summary line (with the zone and the settings read at the start) and
  writes `<name>.frames.txt`, then takes a picture `<name>`.
- **`benchmark.py run`** writes one shot list with every route (`clock`, `weather`, one
  `bench` line per route). It launches the game N times through `run_unattended.py`
  (muted, test mode, a new game each run) and reads the frame files and log lines. It
  writes `results.json` and a Markdown table. Before each run it waits until no
  `gta_sa.exe` is running, total CPU load is at most 25 % and build and test tools use at
  most 10 % of the machine. It keeps `local/bench-running.flag` in place during each run
  (removed in a `finally`). While the run goes, it samples the CPU used by build and test
  tools (python, cl, link, cargo, node, ...) every ~10 s. A run in which they passed 10 %
  after start-up is marked disturbed, kept in the results and run again (up to 3 times;
  look runs are not rerun).
  A first version used total CPU minus the game's share. That was not usable: on Lock
  Haven it peaked at the same route positions in every run, which **inferred** means
  the game's own driver and kernel work, counted outside the gta_sa process.
- `run_unattended.py` now knows how long a `bench` line takes and copies
  `*.frames.txt` with the pictures.

Definitions: **average fps** = frames / sum of frame times. **1% low** and **0.1% low**
= 1000 / mean of the slowest 1 % (0.1 %) of frame times. **2-frame lows** = the same
over overlapping two-frame windows (2000 / mean of the slowest windows), explained in
the next section. **p99** = 99th percentile frame time. **Spread** = (max - min) / mean
of the per-run averages. A table row is the mean of three runs; worst frame and the
counts over 33 and 50 ms are the maximum and the sum over the three runs.

## How the frames come (measured; cause not settled)

Every route in both worlds shows two clusters of frame times, alternating frame by
frame:

| | short frames | long frames | a pair |
|---|---|---|---|
| Stock downtown LS | 1 to 3 ms | 14 to 17 ms | about 16.7 ms |
| Lock Haven forest road | 2 to 4 ms | 16 to 18 ms | about 18 to 20 ms |
| Lock Haven downtown | 4 to 8 ms | 18 to 22 ms | about 25 ms |

So the median frame (2 to 4 ms) means nothing, and the single-frame 1% low (about 50 fps
everywhere) mostly measures the long half of the pair. The two-frame lows show the
difference between the worlds better. Read: gta-reversed's `Idle` (0x53E920) starts with
a wait until 14 ms have passed since the previous wait. Spike 28 found that loop holds
up to half of the main thread's samples. **Inferred, not settled:** the 14 ms wait is
reached on every second game frame, not on every frame. That would fit the pair floor of about
16.7 ms and the ceiling near 120 to 143 Presents a second seen here and in spike 28.
**Measured:** each Present is one game frame. In run 2 of both worlds the test mode's
game-frame counter (logged every 300 frames) advanced by 8,100 frames in the timed part
of stock downtown against 8,339 Presents, and by 6,600 against 6,669 on Lock Haven
downtown. Every route agrees within the 300-frame step of the counter. So the short and
long frames are real alternating game frames, and the averages are the game's own frame
rate. The stock routes run near the ceiling of about 120 a second, so their averages
understate how much headroom the stock world has.

## Stock world, DXVK (3 runs, `local/bench/stock-dxvk`)

Copy: `local/tmp-e2e/work-copy` with our maps moved to a holding folder at the copy
root (`saearth-base`, `saearth-map-lock-haven-pa`, `saearth-map.ini`,
`saearth-places.txt`, `saearth-active.json`). With them gone the copy's files are stock:
md5 of `gta_sa.exe`, `gta.dat`, `default.dat`, `main.scm`, `script.img`, `gta3.img`,
`timecyc.dat`, `object.dat` and `d3d9.dll` match the owner's install. The stock opening
mission is skipped and its script threads parked by the test mode, as before. **Seen**:
the pictures show the stock world on every route (Downtown LS, Grove Street, Palomino
Creek, pine forest in Back o' Beyond, the LV freeway, Pirates in Men's Pants and
Caligula's on the Strip, SF Financial). The zone names logged at the start and end of
each route agree. This baseline is the stock world plus our always-on plugin patches
(pointer-node pool 140,000, render lists 4,000, streaming memory 384 MB). It is not a
pure vanilla game.

| Route | Kind | Avg fps | Per-run avg | Spread % | 1% low | 0.1% low | 2-frame 1% low | 2-frame 0.1% low | p99 ms | Worst ms | Frames >33 / >50 ms | Stream MB mean / most | Visible | Draws | Triangles |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| downtown | Downtown LS loop (1,455 m) | 121.2 | 121.4, 121.3, 120.9 | 0.4 | 53.6 | 40.4 | 83.1 | 66.9 | 17.3 | 34.5 | 1 / 0 | 109 / 121 | 100 | 770 | 94,800 |
| residential | Ganton to Idlewood (1,451 m) | 120.9 | 121.9, 122.6, 118.3 | 3.6 | 50.3 | 33.0 | 75.1 | 54.6 | 17.7 | 64.4 | 6 / 4 | 146 / 153 | 204 | 1,466 | 141,200 |
| country_town | Palomino Creek (1,512 m) | 116.7 | 117.9, 115.3, 116.9 | 2.2 | 52.3 | 38.5 | 78.8 | 65.1 | 17.8 | 28.1 | 0 / 0 | 175 / 178 | 67 | 1,471 | 122,000 |
| forest_road | Back o' Beyond, Flint County (1,711 m) | 122.7 | 123.1, 122.3, 122.6 | 0.7 | 49.6 | 32.6 | 73.3 | 50.4 | 17.8 | 60.9 | 6 / 2 | 183 / 186 | 34 | 1,630 | 94,500 |
| motorway | Red County freeway north (1,667 m) | 114.6 | 115.1, 113.4, 115.3 | 1.7 | 50.6 | 36.5 | 75.5 | 60.0 | 18.3 | 31.6 | 0 / 0 | 212 / 229 | 94 | 1,862 | 135,600 |
| densest | The LV Strip, south to north (1,666 m) | 110.0 | 109.9, 109.6, 110.6 | 0.9 | 46.9 | 31.1 | 66.9 | 50.2 | 18.8 | 57.7 | 6 / 3 | 244 / 260 | 96 | 1,442 | 160,400 |
| densest_sf | Downtown SF, Financial (1,660 m) | 119.1 | 119.2, 119.4, 118.7 | 0.6 | 49.7 | 33.3 | 73.5 | 51.9 | 17.8 | 39.8 | 3 / 0 | 290 / 310 | 76 | 817 | 102,700 |

CPU before the three runs: 5.4, 7.9, 23.4 %. These runs were screened only by total CPU
before launch and by total-minus-game during the run, the first metric, which was later
found unusable: at most 18.9, 14.5, 24.6 %. The build-tool screen did not exist yet, so
run 3 may have shared the machine with a build. Its averages are within 2 % of runs 1
and 2 on every route. Streaming memory grows
from route to route because each run drives the routes in the same order and the
streamer keeps what it loaded. The last ~300 m of `densest` leave the Strip zone for
Julius Thruway North.

## Lock Haven, DXVK (3 runs, `local/bench/lh-dxvk`)

Copy: `local/work-copy` as the owner left it (Lock Haven active, the installed build;
the map folder and base archive hash the same before and after). For these runs the
work copy's plugin DLL was replaced by the one built for this job (the same file used
for the stock runs, md5 `53b066c4...`), because the Lock Haven benchmark needs the new
`bench` command. The owner's DLL (`ec0921f2...`) was put back afterwards (below).

| Route | Kind | Avg fps | Per-run avg | Spread % | 1% low | 0.1% low | 2-frame 1% low | 2-frame 0.1% low | p99 ms | Worst ms | Frames >33 / >50 ms | Stream MB mean / most | Visible | Draws | Triangles |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| downtown | downtown grid loop (1,722 m) | 81.6 | 77.6, 82.8, 84.5 | 8.5 | 36.6 | 32.7 | 48.7 | 44.1 | 26.1 | 41.9 | 8 / 0 | 83 / 89 | 30 | 864 | 276,700 |
| residential | streets south of downtown (1,717 m) | 92.3 | 92.2, 92.0, 92.8 | 0.9 | 42.2 | 30.8 | 59.7 | 47.0 | 21.6 | 69.3 | 6 / 4 | 94 / 96 | 25 | 1,131 | 295,200 |
| country_town | Bald Eagle Twp into Mill Hall (1,411 m) | 104.8 | 104.2, 104.4, 105.7 | 1.4 | 48.0 | 39.0 | 72.3 | 63.7 | 19.6 | 27.5 | 0 / 0 | 104 / 108 | 27 | 741 | 108,300 |
| forest_road | Woodward Twp, forest stands (1,700 m) | 110.8 | 112.4, 109.6, 110.5 | 2.5 | 52.8 | 40.7 | 80.1 | 68.4 | 18.0 | 26.8 | 0 / 0 | 124 / 132 | 18 | 1,441 | 263,700 |
| motorway | US 220 eastbound (1,659 m) | 104.8 | 104.0, 102.8, 107.7 | 4.7 | 44.8 | 30.4 | 64.4 | 44.1 | 20.0 | 60.8 | 9 / 4 | 146 / 151 | 21 | 1,311 | 278,000 |
| densest | across the town centre (1,701 m) | 83.9 | 83.0, 84.6, 84.2 | 1.9 | 40.2 | 34.3 | 55.9 | 50.4 | 23.6 | 33.4 | 1 / 0 | 154 / 157 | 33 | 947 | 252,900 |

CPU before the three runs: 23.6, 3.5, 2.8 %. Build and test tools during the runs: at
most 8.7, 4.4, 4.2 %. A first attempt (`local/bench/lh-dxvk-first-attempt`, two runs
marked disturbed) ran while other agents' map builds were going. Its numbers were close
(downtown 76 and 78, residential 73 and 76, forest 111 and 113) but are not counted.

## Stock against Lock Haven (DXVK, mean of 3 runs)

| Kind | Stock route | Stock avg / 2-frame 1% low | Lock Haven route | LH avg / 2-frame 1% low | LH vs stock (avg) |
|---|---|---|---|---|---|
| dense city | Downtown LS | 121.2 / 83.1 | downtown | 81.6 / 48.7 | -33 % |
| residential | Ganton, Idlewood | 120.9 / 75.1 | residential | 92.3 / 59.7 | -24 % |
| country town | Palomino Creek | 116.7 / 78.8 | Mill Hall | 104.8 / 72.3 | -10 % |
| forest road | Back o' Beyond | 122.7 / 73.3 | Woodward Twp | 110.8 / 80.1 | -10 % |
| motorway | Red County freeway | 114.6 / 75.5 | US 220 | 104.8 / 64.4 | -9 % |
| densest | LV Strip | 110.0 / 66.9 | town centre | 83.9 / 55.9 | -24 % |

What the counters say (**measured**, **inferred** where marked):

- Lock Haven draws 2 to 3 times the triangles of stock (250k to 295k a frame in town
  against 95k to 160k). Its draw calls are similar (740 to 1,440 against 770 to 1,860).
  It holds less in streaming memory (83 to 154 MB against 109 to 310 MB).
- Lock Haven's visible render list is small (18 to 33 entries against 34 to 204). Our
  tiles are a few large models, where stock draws many small ones.
- **Inferred:** with draw calls about equal, the town's extra frame time is per-model
  work on large models (triangles, and the line tests spike 28 found) rather than draw
  calls. Spike 28 found the same. This job did not profile, so it does not settle it.
- On Lock Haven the measured slowest route is `downtown` (81.6), not the one named
  `densest` (83.9), which follows the old town sweep's line.
- The forest road is the one Lock Haven route with a better 2-frame low than its stock
  counterpart (80.1 against 73.3).

Stability (**measured**): no crash or fault in any run of either world. Frames over
50 ms are rare in both: stock 0 to 4 per route over three runs, Lock Haven 0 to 4. The
longest frames came on the residential, forest and motorway routes in both worlds;
**inferred**, not checked frame by frame: these are moments when new areas stream in.

## Without DXVK: not obtained

Done in the TEMP copy only (`local/tmp-e2e/work-copy`), never in `local/work-copy`.
DXVK is installed there as a single `d3d9.dll` beside the exe (no `dxvk.conf`; DXVK
writes `gta_sa_d3d9.log` and `gta_sa.dxvk-cache`). The ASI loader is
`vorbisFile.dll`/`vorbishooked.dll`, so the plugin loads either way.
`local/bench/logs/bench-nodxvk.sh` renamed the DLL to `d3d9.dll.bench-off` and ran the
stock benchmark, with a trap that renames it back. **Measured:** the plugin loaded,
muted the game and logged game states 0 to 4. The game then stayed at state 4, the
intro movie, for over five minutes. The log is `local/bench/logs/stock-nodxvk-stuck.runtime.log`.
With DXVK the same copy passes state 4 in seconds. I stopped the run, ended that game
process (my own, launched by the harness, in the temp copy) and put the DLL back
(md5 `d1b890a1...`, as before).
**Inferred:** under native Direct3D 9 the movie waits for something the unattended
launch does not give it (focus on an exclusive full-screen window, or the movie
player's own timing). Next try: rename the movie files in the temp copy as well as
`d3d9.dll`, or skip the movies in test mode, or run once with a person at the machine.

## Notes on method

- Camera height: on most routes the camera stayed 5 m above the road (logged camera z
  ranges in `results.json`). On stock downtown it rose to 62 m and on the SF route to
  50 m where the ground query found a roof or a raised plaza within 30 m above the last
  ground. Lock Haven's ranges match its terrain. Inferred: a slightly different view on a
  few stretches. It is the same every run, so it does not affect the spread.
- Ground queries cost frame time on Lock Haven more than on stock, because our tile
  collision has thousands of faces and line tests check them all (spike 28). The bench
  queries once every fourth frame, against five a frame in the old `sweep`.
- Game time drives the camera, so a slow stretch takes more wall time but the same path.
  The clock runs during a route (12:00 to about 13:15), the weather is forced to 1, and
  traffic and pedestrians are the game's own, so they differ from run to run.
- The DXVK shader cache was warm. The look runs (stock: `local/bench/stock-look`;
  Lock Haven: `lh-look`; pictures every 5 s, not timing runs) came before the timed
  runs, in the same copies.

## State left behind

- `local/work-copy`: the owner's DLL is back (md5 `ec0921f21934f63309247cd08bbb2341`),
  and so are `saearth-runtime.log`, `gta_sa_d3d9.log`, `gta_sa.dxvk-cache`,
  `modloader/modloader.log` and `saearth-shots/` from before the job (copies in
  `local/bench-hold/work-copy`). Lock Haven is active and its build is unchanged
  (hash of the map folder and base archive the same). `saearth-map.ini` and
  `saearth-places.txt` are unchanged. `saearth-reports.txt` is unchanged (md5
  `71339d0e...`, 94 lines), and so is `saearth-reports/` (94 files).
- `local/tmp-e2e/work-copy`: our maps and files are back in `modloader/` and the root,
  its earlier plugin DLL is back (md5 `feff5005...`), and DXVK's `d3d9.dll` is back.
- `plugin/src/main.cpp` has the `bench` command (and a screen fade-in at its start).
  The DLL used for every timed run here (md5 `53b066c448181c44b7b43478dceea5ef`) was
  built from `main.cpp` alone, before another agent added `plugin/src/mapgame.cpp`. No
  game copy carries it now. To rerun the benchmark, install a plugin that has `bench`
  in the copy first (`python tools/dev.py plugin --install` for the work copy, or copy
  `plugin/build/saearth.asi` into a test copy). Say in the results which DLL was used.
