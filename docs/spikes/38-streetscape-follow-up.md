# Spike 38: streetscape follow-up of the combined build (fuel sites, stairs, trees, poles, the shopping centre, the verge notch)

Date: 2026-11-27. Map: Lock Haven. Offline only: nothing was run in the game, nothing
was installed into the work copy. Words used: **measured** (offline, on built files or
the captured layers), **seen** (in a picture I looked at), **inferred** (my reading).

Starting point: the look problems of spike 36 (`local/shots/c36-best/08`, `09`, `13`,
`15`), the owner's decisions of 2026-11-27 morning (items 1, 2, 8 and 11) and the owner's
reports 74 and 75.

## Builds

All builds use the spike 36 harness flag set (`local/spikes/s38/build.sh <label>`, a copy
of `local/spikes/c36/build.sh` that also pickles the build's layers into
`local/spikes/s38/<label>.pkl` for the offline measures).

| Label | What | Result |
|---|---|---|
| `s38a` | first try | failed at the business stage: I edited `generate/forecourts.py` while it ran and a lazily imported module saw the half-made change. Not used |
| `s38b` | tasks 1 to 4 as first written (strict pumps, no one-sided rows), plus the front-only half of task 5's real names (the module was imported after my edit; the pipeline was not, so picks without a door still showed the parody brand) | 1,449 s, exit 0; the numbers marked `s38b` below |
| `s38c` | everything in this write-up | 1,394 s, exit 0; the final build, the numbers marked `s38c`. Not built twice, so determinism was not checked byte for byte (every new rule iterates in a fixed order and picks by hash, no random numbers) |

"Before" is `c36f`, the build spike 36 played (`local/spikes/c36f`). Caveat for every
before/after pair from the audit script (`local/spikes/s38/audit.py`): the c36f
placement files are tested against the sidewalks, stairs and pads of the after build
(the streetscape and the pads are not in the c36f pickle). The sidewalks did not change;
the fuel pads did (see 1), so "off the pad" for c36f is measured against the wider pads.

## 1. Fuel sites: pumps and canopies on their own pad

**What was wrong (seen in spike 36, measured here).**

- Spike 36 picture 08: the two pumps of the shop at (-913, -732) stand on the walk right
  in front of the door. Measured on c36f: 8 of the 12 pumps (4 sites) stood 2.5 m out
  from the wall, 1.7 to 1.8 m either side of the door's line, i.e. flanking the door walk.
- Picture 09: the canopy and its pumps stand on the grass. Measured: both c36f canopies
  (at (1225, -869) and (852, -629)) and their 4 pumps stood 53 m and 140 m from their
  own shop door, off the pad. The canopy search ran from the street, not from the pad,
  and never looked at the pad.
- A third cause: every fuel pad that reached the road had shrunk to its driveway's
  width (7 m), because the pad's road-side edge lay on the road edge itself and the
  carriageway test hit it at every width. All 5 Lock Haven fuel pads reach the road
  (`fuel_station 5 (0 with a driveway)`), so all 5 were 7 m wide instead of up to 20 m.
  The same happened to the mod garage pads and one Pay 'n' Spray pad.

**Rules (code: `generate/forecourts.py`, `generate/business.py`, `build/glue/bizfronts.py`,
`build/glue/forecourtglue.py`, `build/pipeline.py`).**

- A pad that reaches the road is tested short of the road edge (`plan_forecourts`), so it
  keeps its rule width (fuel 20 m) where nothing else is in the way.
- Everything stands on the pick's own paved pad. No pad, nothing (a canopy on the grass
  is worse than none; decision 3 already says a blocked front is a hand edit).
- The canopy (`canopy_spot`): long side along the front, inside the pad (0.5 m grace),
  0.5 m clear of every footprint including its own shop, off the carriageway, its posts
  (the corners, 10 % in) off every sidewalk, stair and door walk. Tried deepest first,
  then shifted along the front in 2 m steps. Its pumps stand under its middle.
