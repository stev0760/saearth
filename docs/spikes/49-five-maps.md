# Spike 49: five maps built with the same rules, installed and smoke-tested

Date: 2026-11-27, 16:20 to 18:15. The owner wants to switch between five maps from the
app: Lock Haven, Bellefonte, Kiruna, Cochem and his own `rural-test`. All
five are built from the same frozen code, installed through the engine, smoke-tested in
game, and left installed with Lock Haven active.

Words used:

- **logged**: from the game's runtime log;
- **seen**: in a picture I looked at;
- **measured**: build output or offline scripts;
- **inferred**: my reading, not checked.

Every launch ran muted through `tools/spikes/run_unattended.py` (or `benchmark.py`), and
no `gta_sa.exe` was running before any of them. The `report` and `ahead` commands were
not used.

## Result in short

- **All five built and installed.** The builds used the product path (`saearth build
  <map>`) from the frozen worktree `local/tmp-wt-head` (commit a39b988, generator version
  7), on the owner's library `local/library`.
- They were installed with `saearth install <map> --no-activate`. Lock Haven is active
  and the other four are switched off. No spike folders are left.
- **Smoke-tested:** each map was activated alone for one muted run of about 3 minutes.
  - The runs covered boot, the map from above at noon and midnight, downtown, a stop
    sign, a street-name post, a speed board, a fuel station, the main edge closure and a
    wooded edge.
  - **0 FAULT in all five.**
  - The pools logged at game init match the build-time estimates exactly.
- **One alarming pool, fixed in the plugin.** With the knock-over sign posts (spike 44),
  the game's double-link pointer node pool was close to full at game init. Lock Haven
  logged **3,104 of 3,200** before any car or ped streamed in.
  - The plugin now raises it to 8,000: `RaiseLimits`, the `push 3200` at 0x550F82 in
    `CPools::Initialise`, verified and written like the other sites.
  - Logged after the fix: `double-link nodes 8000 (stock 3200)` and `ptrdouble
    3104/8000`.
  - The plugin installed is md5 `01912632`. It is uncommitted and also holds spike 48's
    test-only menu driver.
- **Lock Haven checks (docs/spikes/44, 45, 46, 47):**
  - Knock-over signs fall and the car keeps going; the utility pole stays solid.
  - Signs read well by day and are dark at midnight.
  - Spike 47's spots pass.
  - Garage: a car fully inside is kept.
  - Saving and loading from the start-up menu work.
  - Stop junction B queued for the whole watch.
  - **Not done:** the benchmark (stopped during its first launch when the owner came
    back) and the half-out garage case (not reproduced).
- **The harness no longer changes the player's settings.** Spike 48's 320 x 240 came from
  `saearth-user\gta_sa.set`: the game rewrites it whenever a test leaves an options menu
  or saves.
  - `tools/spikes/run_unattended.py` now keeps the file's bytes before each run and
    puts them back if the run changed them.
  - It did so after the save run (L4) and the start-up load run (L5): "settings: the run
    changed saearth-user/gta_sa.set; the file before it is back".
  - The file is the owner's (md5 `4726bc2b`) at the end.

## 1. Code and library

**Code.**
- The engine CLI ran with `PYTHONPATH=<repo>/local/tmp-wt-head/engine/src`, through
  `local/five/eng.sh`, with the repo's `.venv` Python.
- `saearth.__file__` and the presets folder (`default_presets_dir()`) both resolve to the
  worktree (`local/tmp-wt-head/engine/src/saearth`, `local/tmp-wt-head/data/presets`).
- The worktree was not edited.

**Library.** `lock-haven-pa` and `rural-test` were already there.
- `bellefonte-pa`, `kiruna` and `cochem` were made with `maps create` from copies of
  their recipes in `local/tmp-e2e/library`, so the ids come out the same.
- `maps create` keeps only the name, centre and sizes. The two settings that differed
  were set through the engine:
  - Bellefonte's weather: `weather set --profile continental --mix ...`;
  - Cochem's forest: `switches --forest sparse`.
- The three recipes now equal the test library's, key for key.
- `edits.jsonl` was copied for each; all three are empty.

**Cache.** `local/tmp-e2e/library/cache` was copied into `local/library/cache` without
overwriting (`cp -rn`): 49 files before, 105 after, 608 MB. `maps fetch` then found most
sources as already downloaded or downloaded them again. Two needed retries:

- **Bellefonte, roads.** The copied cache entry did not match this version's roads query,
  and Overpass answered 502 or timed out on both public servers. It was fetched on a
  retry (`maps fetch bellefonte-pa --only roads`).
