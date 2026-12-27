# Spike 119: car parks as level paved ground

Date: 2026-12-27. The owner's word that day: "Car parks now." The play test of spike
102 (item 6) found car parks only painted onto the raw hillside, jagged, their aisles
graded through them as small roads, parked cars spawning on slopes and tumbling; his
ruling was "graded lots, flush aisles, cars only on level bays, markings on some".

**Nothing here was run in game.** Everything was unit-tested on synthetic terrain and
replayed offline by full builds of Lock Haven and Durango (`docs/test-places.md`) from
frozen copies of the code into a private copy of the validation library, measured from
the builds' stored state. The game was not started.

## What was built

Generator 42 as it stands, not bumped again: 42 was bumped once after the 0.10.0 tag
(which holds 41) and the unreleased changes since ride on it.

1. **Cars only on level bays** (`generate/parking.py`), ported by hand from the old
   worktree's commit 20280b0 (it clashed with the boat-depth change). A car park bay is
   refused (`lot:slope`) where the ground under its four wheel points falls more than
   7 % along or across the car (`BAY_MAX_GRADE`), where the four points lie more than
   0.12 m off one plane (`BAY_MAX_TWIST_M`), where a drawn road or verge covers the
   footprint by 0.1 m or more, or where the aisle beside it is more than 0.3 m up or
   down. The old draft tested one 0.25 m spread of the wheel heights; on a lot graded at
   the 5 % cap that passed or failed on rounding depending on how the bay faced.
2. **Graded lots** (new `generate/carparks.py`), in the terrain part of the build after
   the roads, water, rail beds, flood banks and ways out of the water, before the road
   surface and the buildings. Per ground-level car park of 150 m2 or more: one plane
   fitted to its boundary and interior (two Cauchy-weighted passes, then Tukey's
   biweight; where a road enters, its height is fitted at a high weight the robust
   passes never drop), samples within 6 m of a building outline left out so a store's
   roof in the surface-model elevation data does not tilt it, slope capped at 5 %. More
   than 3 m of cut or fill at the 95th percentile: 2 to 4 terraces of at least 20 m along
   or across the lot, joined by 1 in 2 batters; if no split fits, the lot is left as it
   is. Every corner of a 12.5 m cell the lot touches takes the surface; so does every
   corner of a cell touching the wall of a building of 1,500 m2 or more (a possible
   shopping centre, spike 99) within 6 m of the lot, so the lot runs level to a store's
   wall. Beyond that the ground returns to the original over the road batter (1 in 2, 2
   to 12 m). Kept: nodes under a road's carriageway and 1 m shoulder, the airfield,
   every node the water, rail, banks or water exits moved after road grading. By a
   smaller building the ground moves 0.3 m at most (its floor stands on the highest
   ground under it, so a cut beside it left its door in the air: before this rule 80
   doors on Lock Haven stood 0.15 m or more further above the ground than before, 32 of
   them with no step, up to 3.7 m).
3. **Flush aisles** (`carparks`, `_roadgrade.FlushRoads`, `_roaddrape.follow_weight`,
   `_roadmesh`, `roads.settle_ground_under_roads`). A parking aisle, drive-through or
   plain service road inside a lot or within 10 m of it, and any other service road
   (driveway, alley) inside it, fading in over 10 m from the lot's edge, has no bed of
   its own: its profile is pinned to the graded ground (easing in over 15 m from a
   junction with a street) and its surface follows the ground with no verge, as a road
   over a level crossing already did. Path node heights follow (`centre_heights`).
4. **Collision**: no new mesh. The terrain grid is each tile's collision and the paving
   is drawn only, 3 cm over it, so the graded grid makes the collision the lot's plane by
   construction; a test checks drawn paving against grid against plane.
5. **No cars on a lot too steep to grade** (`decide_parking(bare_lots=)`), as the ruling
   reads, instead of the odd car on a locally level spot of the raw hillside.
6. **Bay lines on some lots** (new `generate/baylines.py`): graded lots of at least
   1,000 m2, not mapped as unpaved, with at least 6 level bays. The lines run along the
   long sides of the same bays the parked cars use (the parking plan now lists every
   bay that passed the footprint and slope tests), a shared line once, a bay that
   overlaps one taken before it (bays along two crossing aisles) left without lines,
   0.12 m wide, draped 6 cm over the terrain (3 cm over the paving), drawn only, in a
   tile layer of their own. Texture: the stock decal `dt_carpark_line_texture` (look
   `bay_line`, from the install's `cw_motel1` dictionary; the game's car space models
   use it). Its colour is plain white; it is written without its alpha channel, since
   the tile models are not drawn as transparent and the line pieces cover only the line.

