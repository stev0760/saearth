# Spike 34: map edges and water exits

Date: 2026-11-26/27 (night). Map: Lock Haven (the full test build, flags of spike 27),
plus Cochem's data for the water check. **Phase 1, offline only**: the game was in use
by another agent, so nothing here was seen in game. Evidence words: **measured** (build
output, offline scripts on built files or layers), **read** (gta-reversed as
documentation, the user's `object.dat` and the stock catalogue), **inferred** (my
reasoning), **untested**. What needs the game is listed at the end with teleport places.

The owner's design, in short: roadblocks where roads leave the map, natural barriers
and invisible walls between them, a teleport back with a message for anyone who still
gets out (flying, glitching, falling under the world), the stock ocean left alone on
genuine island maps; and no water a swimmer cannot climb out of (the stock game has no
usable ladders).

Builds: `local/spikes/e34-after` and `local/spikes/e34-after2` (the second with the final
water check), through `local/spikes/e34/build.py` (realterrain without copying reports
into the library). The "before" layers are the stairs agent's `p30-after3` build of the
same evening (`local/spikes/p30/p30-after3.pkl`). Nothing was installed; the work copy
was not touched.

## 1. What happens today at and beyond the core edge

- **Collision stops at the edge.** The core's 576 terrain tiles carry collision exactly
  over -3000..3000 (their boxes padded 5 cm, spike 13). The scenic ring, the belt and
  ridge crowns and the always-drawn **floor under the core** (spike 31) are drawn only:
  every far model has a bounds-only collision entry (read: `build/glue/farland.py`
  `_bounds`; spike 03: a model with collision faces and a long draw distance crashed).
  So the floor the night agent added does not catch anything; nothing here duplicates it.
- **The stock world.** The game files every entity in a 120 x 120 grid of 50 m sectors
  over +-3000 and clamps every sector index into that grid (read: gta-reversed
  `CWorld::GetSector`), so a position past the edge is looked up in the edge sector. Past
  our water planes the game treats everything as sea at **game Z 0** (seen in spike 13:
  the air meter, a fall to Z 0 and slow sinking).
- **How high the drop is** (measured, final grid): the ground along the edge stands at
  game Z 38.5 to 379 on the south side (median 205), 31.0 to 297 north (141), 33.1 to
  297 west (114), 29.5 to 376 east (110); the lowest core ground is 25.5, the ring's
  lowest 20.0 (the datum is the lowest ring terrain minus 20 m). Anyone past the edge
  falls 30 to 380 m through the drawn ring into the invisible sea at Z 0: "you can fall
  off the map into the water underneath our scenery".
- **Roads.** The road graph is cut at the box: 55 road and path ends lie exactly on the
  edge (table in section 3), 58 vehicle path nodes stood within 70 m of it, the path
  files ended on the edge itself, and nothing stood in the way: the motorway runs off
  the map (spike 13, report 31).
- **Rail.** The there-and-back route runs 900 m past the edge at both ends and back
  (spike 17); trains carry a rider out and in again.
- **Water.** Seven runs of water planes reach the edge (the Susquehanna leaving east and
  west, Bald Eagle Creek, ponds); the planes stop 2 m inside it (the stock border rule),
  the beds rise to a beach there (spike 05), the ring has no water.
- **No guard of any kind** existed: no wall, no barrier, no plugin rule.

## 2. The rules (built, each a switch, default on)

Options `map_edge` and `water_exits` (`BuildOptions`, tuning group; realterrain
`--no-map-edge`, `--no-water-exits`). All of it is general: crossings, cover and sea come
from the map's own layers; nothing names a place.

### Edge guards on the ground (`saearth.generate.mapedge`, `build/glue/edgeglue.py`)

Layered so each can fail without disaster:

1. **Roadblocks** 30 m inside the edge, stock pieces from IDE files every map keeps
   (`data/maps/generic`), by road group:

   | Group | Guard | Pieces |
   |---|---|---|
   | motorway, main (trunk to tertiary) | concrete closure | `helix_barrier` (29 m, 3.5 m high, the stock early-game bridge closure; immovable mass in `object.dat`), one per 27 m of width |
   | minor (residential, unclassified) | construction closure | `Gdyn_barrier17` (static metal barrier, 10 m) per 9 m of width, one warning board (`ws_roadwarning_02`) 18 m before it on the right verge, two cones in front |
   | service, track | boom gate | `bar_gatebar01` across, `bar_gatebox01` beside (static) |
   | path, footway, cycleway | gate in the fence | `bar_barriergate1` in the fence line (static) |
   | rail line with trains | line stays open | two warning boards beside the bed; the invisible wall stays closed across the track (read: a train on its rails is placed along the track each frame from its rail distance, `CTrain::ProcessControl`, so a static face does not stop it; **to confirm in game**) |
   | rail line without trains | buffer stop | `sub_roadbarrier` across the bed (static) |
   | river or lake | wall only | |
   | open sea | none | the stock ocean |

   The two halves of a divided road (and a slip road beside its main road) within 6 m of
   each other along the edge get one closure across both. Static pieces are the solid
   part; light dynamic pieces (cones, boards) are flavour only and kept few, as they live
   in the game's object pool (read: `object.dat`).
