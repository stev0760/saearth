# Spike 17: the railway in game

Date: 2026-11-25 (night, unattended, muted harness). Result: the freight railway through Lock Haven works in game.
Random freight trains run through town in both directions on our own track file with no
script, on a track bed graded into the ground and drawn from the user's own stock rail
textures; at the level crossings the stock barriers lower for a train, cars wait and
then drive on. A player-driven train takes the route's tightest curve at 60 m/s and
runs out through a turn past the map edge and back without trouble. One fault was
found and fixed in the plugin: on the full map the game's train generator waited for
good for models the streamer kept throwing out, so no train came for 20 minutes.
`--rail` is now on by default in the spike build.

The engine pieces existed and were tested offline (`docs/research/trains.md`): the
track file reader and writer, the railway stage (`plan_rail`) and a Lock Haven report.
Nothing had been run in game. This spike runs the research note's test plan in order,
then wires the railway into the test-map build (`realterrain.py --rail`).

Evidence words as in the other write-ups: **seen** (in a picture or the plugin log of
a run named here), **inferred** (read from code or numbers, not watched), **untested**.

## What was run

All runs used `tools/spikes/run_unattended.py` (muted, unattended). Shot lists for the
first five are in `local/spikes/rail/shots/`; pictures and logs in
`local/shots/<label>/`. The first five ran against the build the owner had installed
(spike 16's `best`), with only track files and the settings file added by hand and
removed afterwards.

| Label | What |
|---|---|
| `rail-baseline` | the installed build as it was (no track files in the map) |
| `rail-loop` | test 1: a closed 1.8 km stadium loop on the airfield (`railplan.py --test-files`) |
| `rail-open` | test 2: an open L, 600 m + 600 m; a made freight ridden by the player |
| `rail-loopfreight` | the loop with `freight_only`, box cars and a 12 m/s cap; a player-driven freight at 30 and 60 m/s |
| `rail-xingtest` | the new `xing` command, no barriers anywhere |
| `rail1` | the full Lock Haven build with `--rail --rail-freight-only --rail-boxcars --rail-max-speed 12`, shot group `rail` (built and installed by `shoot.sh`) |
| `rail-gen`, `rail2`, `rail3`, `rail4` | the same build: a train generator log in the plugin, then two fixes for the stall (below) |
| `rail5` | rebuilt with the final code, groups `rail,raildrive`: the build left installed |
| `rail-fps` | the same build: spike 16's three camera sweeps, a train downtown, a sweep along the line |
| `rail6` | the same build: a car pushed across two crossings both ways, the six crossings not yet watched, a train wait at each map edge where the line leaves |

New plugin logging and commands (`plugin/README.md`, section Trains): every train is
logged once a second in test mode (models, track, node, rail distance, speed, cruise
byte, flags, position, node height, ground height, wheels against the node height,
matrix check, driver), and new shot commands wait for and photograph a train
(`trainwait`), make a mission train (`trainmake`), set its speed (`trainspeed`), put
the player in it (`trainride`), drive it (`traindrive`) and watch a level crossing
(`xing`: barrier objects, the nearest train, every car within 40 m with the game's own
"stop for the crossing" answer).

## Test 0: the build as the owner had it

Seen (`rail-baseline`): with no track files in the map folder ModLoader loads the
stock four (`Loading default train track "data\paths\tracks.dat"`). A stock tram ran
inside our map at (-1803, 603, z 35) for 48 s, and a Brown Streak at (1915, -1953,
z 15) stopped at a stock station slot. Both ran at stock heights, far under our
terrain (ground 70 and 111 m there): invisible. Inferred: audible. **Every map must
ship all four track files**, with or without a railway of its own; `--rail` does.

## Test 1: a closed loop on flat ground

Seen (`rail-loop`, `rail-loopfreight`):

- **Where ModLoader finds the files**: `<map folder>/data/paths/tracks*.dat` works
  (`Installing file "modloader\saearth-spike-realterrain\data\paths\tracks.dat"`, all
  four). Other folders were not tried.
- **Random trains need no script.** The harness parks every script thread, and a
  train was born 165 m from the camera within seconds of arriving near the loop.
- **Speed units**: the game's `m_fTrainSpeed` times 50 is metres per second, and the
  cruise byte is metres per second (cruise 19 gave 19.4 m/s measured from the
  positions, cruise 13 gave 13.3 m/s). Stock cruise speeds seen: 19 to 35.
- **Wheel height**: the bottom of the carriage's collision box is within 0.1 m of the
  interpolated node height on flat ground (-0.10 to +0.06 m, streak and freight; the
  tram's box reaches 1.0 m below). So a node's z is where the wheels touch: the rail
  top. On uneven ground with 12 m spacing a carriage body was -0.7 to +0.5 m off,
  because each carriage is the straight chord between its two bogie points.
- **Stations**: a train stops at every flagged node (about 20 s for the streak). With
  the test file's six flags 144 m apart it never got above 8.6 m/s between them.
- **Removal**: random trains vanished 220 to 315 m from the camera; a train standing
  at a station near the camera is never removed (one lived 188 s).
- **Type**: the stock rotation gave five Brown Streak sets for every three freight.
- No crash in any run.

`local/shots/rail-loop/loop_b_01.png`: a Brown Streak on the loop over the airfield
grass (no track drawn in that build).

## Test 2: the end of a file that is not a loop

Seen (`rail-open`): the game closes every track. The plugin's track log gives a total
of 2048.5 m for the L: 1200 m of nodes plus the 848.5 m straight chord from the last
node back to node 0. A random streak, a made freight and a player-driven freight all
turned 135 degrees at the last node and ran straight across the field to node 0
(`open_made_06.png`: the freight crossing the grass diagonally), at the height
interpolated between the two end nodes, not the ground, and carried on along the
first leg. No crash. So the research note's reading was right, and an open line must
be written there-and-back (or as a real loop).

## Train choice and speed (test plan step 6)

Plugin, per-map file `saearth-map.ini` next to `gta_sa.exe` (format in
`plugin/README.md`; written by `saearth.writers.mapsettings`; `workcopy spike` copies
it there and `workcopy clean` removes it):

- `freight_only=1` rewrites rows 1, 2, 4, 5 and 7 of the random train set table
  (0x8D44F8, sixteen sets of sixteen model ids; rows 0, 3 and 6 are already freight,
  rows 8 and up are trams and mission sets and are never touched) when the plugin
  loads. `boxcars=1` mixes the stock box car (`freibox`, 590, in no stock set) in.
- `max_speed_mps=N` clamps the cruise byte (and the speed field) of random trains
  every frame. Mission trains and the player's train are not capped.

Seen (`rail-loopfreight`): eight random trains in about 12 minutes, all freight, in
strict rotation (sets 1 to 7), box cars running like the flat cars
(`loopf_a_01.png`); every random train at cruise 12 and 12.2 m/s measured.

Defaults: the engine writes the stock mix and stock speed (`freight_only=0`,
`max_speed_mps=0`). The Lock Haven spike switches both on for the owner to compare:

    --rail --rail-freight-only --rail-boxcars --rail-max-speed 12

To turn them off: build without those three flags (the file then says 0), or delete
`saearth-map.ini` next to `gta_sa.exe`, or set its values to 0. No file means stock.

## Player-driven trains and derailing (test plan step 7, on the test loop)

Seen (`rail-loopfreight`): a made freight (engine and four flat cars) with the player
warped in (`trainride`, script 036A: player status, driver 2) and its speed held:

- 30 m/s: took the R = 30 m semicircles (about 9.5 degrees per node) without leaving
  the rails.
- 60 m/s (over the 50 m/s derail speed): derailed entering the west semicircle; the
  cars slid about 260 m across the grass and lay still. Matrix finite, no crash.

That matches the research note's rule (over 50 m/s and a node turn over about 5.1
degrees). On the Lock Haven route itself see test 7 below.

## The railway in the build (`realterrain.py --rail`)

Everything is general: driven by tags, geometry and the stock game's rules, with no
place names and no Lock Haven constants. Glue in `tools/spikes/railway.py`; the work in
engine modules with tests (`engine/tests/test_railbed.py`).

Order in the build:

1. **Fetch** the railway lines (`fetch.lines`, as before) and the station and halt
   points (`fetch.stations`, new: nodes and areas tagged `railway=station|halt|stop` or
   `public_transport=station` + `train=yes`, other modes and disused ones dropped; its
   own cache folder, so the lines cache stays valid). A failed station fetch is not
   fatal. Lock Haven has none (no passenger service); the Overpass service answered
   502 on the first try and an empty list later.
2. **Plan** (`rail.plan_rail`) after the road graph is final, on the ground graded so
   far (metres above sea level), with the elevation model outside the map out to
   4100 m for the run-outs. The plan is made in metres; track nodes are shifted to game
   z by the build's datum when written (`tracks.shifted`).
3. **Beds off the route are put on the ground beside the route**
   (`railbed.conform_beds`): the plan gives sidings and yard tracks the raw elevation,
   which differs by metres between tracks a few metres apart; each is re-sampled from
   the ground graded with the route (then with every bed, three passes) and averaged
   over 60 m.
4. **Grade the beds in** (`railbed.grade_beds`) before the roads: nodes within half
   the bed plus one cell (12.5 m) take the bed's height at their nearest point (flat
   across, the bed's own gentle profile along); beyond that the ground returns at a
   1:2 side slope (embankments and cuttings), at least 6.25 m and at most 40 m wide.
   Where beds overlap, the nearer wins. Bridges are left out.
5. **Roads**: road decks over the railway get their headroom over the graded bed
   (`gradesep`, headroom over a railway raised from 5.0 to 5.6 m because trains now
   run: the stock freight engine and box car are about 4.8 m tall). At every vehicle
   level crossing the road profile is pinned to the ballast top (`gradesep.apply_pins`,
   new: 8 m flat each way, ramps at the class's ramp grade across junctions).
6. After road grading and water carving the beds are **graded in again** (rails win),
   and after the ground is settled under the roads it is **lowered under the beds**
   where it would still rise over the rails (`railbed.settle_under_beds`, the road sink
   applied to the 2.7 m track strip, with 6 cm allowed over the ballast top).
7. **Track files**: all four, always, in `<map>/data/paths/` (`tracks.dat` the route,
   the other three tiny loops 4 km outside the map, so neither stock trains nor trams
   can appear). Nodes 0.1 m over the ballast top (the wheel bottom; the drawn rails are
   0.08 m over it).
8. **Drawn bed** (`railbed.bed_meshes`): flat strips at the bed's own height, not draped:
   ballast (`ws_traingravel`, world-metre UVs, so the overlapping strips of a yard draw
   the same pixels) with 2 m skirts hanging from its edges where the ground falls away,
   and the track (`ws_traintrax1`, rails on sleepers, a 2.72 m strip: its rail centres
   are 141 of 256 pixels apart, 1.5 m at standard gauge). Both textures are read from
   the user's `gta3.img` at build time (`data/textures/stock-looks.txt`, looks `ballast`
   and `track`, TXD `railwaycuntw`) into the map's own TXD. The ballast is left out
   under the carriageway at level crossings (the road is drawn there and the rails run
   over it). Drawn only: the graded ground is the collision, with the stock `RAILTRACK`
   surface (id 178: road grip, no grass scattered through the bed; new ground class
   `RAIL`, drawn as the ground it would otherwise be). Main line, branch, second track,
   sidings, spurs and the yard are all drawn; only the route has trains.
9. **Barriers**: at each vehicle level crossing on the route, the two stock pairs
   (`traincross1` 1373 and `traincross2` 1374) after the stock pattern, in `rail.ipl`,
   standing on the road height at the crossing. They are kept by the slim base archive
   (models, the `traincross` TXD and `dynamic2.col`: checked in the archive, nothing to
   add). No barriers on lines without trains.
10. **Approach path nodes** (`railbed.approach_cuts`): each road edge through a crossing
    on the route is cut so that the link over the tracks has its navi node inside the
    crossing's light boxes and the link before it has its navi outside every box and
    is at least 15 m long (to brake on); the node next to the tracks stands far enough
    back that a car waiting there is behind the arm (4.8 m plus 3.7 m, over the sine
    of the crossing angle, plus half a track spacing per extra track). In OpenStreetMap
    the road and the railway share the crossing node, so the road is two edges that
    both end at the tracks; each gets its own side. The path files never carry the
    train-crossing bit. After compiling, the build counts the navi nodes in each
    crossing's boxes.
11. **Keep-outs**: the beds plus 1 m each side keep trees and street furniture off
    (props), machine-made building footprints are dropped from them (as on roads),
    parked-vehicle generators keep clear of them, mapped buildings reaching into them
    become findings (`rail_building_on_bed`, with "remove the building" as the fix), and
    no tree stand-in is put on them.
12. **Radar and pause map**: running lines as a dark line with cross ticks, sidings and
    yards as a thin line, under the roads (`radar.RailLine`).
13. **Findings**: the plan's (line without trains, dead ends, grade clamped, track file
    problems), buildings on the bed, railway hand edits that were not applied.
