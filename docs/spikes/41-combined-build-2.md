# Spike 41: the second combined build (spikes 38, 39 and 40 together)

Date: 2026-11-27. Map: Lock Haven. Code: commit `dbac1c5` (spikes 38 to 40 in `11ff14a`,
plus the game lane's two safe-house commits), plus the uncommitted changes listed under
"Changes made". Generator version 5, not bumped. Words used:

- **measured**: offline, on built files or the captured layers;
- **seen**: in a picture I looked at;
- **inferred**: my reading, not checked.

## Part 1 (offline)

Nothing was run in the game in part 1. Nothing was installed into the work copy, and
the plugin was not built. The game lane had the game and was editing `plugin/` and
`build/glue/houses.py`. I did not touch either.

### Result in short

- The three batches build together. The final build `d41c` is byte-identical to its
  twin `d41d`: 2,992 files, 846.3 MB.
- Every spike 36 audit holds or improves (table below).
  - Edge audit: 24,000 of 24,000 probes blocked.
  - Seams: rim -3.0 m, 0 m open.
  - No duplicate model id or name.
  - 0 kit overlaps and 0 signs in a keep-out.
  - Fuel measure: 0 pumps off their pad, at the door or on a walk.
  - Poles on a sidewalk: 1,164 to 0.
  - Turn-rounds: 0 probes blocked; 0 path sinks.
- One cross-batch conflict was found and fixed: spike 39's edge thicket ignored placed
  objects.
  - In the first look build `d41a`, 20 young trees stood within 1 m of a placed prop
    tree, and 53 within 3 m.
  - Fixed by a general rule plus a test: 0 within 3 m in `d41c`.
- One owner decision is folded in: no wooden fence on wooded edge where the thicket is
  planted. The invisible wall, roadblocks and the other barriers stay.
- The police decision was reverted to spike 40's data rule; no change was made for it
  (see "Owner decisions").
- Building pool, estimated: about **11,010 of 13,000** (c36f logged 10,567). Under the
  12,000 flag.
- Datum unchanged. The pickle datum is 134.0 and `floor_z` is 5.5, as in `c36f`, so
  spike 36 to 40 coordinates hold. The part 2 shot lists are generated from `d41c`
  itself.

### 1. Builds

Script: `local/spikes/d41/build.sh <label> [pickle]`. It runs the `c36f` command, which
is the spike 27 flag set plus `--safe-houses`, through `tools/spikes/realterrain.py`.
- Every default switch is left on. That includes the new ones: ring land cover, edge
  thicket, median open at the edge, speed boards, police by zone and side fuel pads.
- With a pickle path it captures the layers (spike 38's `capture.py`); without one it
  runs spike 36's `run.py`.
- Before and after each build it hashes every file under `engine/src`, `data`,
  `tools/spikes` and `recipes` (`treehash.sh`), and records `git status`.

    python tools/dev.py py <runner> recipes/lock-haven-pa.json --out local/spikes/<label> \
      --lod-col --lod-tiles "$(cat local/spikes/lod-tiles.txt)" --ring-km 20 --far-clip 22000 \
      --roads --water --buildings --props --surfaces --tree-lods --zones --parked --airfield \
      --rail-freight-only --rail-boxcars --rail-max-speed 12 \
      --shops ammu_nation,burger_shot,cluckin_bell,well_stacked_pizza,tattoo,gym,twenty_four_seven \
      --garages --safe-houses

| Build | What | Time | Result |
|---|---|---|---|
| `d41a` (pickle) + `d41b` | the committed tree as handed over (`11ff14a`), built at the same time | 1,278 s, 1,269 s | exit 0, no warning; `outhash.py`: **SAME** (2,992 files, 838.1 MB). First look only (see the caveat) |
| `d41c` (pickle) + `d41d` | after my changes (the fence decision and the thicket fix), built at the same time | 1,243 s, 1,228 s | exit 0, no warning; **SAME** (2,992 files, 846.3 MB). **The final build** |

**Caveat on the `d41a`/`d41b` pair.**
- The game lane committed `8fb9591` (11:32) and `dbac1c5` (11:34) during that pair.
  Both commits change `build/glue/houses.py`; the source hash before and after differs
  in that file only.
- Both builds ran at the same time from the same tree, so they still agree with each
  other. Which `houses.py` they used is not known (**inferred**: the one at start,
  imported with the pipeline).
- The `d41c`/`d41d` pair saw no change: source hash `f4af80a9` before and after both
  builds, and `git status` the same.

### 2. Audits, before (`c36f`) and after (`d41c`)

Scripts: `local/spikes/d41/audit_all.sh <label>` runs these, all read only:
- `tools/spikes/seams.py`
- `tools/spikes/edgeaudit.py`
- spike 36's `collide.py`
- spike 38's `audit.py` (c36f against d41c)
- `pools.py` (new)
- spike 40's `turnaudit.py` and `sinks.py`
- `conflicts.py` (new)
- folder size

Outputs are `local/spikes/d41/d41c.*`. The before column is spike 36's, re-measured on
`c36f` where marked.

| Audit | `c36f` (before) | `d41c` (after) |
|---|---|---|
| Seams (build log and `seams.py`) | rim -3.0 m, 0 m open; floor clearance 3.0 m, 100 % covered | rim -3.0 m, 0 m open; floor clearance 3.0 m, 100 % covered; ring 24,520 vertices (was 26,010) |
| Edge audit, written collision | 879 models, 1,184,375 faces; 24,000 of 24,000 blocked, 0 m open | 879 models, 1,167,937 faces (the wooded fence gone); **24,000 of 24,000 blocked, 0 m open** |
| Map edge, fence line by guard | edge_wood 21,012 m, edge_wall 925, gap 1,250, natural 812; walled 24,000 | edge_wood **5,975 m**, **thicket 15,038 m**, edge_wall 925, gap 1,250, natural 812; walled 24,000, unwalled 0 |
| Water exits (final collision) | 242 m trapped in 6 stretches, worst 124 m at (1933, 175); 0 of 30 bodies with no way out | the same: 242 m in 6 stretches, worst 124 m at (1933, 175); 0 of 30. Shore a player gets out on 35,764 to 35,768 m |
| Stairs on roads (stair measure) | 7 walk pieces on a carriageway (mapped footways), 10 rails over a sidewalk, 5 door stairs with a straight run over 3 m (steepest 3.61 m), 0 objects on stairs or forecourts | the same |
| Fuel (build log `fuel measure`, and spike 38's `audit.py` against d41c's pads) | 12 pumps, 2 canopies; by `audit.py`: 8 pumps and both canopies off their pad (spike 38 measured 4 against s38c's pads; here the pads are `d41c`'s, which include the two side pads and differ in place and size) | 10 pumps at 5 sites, 4 canopies (1 `cw2_garagecanopy`, 3 `cw_tscanopy01`); 0 off their pad, 0 in front of a door, 0 on a walk or sidewalk; 1 pick dropped (`osm:way/637896324`: no street off any side) |
| Kit overlaps (kit measure) | 3,510 objects and runs, 0 overlaps | 3,503, 0 overlaps |
| Poles on a kerbed sidewalk (`audit.py`) | 1,164 of 1,500 | **0** of 1,500 |
| Sign measure (posts in a keep-out) | 493 posts, 853 placements; none in a keep-out | 641 posts (28 speed, 300 name), 1,241 placements, 228 sign models; **none in a keep-out** |
| Duplicate ids and names (`collide.py`, every IDE gta.dat loads, stock included) | 0 / 0; gta.dat duplicates only the stock `SPLASH loadsc2` | 0 / 0; the same; gta.dat 78 lines; map defines 2,804 ids, gta.dat 5,835 |
| Close pairs of placed objects (< 1 m, `collide.py`) | signs/signs 184 (plates sharing a post), edge/edge 6 (gate bars on boxes), kit/signs 1, kit/props 1 (re-measured on `c36f`: the same two pairs) | signs/signs 307 (more plates share posts: speed and name plates), edge/edge 6, kit/signs 1, kit/props 1 (the same two pairs as `c36f`); 0 objects within 1.5 m of a house door, exit or sale sign |
| Free model ids | tiles 2,390 ids; 10,026 of 11,265 free left | tiles 2,395 ids; 10,020 of 11,264 left |
| Pointer nodes (build log estimate) | about 74,406 | about 74,648 (the plugin raises the pool to 140,000) |
| Turn-rounds (`turnaudit.py`) | 4, 11 and 8 probes hit (spike 40's measure) | 2 sites, 0 of 160 and 0 of 700 probes hit, 0 samples without a surface; the bridge pair has no turn-round |
| Path sinks (`sinks.py`) | 0 | 0 (5,123 vehicle nodes) |
| Stand trees / thicket | 382,036 / none | 385,012 stand trees and 20,173 young thicket trees (`d41a`: 382,036 and 16,492); 444 forest tiles |
| Folder size | 780 MB, 2,933 files | 846.3 MB, 2,992 files |
| Build time | `c36a`/`c36b` built together: 1,187 s, 1,190 s (`c36f` alone 1,260 s) | `d41c`/`d41d` built together: 1,243 s, 1,228 s (+4 %) |

**Why stands and thicket grew from `d41a` to `d41c` (measured).**
- The wooded edge lost its fence, and the fence's keep-out with it.
- The fence keep-out was a 2.4 m line at 8 m inside, which the stands treat like a road
  (2.5 m margin), so trees were kept out from about 4.3 to 11.7 m inside.
- Without it, stand trees between the wall line (3 m in) and 9.5 m went from 595 to
  2,633. The thicket gained the 9.5 to 11.7 m band: 16,492 to 20,173 trees, less the
  prop clearance.
- How well the thicket covers the edge that lost its fence (`gen41.py`, per 12.5 m
  segment of the 15,038 m, young trees in the 9.5 to 25.5 m strip): **175 m with no
  young tree, 588 m with fewer than 5**. These are mostly where the strip is blocked
  (roads, water, buildings) or at the tapered run ends. The barest stretch is 38 m on
  the south side, 5,650 to 5,688 m along, at about (2669, -3000). There is no fence and
  no thicket there: only the stand woods, if any, in front of the invisible wall. The
  rule is not changed; that is the owner's call (run A `thicket_barest`,
  `thicket_transition*`).
- 854 stand trees stand outside the wall line (0 to 3 m in) in both builds. This is
  older than this spike and cosmetic (**inferred**: no one can reach them).

### 3. The building pool

The game puts a placed instance in the dummy pool when its model has an entry in the
stock `object.dat`, and in the building pool otherwise. `pools.py` splits the map's text
IPLs that way (`d41c.pools.txt`).

| | `c36f` | `d41c` | Change |
|---|---|---|---|
| Building-pool instances of the map | 10,288 | 10,729 | +441 (road signs +388, props +46, terrain +5, fuel +2) |
| Dummy-pool instances of the map | 1,859 | 1,856 | -3 |

- `c36f` logged 10,567 building and 1,912 dummy at game init. So 279 buildings and 53
  dummies come from outside the map's IPLs (the slim base's stock lines and the game's
  own).
- Estimate for `d41c` (**inferred**, to be logged in part 2):
  - **building 10,567 + 441 = about 11,010 of 13,000 (85 %)**, under the 12,000 flag;
  - dummy about 1,909 of 2,500.
- The thicket and the stand trees live inside the tile forest models and add no
  instance. The 5 extra terrain records come from spike 39's belt models and splits.
- Margin left: about 1,990 buildings. A denser town (Cochem) or the per-tenant fronts
  of spike 38 will reach 12,000 first.

### 4. Collisions between the batches

`conflicts.py` reads the layers pickle and the folder. Results: `d41a.conflicts.txt`
(first look), `d41c.conflicts.txt` (final). It measures:
- thicket trees, and every other stand tree, against every IPL point instance (props,
  kit, signs, edge, fuel, pickups, sprays), the kit's fence and chain-link lines,
  road-sign posts and parked cars;
- speed boards against poles, kit fences, other posts and the edge;
- every forecourt pad against kit fences, kit objects, trees and other objects.

The turn-round links and the opened median are tested against the written collision,
which holds every trunk box (`turnaudit.py`).

| Pair | `d41a` (as handed over) | `d41c` (final) |
|---|---|---|
| **Thicket trees against placed objects** | **20 prop trees with a young tree within 1 m, 53 within 3 m** (all props: stock trees placed at wood edges, e.g. `Elmwee_hi` at (-1852.1, -2987.1), 0.98 m) | **0 within 3 m** |
| Thicket against kit fences, chain-link, poles, sign posts, parked cars | 0 | 0 |
| Thicket against turn-rounds and the opened median | turn-round probes 0 of 160 and 0 of 700 hit (the trunk boxes are in the tested collision); the arcs lie 55 to 70 m inside, the thicket 9.5 to 25.5 m | the same |
| Speed boards against poles, kit fences, the edge, the thicket | nearest pole 10.4 m, nearest kit fence 15.3 m, nearest edge 133 m, no thicket tree within 60 m; 0 sign posts within 1 m of any pole | the same |
| Speed boards against other posts | 6 boards within 3 m of another post. The closest: the 25 mph board at (136.4, -159.0) stands **0.55 m** from a separate street-name post at (136.7, -159.5), allowed by the sign stage's 0.3 m post margin. A plate about 0.6 m wide beside name blades may clip them | the same. Not changed: a look to check in game (run B `speednear_*`, all 6 from three sides) |
| Side fuel pads (2: `gers:08be0bc6` at (-894, -734), `osm:node/1769087785` at (-2430, -2572)) against kit fences, kit objects, trees | 0 fence samples, 0 kit objects, 0 trees, 0 other objects on any of the 14 pads | the same |
| Stand trees inside a kit fence | 2 (within 0.3 m more: 4), at (-1812.8, -510.5) and (2728.4, 688.9) | the same: older than this spike, not fixed (below) |

**The fix: the thicket keeps the stands' prop clearance.**
- `plan_stands` keeps `clear prop` (3 m) from every placed object it is given. Those
  are the props, the kit's objects and the sign posts (`kitglue.for_stands`,
  `roadsignglue.for_stands`).