- **Cochem, shops and services.** Also busy at first; fetched on a retry
  (`--only pois`).

The service and pickup scans (`services scan`, `pickups scan`) were run for the four
maps that lacked them. `check <map>` then said ready for all five.

## 2. The builds (measured; `local/five/<map>.build.txt`, `local/five/summary.py`)

The builds used the default switches, the recipe's ring, two at a time at most. The owner's
app (`saearth serve`) was idle all the time.

| Map | Build time | Folder | Findings (high / medium / low / info) | Building pool, logged | Dummies, logged | Double-link nodes, logged |
|---|---|---|---|---|---|---|
| lock-haven-pa | 1,339 s | 848 MB, 3,088 files | 0 / 143 / 203 / 32 | 9,783 / 13,000 | 2,883 / 4,000 | 3,104 |
| rural-test | 830 s | 187 MB, 2,322 files | 0 / 145 / 174 / 14 | 9,287 | 2,548 | 2,728 |
| kiruna | 951 s | 872 MB, 3,152 files | 1 / 83 / 103 / 36 | 10,327 | 2,624 | 2,815 |
| bellefonte-pa | 989 s | 813 MB, 3,063 files | 0 / 143 / 195 / 16 | 9,788 | 2,165 | 2,360 |
| cochem | 1,334 s | 507 MB, 3,082 files | 0 / 1,197 / 325 / 36 | 9,190 | 2,015 | 2,179 |

The building pool's estimate counts the map's IPL instances: dummy when a model has a row
in the map's own `object.dat`, building otherwise, plus d41c's 279 buildings and 53
dummies from the slim base. It matched the logged numbers exactly on every map. No map
is near the 12,000 building flag or the 4,000 dummy limit.

What each build log says (measured):

| | Lock Haven | Rural Test | Kiruna | Bellefonte | Cochem |
|---|---|---|---|---|---|
| Road sign posts (speed boards) | 845 (28) | 691 (54) | 789 (70) | 540 (47) | 390 (57) |
| Signs in a keep-out | 0 | 0 | 0 | 0 | 0 |
| Kit overlaps | 0 | 0 | 0 | 0 | 0 |
| Water quads (of 301) | 284 | 291 | 161 | 292 | 55 |
| Water: shore far from a way out; bodies with none | 242 m; 0 of 33 | 26 m; **2 of 37** | 142 m; 0 of 24 | 0 m; 0 of 21 | **2,406 m** in 10 stretches; 0 of 3 |
| Edge audit (written collision) | 24,000 of 24,000 | the same | the same | the same | the same |
| Wooded edge without fence (thicket) | 15,038 m | 725 m | 15,575 m | 8,562 m | 14,275 m |
| Stand trees | 385,078 | 10,213 | 429,697 | 382,679 | 197,533 (sparse, 9 m) |
| Fuel | 6 picks, 3 stock canopies, 2 under mapped canopies, 1 dropped | 2 picks, 1 under a mapped canopy | 8 picks, 4 canopies, 16 pumps | 2 picks, 1 dropped | 1 pick, under a mapped canopy |
| Safe houses | 12 (6 with a garage) | 11 (10) | 9 (3) | 11 (9) | 8 (2) |
| Pointer nodes (estimate) | 74,648 | 60,963 | 77,790 | 76,302 | 77,537 |

