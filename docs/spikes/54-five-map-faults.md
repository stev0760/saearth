# Spike 54: faults from the five-map play-test (reports 113 to 140)

Date: 2026-11-27, night. **Offline only.** No game was launched, and nothing in `local/work-copy` or
`local/library` was written. Two full builds were confirmed from a private copy of the library in
`local/spikes/g54/library`: Cochem, and Rural Test. A first Cochem build was also
started, and it stopped at the kit stage because another agent's kit edit was half done. Scripts
and outputs are in `local/spikes/g54/`. The engine code is uncommitted and the generator version is
not bumped.

Words used:
- **measured**: read from the build files, from the built terrain collision, or from a stage rerun
  on the cached data;
- **offline rerun**: the stage's own code rerun on the cached library data without a build (road
  grading is left out where noted);
- **inferred**: my reading of those numbers. Nothing here was checked in game.

The work was done in four parts: faults 1 and 8 by me, and three forks (2 and 9; 3 and 7;
4, 5 and 6). Two owner decisions arrived during the work:
- Ammu-Nation takes substitutes again.
- Disused and abandoned railways are drawn as old lines.

Hedges and orchards moved to the biome agent. The hedge code was already finished and tested, so it
stays in (section 9).

## Result in short

| Fault | Cause | Rule | Measured |
|---|---|---|---|
| 1 Cochem pit | The 4.2 km Kaiser-Wilhelm rail tunnel (two bores) was graded as a cutting down to track level | A tunnel with hill over it keeps the hill: no bed, no grading, a headwall at each portal, the train runs on through the hill; a route cut deeper than 25 m is kept as an unmapped tunnel | Bed grade -236.5 m -> -19.1 m; road grading +115.0/-82.5 m -> +21.2/-26.8 m; built collision at the report spot: lowest ground 146.6 -> 316.0 |
| 2 Floating water | Reach level from an averaging (isotonic) fit; no check against the ground at the edge | Running minimum downstream; sheet at most 0.5 m over the ground outside its edge; untagged river width from the valley floor | Rural Test built collision: water edge hanging over dry ground 3,740 m -> 670 m |
| 3 Stock models on slopes | Stand-in levelling only raised nodes inside the footprint, with no cut and no limit | Levelled pad (cut and fill) under every stock model, a foundation skirt where a gap remains; ground rising over 3.0 m under it: the generated building instead | Offline: 31 kept, 7 refused over five maps; the Bellefonte chapel (reports 118-119) refused |
| 4 Start inside a building | Start fixed at (0, 0) | Starter safe house's exit; else a road verge nearest the centre, clear of footprints, water and keep-outs | Kiruna start (0, 0) inside a 5,711 m2 hotel -> (1045, -163); Cochem build: start (-108, 1220) |
| 5 "Invisible Pay 'n' Spray" | Not a spray: three 5 m footways tagged `bridge=yes` across a road deck were drawn as footbridges whose railings stood across the lanes | A footway bridge on a deck with no 3 m run off it is a crossing on the deck, not drawn | Cochem build: 3 caught, at exactly the three report spots; Lock Haven 0 of 6 (offline) |
| 6 Dropped buildings silent | Drops kept only an ID and a reason | Every dropped or replaced footprint is a finding with reason, area and position; mapped and at least 1,000 m2: high | Rural Test build: 375 dropped plus 11 replaced as findings (6 high, all crossing the map edge) |
| 7 Porch post in front of the steps | A generated porch's middle post lands on the door axis, where the steps come down | Posts keep the stair bay clear (moved beside it, or dropped) | Code rule and tests; not counted per map |
| 8 Rail leftovers, negative clearance | Live fragments of otherwise disused lines; rail bridges over roads with the road above the rails | Fragments under 300 m that join no route and no old line are not drawn; disused and abandoned lines drawn as old lines; roads under rail bridges lowered up to 6 m, otherwise a finding | Rural Test: 8.5 km of old line drawn for 7,346 triangles; Cochem: 6 roads lowered, 4 reported |
| 9 Hedges | Mapped hedges skipped | Built as a solid hedge block (stock texture) | Rural Test build: 10 runs, 1,083 m |

## 1. The Cochem pit (reports 126-131, about (-1063, -2340))

### Cause (measured)
- The map data has two parallel bores of the Kaiser-Wilhelm tunnel:
  - `osm:way/117044815`, `tunnel=yes`, `layer=-2`, 4,238 m, from (-183, -172) by Cochem station to
    (-1647, -4148), past the south-west map edge;
  - `osm:way/23428995`, 4,202 m, beside it.