- Spike 39's `plan_thicket` kept only 1.2 m from stand trees, so young trees grew into
  the stock wood-edge trees the props stage places in the same strip.
- Rule (`generate/thicket.py`): the thicket takes the same `occupied` points and keeps
  `style.clear.prop_m` from them. `build/glue/forest.py` passes them.
- Test: `test_edge_thicket.py::test_thicket_keeps_the_prop_clearance_from_placed_objects`.
  It checks for no young tree within `clear prop` of an occupied point, and the same
  trees as before when nothing is placed.

**Not fixed: 2 stand trees inside a back-lot fence.**
- This is older than this spike: stands and fences, not the three batches.
- The general fix would be to give the forest the kit's fences as keep-out edges. But
  the stands treat keep-out edges like roads (a 2.5 m margin), so every back-lot fence
  along a wood would lose a 5 m band of trees.
- That is a change to the stands' look and needs its own measure, so it is left for the
  coordinator.

### 5. Owner decisions folded in

**1. No wooden fence on wooded edge where the thicket is planted (done).**
- `mapedge.plan_edge(..., forest_fence=False)` gives a segment whose cover is forest
  the guard `thicket`: no fence run and no fence keep-out. It stays `walled`, so the
  invisible wall, the apron, the roadblocks and the gates are unchanged.