Kept from the old draft (the uncommitted step 2 in the worktree
`agent-a2948763a03c6813d`): the fit and terrace structure, the grid application with
overlap priority, the flush-road mechanism through the level-crossing hooks, the pin
profiles and their tests. Redone: a lot no terraces fit is left alone instead of being
clamped node by node to the ground plus or minus 3 m (that rebuilt the jagged lot); the
fit keeps off buildings, uses a biweight (the draft's weights let a mound tilt the plane
by 0.4 m) and holds the entrances; the lot runs to a near store wall and keeps off small
buildings; road beds are the nodes under a road, not every corner of every cell it
crosses (the draft's beds covered 58 % of the lot area on Lock Haven, so a lot beside a
street stayed sloped up to it); driveways and alleys inside a lot are flush; the
edge-to-lot and nearest-point searches are boxed and vectorized; the slope test.

## Figures (offline, the same builds before and after)

"Before" is a full build from adcb071, "after" from the branch head, each into its own
library copy, on the same computer one after the other. Lots measured: the ground-level
car parks at least 30 m inside the map (Lock Haven 236, Durango 162). Slope is the
terrain mesh's (the collision) on a 1.5 m lattice inside each lot. "Level share" is the
part of a lot's area at 5.5 % or less. Edge step is the largest jump between points 1 m
apart of the drawn surface (ground plus paving, or a road where one lies) within 3 m of
the lot's edge; above 0.5 per metre is steeper than a road bank.

| | Lock Haven before | after | Durango before | after |
|---|---|---|---|---|
| mapped ground-level car parks | 239 | 217 graded (2 terraced), 22 left | 165 | 152 graded (1 terraced), 13 left |
| left, why | | 16 under 150 m2, 5 too steep for terraces, 1 outside | | 10 under 150 m2, 1 too steep, 2 outside |
| level share per lot, mean / median | 0.69 / 0.76 | 0.81 / 0.96 | 0.65 / 0.70 | 0.74 / 0.83 |
| lots at least 90 % level | 79 | 135 | 42 | 71 |
| mean slope over lots | 5.8 % | 4.4 % (graded lots 3.9 %) | 5.7 % | 4.9 % (graded 4.8 %) |
| median of each lot's steepest point | 11.2 % | 7.6 % | 13.0 % | 10.5 % |
| parked cars in car parks | 334 | 334 | 353 | 353 |
| steepest fall under a car (along or across) | 37 % | 6.8 % | 44 % | 6.9 % |
| cars on more than 10 % | 46 | 0 | 40 | 0 |
| bays refused as not level | (no test) | 881 | (no test) | 1,222 |
| edge step, median of lots / max | 0.23 / 3.75 m | 0.13 / 3.34 m | 0.30 / 3.40 m | 0.20 / 0.72 m |
| lots with an edge step over 0.6 per metre | 8 | 7 | 11 | 3 |
| shopping-centre unit doors: floor minus ground 1 m out, max | 0.19 m (4) | 0.05 m | 0.34 m (21) | 0.23 m |
| doors whose step grew by more than 0.15 m | | 38 of 4,416 (11 with no step, now over 0.5 m) | | 17 of 4,693 (16 with no step) |
| bay lines | none | 10,161 on 94 lots (61,495 triangles) | none | 8,558 on 82 lots (50,588 triangles) |
| aisles laid flush | none | 19.1 km on 558 roads | none | 17.6 km on 464 roads |
| road findings: rough road / grade break / junction step | 102 / 37 / 37 | 158 / 62 / 49 | 122 / 31 / 37 | 188 / 47 / 52 |
| flush roads steeper than 20 % somewhere | 16 (their old profiles) | 26 | 4 | 7 |

The car count does not change: the parking budget (450 generators a map, 20 a lot, 30
within 160 m) caps it either way; what changes is where they stand. Traffic paths: the
same number of vehicle nodes before and after on both maps (5,384 on Lock Haven).

What remains uneven: where a lot meets a street on a slope (the street keeps its bed;
a lot lower than the street meets it with the street's bank, or with its vertical
retaining face where the bank would be too high); by small buildings (0.3 m at most);
the batters between terraces; the 6 lots left on the raw hill. The play-test lot of
spike 102 is terraced: level share 0.17 before, 0.56 after, mean slope 26 % to 15 %, 2
cars on level bays where there were none. The 3.3 m step at its edge, at about
(-1400, 546), is the retaining face of the unclassified road along it, which runs about
3 m above the lot there (3.7 m before).

