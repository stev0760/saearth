# Spike 30: door walks and stairs, solid roofs, forecourts and pumps

Date: 2026-11-26 night. Lock Haven test map, stock 1.0 US exe. **Phase 1 only: offline.**
Nothing in this write-up was run in the game; every number is **measured** offline on
the built map (the same triangles that ship) or **read** from the code. What still
needs a look in game is listed at the end, with teleport places.

The owner's play-test of the spike 27 build (reports 80 to 92 in `local/reports/6`,
93 and 94 in `local/reports/7`) found railed walks across carriageways, straight
stairs three or four storeys up a facade, a tree trunk inside a stair, a porch roof the
player fell through, Pay 'n' Sprays on plain grass and fuel stations without pumps.
All fixes are general rules from the map data and the regional preset; nothing names
a place or a coordinate.

## A. Door walks and stairs

### Root causes (measured on the captured before build)

1. **Railed walks across the road (reports 80, 83, 84, 85, 92).** One bug. A long stair
   (spike 26) ends at its foot and then walks on to the nearest sidewalk, walk or
   carriageway edge (`streetscape._nearest_target`). That helper starts the walk with
   "a straight first metre" along the direction it is given, and the long stair passed
   the stair's whole last leg (`line[-1] - line[-2]`, 5 to 18 m long) instead of a unit
   direction. The "first metre" therefore jumped 5 to 18 m straight on, across the
   street, and the walk came back to the sidewalk on the near side. The stair planner
   then drew that whole line, with the long stair's rails on both sides, and nothing
   checked the walk part against the carriageway (only the stair part was). Traced for
   every report: report 81's door (building `gers:9c8f2751...`, 6.2 m over the
   ground) planned `[(1674.9, 258.0), (1675.4, 245.8), (1676.0, 233.5), (1675.5, 243.0)]`:
   foot at y 245.8, a jump to y 233.5 (the far side of the road at y 237.5), back to
   the sidewalk edge at y 243.0. Report 92 (`gers:0ff58f42...`, a house 30 m west of
   the road, not near the road at all) jumped 18.5 m across. Reports 84 and 85 are the
   same with a shorter jump, so the rails end in the near lane.
2. **Straight stairs three or four storeys up (reports 81, 82, 94).** By rule: spike 26
   allowed any long stair up to 8 m of drop at the door, straight out, with no limit
   on one run; and the stair kept descending with the ground beyond its foot, so the
   tallest door stair climbed 19.3 m (`long_rise` was tested against the drop at the
   door only). 395 door stairs had a straight run over 3 m.
3. **A tree in the stair (reports 93, 94).** The trunk is a mapped tree
   (`osm:node/6951980133`, model `sprucetree_hi`, rule `mapped`) at (1909.0, -459.7),
   on the 13.6 m straight stair of `gers:d1d10b4a...` (door 5.1 m up). The props stage
   runs after the streetscape, and its keep-outs were roads, footpaths, buildings,
   water, the airfield, rail beds and garages: stairs and door walks were none of
   them. Mapped trees have one position only, so nothing moved it.

### Rules (code: `generate/streetscape.py`, `generate/_facademesh.py`, `generate/buildings.py`)

- `_nearest_target` normalises its direction (the bug). 
- **A walk ends at the first sidewalk or kerb** (`_clip_at_street`): every door walk
  and the walk on from every stair is cut where it first reaches a kerbed sidewalk
  (0.2 m onto it, so the surfaces meet) or a drawn carriageway or junction surface (at
  its edge, found to 2 cm on the drawn road triangles, so the real drawn width and the
  junction fills count, not the graph width). It is then not extended past that end.
  A planned walk whose footprint (centre and both edges) still touches a carriageway
  anywhere but its last 0.3 m is refused.
- **Rails only on the stair:** handrails run where the stair has risers or stands more
  than 0.25 m over the ground, plus 0.1 m; the level walk on from a stair's foot has
  none, so no rail runs across a sidewalk. A stair (rails at its edges) keeps 0.1 m
  off a sidewalk.