2. **Traffic paths end before the block.** Vehicle paths are cut 70 m inside the edge
   (40 m before the block), ped paths 20 m inside (`mapedge.trim_paths`, a post-pass on
   the path graph before compiling). Two-way roads end in a dead end, where traffic turns
   round as at any stock dead end (inferred from `CCarCtrl` node picking; to watch in
   game). A one-way carriageway cut short gets a turn-round link to the nearest cut
   carriageway leading back in (the other half of a divided road), so motorway traffic
   loops instead of stalling. The road surface itself still runs to the edge, so the
   block stands on it.
3. **A visible barrier between them**, by cover at the fence line (8 m inside the edge):
   a wooden fence (1.8 m, the stock barn-wood look) in woods and open land, a concrete
   wall (2.4 m) along built-up ground (land use residential, commercial, industrial, car
   parks, or a building near the line); nothing where water bounds the map or where the
   ground rises outward at 40 degrees or more (a real cliff facing in); nothing on open
   sea. Drawn and collided (the lived-in kit's `fence_structures`, reused unchanged),
   inside the tile models. Cut round every crossing. In woods the stands already run to
   the edge, so the fence stands among the trees; a denser thicket of trees would need
   the forest kit's tree builder and is left as an option (section 8).
4. **The invisible wall**, collision only, 3 m inside the edge: two faces 1.5 m apart,
   from 6 m below the lowest ground (or river bed) to 40 m above the highest ground of
   each 12.5 m piece, round the whole perimeter including roads, rails and rivers; open
   sea excepted. The pieces overlap at the corners. Cars, bikes, boats and jumps meet it;
   aircraft fly over it and the plugin turns them round.
5. **An apron** past the edge, collision only: 60 m of ground at the edge's own height
   (less 0.3 m), corner squares included, in the edge tiles' collision. Whatever still
   gets past (a glitch, a fast tunnel through both faces) lands on it instead of falling
   to the stock sea; the plugin then puts the player back. Its faces lie outside the
   world box but inside the edge tiles' models, which the game files in the edge sectors
   and tests a position past the box against (read: `CWorld::GetSector` clamps); **the
   whole apron is untested in game**, which is why it is only the second-to-last guard.
6. **Keep-outs.** The fence line and every guard piece are handed to the props, the
   lived-in kit and the forest stands as keep-out edges (their existing `keep_out`
   interface), so no lamp, bin or tree stands in a roadblock.

### Teleport back (`plugin/src/mapedge.cpp`)

The boundary is readable state: the build writes `[edge]` into `saearth-map.ini` (the
playable box, margins, open-sea sides, a floor height, up to 64 safe places on the roads
inside the blocks; format in `plugin/README.md` and `writers/mapsettings.py`; survives
the weather/saves rewrite). Every frame in game:

- **out** means: past the box by 25 m on foot, in a car, on a bike or in a boat; past a
  side left open to the stock ocean by 1500 m; past the box by 150 m in an aircraft; or
  below `floor_z` anywhere (fell through the world; Lock Haven: game Z 5.5, 20 m under
  the lowest core ground);
- **back to**: the last place at least 60 m inside the box where the player stood on
  the ground (or, in a boat, floated on the water), taken every half second, with its
  heading, in the same vehicle, speed zeroed, camera behind the player; with none yet,
  the nearest safe place of the ini; with none of those, the map centre's ground;
- **aircraft** are not put on the ground: the plane or helicopter is brought back 120 m
  inside the box where it crossed, keeps its height and its speed, nose turned to the
  map centre (decision: a mid-air drop to a road would be a crash, a reversal keeps the
  flight);
- **message** (our wording, the stock help box): "Nothing out there but paperwork. Back
  you go.", "The rest of the world is closed for repairs.", "This is as far as the map
  goes. It is not getting any bigger." in turn; aircraft: "Air traffic control says no.
  Turning you round.";
- **not checked**: in an interior (area code not 0), in a train (it comes back), dead,
  busted, in a cutscene, while the test harness's teleporter is busy (main.cpp passes
  that in), or with a file `saearth-noedge` beside the exe (for spike-13-style `push`
  runs over the edge); a 1.5 s pause after each put-back.