- The train route ran through the first bore. `build_beds` gave the route one bed with no tunnel or
  bridge flag, so `grade_beds` set the ground along the whole bore to the rail height (offline rerun
  of the stage, `railgrade.py`):
  - log "beds graded before roads ... up to +10.23 / -236.48 m", reproduced exactly;
  - deepest cut 236.5 m at (-1225, -3000), where the bore crosses the map edge;
  - 2,003 grid nodes cut more than 20 m.
- The second bore got its own bed (beds off the route carried only the bridge flag), so it was dug
  as well.
- The roads over the hill were then graded back up to their own level across the trench:
  - "grading moved ground by up to +115.0 / -82.5 m", with the maxima at (-938, -2138) and
    (-800, -1700), both on the tunnel line;
  - inferred: these are the sheer sides. The "tall brick walls" are buildings standing on the cut
    ground with their foundations hanging down, and 43 `rail_building_on_bed` findings sat on the
    bores' keep-out strip.
- The two "negative clearances" in the Cochem log (`osm:way/24870839#6` over `117044815#0`, -0.36 m
  and -0.93 m) were roads over the bore. They are gone with the fix.
- Road tunnels: the map has none longer than 31 m. All 15 are short underpasses. The road rule
  already leaves long road tunnels undrawn: they are not graded or meshed, the ground beside them
  is protected, and they are listed as "unsupported" (section "Road tunnels" below).

### Rules (`generate/rail.py`, `generate/railbed.py`, `generate/bridges.py`, `build/glue/railway.py`)
- **A mapped tunnel keeps its hill** when somewhere along it the ground stands at least 6.0 m over
  the straight line between its portals (`held_tunnels`). That is 5.5 m of train
  (`tunnel_cover_m`) plus the bed and rail lift. A run of tunnel edges is taken whole. A tunnel
  with less cover anywhere along it is drawn as open track: a covered way at ground level, or a
  mapping slip. On Cochem that is the 24 m "tunnel" in the wildlife park's ride, `osm:way/1084317919`.
- **No bed is drawn or graded in a kept tunnel.** The route bed is split into pieces at tunnel spans
  (`TrainRoute.tunnel`). Tunnel edges off the route get no bed. No keep-out strip is made there,
  so buildings, trees and props on the hill are left alone.
- **The train still runs through.** Its track nodes stay in the track file, running straight
  between the portal heights.
  - A tunnel that runs out of the map has no far portal. It now holds the height of the portal it
    has, instead of climbing to the hilltop at the route's end (`_route_geometry`).
  - On Cochem the route's south-west end and its turn-round now lie inside the hill, 900 m past the
    map edge. The train enters the portal by the station and is never seen again until it comes
    back. This was chosen over ending the route at the portal, where the train would turn round in
    plain view.
  - Track z inside the tunnel: 95.5 to 106.1 m (metres above sea level). Least cover over the rails
    11.2 m, median 220 m.
- **Portals** (`RailPortal`, `plan.portals`). A portal sits at the last bed point before each kept
  tunnel inside the map, facing into the hill. Its height is taken from the bed after the beds off
  the route are put on the ground (`portals_on_beds`).
  - The beds grade the ground at most 12.5 m (one cell) past the portal line, and there only
    where the cut stays under 8 m. Behind that the hill is held (`portal_hold`), and the settle
    step leaves it alone too.
  - The headwall is built by `bridges._portal_walls` in the bridges' concrete look, with collision.
    - It is an upright slab from 1 m under the ground up to the hill 25 m behind it, at least 8 m
      and at most 20 m over the rails, and 1 m thick.
    - It has an opening 1.2 m wider than the bed on each side and 6.5 m high, with no collision.
    - A dark face is set back in the opening, drawn only.
    - Bores side by side share one wall: within 25 m of each other and facing the same way.
  - Cochem has 2 portals (the two bores by the station, one wall).
- **The 25 m cut cap.** A stretch of the route that would need a cut deeper than 25 m is kept as a
  tunnel the map data does not have, from where the cut first passes 8 m. It gets portals at both
  ends and a medium `rail_cut_too_deep` finding.
  - No real map triggers it. The deepest bed cuts elsewhere are 10.7 m (Lock Haven), 15.2 m (Rural
    Test) and 17.9 m (Bellefonte), all unchanged.
