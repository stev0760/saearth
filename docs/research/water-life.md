# Water life: boats with people, docks, dams and weirs

Design note, 2026-12-12. Nothing here is built. It follows the owner's wishes in
`docs/spikes/102-owner-play-2026-12-12.md` (ruling 1): boats with people riding them
on the water, boat races some day, proper dams, docks.

How to read it: **[R]** read in this repo's code or notes, **[V]** verified in the real
build's saved state (Lock Haven, the build of spike 101 run 8, read only), **[I]** read
in the user's install (names and numbers only), **[G]** read in the gta-reversed source
(documentation only, memory "gta-reversed as docs"; paths below are in
`local/reference/gta-reversed/source/game_sa/`), **[?]** not verified, from general
knowledge of the game or of OpenStreetMap. Nothing in this note was tested in game.

## 1. How the stock game does ambient boats

- Boats use the car path network. A vehicle node with flag bit 7 is a water node.
  The stock files hold 1,596 of them; 1,507 are one connected network, the rest small
  ones. Boat nodes always carry bit 12 (not highway) [R
  `docs/research/path-nodes-format.md:83`, `:104`]. There is no separate file or node
  type: "Cars, boats, race tracks" share one [G `PathFind.h:23`].
- Route search does not step between a water node and a land node unless asked to
  [G `PathFind.cpp:423`]. So a boat network may touch nothing else.
- The game asks for boat models only when a water node lies within 80 m of the
  camera, tested every 128 frames below 500 m height [G `Streaming.cpp:3707`,
  `PathFind.cpp:743`]. It then keeps two boat models loaded, at times a third, picked
  from the car group "Boats", with driver models for each [G `Streaming.cpp:3219`].
- That group in the install: squalo, speeder, reefer, tropic, coastg, dinghy,
  marquis, jetmax [I `data/cargrp.dat` line 37]. `vehicles.ide` gives boats the classes
  `workerboat` (reefer, dinghy, marquis), `leisureboat` (speeder, tropic, launch) and
  `ignore` (predator, squalo, coastg, jetmax) [I].
- The spawn itself is `CCarCtrl::GenerateOneRandomCar` (0x430050), which the reference
  has not rewritten [G `CarCtrl.cpp:469`]. So how often a boat is chosen over a car,
  how far from the player, and how the zone's car mix weighs the two boat classes are
  **not known** from reading. Random vehicles stop at 45 in all [G `CarCtrl.cpp:489`];
  boats share that count [?].
- People: an ambient boat gets a driver the way a car does (the driver models are
  loaded with the boat model, above). Passengers on boats: not known.
- Police boats chase on water with missions of their own [G `CarAI.cpp:194`]. Not
  wanted for a first stage; noted so nobody is surprised.

Open questions that only the game answers: does a boat spawn on a water network a few
hundred metres long (a pool) or does it need long runs; does it follow a narrow
channel or cut corners over the bank; what speed it cruises at; whether it needs the
zone's car info to name a boat class (zone car info carries two boat classes, as
Brick Island's script sets them [R `docs/research/brick-island-notes.md:120`]).

Prior art: Brick Island writes a ring of 60 water nodes round its island, 18 m past
the shallows, as path type 2 [R `docs/research/brick-island-notes.md:83`].

## 2. What this project's path writer needs

What exists [R]:

- The compiler takes `VehicleEdge(..., boats=True)` and sets bit 7 and bit 12
  (`engine/src/saearth/generate/pathnodes.py:110`, `:138`, `:1232`;
  `_pathformat.py:45`). Flood-fill ids are derived, so a separate boat network gets
  its own (`path-nodes-format.md` section 7). The comparison with the stock files
  covers the stock boat nodes. No build has ever passed a boat edge.
- The build's path graph comes from the road graph only
  (`engine/src/saearth/build/terrain.py:411`, edges made at `:499`).
- The built water is known exactly since Part 1 of this work:
  `water.BuiltWater.depth` (`engine/src/saearth/generate/water.py:2425`) gives the
  drawn level less the final ground at any point, and `boatwater.floats`
  (`engine/src/saearth/generate/boatwater.py:62`) is the one rule for "a boat floats
  here".

What a water-node stage would add (a generation stage that writes a layer; the
existing path writer writes the files, rules 5 and 6):