Main.cpp got three small additions (the declarations, the load line, one game-process
hook). The plugin compiles (MSVC x86, built into the scratchpad only, not installed).

### Water exits (`saearth.generate.waterexit`)

**The check**, on the 2 m water lattice: water under a plane deeper than 0.9 m is swum,
shallower is waded; a way out is a step from the water onto **dry** ground (outside
every plane, or under a plane that spills under the bank but above its level) that
stands at most 1.0 m above the water, slopes at most 35 degrees and has no wall (any
collision face steeper than 60 degrees: quay, abutment, building, fence, kerb, terrain
cliff) between it and the water higher than 1.0 m over the level. Shallows that only lead
to the foot of a bank do not count. The distance from every swimming cell to the nearest
way out is measured through the water; **trapped shoreline** is swimming shore more than
50 m (`SWIM_REACH_M`) of swimming from a way out; a body with no way out at all is listed
too. Open water far from both banks of a wide river is not a trap. Thresholds are read
from gta-reversed (`CTaskSimpleClimb`: the climb probe reaches about 2.5 m over a
swimmer's origin, which sits under the surface) and set on the safe side; **to confirm
in game**.

**The beach rule**: where shore is trapped, a beach is cut into the bank on the terrain
grid (12.5 m): a strip 25 m wide across the shore pulled onto a 1:2.5 ramp (22 degrees)
from 1.5 m under the water up through the bank until it meets the ground. Bank nodes are
only lowered, never below the level plus 0.15 m (no new water: the stock water planes,
255 of 301 in use, stay valid), bed nodes only raised; road and rail-bed nodes are never
touched (the beach meets them as it can). A beach is kept only if the check, run again,
finds less trapped shore; cuts deeper than 15 m are refused (a cliff or a high quay).
Sites go worst stretch first, in a fixed order. It runs after the flood banks on the
final grid (terrain only, since structures are built later); the build then measures the
traps again on the collision as written, with every structure's walls, and lists what is
left on the "needs a look" list (`water trap: ...`).

**Steps down a quay wall** (the owner's second option) are not built: the stair geometry
lives in `streetscape.add_stair` on the streetscape's private builder, and the stairs
agent was changing that code tonight. Left over traps are findings instead; a public
stair-building function would make them the next rule (section 8).

## 3. Counts on Lock Haven (build `e34-after`, measured)

**Crossings and their guards** (`edge-report.json` in the map folder):

| Group | Crossings | Guard |
|---|---|---|
| motorway (motorway, links, trunk) | 10 (the Appalachian Throughway east, its south interchange) | concrete closure |
| main | 11 | concrete closure |
| minor | 17 | barrier, board, cones |
| service | 4 | boom gate |
| track | 2 | boom gate |
| path | 8 | gate in the fence |
| rail with trains | 2 (east, north) | boards, line open |
| rail without trains | 3 | barrier across the bed |
| water | 7 (96 to 176 m of edge each) | wall only |
| sea | 0 | |

**Guard objects**: 110 in `edge.ipl`: 18 `helix_barrier`, 17 `Gdyn_barrier17`, 6 boom
gates and 6 gate boxes, 8 path gates, 3 bed barriers (static: 40, plus the 18 immovable
closures), 32 cones and 20 warning boards (dynamic: 52; with the closures 70 objects of
the game's object pool).

**The fence line** (24 km): wooden fence 21,013 m, concrete wall 925 m, natural (water
and cliffs) 813 m, gaps for crossings 1,250 m. **Walled: 24,000 m, unwalled 0 m.**

**Perimeter audit on the written collision**: the whole perimeter walked every metre,
probes at 0.5, 2, 10 and 25 m above the ground from 20 m inside to 5 m outside the edge
against every collision face of the tile models as written: **24,000 of 24,000 probes
blocked at every height, 0 m open**, both in the build's own log and read back from the
written `terrain.col` and the placement files by `tools/spikes/edgeaudit.py` (878
collision models, 1.18 million faces).

**Paths**: 60 vehicle and 11 ped path edges cut (70 / 20 m inside), 4 turn-round links
on the divided roads; vehicle nodes 5238 -> 5118, ped nodes 5281 -> 5265 after
compiling; no vehicle node left within 70 m of the edge (58 before).

**Plugin data**: floor Z 5.5, 43 safe places, no open-sea side.

**Water traps** (the final check):

| | Before (p30 layers, with structure and building walls) | After (`e34-after2`) |
|---|---|---|
| swimming shore | 38,784 m | 38,792 m |
| water's edge with a way out | 36,336 m | 35,764 m (the edge wall now closes the river mouths) |
| trapped shore (> 50 m swim to a way out) | **536 m in 6 stretches** | **242 m in 6 stretches** |
| water bodies with no way out | 0 of 30 | 0 of 30 |
| beaches cut | | 9 (38 terrain nodes, cuts up to 9.3 m, fills up to 1.7 m) |

Water within 8 m of the core edge is bounded by the edge, not a bank: it is neither a way
out (past it is the void) nor trapped shore (the edge guards and the plugin look after
it). The worst trap before, 232 m of shore at (851, -1583) on the dam pool's south bank
by the levee (70 m of swimming to a way out), is gone. Left (on the "needs a look" list):
124 m at (1933, 175) on the river (a road on the bank), 66 m at (-2985, -1611) and 38 m
at (-1707, 2985) where the river meets the edge, and three short pieces of 2 to 10 m by
the dam pool; no beach fits there (a road, or a cut over 15 m). The edge guards' files
(`edge.ipl`, the `[edge]` section) were byte-identical in the two builds.

**Cochem** (its library at `local/tmp-e2e/library`, the water stages only: elevation,
roads graded, beds carved, planes fitted; no rail, flood banks or structures, so terrain
walls only; `local/spikes/e34/cochem_water.py`, `cochem-water.txt`): 19,248 m of swimming
shore, **2,316 m trapped in 11 stretches** before (the Mosel's built and road-side
banks: a road on a steep bank right at the water); the beach rule cut 3 beaches (cuts to
5.4 m) and left **about 2,200 m in 9 to 10 stretches**: nearly every trapped stretch has a road between the
water and the slope, which a beach may not cut. Cochem is the case for quay steps.

**Reports 71, 74, 75** (`local/reports/3`, the same lines in 5 and 6):

- **71** (-2982.6, -2554.8, on a BF-400, heading south-east): a pond cut by the west
  edge to a strip of planes 10 to 22 m wide and 56 m long, 2 to 17 m from the edge. In
  the current grid the strip is shallow (ground 42 to 43 at a level of 42.7): no swim
  trap now, and the check finds none. In the owner's build it held a bike sunk in it,
  17 m from an edge with nothing behind it; the wall now stands 3 m inside the edge
  across the strip and the plugin catches anything past it. In-game check: place
  `r71` below.
- **74, 75** (-1960.7, 2264.4, BMX): not water. A V-shaped notch 1.8 m deep and about
  3 m wide between the edge of Renovo Road (a primary road on a hillside, `osm:way/
  11870946`) and the bank rising beside it, still there in this build (measured across
  the road: surface 84.8 at the road edge, 83.0 in the notch, 84.8 again 2 m on). It is
  the road drape's verge on a hillside (spike 22's open "gap between verge and ground");
  a road-grading rule or a hand fix, not an edge or water item. Not changed here.

## 4. Costs (measured)

- Collision: 33,464 triangles (wall, apron, fence collision) in the edge tiles; drawn:
  about 43,900 fence triangles (both faces) in the edge tiles' ground models; two stock
  textures more in the map's TXD (`wall_barnwood`, `wall_concrete`, both already used by
  the kit).
- Objects: 110 (70 in the object pool).
- Build time: plan and structures about 5 s, the perimeter audit about 10 s, the trap
  check about 8 s per run, the beach planning one run per tried site (about 2 minutes
  for Lock Haven's 9 beaches); the full build took 907 s (`e34-after`, no beaches) and
  1,447 s (`e34-after2`, with other jobs running on the machine) against 848 s for
  spike 33's.
- Runtime: the plugin rule is a few comparisons and, twice a second, one ground probe.
- Frame rate: not measured (no game). The fence is a thin strip in 96 edge tiles.

## 5. Verified offline versus needs the game

Offline (measured): the crossings, guards, fence line and wall on Lock Haven; the wall
closed over the whole perimeter on the written collision; the paths cut; the ini written
and read back through the weather/saves rewrite; the plugin compiles; the trap check and
the beach rule on synthetic banks (23 unit tests) and on Lock Haven and Cochem layers.

Needs the game (phase 2):

- the wall stops a car at speed, a bike off a jump, a boat, a swimmer; no tunnelling at
  top speed (two faces 1.5 m apart);
- **trains pass the wall** where it crosses the running line (read, not seen); if not,
  the rule becomes a gap for the bed;
- the apron catches a player past the wall (collision faces beyond the world box);
- traffic turns round at the cut paths, motorway traffic takes the turn-round links;
- the roadblock pieces stand right (heading, ground), the warning board faces traffic
  (its front side is a guess), the closure is visible from far enough (stock draw
  distances 50 to 300 m cap that);
- the plugin: put back on foot, in a car, in a boat, from the air (aircraft turn), from
  below the floor; nothing in interiors, in trains, while wasted; the messages show;
- the water thresholds (1.0 m climb, 35 degrees) against a real swimmer at a beach and
  at a steep bank.

## 6. Teleport places for the in-game check

The build adds places to `saearth-places.txt` (`edge_<group>`, `edge_fence_<cover>`, 120
m or 40 m inside, facing out); the list below is the phase 2 plan (x y z heading; z
`ground+1`).

| Place | Where | What to do |
|---|---|---|
| main road | `edge_motorway` -2345.8 -2899.6, facing 213 (the south interchange); the Appalachian Throughway east at 2880.2 -703.3 facing 273 | drive out at full speed: closure seen, car stopped by it and the wall; traffic turning round |
| minor road | `edge_minor` 2752.6 2882.5 facing 348 (Oak Hollow Road) | the barrier, board and cones |
| rail line | `edge_rail_route` 2880.2 -621.8 facing 273 | a train passing the wall; walking out along the bed |
| forest edge | `edge_fence_forest` 275.0 -2960.0 facing 180 | fence among the stand trees; push through on foot and in a car |
| open-land edge | `edge_fence_open` -2960.0 -2068.8 facing 90 | fence, wall, apron (jump over with a bike off a slope) |
| river crossing the edge | `edge_water` -2880.0 -1600.0 facing 90 (the Susquehanna leaving west) | boat and swim out: wall in the water |
| worst water trap before | 851 -1583 (the dam pool's south bank) | swim to the beaches cut there (757 to 1007, -1628 to -1528) |
| worst water trap after | 1933 175 (the river by a bank road) | swim along the bank: 106 m to a way out |
| report 71 | -2982.6 -2554.8 (`r71`) | the edge strip of water, the wall, the plugin |
| report 74 | -1960.7 2264.4 | the verge notch (not changed) |
| aircraft | any edge at 300 m | turned round, message |
| below the world | anywhere, set Z below 5.5 | put back |

## 7. Files

New: `engine/src/saearth/generate/mapedge.py`, `generate/waterexit.py`,
`build/glue/edgeglue.py`, `plugin/src/mapedge.cpp`, `tools/spikes/edgeaudit.py`,
`engine/tests/test_mapedge.py`, `tests/test_waterexit.py`; scratch scripts in
`local/spikes/e34/`.

Changed by small exact edits: `build/pipeline.py` (five call points, the keep-outs, the
ini, the places, findings and log lines), `build/options.py` (two switches),
`writers/mapsettings.py` (`EdgeSettings`, the `[edge]` section, read and written),
`tools/spikes/realterrain.py` (two flags), `plugin/src/main.cpp` (three additions),
`plugin/README.md`.

`GENERATOR_VERSION` was not bumped: several agents changed default output tonight, so one
bump at merge time is the coordinator's call.

## 8. Open questions for the owner

- **Island and coast maps.** The design's datum rule says datum 0 when the coast is in
  view, so the map's sea is the stock ocean; the build does not implement that yet (the
  pipeline still uses the lowest ring terrain minus 20 m). The edge rule is ready for it:
  a side whose edge water lies at game Z 0 is left open with a 1500 m margin. Until the
  coast datum exists no map has an open side.
- **Woods.** The fence in woods is wooden boards among the trees. A thicket (a dense
  band of stand trees with trunk collision) would read more natural; it needs the forest
  kit's tree builder. Wanted?
- **Quay steps.** Cochem keeps 2.2 km of trapped shore along road-side banks. Steps from
  the road down to the water need a public stair function from the stairs code; or a
  ladder-like climb could be a plugin rule (put a swimmer at the foot of a quay onto the
  quay top on a key press). Which?
- **Margins and messages**: 25 m on the ground, 150 m in the air, 1500 m at sea, the
  three messages; all are per-map settings.
- Reports 74/75 are a road verge notch: a road-grading rule (owned by the roads work) or
  a hand fix?
