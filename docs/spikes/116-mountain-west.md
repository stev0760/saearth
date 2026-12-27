# Spike 116: the US Mountain West locale on Durango (BL-15)

Date: 2026-12-27. Owner, the same night: "we can also do more biomes and locales work".
Question: can the looks and rules the tool already has make a town in Colorado, Utah,
Idaho, Montana or Wyoming read as a Mountain West town instead of the north-eastern US
town (or, in the arid biome, the adobe desert town) those maps got?

**Status: built, not seen in game.** Everything below was read from the code, measured
offline on Durango's cached map data, or checked by tests. No map was built with the new
preset and nothing was looked at in game. The tracker row says `unseen` until it is.

## What a finished locale row is, and what this one lacked

A row is done when its rules are in the data files, it is built on its test place,
checked and seen in game, and the tracker says so (`docs/research/biomes-and-locales.md`,
"The work, in order"). Before this spike the Mountain West row was `planned`: the five
states had no locale line, so they took the `us` line, `ne-us-small-town` (Pennsylvania
clapboard and brick under shingles, red barns, eastern broadleaf woods) and, in the arid
biome, `sw-us-desert-town` (adobe and flat roofs: New Mexico). Neither has the Mountain
West's false fronts, metal roofs or conifer woods, and the adobe town is wrong for Moab,
Grand Junction, Boise, Laramie and Cody.

## The row's towns span three biomes

Climate classes from the bundled raster (`koppen_class`), offline:

| Town | Class | Biome |
|---|---|---|
| Durango, Bozeman, Missoula, Jackson, Park City, Steamboat, Kalispell | Dfb | temperate |
| Salt Lake City (Dsa), Coeur d'Alene (Dsb) | Ds | temperate |
| Silverton, Leadville, Aspen, Telluride | Dfc | boreal |
| Moab, Grand Junction, Boise, Laramie, Cody | BSk | arid |
| St George | BWh | arid |

So the locale gives the same preset in every biome (as the post-Soviet and Mediterranean
lines do). The biome keeps the ground: green in Durango, dry steppe in Moab. The preset
sets no `ground` lines on purpose.

## What was built

- **Preset `us-mountain-town`** (`data/presets/us-mountain-town.txt`), from looks the
  tool has, no new look names:
  - houses in lap siding (the north-east's sheet in Western colours, the San Fierro
    Victorians for the old mining towns, board-and-batten), few brick; roofs at 38
    degrees with 0.6 m eaves, metal on about half (grey, dark, barn red, forest green
    corrugated) and asphalt shingles on the rest; porches and chimneys on a third;
  - main street: brick blocks with arched windows (the largest share), brown brick,
    sandstone, and the board false fronts of the desert town (`oldwest`) behind a
    1.2 m parapet; cream and wooden shopfronts;
  - metal shops and sheds; weathered board and log barns (the stock log barn
    `CE_logbarn02` first in the barn stand-ins); white frame, brick and sandstone
    churches with a metal or shingle roof and steeple;
  - US road signs and street blades, US markings (yellow center lines), the US kit with
    longer pole spans where houses thin out and board fences round 15 % of back yards.
- **Woods by vegetation belt.** Seven kinds from stock cards (ponderosa, fir and spruce,
  piñon and juniper, oak brush, aspen, cottonwood, shrubs; the names the biome table's
  field-edge lines use are kept). Below every belt: piñon and juniper with oak brush,
  ponderosa and some cottonwood. Belts at 37 degrees north: ponderosa with oak brush from
  2,150 m, mixed conifer and aspen from 2,500 m, spruce and fir from 2,950 m. Above the
  tree line the land cover has no trees, so it draws the line itself.
