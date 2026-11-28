# Spike 35: road signs, street names, exit text, and real names on generic businesses

Date: 2026-11-27. Map: Lock Haven (the full test build). Phase 1 was **offline only**:
another agent had the game, so nothing here was seen in game. Every claim is marked
**measured** (build output, offline scripts on built files or captured layers),
**read** (gta-reversed as documentation, research notes) or **inferred** (my reasoning).
What needs the game is at the end, with the places to look.

The owner's words: "The stock game should certainly have stop signs and basic road
signs"; "Stock sign models for now, but I'm interested in generating real signs with
real data at some point"; on businesses: generic local businesses (bars, gyms, barbers,
tattoo parlours and similar) show their real name from map data and work as the stock
business, chain-style ones keep the stock parody brand; "a shopping centre with a
charity shop that is just blank".

## Result in short

- **Built** (offline, `local/spikes/s35-after1`, the full flag set of spike 27): 493 sign
  posts on Lock Haven from the map data and regional rules, 165 street names on 180
  posts, 3 motorway exit boards whose text the game draws with its own sign font, and
  zero posts in a keep-out by an independent brute-force measure. Generic businesses
  show their real names (42 boards drawn); 49 matched shops that are not picks keep a
  front and sign; the shopping centre with the charity shop now has its front and eight
  tenants' boards.
- **Not seen in game.** The road-sign text effect on our own models is unproven in game
  (section 6 says exactly what the first run must show).
- Each part is a build switch, default on: `road_signs`, `street_names`, `sign_text`,
  `shop_names`, `matched_fronts`, `sign_fronts` (`--no-...` in `realterrain.py`).

## 1. What the stock game offers (measured on the user's install, read-only)

- **No stock stop-sign object exists** (spike 07 found the same). The stock textures do
  exist: `Stop2_64` (a STOP octagon, in `cj_barr_set_1`, on a gate box), `ws_roadwarnings`
  (four yellow diamonds: side road, T junction, winding road, crossroads), `railxing`
  (the RAILROAD CROSSING crossbuck), `railxing3` (the round RXR advance warning),
  `NoParking2_128`, `roadsignbackground128` (the stock blank highway board, navy with a
  grey edge). Contact sheet looked at by eye; pictures only in my scratch folder.
- **Stock sign objects the slim base keeps** (kept IDE, id, collision; the same check
  as the kit): `ws_roadwarning_01` (side road), `_03` (T), `_04` (crossroads), `_02`
  (winding), `_05`; `noparkingsign1`; `gen_roadsign1/2` and `roadsign` (blank highway
  boards); `traincross1` (the barrier with its crossbuck, already placed at level
  crossings on the train route, spike 17). The warnings have an `object.dat` entry, so
  they live in the Dummy pool (2,500; 1,701 used at start). The face of a
  `ws_roadwarning` model looks along its +x (measured from its geometry).
- The RXR models `trainsign01_lvs` and `des_trXingsign02` and the Las Venturas street
  blades `vegstreetsign1/2` are in dropped exterior IDE files: not usable as objects.