- `build/glue/forest.py::thicket_planned(opts)` is the switch. It needs `edge_thicket`,
  `stands`, `textures`, `props` and a `forest edge` line in the preset. The pipeline
  passes `forest_fence=not thicket_planned(opts)` through `edgeglue.plan`.
- With `--no-edge-thicket` the fence comes back.
- Lock Haven: 15,038 m of edge lose the fence; 5,975 m of open land keep `edge_wood`.
- The edge audit on the written collision: 24,000 of 24,000 blocked.
- Test: `test_mapedge.py::test_wooded_edge_without_fence_when_the_thicket_hides_it`
  covers:
  - no fence and no keep-out on wooded edge, the fence kept on open land;
  - every segment walled;
  - the wall audit closed.

**2. Police: reverted to spike 40's data rule.**
- The coordinator first asked for a `[police]` section in `saearth-map.ini` for a
  plugin hook. That was withdrawn the same hour: the owner wants stock behaviour.
- The rule is therefore spike 40's unchanged:
  - map.zon has the main-town rectangles at the city level and the rest of the core at
    the countryside level;
  - countryside means the ranger and the sheriff, and no ambulance or fire engine.
- I had written only tests for the section. They were removed before any engine change,
  and `test_policezones.py` is byte-identical to the commit.
- `d41c`'s map.zon is spike 40's: main town 12.2 km2 in 27 map zones.
- Decision 0013 (ring land cover) was accepted by the owner; the coordinator marked it.