- **Findings:** `rail_tunnel_shallow` (low) where a kept tunnel's cover drops under 5.5 m away from
  its portals. None on the five maps.
- **The derail rule** is still waived on mapped tunnels only, unchanged.

### Numbers
Offline rerun of the rail plan and bed grade (`local/spikes/g54/railgrade.py`, output
`railgrade_final.txt`):

| | Cochem before | Cochem after | Lock Haven before | Lock Haven after |
|---|---|---|---|---|
| Bed grade, most cut | 236.48 m | 19.08 m | 10.74 m | 10.74 m |
| Bed grade, most fill | 10.23 m | 10.23 m | 14.62 m | 14.62 m |
| Grid nodes moved by the beds | 4,707 | 2,192 | 5,530 | 5,489 |
| Nodes cut more than 20 m | 2,003 | 0 | 0 | 0 |
| Road grading, max up / down | +115.0 / -82.5 m | +21.2 / -26.8 m | +19.4 / -21.2 m | +19.4 / -21.2 m |

Lock Haven moves 41 fewer nodes: one 45 m track fragment is no longer drawn (section 8), and the
approaches to its two off-route rail decks no longer fill under the deck ends.

Cochem build (measured, built terrain collision, `pit.py`), game z:

| Box | Old build: lowest / median ground | New build: lowest / median ground |
|---|---|---|
| Report spot (-1100..-1020, -2380..-2300) | 146.6 / 296.4 | 316.0 / 321.6 |
| On the bore (-960..-900, -2180..-2100) | 116.6 / 144.5 | 323.2 / 326.3 |
| By the portal (-240..-150, -230..-150) | 51.5 / 54.7 | 47.2 / 71.2 |

The pit is gone. Other measures from the Cochem build:
- road grading +21.2 / -26.8 m;
- `rail_building_on_bed` findings 43 -> 9;
- bed fit (ballast top over the final ground) worst +17.41 m -> +8.84 m.

The settle step under the beds lowered one node 14.6 m right behind the town portal. That build ran
before the settle step was told about portals; it now leaves the hill there. A rerun of the step
offline gives at most 7.1 m, at (1537, 1500), which is not near a portal. The old build's figure
was 34.2 m.

### Road tunnels (chosen, not changed)
The terrain is a height grid. A bore through it would need the grid cut open plus a tunnel model,
LOD and collision. The existing rule stays: a long road tunnel is not drawn, the hill is kept and
the road ends at the portals. The five maps have no long road tunnel to try a headwall on. The
short road tunnels under railways are drawn as a gap in the road under the rail embankment. On
Cochem these are the seven residential `osm:way/327238xx` ways, 9 to 16 m long. They are listed in
the rail separations line with the rails 0.1 to 0.6 m over the road. **Not done:** a rule for them,
which would be the road lowered under a rail deck, as in section 8.

### Road grading cap (not done)
Road grading reports its maxima in the log. No road cut or fill is capped. After the tunnel fix the
worst on the five maps is 26.8 m, at (-1212, 525) on Cochem's hillside roads. Capping it would part
the road surface from its ground; a finding would be the next step.

### In-game checks wanted (Cochem, game coordinates)
1. (-1063, -2340), the report spot: the hill is whole and there is no pit. The road at (-938, -2138)
   lies on the hill with no wall beside it.
2. The portal by Cochem station at about (-190, -170):
   - one concrete headwall with two dark openings, the hill rising behind it;
   - a train enters the left opening and does not reappear;
   - whether the wall's collision lets a train through (it should: the opening has none);
   - what a player riding or driving the train sees inside the hill.
3. Watch a train come back out: it turns round about 900 m past the south-west map edge, inside the
   hill.

## 2. Floating water (spike 52 section 2; Rural Test reports 137-139, Bellefonte 120-121)

Done by a fork. Rules in `generate/water.py`; tests in `engine/tests/test_water_no_floating.py`.

- **Cause** (spike 52, confirmed): each reach took a fitted mean level, which averaged a dip and the
  bump after it. Nothing compared a level with the ground just outside the water's edge.
- **Rules:**
  1. A reach's level is the lowest data at or upstream of each 150 m bin (a running minimum), never
     a mean.
  2. No water stands more than 0.5 m above the ground in a ring 2 to 6 m outside its edge (10th
     percentile, other water left out). Lakes and ponds are capped as a whole, rivers per bin, and
     a capped bin starts a reach of its own.
  3. An untagged `waterway=river` takes its valley floor's width, between 6 and 20 m.