- **No stock speed-limit sign exists** (no model, no texture): speed limits are not
  signed (the owner's condition "where a suitable stock sign exists").
- Traffic signals: already built and proven in game in spike 08 (lights at
  `highway=traffic_signals` junctions, light phases in the path files, cars queue on
  red). Nothing changed; signalised junctions get no stop or give-way sign.

So "stock signs" here means: the stock warning objects where they fit, and stock
textures on generated plates (stop, railroad); every other face is a plain generated
board from preset data (no agency design or shield copied).

## 2. The rules and where they live

Data: `data/presets/road-signs.txt` (the neutral default) and `roadsign` lines in the
regional preset (`data/presets/ne-us-small-town.txt`): a preset line replaces only the
keys it names. Stock looks: four new `rsign_*` lines in `data/textures/stock-looks.txt`
(names only). Code: `saearth.generate.roadsign_rules` (parser),
`saearth.generate.roadsigns` (the plan, pure), `saearth.generate.signtext` (stock-font
text and rotation), `saearth.build.glue.roadsignglue` (inputs and writers).

- **Driving side**: nothing in the project expressed it (every stage has
  `right_hand=True` as a default). New key `roadsign traffic side=right|left`, read only
  by the sign stage; the other stages were not rewired (open question 1).
- **Placement**: on the driving side of the traffic a sign faces, `setback` 0.45 m
  beyond the carriageway edge, `back` 2 m past the widest crossing road, further back in
  steps of 2, 4, 7 m when blocked. Keep-outs: the lived-in kit's `KitSpace` (no kit file
  edited) read for posts by `SignSpace`: never within 0.25 m of a carriageway, never on
  a stair, landing, door walk, forecourt, rail bed, airfield strip or edge roadblock
  (the kit's keep-out edges), building, water or within 0.3 m of another object; on a
  sidewalk or footway only in its outer 0.55 m (the kerb band), the rest stays clear.
  Every post placed joins the kit space's object layer, and the forest stands keep
  clear of posts (`roadsignglue.for_stands`). Junctions within 40 m of the core edge
  and boundary nodes are skipped (the edges agent's roadblocks).
- **Control**: mapped `highway=stop` / `give_way` nodes snap to the junction within
  30 m and sign the approach they stand on (`stop=all`: every approach). Where the data
  is silent: the approach of a minor road (`control minor`) at a junction whose top
  road is of a `control major` class and has no signals gets the region's fallback face.
  Neutral default: give way; North-American preset: stop. All-way stops only where the
  data says `stop=all` (`all_way=mapped`); `all_way=minor` exists but is off.
- **One way**: a double-sided ONE WAY board along the street at its entry (each face's
  arrow points the way traffic flows as that face's viewer sees it), a no-entry disc
  facing wrong-way traffic at the exit. Divided carriageways, links, service roads and
  motorways are left out.
- **Dead end**: at the entrance of a chain of residential or unclassified roads that
  ends at a node with no other vehicle way (not the map edge), at least 60 m long;
  `noexit=yes` at the end counts it as mapped.
- **Railway**: an advance warning (stock `railxing3` on a disc) 60 m before every
  vehicle level crossing on each approach (45, 30, 25 m when the road is shorter); a
  crossbuck (stock `railxing` cut as an X) at crossings without barriers.
- **Pedestrian crossings**: `highway=crossing` with `crossing=marked|zebra|uncontrolled|yes`
  on trunk to tertiary roads, not within 40 m of signals, both directions.
- **Warnings**: the stock `ws_roadwarning` objects (side road, T, crossroads) 110 m
  before an unsignalled junction on a road of 70 km/h or more of those classes.
- **Street names**: one post per junction of two or more differently named streets,
  main and downtown streets first (the sum of the two best class ranks), a blade along
  each of the two most important streets at 2.6 and 2.86 m, both sides; `mount=auto`
  (neutral) hangs a plate on the corner building's wall when one is within 4 m, `post`
  (North America) always uses a post. Names are cleaned, then shortened by the
  region's `roadsign abbreviate` table (Street=St and so on in the US preset), drawn by
  the project's renderer (any script it has fonts for) on a board of the preset's
  colours (neutral white with dark text, US green with white text).
- **Direction and exit signs**: before a link road leaves a road of `exit classes`
  (motorway, trunk, primary), `exit ahead` (150 m) before the diverge on the main
  carriageway's driving side, with text from the map data: `EXIT <junction:ref or the
  motorway_junction node's ref>`, `destination:ref`, then `destination` (or the node's
  `exit_to`), at most four lines. Text the stock font can show (`signtext.stock_lines`:
  its 86 characters plus `_`, at most 16 a line after the region's abbreviations,
  accents never stripped) goes on the stock blank board as a stock road-sign text effect
  (2dfx type 7, world coordinates, one model per board placed once, the same as stock);
  anything else is baked into a generated board. Refusals are counted by reason.
- **Caps** (`roadsign caps`): 700 posts, 40 a tile, 40 warnings, 60 crossings, 80 dead
  ends, 120 one-way, 180 street-name posts, 40 text boards.
- Third-party text (names, destinations, refs) is data: cleaned, measured and drawn or
  stored as sign text, never interpreted (rule 10).

Writers (`roadsignglue.write`, after the tiles' models take their ids): `saers_<face>`
(post and plate, shared, placed at every sign of that face), `saers_npost` and one
blade model `saersn<k>` per street name (both sides textured), `saersx<k>` per text
board (two posts, the board, the effect), stock warnings by their stock ids. One
dictionary `saerdsign.txd` (one slot of the TXD pool), `roadsigns.ide`,
`roadsigns.col` (a box per post), `roadsignsNN.ipl`. Ids from the same free pool as the
tiles' models. Plates are cut to their shape in geometry (octagon, triangle, diamond,
disc, X), so no texture needs alpha. Front faces wind as the name boards that were seen
right in game in spike 26 (a test compares them).

## 3. Business fronts and real names

- `data/services/stock-fronts.txt`: `name=real` on barber, tattoo, gym, bar or club and
  car dealer; the chains (burger, chicken, pizza, Ammu-Nation, 24/7, the six clothing
  chains) keep `name=stock`. SubUrban and Didier Sachs, which have no stock sign
  texture, now show their stock name drawn as text instead of "Clothes". No brand list
  anywhere: which service a place is comes only from the scan's shop-type rules.
- **Real names** (`saearth.build.glue.shopnames`): a site of a real-name service shows
  the place's own name (the candidate's cleaned name from the map data) on its fascia,
  drawn in the service's colours; without a name it keeps the stock sign or label.
- **Every matched shop keeps its front and sign** (`generate.shopnames.front_only_sites`):
  every real match of the scan's candidate layer that is not a pick (and substitutes
  whose rule the front names in `also=`: sports centres and fitness studios count as
  gyms) gets a shopfront, awning and board, no door and no interior, keeping its walls
  and roof (row style; it may be one unit of a block or a mall). Read at build time from
  the library's candidate layer; no rescan. Fuel fronts need a pick (canopy and pumps).
