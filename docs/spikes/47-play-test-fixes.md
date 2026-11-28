# Spike 47: play-test fixes, reports 95 to 112

Date: 2026-11-27. Map: Lock Haven.

The owner played build `d41c` and filed F8 reports 95-112. The report files are read-only
in the work copy; PNG copies are in `local/spikes/f47/pics/`.

This spike was **offline only**: no game launch, no install, no plugin build. There was
one full build, `f47a`:
- output in `local/spikes/f47a`;
- the spike 41 flag set, run through `local/spikes/s38/capture.py`;
- layers in `local/spikes/f47/build/f47a.pkl`, log in `f47a.build.txt`;
- 20 minutes.

Words used for evidence:
- **read**: code, or gta-reversed as documentation;
- **measured**: offline scripts on the `d41c` or `f47a` layers;
- **rendered**: offline pictures of our own models (texture times vertex colour, with no
  fog, lighting or coronas);
- **inferred**: reasoned, not checked;
- **untested**: needs the game.

Scripts are under `local/spikes/f47/` (`signs/`, `night/`, `fuel/` and the top level).
Coordinates are `d41c` game coordinates; `f47a` keeps them.

## Result in short

| Report | Fault | State | Rule (one line) |
|---|---|---|---|
| 95 | one-way plate reads "NE WAY" | fixed offline | back face behind the post; the words fill the arrow shaft |
| 96, 97 | spray tag floating in a park shelter | fixed, measured in `f47a` | tags only on walls that stand on the ground |
| 99 | speed board too low, heavy frame, small number | fixed; post height measured in `f47a` | real US proportions; lower edge 2.1 m above the drawn walk |
| 100-103 | doors and shopfront bands glow flat orange | fixed, measured in `f47b` | walls and doors take the building night factor; a seeded half of shop panes are lit; a few window panes on the street walls of houses and upper storeys (follow-up) |
| 104 | stair along a shop front, marker at the ground | fixed, measured in `f47a` | no stair along a shop front (the door moves down); stairs keep clear of other doors; marker at the stair top for every layout |
| 106 | guard rail across a Pay 'n' Spray driveway | fixed, measured | forecourt pads and driveways open rails like a side road |
| 108 | exit board a blank white rectangle at night | already fixed by spike 44 | the report shows the board's back |
| 109-111 | fuel station canopy built as a solid box | fixed, measured in `f47a` | a roof on posts never gets a business front; pumps go under a mapped canopy |
| 112 | hospital tenant boards tiny | fixed offline | hospital is a large-building class; no more boards than fit |
| 107 | big store, small boards | no change | the spike 38 rule applied as written; hand-edit territory |
| 98, 105 | - | nothing to do | |

## Report 95: the one-way plate reads "NE WAY"