- **Offline rerun** (no road grading):

| | Rural Test | Bellefonte | Lock Haven |
|---|---|---|---|
| Hanging edge | 3,722 -> 1,214 m | 1,578 -> 774 m | 432 -> 156 m |
| Worst hang | 8.53 -> 4.98 m | 4.87 -> 3.09 m | 3.67 -> 1.21 m |

  - Lock Haven's Susquehanna is unchanged (163.5); Fishing Creek goes from 172.66 to 172.1 / 170.22.
  - Rural Test's ponds:
    - `a map feature`: level 258.89 -> 254.23, hanging edge 148 -> 34 m;
    - `a map feature`: level 253.14 -> 251.62, hanging edge 180 -> 64 m.
  - At reports 137-139 the hanging edge goes to 0.
- **Rural Test build** (measured on the built collision with spike 52's `wateredge.py`):
  - water edge hanging over dry ground 3,740 m -> 670 m;
  - quads 291 -> 120;
  - quads with 10 m of edge hanging at least 1 m: 105 -> 20; at least 2 m: 101 -> 9.
- **Left:** creek reaches up to about 2.9 m at (-1536, 1100) and (-1362, 1076). Using the 2nd
  percentile instead of the 10th halves this, but sinks Lock Haven's Fishing Creek to one reach.
- **In game:**
  - Rural Test (-575, 562), (-613, 614), (-576, 500): no raised sheet;
  - Rural Test ponds (-1184, -1982) and (-2756, -1731);
  - Bellefonte (-1033, 2665).

## 3. Stock models on slopes (Bellefonte 118-119, Rural Test 113-114)

Done by a fork. New file `generate/standin_pad.py`; changes in `standins.py`, `business.py`,
`buildings.py` and `build/glue/facades.py`.

- **Cause** (measured on the built collision): `flatten_for_standins` only raised grid nodes inside
  the footprint to the highest corner. It never cut, and it had no limit.
  - The Bellefonte `chapel_SFN` at (-573, -47) stood up to 9.30 m over the ground. The "porch on
    stilts" in report 119 is the chapel model's own portico.
  - The Rural Test `cunts_ammun` stood up to 3.72 m over the ground.
- **Rules:**
  - If the ground under the model rises more than 3.0 m, the stock model is not used and the
    generated building stays.
  - Otherwise every node of the cells under the footprint is set to the middle of the ground's
    range: a pad cut into the slope and built up from it.
  - A foundation skirt goes down to the ground wherever a 5 cm gap remains.
  - Preset stand-ins and the services' stock exteriors follow the same rule.
- **Numbers, offline:** 31 kept and 7 refused over five maps.
  - The Bellefonte chapel is refused (5.7 m rise).
  - On the kept models the pad cuts up to 3.94 m and fills up to 3.03 m.
- **Rural Test build:**
  - the pads cut up to 2.72 m and fill up to 2.59 m;
  - "farm: slope 2" is kept as the extrusion;
  - the Ammu-Nation at (233, 1332) is kept, on a pad;
  - a second Ammu-Nation lot was refused as too steep.
- **Cochem build:** pads cut up to 4.45 m and fill up to 3.25 m; 1 church and 4 farms refused for
  slope.
- **Generated porches:** they are drawn down to the foundation only where the drop is small. Stairs
  on slopes were read in the code, not audited.
- **In game:**
  - Bellefonte (-573, -47): a generated church, with no view under it;
  - Rural Test (233, 1332) from (239, 1322): the Ammu-Nation on a pad with a skirt;
  - Lock Haven's Cluckin' Bell at (1670, -1490): its skirt.

## 4. New-game start (Kiruna report 134)

Done by a fork. New file `generate/start_point.py`; `build/terrain.py play_places(start=)`.

- **Cause:** the start was fixed at (0, 0). On Kiruna (0, 0) lies inside `osm:way/1307028978`, a
  5,711 m2 hotel. Its walls are drawn from outside only, so from inside the player sees open ground.
- **The bar in the sky** (inferred from the tile model faces): the hotel's parapet faces seen from
  inside the footprint. It needs no rule of its own.
- **Rule:**
  - Start at the starter safe house's exit.
  - Otherwise, on a road verge nearest the centre: 2 m off a vehicle road that is not a bridge,
    tunnel, motorway or trunk.
  - That spot is at least 1.5 m clear of footprints, water and keep-outs, on ground no steeper than
    0.35.
  - The restart fallback and the places file's `spawn` line use the same point.
- **Starts:**

| Map | Start | How measured |
|---|---|---|
| Kiruna | (1045, -163) | offline |
| Lock Haven | the starter house exit | offline |
| Cochem | (-108, 1220) | built |
| Rural Test | (363, -147) | built |

  The starter house can be 1 km or more from the centre.
- **Not done:** the heading at start (`scm/`).
- **In game:** new game on Kiruna: the player stands outdoors at about (1045, -163) and there is no
  bar in the sky.

## 5. "Invisible Pay 'n' Spray" (Cochem reports 122-124)

Done by a fork. `generate/bridges.py` (`FOOT_MIN_RUN_M`, `_crosses_deck`).

- **Cause** (measured in the model files and the places file): there is no spray set or forecourt
  box within 500 m. The radar blip in the pictures is a Cluckin' Bell.
  - The dark slabs are the 1.6 m steel railings of three 4.5 to 5 m footways tagged
    `bridge=yes layer=1` across the road deck: `osm:way/418281544`, `325218977` and `352113152`.
  - `bridges._walkways` drew them as free footbridges.
- **Rule:** a footway bridge that touches a road deck, with no part off the deck 3 m long, is a
  crossing on that deck and is not drawn.
- **Numbers:** Cochem build "3 footway crossings on a deck not drawn"; Lock Haven 0 of 6 (offline).
- **Lane count** (checked): read correctly. `osm:way/572872575` and `325218976` are `lanes=2` (one
  lane each way, 6.6 m); Moselstrasse `osm:way/31359630` is `lanes=2`.
- **Not done:** the spray placement rule is unchanged. It already keeps 1 m off carriageways and
  decks. The forecourt-box fallback was not audited against decks and walks.
- **In game:** Cochem eastbound at (31, -119), (55, -118) and (248, -113): no slab across the lanes.

## 6. Dropped and replaced buildings as findings

Done by a fork. New file `generate/building_losses.py`; `model/buildings.py` (`dropped_where`);
`generate/building_clean.py`.

- **Rule:** each dropped footprint becomes a `building_dropped` finding, and each replaced one a
  `building_replaced` finding, with its reason, area and position.

| Footprint | Severity |
|---|---|
| Mapped, at least 1,000 m2, dropped or replaced | high |
| Other mapped, dropped | medium |
| Other mapped, replaced | low |
| Machine-detected | low |

  A summary line in the log lists the largest first.
- **Rural Test build:**
  - 375 dropped (6 high, 108 medium, 261 low) and 11 replaced;
  - the six highs all cross the map edge, the largest 29,584 m2 at (1920, 2913);
  - the big-box store strip (spike 50) is not a drop: it stays, and its spray pick is unplaced ("its
    building (21653 m2) is 132 times the stock garage").
- **Cochem build:** 696 dropped (3 high, all crossing the map edge) and 12 replaced.
- **Not done:** plain titles for the two new kinds in `api/findings.py` (the app agent's file).

## 7. Porch post in front of the steps (Cochem report 132)

Done by a fork. `generate/_facademesh.py` (`porch_posts`, `POST_BAY_CLEAR_M`).

- **Cause:** the house is generated. A porch over 5 m wide gets a middle post at its centre, and the
  porch and the steps are both centred on the door.
- **Rule:** no post within the stair's width plus 0.15 m either side. Such a post moves beside the
  stair if it stays on the deck, and is dropped otherwise.
- **In game:** Cochem (-104, 1210), and Lock Haven's safe house: no post at the top of the steps.

## 8. Railway leftovers, old lines, roads under rail bridges

Owner's decision (2026-11-27), which changed this task: disused and abandoned lines are drawn as old
lines. Razed and dismantled stay undrawn.

### Rules (`generate/rail.py`, `generate/railbed.py`, `build/glue/railway.py`, `build/pipeline.py`)
- **Old lines** (`railway=disused|abandoned`, class `disused`):
  - one bed per edge, laid on the final ground point by point (`drape_beds`), not graded;
  - no skirts and no keep-out strip (trees and buildings may stand on them);
  - never on a route; no level crossings, barriers or separations; not on the radar; no gap in the
    map-edge guard;
  - bridges and tunnels of old lines are not drawn;
  - drawn with the scrub ground look for the overgrown bed and the stock track texture tinted rust
    (vertex colours, `OLD_TRACK_COLOUR`).
- **Fragments.** A connected piece of live track under 300 m in all that joins neither the train
  route nor an old line (shares a node, or ends within 10 m of one) is not drawn, and gets a low
  `rail_fragment_not_drawn` finding with a "run trains here" fix. A live piece inside an old line is
  drawn with it.
- **Route bridges** are now decks: the route bed is split at mapped bridges, and those spans are
  bridge beds with piers like the beds off the route. Approach beds stop grading 1 m past a deck
  end and never fill what the deck spans (`bridge_holds`). Lock Haven's route has no bridges, so it
  is unchanged; Rural Test has 2, Bellefonte 3 and Cochem 3.
- **Roads under rail bridges** (`railbed.underpasses`). Where the ground at the crossing stands
  higher than the ballast top less the deck (1.4 m) and 5.0 m of headroom, the road is pinned down
  to that height (the level-crossing pins, with ramps at the road class's grade), up to 6 m.
  Otherwise a medium `rail_bridge_low` finding, and that bridge gets **no deck and no parapets**
  (`RailBuild.no_deck`): the rails are drawn at grade across the road.
  - Why: the built collision shows a deck's parapets there, standing across the road. At Rural
    Test (-1947, 2194) the highest-minus-lowest collision within 12 m went from 1.60 m (29 cells
    over 1 m) to 3.62 m (43 cells) with the new route deck. At Cochem (-43, 268) the old build
    already had the four off-route decks' parapets: 2.60 m, against 2.81 m in the new build
    (`wall.py`).
  - **Code only:** this came after the two builds, so neither build has it.
- **Separations note:** it now takes the nearest bed piece, and rail over road is no longer marked
  "(not drawn)", since rail decks are drawn now. A rail tunnel has no bed, so it no longer gives a
  negative "clearance".

### Numbers (Cochem and Rural Test from the builds; Lock Haven and Bellefonte from the offline rerun)

| Map | Old lines drawn | Fragments not drawn | Roads lowered under rail bridges | Left short (finding) |
|---|---|---|---|---|
| Rural Test | 19 beds, 8,475 m, 7,346 triangles | 0 (the stub at (-526, 592) is drawn as part of the old line; its two `rail_line_dead_end` findings are gone) | 0 | 1: `a map feature` under `663363597` at (-1947, 2194) |
| Lock Haven | 5 beds, 1,785 m | 1 (45 m at (1609, -1298)) | 0 | 0 |
| Bellefonte | 16 beds, 11,506 m | 0 | 0 | 0 |
| Cochem | 0 | 1 (64 m in the wildlife park, (-366, 1056)) | 6 (up to 6.0 m) | 4: four tracks over `osm:way/25885121` at (-43, 268), 6.1 m short |

- The Rural Test shortfall needs 8.2 m. The 30 m elevation data puts the bridge's ends lower than
  the road. Raising the rail on ramps would be the other half of a fix. **Not done.**
- Report 137's "pair of grated ramps" at (-575, 562) is inferred to be that stub's ends or the
  creek. It was not settled offline.

### In-game checks
- Rural Test: an old line, rusty rails in a grassy bed, along the disused line west of
  Rural Test (e.g. near (-530, 590)), with no trains and no barriers where it crosses roads.
- Rural Test: the tourism line crossing the secondary road at (-1947, 2194). After a rebuild:
  rails at grade across the road, no deck and no railing in the lanes (finding).
- Cochem: the roads lowered under the rail bridges at (-173, -134) and (1899, 1442). Check that the
  ramps drive.
  - Measured signal that the pins near the station did not break the town's roads (old build
    against new): `rough_road` 241 -> 225, `junction_step` 181 -> 171, `grade_break` 62 -> 55.
- Cochem (-43, 268): after a rebuild, no parapets across road `osm:way/25885121` under the four
  tracks.

## 9. Hedges (moved to the biome agent; code kept)

- A mapped `barrier=hedge` is built as a solid, collidable block about 1.6 m high and 0.9 m thick,
  in the stock texture `ws_woodyhedge` (name only).
  - Files: `generate/kit.py`, `kit_style.py`, `build/glue/kitglue.py`, `data/kit/stock-kit.txt`,
    `data/textures/stock-looks.txt`.
  - Rural Test build: "hedge:hedge 10 runs 1083 m".
- **Overlap:** the biome agent's hedgerows ran in the same build ("hedgerow: 758" in the kit
  line). `kit.py`, `kit_style.py` and `stock-kit.txt` now carry both. Which one owns mapped hedges
  is for the coordinator to decide.
- Orchards were not started.

## Owner decision (a): Ammu-Nation takes substitutes again

`data/services/stock-services.txt`: `fill=real` is removed from `ammu_nation`; hospital and police
stay strict. Measured with `service_state` on the library maps (`local/spikes/g54/ammu/count.py`):

| Map | Gun shops before | After |
|---|---|---|
| Lock Haven | 1 real | 1 real + 1 substitute ("Intoxalock Ignition Interlock") |
| Bellefonte | 2 real | 2 real + 1 substitute |
| Rural Test | 4 real | 3 real + 1 substitute: the real "a shooting club" gave way to "a dance shop" (spacing) |
| Cochem | 1 substitute | 1 substitute |
| Kiruna | 1 real | 1 real + 2 substitutes |

Two things for the owner:
- With substitutes allowed, a substitute can take a spacing slot before a real gun shop at a finer
  spacing (Rural Test).
- The substitute rule list matches odd shops: an interlock fitter, a dance shop. This is a selection
  question, not changed here.

## Checks

`python tools/dev.py check`:
- ruff is clean.
- mypy reports 8 errors, all in other agents' in-progress files: `scm/lift.py` and
  `tests/test_scm_missions.py` (mission scripting), and `tests/test_farmland.py` (biome).
- One typing slip in the fork's new `test_bridges.py` test was fixed here.
- Tests: 1,848 passed and 14 skipped. 2 failed in `test_scm_missions.py` (mission agent, in
  progress).

New tests:
- `test_rail_tunnels.py` (8: kept tunnel, deep cut, shallow tunnel, fragments, old line, route
  bridge, underpass, portal wall);
- `test_rail.py::test_classify` updated;
- `test_water_no_floating.py`;
- `test_standin_pad.py`;
- `test_start_point.py`;
- `test_building_losses.py`;
- one each in `test_bridges.py`, `test_facades.py` and `test_kit.py`;
- `test_service_picks_by_tag.py` updated.

## Files

- **Rail (faults 1 and 8):** `generate/rail.py`, `generate/railbed.py`, `generate/bridges.py`
  (portal walls), `build/glue/railway.py`, `build/glue/edgeglue.py` (old lines at the edge),
  `build/glue/texturing.py` (`area_mesh(own_colours=)`).
- **`build/pipeline.py`:** rail portals into the structures, old beds draped and drawn, the
  disused-lines log line.
- **The forks' files:** listed in their sections.
- **Scripts in `local/spikes/g54/`:**
  - `railgrade.py`, `settle.py`, `routebridges.py`, `railtun.py`, `roadtun.py`, `railkinds.py`,
    `sep.py`;
  - `pit.py` (built collision, old against new), `wedge.py` (water edges on the built map);
  - `ammu/count.py`;
  - the forks' `water/`, `slopes/`, `spawn/`, `spray/` and `drops/`.
- **Builds:** `local/spikes/g54/library/maps/{cochem,rural-test}/build`, logs
  `build-cochem.txt` and `build-nf.txt`. Neither is installed.

## Not done

- The road tunnel headwall, and the short road underpasses under rail embankments (Cochem).
- A cap or finding for road grading cuts.
- Raising a rail deck where lowering the road is not enough (Rural Test).
- Orchards.
- An audit of stairs on slopes.
- An audit of the forecourt-box fallback against decks.
- The start heading.
- Titles for the new finding kinds in the app.
- A Lock Haven build to confirm that it is unchanged: offline only. The rail bed grade differs by
  41 nodes; water, stand-ins and the start were rerun by the forks.

## Follow-ups (coordinator, same night; offline, no builds)

### 10. Gun shops: real matches always win, tighter substitutes
- **Selection rule** (`generate/poi_selection.py`, applies to every service): real matches are
  placed first, at every spacing level (the full spacing, then halved, as before). Substitutes then
  fill what is left, at the full spacing only. A substitute never takes a real match's place.
  - Test: `test_service_picks_by_tag.py::test_a_substitute_never_takes_a_real_matchs_place`.
- **Gun-shop substitutes** (`data/services/stock-services.txt`) are now outdoor and fishing shops,
  pawn shops and army surplus, with a hardware store (OSM `shop=hardware`, score 0.10) as the last
  resort.
  - Dropped: sports shops, Overture's `sporting_goods_store` (it matched "a dance shop"),
    `safety_equipment_store` (an ignition-interlock fitter), `country_store`, and Overture's
    `hardware_store` (it matched a welding-gas supplier).
  - The tag test is updated.
  - New rules (`shop=fishing`, `shop=military_surplus`) only find candidates after a rescan of the
    map's services. Selection does drop stored candidates whose rule is gone.
- **Gun shops per map** (`service_state` on the library maps, `local/spikes/g54/ammu/`):

| Map | Before (substitutes allowed, spike 54) | After |
|---|---|---|
| Lock Haven | 1 real + "Intoxalock Ignition Interlock" | 1 real + "Harbor Freight Tools" (`shop=hardware`) |
| Bellefonte | 2 real + "Rmc Ox-yoke Llc" (sporting goods) | 2 real |
| Rural Test | 3 real + "a dance shop" | 4 real (the a shooting club is back) |
| Cochem | "Sport Tries" (`shop=outdoor`) | same |
| Kiruna | 1 real + "Jaktia" + "Cramo" | same |

  Cramo is an equipment-rental firm that Overture files as `outdoor_store`. That is a data error,
  and a tag rule cannot tell it apart.
- **All services** (the selection rule is general):

| Map | Real picks / all picks, before | After |
|---|---|---|
| Lock Haven | 66 / 78 | 68 / 77 |
| Bellefonte | 57 / 74 | 60 / 73 |
| Rural Test | 49 / 69 | 55 / 69 |
| Cochem | 50 / 63 | 52 / 63 |
| Kiruna | 58 / 72 | 65 / 73 |

  Where the total drops by one (fuel at Lock Haven 6 -> 5, Kiruna 8 -> 7), denser real picks left
  no full-spacing room for a substitute.

### 11. Mapped hedges
Mapped hedges are mine and are unchanged (section 9). The biome agent skips boundaries that
already have one.

### 12. Deep road cuts and fills: a cap (`generate/roadcap.py`)
- **The worst case** (offline rerun of the grading stage, `roadcut.py`): Cochem (-1212, 525), a
  26.8 m cut. It is real relief, not a mapped structure.
  - The grid node is 23 m beside the tertiary road `osm:way/1173629297` on the Moselle valley
    side, the map's steepest ground ("steepest at (-1212, 512)" in the log).
  - The road's own profile follows its ground within a few metres. The cut comes from the side
    slope blending back up a ground about 27 m higher than the road.
  - The worst fill, +21.2 m at (1750, 1475), is the same: 24 m beside the tertiary road
    `osm:way/584670579` on a slope.
- **Rule** (the rail cap's idea and value): road grading may move a grid node off the carriageway
  at most 25 m (`CAP_M`). Beyond that the node keeps the terrain (its change is clipped to the cap,
  leaving a steeper bank) and the nearest road gets a medium `road_grade_capped` finding.
  - A change over the cap on the road's own ground (within half its width plus 2 m) is not
    clipped, because the road must stand on it. It gets a high `road_grade_extreme` finding.
  - Wired in `build/pipeline.py` straight after `grade_terrain`, with a log note.
- **Numbers (offline):**

| Map | Effect |
|---|---|
| Cochem | 2 nodes clipped (-26.8 -> -25.0 m), 1 finding on `osm:way/1173629297` |
| Lock Haven, Rural Test, Bellefonte, Kiruna | nothing clipped (worst -21.2, -15.0, -19.1, -7.8 m) |

- Tests: `test_roadcap.py` (clipped off the road, kept on it, nothing under the cap).

### 13. New-game heading
- **The value:** the starter house's exit heading, facing away from the door towards the street
  (`StartPoint.heading_deg`, game degrees: 0 north, 90 west).

| Map | Door | Exit | Heading |
|---|---|---|---|
| Cochem | (-111.4, 1219.8) | (-108.4, 1219.9) | 273.2 (east) |
| Rural Test | (365.7, -146.8) | (362.7, -147.2) | 97.7 (west) |

  Both read from the built `safehouses.json`.
- **Where it is written now:**
  - the places file's spawn line, `spawn x y ground <heading>`, using the existing
    `name x y z [heading]` format the plugin already reads for its places;
  - the build log's "new-game start" line.
  - Test: `test_start_point.py::test_the_places_spawn_line_carries_the_start_heading`.
- **Note for the mission agent (`scm/`, not touched here):** `build/pipeline.py` holds the value as
  `start_pick.heading_deg` beside `start`. `scm/minimal.py` creates the player with
  `OP_CREATE_PLAYER` (line ~842). It would take a `start_heading` argument and emit
  `OP_SET_CHAR_HEADING` on `PLAYER_CHAR` right after the create.