- **Rise limit: one storey per straight run.** New preset key `street doors
  flight_rise=3.0` (the usual building-code limit between landings is 12 ft, 3.66 m;
  a storey here is about 3 m). A door up to 3 m over the ground gets the spike 26
  stair (straight, else turned along the wall). Higher, or when those do not fit: a
  stair that **switches back** in front of the building: a short landing at the door,
  flights of equal rise (at most 3 m) running along the wall, 1.5 m level landings
  between them, each flight 1.5 m further out (`_switchback`; the planner follows the
  designed profile through `_designed_ground`). Every layout must keep off buildings,
  carriageways and sidewalks, end on the ground, and pass the run check
  (`run_rise`: treads less than 1 m apart are one run) with the walk on included.
- **Door moved down instead:** new preset key `street doors move_rise=8`. A door more
  than 8 m over the ground in front of it, and every high door for which no stair
  layout fits, is drawn down its own wall at the ground (`facade_building(door_low=)`):
  the door bay is drawn over the walk-out storey at the ground in front of it, the bay
  at the floor keeps a window, and the drawn door (`DoorSpot`) stands at the ground,
  so the door walk is an ordinary level walk. The build finds the no-fit doors with a
  first door-walk pass and builds the building meshes again with those doors moved
  (`pipeline`, `streetglue.refused_high_doors`). Shop markers follow by themselves:
  they use the ground at the door unless a stair serves it.
- **Stairs and walks are keep-outs:** every stair, landing and door walk (mapped
  steps included) is a keep-out edge of its own width for the props (mapped trees,
  street trees, lamps, poles, furniture: they add their own carriageway margin, a tree
  1.5 m, furniture 0.4 m) and the forest stands, and circles 0.6 m wider for the
  parked vehicles (`Streetscape.keep_lines`, `streetglue.keep_edges`,
  `keep_obstacles`). A mapped tree on a stair is dropped; the stair stays.
- If nothing fits, the door gets no stair (and is then moved, above).

### The offline measure (in every build log: `stair measure: ...`)

`streetscape.measure_crossings`, independent of how the pieces were planned: it reads
the drawn streetscape triangles and the drawn road triangles. A steps, rail or walk
triangle counts as on a carriageway when the drawn road lies under its centre and
0.4 m round it; touching triangles (4 m cells) are one piece. Also: rail pieces over
a sidewalk's surface, door stairs with a straight run over the flight limit, and
placed objects (props by category, stand trees, parked vehicles) within 0.6 m of a
tread or rail triangle; and objects on forecourts.

Before and after, Lock Haven (**measured**: the before build is the code as it was,
`local/spikes/p30-before`; after is `local/spikes/p30-after1`; same flag set as
spikes 27 and 28, built offline into `local/spikes/`):

| | Before | After |
|---|---|---|
| Rail pieces on a carriageway | 165 | **0** |
| Steps pieces on a carriageway | 136 | **0** |
| Walk pieces on a carriageway | 94 | 7 (mapped footways, see below) |
| Rail pieces over a sidewalk | 691 | 10 |
| Door stairs with a straight run over 3 m | 395 | 5 (steepest 3.61 m) |
| Tallest door stair | 19.3 m in one run | 8.0 m, switching back |
| Trees on a stair or landing (props) | 103 | **0** |
| Street furniture on a stair or landing | 18 | **0** |
| Stand trees / parked vehicles on a stair | 0 / 0 | 0 / 0 |
| High doors (over 1.5 m): straight / turned / switchback | 844 / 81 / 0 | 440 / 110 / 260 |
| High doors with nothing (too high, no room) | 37 | **0** (156 doors moved down their wall instead) |
| Door walks / steps only | 2,991 / 161 | 3,068 / 217 |

The remaining 7 walk pieces on a carriageway are mapped footways (no door stair within
25 m of three of them; the others are walk-stage pieces, not door walks: a door walk
whose footprint touches a carriageway is refused). They were there before (the walk
stage carries a mapped walk to the road edge); not chased in this pass. The 10 rail
pieces over a sidewalk are door stairs whose rails reach a sidewalk's corner; the 5
runs over 3 m are short door walks whose steps continue down a slope.

Per report (**measured**; teleport places at the end):