- Pumps alone (`pump_spots`): at least 4.5 m out from the wall, 1 m clear of the road
  and of footprints, each island (0.6 m round the pump) off every kerbed sidewalk,
  stair and door walk, 1.5 m clear of the door's walk either side, and a 2.5 m car lane
  beside the outer pump on the pad. Rows tried: either side of the door walk, then all
  on the right, then all on the left. A pad only as wide as its driveway takes none.
- The fuel stage now runs right after the streetscape (it needs the kerbed sidewalks and
  door walks) and still before the props, trees, kit and parked cars, which keep off it.
- The streetscape layer hands on its kerbed sidewalks (`Streetscape.sidewalk_lines`);
  `walk_lines` never held them.
- The build log has a `fuel measure` (pumps off their pad, in front of the door, on a
  walk; canopies off their pad).

**Measured.**

| | c36f | s38b | s38c |
|---|---|---|---|
| Fuel picks | 6 | 6 | 6 |
| Canopies | 2, both off their pad (53 m and 140 m from the shop) | 0 | 0 (none fits a pad, below) |
| Pumps | 12 (6 sites) | 4 (2 sites) | 6 (3 sites) |
| Pumps flanking the door walk (within 1.8 m of the door's line, 2.5 m from the wall) | 8 | 0 | 0 (all 4.5 m out, 2.1 m or more from the door's line) |
| Pumps off their own pad | 4 | 0 | 0 |
| Pumps on a kerbed sidewalk, stair or door walk | 0 by line (the c36f "sidewalk" in picture 08 is the drawn door walk and pad edge) | 0 | 0 |