1. **Navigable mask.** Lattice cells (2 m) with built depth of at least
   `BOAT_MIN_DEPTH_M` (1 m), eroded by a boat's half width plus a margin, so the mask
   is where a hull's centre may be. Pier decks and bridge piles are taken out.
2. **Channel centre lines.** Per water region (one level each): for a river or canal
   the mapped centre line where it lies in the mask (`water._stem`, `water.py:715`),
   moved to the mask's own middle where it does not; for a lake a closed loop at a
   fixed distance inside the mask's edge. A line is kept only where the mask is at
   least a channel width wide (own choice to settle in game, about 12 m: two boats
   pass). Narrow channels (`CHANNEL_DEPTH_M` 0.8 m, `water.py:145`) fail the depth
   test and get no boats; that is right, they are creeks.
3. **Nodes.** Points every 30 to 60 m along each line (stock car nodes are tens of
   metres apart), z at the water level, one lane each way, `boats=True`, low spawn
   probability to start. Ends: a line that stops (a weir, the map edge, shallows)
   joins a small turning loop inside the mask so a boat is never sent to a dead end.
4. **Networks never cross a level change.** Each region's lines are a network of
   their own. See section 4.
5. **Budget and findings.** Node counts go through the compiler's existing limits. A
   region too small for a loop gets none, with a note.
6. **Models.** The boats group and its driver peds must be in the map's slim base
   archive and the zone car info must allow them. Which files that touches is not
   checked here.

At a dam or weir (general rule): the navigable mask ends a fixed distance short of the
mapped line on both sides (own choice, about 25 m: a boat at cruise speed needs room
to turn), so no path node and no link lies on or over it. The player's own boat is
kept off it by geometry, not by paths (section 4).

## 3. What the tool reads for water today, and what is missing

Read today [R]:

| Tag | Fetched in | Used for |
|---|---|---|
| `natural=water`, `waterway=riverbank`, `landuse=reservoir/basin`, centre lines `waterway=river/stream/canal` | `fetch/water.py:138` | bodies, levels, beds, water planes |
| `leisure=marina/slipway` | `fetch/parking.py:101` | a moored boat (`generate/parking.py:307`, `:1616`); a slipway that is a road is graded into the water (`water.py:1270`) |
| `waterway=boatyard` | `fetch/parking.py:104` | treated as a marina (`parking.py:309`) |
| `man_made=pier` | `fetch/parking.py:102` | a deck over the water with piles (`generate/piers.py`), boats beside it |
| `man_made=breakwater` | `fetch/parking.py:102` | fetched, **used by nothing** (`site_kind` has no case for it) |

Missing. Stock model names below were read from the install's IDE files [I]; their
sizes and looks were **not** checked, and none was placed. "Generated" means geometry
the tool makes itself with stock textures, as piers are today.

| Tag | What it is | How it could be drawn |
|---|---|---|
| `waterway=dam`, `waterway=weir` | a wall or sill across a river | section 4: generated body (the stock dam pieces `dambit*`, `dam_gen*` are one huge dam, not a kit) |
| `waterway=lock_gate`, `lock=yes` | canal locks | two levels as at a weir; gates generated; later |
| `man_made=quay`, `waterway=dock` | a hard edge, a basin | generated wall and apron (the bank cut vertical along the line); stock `des_quaybase`, `des_quayramp` to look at; dock clutter exists in the kit (`DockBarr1_LA`, `DockCrates1_LA`, `docs/research/lived-in-kit.md:155`, `:298`) |
| `man_made=jetty` (in use beside `pier` [?]), `mooring=*` | small landing | the pier rule with a narrower default; stock `sw_jetty`, `des_ranchjetty`, `cxref_woodjetty`, `xjetty01` to look at |
| `man_made=breakwater`, `man_made=groyne` | rock wall in the water | generated bank of rock texture rising over the level; keeps boats and the navigable mask out |
| `amenity=boat_rental` | hire place | a moored boat or two at the nearest bank (the marina rule, smaller count); a name board |
| `amenity=ferry_terminal`, `route=ferry` | a landing and a line | a pier or quay at the terminal; the route as a boat path edge between two terminals is the natural first "boats with people" on a river with a ferry |
| `leisure=bandstand` | a small roofed stage | generated: a round or square platform with posts and a roof (the roof-on-posts builder the shops use) |
| `amenity=theatre` + `theatre:type=amphi`, `building=grandstand` | open-air seating | generated stepped ground (terraces graded like stairs) and a flat stage; stock `ci_astage`, `ci_bstage` to look at |
| `leisure=swimming_area`, `leisure=beach_resort` | marked water | no boats inside (taken out of the navigable mask) |

