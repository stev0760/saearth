# Spike 12: zones and place names, parked vehicles, the airfield, lights without a lamp

Date: 2026-11-24. Result: works in game. Place names from the map data show on screen,
the whole-map name is "Lock Haven", and no stock zone name is left in the core. Parked
vehicles appear: cars in car parks, Dodos on the apron, fire engines, police cars, an
ambulance, a helicopter on the hospital pad and a dinghy at the slipway. Generators in
a text placement file are lost on a second new game, so the build now has the script
make them, and they survive. The airfield is flat paved ground you can drive on.

All runs were unattended and muted, through `tools/spikes/shoot.sh`, and each was
started only after `tasklist` showed no `gta_sa.exe` (the owner's game was never
running). Labels: `zp1`, `zp2`, `zp3`, `final`, all in `local/shots/<label>/`.

    bash tools/spikes/shoot.sh realterrain <label> --lod-col --lod-tiles "$(cat local/spikes/lod-tiles.txt)" \
        --ring-km 20 --far-clip 22000 --roads --water --buildings --props --surfaces --tree-lods \
        --zones --parked --shots core,zones,airfield,parked,signals,restart

## What was built

### Zones (`--zones`)

- Wired as the integration note in `research/zones-and-names.md` says. One plan gives
  `data/info.zon`, `data/map.zon` (one map zone over the core at the Los Santos level),
  `text/saearth_zones.fxt` and the `0767` lines in `main.scm`. The population types
  are the generator's stock ones; no popcycle was written.
- `generate.zones.build_zones(..., min_named_cells=MIN_NAMED_CELLS, nested=True)`:
  - `min_named_cells`: the smallest named area that gets a zone, in 50 m cells. Named
    areas that qualify are kept through folding (`_fold_small(..., keep, keep_cells)`)
    and through grid coarsening (`_coarsen(..., keep)`: a named label takes a block it
    covers at least `NAMED_BLOCK_SHARE` = 0.5 of).
  - `nested`: boxes may lie inside larger boxes. The game takes the smallest box that
    holds a point (width plus height; the earlier of two the same size), so a patch is
    cut with its holes filled and the enclosed patches get smaller boxes on top
    (`_nested_cover`). Every cell is checked against the labels with the game's rule
    (`_winners`); a patch whose box would win wrongly is cut exactly instead. Boxes
    are listed smallest first. `nested=False` gives the old exact tiling.
- `generate.zones.choose_min_named_cells(places, land, water, *, choices=(2, 3, 4, 5,
  6, 8), budget=DEFAULT_BUDGET, **kwargs) -> (ZonePlan, tuple[NamedSweep, ...])`: the
  smallest minimum that still fits the budget on the grid the default gets, keeping
  the larger of two minimums that give the same names.
- District IDs (`zone:osm:relation/...`, `zone:invented:downtown`) are unchanged and
  stable, for hand edits later. Labels and text keys are per build, as before.

Lock Haven, sweep on the build's data (budget 350 of 379, so at least 29 spare):

| Minimum (cells) | Boxes | Grid | Names |
|---|---|---|---|
| 8 (the old default) | 329 | 100 m | 36 |
| 6 | 331 | 100 m | 39 |
| 5 | 335 | 100 m | 41 |
| 4 | 337 | 100 m | 43 |
| 3 | 338 | 100 m | 43 |
| 2 (chosen) | 340 | 100 m | 44 |

Chosen: 2 cells (0.5 ha), 340 boxes, 39 spare. Names gained over the default:
Fairview Cemetery, Flemington Park, Hammermill Park, Harmon Field, Lock Haven
Catholic School, Lock Haven Memorial Park, Robb Elementary School, William McCollum
Field. None lost. Still too small: Triangle Park, Veterans Park, the YMCA. Without
nesting the old cutter needed 348 boxes for the 8-cell minimum and any lower minimum
pushed the grid to 150 m, where names are lost; the nested cover is what makes room.
The 50 m grid still needs more than 350 boxes.

### Parked vehicles (`--parked`)