- **Barbers** as a working class: catalogue, fronts and names here; the doors and
  script are the script agent's (`spikes/32`), still off by default until proven in game.
  Barber is not added to `TESTED_SHOPS`.
- **Tenants beside a business front**: a large building (`sign rule big_area`, 1,200 m2,
  a mall or block of units) with a business front keeps its other tenants' name boards;
  only the front's own places are left out, and their slots leave the fascia's stretch of
  wall free (`signs.wall_slots`). A small building with a front shows the front only.

## 4. The charity shop in the shopping centre (measured)

Traced on the captured layers of spike 30's build (`local/spikes/p30/p30-after3.pkl`,
script `local/spikes/s35/trace_charity.py`):

- The centre is footprint `gers:d6284bce...` (10,369 m2, a 200 m strip mall at about
  (435, -713)). Its tenants are in the data: Goodwill (OpenStreetMap `shop=charity`,
  Overture `second_hand_store`), Grocery Outlet, CVS, Save A Lot, Label Shopper, Metro,
  the community centre, a bus stop and others.
- Goodwill was **picked** (a clothes pick, Binco by shop type): not lost to the cap.
- Its building had **no street front**: `building_class.road_fronts` measures from the
  centroid to the nearest public street within 60 m and skips service roads; the
  centroid is 70 m from the nearest public road, the mall being served by a service road
  and its car park. So the business front was skipped ("not drawn or no street front"),
  the facades drew no shopfront on it (the large-building wall style), and
- because it held a pick, **every tenant's name board was dropped** as well (the name
  signs skipped whole pick buildings: 88 such drops on the map).

General cause: fronts measured from the centroid against public streets only, and pick
buildings blanking all tenants. General fixes: (1) **sign fronts**
(`generate.shopnames.sign_fronts`): a building without a street front faces, for signs
and business fronts only, the car park with the longest frontage along its outline
within 25 m, else the nearest drivable way (service roads included) from its outline
within 150 m; the facades' own fronts are unchanged except that a business site's
building gets the shopfront on that wall; (2) tenants keep their boards in large
buildings (section 3). Result on the captured layers (measured): the mall faces its big
car park to the west, Goodwill gets the Binco front, and eight tenants get boards
(Metro, Grocery Outlet, CVS, the community centre and four more); 407 buildings
without a street front get a sign front map-wide.