| Report | What it was | What it gets now |
|---|---|---|
| 80, 81 | door 6.2 m up (`gers:9c8f2751`), stair + railed walk across the road | stair switching back in front of the building (runs of at most 2.4 m), walk ends at the near sidewalk; nothing on the road |
| 82 | door 6.2 m up (`gers:c7f0efe6`), 7.5 m straight stair, railed walk across the road | no stair fits: the door is drawn down its wall at the ground, ordinary walk to the sidewalk |
| 83 | door 2.4 m up (`gers:a8058d70`), rails over the sidewalk | straight stair (2.6 m run), rails stop at its foot |
| 84 | three doors 3.4 to 4.3 m up, rails into the lane | three switchback stairs (runs 1.7 to 2.1 m); nothing on the road |
| 85 | four doors 1.6 to 3.6 m up, rail posts in the road | three switchbacks and one turned stair; nothing on the road |
| 92 | house 30 m from the road (`gers:0ff58f42`), door 6 m up, a 49.6 m stair + walk across the road | door moved down its wall; ordinary walk |
| 93, 94 | mapped tree in a 13.6 m straight stair (`gers:d1d10b4a`, door 5.1 m up) | a switchback stair against the wall (runs of at most 2.6 m); the tree keeps its mapped place, now more than 0.6 m from any tread or rail (the stair moved, not the tree) |

## B. Solid roofs

Root cause (read, and measured in the before build): building collision was the walls
and a **flat lid at the eaves** for every roof. A pitched roof's slopes and gables
above the eaves had no collision (a player on a gabled roof stood inside it at eave
height; the collision maximum of a gabled house in the before build is its eave,
176.18 m, under a ridge at 177.60 m); porch roofs and awnings had none at all
(report 88: the player climbed onto a porch roof and fell through).

Rules:

- Pitched roofs (gabled and hipped) collide as drawn (`buildings.pitched_roof_collision`):
  the two roof planes out over the eaves overhang, the two gable triangles in the end
  walls (gabled) or the two hips (hipped): 6 triangles instead of the 2 of the flat
  lid. Flat roofs keep their flat top; canopies (slab roofs) keep top and bottom.
- Porch roofs: one sloped quad (2 triangles) in the building's collision.
- Business awnings (1.1 m deep, sloped): one quad each
  (`bizfronts.add_awning_collision`).
- Stand-ins (stock barns, churches, canopies, the Pay 'n' Spray, stock exteriors) keep
  the stock collision copied from the user's install: not changed, not checked here.