**Traffic through the lots is the weak point.** The road findings grow (table): most of
the new rough-road findings are service roads in lots with 3 to 6 % cross-fall (the
lot's own slope, which an aisle now follows across its width), the new grade breaks are
kinks of 30 to 45 % where an aisle comes in from a street at another height and meets the
lot (for example (-1481, 557) on the play-test lot, (-972, 565) and (227, -977) on Lock
Haven). The longer eases (15 m from a street, 10 m at the lot's edge) and the entrance
heights held in the fit took some of them out; the rest needs a look in game.

**Build time** (whole build, seconds, the runner's timings): Lock Haven 212.7 before,
206.7 after; Durango 207.0 before, 202.3 after (both "after" runs faster by noise; run to
run this computer varies by about 5 s). The car park stages themselves: grading about
1.0 s (inside "banks"), flush aisles about 0.5 s more in "road_surface", the bay test
about 0.3 s more in "zones", the bay lines about 0.7 s more in "ground". No step loops
over every lot for every road or every space.

## The Rust module

Nothing changed here has a twin in `engine/native/`. The native functions are
`SurfaceSampler.top`, the water cover's `cell_min_rows` and `greedy_cover`,
`far.surface_z`, `surfaces.line_cells`, `SegmentIndex` hits and the water exits' trap
core (`_terrain_native`, `_water_native`; `writers/_txd_codec` for the textures). The
parked-car test calls `SegmentIndex.nearest_many` and the road sampler's `top` through
their Python entry points, whose native paths give the reference's results to the bit
(their gates are unchanged). The new code (`carparks`, `baylines`, the slope test, the
flush weights in the drape, mesher and settle step) is Python only.

## Defaults the owner may want to change

- Steepest car park surface 5 % (`carparks.MAX_SLOPE`); steepest bay a car stands in 7 %
  along or across, 0.12 m twist (`parking.BAY_MAX_GRADE`, `BAY_MAX_TWIST_M`).
- Terraces: more than 3 m of cut or fill at the 95th percentile splits a lot into 2 to 4
  terraces of at least 20 m, joined by 1 in 2 batters; a lot no split fits is left as it
  is, with no cars.
- Lots under 150 m2 are left as they are.
- Edge blend: the road batter (1 in 2, 2 to 12 m). A wall of a building of 1,500 m2 or
  more within 6 m of the lot is reached level; fit samples within 6 m of any building are
  ignored; by smaller buildings the ground moves 0.3 m at most.
- Aisles: flush inside a lot and within 10 m of it, easing in over 15 m from a street;
  driveways and alleys only inside it, fading in over 10 m from its edge.
- Bay lines: graded, paved lots of at least 1,000 m2 with at least 6 level bays; white,
  0.12 m wide, side lines only (no end lines, arrows or disabled bays), the stock decal
  without its alpha. Which lots get them is a size rule, not a random share.
- PLAN question 23 (filter building roofs out of the ground on every map) stays the
  owner's: the grading only keeps its fit off buildings and runs the lot to a near wall.

## For an in-game tester

Build each map with this branch (generator 42) and install it. At each spot: the lot is
one even surface (on a terraced lot, level steps with a bank between), the aisles lie in
it with no curb or bank of their own, every parked car stands still where it spawns, and
on the larger lots white bay lines run either side of each car. Drive in and out of each
lot from the street: note any kink or bump at the entrance. Walk to the store doors.

Lock Haven:

- (-1434, 571): the play-test car park of spike 102 (near (-1469, 562) and
  (-1421, 557)), on a steep campus hillside. Expected: terraces with a bank between,
  cars only on the level parts, bay lines on the level parts; the road along its edge
  stands on a retaining face about 3 m high at (-1400, 546); the aisle entrance at about
  (-1481, 557) has a kink.
- (-2516, -2177): a shopping centre's car park (spike 99) with store doors on it:
  level up to the storefronts, doors at the lot's level, bay lines, 9 cars.
- (285, -852): the largest graded lot (22,800 m2), almost flat, bay lines, 14 cars.
- (-413, 107): the strip mall of spike 102, item 4: a small level lot with bay lines.
- (-1766, 1965): a car park left on the raw hillside: jagged as before, no cars, no
  lines.

Durango:

- (257, -2626): a shopping centre's car park, 12,700 m2, store doors on it, bay lines,
  12 cars; the lot beside it at (136, -2595) is terraced.
- (396, -2472): a small shopping centre lot, fully level, bay lines, 4 cars.
- (647, 1847): the largest lot (17,100 m2), bay lines, 18 cars.
- (-469, -572): a lot with its access driveway mapped through it: the driveway lies
  flush inside the lot and keeps its own grade where it leaves.
- (-540, 193): a small lot left on the raw hill: no cars.

## Seen in game (2026-12-27, release 0.11.0)

Run by a validator agent on full builds of two test maps from the tag `v0.11.0`
(generator 42), in the smoke game copy, muted: 14 runs (13 on the 0.11.0 builds, one on
the previous build of the mountain map as a frame-rate baseline). Every run ended
normally; no crash and no fault line in any log. Its notes and pictures are in untracked
`local/night/val7/` and `local/shots/night7-*`. Everything in this section was tested in
game unless it says otherwise.

The published package was also tested without opening a window: the zip's checksum
matches the release, the layout matches `docs/release.md`, it reports 0.11.0 and
generator 42, the CLI and the MCP server (106 tools) run from the package alone, the
new data files and the native module are inside, and no game file of any kind is.

| What | Result |
|---|---|
| Lots level and paved | Yes on six of seven lots looked at (0.6 to 4 %). One lot is about 6 % in part with a 0.5 to 1 m hollow, against the 5 % cap. |
| Parked cars level and still after 20 s | Yes: 64 cars on two maps, none moved or tipped. One settled 0.3 m at spawn. |
| Bay lines | Drawn, crisp, no flicker at noon, cars in bays. In one large lot lines cross where two row patterns meet, and one car stands askew across its lines. |
| Steep lots left alone | No cars on them. |
| Aisles and entrances | Flush inside the lots. The three entrance kinks listed above are real: one is a 3.1 m drop in 6.5 m (a car pitched 34 degrees with two wheels in the air), one a 0.6 m crest, one a 0.7 m dip. |
| New defect: aisle on a bank | An aisle lying on the bottom edge of a street's 40 % bank rolls a car 19 to 23 degrees for about 30 m, and the paving curls up the bank. |
| Traffic | No pile-up. No traffic car was seen on an aisle at all, so aisle use is not shown. |
| Doors next to lots | Four doors looked at sit at lot level, no step or gap. The floating doors counted offline are listed nowhere, so they were not checked. |
| Parked count against the build | Matches at the two lots compared (14 and 4). |
| Frame rate | Old against new build over two lots: 822/836 to 808/821 fps and 301/272 to 293/263 fps; draws and triangles unchanged; inside the run-to-run spread. |

Regression sweep on the same builds, all passed: new game; a contact mission to the
pass (+1200); the boat race start and its first three checkpoints; a shop interior;
Pay 'n' Spray (wanted level 2 to 0, $100); a mod garage (shut for the wrong car, open
for a lowrider, shop runs); a vending machine by keyboard; and, for the first time, a
save at the starter house loaded in a fresh launch with money, place and clock intact
(through the game's own slot code; the pause-menu load page was not used). Not shown:
the gym instructor's prompt (instructor and marker present, no prompt while the stock
"Respect" box was on screen).

Boat race death, cause found: the course leg on the river test map passes 0.3 m from a
highway-bridge pier standing in the water. At race speed the boat hits it, rolls 60 to
80 degrees, catches fire and explodes 4.5 to 6 s later, which is the "instant death on
open water" of the earlier rounds; their logs show the same pier hit before each death.
The harness forces speed and cannot steer, so whether a player by hand hits the pier is
not shown. The fix belongs in the course check: keep boat legs clear of bridge piers.

## Not done, said plainly

- Nothing seen in game: the lines against the paving at 3 cm (z-fighting), the white
  in daylight and at night, cars on 5 to 7 % bays, traffic on the flush aisles and over
  the entrance kinks counted above.
- Only two of the eleven test maps were built and measured.
- More road findings than before at lot entrances and on sloped lots (table); not
  fixed.
- Doors can still be left above the ground beside a lot: by a big building (1,500 m2
  or more) that is not a store, where the lot runs level to its wall, and by a small one
  where the 0.3 m allowance adds to a step that was there. 11 doors on Lock Haven and 16
  on Durango with no step stand more than 0.5 m up and at least 0.15 m higher than
  before.
- "Big paved lots" other than mapped car parks (plazas, yards, forecourts) are not
  graded: only `amenity=parking` areas at ground level are.
- No end lines, arrows or disabled bays. The lines are drawn only when parked vehicles
  are switched on (the build option `parked`, on in the app's defaults), since they come
  from the parking plan's bays.