## 5. Counts on Lock Haven (measured, build `s35-after1`, log `local/spikes/s35/s35-after1.build.txt`)

Road signs (posts placed; candidates; why the rest were not placed):

| Kind | Placed | From the data | By rule | Candidates | Not placed |
|---|---|---|---|---|---|
| Stop / give way | 127 (126 stop, 1 give way) | 11 | 116 | 149 | 13 no spot on a short approach, 5 carriageway, 4 walk |
| One way / no entry | 91 (45 / 46) | 91 (`oneway`) | | 96 | 5 carriageway |
| Dead end | 43 | 13 (`noexit`) | 30 | 44 | 1 carriageway |
| Pedestrian crossing | 36 | 36 | | 37 | 1 carriageway |
| Railway advance warning | 10 | 10 | | 17 | 7 stair (the rail bed keep-out along roads beside the track) |
| Stock junction warnings | 3 (side road) | | 3 | 3 | |
| Street name posts | 180 (165 distinct names) | 180 | | 397 | 204 over the cap, 13 carriageway |
| Exit boards | 3, all as stock sign text | 3 | | 6 | 3 carriageway (a second link at one junction, a short main edge), 1 main road too short |

- Data versus fallback: the map has only 13 mapped stop or give-way nodes (12 in the
  props data, 1 give way); 11 were signed (2 not near a junction of the graph). The rest
  of the control signs are the fallback rule. Spike 07's 156 "stop positions" (STATUS:
  152) were the old props rule's fallback, never placed; this stage supersedes that dead
  role (left alone in `props.py`).
- Crossbucks: none needed (every vehicle level crossing on the train route has the
  stock barriers with their own crossbuck); text refused for the stock font: none (all
  three exits fit 4 x 16 after abbreviation). Data: 18 ways with destinations, 7
  `motorway_junction` nodes, 372 crossing nodes, 19 vehicle level crossings.