14. **Places** for the teleport keys: each level crossing on the route (on the road,
    25 m back, facing the tracks), the yard, the line downtown.

### Lock Haven numbers (build `rail4`)

- **Route**: the Buffalo Line (Norfolk Southern), there-and-back, 8793 m one way
  (6993 m inside the map), loop 17585 m (limit 21845), 1260 nodes, entering at the east
  edge and leaving at the north edge, each end run on 900 m past the edge. Six station
  flags at the two turns. No mapped station or halt (the station fetch found none).
- **Beds**: 83 (main line, branch, the second main track, yard tracks, sidings and
  spurs), 43.4 km of track drawn inside the map, 65617 triangles in 75 tiles (largest
  tile model 6849 vertices, limit 65535). Ground moved by the beds up to +9.9 / -15.3 m
  (a river bank where the 30 m elevation model has no embankment; elsewhere a few
  metres), then lowered under the rails at 322 nodes by up to 1.2 m. Ballast top minus
  the final ground along every bed: -0.06 to +1.15 m, more than 5 cm off over 5.7 km
  of 29 km (mostly spurs and yard tracks; on the route the median is 0 and the 90th
  percentile 5 cm, measured offline with the same code).
- **Level crossings**: 30 inside the map, 9 vehicle crossings on the route: 36 barrier
  models, 21 road pins. Approach nodes: 17 on 11 road edges; every crossing has 1 to 4
  navi nodes in its boxes after compiling. 13 approaches could not be laid out in full
  because a junction stands 5 to 18 m from the tracks (listed in the build log); there
  the junction is the waiting point.