- Chimneys, parapets and soffits stay drawn only (a player walking on a flat roof
  passes through the parapet's top 0.5 to 0.9 m; left as it was).

**Measured** (building collision in the tile models, `building_meshes.collision`):
before 129,993 triangles, after 148,069 (+18,076, +13.9 %): pitched roofs about +4
triangles each, porch roofs +2 each, 38 awnings +2 each (76). The gabled house checked
in the before build now has its collision maximum at the ridge (177.60 m), not the
eave. Spike 28's face groups apply as before (every collision model over 80 faces has
them), so the extra faces are tested only near the player. Streetscape collision
112,994 to 112,948 (the long stairs' collision ramps changed shape, not count).

## C. Forecourts, driveways and fuel pumps

Root cause (read): there was no forecourt rule at all. The Pay 'n' Spray stand-in
garage kept an approach clear of footprints (spike 22) but nothing paved it; fuel
canopies were tried only between the door and the street at four setbacks and five
shifts, and a pick where the canopy did not fit got nothing (4 of 6).

Rules (`generate/forecourts.py`, `build/glue/forecourtglue.py`, data in
`data/services/stock-fronts.txt`):

- `forecourt <service> depth= width= drive=` lines mark drive-in services: Pay 'n'
  Spray, mod garage (10 x 12 m, 6 m drive), fuel station (16 x 20 m, 7 m drive), car
  dealer (10 x 16 m, 6 m drive). Every pick of those services gets one, at the stand-in
  garage's door side where one stands, else at the pick's door on the build's
  footprints.
- Pad: in front of the wall, `depth` out (less where the street is nearer) and
  `width` along it, narrowed in 2 m steps until it keeps 0.5 m from other footprints,
  stays off the carriageway and off other forecourts (at least the drive width, or the
  garage door's width).
- Driveway: straight out from the pad to the first drawn carriageway (the drawn road
  and junction triangles), 0.5 m onto it. A site whose street is more than 45 m away
  straight out, or whose driveway would cross another footprint, gets none (listed).
- Kerb cut: the sidewalk and its kerb are left out where a driveway (or a pad that
  reaches the road) crosses them (`_sidewalks`, outline densified to 0.5 m near
  forecourts); pad and driveway are drawn in asphalt, draped on the ground, with no
  grass scattered under them.
- Grade: grid nodes under pad and driveway (not under another footprint, not within
  3 m of a carriageway) are set to a straight line from the door's floor towards the
  road edge, at most 12 %. On the 12.5 m ground grid a pad covers few nodes, so on most
  sites the "grade" is the drape of the pad on the existing ground; the line matters
  only on larger pads.
- Fuel: the canopy and two pumps as before where the canopy fits; otherwise the pumps
  alone in a row on the pad (3.5 m apart, at the pad's middle depth, 1 m off the road
  and footprints). Canopies and pumps are now planned before the props.
- Keep-outs: pads, driveways, canopies and pumps are keep-out edges for props and
  forest stands and obstacle circles for parked vehicles.
- A teleport place per forecourt (`forecourt_<service>_<n>`, at the street end facing
  the building) is written into the places file.

| Lock Haven (**measured**) | Before | After |
|---|---|---|
| Pay 'n' Spray picks with a paved forecourt | 0 of 5 | 5 of 5 (4 with a separate driveway, 1 whose pad reaches the road) |
| Fuel picks with a paved forecourt | 0 of 6 | 5 of 6 (all pads reach the road) |
| Fuel picks with pumps | 2 of 6 (with canopy) | planned 6 of 6 (2 canopy and pumps, 4 pumps alone), **but not written in the after builds** (pipeline bug found in game, fixed in code, not rebuilt; see Phase 2) |
| Car dealer picks with a forecourt | 0 of 2 | 1 of 2 (with a 30 m driveway) |
| Mod garage picks with a forecourt | 0 of 3 | 3 of 3 (no garage is built for them yet; the pad only) |
| Kerb cut | 0 | 146 m of sidewalk left out under driveways and pads |
| Paved forecourt area | 0 | 1,847 m2 |
| Ground nodes graded | 0 | 11 |
| Trees, furniture, stand trees, parked vehicles on a forecourt | not measured | 0, 0, 0, 0 |

Not placed: one car dealer and one fuel pick where a building stands between the front
and the street (the fuel pick has its canopy and pumps all the same, by the canopy
rule). Props after the keep-outs: trees 5,120 to 5,023 (-97), lamps 1,434 to 1,435,
hydrants 36 to 35, stand trees 385,172 to 385,095 (-77).

## Cochem (the steep second test place, offline)

Built from the temporary library (`local/tmp-e2e/library`, recipe `cochem`, the spike 27
Cochem flags) into `local/spikes/p30-cochem`; the before code was not rebuilt there, so
the comparison is between the first after build (`p30-cochem.build.txt`) and the final
one with the mapped-steps rule (`p30-cochem2.build.txt`), **measured**:

| Cochem | First after build | Final |
|---|---|---|
| Rail / steps / walk pieces on a carriageway | 13 / 58 / 64 | 4 / **0** / 11 |
| Rails over a sidewalk | 68 | 40 |
| Door stairs with a straight run over 3 m | 2 (3.26 m) | 2 (3.26 m) |
| High doors: straight / turned / switchback / nothing | 108 / 73 / 127 / 3 | same |
| Doors moved down their wall | 352 | 352 |
| Objects on stairs / on forecourts | 0 / 0 | 0 / 0 |
| Forecourts | 9 of 9 drive-in picks | 9 of 9 |

Cochem showed one more cause, now a rule: **mapped steps** usually end on the road's
centre line (where the way joins the road), and the stair was drawn onto the road. A
mapped stair's ends are now cut where they reach a carriageway (at its edge) or a
sidewalk (0.2 m onto it) and are not extended past a cut end
(`streetscape._trim_ends_at_street`). The 4 rail pieces left are mapped steps whose
rails cross a road mid-way or stand at a junction corner (not chased); the 11 walk
pieces are mapped footways, as in Lock Haven. 3 doors keep nothing ("the stair would end
above the ground"): the first door pass served them, the second did not (why was not
chased; a second pass or moving them by the final outcome would close it). Lock Haven did not change with this
rule (final build `p30-after3`: the same counts as `p30-after1`).

## Costs

| Lock Haven (**measured**) | Before | After |
|---|---|---|
| Building collision triangles | 129,993 | 148,069 (+13.9 %) |
| Streetscape collision triangles | 112,994 | 112,948 |
| Streetscape drawn triangles | 612,140 | 518,138 (rails 173,044 to 98,764: no rails on level walks; steps 208,992 to 188,886) |
| Asphalt (forecourts and asphalt walks) | 5,120 | 5,436 |
| Placed props (trees) | 5,120 | 5,023 |
| Build time | 516 s | 692 to 807 s (other agents' builds ran at the same time; the door pass runs the streetscape twice and the building meshes twice, about 90 s more) |

No frame-rate measurement (offline phase). The roof collision adds faces where the
player can stand; spike 28 found the town's cost in collision tests, and the new faces
sit in face-grouped models, so a small cost is expected; to be measured in game.

## Determinism

Two full Lock Haven builds of the same code and inputs (`p30-after1`, `p30-after2`,
2,726 files, 800 MB) compared with `tools/spikes/outhash.py`: **SAME**.
The final code (with the mapped-steps rule) was built twice too (`p30-after3`,
`p30-after4`), but another agent's lived-in kit layer (`data/kit/`, `kit*.ipl`, `kit_*`
places, fences in the street models) landed in the shared tree between the two builds,
so they differ in 420 files by that work; that pair proves nothing either way. The
mapped-steps rule is a pure function of the same inputs (no randomness, sorted edges).

## Phase 2: in game (2026-11-27 morning)

Build `local/spikes/p30-after3` installed in `local/work-copy` with `workcopy spike`
(plugin kept as found, md5 70f41c58); unattended and muted through
`run_unattended.py`; shot lists `local/spikes/p30-phase2.shots.txt` and
`p30-phase2b.shots.txt` (written from the build's own layers by
`local/spikes/p30/shots.py`, `shots2.py`); pictures and logs in
`local/shots/p30-phase2/` and `local/shots/p30-phase2b/`. No crash in either run
(`RESULT: shots done`).

| Check | Result | Evidence (**seen** in pictures, **logged** by the plugin) |
|---|---|---|
| Reports 80/81: no walk across the road | **pass** | `r81_cam.png`: a switchback in front of the house, the walk ends at the sidewalk, nothing on the road |
| Report 82: moved door | **pass** | `r82_cam_moved_door.png`: the door bay at the ground in the walk-out storey, a walk to the sidewalk, windows above |
| Report 84: three stairs | **pass** | `r84_cam.png`: switchback, walk to the kerb, no rails in the lane |
| Report 85, 92 | pass (pictures) | `r85_cam.png`, `r92_cam_moved_door.png`, `place_p30_r85_stairs.png`, `place_p30_r92_stair.png` |
| Reports 93/94: tree in the stair | **pass** | `r93_cam_tree.png`: the trunk stands on the lawn in front of the stair, no longer in it; the stair now switches back against the wall |
| Gabled roof | **pass** | probe dropped 4 m over the ridge: player at z 47.91, i.e. standing at about 46.9 on the slope (eave 45.55, ridge 48.06; the old flat lid was at the eave); `roof_gabled.png` shows CJ standing on the shingles |
| Hipped roof | **pass** | player at z 46.44 (eave 42.90, top 46.31): on the slope; `roof_hipped.png` |
| Porch roof (report 88) | **pass** | probe over the porch roof's middle (`p30-phase2b`): player at z 43.57 over ground 39.5, on the roof; `porch_roof_centre.png` |
| Awning | **pass** | probe over an awning: player at z 41.97, the awning's middle at 40.97 (standing on it); `awning.png` |
| Kerb cut and driveway into a Pay 'n' Spray | **pass** | `drive spray_driveway` (a Landstalker at 5 m/s from the road over the kerb cut, 28 m up the driveway to 2 m from the door): four wheels down throughout, roll at most 2.5 degrees, vertical speed at most 0.15 m/s, arrived; `fc_pay_n_spray_*.png` show pad, driveway and the cut sidewalk |
| Walk up a switchback (report 81's stair) | **fail, fixed in code** | the player climbed the first flight from 41.4 to 44.8 m on the stairs collision, then at the first landing the ground below jumped to the terrain (41.6) and he dropped off (both runs, `sw_leg3.png`, `sw2_*` in the log). Cause (read): the landing had no collision: `add_stair` leaves out collision where the stair is "on the ground", and it compared with the planner's ground, which for a switchback is the raised design profile; and one collision quad spanned the turn. Fixed in `streetscape.add_stair` (real ground; collision split at every bend), with a unit test that fails on the old code (`test_switchback_landings_collide`). **Not re-checked in game** (needs a rebuild). |
| Fuel pumps | **fail, fixed in code** | no pumps or canopies in the after builds at all: the build log says "no fuel canopies" and no pump placement was written. My pipeline change planned the fuel sites early and then skipped the whole late fuel block, writing included. The plan-level counts above (6 of 6 with pumps) were never written. Fixed in `pipeline.py` (only the planning is skipped); **not rebuilt or re-checked**. Pictures `fc_fuel_station_*.png` show the paved pads without pumps. |
| Forecourt pads (all services) | pass (pictures) | `fc_*.png` |

Timing (`tools/spikes/benchmark.py run --world lock-haven --routes downtown,residential
--runs 3 --label p30-after3`, results in `local/bench/p30-after3/`; no fault in any
run), against the spike 29 baseline:

| Route | p30-after3 avg / 1% low | Spike 29 baseline avg / 1% low |
|---|---|---|
| downtown | 102.4 / 42.9 (runs 102.4, 105.2, 99.6) | 81.6 / 48.7 |
| residential | 106.8 / 46.9 (runs 105.8, 107.8, 106.8) | 92.3 / 59.7 |

Averages are higher and 1 % lows lower than the baseline. The two builds differ in much
more than the roof collision (p30-after3 has no later work such as the kit and safe
houses; the plugin is a newer one), so this does not isolate the +13.9 % collision; no
sign of a collision cost in the averages. A like-for-like A/B (the same build with and
without the roof collision) was not run.

At the end `n32g` was activated again as `lock-haven-pa` (`workcopy clean`, `engine
activate lock-haven-pa`): the map folder matches `local/hold-n32/n32g.hash.json`
(places and map ini beside the exe match it too), the plugin is unchanged (md5
70f41c58), `saearth-reports.txt` unchanged (94 lines, md5 71339d0e), 94 report pictures.
No save was made.

## What was verified offline, and what needs the game

Verified offline (measured): the counts above; that the report 81, 82, 92 and 93 doors
and trees now get what the tables say; unit tests on synthetic geometry
(`tests/test_streetscape.py`: the direction bug, walks ending at the sidewalk, no
piece on a carriageway, switchback with level landings, the measure, stair keep-outs;
`tests/test_forecourts.py`: pad, driveway, narrowing, refusals, grading, pumps alone,
determinism; `tests/test_facades.py`: pitched roof collision, porch roof collision,
door moved down its wall).

Needs a look in game (not seen):

- The player standing on a gabled roof, a hipped roof, a porch roof and an awning
  (and not falling through); cars over a kerb cut and up a driveway.
- A switchback stair walked from the street to the door (the collision ramps of
  consecutive flights and the level landings between them).
- A moved door: the door bay drawn over the walk-out storey reads as a door, the bay
  above keeps a window, the walk leads to it; a shop marker at a moved door works.
- Pumps alone on a pad (that the stock pump objects stand on the drape and explode).
- Pay 'n' Spray forecourts: the garage still works (drive in with stars, respray).

## Teleport places for the in-game check

Pinned on the library map `lock-haven-pa` (override log, layer `pinned_places`; the
next build writes them into `saearth-places.txt`; remove with `python tools/dev.py
engine pins remove lock-haven-pa <id>` after `engine pins list lock-haven-pa`):

| Pin | x, y | heading | What to look at |
|---|---|---|---|
| `p30_r80_r81_stair` | 1675.7, 236.4 | 0 | reports 80/81: no walk across the road; the door 6 m up |
| `p30_r82_stair` | 1425.9, 255.2 | 0 | report 82: the 7.5 m straight stair |
| `p30_r83_stair` | 1578.9, 264.4 | 21 | report 83: rails over the sidewalk |
| `p30_r84_stairs` | 2244.4, 946.7 | 0 | report 84: three stairs, rails into the lane |
| `p30_r85_stairs` | -296.3, -914.3 | 37 | report 85: rail posts in the road |
| `p30_r88_porch_roof` | -471.3, 200.1 | 241 | report 88: climb onto the porch roof |
| `p30_r92_stair` | -2152.3, 2962.1 | 14 | report 92: the walk across the road from a house 30 m away |
| `p30_r93_tree_on_stair` | 1908.7, -460.6 | 14 | reports 93/94: the tree in the stair; the stair to the upper door |

Written by every build with forecourts (`forecourt_<service>_<n>`, at the street end of
the forecourt, facing the building), Lock Haven:

| Place | x, y | heading | What is there |
|---|---|---|---|
| `forecourt_pay_n_spray_0` | 922.9, -630.2 | 172 | garage, pad and driveway (14 m to the street) |
| `forecourt_pay_n_spray_1` | -908.3, -981.5 | 305 | garage, 28 m driveway |
| `forecourt_pay_n_spray_2` | 333.3, 661.9 | 272 | garage, 23 m driveway |
| `forecourt_pay_n_spray_3` | -1853.4, -1781.9 | 258 | garage, pad to the street (4 m) |
| `forecourt_pay_n_spray_4` | 1752.6, -1211.9 | 33 | garage, 11 m driveway |
| `forecourt_fuel_station_0` | -915.9, -728.0 | 209 | pumps alone on the pad |
| `forecourt_fuel_station_1` | 1136.2, -717.8 | 265 | pumps alone |
| `forecourt_fuel_station_2` | -2421.0, -2555.7 | 210 | pumps alone |
| `forecourt_fuel_station_3` | 846.7, -668.5 | 172 | canopy and pumps |
| `forecourt_fuel_station_4` | -2275.6, -2427.8 | 28 | pumps alone |
| `forecourt_car_dealer_0` | -1943.7, -2109.8 | 64 | showroom pad and a 30 m driveway |
| `forecourt_mod_garage_0..2` | -1003.9, -808.4 / 576.9, -125.0 / -2346.5, -2449.6 | | pads only |

## Files

New: `engine/src/saearth/generate/forecourts.py`, `engine/src/saearth/build/glue/forecourtglue.py`,
`engine/tests/test_forecourts.py`, this write-up. Changed: `generate/streetscape.py`,
`generate/buildings.py`, `generate/_facademesh.py`, `generate/business.py`,
`generate/street_style.py`, `build/glue/streetglue.py`, `build/glue/bizfronts.py`,
`build/pipeline.py` (local edits), `data/presets/ne-us-small-town.txt` (`street doors
flight_rise= move_rise=`), `data/services/stock-fronts.txt` (`forecourt` lines),
`data/services/README.md`, `docs/dev-setup.md`, tests `test_streetscape.py`,
`test_facades.py`. Spike tooling (untracked): `local/spikes/p30/` (capture build,
measures, traces).

## Open questions for the owner

1. **Limits.** One straight run climbs at most 3 m (`flight_rise`), and a door more
   than 8 m over the street moves down its wall (`move_rise`); doors for which no stair
   fits move too. Lock Haven: 260 switchback stairs, 156 moved doors. Are a switchback
   in front of a house and a door drawn over the walk-out storey both acceptable, or
   should one of them win more often (for example move every door over one storey)?
2. **Moved doors** keep the window in the bay at the floor, so the building reads as
   entered from below. A door only 1 to 1.5 m below the floor (a few cases) overlaps
   the window bay above it; worth a look in game.
3. **Trees on stairs are dropped** (97 street and mapped trees; 77 stand trees). The
   brief allowed dropping or nudging; nudging a mapped tree off a stair is possible
   later if the count matters.
4. **Mod garages** get a forecourt pad but no garage building exists for that service
   yet (spike 20 builds only the Pay 'n' Spray). Keep the pad, or leave mod garage
   picks alone until their building exists?
5. Two drive-in picks got no forecourt because a building stands straight out from the
   front; a driveway round the side (to the nearest road edge) is possible but not
   built.
