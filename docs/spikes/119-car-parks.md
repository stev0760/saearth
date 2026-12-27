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

Commits on the branch, in order (generator 42 as it stands, not bumped again: 42 was
bumped once after the 0.10.0 tag, which holds 41, and the unreleased changes since have
ridden on it):

1. **Cars only on level bays** (`generate/parking.py`), ported by hand from the old
   worktree's commit 20280b0 onto the current code (it clashed with the boat-depth
   change). A car park bay is refused (`lot:slope`) where the ground under its four
   wheel points falls more than 7 % along or across the car (`BAY_MAX_GRADE`), where the
   four points lie more than 0.12 m off one plane (`BAY_MAX_TWIST_M`), where a drawn road
   or verge covers the footprint by 0.1 m or more, or where the aisle beside it is more
   than 0.3 m up or down. The old draft tested one 0.25 m spread of the wheel heights;
   on a lot graded at the 5 % cap that passed or failed on rounding depending on how the
   bay faced, so pitch, roll and twist replaced it.
2. **Graded lots** (new `generate/carparks.py`), in the terrain part of the build after
   the roads, water, rail beds, flood banks and ways out of the water, before the road
   surface and the buildings. Per ground-level car park of 150 m2 or more: one plane
   fitted to its boundary and interior (two Cauchy-weighted passes, then Tukey's
   biweight), samples within 6 m of a building outline left out so a store's roof in the
   surface-model elevation data does not tilt it, slope capped at 5 %. More than 3 m of
   cut or fill at the 95th percentile: 2 to 4 terraces (at least 20 m long) along or
   across the lot, joined by 1 in 2 batters; if no split fits, the lot is left as it is.
   Every corner of a 12.5 m cell the lot touches takes the surface; so does every corner
   of a cell touching a building wall within 6 m of the lot (the lot runs level to a
   store's wall); beyond that the ground returns to the original over the road batter
   (1 in 2, 2 to 12 m). Nodes under a road's carriageway and 1 m shoulder, the airfield,
   and every node the water, rail, banks or water exits moved after road grading are
   kept.
3. **Flush aisles** (`carparks`, `_roadgrade.FlushRoads`, `_roaddrape.follow_weight`,
   `_roadmesh`, `roads.settle_ground_under_roads`). A parking aisle, drive-through or
   plain service road inside a lot or within 6 m of it, and any other service road
   (driveway, alley) inside it, fading in over 6 m from the lot's edge, has no bed of
   its own: its profile is pinned to the graded ground (easing in over 8 m from a
   junction with a street) and its surface follows the ground with no verge, as a road
   over a level crossing already did. Path node heights follow (`centre_heights`), so
   traffic keeps using the aisles. Where such a road enters a lot its height steers the
   fit.
4. **Collision**: no new mesh. The terrain grid is each tile's collision and the paving
   is drawn only, 3 cm over it, so the graded grid makes the collision the lot's plane by
   construction; a test checks drawn paving against grid against plane.
5. **No cars on a lot too steep to grade** (`decide_parking(bare_lots=)`), as the ruling
   reads, instead of the odd car on a locally level spot of the raw hillside.
6. **Bay lines on some lots** (new `generate/baylines.py`): graded lots of at least
   1,000 m2, not mapped as unpaved, with at least 6 level bays. The lines run along the
   long sides of the same bays the parked cars use (the parking plan now lists every
   bay that passed the footprint and slope tests), a shared line once, 0.12 m wide,
   draped 6 cm over the terrain (3 cm over the paving), drawn only, in a tile layer of
   their own. Texture: the stock decal `dt_carpark_line_texture` (look `bay_line`, read
   from the install's `cw_motel1` dictionary; the game's car space models use it). Its
   colour is plain white; it is written without its alpha channel, because the build's
   tile models are not drawn as transparent and the line pieces cover only the line.

What was kept from the old draft (uncommitted step 2 in the worktree
`agent-a2948763a03c6813d`): the fit and terrace structure, the grid application with
overlap priority, the flush-road mechanism through the level-crossing hooks, the pin
profiles and their tests. Redone: the over-cap lot is left alone instead of clamped node
by node to the ground plus or minus 3 m (that rebuilt the jagged lot); the fit keeps off
buildings and uses a biweight (the draft's Cauchy weights let a mound tilt the plane by
0.4 m); the lot runs to a near wall; road beds are the nodes under a road, not every
corner of every cell it crosses (the draft's beds covered 58 % of the lot area on Lock
Haven, so a lot beside a street stayed sloped up to the street); driveways and alleys
inside a lot are flush; the edge-to-lot search and the nearest-point search are boxed and
vectorized; the draft's slope test was rewritten as above.

## Figures (offline, the same builds before and after)

"Before" is a full build from adcb071, "after" from the branch head, each into its own
copy of the library, on the same computer one after the other. Lots measured: the
ground-level car parks at least 30 m inside the map (Lock Haven 236, Durango 162).
Slope is the terrain mesh's (the collision), on a 1.5 m lattice inside each lot.
"Level share" is the part of a lot's area at 5.5 % or less. Edge step is the largest
jump between neighbouring points 1 m apart of the drawn surface (ground plus paving, or
a road where one lies) within 3 m of the lot's edge; above 0.5 per metre is steeper
than a road bank.

| | Lock Haven before | after | Durango before | after |
|---|---|---|---|---|
| mapped ground-level car parks | 239 | graded 218 (3 terraced), left 21 | 165 | graded 152 (1 terraced), left 13 |
| left, why | | 16 under 150 m2, 4 too steep for terraces, 1 outside the grid | | 10 under 150 m2, 1 too steep, 2 outside the grid |
| level share per lot, mean / median | 0.69 / 0.76 | 0.85 / 0.98 | 0.65 / 0.70 | 0.80 / 0.90 |
| lots at least 90 % level | 79 | 153 | 42 | 81 |
| mean slope over lots | 5.8 % | 4.2 % (graded lots 3.6 %) | 5.7 % | 4.4 % (graded 4.2 %) |
| median of each lot's steepest point | 11.2 % | 6.5 % | 13.0 % | 8.3 % |
| parked cars in car parks | 334 | 334 | 353 | 353 |
| steepest fall under a car (along or across) | 37 % | 7.0 % | 44 % | 7.0 % |
| cars on more than 10 % | 46 | 0 | 40 | 0 |
| bays refused as not level | (no test) | 690 (634 tilted, 32 aisle step, 23 under a verge, 1 twisted) | (no test) | 730 |
| edge step, median of lots / max | 0.23 / 3.75 m | 0.14 / 3.34 m | 0.30 / 3.40 m | 0.19 / 0.72 m |
| lots with an edge step over 0.6 per metre | 8 | 7 | 11 | 6 |
| shopping-centre unit doors on a lot: floor minus ground 1 m out, max | 0.19 m (4 doors) | 0.06 m | 0.34 m (21 doors) | 0.23 m |
| bay lines | none | 10,507 on 95 lots (63,461 triangles) | none | 9,420 on 83 lots (55,448 triangles) |
| aisles laid flush | none | 16.8 km on 508 roads | none | 16.5 km on 439 roads |

The car count does not change: the parking budget (450 generators a map, 20 a lot, 30
within 160 m) caps it either way; what changes is where they stand. House doors facing a
lot keep their stoops and porches (their floor is the highest ground under the house),
so their floor-to-ground figures are not a lot property and are left out above.

The steepest lot points that remain are where a lot meets a street on a slope (the
street keeps its level bed, the step between them spreads over one 12.5 m cell), the
batters between terraces, and the 5 lots left on the raw hill. The play-test lot of
spike 102 is one of the three terraced on Lock Haven: level share 0.17 before, 0.56
after, mean slope 26 % to 14 %, 2 cars on level bays where there were none.

**Build time** (whole build, seconds, the timings the runner reports): Lock Haven 212.7
before, 212.9 after; Durango 207.0 before, 206.3 after. The car park stages themselves:
grading about 1.0 s (inside "banks"), flush aisles about 0.7 s more in "road_surface",
the bay test about 0.5 s more in "zones", the bay lines about 0.5 s more in "ground";
run-to-run noise on this computer is about 3 s. The draft's all-edges-against-all-lots
pass is boxed per lot; no step loops over every lot for every road or every space.

## The Rust module

Nothing changed here has a twin in `engine/native/`. The native functions are
`SurfaceSampler.top`, the water cover's `cell_min_rows` and `greedy_cover`,
`far.surface_z`, `surfaces.line_cells`, `SegmentIndex` hits and the water exits' trap
core (`_terrain_native`, `_water_native`, `writers/_txd_codec` for the textures). The
parked-car test calls `SegmentIndex.nearest_many` and the road sampler's `top` through
their Python entry points, whose native paths give the reference's results to the bit
(their gates are unchanged). The new code (`carparks`, `baylines`, the slope test, the
flush weights in the drape, mesher and settle step) is Python only.

## Defaults the owner may want to change

- Steepest car park surface: 5 % (`carparks.MAX_SLOPE`); steepest bay a car stands in:
  7 % along or across, 0.12 m twist (`parking.BAY_MAX_GRADE`, `BAY_MAX_TWIST_M`).
- Terraces: more than 3 m of cut or fill at the 95th percentile of the samples splits a
  lot into 2 to 4 terraces of at least 20 m, joined by 1 in 2 batters; a lot no split
  fits is left as it is with no cars.
- Lots under 150 m2 are left as they are (smaller than one terrain cell).
- Edge blend: the road batter (1 in 2, 2 to 12 m wide). A building wall within 6 m of
  the lot is reached level; fit samples within 6 m of a building are ignored.
- Aisles: flush inside a lot and within 6 m of it, easing in over 8 m from a street;
  driveways and alleys only inside it, fading in over 6 m from its edge.
- Bay lines: graded, paved lots of at least 1,000 m2 with at least 6 level bays; white,
  0.12 m wide, side lines only (no end lines, no arrows, no disabled bays), the stock
  decal drawn without its alpha. Which lots get them is a size rule, not a share drawn
  at random; a smaller lot never gets lines.
- Question 23 of PLAN (filter building roofs out of the ground on every map) stays the
  owner's: the grading only keeps its fit off buildings and runs the lot to a near wall.

## For an in-game tester

Build each map with this branch (generator 42) and install it. At each spot: the lot is
one even surface (on a terraced lot, level steps with a bank between), the aisles lie in
it with no kerb or bank of their own, every parked car stands still where it spawns, and
on the larger lots white bay lines run either side of each car. Drive across the lot's
edge into the street and walk up to the store doors: no step a car catches on, no gap.

Lock Haven:

- (-1434, 571): the play-test car park of spike 102 (also near (-1469, 562) and
  (-1421, 557)), on a steep campus hillside. Expected: three terraces with banks
  between; cars only on the level parts; at one place on its edge the ground still
  drops about 3.3 m between points a metre apart (3.7 m before).
- (-2516, -2177): a shopping centre's car park (spike 99) with store doors on it.
  Expected: level up to the storefronts, the store doors at the lot's level, bay lines,
  9 cars.
- (285, -852): the largest graded lot (22,800 m2), almost flat (mean 0.9 %), bay lines.
- (-413, 107): the strip mall of spike 102, item 4: a small lot, level, bay lines.
- (-1766, 1965): a car park left on the raw hillside (too steep for terraces): jagged as
  before, no parked cars, no lines.

Durango:

- (257, -2626): a shopping centre's car park, 12,700 m2, store doors on it, bay lines, 13
  cars; the lot next to it at (136, -2595) is terraced.
- (396, -2472): a small shopping centre lot, fully level, bay lines, 4 cars.
- (647, 1847): the largest lot (17,100 m2), bay lines, 17 cars.
- (-469, -572): a lot with its access driveway mapped through it: the driveway now lies
  flush inside the lot and keeps its own grade where it leaves.
- (-540, 193): a small lot left on the raw hill: no cars.

## Not done, said plainly

- Nothing seen in game: z-fighting of the lines against the paving at 3 cm, whether the
  white reads right in daylight and at night, whether cars stay put on a 5 to 7 % bay,
  whether traffic drives the flush aisles as before.
- Only two of the eleven test maps were built. The other maps' figures are not measured.
- A lot meeting a street on a slope keeps a steep strip one terrain cell wide; the street
  is not regraded to meet the lot.
- No end lines, arrows or disabled bays; mapped `parking_space` areas get lines from
  their own bay positions, with the standard bay size.
- The lines are drawn only when parked vehicles are switched on (the build option
  `parked`, on in the app's defaults), since they come from the parking plan's bays.