**Cause (measured on `d41c`'s `saers_one_way_r`).**
- The plate's two faces were 1 cm apart: the back face, `one_way_l`, sat at y = 0.04.
- The post (y +-0.03) stood in front of the back face, so from behind it hid the "O".
- The `d41c` texture itself is whole.
- The words were also small for the shaft.

**Rule.**
- On a two-faced plate the back face sits behind the post (y = -0.05), so the post is
  between the two faces.
- The plate's collision box covers both faces.
- "ONE WAY" fills the arrow shaft: the letters are 0.27 of the plate height.

**Evidence (rendered).**
- One-way back face: before `local/spikes/f47/signs/d41c/saersf_one_way_l.png`; after
  `local/spikes/f47/signs/after/one_way_r.png` and `one_way_l.png`.
- All faces: `signs/before/_sheet.png` against `signs/after/_sheet.png`.
- Test `test_two_faced_plate_keeps_the_post_between_its_faces`.

**In-game check.** By day, look at the post at (18.4, -274.1) from (17.3, -278.8) and
from the other side: it reads ONE WAY in full both ways.

## Report 99 and the other plates: proportions and mounting height

**Cause (measured).**
- Posts stood on the terrain grid, not on the drawn road or walk.
  - At (-891.3, 479.3) the post foot was at 42.34 and the walk at 42.74.
  - So the plate hung 1.72-2.47 m above a foot that was already 0.4 m sunk: chest height.
  - In `d41c`, 157 of 338 plate posts were sunk: 86 by more than 0.2 m, 4 by more than 1 m.
- The preset's `place height=2.1` was read as the plate's centre, not its lower edge.
- The border was 7 % of the plate on each side. With the fitting margins, the number
  ended up about 17 % of the plate height.

**Rule.**
- Mounting height: `roadsign place bottom=2.1` (`data/presets/road-signs.txt`) is the
  plate's lower edge (7 ft). `roadsignglue.plate_centre` works out the centre for every
  plate shape.
- Post foot: a post stands on the highest of three surfaces (`roadsignglue.ride_surface`,
  passed in from the pipeline):
  - the terrain;
  - the drawn road, less its draping lift;
  - a sidewalk up to 0.25 m above that (a kerb).

  Higher surfaces (walls, stairs, decks more than 1.5 m up) are ignored.
- Border: rectangles and diamonds get a thin 2 cm border; triangles and discs keep their
  band.
- Text is sized from the measured ink height: SPEED and LIMIT at 0.105 of the plate
  height, the number at 0.40.
- Plate sizes already matched US plates and are unchanged:

  | Plate | Size (m) |
  |---|---|
  | stop | 0.75 |
  | yield | 0.9 x 0.8 |
  | one way | 0.9 x 0.3 |
  | speed | 0.6 x 0.75 |
  | diamonds | 0.75 |

- US labels go on two lines where the real plate has them
  (`data/presets/ne-us-small-town.txt`): "DO NOT / ENTER" above and below the bar,
  "DEAD / END", "PED / XING".

**Evidence.**
- Rendered: `signs/before/_sheet.png` against `signs/after/_sheet.png`.
- Measured in `f47a`: the report 99 post (`saers_speed_25mph` at (-891.3, 479.3)) stands at
  z 42.75 in `roadsigns0*.ipl` (`d41c`: 42.34).
- Measured: `d41c`'s whole sign plan, written with today's code into
  `local/spikes/f47/signs/smoke/`. The report 99 post foot is now at 42.75, with the plate
  2.10-2.85 m above it (`signs/post_heights.py`).
- Tests:
  - `test_speed_plate_has_a_large_number_small_words_and_a_thin_border`
  - `test_plates_hang_with_their_lower_edge_at_the_mounting_height`
  - `test_posts_stand_on_the_drawn_walk_not_under_it`
  - `test_one_way_words_fill_the_arrow_shaft`

**In-game check.**
- At 18:30, beside the board at (-891.3, 479.3): the lower edge is above CJ's head, the
  "25" is large and the border is thin.
- The stop sign beside a raised road at (-1757.6, 675.9): its foot is on the walk, not
  sunk.

## Reports 100-103: doors and shopfront bands glowing at night

**Cause (read and measured).**
- Spike 31's night rule (`nightlook.KIND_RULES`) gave:
  - every triangle of a shopfront or shop-door bay a factor of 1.15, tinted warm;
  - 35 % of front doors (`door_lit`) a factor of 0.9, warm.
- Each such bay is one quad with one composed texture: wall, frame, door panel and glass
  together. So the whole bay glowed.
- The stock glass is dark in the texture (lum 23-40) and stayed dark: a brighter vertex
  colour cannot light a dark pane.
- In `d41c` that was 1,336 lit shop-bay triangles and 3,025 porch-lit door triangles.

**Rule.**
1. Walls and doors: the `shop`, `door` and `door_lit` kinds take the building factor
   (34/67, neutral). The coronas (`lights_for`) are unchanged, so porch lights and the
   shopfront glow stay as point lights.
2. Lit panes, on shopfront bays only:
   - A seeded share of the glass panes is lit: `PANE_LIT_SHARE` = 0.5, hashed from
     building, ring, edge, bay and pane.
   - Each lit pane gets a quad 0.04 m in front of the glass, with a flat look `p/pane`.
   - By day the quad shows the glass's own mean colour times the bay's colour.
   - At night it shows `PANE_NIGHT` (200, 165, 110), about lum 170, below the signs.
3. Where the glass is comes from data: an optional `glass=x0,y0,x1,y1` field in
   `data/textures/stock-looks.txt`, measured for `shop_cream` and `shop_wood`. It is
   mapped into each composed bay with the same placement `compose_bay` uses.
4. Houses and upper storeys: see the follow-up below.

This replaces spike 31's 1.15 / 0.9 lit bays (`docs/spikes/31` now says so).

**Evidence (rendered from `d41c` re-meshed with the old and new rules).**
- Pictures: `local/spikes/f47/night/r100_compare.png`, `r102_compare.png`,
  `r103_compare.png` and `r104_compare.png` (before night, after night, after day).
  - Report 103's orange band is gone; the wall is as dark as the storeys above.
  - About half the panes are lit.
  - By day the panes read as glass.
- Measured on the town (`night/count.py`):
  - 471 pane quads: +942 triangles (+0.29 %);
  - one more material (`sae_p_pane`, 8 x 8) in 53 of 342 tiles, so up to 53 more draw
    calls;
  - coronas unchanged.
- `f47a`: 2,353 of 2,353 models have night colours; 2,118 lights; `sae_p_pane` is in
  the tile models (`sae_t001.dff`, `sae_t025.dff`, ...).
- Tests:
  - `test_walls_and_doors_take_the_building_factor_only_panes_are_lit`
  - `test_look_table_reads_the_glass_pane`
  - `test_shop_bay_panes_sit_on_the_composed_glass`
  - `test_lit_panes_are_a_seeded_share_in_front_of_the_glass`

**In-game check.** At 21:00, at 00:00 and in rain:
- From (-208.0, -489.0, 40.0) looking north (report 103), and at (-190.2, -468.0):
  - the wall band and door frames are as dark as the upper storeys;
  - about half the panes glow warm; the rest are dark glass.
- At 12:00, at the same spots: no visible quad edge and no flicker from 5 to 80 m.
- At (-431.8, -450.4) and (-450.7, -508.7): no glowing door panels; the porch coronas are
  still there.

### Follow-up: lit windows on houses and upper storeys

The owner had agreed to lit upper-storey windows for the lived-in pass. After the first
pass, houses and upper storeys had no lit window at all.

**Rule.**
- Glass data. `glass=` may list several rectangles separated by `/`, for wall sheets
  with two windows (`StockLook.glasses`). The rectangles were measured on the owner's
  textures, read-only (`local/spikes/f48/overlay.png`), for:
  - the window pieces `win_white`, `win_cream`, `win_sash`;
  - the wall sheets `sheet_siding`, `sheet_brick`, `sheet_brick_arch`,
    `sheet_brick_brown`, `sheet_stone_tall`.

  The upper look of a facade gets its panes:
  - from its sheet's rectangles, the sheet being one bay of one storey;
  - or, for a composed storey, from the window piece through `bay_panes`.
- Which buildings light. Per building, seeded by its ID (`nightlook.window_count`):
  - 50 % are dark;
  - the others show about 1, 2 or 3 panes (weights 0.5, 0.3, 0.2);
  - churches, industry, barns, sheds, garages and canopies stay dark.
- Where the panes go:
  - only on the outer walls facing the street (cosine 0.3 or more; all walls when the
    building has no street front);
  - spread over all bays and storeys of those walls, at a share of count / panes on
    them;
  - each one a quad over the glass, 4 cm out;
  - never on a wall, door or plain metric wall.
- Colour:
  - own look `p/window`, at night `WINDOW_NIGHT` (178, 142, 92), luminance about 148,
    warm and a little dimmer than a shop pane (170);
  - by day the glass's own colour.
- Draw calls. The flat pane looks (`p/pane`, `p/window`) go onto the building atlas
  pages beside the ground-floor bays (`atlasglue.candidates`), so they add no material
  of their own to a tile. The night kind is still found through the atlas cell.

**Cost (measured).**
- First try, a share of a quarter to a third of all panes: +107,738 triangles (+33 % of
  the 328,797 building triangles). Every lit pane is its own quad, and a 3-storey block
  has hundreds of panes. Far over the +2 % asked, so I lit fewer: the count rule above.
- Re-meshed offline on `f47a` (`local/spikes/f48/count.py`): 2,628 lit windows, +5,256
  triangles = +1.6 % of the building triangles.
- Materials in the building tiles, with the atlas as the pipeline plans it:
  - with the pane looks atlased: 4,325;
  - without the windows and with the shop pane unatlased, as in the first pass: 4,349;
  - so the follow-up saves 24 draw calls overall. Unatlased, the window look alone
    would have added one material in 251 of 342 tiles.
- Build **`f47b`** (same flags, 22 min), all tile models `sae_t*.dff` read back
  (`local/spikes/f48/verify.py`):

  | | `f47a` | `f47b` |
  |---|---|---|
  | Triangles | 1,353,600 | 1,358,868 (+5,268, +0.39 % of the tile models) |
  | Materials used | 8,636 | 8,612 |
  | Vertices at the window night colour | 0 | 10,536 (2,634 panes) |
  | Vertices at the shop pane colour | 1,844 | 1,844 (unchanged) |

  - The building atlas holds 152 looks (was 150), `sae_p_pane` and `sae_p_window`
    included, on 3 pages as before.
  - 2,353 of 2,353 models have night colours, 2,118 lights.

**Evidence (rendered, `f47a` layers re-meshed with and without lit windows).**
- Pictures: `local/spikes/f48/r100_compare.png`, `r101_compare.png`, `r102_compare.png`
  and `r103_compare.png` (without, with at night, with by day).
- Some houses show one or two warm panes and most are dark; walls and doors are
  unchanged. By day the panes read as glass.
- With 50 % of buildings dark and 1-3 panes on the others, a street at night is sparse.
  Lighting more costs a quad per pane.

**Tests.**
- `test_look_table_reads_several_glass_panes`
- `test_lit_windows_are_a_few_panes_on_the_street_walls`
- `test_pane_looks_go_on_the_building_atlas`
- `test_lit_windows_are_warm_dimmer_than_shop_panes_and_seeded`

**In-game check.** At 21:00, 00:00 and in rain, on the residential streets of reports
100-102 at (-431.8, -450.4), (-432.0, -449.9) and (-450.7, -508.7):
- some houses show one to three warm panes on the street side, most are dark;
- no wall or door glows;
- at 12:00 the pane quads cannot be seen.

Also on the upper storeys of the block at (-208.0, -489.0) looking north: a few lit
panes above the shopfront.

## Reports 96 and 97: a spray tag floating in Hoberman Park

**Cause (measured).**
- The graffiti is a collectible spray tag, not lived-in kit: `tag_rollin` at
  (136.6, -640.7, 38.2) in `d41c`'s `pickups.ipl`.
- The pickup writer put tags on "the nearest wall of a built footprint", and it counted
  every footprint, roofs on posts included.
- The nearest outline here is `gers:ce4e5de3-...`, a park shelter built as a canopy
  (`roof` `slab`, class `canopy`), 0.02 m from the tag.
- A canopy has no walls, so the tag hung in the shelter's open side.
- 2 of the 39 tags in `d41c` stood on a canopy outline (`local/spikes/f47/tagwall.py`);
  the other 37 are on flat, gabled or hipped buildings.

**Rule.** A tag only goes on a footprint whose walls stand on the ground all round
(`pickup_writer.has_ground_walls`). That rules out:
- a roof on posts (`buildings.roof_only`: `building=roof`, carports, shelters, fuel
  canopies);
- a part raised off the ground by a mapped `min_height` above 0.5 m.

The existing rules still hold:
- the tag is slid along the edge to keep its half width inside the wall;
- it sits 2 cm out from the wall, at `tag_height` above the ground at the wall's foot;
- a pick with no such wall within 6 m is dropped, with a finding.

**Evidence.**
- Test `test_tag_never_goes_on_a_roof_on_posts_or_a_raised_part`:
  - a shelter alone: the tag is dropped;
  - a raised part alone: dropped;
  - a shelter in front of a house: the tag goes on the house.
- Measured in `f47a`: 37 tags (was 39), and none within 15 m of the Hoberman Park
  shelter, which is a `slab` roof on posts.

**In-game check.** Any time of day:
- Hoberman Park, (138.7, -638.1): no tag in the open shelter.
- The same at (261.9, 571.1).

## Report 104: a stair across a shop front, its door marker at the ground

**Cause (measured, `local/spikes/f47/stair104.py`, `shopstairs.py`).**
- The 24/7 at (-190.0, -464.8) (`gers:092653cb-...`, retail, front kind `shop`) has its
  door 2.54 m above the street.
- The door walk gave it a long stair of the `switchback` layout: two flights along the
  wall, 14 risers, rails on both sides. It runs along the shop front, across its windows.
- The shop door marker then stood at the ground. The pipeline raises a marker to the top
  of the stair only for high doors served `straight` or `turned`, not `switchback` (the
  switchback layout came later, in spike 30). Two doors, two levels.
- In `d41c`:
  - 11 high doors on shop fronts had a stair along the wall (5 turned, 6 switchback).
  - 3 shop door markers sat on high-door buildings: an Ammu-Nation (turned, 1.69 m), a
    gym (switchback, 3.77 m) and this 24/7 (switchback, 2.54 m).
  - The gym's and the 24/7's markers stood at the ground.

**Rule.**
- A high door on a shop front gets only the straight stair out from the door.
  - A stair along the wall (turned or switchback) would run across the shop's windows
    and units.
  - So the door is refused and moves down its wall to the ground, and no stair is built.
    This uses the existing `move_doors` path (`streetglue.refused_high_doors`).
  - Code: `streetscape._long_stair(along_wall=False)`, fed by
    `streetglue.shopfront_buildings` from the facade styles.
- Any long stair keeps clear of where every other drawn door is entered and walked out of:
  - points 0.5, 1.5 and 2.5 m out from the door, 0.3 m beyond the stair's half width
    (`DOOR_FRONT_M`, `DOOR_CLEAR_M`);
  - a layout that crosses one is not used.
- The shop door marker stands at the top of the stair for every stair layout the door
  walk builds (`streetglue.SERVED`, which now includes `switchback`). The marker is
  always at the level of the drawn door.

**Evidence.**
- Tests `test_shopfront_high_door_gets_no_stair_along_its_wall` and
  `test_long_stair_keeps_clear_of_another_door`.
- Measured in `f47a`: see the section "Build f47a".

**In-game check.**
- At (-190.2, -468.0), at 21:00 and at noon: the 24/7's door is at the pavement with its
  marker in front of it, and there is no stair or rail along the front. Walk in.
- The gym at (-1043.4, 477.1): its door is at the ground with the marker.

## Report 106: the guard rail across the Pay 'n' Spray driveway

**Cause (measured, `local/spikes/f47/rails.py`, `rails_dbg.py`).**
- Guardrails are built with the road structures (`bridges.build_structures`), right
  after the road surface.
- A rail stops at a "mouth" only where another road *surface* meets the edge.
- The Pay 'n' Spray's pad and driveway (`pay_n_spray/osm:way/1546069290`) are paved
  later, by the forecourt step, so the rail did not see them. The driveway runs from
  (-1840, -1782) to the primary road's east edge at (-1854, -1782).
- The rail there is also an *approach* rail (the river bridge is just north). Approach
  rails were exempt from mouths on purpose, because the mouth probe cannot tell a tight
  ramp's own surface from a side road.

**Rule.**
- Forecourt pads and driveways are mouths, like a side road.
- After the forecourts are planned, the structures are built again with the paved rings
  as `openings`: same ground, about 3.6 s.
- A rail segment is open when its probe points fall in a ring. The probes go out from
  the edge and up to `MOUTH_CLEAR_M` = 4 m along it.
- Unlike the surface probe, an opening cuts an approach rail too: a forecourt is never
  the ramp's own surface.
- Already handled before this spike:
  - kerbs keep off forecourt pads and driveways (**read**: the streetscape takes the
    forecourts and cuts its sidewalks and kerbs for them; not measured here);
  - kit fences and kit objects keep off them too (`kit_space`; **measured**: 0 fence
    samples and 0 kit objects on the 14 pads of `d41c`);
  - mapped side roads and service-road driveways were already mouths.

**Lines changed in `generate/bridges.py`** (the file another agent works in), nothing
else in the file. Line numbers are those of the current file (`git diff -U0` hunks: 1182,
1185-1187, 1216, 1240-1242, 1327-1353, 1638, 1753):
- `_guardrails`:
  - gains the `openings` argument (signature and docstring);
  - `opened = _at_openings(...)` after the mouth probe;
  - `mouth |= opened`, with a comment, before `rule[mouth] = 0`.
- The new function `_at_openings`, after `_at_mouths`.
- `build_structures` gains `openings` and passes it to `_guardrails`.

The pipeline builds the structures again after the forecourts and logs
`guardrails opened at N forecourts: before -> after`.

**Evidence (measured offline on `d41c`'s road meshes and forecourts with today's code,
then in `f47a`).**
- Guardrail: 13,167.6 m -> 13,147.1 m.
  - approach: 2,477.6 m -> 2,457.1 m;
  - drop and median unchanged.
- Rail triangles within 15 m of the Pay 'n' Spray driveway: 18 -> 2 (the rail ends,
  4 m along the edge from the driveway).
- No other forecourt had a rail.
- Mapped car parks and other paved areas (`street_paved`, 332 rings) are not road
  surface either. Added as openings on top of the forecourts, they open no more rail on
  Lock Haven: 13,147.1 m either way (`local/spikes/f47/lots.py`, measured on `f47a`). So
  they are not passed; the same argument takes them if another town needs it.
- Test `test_guardrail_opens_where_a_forecourt_driveway_meets_the_road`.

**In-game check.** At (-1857.5, -1778.4), any time: drive from the primary road straight
into the Pay 'n' Spray's driveway. The rail ends about 4 m either side of it.

## Report 108: the exit board blank and white at night

**Cause (measured).**
- The report's camera was behind the board.
  - `saersx2` stands at (-2412.6, -2506.5), heading 297.6, facing (0.886, 0.463).
  - The camera, at (-2419.4, -2512.4), is on its back side.
- In `d41c` the back was untextured, prelit about 150, with no night set: full bright at
  night. Spike 36 already saw it as plain white from behind.

**Already fixed by spike 44** (read back from today's model):
- the back takes the pole metal (75 by day, 28 at night);
- the face is 104 by day, 39 at night;
- the road-sign text "US 220 / State College / Williamsport" is still attached, 0.11 m in
  front of the face.

The game draws road-sign text unlit and white, as on stock boards (read,
`CustomRoadsignMgr.cpp`), so it shows at night from the front. Nothing was changed for
108.

**In-game check.** At 04:00:
- From (-2419.4, -2512.4) the back is dark grey metal.
- From about (-2400.2, -2500.0), 14 m in front of the board: white text on the dark
  board.

## Reports 109-111: the fuel station canopy built as a box

**Cause (measured, `local/spikes/f47/fuel/`).**
- The grey box at (-2409, -2544) is `gers:626d318e-...`, 266 m2. The data types it as a
  roof (class canopy), so it started as a roof on posts.
- The station's map point (`fuel_station/osm:node/1769087785`, 0.5 m away) took the
  canopy as its building.
- The business front then turned it into a flat-roofed box with walls
  (`business.flat_roofs`), tinted it and put a small board on it.
- The pumps went on a pad beside the box.
- The same fault at the truck stop near (844, -657):
  - the canopy `gers:243e72e1-...` (302 m2) was a box carrying a 24/7 shopfront and its
    marker;
  - a stock canopy was added beside it.

**Rule.**
- A roof on posts (`buildings.roof_only`: `roof` `slab`, or the canopy class:
  `building=roof`, carports, shelters, fuel canopies) never gets a business front, a
  flat business roof or a name board. It stays open underneath and drivable.
- Shop and fuel picks find their door on buildings with walls only. A pick within 3 m of
  a roof gets no front and no generated building.
- A fuel pick uses the nearest mapped canopy of at least 60 m2 within 40 m:
  - two pumps in a row along its long side, 3.5-8 m apart, clear of roads and walks;
  - no stock canopy.
- The shop keeps its own front.

**Evidence (measured in `f47a`).**
- Both canopies are `slab`: open roofs on posts.
- The fuel note reads "2 with pumps under their mapped canopy":
  - pumps at (-2419.8, -2565.9) and (-2412.7, -2562.1) under the first;
  - pumps at (840.4, -656.4) and (848.3, -657.5) under the second.
- 3 stock canopies remain, at the three stations without a mapped one. There were 4: the
  truck stop's is gone.
- 10 pumps: 0 off their pad, 0 in front of a door, 0 on a walk.
- Tests in `test_business.py`.

**Shop door on a canopy.** In `f47a` the 24/7 pick under the truck-stop canopy still had
its door marker at (845.0, -652.1), with no shopfront: a marker in the open air. After
`f47a` the pipeline drops a shop door whose building is a roof on posts and gives a
note ("its building is a roof on posts, no door"). Measured on the `f47a` layers
(`local/spikes/f47/roofdoors.py`): 1 of 24 doors goes, this one. The 24/7 there is no
longer enterable. Giving it a door on another building would mean changing `DoorFinder`
in `restarts.py`, which the respawn work owns. Not built again.

**Left for the owner.** An empty paved pad is still planned beside the first canopy.

**In-game check.** At 04:00 and at 12:00:
- At (-2416, -2564): an open roof about 4 m up on posts, drivable underneath, with two
  pumps under it. The shop at (-2408, -2595) keeps its front.
- At (844, -657): the same, no second stock canopy, and no 24/7 marker under the
  canopy (from the next build).

## Reports 112 and 107: tenant boards

**Cause (measured).**
- The hospital (`gers:24e528b8-...`, 7,316 m2) was not in the sign rule's large-building
  classes, so spike 38's sizing (`signs.TENANT_SHARE`) never applied. 13 places shared a
  30.3 m wall, and every board shrank to 1.98 x 0.49 m.
- The big store (report 107) is under the rule, and the rule worked as written, so
  nothing changed:
  - its tenant boards are 3.46 m (40 % of 8.65 m slots);
  - its own board is 5.4 x 1.35 m because it is fitted to the 4.2 m ground-floor band,
    and the wall above is too low for the full 12 x 3 m board.

**Rule.**
- `hospital` is a large-building class, in the code default and in the
  `ne-us-small-town` preset's `big_classes`.
- A wall holds no more boards than fit at the plain width. The least prominent places are
  left out and logged as "front full".
- The big board goes to the place whose name matches the building's own name.
- On a tall building, a big board that does not fit the ground-floor band goes high on
  the wall at full size.

**Evidence (measured, re-planned on `d41c`, `fuel/tenant2.txt`).**
- Before: 13 boards of 1.98 m.
- After: 8 boards:
  - the building's own name, 12 x 3 m, with its lower edge 11 m up (eave 14.4 m);
  - seven boards of 3.0 x 0.75 m at the ground-floor band.
- Five places are left out.
- Test in `test_signs.py`.

**In-game check.** At 12:00, looking east from (-1660, -716): one big board high on the
wall, and at most seven boards about 3 m wide at shopfront height.

## Reports 98 and 105

Nothing needed: 98 is a four-way jam, and 105 is the owner's reference picture of the
forest edge, to keep as it is.

## Build f47a (measured)

Same flags as `d41c` (spike 41). The tree also held other agents' work in progress
(bridges over water, the app). Exit 0, no traceback.

| | `d41c` | `f47a` |
|---|---|---|
| Spray tags | 39 | 37 (the two on canopy outlines dropped, none re-placed) |
| Doors moved down their wall | 232 (77 high doors with no stair) | 243 (88): the 11 shop-front high doors that had a stair along the wall |
| Long stairs at high doors | 750 | 739; high doors on shop fronts are now straight only (8) |
| 24/7 at (-190.0, -464.8) | switchback stair, marker 2.54 m below the door | no high door, no stair; marker at the door, z 36.77 |
| Gym at (-1043.4, 477.1) | switchback, 3.77 m, marker at the ground | door moved down, marker at the door |
| Guardrail | 13,168 m | 13,147 m (opened at the Pay 'n' Spray driveway) |
| Fuel | 4 stock canopies, 2 canopies built as boxes | 3 stock canopies, 2 mapped canopies with pumps under them |
| Sign posts / knock over | 641 (spike 44 smoke run: 635) | 845 / 839 (spike 45's stops included) |
| Night | - | 2,353 of 2,353 models with night colours, 2,118 lights |

Code changed after `f47a`: the pipeline drops shop doors on roofs on posts (above), and
the lit windows (follow-up). Both are in build **`f47b`** (`local/spikes/f47b`, layers
`local/spikes/f47/build/f47b.pkl`, log `f47b.build.txt`).

In `f47b` the truck-stop 24/7 pick has its door on a generated service building
`svc:37c25e6264388e7e` at (834.8, -623.4), not under the canopy. The log says "its building
... is a roof on posts, door on svc:...". That rerouting comes from the other agent's
work on picks, not from this spike.

## Files

Paths are relative to `engine/src/saearth/` unless they start with `data/` or `tests/`.

- **Signs:** `build/glue/roadsignglue.py`, `generate/roadsigns.py`,
  `data/presets/road-signs.txt`, `data/presets/ne-us-small-town.txt`,
  `tests/test_road_signs.py`.
- **Night:** `generate/nightlook.py`, `generate/_facademesh.py`, `generate/facades.py`,
  `catalog/looks.py`, `build/glue/atlasglue.py` (follow-up), `data/textures/stock-looks.txt`,
  `tests/test_nightlook.py`, `tests/test_facades.py`; `docs/spikes/31-night-ground-ring.md`.
- **Canopies and boards:** `generate/buildings.py` (`roof_only`), `generate/business.py`,
  `generate/forecourts.py`, `build/glue/bizfronts.py`, `build/glue/shopnames.py`,
  `build/glue/forecourtglue.py`, `generate/signs.py`, `data/presets/ne-us-small-town.txt`,
  `tests/test_business.py`, `tests/test_signs.py`.
- **Tags, stairs, rails:** `generate/pickup_writer.py`, `generate/streetscape.py`,
  `build/glue/streetglue.py`, `generate/bridges.py` (rail gap only), and
  `build/pipeline.py`. The pipeline changes cover the stair shop fronts, the marker rule,
  rebuilding the structures with openings, the sign surface, and dropping shop doors on
  roofs. Tests:
  `tests/test_pickup_writer.py`, `tests/test_streetscape.py`, `tests/test_bridges.py`.