- Files: 176 models (ids 4484 to 4667 from the free pool, after the tiles' 2,390), one
  TXD `saerdsign.txd` 1.9 MB with 174 textures, 853 placements in one file, 3 road-sign
  effects (one per model).
- **Keep-outs**: posts in a keep-out at zero margin (independent brute force over the
  carriageway, stair and walk segments and the building rings; target none): **{}**
  (none).
- Limits: building pool (13,000 at once, text IPLs all at start; about 9,900 before
  signs on spike 33's measure): +853, about 10,750. Dummy pool: +3 (stock warnings).
  TXD pool: +1 slot. Road-sign effects: the per-model 2d effect count is a byte (255,
  read: `CBaseModelInfo::m_n2dfxCount`); ours carry 1 each. No per-sign or global limit
  is in the reversed code (`CCustomRoadsignMgr`): each sign makes one 8 x 16 px-per-
  character 32-bit raster per line when its model streams in (16 chars x 4 lines: about
  32 KB), drawn while its model draws, opaque to 40 m, faded out at 500 m. Coronas:
  none added. Build time of the sign stage: about 4 s plan, the writers a few seconds.

Businesses (same build):

| | Before (`s35-before`, all six switches off) | After |
|---|---|---|
| Business fronts drawn | 42 boards (picks only) | 93 boards: picks plus 49 matched shops without a door (barber 9, pizza 8, clothes 8, bar or club 6, car dealer 6, gym 6, tattoo 4, burger 1, 24/7 1) |
| Boards with the place's own name | 0 | 43 sites (42 drawn boards: one name repeats) of 44 sites of real-name services |
| Fronts skipped ("no street front") | yes, the mall's Goodwill among them | none |
| Name boards | 354 of 451 candidates | 391 of 451 |
| Left out "service pick (business front)" | 74 (whole buildings) | 156 (more front buildings; in large buildings only the front's own places) |
| Left out "no street front or not drawn" | 94 | 12 |
| Sign fronts added | | 407 buildings |

Teleport places (written into `saearth-places.txt`, x y ground heading; standing in
front of the sign, looking at it):

| Check | Place |
|---|---|
| Stop-controlled junction | `sign_control_stop` 2386.2 810.7 |
| Give way (the one mapped) | `sign_control_give_way` 913.4 -1100.4 |
| Signalised junction (lights, no sign expected) | 142.3 -155.7 (a mapped signal node downtown) |
| Exit with stock text ("EXIT 109 / PA 150 / Mill Hall / Flemington") | `sign_text` -1792.7 -2828.2; board at (-1804.5, -2835.8, z 54.2); also EXIT 111 at (634.7, -1524.6, z 39.7) and US 220 at (-2412.6, -2506.5, z 37.6) |
| Street-name corner | `sign_name` 131.7 -162.8; E Main St / N Vesper St post at (412.9, -73.0) |
| One way / no entry | `sign_oneway` 966.1 -179.5 |
| Dead end | `sign_dead_end` 523.1 -828.6 |
| Railway crossing | `sign_rail` 924.4 -558.7 (advance warning) and `rail_crossing_6` 923.4 -532.3 |
| Pedestrian crossing | `sign_crossing` 183.5 -525.3 |
| Stock junction warning | `sign_warn` -2025.9 2498.0 |
| Named barber front (The Craft Barber, a pick) | door 908.7 -125.1, facing 172 |
| Named bar front (Old Corner Bar & Grill) | door 556.6 -186.1, facing 262 |
| Named gym (Rogers Gym) | `gym_3` -1042.8 480.0 |
| Shopping centre (Goodwill as Binco, tenants' boards on the west wall) | 380 -700, looking east (heading 270) |

## Determinism and the before build

Builds (measured): `s35-after1` (1,327 s), `s35-after2` (1,192 s), `s35-before` (the
same tree with the six switches off, 1,161 s), all with the full flag set of spike 27,
into my own folders through `local/spikes/s35/run.py` (realterrain without copying
reports into the library), the work copy untouched. `outhash.py` after1 against after2:
133 files differ, all of them streetscape models (`sae_s*.dff`) and `terrain.col`:
another agent changed `generate/streetscape.py` at 06:31, between the two builds (file
time). Every file of this job (`roadsigns.*`, `saerdsign.txd`, the 176 sign models, the
business and sign atlases in the tile models, `signs.json`, `roadsigns.json`) is
identical. Map folder 774 MB before, 780 MB after.

The before build is not quite the old code: with the switches off, a large building
holding a pick still keeps its tenants' boards (the skip by place is unconditional).
The business columns therefore understate the old blanking a little (spike 30's log had
88 boards dropped as "service pick").

## 6. Verified offline versus what needs the game

Verified offline (tests on synthetic data, `engine/tests/test_road_signs.py`,
`test_shop_names.py`, and the build): the rules parse with preset overrides; placement
on the driving side (left-hand traffic mirrors), facing the arriving traffic, clear of
carriageways; mapped stop and all-way stop; fallback; signals suppress control signs;
one way and no entry; dead ends (`noexit` as mapped); rail advance and crossbucks;
street names and the abbreviation table; exit text from destination tags, and a
refused name (non-Latin letters) baked instead with its reason counted; the stock-font
text test (never strips accents); `sign_rotation` checked against the game's rotation
order (z, then x, then y, read in `CEntity::CreateEffects`) for eight headings: face
towards the traffic, upright, not mirrored, and the stock example (0, -90, -90) has the
same form; a sign model with a road-sign effect (world coordinates) beside a light
(model coordinates) written and read back through the DFF reader; plate winding equals
the name boards' (seen right in game in spike 26); face pictures deterministic and
power-of-two; real names, matched fronts, `also`, sign fronts towards a car park, the
tenants' slots beside a fascia. The full test suite passes (1,559 passed, 13 skipped).

Needs the game (first run, about 30 minutes, muted, `run_unattended.py`):

1. **The stock road-sign text on our own model** (the one piece that can crash: the game
   dereferences the atomic `CreateRoadsignAtomic` returns, read at `Entity.cpp` 1090).
   At `sign_text` (-1792.7, -2828.2), daytime, 20 m and 60 m from the board: the four
   lines "EXIT 109 / PA 150 / Mill Hall / Flemington" on the navy stock board, readable
   from the approaching carriageway (not mirrored, upright, in front of the board, not
   inside it), invisible from behind (one-sided, inferred), fading out between 40 and
   500 m; no crash when the model streams out and back in (drive away 600 m and back).
   If the text is mirrored, rotated or behind the board, the fix is in
   `signtext.sign_rotation` or the 0.03 m offset, not in the data. Also check that `_`
   shows as a blank and that the centring padding reads centred.
2. Stop at `sign_control_stop`, give way at `sign_control_give_way`: plate faces the
   arriving traffic, the stock STOP picture right way round, post on the verge or
   kerb band, not in the walk; a car hitting it (posts collide, not breakable).
3. One way (`sign_oneway`): the arrow on both faces points the way traffic flows; the
   no-entry disc faces a driver turning in the wrong way.
4. Street names (`sign_name`): the blades read along their streets from both sides,
   at 2.6 m, not mirrored.
5. Rail (`sign_rail`), dead end, crossing, the stock warning (`sign_warn`): the
   `ws_roadwarning` face towards the traffic (its +x, measured from the geometry).
6. Businesses: the barber, bar and gym fronts with their real names; the shopping
   centre's west wall with the Binco front and eight tenants' boards; a non-pick
   front has no door marker (walking into it does nothing).
7. From the log: the building pool at start (expected about 10,750 of 13,000),
   streaming peak and frame rate of the town sweep against spike 31's.

## Open questions for the owner

1. **Driving side.** The project had no notion of it; signs read `roadsign traffic
   side` from the preset. Paths, signals, lamps and bridges still assume right-hand
   traffic. Should driving side become a recipe or region setting all stages read
   (needed for Cork)?
2. **North-American fallback: stop on the minor arm.** 116 stop signs by rule. All-way
   stops only where mapped. Too many, too few?
3. **Chains that are real matches but not picks** (8 real pizza places, a burger place,
   clothes shops) now get the stock chain front (Well Stacked Pizza and so on) without a
   door: GTA tone, or should non-picked chain matches show their own name instead?
   And should clothing substitutes (discount stores, jewellers, which the owner's list
   names) count as matched for fronts (they do not by default: only real matches)?
4. **Speed limits**: no stock sign exists. A plain generated board ("SPEED LIMIT 25")
   from `maxspeed` (108 ways mapped) is easy with the same machinery. Wanted?
5. **Street names cap 180 posts** (397 junctions qualify): raise it (each post is three
   objects in the building pool)?
6. **Exit boards**: on the stock navy blank board when the stock font can show the text,
   the preset's colour (green in the US preset) when baked. Keep the stock board, or
   always use the region's colour?

## Files

New: `data/presets/road-signs.txt`, `engine/src/saearth/generate/roadsign_rules.py`,
`generate/roadsigns.py`, `generate/signtext.py`, `generate/shopnames.py`,
`build/glue/roadsignglue.py`, `build/glue/shopnames.py`, tests
`engine/tests/test_road_signs.py`, `engine/tests/test_shop_names.py`, this note. Spike
scripts in `local/spikes/s35/` (not committed).

Changed (small exact edits): `generate/business.py` (`FrontRule.names`, `also`;
`BusinessSite.look`, `front_only`), `generate/signs.py` (`skip_places`, `reserved`,
`wall_slots`), `generate/building_preset.py` (`roadsign` is a known preset entry),
`build/glue/bizfronts.py` (board look, fascia record, sign fronts in the style hook and
`plan_name_signs`), `build/pipeline.py` (the shop names block, the sign stage after the
kit, posts for the stands, the sign writer after the tiles' ids, gta.dat lines, places),
`build/options.py` (six switches, default on: `shop_names`, `matched_fronts`,
`sign_fronts`, `road_signs`, `street_names`, `sign_text`), `tools/spikes/realterrain.py`
(`--no-...` flags), `data/services/stock-fronts.txt`, `data/textures/stock-looks.txt`,
`data/presets/ne-us-small-town.txt` (a `roadsign` block).