- `generate.vehicles` keeps names, ids, kinds and weights only. Sizes come from the
  install at build time: `read_vehicle_sizes(install, names) -> dict[str,
  VehicleSize]` reads the collision embedded in each vehicle `.dff` of
  `models/gta3.img` (`embedded_collision_size(dff_bytes)`). A model without one takes
  `DEFAULT_SIZES[kind]`, round estimates of our own. `sized_kinds(sizes)` gives the
  table with sizes; `decide_parking(..., sizes=None)` takes the mapping. Tests use
  synthetic sizes only; the measured radius table was taken out of
  `research/parked-vehicles.md`. Lock Haven: sizes read for 26 of 26 models.
- Plan as in the research: 450 generators (lot 371, dealer 36, driveway 14,
  industrial 13, fire 6, airfield 3 Dodos, police 2, ambulance 2, helipad 1 Maverick,
  boats 1 dinghy, space 1).
- Two routes:
  - `--parked-ipl`: one text IPL `parked.ipl` with the `cars` section, listed in
    gta.dat (the integration note's route).
  - default: the script. `scm.minimal.CarGenerator(x, y, z, heading_deg, model_id=-1,
    colour1=-1, colour2=-1, force_spawn=False, alarm=0, door_lock=0)` and
    `build_minimal_scm(..., car_generators=...)` write `014B` (create, handle into
    global 20) and `014C handle 101` (on for ever) per generator, the way the stock
    script does (stock bytes checked: heading in degrees, `014C ... 101`). The opcode
    has no argument for the "ignore the parked-car population limit" flag, so the
    runtime plugin sets it on every generator in use as a guard
    (`LetGeneratorsIgnoreThePopulationLimit`); in game it was already set (below).

### Airfield (`--airfield`, implied by `--parked`)

`generate.airfield` (new):

- `grade_airfield(heights, spacing, origin, surface, *, blend_m=15.0) ->
  AirfieldGrade`: runways a straight profile between the median ground over 60 m at
  each end; areas (aprons, helipads) one level, the runway's height where a runway runs
  into one, else the median ground inside; taxiways the ground smoothed over 100 m,
  pinned to the runway or apron level where they run onto one, the pin fading over
  60 m. Grid nodes at the corners of every cell a feature touches take the target
  (runways over areas over taxiways), and the grid blends back over 15 m. Run once
  before road grading and once after it, so roads grade onto the airfield level and
  the airfield wins inside its footprint.
- `airfield_meshes(grade, heights, *, lift=0.05) -> AirfieldMeshes`: paved strips and
  areas draped on the final terrain exactly like roads (`_roaddrape.drape_piece`),
  road coloured, no markings or kerbs; they join the tile's road parts, so collision
  gets the road surface. Grass and other unpaved strips are graded only.
- `keep_out_lines`, `keep_out_edges`, `keep_out_graph`: strips and areas as keep-outs.
  `decide_props(..., keep_out=...)` keeps trees and furniture off them; canopy posts
  and the buildings-on-road check see them; `surfaces.ground_layers(...,
  paved_rings=paved_rings(surface))` marks paved airfield cells. They are never road
  edges: no path nodes, lamps or signals.

Lock Haven: 9 strips (runway 09L/27R paved, 1155 x 23 m, rising 0.39 m end to end;
runway 09R/27L grass, 670 x 30 m, graded only; 7 taxiways), 2 areas (apron and the
hospital helipad, both at their median ground). 1319 grid nodes moved, up to +2.4 m
and -5.7 m; the cuts are building bumps in the surface model (hangars) inside the
apron. Largest taxiway-to-runway step before pinning 0.12 m. 3752 mesh triangles.
3 buildings (hangars) touch the airfield keep-out.

### Traffic lights without a lamp

`generate.props`: each approach tries, in order, the usual kerb at the stop line and
further back (two more distances, 10 and 14 m beyond the first), the other kerb with
the short-arm model, then the far side of the junction with the long-arm model, all
with the same heading (so the same phase: the game's phase windows are symmetric under
a half turn). A spot must also keep `SIGNAL_OTHER_CLEAR_M` (2 m) beyond any carriageway
that runs along the approach other than its own road (the approach and what it
continues from, followed back through plain joints up to 40 m), so a light does not
stand in a narrow strip between two queues. An approach whose light is not placed for
any reason is left out of `PropPlan.signal_phases`, so the path files leave it unlit.
`SegmentIndex.clearance_except` was added for the check.

| | Before (spike 10) | Now |
|---|---|---|
| Signalled approaches | 66 | 66 |
| Lights placed | 56 | 61 (58 usual side, 3 other kerb, 1 far side; 1 lost to a clash) |
| Lit approaches in the path files | 66 | 61 (60 lit navi nodes) |
| Approaches lit without a light | 10 | 0 |
| Approaches left unlit (no legal spot) | 0 | 4 (all four tried a footpath; 2 a carriageway, 1 another queue) |

The report check "light vs nearest parallel lit navi node" gives 60 same phase, 1 other
phase (that light stands near another approach's stop node).

### Shots and the harness

- `realterrain.py --shots core,zones,...` (default `core`, or `all`): groups core, far,
  roads, drape, water, buildings, props, signals, ground, zones, airfield, parked,
  restart. `run_unattended.py` takes its timeout from the shot list
  (`shots_timeout`) when none is given; `shoot.sh` no longer passes 300 s and keeps
  the build log in `local/spikes/realterrain.build.txt`. The harness no longer stops
  when the log is momentarily locked by the game.
- Plugin (rebuilt with `dev.py plugin --install`):
  - status lines carry `zonekey=`, `zonename=` (the text the game has for the key) and
    `hudzone=` (the name the HUD holds);
  - the log has `text SAN_AND=` and the generator counts at every game start;
  - every camera shot logs the vehicles within 60 m of its look point (model,
    created-by, distance, heading, height);
  - new commands: `hud 0|1`, `cars <name> <radius> [x y]`, `gens` (every generator in
    range spawns now, as after a start or a respawn), `newgame` (a second new game the
    way the menu does it), `zonescan <step>`;
  - with a `newgame` line in the list, the first game is started the way the menu
    starts one, so the second takes the exe's ordinary restart path.

## What was seen in game

### Zones (`zp1`, `zp2`, `zp3`)

- `modloader.log`: "Installing file ...\data\info.zon", "...\data\map.zon",
  "...\text\saearth_zones.fxt", and "Loading custom scene" for both zone files. The
  ModLoader override of the `.zon` files works; the fallback was not needed.
- `text SAN_AND="Lock Haven"` at game start: the FXT entry replaces the stock whole-map
  name. At (3040, 0), outside every box, the game reports zone `SAN_AND`, name "Lock
  Haven", level 0, and the HUD shows "Lock Haven".
- `zonescan 100`: all 3600 points of a 100 m grid over the core lie in our `SZ` boxes,
  none elsewhere, 44 distinct names, every one of ours. No stock zone name anywhere
  in the core.
- Teleports into the largest box of each kind, HUD on, 5 s each (`zp3`): campus
  "Commonwealth University", countryside "Woodward Township", downtown "Downtown Lock
  Haven", industrial "First Quality Tissue LLC", park "Highland Cemetery",
  residential "Castanea", water "W. Susquehanna River". The game's zone, its name and
  the HUD's name agree each time, level 1 everywhere in the core. The name shows in
  the stock gothic font at the bottom right (pictures `zone_*.png` in `zp1`; `zp3`
  for the park).
- With 2 s per point (`zp1`) the HUD skipped three names: it does not start a new name
  while the last is still fading. A player walking from one zone to the next sees
  every name.
- Not checked: police and emergency vehicle models by level (no police car was
  watched in traffic); zone population types beyond the script having run (no crash
  with 340 `0767` lines, so every label was found).

### Parked vehicles

Counts of vehicles within 60 m of each place (`cars` lines; created-by 3 = parked):

| Place | Ring spawn, player 150 m away (`zp3`) | After `gens`, player 45 m away (`zp3`) |
|---|---|---|
| Apron (2549, -55) | 2 Dodos (593) | 2 Dodos (the third stands 70 m out) |
| Biggest car park (-2589, -2442) | 1 car | 9 parked cars (401, 507, 551, 496, 581 ...) |
| Fire station (-1764, -1617) | fire engine (407) | fire engine |
| Slipway (1104, 207) | dinghy (473) | dinghy, and a car |
| Hospital pad (-1686, -626) | Maverick (487) | Maverick and 4 cars |
| University police (-1002, 232) | police car (599) | 2 police cars (599) |
| Ambulance station (-1674, -714) | ambulance (416) and a car | ambulance and 2 cars |

- The special places (flags 3, force spawn) were there at once. Ordinary cars appear in
  the 140 to 160 m ring as the research says, and all at once after a start or a
  respawn (`gens`). Pictures: Dodos on the apron, nose toward the taxiway
  (`zp3/parked_airfield.png`, `apron_above.png`); cars standing level in the car park
  rows at sensible angles, among them motorbikes (the random generator picks any
  vehicle the zone has loaded) (`zp3/parked_lot.png`); the fire engine beside its
  station; the dinghy on the river by the slipway; the Maverick on the paved helipad
  (`zp3/parked_helipad.png`).
- One police car stands 5.6 m below the other: the two spots are on different
  terraces of the campus hillside (inferred from the terrain, not looked at).
- **Second new game.** `zp2` (text IPL): 450 generators before, **0 after** the
  restart; nothing on the apron. `zp3` (script route): 450 before and **450 after**,
  a Dodo on the apron after the restart. So the IPL route fails on a restart and the
  script route is the default. With the IPL route the generators also go into a save
  (not tested).
- `final` run (core and restart groups only; this build is the one left installed):
  at game start and after a second new game, `generators used=450 on=450
  fixed_model=28 force_spawn=15 ignore_limit=450`. The script-made generators carry
  the ignore-population-limit flag already (the plugin's patch never had one to
  change, in `zp3` or `final`), so the comment that the script cannot set it is the
  research's reading, not what the 1.0 exe does; the patch stays as a guard.
- Vehicle pool: 2 to 24 of 110 in use at these places, traffic included.

### Airfield (`zp1`, `zp3`)

- Along runway 09L/27R at eye height: one even grey strip to the far end, grass beside
  it, no step (`runway_along.png`); from the side and above, taxiways and the apron
  join it flush (`runway_side.png`, `apron_above.png`).
- A car created on the runway (`vehicle 400`) sat level on it: player at z 35.3 on
  ground 34.4 (`runway_car_held.png`). A probe dropped at mid-runway landed on it.
  Not driven: nobody at the controls.
- Thin bright slivers show along the far edge of the apron in `apron_above.png`, as at
  some tile seams elsewhere (known problem, not new).

### Lights (`zp3`)

`signal0_t0` to `t8`: cars queue at the lights and go when their phase turns green
(up to 3 cars held by a light, 18 to 21 m from the junction centre; none held while
the other phase is red and theirs green). At this, the busiest junction, the light of the
left of two approach carriageways still stands at the mouth of the strip between them
(`signal0_t3.png`): the two carriageways diverge there by more than 30 degrees, so the
new rule does not treat them as one pair. It stands on grass, not on the tarmac.

### Frame rate and pools

- Pools at game start (every run): colmodel 3780/10150, building 6864/13000, dummy
  1621/2500, ptrsingle 38001/70000, ptrdouble 1764/3200, entryinfo 4/500; after the
  shots in `zp3`: colmodel 3855, vehicle 3/110, ptrdouble 1773, entryinfo 8.
- Frame rate in the camera shots with the town in view: 50 to 71 (town views 56 to
  71); 100 to 143 at the car park and the main street. Readings of 200 to 1000 are
  taken while the scene is still loading and mean nothing.

## Inferred, not seen

- Police, medic and fire models by level 1 (from gta-reversed; level 1 was seen).
- That the script-made generators survive loading a save (they are in the save's
  array, as stock ones are).
- How the population types change the street mix (not compared with stock).

## Still wrong or open

- Car parks are drawn as grass; only their collision is paved. A paved lot surface
  (draped, like the airfield) is the next step.
- The aerodrome's own zone is tiny (a 300 m square round its node only where the
  land is countryside): the runway reports "Lock Haven".
- The light between two diverging approach carriageways at the busiest junction.
- 4 signalled approaches have no legal light spot and are unlit.
- The 50 m zone grid still does not fit; small parks (Triangle Park, Veterans Park)
  have no zone.
- `newgame` and `gens` are test aids; nobody has pressed "Start new game" by hand.