The regatta the test place is known for needs none of these to exist as water, but it
wants the bank side: slipway, boathouse (a building today), a bandstand or
amphitheatre if mapped, and a clear straight course (section 5).

## 4. Dams and weirs

How levels are decided today [R `engine/src/saearth/generate/water.py`]:

- One flat level per body; a river gets a few flat reaches stepping down
  (`estimate_levels`, `:824`). Mapped polygons that overlap are one body; polygons that
  only touch stay separate, each with its own level (module text, `:9`).
- A lake, reservoir or pond takes the dominant flat value of the elevation data when
  40 % of its samples sit on it (`FLAT_SHARE`, `:91`, `:887`). A river's reaches split
  where the profile along the centre line has fallen 1 m (`REACH_STEP_M`, `:99`; 2.5 m
  for narrow ones).
- No tag of a dam or weir is read anywhere. A dam is found only if the mapper split
  the water into two polygons there, or if the elevation data shows the step and the
  reach rule happens to cut near it. A reach cut is placed between two 150 m bins, so
  it can sit up to about 75 m from the real structure.
- At a step the carve keeps the upper side's last row of bed nodes `SILL_M` (0.3 m)
  under the upper level, "so the step reads as a weir" (`:108`, `:1491`). But the
  carve only ever lowers ground (`:1511`), so where the elevation data already reads
  the lower water at those nodes there is no sill at all.
- Each level is covered by its own rectangles; a rectangle never uses another level's
  water (`cover_water`, `:2194`). Nothing draws a wall, a crest or falling water.

What the real build has at the test place's dam [V]:

- The dam is mapped as a `waterway=weir` way, 221 m long. It reaches the water cache
  as a member (outer ring part) of two multipolygons, a river and a reservoir, with
  its tag kept (`fetch/water.py:53` keeps `waterway`). No stage reads the tag.
- Because the mapper drew two polygons, the build has **two levels** meeting within
  a few metres of the mapped line: the pool at 165.0 m (game z 32.5, the flat
  value of the elevation data) and the river below at 163.5 m (game z 31.0). A step of
  1.5 m.
- The built ground along the line: the last upper row of grid nodes stands at game z
  31.1, which is 1.4 m **under** the pool and 0.1 m over the lower water. Beds are 3 m
  deep above and 4 m below. So there is no crest above either water.
- The water planes: the upper rectangles end on the line (stepped in 2 m), the lower
  begin there. The drop is not drawn. What the player sees is the upper plane ending
  in the air with the lower plane 1.5 m below it [read from the rectangles; not seen
  in game for this note].
- Boats: nothing keeps a boat off the edge. What a boat does when it runs off the end
  of a water plane was not tested.

Proposed general rule (for the owner to confirm; no place named in code):

1. **Read the line.** Fetch `waterway=dam|weir` ways (and `lock_gate`) with the water
   query. A structure line that crosses or bounds water is a level break.
2. **Two levels at the line.** Split the body's cells at the line (the side of the
   line, not the chainage bin), so a reach boundary lies on it exactly. Each side is
   levelled from its own samples as today; the upper side may use the flat value
   (pools read flat). If both sides come out within `LEVEL_SNAP_M` the structure is
   drowned or the data cannot show it: one level, body still drawn, a note.
3. **A body on the line.** Generated geometry, a strip as wide as the mapped line's
   `width` tag or a default by kind: for a weir a low sill with its crest a little
   **above** the upper level at the banks and just under it over the spillway (so
   water appears to run over), for a dam a wall with a walkable or drivable crest (a
   road mapped on the dam already grades as a road and must be carried by the wall).
   The ground under the strip is raised, which the carve does not do today: this is a
   new step after the carve, like the flood banks (`build/glue/streetglue.grade_banks`).