### Changes made (not committed)

- `engine/src/saearth/generate/thicket.py`: the `occupied` argument and the prop
  clearance.
- `engine/src/saearth/build/glue/forest.py`: passes `occupied` to the thicket, and adds
  `thicket_planned`.
- `engine/src/saearth/generate/mapedge.py`: `forest_fence`, and the `thicket` guard.
- `engine/src/saearth/build/glue/edgeglue.py`: the `forest_fence` argument.
- `engine/src/saearth/build/pipeline.py`: one argument to `edgeglue.plan`.
- `engine/tests/test_edge_thicket.py`, `engine/tests/test_mapedge.py`: one test each.
- `python tools/dev.py check` passes: lint, format, mypy, 1,614 passed, 13 skipped.
- `GENERATOR_VERSION` was not bumped (5). The output changes for the same recipe: 871
  of 2,992 files differ between `d41a` and `d41c`. That is the coordinator's call.

### 6. Part 2: the in-game check list

The shot lists are in `local/spikes/d41/runs/`: `runA` to `runD.shots.txt`, written by
`local/spikes/d41/gen41.py` from `d41c`'s own files (`gen-notes.txt` lists what it
picked). Coordinates are in `d41c`'s game frame, which has the same datum as `c36f`.

Install `d41c` as a spike folder, then:

    bash tools/spikes/shoot.sh ... (or) python tools/dev.py py tools/spikes/run_unattended.py \
      --shots local/spikes/d41/runs/run<X>.shots.txt --label d41-run<X>
    python tools/dev.py py tools/spikes/benchmark.py run --world lock-haven --copy local/work-copy \
      --runs 3 --label d41