Per site in s38c: `gers:731a6aaf` (1141, -718) and `osm:way/638256273` (-2278, -2423): two pumps either side of the door walk, 4.5 m out; `osm:way/1391250848` (842, -676): two pumps on one side (2.1 and 5.6 m from the door's line; a walk crosses the other side); `gers:08be0bc6` (-913, -732, picture 08) and `osm:node/1769087785` (-2418, -2560): nothing, their fronts are 5.1 and 5.4 m from the road; `osm:way/637896324`: no pad (a building stands between its front and the street), nothing.

Why no canopy fits anywhere in Lock Haven (measured): the stock canopy is 16.3 x 11.6 m.
On a pad it needs about 12.6 m between the wall and the road; the fuel fronts stand
5.1, 5.4, 9.1, 9.6 and 12.6 m from the road. The one deep enough (`osm:way/1391250848`,
(845, -681)) has a door walk of another door across the pad where a canopy post would
stand. So Lock Haven gets pumps alone; a wider lot elsewhere gets the canopy.

Cost: two fuel sites lose their pumps (fronts 5.1 and 5.4 m from the road: there is
no forecourt there, only a sidewalk). Spike 30 wanted pumps wherever there is room;
these have none that is not the walk.

Tests: `test_forecourts.py` (door walk free, wall distance, no pumps on a sidewalk or
on a driveway-wide pad, one-sided rows, canopy on its pad or not at all, the walk test),
`test_business.py::test_fuel_canopy_on_the_forecourt` (rewritten: no pad, no canopy).

### 1b. Follow-up (coordinator, same day): place rather than drop

s38c left 3 of 6 fuel picks with pumps and none with a canopy; a station without pumps
reads as broken. Two more rules, measured offline only (no new full build; the
combined build comes later):

- **Pad elsewhere on the lot** (`forecourts.plan_forecourts(side_for=...)`, `side_pad`,
  `_elsewhere`): a service with pumps (one with a `canopy` line in
  `data/services/stock-fronts.txt`) whose front pad is missing or shallower than
  `PUMP_FRONT_M` (5.5 m: pumps 4.5 m out plus 1 m to the road) gets the largest pad deep
  enough for pumps among: beside the building on either side, from the road edge back
  along the side wall at least 2 m (depth 16, 13 or 10 m, width 20 m down to 10 m in
  2 m steps, the street measured straight out across the pad's own width), or straight
  out from the middle of the right, left or back wall to a street there (a corner lot,
  a back lane), with the usual driveway rules. Such a pad has no door (`door=False`): its
  pumps stand in one row along the street across its middle, with a car lane behind
  and beside them; the sidewalk, stair and door-walk clearances stay. A site is dropped
  only when no side has room, with the reason in the forecourt note, and the fuel note
  counts the dropped sites.
- **Smaller stock canopy** (`canopy ... small=<model>,...`): tried in order where the
  big one does not fit. From the catalogue (names containing canopy, gas, fuel,
  shelter, pump), the only plain stock canopy smaller than `cw2_garagecanopy` (16.3 x
  11.6 m) is `cw_tscanopy01` (8.4 x 11.3 m, a variant of the truck-stop canopy
  `cw_tscanopy` the preset already lists as a canopy stand-in). Laid with its long side
  along the front it needs about 8.4 m of pad depth. Other candidates were rejected by
  size or kind: `cuntw_ngassta`/`des_ngassta` (11.2 x 10.5 m, a whole country gas
  station), `cw_fuelpay`/`desn_fuelpay` (pay kiosks), `gasstatiohut` (a hut),
  `kb_canopy_test` (4.2 m, a test model). **Not seen in game**: whether `cw_tscanopy01`
  carries pump islands or a sign of its own is not known (inferred from its name and
  size only). No canopy geometry is generated.

Measured offline on the s38c layers (`local/spikes/s38/fuel2.py`: forecourts and fuel
sites re-planned with the new code; the streetscape is s38c's, so its sidewalks were
cut for the old pads, which only makes the walk test stricter):

| | c36f | s38c | follow-up (offline) |
|---|---|---|---|
| Fuel picks with pumps | 6 of 6 | 3 of 6 | **5 of 6** |
| Canopies | 2, both off their pad | 0 | **4** (1 `cw2_garagecanopy`, 3 `cw_tscanopy01`), all on their pad |
| Pumps | 12 | 6 | 10 |
| Pumps off their pad / at the door / on a walk | 4 / 8 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| Pads beside the building | - | - | 2 |
| Dropped | 0 | 3 | 1 |

Per site (follow-up):

| Pick | Where | Pad | Canopy | Pumps |
|---|---|---|---|---|
| `gers:08be0bc6` (picture 08) | (-913, -732) | beside the shop (front 5.1 m from the road) | `cw2_garagecanopy` | 2 at (-896, -726), (-900, -728) |
| `osm:node/1769087785` | (-2418, -2560) | beside the shop (front 5.4 m) | none fits | 2 at (-2434, -2572), (-2432, -2575) |
| `osm:way/1391250848` | (845, -681) | front, 12.6 m | `cw_tscanopy01` | 2 under it, one side of the door walk |
| `osm:way/638256273` | (-2280, -2420) | front, 9.1 m | `cw_tscanopy01` | 2 under it |
| `gers:731a6aaf` | (1146, -719) | front, 9.6 m | `cw_tscanopy01` | 2 under it |
| `osm:way/637896324` | (1251, -850) | **dropped**: a building stands between its front and the street, and no side or back wall has a street within 45 m (the c36f canopy that stood 140 m away on the grass was this pick's) | - | - |

Tests: `test_forecourts.py::test_a_shallow_front_puts_the_pumps_beside_the_building`,
`::test_a_corner_shop_takes_its_pad_on_the_side_street`,
`::test_no_room_anywhere_is_dropped_with_the_reason`,
`test_business.py::test_a_smaller_stock_canopy_takes_a_shallower_pad` and the table
parse test (`small=`).

Still to see in game: the two side pads (graded, kerb cut where they meet the street,
the pumps reachable by car), `cw_tscanopy01` over the pumps at the three front pads
(what the model looks like, whether it brings its own pumps).

## 2. Door stairs: switchbacks up to 5 m, higher doors move down

The owner's decision 1: doors up to about 5 m over the street get a switchback stair,
higher doors move down their wall to the ground (was 8 m). One preset value:
`street doors ... move_rise=5` in `data/presets/ne-us-small-town.txt`. Straight runs
still climb at most `flight_rise=3` before a landing, so a door between 3 and 5 m up
gets a switchback, as before.

| Measured (build log) | c36a/c36f | s38b | s38c |
|---|---|---|---|
| Doors moved down their wall | 156 | 232 | 232 |
| Long stairs at high doors | 812 | 749 | 750 |
| ... of which switchbacks | 261 | 198 | 199 |
| straight / turned | 440 / 111 | 440 / 111 | 440 / 111 |
| Door stairs with a straight run over 3 m | 5 (steepest 3.61 m) | 5 | 5 (steepest 3.61 m) |

Consequence to check in game: the switchback spike 36 walked (report 81's house, the
door 6.7 m over the walk, at about (1679, 247)) and the report 93/94 door (5.1 m up, at
(1909, -460)) are now doors moved down their wall: no high door is left within 15 m of
either in s38b's streetscape (measured). The stair of picture 06/07 is gone by design.

Test: `test_streetscape.py::test_regional_preset_moves_doors_over_five_metres_down`.

## 3. Trees nudged aside instead of dropped

Rule (`generate/props.py`, `_nudge`): a tree or bush whose own spot is on a footpath, or
within its margin of a stair, landing, door walk, pad, driveway, canopy or pump
keep-out (`NUDGE_KINDS`: the keep edges of kinds `stairs` and `forecourt`), moves to the
first free spot on rings of 1, 2, 3 and 4 m round it (12 directions, fixed order);
only when none is free is it dropped. A tree on a carriageway is still dropped. The
props note lists the nudged trees by rule.

Measured: s38b nudged 11 trees (all `forest` rule: stock trees at wood edges next to a
walk); s38c 11, the same. No mapped or street tree was on a stair or walk in this build
(spike 30 already moved the stairs off the one mapped tree it met), so the rule mostly
saves wood-edge trees here. Objects on stairs and forecourts stay 0 (stair measure).

Test: `test_props_rules.py::test_a_tree_on_a_stair_or_pump_is_nudged_aside_not_dropped`.

## 4. Utility poles off the sidewalk

**Cause (measured).** The kit's walk layer was built from `Streetscape.walk_lines`,
which holds mapped walks, pads, steps and door walks but not the kerbed sidewalks. The
poles' first spot (0.8 m past the graph road's half width) is inside the drawn sidewalk
on most residential streets. On c36f, **1,164 of the 1,500 poles** stood on a kerbed
sidewalk (the middle of it, 0.7 to 0.8 m inside its edge), not just the one of
picture 13.

**Rule.** The kit gets the kerbed sidewalks as a keep-out layer of their own
(`KitSpace.sidewalk`, the walk margin; reason `sidewalk`). A pole whose first spot is on
a sidewalk or walk steps past its back edge plus `behind_walk` (0.5 m), then 0.6 and
1.2 m further, so the sidewalk keeps its whole width; mapped kit points are pushed off
sidewalks too, and fences are cut where they would cross one. The kit measure tests the
sidewalk layer as well. Road-sign posts read only the older layers (the sign stage's
own band rule), so they are unchanged.

| Measured | c36f | s38b | s38c |
|---|---|---|---|
| Poles | 1,500 (cap) | 1,500 (cap) | 1,500 (cap) |
| ... on a kerbed sidewalk | 1,164 | 0 | 0 |
| Pole candidates refused for a sidewalk (then tried further back) | - | 321 (budget still filled: 44 left over by the cap) | 321 |
| Kit measure, overlaps at zero margin | 0 | 0 (sidewalk layer included) | 0 |
| Generated fence metres | 26,685 | 26,521 | 26,521 |

Test: `test_kit.py::test_poles_stand_behind_a_kerbed_sidewalk_not_in_it`,
`test_streetscape.py::test_kerbed_sidewalks_are_handed_on_as_lines`.

## 5. The shopping centre, shop units, tenant boards, real names

**What the centre is (measured, s38b layers).** `gers:d6284bce-7775-4e78-a318-37a33a27e9f1`,
10,369 m2, 9 m flat roof, outline 402..472 x -807..-606, west wall 198 m long facing its
car park. An untyped footprint (`building=yes`) the preset typed `industrial`, so its
walls were the ribbed metal set (`wall_metal_ribbed`, the corrugated stock texture: the
"wavy moire" of picture 15). It holds a Binco pick (`clothes_shop/osm:node/6293417687`)
and 8 name boards (one big). The business front could not give it a shopfront because
the metal wall set has no shop piece (`front_kind` stayed `none`), so the 198 m wall was
plain corrugated metal with 3.2 m tenant boards 25 m apart.

**Rules.**

- A shop (front kinds `food`, `store`, `row`) whose building's wall set has no
  shopfront takes one of the region's retail wall sets (the preset's `retail`, then
  `commercial` class facades, picked by a hash of the building ID): every shop has a
  shopfront (`business.front_styles`, `bizfronts.style_hook`). The centre becomes a
  retail wall set; the metal texture and its moire go with it.
- A long shopfront is a row of shop units: a shop door piece every `SHOP_UNIT_M` (12 m),
  counted from the real door's bay, once the front holds at least two units
  (`_facademesh._shop_units`). Drawn only: the real door keeps its markers and walk.
  This also gives downtown shopfronts over 24 m a second door piece.
- Tenant boards on a large building (`big_area` 1,200 m2 and a big class) are sized to
  their share of the wall: 40 % of their slot, at least the plain 3.2 m board, at most
  half the big board (6 m) (`signs.TENANT_SHARE`). Same atlas slot as before (no change
  to the tile caps).
- Decision 11: a chain-style shop shows its stock parody brand only where it can be
  entered. A matched shop without a door (front-only) and a pick of a service the build
  gives no doors to (not in `--shops`) show the place's own name from the map data,
  when it has one (`shopnames.board_look`).

| Measured | c36a | s38b | s38c |
|---|---|---|---|
| Boards showing the place's own name | 43 of 96 | 61 of 96 (front-only half only) | 72 of 96 (29 of them chain-style shops without a door) |
| Centre's wall set | `metal_ribbed`, front `none` | same | `brick_white` (a retail wall set), front `shop`; its 7 tenant boards 6.0 m wide (were 3.2 m), the big board 12 m |

Not done: the 12 matched shops left out as "building has a front already" (a second
tenant of a building that already carries one front) still get no front of their own;
they keep their name boards. A per-tenant front (each tenant its unit, fascia and
awning) needs the business front to handle several sites per building
(`plan.fascia` holds one interval per building). Big boxes with no shop pick in them
(a warehouse store typed industrial) keep the metal walls.

Tests: `test_business.py::test_a_shop_in_a_shed_typed_building_gets_a_retail_wall_set`,
`test_facades.py::test_a_long_shopfront_is_a_row_of_shop_units`,
`test_shop_names.py` (updated for decision 11).

## 6. The verge notch of reports 74 and 75 (described, not changed)

Reports 74 and 75: (-1960.7, 2264.4), Renovo Road (`osm:way/11870946`, primary), a BMX in
a ditch beside the road; in 75 the valley is seen under the verge.

**Measured** (c36f layers, `local/spikes/s38/notch*.py`):

- The road passes through the grid cell (-1962.5..-1950, 2262.5..2275) whose north-east
  node stands at 72.3 m while the other three are at 84.4 to 85.1 m (the hillside drops
  to the river there). The cell's diagonal pulls the terrain under the road and beside
  its west edge down: under the road it is up to 4.8 m below the surface (80.0 under
  84.8 at (-1958, 2267)).
- The road is level at 84.85 m. Its verge on the player's side hangs: at (-1960, 2264.4)
  the verge surface is 84.5 m over ground at 82.9 m; one metre west there is no surface
  and the ground is 83.0 m, then the bank rises to 84.0 and 84.8 m within 2 to 3 m. That
  strip, 1.5 to 1.8 m deep and 2 to 3 m wide between the verge's free edge and the bank,
  is the notch, and through the verge's free edge one sees the hollow under the road
  (report 75).
- The verge feet are computed per edge vertex (`_roaddrape.verge_feet`): each foot
  "landed" where the slope met the ground along its own normal, but between feet and at
  the bend the terrain triangle is lower than the foot line, so the sheet's edge floats.
- Map-wide (`local/spikes/s38/openedge.py`, 97,428 road station sides every 5 m on the
  s38b layers): 324 places where the drawn surface ends more than 1 m above the ground
  beside it (mostly verges held at their 8 m limit, which hang a retaining face the
  sampler does not see), and **5** where the ground then rises back to the edge's height
  within 4 m: notches like this one.

**Why not changed.** The fault is clear but rare (5 places), and the two general fixes
both change road grading everywhere: raising grid nodes beside level roads to a 1 in 2
fill slope from the edge (moves the hillside cliff out by a cell wherever a road runs
along a steep drop), or checking the ground along the whole foot line of every verge
quad and hanging a retaining face or extending the verge across a trough (the
retaining face closes the view under the road but leaves the ditch). Either needs its
own spike with junction-mouth and ride measures before and after (spikes 19 and 22),
which one build left here could not give. Proposed rule for that spike: "a verge foot
counts as landed only where the ground along the foot line between it and its
neighbours stays within 0.3 m of the foot; otherwise the verge continues outward to the
next point where the ground meets its plane (within 4 m), else a retaining face hangs
from it".

## What still needs a look in game

| Where (game x, y) | What to check |
|---|---|
| (1141, -718), shop `gers:731a6aaf` | after the follow-up: `cw_tscanopy01` over the pumps (s38c itself: pumps alone at 4.5 m out); drive a car between pump and shop |
| (-2278, -2423), shop `osm:way/638256273` | the same |
| (843, -676), shop `osm:way/1391250848` | pumps all on one side of the door walk (a walk crosses the other side) |
| (-913, -732), the shop of picture 08 | after the follow-up: the pad and canopy beside the shop, pumps at (-896, -726); in s38c itself no pumps |
| (1225, -869) and (852, -629) | the two canopies of c36f are gone: no stray canopy on the grass |
| any residential street, for example the picture 13 street (camera of `c36-runD` `main_night`) | poles behind the sidewalk, not in it, and not inside front yards' fences or hedges |
| (1679, 247), report 81's house | its door moved down to the ground (was the 6.7 m switchback of picture 06/07) |
| (1909, -460), reports 93/94 | the door moved down; the mapped tree still clear |
| any door 3 to 5 m up | the switchback still walks (spike 36 check 4a) |
| (400, -700) looking east, the shopping centre | retail walls instead of corrugated metal, shop door pieces every 12 m, tenant boards about 6 m wide, the Binco board |
| downtown shopfronts over 24 m long | the extra door pieces read as separate shops, not as a mistake |
| a Pay 'n' Spray and a mod garage pad (`forecourt_pay_n_spray_*`, `forecourt_mod_garage_*` places) | the wider pads reaching the road (wider kerb cut), the spike 36 driveway drive (`spray_driveway`) |
| (-1960.7, 2264.4) | the notch is unchanged (not fixed) |

## Files

- Code: `generate/forecourts.py`, `generate/business.py`, `generate/streetscape.py`
  (`sidewalk_lines`), `generate/props.py` (nudge), `generate/kit.py`,
  `generate/kit_space.py`, `generate/_facademesh.py` (shop units), `generate/signs.py`
  (tenant boards), `generate/shopnames.py` (decision 11), `build/glue/forecourtglue.py`,
  `build/glue/bizfronts.py`, `build/glue/kitglue.py`, `build/glue/shopnames.py`,
  `build/terrain.py` (props note), `build/pipeline.py` (fuel after the streetscape; door
  services to the board rule).
- Data: `data/presets/ne-us-small-town.txt` (`move_rise=5`), `data/services/stock-fronts.txt`
  (`small=cw_tscanopy01`, follow-up).
- Tests: `test_forecourts.py`, `test_business.py`, `test_props_rules.py`, `test_kit.py`,
  `test_streetscape.py`, `test_facades.py`, `test_shop_names.py`.
- Scripts and logs: `local/spikes/s38/` (`build.sh`, `capture.py`, `audit.py`,
  `fuel.py`, `fuel2.py` (follow-up), `side_dbg.py`, `wall_dbg.py`, `mall.py`, `doors.py`, `notch*.py`, `openedge.py`, `*.build.txt`, the
  pickles), report pictures converted in `local/spikes/s38/pics/`.