4. **The fall.** A sloped face from the upper level to the lower along the spillway,
   textured as moving water with collision as ground. Water planes are axis-aligned;
   a quad's corners may stand at different heights (the exe interpolates them for the
   water level and for drawing; the rapids between the reaches of one river use this,
   docs/spikes/116), but a fall this steep is still better drawn as a face. A particle effect for foam is
   optional and later (`docs/research/stock-model-effects.md`).
5. **Boats kept off.** The raised crest is the barrier for the player's boat on both
   sides: a hull cannot cross ground above the water. Ambient boats stop short by
   the path rule in section 2. Moored and hidden boats already need depth and turning
   room (`boatwater.floats`), which a 25 m keep-out near the line would tighten.
6. **Findings.** A structure line that crosses no built water, or whose two sides
   could not be told apart, is a finding with the line's feature ID.

Costs to check before building: each extra level costs water rectangles and corners
(limits 301 and 1,021; the test build stands at 275 and 1,017 [V], so a second map
with many weirs will hit the corner limit and the budget rule `_choose_groups`, `:2105`,
will drop water). A crest above the water also changes the swim-out check
(`generate/waterexit.py:352`).

## 5. Boat races (later)

A course is a list of checkpoints on built water, each passing `boatwater.floats` for
the race boat with a wider turning circle, never across a level break, with a start
beside a slipway or pier. The mission side follows the generated-mission templates
(`docs/research/gameplay-loop-plan.md`); the stock boat school and races are scripted
with world constants and are not reusable (`docs/research/stock-side-jobs.md:221`).
Listed in `docs/PLAN.md` as a candidate, not started.

## 6. Staged plan, smallest first

| Stage | What | Needs | How to test in game |
|---|---|---|---|
| 0 (done in code, not built) | Boats only on built water; slipways dip in | Part 1 of this work | Lock Haven: the slipway dinghy floats about 13 m off the ramp; drive a car down the ramp into the water; launch the dinghy |
| 1 | One hand-made water loop | a spike script that adds `boats=True` edges on the test pool from a list of points; boats group and drivers in the base archive | stand on the bank 10 minutes: does a boat spawn, with a driver, does it follow the loop, how fast; then the same on a river reach. Answers the open questions of section 1 |
| 2 | Read dams and weirs; split levels on the line | fetch change, level split, findings | Lock Haven's weir: two levels exactly on the line; count rectangles and corners before and after |
| 3 | Weir and dam bodies, the fall, the keep-out | generated strip, ground raise after the carve, a look from stock textures | drive a boat at the weir from both sides at speed; swim at it; walk the crest; look from the bank |
| 4 | Water nodes by rule | navigable mask, centre lines, loops, budget, switch per map | three test places from `docs/test-places.md`: a pool behind a weir, a long river, a coast with a harbour; frame rate reported as a cost |
| 5 | Docks and landings | quay, jetty, breakwater, boat rental, ferry terminal and route | a place with a mapped harbour; boats moored at quays; ferry path between terminals |
| 6 | Bandstand, amphitheatre | two generated building forms | a place that has them mapped |
| 7 | Boat races | course rule, mission template | one generated race on the pool |

Stage 1 comes first on purpose: every later rule about node spacing, channel width
and turning loops depends on how the game's boat driver behaves, and that is not
known from reading.

## Sources

- This repo: files and lines as cited above.
- gta-reversed (reference checkout, documentation only): `Streaming.cpp`,
  `PathFind.cpp`, `PathFind.h`, `CarCtrl.cpp`, `CarAI.cpp`.
- The user's install, read only: `data/cargrp.dat`, `data/vehicles.ide`, object names
  in `data/maps/**/*.ide`.
- The real build's state (read only): `local/spikes/campus/library/maps/lock-haven-pa/
  build/stages/world/state.pickle` and the map data cache beside it.
- Path file format: the GTA modding wiki's paths page, as checked against the stock
  files in `docs/research/path-nodes-format.md`. Not read again for this note.
- OpenStreetMap tag meanings (`waterway=dam`, `weir`, `dock`, `lock_gate`;
  `man_made=quay`, `breakwater`, `groyne`; `amenity=ferry_terminal`, `boat_rental`;
  `leisure=bandstand`; `theatre:type=amphi`): the OpenStreetMap wiki's tag pages, from
  memory; the pages were not fetched for this note. `man_made=jetty` is marked [?].