| # | Check | From | Run / lines | Pass when |
|---|---|---|---|---|
| 1 | Boot, pools, streaming | 36 | A `scripts boot`, log | building pool about 11,010 (flag over 12,000), dummy about 1,909, no FAULT |
| 2 | Thicket hides the edge, no fence in woods, the wall stops the player | 39, owner | A `thicket_south_*`, `thicket_north_*` (views from 15, 30, 60 m; a walk out to 5 m past the edge; rays), `thicket_barest` (38 m with no young tree, (2669, -3000)), `thicket_transition*` (wood to open on the south side at (-2562, -3000)) | leaves to eye height, no fence, the player held at the wall (3 m in) or by trunks, never out |
| 3 | The fence still on open land and built edge; closures | 34, 36 | A `place edge_fence_open/built/cliff/water`, `edge_motorway/main/minor` | the wooden fence and the wall look as in spike 36 |
| 4 | On foot past the edge; the apron | 36 open | A `foot_out`, `apron_probe`, `apron_stand`, `apron_cam` | put back from 3040; standing on the apron at 3010 (inside the plugin's 25 m margin), not falling |
| 5 | Boat at the wall in the water, and a swimmer | 36 open | A `boat_*` (west river crossing, start 195 m inside, water z 33.1), `swim_*` | the boat and the swimmer stopped at the wall, or put back; nothing out on the stock sea |
| 6 | Aircraft turn-round and the white frame | 36 open | A `heli_out`, then `heli_t1`, `t2`, `t4`, `t8` (pictures in the player's own view 1 to 8 s after) | turned round with the message; whether the frames after it are white, and for how long |
| 7 | Motorway traffic turns round | 40 | B `tr_east_*` (2850, -720), `tr_south_*` (-1900, -2880): `cars` every 20 s for 80 s, held 40 m above | speeds above 0, headings reversed near the arc, no queue, no driver out |
| 8 | Nothing stuck on the interchange link bridges | 40 | B `tr_bridges_*` (-2330, -2860) | no car standing at the outbound link's end |
| 9 | Speed boards | 40 | B `speed_<face>_<k>_at8/_at30/_back` (two of each value), `speednear_*` (the 6 boards within 3 m of another post, front, back, side), `place sign_speed` | SPEED / LIMIT / 25 readable, facing the traffic, not mirrored; the 65 mph boards readable at 30 m; no plate through a name blade at (136.4, -159.0) |
| 10 | Police in town | 40 | B `police_town` (142, -155), 2 stars, `cars` and `near` | city police car (596) and officers |
| 11 | Police in the country | 40 | B `police_country` (-138.9, 1117.5) on `osm:way/11870629`, 600 m outside every town box (police spawn on roads); then spike 40's woods spot `police_woods` (275, -2900) | ranger (599) and sheriff |
| 12 | Ambulance at a wreck outside town | 40, owner | B `wreck_country_*`: a car launched at the ground four times, then `cars` for 60 s; `wreck_town_*` the control | expected: no ambulance (416) or fire engine (407) outside town, as the stock countryside; one in town. Weak: whether the launches make a wreck the game reacts to is not known |
| 13 | Fuel pads, canopies, pumps | 38 | C `fuel_<pick>_wide/_close/_near`, and a car driven between pump and shop at the 3 front pads with pumps | `cw_tscanopy01` over the pumps (does it carry its own islands?), the side pads beside two shops with the garage canopy at (-894, -734), the lane drivable |
| 14 | No stray canopy where `c36f` had two | 38 | C `old_canopy_a/b` (1225, -869), (852, -629) | grass, no canopy |
| 15 | Poles behind the sidewalk | 38 | C `poles_main_day` (spike 36's picture 13 street), `place kit_poles` | poles behind the walk, not in yards |
| 16 | The moved doors of reports 81 and 93/94 | 38 | C `door_r81_a/b` (1679, 247), `door_r93_a/b` (1909, -460) | doors at the ground, no 6.7 m switchback; the mapped tree clear |
| 17 | A 3 to 5 m switchback walked up and down | 36 4a, 38 | C `sw_*`: the door of `gers:d9331422...` at (-9.3, -187.2), 3.01 m up, 14.8 m of stair, 12 waypoints; `swhi_*`: the tallest, `gers:4a52f8b1...` at (-1991.3, -579.7), 4.94 m up (at the new 5 m limit), 22.2 m, 18 waypoints | every step on the stair collision, at the door and back at the foot |
| 18 | The shopping centre and long shopfronts | 38 | C `mall_west`, `mall_west_wide`, `downtown_fronts` | retail walls, a door piece every 12 m, tenant boards about 6 m |
| 19 | Pay 'n' Spray and mod garage pads; the spray driveway | 38 | C `place forecourt_pay_n_spray_0..4`, `forecourt_mod_garage_0..2`, the spike 30 `spray_driveway` drive (from its own `probe drive_start`) | wider pads to the road, the drive arrives level |
| 20 | The verge notch (not fixed) | 38 | C `notch_r74` | unchanged, for the record |
| 21 | Far land: colour step, pale triangles, belt crowns, speckle, river, the whole ring | 39 | D `ridge_north_hi`, `ridge_south_hi`, `corner552`, `r92_day`, `river_east`, `far_centre_n/e/s/w` | as spike 39's table |
| 22 | Night | 31, 39 | D `r90_night`, `r92_night` (02:00) | ring dark, no glow |
| 23 | Frame rate and the one-second hitch | 36 open, 39 | `benchmark.py run --runs 3 --label d41`, all six routes | no fault; `forest_road` and `residential` against `c36`; whether a frame over 500 ms comes again (spike 36: 996 ms once, residential run 2) |

Spike 38's "any door 3 to 5 m up" is item 17. Its downtown shopfronts over 24 m are in
item 18. The scripts are written for the harness as it is; the run lines may need tuning
in part 2:
- the swim walk;
- the wreck launches;
- the fuel lane drive (`drive` starts 12 m out on the pad's axis, which may be on the
  street).

## Files

- Scripts (`local/spikes/d41/`):
  - `build.sh`, `treehash.sh`
  - `audit_all.sh`, `conflicts.py`, `pools.py`, `edgetrees.py`
  - `gen41.py`, `peek.py`, `peek2.py`
- Logs and results: `d41a`..`d41d.build.txt`, `*.time.txt`, `*.tree-*.txt`,
  `*.git-*.txt`, `d41a.hash.json`, `d41c.hash.json`, `d41c.seams.json`,
  `d41c.edgeaudit.json`, `d41c.collide.txt`, `d41c.s38audit.txt`, `d41c.pools.txt`,
  `d41c.turnaudit.json`, `d41c.sinks.txt`, `d41a.conflicts.txt`, `d41c.conflicts.txt`,
  `check1.txt`.
- Layers: `local/spikes/d41/d41a.pkl`, `d41c.pkl`.
- Builds: `local/spikes/d41a` to `d41d` (`d41c` to install).
- Part 2 shot lists: `local/spikes/d41/runs/`.

## Part 2 (in game), first session: the essentials before the owner's play

Date: 2026-11-27, 12:05 to 12:40. Build `d41c` (fingerprint `d6b0e45e712a7d2c`),
installed as a spike folder (`python tools/dev.py workcopy spike d41c --no-launch`).
- The engine CLI `install` takes a library map id only, not a harness folder.
- Plugin md5 `38a326f8`, the same as `plugin/build/saearth.asi` from the committed
  sources; not rebuilt.

Two launches, both muted through `tools/spikes/run_unattended.py`. No `gta_sa.exe` was
running before either. Neither used `report` or `ahead`.

After a change of order from the owner (he plays the build himself before 14:30), only
the essentials were run. Then the work copy was handed over. Everything else on the
check list waits for the owner's session to end.

### What was run

| Run | List | Result |
|---|---|---|
| A | `local/spikes/d41/runs/runA.shots.txt` | boots, plays; 0 FAULT. The harness **timed out** (550 s) on the north thicket's `rays` line (after the walk); the game was closed by the harness, not crashed. The rest of run A is `runA2.shots.txt` |
| E | `runE.shots.txt` (spike 37 run 13 on this build) | shots done, 0 FAULT: garage house bought, a released car stored, suite bought, **saved** |

### Results

- **Pools at game init (logged, both runs):**
  - building 11,008 of 13,000: the offline estimate was 11,010, c36f logged 10,567;
  - dummy 1,909 of 2,500 (estimate 1,909);
  - colmodel 4,825 of 10,150;
  - pointer nodes 77,155 of 140,000 single, 2,089 of 3,200 double;
  - txd 3,705 of 5,000.

  The building pool is 85 %, under the 12,000 flag, with about 1,990 left.
- **Streaming (logged):** 120 to 135 MB of 384 at the thicket spots. In the woods with
  every stand-in loaded: 2,119 draws and 1.57 M triangles at the thicket foot.
- **Saving is on in this build.** The build log says "saving on"; `saearth-map.ini`
  has a `[saves]` section for `lock-haven-pa` / `d6b0e45e712a7d2c`. The plugin logged
  `saves: gate open (...\saearth-saves\lock-haven-pa\d6b0e45e712a7d2c\GTASAsf)`.
- **Save at a safe house: pass.**
  - Bought the suite (`sh6cea9d8460`) and walked to its save spot: "Save Successful"
    (`local/shots/d41-runE/save_done.png`).
  - The save landed as `saearth-saves/lock-haven-pa/d6b0e45e712a7d2c/GTASAsf2.b`
    (202,752 bytes, 12:30). The save's own call reached the plugin's user-folder
    function (`0x61907A`).
- **Garage: pass (stored).** In the garage house `sh991f219644` a released Hotring was
  driven fully into the box and the player walked out. The hide-out logged
  `door=0 ... stored=494,0,0,0`.
- **Documents untouched.** `Documents\GTA San Andreas User Files` is identical before
  and after (`local/hold-41/docs-before.txt`, `docs-after-runE.txt`), and identical to
  spike 37's listing. The owner's `saearth-reports.txt` (md5 `71339d0e`) and the 94
  files in `saearth-reports/` are unchanged.
- **The thicket, first look (seen, run A).**
  - No fence in the wooded edge views (`thicket_south_from30`, `thicket_north_from30`).
  - The stand woods run on towards the edge.
  - The south walk stopped 37 m inside the edge at (275.2, -2963.0), before the
    thicket strip, against what the rays show is the ground slope or a trunk. So the
    walk does not prove the wall.
  - The thicket's low foliage is not clearly visible from 30 m in these pictures:
    **inferred**, needs the closer views of `runA2`.
  - The "Respect" stock help box shows in some pictures (as in spike 36).

### State handed over (12:40)

- Active map: `d41c` as `modloader/saearth-spike-d41c`, the only map folder in
  modloader besides `saearth-base`. Its `saearth-map.ini` (md5 `68eac83a`) and
  `saearth-places.txt` (md5 `ddafef4c`) are beside the exe.
- Plugin md5 `38a326f8`.
- No game running.
- No `saearth-autostart`, `saearth-shots.txt`, `saearth-noedge` or `saearth-menuload`.
  The harness's `saearth-shots/` picture folder was moved to
  `local/hold-41/harness-files/`.
- The test save and the "older builds told" marker were moved out of
  `saearth-saves/lock-haven-pa/d6b0e45e712a7d2c/` to
  `local/hold-41/test-saves-d6b0e45e712a7d2c/`, so the owner starts clean. Older
  builds' save folders are kept. The "This map was rebuilt" help box will show once.
- Waiting for the owner's session to end:
  - the start-up menu load (`runE2`);
  - the rest of run A (`runA2`), runs B, C and D;
  - a haircut or clothes purchase;
  - the benchmark.

  The haircut or clothes purchase needs a build with clothes shops and barbers, which
  the c36f flag set leaves out. That build is `d41s`: the `d41c` flags plus
  `clothes_shop,barber`, built offline from the same tree.

## Part 2, second session: new plugin, edge and water, police, far land

Date: 2026-11-27, 15:40 to 16:40, after the owner's play.
- Build `d41c` as before (spike folder `saearth-spike-d41c`, active).
- Plugin `plugin/build/saearth.asi` md5 `0872557f`, committed sources with the dummy pool
  raised (spike 45). Installed and used for every run below.
- Four launches, muted through the harness. There was no `gta_sa.exe` running before
  any of them.
- The Redefine Controls crash found before these runs is in
  `docs/spikes/48-redefine-controls-crash.md`.

### The new plugin (pass)

- **Logged:** `limits: pointer node pool 140000 (stock 70000), dummy pool 4000 (stock
  2500), visible entity and stand-in lists 4000 each (stock 1000)`.
- Pools at game init are as before, with the dummy pool's size: building 11,008 of
  13,000, dummy 1,909 of **4,000**, colmodel 4,825, pointer nodes 77,155 of 140,000,
  txd 3,705.
- 0 FAULT in all four runs.

### Run A2, and A3 at full resolution

A2 ran at 320 x 240: the menu tests of spike 48 had left the video mode index 1 in
`saearth-user\gta_sa.set`. The owner's own settings were put back (md5 `4726bc2b`,
spike 48). A3 repeated A2's picture and water items at 1280 x 720.

| Item | Result | Evidence |
|---|---|---|
| Fence on open, built, cliff and water edge; closures | pictures taken (A2, low resolution); the fence on open land is seen in A3 `thicket_transition` | `d41-runA2/place_edge_*`, `d41-runA3/thicket_transition.png` |
| On foot past the edge | **pass**: `out of bounds at (3040.0, -1000.0) on foot put back at the last safe place (2880.0, -1000.0)` | A2 log |
| The apron past the wall | **pass**: standing at (3010, -1000) for 5 s at z 32.6, not falling (spike 36 open item) | A2 `apron_stand` |
| Boat at the wall in the water (spike 36 open item) | **pass**: a Dinghy driven west at 8 m/s on the river crossing stopped at x -2994.4, 2.6 m short of the wall line, and reared up against it. Health 100, nothing got out (`d41-runA3/boat_wall_slow.png`). In A2 the harness pushed it at 15 m/s for 19 s; it was held under the water at the wall and the player drowned (harness artifact) | A2, A3 logs |
| Swimmer at the wall | **not exercised**: the walk command does not move a swimming player; it stayed at (-2975, -1600) for 20 s | A3 |
| Aircraft turn-round | **pass**: `aircraft at (3150, 0, 244) turned round to (2880, 0), heading 90` with the message | A2, A3 |
| The white frame after it (spike 36 open item) | **seen again, under a second**: the picture at the turn-round is all white with the HUD (`d41-runA3/heli_out.png`). One second later the view is normal, with a bright haze patch over the ground below (`heli_t1.png`), and normal at 2, 4 and 8 s. Cause not known | A3 |
| Barest wooded stretch, no fence (38 m with no young tree, (2669, -3000)) | **look problem**: open woods to the edge, no fence. **Two pale flat panels float about a metre over the slope near the edge** (`d41-runA3/thicket_barest.png`). Not identified; inferred to be short fence pieces or edge objects. To look into | A3 |
| Wood/open transition ((-2562, -3000)) | the fence starts where the open land starts; beyond it, the ring's crowns stand as big flat dark green shapes close to the edge | A3 `thicket_transition*.png` |

### Run B2: police by zone, ambulance

| Item | Result | Evidence |
|---|---|---|
| Town, 2 stars at (142, -155) | the zone level is 1 (city). In 30 s only police bikes (523, two) came within 150 m, no ranger. City police: **pass**; the city car 596 was not caught in that window | `cars police_town_1/2` |
| Country road at (-139, 1118), outside every town box by 600 m | level 0 (Woodward Township). A **ranger (599)** came within 150 m in both samples: **pass** | `cars police_country_1/2` |
| Woods at (275, -2900) | level 0; no vehicle within 200 m in 20 s (no road there) | `cars police_woods_1` |
| Ambulance at a wreck outside town | **not exercised**: the launched car killed the player on the first hit, and the player woke at the hospital in town (524, -76), so the watch was in town. The same happened to the town control | B2 log |

Police officers (peds) were not counted: the `cars` command lists vehicles only.

### Run D: far land and night

| Shot | Seen |
|---|---|
| `ridge_north_hi` | far woods follow the map's woods; the colour step at the core edge is mild. **Two pale flat triangles** remain in the canopy beyond the core (fault (b) of spike 39 reduced, not gone) |
| `ridge_south_hi` | even canopy texture, no repeating speckle seen (fault (d): pass) |
| `corner552` | belt crowns still blocky, some **near-black crowns** among them, and a whitish haze patch (fault (c): not fixed in game) |
| `river_east` | the river ends in a jagged edge where the core ends. Beyond it the ring shows open field with scattered crown clumps; **no water tint seen** (spike 39's river in the ring: not seen) |
| `far_centre_n/e/s/w` | the whole ring against the core, no sky strips |
| `r90_night`, `r92_night` (02:00) | ring and ground dark, no glow: pass. The pale-blue box of spike 31 at the rail yard is still there |

### State after the second session (16:40)

- Active: `d41c` (`modloader/saearth-spike-d41c`), `saearth-map.ini` md5 `68eac83a`,
  `saearth-places.txt` md5 `ddafef4c`.
- Plugin md5 `0872557f` (committed sources).
- No game running. No harness or test files: `saearth-menukeys`, `saearth-dumpcode` and
  the `saearth-shots` folder were moved to `local/hold-48/`.
- `wshps.asi`, `GInputSA.asi` and `GInputSA.ini` are as in the owner's install (md5
  `4d24429c`, `d2d20ee0`, `e12d633e`).
- `saearth-user\gta_sa.set` is the owner's own settings file (md5 `4726bc2b`, the same
  as his Documents copy).
- `saearth-reports.txt` (112 lines, md5 `c6001f3d`) and `saearth-reports/` (112 files)
  are unchanged.
- The owner's saves in `saearth-saves/lock-haven-pa/d6b0e45e712a7d2c/` are unchanged
  (listing before and after).
- Documents is unchanged.

Still to do on the next build (as the coordinator asked):
- signs, junctions and fuel;
- the save, the start-up menu load, a haircut or clothes purchase;
- the benchmark;
- the swimmer at the wall and the ambulance test, both with a better harness method.