- **One new general rule: the belts fall with latitude.** `forest zones latitude=<deg>
  lapse=<m>` in a preset (`saearth.generate.forest_style`, `ForestStyle.at_latitude`,
  applied once in the forest stage with the map's latitude). Here `latitude=37
  lapse=100`: own rounding of the usual rule of thumb for the Rockies' tree line (about
  3,500 m in southern Colorado, about 2,300 m in northern Montana). At Bozeman (45.7
  degrees) the belts start at 1,282, 1,632 and 2,082 m; at Kalispell (48.2) at 1,030,
  1,380 and 1,830 m. No other preset has the line, so no other map changes.
- **Locale line `us-mountain`** for US-CO, US-UT, US-ID, US-MT, US-WY
  (`data/locales/locales.txt`), the same preset in every biome.
- **Tracker status `unseen`** (`data/locales/coverage.txt`, `saearth.model.coverage`):
  the build has the line, nobody has seen it in game. `built` still needs a `seen=`
  spike. A default taken for this row, not decided by the owner.

## Durango's data (measured offline, 2026-12-27)

The map `durango-co` (Overture data, 6 km core, center 37.275, -107.880) as fetched into
the validation library, copied to a private library and read with the engine's own
loaders (`poi_inputs.load_map_layers`, `_load_base`, `cached.core_land_cover`,
`landcover.core_layer`, the DEM sampler); script in the session's scratch folder, not
kept.

- **Buildings:** 5,787 in the core; 5,334 from OpenStreetMap, 453 machine-traced
  (Microsoft). 5,362 are `building=yes`. Only 19 carry a level count, none a height or a
  roof shape, so the rules decide almost every height and roof. Footprint area: 66, 170
  and 384 m2 at the 10th, 50th and 90th percentiles.
- **Classes the rules give with this preset** (`rule_class`, after the rest row
  below): house 4,569, garage 468, commercial 367, apartments 92, industrial 90, retail
  81, university 51, shed 25, civic 20, canopy 10, school 8, church 4. 2,865 footprints
  are typed by the rest row, 1,743 by land use, 355 as outbuildings, 313 by their
  neighbours; 511 are mapped. Of the 367 commercial, 308 are typed by land use, 34
  mapped, 25 by neighbours.
- **The rest row** (`landuse rest`, the opt-in rule of spike 89, also in the post-Soviet
  and East African presets). The first pass had none: the engine's own size rows
  (`buildings.UNKNOWN_BY_AREA`) typed 423 untyped footprints of 300 to 1,500 m2 outside
  any land use as commercial, so they would have got brick or false fronts and a flat
  roof: 423 of the 790 commercial buildings then. The preset's rest row now makes them
  houses up to 600 m2 and metal shops above (`30:shed 60:garage 600:house
  inf:industrial`).
- **Elevation:** the core runs from 1,955 to 2,526 m (median 2,094 m). Buildings stand
  at 1,992, 2,010 and 2,101 m (5th, 50th, 95th percentile); 300 stand above 2,100 m,
  41 houses above the first belt (2,122 m at Durango's latitude), on the hills east of
  the river. Slope: median 10.8 degrees, 90th percentile 27 degrees.
- **Land cover** (ESA WorldCover, 10 m cells of the core): trees 57 %, grassland 21 %,
  built-up 15.5 %, shrub 2.8 %, bare 2.5 %, water 0.7 %, no cropland. Tree cover rises
  with height: 26 % of the cells from 1,900 m, 52 % from 2,000 m, 67 % from 2,100 m,
  75 % from 2,200 m.
- **Belts on Durango:** of the tree-covered cells, 52 % lie below the first belt (the
  piñon, juniper, oak brush and ponderosa mix), 47.5 % in the ponderosa belt, 0.1 % in
  the mixed conifer and aspen belt, none higher. **Durango will not show the aspen or the
  spruce and fir belts**: its core tops out at 2,526 m. That is the data, not a fault.
- **Mapped land use:** parking 165, residential 139, grass 113, commercial 72, sport 31,
  park 23, wood 14, scrub 7, cemetery 2, industrial 1: little, so most woods are the land
  cover's (no leaf type), which is what the belts act on.
- **The railway:** 12 pieces, the longest 6.3 km. In the cached Overpass answer all 12
  ways are `railway=narrow_gauge` with `gauge=914` (3 ft), five named "Durango &
  Silverton Narrow Gauge Railroad". The fetch keeps that tag (`fetch/lines.py`) and the
  rail stage counts it as a train line (`generate/rail.py`, `TRAIN_RAILWAYS`). Read
  from the data and the code only: whether the built map lays the track was not
  checked.
- **The river:** the Animas River runs north to south through the core, west of
  downtown; Junction Creek and Lightner Creek join it.
- **Country, region, locale:** `saearth biome-locale durango-co` on the copied library
  reads the cached Overture division areas: country US, region US-CO, automatic locale
  `us-mountain` ("from the region US-CO"), next build's preset `us-mountain-town`.
- **Climate and weather:** Dfb, so the temperate biome and the `continental` weather
  profile (thunderstorms in summer); nothing locale-specific was needed.

## What to look at in game on Durango (map metres from the center: x east, y north)

1. **Main Avenue downtown**, about (-150, -500): the Strater Hotel at (-170, -432), the
   General Palmer at (-192, -551), the Rochester Hotel at (29, -412). Expect two- and
   three-storey brick blocks with arched windows and cream shopfronts, a few board false
   fronts with tall parapets, flat roofs; yellow center lines and US signs.
2. **The depot and the railway**: the Durango and Silverton building at (-223, -653);
   the line runs north along Narrow Gauge Avenue (x -234 to -16, y -518 to 301) and up
   the valley past (679, 1182) towards the north edge. Is the track there, is it drawn
   as a railway?
3. **The Animas River** at (-576, -474) west of downtown, (-336, 1), (679, 969) and
   (891, 2540): the valley floor woods there should be the low mix (juniper, oak brush,
   ponderosa, cottonwoods), not eastern broadleaves.
4. **The house grid north of downtown**, West 2nd and 3rd Avenue round (300, 1500):
   siding houses in muted colours, steep roofs, about half of them metal.
5. **The hills east of the river**, round (2683, 1355), 41 houses above 2,122 m: the
   woods round them should be mostly tall ponderosa with oak brush below (the first
   belt), against the lower mix on the valley floor; the change is a ragged band
   (60 m blend), not a contour line.
6. **Out of town**: big untyped buildings away from any land-use area are houses up to
   600 m2 and metal shops above (the rest row); check that they read as big houses and
   pole barns, not as main-street blocks.
7. **Barns**: the stock log barn where a barn's outline fits it.

## Found (not fixed)

- **The engine's size rows make big rural buildings into main-street blocks** under
  every preset without a rest row (`UNKNOWN_BY_AREA`: 300 to 1,500 m2 is commercial).
  Fixed for this preset with its rest row (above); the north-eastern and other presets
  keep the engine's rows. Worth the same look on other thinly mapped towns.
- **The arid biome is a hot-desert ground.** For Moab or Cody the arid biome draws sand
  with the stock cacti (`P_SAND`) and Joshua trees (`P_SAND_ARID` on mapped scrub and
  land-cover shrub), where the northern cold steppe is sagebrush and bunchgrass. A
  preset can only set the four `ground` looks, not the `cover` lines, so this is a
  biome rule. Proposal, not built: split the arid biome's cold steppe (BSk, BWk) north
  of about 40 degrees into its own ground (dry grass `GRASS_SHORT_DRY` on open ground and
  grassland, the stock bushes `P_BUSHY` on shrub, no cacti), by a latitude key like the
  `wooded=` rule. Needs its own test town (Cody or Laramie) and the owner's agreement.
- **No aspen bark.** The stock light barks read as white poles in a stand (spike 24),
  so aspen is drawn with the dark bark. Worth a try in game later: a light bark on the
  aspen kind only.
- **No log-cabin walls.** No wall look is a log wall; the stock log huts
  (`CE_loghut1`, `CE_loghut02`) are only 10.6 by 5 m and fit few footprints.
- **People and cars per locale** (BL-20) are still the owner's open question; untouched.

## The Animas on its slope, round two: rapids and graded banks (2026-12-27)

What was seen in game on the first river fix (night4 validation, `riv1` and `riv2`
runs): the water met its banks, but (N2) a dry bar crossed the river wherever one level
met the next, at (850, 2026), (740, 1310), (-300, 104) and (-530, -284), so the river
read as a chain of ponds; one bank was still an 8 to 14 m bare cut at (-576, -474),
(780, 1455) and (923, 2594); and (N4, Lock Haven) pale gray triangles stood on a rock
cut above the river at about (300..420, 790).

Causes, found offline on the val2 library's stored stages (the water stage replayed
with the build's own inputs; nothing here was run in game):

- **Dry bar at a step.** The upper reach's last row of grid nodes was kept 0.3 m under
  its level (`SILL_M`) and the lower reach began a 12.5 m cell further on; the two
  planes may not cross into each other's cells. The cover's fringe fill then raised
  that sill row to the level plus 0.1 m (the strip of upper water before it was too thin
  for a quad), so a row of dry ground crossed the channel, with the cell-long slope down
  to the lower bed dry as well: 5 to 20 m of ground between the two planes. The same
  fill also raised rows of shallow bed in narrow reaches away from any step.
- **Bank cut.** The carve lowers every node inside the mapped outline to the water and
  leaves the first node outside as it was, so the bank is one terrain cell wide; at
  (-576, -474) the high bank top is a road (left as it is, by rule), at (780, 1455) the
  railway bed. The "bare dirt" was the river-bed look on cells with two corners under
  water and two at the bank top.
- **Gray triangles (N4).** Not the water: the retaining faces (concrete, the deck-side
  look) of the road along the top of the bluff, dropped from its verge foot down the
  rock cut, show through the steep terrain triangles.

The rules now:

- **Rapids** (`water.ReachRamp`, `_joint_ramp`, `_cover_ramp`). Where two reaches of
  one river that is not narrow meet, the cells near the joint are split on a lattice
  line across the flow (the axis closer to the stem's direction there) instead of by
  chainage, with a band between, as long as the fall at 1 in 8 (`RAMP_GRADE`, 8 to 24
  m, even metres), whose surface falls linearly from the upper level to the lower one.
  Its quads span the band's whole length, so their two corners at each end stand at the
  two levels and meet the level planes edge to edge. The carve cuts nodes on the band
  and a grid cell either side of it from the surface one cell downstream (the ground
  between two nodes is a straight line under a falling surface), there is no sill, and
  the fringe fill raises no node within 16 m of a band. A rapid goes with its lower
  reach in the stock-limit budget and is dropped with its upper reach. Boats are not
  put on it (`BuiltWater.depth` is 0 there). A joint where the split would leave the
  reaches touching (a bend) keeps the chainage split and the sill, with a note; steps
  between two water bodies (a reservoir behind a dam, the weir plan in
  `docs/research/water-life.md`) are unchanged.
- **Fill off the bed of a narrow river.** The fringe fill also never raises a bed node
  of a river narrower than twice its bed ramp (80 m) whose four grid neighbours are all
  that river's water.
- **The exe and sloped quads.** `data/water.dat` stores a height per corner, and the
  stock file has one quad whose corners stand at 0 and -5 m. The 1.0 exe's quad level
  query (`0x6E5BB0`, called from `GetWaterLevelNoWaves` at `0x6E8580`, decompiled for
  reading only, not kept in the repo) interpolates the corner heights over the quad's
  two triangles. That the renderer draws a tilted quad as tilted is inferred: its
  rectangle functions take the per-corner parameters (`CRenPar`, interpolated by a
  `lerp`, gta-reversed read as documentation) and the stock sloped quad exists. Corners
  are shared when x, y and z all match, so a rapid's corners at a level plane's edge can
  be shared.
- **Graded banks** (`BANK_GRADE` 1 in 2, `BANK_WIDTH_M` 25 m, `_grade_banks`). A land
  node within 25 m of a bed node of a river or canal drawn on the grid is lowered to at
  most that node's water plus 0.1 m plus half the distance between them, never raised;
  not under roads (the carve's protected nodes), not under or within a cell of a mapped
  building (`WaterBuild.dry`), not within two cells of other water. Ground rising
  further stays. A reach the stock limits leave out gets its graded bank back. A first
  version measured from the outline and brought bank nodes just outside it down to the
  water: the shore went flat and the fill dried a 28 m stretch of a narrow reach at
  (641, 850); measured from the bed nodes it does not.
- **Bank look** (`surfaces.BED_BANK_RISE_M` 3 m). A cell with two corners under water
  whose highest corner stands more than 3 m over its highest wet corner is bank, or
  rock when 40 degrees or steeper, not river bed.
- **Retaining faces on rock** (`texturing.road_mesh`): a road's retaining face whose
  ground cell is drawn as rock takes the rock look, with its texture running up the
  wall; bridge deck sides stay concrete. On the val2 Lock Haven build 41 of the 46
  retaining faces in the box (300..420, 770..830) stand on rock cells (estimated from
  the stored ground classes and slope); the other 5 stay concrete. 153 of 1,696 on the
  whole map, 24 of 1,388 on Durango.

Offline numbers (the water stage replayed from the stored stages of
`local/val2/library` with the same inputs; the replay of the old code reproduces the
stored build exactly). "No wet path": no 4-connected path of drawn water from 30 m
upstream of a joint to 30 m downstream. "Line dry": share of channel cells (6 m or more
inside the outline) within 4 m of the joint with no water drawn. "Pieces": separate
pieces of drawn water of 200 m2 or more along the river. "Dry runs": stretches of the
stem with no water drawn within 10 m either side. "Bank rise": height above the water
of land nodes within one grid cell of a bed node, those the grading may touch (not at
roads, buildings or other water).

| | Durango before | after | Lock Haven before | after |
|---|---|---|---|---|
| river reaches (step) | 15 (grown to 2 m) | 24 (1 m) | 3 | 3 |
| joints / rapids drawn | 14 / - | 23 / 23 | 2 / - | 2 / 2 |
| joints with no wet path | 10 | 1 (*) | 2 | 0 |
| line dry, mean / max | 0.41 / 0.66 | 0.03 / 0.19 | 0.39 / 0.47 | 0.05 / 0.10 |
| pieces of the main river | 17 | 4 | 6 (Bald Eagle Creek) | 1 |
| dry runs on the stem (longest) | 7 (44 m) | 2 (8 m) | - | - |
| channel cells with no water | 5,992 of 59,042 | 3,939 | 8,545 of 147,643 | 6,921 |
| bank rise max / p90 / p50 (m) | 15.9 / 10.2 / 6.1 | 8.9 / 7.1 / 5.4 | 18.4 / 9.8 / 4.7 | 8.9 / 6.4 / 4.5 |
| cells of 30 / 40 deg or more within 25 m | 532 / 120 | 306 / 79 | 383 / 87 | 129 / 37 |
| bank nodes graded back | - | 413 | - | 501 |
| river-bed cells drawn as bank / rock | - | 746 / 48 | - | 1,093 / 68 |
| quads (301) / corners (1,021) / block entries (701) | 273 / 1,019 / 322 | 273 / 993 / 333 | 265 / 986 / 402 | 270 / 999 / 407 |
| regions left out for the limits | 14 | 13 | 2 | 2 |
| drawn water (m2) | 341,928 | 364,000 | 1,563,960 | 1,573,260 |
| water left uncovered (m2) | 0 | 200 | 0 | 56 |

(*) Not at the rapid: an 8 m dry row across a narrow reach (two grid nodes wide, both
on its shore, so the fill rule above does not reach them) at (-171, -1336), 20 m
upstream of the rapid at (-159, -1360). It was water before: the reaches moved when the
river went back to 1 m steps. The other dry run on the stem is at (706, -2915) near the
map's south edge. The uncovered water is the bank rows of rapids whose bank is not high
enough to hide a quad that spans the rapid.

Tried and dropped (offline): keeping the fill off every bed node of a river under 80 m
(Durango's river was then whole, but its step grew to 2 m, and Lock Haven left out six
regions with about 100,000 m2 of water, among them Bald Eagle Creek's head reach); a bed ramp
no wider than half the river (deeper narrow rivers: Durango's step grew to 4 m and Lock
Haven dropped water).

What to look at in game (not done; map metres):

- Durango rapids: (749, 1312) and (893, 1728) (the old bars at (740, 1310) and (850,
  2026) moved with the reach split), (-358, -29) near the old bar at (-300, 104), and
  (-523, -277) on the old bar at (-530, -284). Expect water on both sides touching and a
  short sloped strip of water between, no ground across. Swim and drive a boat up and
  down one: does the boat climb it, does the swimmer stay on the surface, do the waves
  look right on the slope? Also (641, 850): water across (dry in the first version).
- Durango dry row: (-171, -1336), a known 8 m dry row (above).
- Durango banks: (-336, 1) and (923, 2594) (the banks graded to about 1 in 2 over the
  first terrain cell); (780, 1455) (the west bank is the railway's, unchanged after the
  rail regrade); (-576, -474) (the west bank stays a cut under the road on its top,
  drawn as rock or bank now, not river bed).
- Lock Haven: the rapids at (-950, -1845) and (-2454, -1383) on Bald Eagle Creek; the
  rock cut above the river at (300..420, 790) (no pale triangles; the retaining faces in
  rock); the West Branch riverside trees at (2000, -610) and (-627, 1147) as before.

Tests: `engine/tests/test_water_rapids.py` (a river down a slope along an axis and
along a diagonal: rapids at every joint, water drawn across the channel through every
rapid and along the whole stem, no node raised near a rapid, the bank no steeper than 1
in 2 from the bed within its width and untouched beyond, ground under a building kept,
a reach left out gets its bank back, nothing afloat on a rapid, a rapid through the
water file and back, the bank look); `engine/tests/test_retaining_look.py`.

## Tests

`engine/tests/test_mountain_west.py`: the five states take the preset in every biome,
the towns of the row fall in three biomes, the preset uses known looks and reads as the
Mountain West (steep metal-heavy roofs, siding first, brick and false fronts on the main
street, no adobe, the log barn), it sets no ground, the woods change with height and
latitude, the latitude line is checked and changes nothing without it, and no other state
or country changed its locale. `engine/tests/test_coverage_tracker.py`: the `unseen`
status.