**Worth a look (measured; not fixed here):**
- **Cochem:** 848 of its 1,558 findings are `building_on_road` and 194 are `rough_road`.
  This is the narrow old town (spike 27's "roads too wide for its old town").
- **Cochem's Moselle:** 2,406 m of shore more than 50 m of swimming from a way out.
- **Water quad budgets:** Lock Haven, Rural Test and Bellefonte use 284 to 292 of the
  stock 301 water quads (a39b988's water budget). Bellefonte dropped 31 small water
  pieces.
- **Rural Test:** 2 of its 37 water bodies have no way out.
- **Kiruna's high finding:** two tracks cross at grade with no junction at (-2516, 1541).

## 3. Smoke tests (logged and seen)

Lists come from each map's own places file (`local/five/gen_smoke.py`). Logs and pictures
are in `local/shots/five-<map>/`; the best are in `local/shots/five-maps/<map>/` with
`index.txt`.

| Map | Seen |
|---|---|
| Lock Haven | downtown, stop sign, name posts and the speed board read right; edge closure and fence; wooded edge with no fence; night dark |
| Rural Test | a small-town grid of brick and clapboard houses with sidewalks, poles and lamps ("Rural Test" zone at the police spot); stop sign with a one-way plate on the next corner; the wooded edge is open woods with no fence (725 m of thicket only); from above, farmland with tree lines; a few pale building stand-ins stand on the horizon |
| Kiruna | downtown ("Kiruna nya centrum") with US-style clapboard and brick blocks; a US "SPEED LIMIT 50" board and a US one-way plate; birch woods. **The look is the north-east-US preset**: there is no regional preset for Sweden (known, the owner's question) |
| Bellefonte | brick downtown; a stop sign at a corner with the name blades beyond; a sheriff's car (country police level outside town) |
| Cochem | the Moselle with its bridge from above; narrow streets downtown; a US "YIELD" sign and green name blades with German street names. **Again the US preset**, as in Kiruna |

## 4. Lock Haven checks (logged and seen)

Lists: `local/five/lh/L1` to `L5.shots.txt` from `local/five/gen_lh.py` (the build's own
`roadsigns.json`). Z for camera lines comes from the d41c terrain plus 1.5 m: this build's
`floor_z` is 7, d41c's 5.5.

### Knock-over signs (spike 44, section 6), run L1c

A Landstalker launched at 14 m/s from 8 m in front of each post, physics free (harness
`push ... -14`). The first two tries were invalid:
- L1 held the speed, which drives through anything;
- L1b started 30 m away, and the launched car stopped before reaching the post.

| Item | Result |
|---|---|
| Street-name post (225.4, -160.1) | **pass**: the post moved to (224.8, -162.4, 38.1) and fell with its blades (`knockover_name_post.png`); the car went on to y -169. Back after 200 m away: standing again at (225.4, -160.1, 38.4) |
| Stop sign (267.3, -69.2) | **falls** (`knockover_stop_sign.png`: the plate under the car); the car stopped on it. After 200 m away and back it was **still down** at (265.8, -70.7): the car stood beside it, so it may not have streamed out. Not settled |
| Speed board (136.4, -159.0) | **not hit**: the car struck the one-way post 2.7 m before it (that post moved a little) and stopped. The speed board stands 0.55 m from a name post (spike 41) |
| Dead end (771.0, -612.3) | **falls**: moved to (770.8, -613.9, 37.4), the car went on. Still down after 200 m away and back, like the stop sign |
| Slow touch (2.5 m/s) on the name post | **stays**: not moved |
| Utility pole (227.9, -180.6) | **solid**: the car stopped at y -178.1, 2.5 m short of the pole's centre, as on its front |
| Stock lamp post (312.3, -151.4) | the car reached it and stopped; the lamp object was then not drawn (`drawn=0`) at the same position. **Inferred:** broken off. Not seen clearly |

### Sign look and spike 47 spots, run L2

All **seen** pass unless noted:

- **Speed board** (136.4, -159.0) by day: "SPEED LIMIT 25" in proportion, the lower edge
  above head height, beside the traffic light (`look_speed_day.png`).
- **Stop sign** at midnight: dark, not glowing (`look_stop_night.png`).
- **One-way plate** (18.4, -274.1): reads ONE WAY from the back as well
  (`oneway_back.png`).
- **Exit board** at 04:00 from the front: white text on a dark board.
- **Fuel canopy** (-2416, -2564): an open roof on posts, drivable under, with two pumps
  under it (`canopy_a.png`). Spike 47 pass.
- **The 24/7 at the shop-stair spot** (-190.2, -468.0): the door at the pavement, no
  stair or rail (`shopstair.png`).
- **Hospital boards** from (-1660, -716): a row of tenant boards about 3 m wide high on
  the wall. **Not quite as spike 47 expects:** the one big board was not in the frame.
- **Lit panes at 21:00 and 00:00:**
  - on the big town buildings about half the panes glow warm, and the wall bands and
    doors are dark (`glow_103_21.png`);
  - on the houses at (-431.8, -450.4) few panes are lit;
  - the orange cast is the 21:00 sky, not the walls.
- **No gate panels at (2669, -3000)** (spike 41's floating panels): open grass to the
  belt crowns (`gate_panels.png`). Pass.
- **Spray tag in Hoberman Park:** none seen, but a tree trunk blocks most of the view.
  Weak.
- **Pay 'n' Spray rail** (-1857.5, -1778.4): the picture shows the road and its guard
  rail but not the driveway gap clearly. **Not settled.**

### Stop junctions (spike 45 section 5), run L3, 3 minutes each

Cars within 40 m of each junction were sampled every 30 s.

| Junction | Moving / stopped per sample | Reading |
|---|---|---|
| A (-342.6, -545.6) | 4/2, 5/4, 3/2, 5/4, 3/5, 3/5, 4/1 | flows: cars wait and go in turns; no car stuck |
| B (-604.7, -324.5) | 2/5, 4/5, 4/7, 4/8, **0/10**, 2/9, 2/9 | **a queue builds and stays**: the same cars (e.g. a 540 at 21 m) hold position for over a minute. Not cleared in 3 minutes |
| C (-492.6, -735.7) | all moving in every sample | flows freely |
| D control (-421.5, -575.1) | mostly moving | flows |

**Inferred:** junction B's timing or geometry holds one approach too long. Worth a closer
look in spike 45's terms (who holds the green, whether a car waits past the stop line).

### Garage and saving, runs L4 and L5

- **Car fully inside: pass.** A released Hotring driven fully into the box of
  `sh991f219644` (`inside=1 sticks_out=0`). The door closed as the player walked away,
  `stored=494`. It came back at the same spot on return (`494/1/1m`).
- **Car half out: not reproduced.** The second car stopped with its centre outside the box
  (`inside=0`), so the hide-out left it alone (it was still there afterwards). The case
  "centre inside, body out" (deleted by the stock rule, spike 37) was not hit.
- **Garage repair of a damaged car: not tested.** The harness has no way to damage a car
  short of crashing it. **Inferred** from the stock code: hide-outs store, they do not
  repair.
- **Save: pass.** The suite bought, the save at its save point. `GTASAsf2.b` landed in
  `saearth-saves/lock-haven-pa/dc0ae688a6ad3131/`, the new build's folder.
- **Load from the start-up menu: pass.** Slot 2 was loaded through the menu
  (`saearth-menuload`): money 98,765, as set before the save, and the suite and garage
  house owned (`42100=1 42112=1 42136=1`).
- The test save and its marker are moved to `local/five/test-saves-dc0ae688a6ad3131/`,
  so the owner starts clean.

### The benchmark: not done

It was started with no build running (CPU about 20 % from the app and other agents). It
was stopped during its first launch when the owner came back, so there are no numbers.
To redo: `benchmark.py run --world lock-haven --copy local/work-copy --runs 3`, compared
with d41c, c36f and spike 29's stock.

## 5. Changes made (not committed)

- `plugin/src/main.cpp`: the double-link pointer node pool raised to 8,000 (above). Also
  spike 48's test-only menu driver, already reported. Built `plugin/build/saearth.asi`
  md5 `01912632`, installed in the work copy.
- `tools/spikes/run_unattended.py`: keeps the player's `saearth-user/gta_sa.set` and puts
  it back after a run that changed it.
- Library (the owner's): three new maps (`bellefonte-pa`, `kiruna`, `cochem`), their
  scans and builds; the new builds of `lock-haven-pa` and `rural-test`; cache
  entries added.
- Scripts and logs: `local/five/` (`eng.sh`, `build.sh`, `smoke.sh`, `gen_smoke.py`,
  `gen_lh.py`, `fixz.py`, `summary.py`, the `lh/` run lists, every build, fetch, install
  and run log).

## 6. State left (18:15)

- **Maps:**
  - installed through the engine: `lock-haven-pa` (ACTIVE), `rural-test`,
    `kiruna`, `bellefonte-pa`, `cochem` (switched off);
  - no spike folder;
  - the d41c spike folder went when the first library map was activated.
- **Plugin** md5 `01912632`.
- **No game running.** No harness or test files: the benchmark's `saearth-autostart`,
  `saearth-shots.txt` and `saearth-shots/` were moved to `local/five/harness-leftover/`.
- **Settings:** `saearth-user/gta_sa.set` is the owner's (md5 `4726bc2b`).
- **Unchanged:**
  - the owner's saves (`saearth-saves/lock-haven-pa/d6b0e45e712a7d2c/`);
  - `saearth-reports.txt` (112 lines, md5 `c6001f3d`) and `saearth-reports/` (112
    files);
  - Documents (listing against `local/hold-48/docs-before.txt`).

## 7. What remains

1. The benchmark: 3 runs, 6 routes, with no build running.
2. Stop junction B's queue: a closer look.
3. The stop sign and dead end still down after leaving 200 m: repeat with a longer
   distance and the car taken away.
4. The speed board hit (start from its own lane, past the one-way post).
5. The garage half-out case and a damaged car in the garage.
6. Spike 46's Bellefonte list (the bridge over Spring Creek, the service bridge, Logan
   Branch, the starter garage pad, the respawn points, the 24/7 door).
7. The Pay 'n' Spray rail gap; the spray tag in Hoberman Park from an open angle.
8. The app's own map switching was not used. The engine CLI did the same calls.
9. Regional looks for Kiruna and Cochem (they use the north-east-US preset).