- **Road decks over the railway**: slab bottom to rail top 5.44 to 6.25 m at the eight
  decks over lines; 4.94 and 3.39 m over a mapped covered bridge on a spur (a bridge
  bed with no trains, drawn at the straight line between its ends: see below).
- **Findings**: `rail_building_on_bed` 4 (medium), `rail_line_without_trains` 2 (the
  branch and the second main track), `rail_line_dead_end` 2, `rail_grade_clamped` 1.
- **Map TXD**: 32 textures, 2.3 MB (two more than spike 16: `ws_traingravel` and
  `ws_traintrax1`).

Pictures: `local/shots/rail5/rail_ground.png` (the track from the ground),
`rail_air.png`, `rail_line_high.png`, `rail_yard_air.png` (the yard from the air),
`rail_radar.png` (the HUD radar with the railway).

## Test 3: the there-and-back route in game

Seen (`rail-gen`, `rail4`, `rail5`, `rail-fps`):

- **The track files load from the map folder**: the plugin's track log at game init
  reads track 0 with 1260 nodes and 17585 m, the other three the 4-node placeholder
  loops 4 km outside the map. No stock train or tram anywhere.
- **Trains pass through town in both directions** (`clockwise=0` and `1`), all freight
  with box cars, at 12 m/s measured (`rail_downtown_*.png`, `rail_xing_*.png`). The
  wheels sit on the drawn rails: `wheels_minus_track` -0.3 to +0.4 m while moving on
  the grades (each carriage is the chord between its bogies), 0.0 to 0.1 on the flat
  (`rail_xing_2_07.png`: engine, box car and flat cars on the rails over the road).
- **Removal**: every random train was removed 258 to 2586 m from the camera when the
  camera moved on, always inside the map. Waiting at the map edges where the line
  leaves (`rail6`): at the east edge no train came in 200 s; at the north edge a
  freight was born heading out towards the turn and the run ended 6 s later. So a
  random train reaching a turn was not watched; that it is removed first is inferred
  from the removal distances measured with a still camera (220 to 315 m, test 1)
  against the 900 m run-outs.
- **The generator stall (fixed)**: in `rail1` no train came in 20 minutes. A log of
  the game's generator state (`GenTrain_Status` and the rest, new in the plugin) showed
  it drawing a random node every 950 ms as expected, picking a node near the camera,
  asking for the train set's models (status 1) and then waiting for good: the models
  never all arrived. Asking for them again with no flags (`rail3`) did not help: they
  loaded and were thrown out again (inferred: the map's parked cars and traffic keep
  the streamer's vehicle model slots full). Asking again as `GAME_REQUIRED` after 3 s
  of waiting (`rail4`) works: since then the train is created 3 to 6 s after the pick,
  every time. The fix is in the plugin and runs in every launch. On the airfield test
  loop (a lighter scene) trains had come within seconds without it.
- **The fold** (test plan step 4, `rail5`, group `raildrive`): a freight made 500 m
  before the north-west turn with the player warped in, driven at 25 m/s for 80 s. It
  ran out past the map edge, reversed at node 630 (heading 46 to -135 degrees between
  two log lines) and came back along the same nodes into the map: no derail flag, the
  matrix finite throughout, the player still in it, no crash (`rail_fold.png`). The
  train turns about on the spot there, 900 m outside the map; not looked at from the
  air. The fallback options of the research note were not needed.
- **No phantom stations**: every flag is ours, at the turns, so no train slows inside
  the map (the speed stayed at the 12 m/s cap at every crossing).

## Test 4: level crossings with barriers (test plan step 5)

`xing` at all nine vehicle crossings on the route (`rail5`: the first three, busiest
road class first; `rail6`: the other six, the ones next to junctions first), the camera
on the road 14 to 30 m back or over the crossing. Seen (a summary script over the log;
"within N m" uses each crossing's distance along the road that a 3.2 m wide train plus
half a car covers at its angle, 4.6 to 6.2 m):

| Crossing | Arms fully down | Cars held by the crossing at once (most) | Held at (m from the crossing point) | Car standing within 6 m while a train was within 30 m |
|---|---|---|---|---|
| 1 | 13 s | 2 | 7 to 29 | none |
| 2 | 14 s | 2 | 16 to 34 | none |
| 3 | 15 s | 4 | 11 to 30 | none (one car drove across 30 m ahead of a train) |
| 4 (double track) | 14 s | 2 | 5 to 24 | none (one vehicle logged at 33 m/s 6 m from the point as the train crossed, not identified) |
| 5 | 16 s | 3 | 6 to 36 | none |
| 6 | 14 s | 2 | 18 to 22 | none |
| 7 | 13 s | 2 | 17 | none (one car moving across 29 m ahead of a train) |
| 8 | 15 s | 3 | 8 to 33 | none |
| 9 | 13 s | 3 | 14 to 39 | none |

- The arms start to lower when the engine is about 120 m away and are fully down at
  about 60 m (`traincross2` forward z from 0.98 to 0.00); they rise again once the
  last carriage is about 60 m past (`rail4/rail_xing_2_05.png`: both arms down, the
  train not yet in view; `rail5/rail_xing_2_07.png`: a box car over the road;
  `rail5/rail_xing_1_06.png`: the engine at the crossing, traffic waiting beyond).
- Cars stop because the game says so: the plugin calls the game's own
  `ShouldCarStopForBridge` for every car within 40 m; it answers "stop" for the waiting
  ones, and they drive on after the train (`rail4`, `rail5`).
- The path files carry no train-crossing bit (the compiler's checker refuses it).
- At the double-track crossing (4) the near barrier stands between the two tracks: the
  barriers are placed for the train route's track and the second main track (drawn,
  no trains) lies outside them (`rail6/rail_xing_4_07.png`: a freight on the far track,
  arms down, a pickup waiting before the near track).
- **Cars cross without getting stuck** (`rail6`, `push`): a car (model 405) pushed at
  10 m/s across crossing 2 and crossing 1 (the most oblique, 47 degrees), both ways,
  held its speed throughout (4.6 to 5.0 m every 0.5 s) with the ground under it
  changing by at most 0.1 m per step over the tracks.
- Untested: the same crossing without barriers (the research note's control test).

## Test 7: player-driven train at the tightest curve

`rail5`, group `raildrive`: a freight (engine and four flat cars) made 400 m before the
route's tightest turn inside the map (4.63 degrees between node steps at node 260,
(288, -383)), the player warped in, held at 60 m/s (over the 50 m/s derail speed) for
25 s: it took the curve and the next 1.5 km with no derail flag and a finite matrix
(`rail_curve_fast.png`). As expected: the planner keeps every node step under about
4.6 degrees, under the game's 5.1 degree rule. On the test loop's 9.5-degree
semicircles the same speed derailed (test 1).

## Pools and frame rate

`rail5` after its shots: colmodel 3849/10150, building 6924/13000, dummy 1658/2500,
object 7/350, ped 12/140, vehicle 19/110, txd 3610/5000, streaming memory 65.2/256 MB
(at game init: building 6863, colmodel 3780, vehicle 0). Up to 23 vehicles in the pool
with a train about.

Frame rate over wall-clock time, pictures included (`rail-fps`, same camera paths as
spike 16's final `best` run): west-east 131.6 fps (spike 16: 133.8), south-north 118.8
(119.2), low 120.5 (119.6): the railway costs nothing measurable there. Along the line
through town, 12 m over the ground with traffic and a train about: 73 to 79 fps
(`rail_sweep` in `rail1`, `rail4`, `rail5`, `rail-fps`); there is no run of that path
without the railway to compare with.

## What still looks wrong or is untested

- **Bridges on the railway**: no rail bridge is on the Lock Haven route. Beds on
  bridges (on the branch and a spur) are drawn at the straight line between their end
  heights with no deck, piers or collision under them, and the motorway deck over the
  covered-bridge spur clears that floating bed by only 3.4 m (no trains run there).
- **Yards and spurs float a little**: yard tracks are put on one surface, but the
  ballast stands up to about 1 m over the ground on some spurs (the skirts hide the
  gap from the side). The 12.5 m grid cannot follow two tracks a few metres apart at
  different heights.
- **Hillside and river bank**: where the elevation model has no embankment the bed
  cuts or fills up to 15 m, with 1:2 side slopes onto the river bank north-west of
  town.
- **The train turns about on the spot** at the run-out turns (900 m outside the map);
  not looked at from the air.
- **Crossings close to junctions** (13 approaches): the junction is the waiting
  point. All nine crossings were watched once each with a train; no car stood on the
  tracks, but one pass per crossing is a small sample.
- **The railway on the HUD radar** is a thin line, faint at the HUD's zoom
  (`rail5/rail_radar.png`); clear on the pause map's scale (radar preview).
- **`deck_heights`**: `plan_rail` can take rail bridge deck heights, but nothing in the
  build passes them yet (no stage builds rail bridges); harmless here, needed for a
  route over a bridge.
- **Four buildings stand on the bed** (findings), left in place.
- Night lighting of the trains not checked (pictures at noon only).
- Untested: trams (none on this map), stations with real stops (no mapped station),
  pedestrians on the tracks, a train hitting a car, the six unwatched crossings.

## How to turn things off

- No railway: build with `--no-rail` (the stock track files then load and stock
  trains run unseen under the map, as before this spike).
- Stock train mix and speed: build without `--rail-freight-only --rail-boxcars
  --rail-max-speed`, or delete `saearth-map.ini` next to `gta_sa.exe`, or set its
  values to 0.
