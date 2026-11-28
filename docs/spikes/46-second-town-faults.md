# Spike 46: the second town's faults (Bellefonte, PA)

Date: 2026-11-27. Maps: Bellefonte, PA (the first town built through the app after Lock
Haven, spike 43) and Lock Haven as the guard. **No game launch**: everything here is
read from the build reports, measured offline or built; nothing was seen in game.
Words used: **measured** (offline scripts on the cached map data and layer pickles),
**built** (a full engine build), **inferred** (my reasoning), **untested** (needs the
game).

Inputs:

- Bellefonte: a private copy of the app's library entry (`local/spikes/d46/library`,
  copied from `local/tmp-e2e/library`, which was not written to). The "before" report is
  the app build of spike 43 (`local/spikes/d46/before/findings.json`, `build-log.jsonl`).
- Lock Haven: `local/library` (read only) and the spike 41 layers (`local/spikes/d41/`).
- Offline instrument: `local/spikes/d46/roadwater.py` runs the pipeline's road and
  water stages only, with the same calls in the same order (hand edits and the
  airfield included), then the water and deck detectors. It reproduces the before
  reports exactly: Bellefonte 48 water_without_bridge, 1 deck_too_short, 2
  deck_invented, 4 bridge_flattened; Lock Haven 4 and 5 (as in `d41c`). About 60 s per
  town. Helper scripts beside it: `classify.py`, `regions.py`, `bover.py`, `clear.py`,
  `samerects.py`, `hdiff.py`.
- Full build: see "The build" at the end.

## Result in short (Bellefonte, built twice; Lock Haven measured offline)

| | Bellefonte before (spike 43 app build) | Bellefonte after (build 2) |
|---|---|---|
| Findings | 407 (1 high, 196 medium, 196 low, 14 info) | 357 (0 high, 143 medium, 198 low, 16 info) |
| water_without_bridge | 48 (2 primary, 5 secondary) | 0 |
| deck_too_short | 1 high (a track over an abandoned railway) | 1 low (0.7 m of a 2 m margin at the West High Street bridge) |
| Buildings in water / on a carriageway | 26 / 69 | 1 / 69 |
| Hospital, police, Ammu-Nation picks | 2, 3, 4 (four of them wrong) | 2 (clinic stand-ins, named so in the findings), 3, 2 |
| Shop doors | 22 | 20 (two Ammu-Nation stand-ins gone; the 24/7 under a canopy has a door again) |
| Oysters, stunt jumps | 2/7, 20/48 | 2/7, 20/48 (reasons below) |
| Safe-house garage pads | none | 9 (one per garage) |

Lock Haven (roads and water re-planned with `roadwater.py`, building overlaps with
`bover.py`, picks with the selection code; no full build): water_without_bridge 4 -> 0,
water rectangles and road graph identical, building overlaps unchanged (43 / 0); picks
change as listed in section 2; pads added.

## 1. Roads over water without a bridge

### What was wrong

The 48 "causeways" were not causeways. Every one of them was classified against the
water the game actually draws (`classify.py`: a water rectangle covers the point and the
ground there is below its level):

| Class | Bellefonte | Lock Haven |
|---|---|---|
| Crossing a waterway line only, no water lattice (a stream too narrow to draw, `MIN_LINE_WIDTH_M`) | 12 | 2 |
| Water lattice there, but the region is not drawn (dropped by the quad budget) | 35 | 0 |
| Region drawn, but no drawn water beside the road | 1 | 2 |
| Drawn water on both sides of the road (a real causeway) | **0** | **0** |

So the finding measured the 2 m water lattice and every waterway line, including
streams the water stage never draws. 21 of the Bellefonte ones sit at the end of a
mapped bridge: the water body is drawn wider than the bridge way. For Logan Branch and
Buffalo Run that is the untagged-river default width (`DEFAULT_LINE_WIDTH_M["river"]`
20 m, against mapped bridges of 12 to 16 m), for Spring Creek (a mapped area) the area
reaches 1.3 m past the end of the West High Street bridge.

The real fault is the reverse: **Bellefonte's creeks are hardly drawn at all.** Of 15
water regions only 5 got rectangles; Logan Branch, Buffalo Run and Spring Creek reaches
1 and 2 (27,000 and 44,000 m2, the stretch through downtown) were dropped whole by the
quad budget (`water.MAX_QUADS` 255: largest group first, a group that no longer fits is
skipped). Exactly one deck on the whole map crosses drawn water: the service bridge
`osm:way/849285170` at (-729, -2925), and its deck was 0.5 m **under** the water level.

Three more faults on the way:

- **Narrow rivers got one flat level for their whole fall.** `estimate_levels` used only
  "interior" grid nodes when there were at least 5. A river buffered to 20 m has almost
  none (8 for Logan Branch's 3.5 km, all in its wider parts), so it fell back to one flat
  level: Logan Branch 245.6 m over a valley from 254 m down to 228 m (Willowbank Street,
  primary, runs at 229.8 m beside it).
- **A trench through high ground.** Once such a river has proper reaches, the carve
  lowers every node inside the buffer to the bed, even where the ground stands 15 m
  above the level (a valley side or an embankment over a culvert): measured 15.5 m deep
  at (600, -2050) on Logan Branch reach 2.
- **The one high finding was an abandoned railway.** The "13.2 m too short" deck at
  (-2218.7, -765.6) is a farm track over `osm:way/1115818983`, tagged
  `railway=abandoned` (the Bellefonte Central's old bed, now the track itself). The
  separation planner raised the track 6.2 m for a line with no rails, invented two
  decks and listed two grade separations.

### The rules (general, from tags and geometry)

1. **Decks follow mapped water** (`generate/waterdecks.py`, after
   `ground_shallow_bridges`, before grade separation):
   - a mapped bridge whose mapped water area runs on past its end gets its deck
     lengthened into the approach to 2 m (`gradesep.DECK_MARGIN_M`) past the water;
   - a road crossing a mapped water area (water on both sides at the middle of the wet
     stretch) with no bridge tag gets a deck invented over the wet stretch plus the
     margin, when the stretch is longer than `CULVERT_MAX_M` (6 m, the same width under
     which a centreline stream is not drawn) and at most `MAX_DECK_M` (120 m);
   - a shorter stretch is a **culvert**: the road stays at grade and the water stage
     already leaves the water out under its carriageway;
   - a river buffered from its centreline is a guess of its width: there the mapped
     bridge decides (no lengthening, no invented deck) and the water stops at the road
     on both sides of the deck, as at a culvert; a road along the shore (water on one
     side) is left alone; a hand edit `deck="ground"` wins.
2. **The causeway finding uses the water drawn**: `water_without_bridge` is listed only
   where drawn water lies on both sides of an at-grade road over more than a culvert's
   length (`waterdecks.visible_water`, `causeway_stretches`).
3. **A low deck gets no water over it**: bridge decks now add their footprint and height
   to the water stage's "road" cells, so a deck less than `ROAD_DRY_M` (0.5 m) above the
   water is not covered (it was the one deck over drawn water on Bellefonte).
4. **Narrow rivers are levelled from every node inside them** when they have fewer than
   `MIN_RIVER_SAMPLES` (20) interior nodes.
5. **No trench through high ground**: inside a buffered centreline river, ground more
   than `BUFFERED_MAX_ABOVE_M` (3 m) above its level is not carved.
6. **A buffered river never covers a mapped building** (`build_water_bodies(...,
   dry_rings=)`, the mapped footprints of the buildings stage minus hand-deleted ones;
   mapped water areas keep their mapped shape). This is also task 3's water rule.
7. **Railways whose track is gone are nothing beneath a road**: `railway=abandoned`,
   `dismantled`, `razed` are left out of the "lines beneath" (`crossings.GONE_RAILWAYS`);
   `disused` keeps its track and stays.
8. The water stage note now names the largest pieces not drawn, with their area and the
   reason, so the missing creek shows in the findings.

### Numbers (measured with `roadwater.py`; build numbers below)

| | Bellefonte before | after | Lock Haven before | after |
|---|---|---|---|---|
| water_without_bridge | 48 (2 primary, 5 secondary) | **0** | 4 | **0** |
| deck_too_short | 1 (high, abandoned railway) | 1 (low: West High St deck 0.7 m short of its 2 m margin, a junction at its end) | 0 | 0 |
| deck_invented | 2 (over the abandoned railway) | 2 (decks lengthened over Spring Creek: West High St `osm:way/48842922#0`, `osm:way/11846534#0~g0`) | 0 | 0 |
| grade separations | 4 | 2 | 36 | 36 |
| decks over drawn water with under 0.5 m clearance | 1 (-0.5 m) | 0 (water left out under it) | 0 of 6 | 0 of 6 |
| water rectangles | 255 | 255 | 253 | 253 (identical) |
| drawn water area | 295,116 m2 | 295,240 m2 | | identical |

Lock Haven: the road graph and every water rectangle are identical; 61 terrain grid
nodes moved by up to 3.85 m, all inside water regions the game does not draw
(`osm:way/1393004888`, quad budget) or inside buffered centrelines where the old carve
cut below ground standing over 3 m above the level (4 nodes at
`osm:way/274203127#0` and the canal `osm:way/1123179183`).

### What remains, and why

- **Downtown Spring Creek, Logan Branch and Buffalo Run are not drawn** (quad budget).
  Nothing here changes that; the budget keeps the largest groups first and a winding
  20 m creek needs 25 to 200 axis-aligned quads per reach. Ways forward, for the owner to
  pick: keep groups by area per quad instead of area; or prefer water near roads and
  buildings (the town) over water in the fields; or use more of the stock 301 (the 255
  is our own margin against the 1021-corner and 701-entry limits). Not decided here.
- The narrow-river level fix gives Logan Branch real reaches, but they are still not
  drawn for the same reason.
- Dropped regions keep the bank lip and fringe fill raised around them (the restore
  only undoes the carve). Small (Lock Haven: up to 1.1 m on 57 nodes along a creek the
  game does not draw); left alone.
- A mapped deck lower than the water level is not raised: the water is left out under
  it instead. Raising decks over water would be a separation with water as the lower
  party; not done (one case on two towns).

## 2. Respawn and service picks

Done by a sub-agent; files under `data/services/` and `generate/poi_*`, `restarts.py`.

What was wrong: the matching was already by tag (no name matching); three things let
wrong places through.

- Selection filled every service's target with substitutes even when the town had real
  matches: the 1500 m spacing skipped a real police station (Overture
  `police_station`, 560 m from the Sheriff), so a government office substitute ("Fish
  and Boat Commission", quoted as data) took the slot; two Ammu-Nation substitutes went
  beside two real gun shops (a `shop=hardware` building supplier and an Overture
  `sporting_goods_store`).
- Overture's basic `overture:category=hospital` counted as a real hospital (it also
  covers health-system offices: "Children's Advocacy Center of Centre County, Mount
  Nittany Health"). Bellefonte has no hospital.
- Multi-value names (`a;b`) were shown raw.

Rules now (data in `data/services/stock-services.txt`):

- `fill=real` (hospital, police, ammu_nation): substitutes only when the map has no
  real candidate for that service.
- Hospital: `amenity=hospital emergency=yes` first (1.00), `amenity=hospital
  emergency!=no` 0.98; `overture:category=hospital` is a substitute (0.25), below
  clinics and doctors. Police: `amenity=police` and Overture `police_station` real;
  offices, town halls, fire stations stand in only where there is none. Ammu-Nation:
  hardware and DIY tags removed; `shop=weapons` / guns style tags only.
- Multi-value tags match each part; names show their first value, trimmed.
- Old scans need no rescan: every candidate is re-read through the current table at
  build time (the app's "other candidates" marker layer still shows the old labels until
  a rescan).
- Fallback with no hospital or police station: clinics and doctors by tag; with no
  usable pick at all, `restarts.plan_restarts` places the point by rule at the street
  door of the nearest building of at least 100 m2 within 1500 m of the map centre
  (`how="central"`), and the findings get a stage note.

| Service | Bellefonte before | after |
|---|---|---|
| Hospital | the advocacy centre (overture hospital, counted real); the home-health agency (raw "a;b" name) | the home-health agency (healthcare=clinic, substitute, name split); "Mount Nittany Health" (amenity=clinic, substitute) |
| Police | Sheriff's Department; Spring Township PD; Fish and Boat Commission | Sheriff's Department; Spring Township PD; "Bellefonte Municipal Building" (Overture police_station) |
| Ammu-Nation | two gun shops; a building supplier; a sporting-goods dealer | the two gun shops |

Lock Haven (measured, not built): hospital 3 -> 2 ("UPMC Lock Haven", now by
`emergency=yes`, and an emergency department; the fire-station stand-in goes), police
3 -> 2 (two town-hall stand-ins go, "Lock Haven City Hall" as Overture police_station
comes in), **Ammu-Nation 3 -> 1** (two hardware-store stand-ins go). Fewer GTA services
in the test town: an owner decision (see the end).

## 3. Buildings in water and on a carriageway

Measured on the cleaned building set against the road graph and water bodies
(`bover.py`; the report's 69 also counts generated business lots).

- **In water, 26 -> 1.** 25 were mapped buildings standing on the 20 m default buffer of
  an untagged river line (Logan Branch, Buffalo Run, a Logan Branch arm), one of
  1864 m2 (a mill over the culverted creek). The buffer is a guess and the building is
  data: rule 6 of task 1 (a buffered river never covers a mapped building). The one left
  stands on a mapped canal area (`osm:way/1098139036`, 200 m2), which is kept as mapped.
  Lock Haven: 0 -> 0.
- **On a carriageway, 66 (probe) / 69 (report): left as findings, no new rule.** By
  kind: 41 mapped service ways through or under a mapped building (drive-throughs,
  canopies, alleys), 2 service dead ends that end inside the building (a garage), 9
  other mapped overlaps on streets, 14 where only our widening to the game's 8.2 m
  lanes reaches into the wall (at most 0.3 m past the mapped width). Machine footprints
  on roads are already dropped by `clean_machine_footprints` (part of the 508). Lock
  Haven: 43 (40 service, 2 widened, 1 mapped). The overlaps are in the map data, small,
  and listed low for service roads; trimming roads or nudging mapped buildings would
  hide real mapping faults, so they stay findings.
- 508 dropped: unchanged (217 not wholly inside the box, the rest machine detections
  below 12 m2, duplicates and machine footprints on roads or water).

## 4. Points just outside the core box

Done by a sub-agent. One set of helpers in `model/coords.py`: `tile_index_or_none`,
`core_mask` (array form of `in_core_box`), `clamp_to_core`. Per site:

| Site | Rule |
|---|---|
| `kit_fences.py` fence segment | skipped when its middle is past the edge (texture run still advances) |
| `kit.py` `_built_tiles` | a building centred outside is not counted |
| `kit.py` option loop | option rejected "outside the core box", next option tried |
| `kit.py` chain-link pieces | skipped and counted |
| `props.py` `_accept` | candidate skipped and counted "<rule>:outside the core box" |
| `stands.py` | chosen trees filtered with `core_mask` |
| `thicket.py` | `ok = free(x, y) & core_mask(x, y)` |
| `pathnodes.py` (both) | clamped, not skipped (a node must exist for its links): nodes and edge points up to 5 m past the edge snap onto it with a report note; farther still raises |

Tests feed a point 1 m outside the box at every site (`test_coords`, `test_kit` x4,
`test_props_rules`, `test_forest_stands`, `test_edge_thicket`,
`test_pathnodes_compile`). Inside the box nothing changes (pre-filters only).

## 5. Collectibles and doors

From the before build log and findings (reasons as the build gave them):

- **Oysters 2 of 7**: all 5 "no built water at least 1 m deep here": they were picked
  in water that is not drawn (task 1, quad budget). The hidden boat (1 of 2) and the
  under-bridge spray tags (4) fail the same way or for "no built wall within 6 m".
- **Stunt jumps 20 of 48**: 18 "the crest is only in the elevation data (roofs or
  trees), not on the built road", 5 "no room for the ramp off the carriageway", 1
  building in the flight path, 1 flight leaves the solid core, 1 lands on ground too
  steep. The candidates are chosen by the app's scan from the raw elevation
  (`model/pickup_candidates.json`) and checked against the built map at build time; the
  cheap fix is in the scan (rank crests on the graded road profile), which is in the
  api lane: described, not changed.
- **4 Cluckin' Bell and 1 gym without a door**: "0.5 m (1.4, 1.6 m) in front of the
  door, too little room": the generated or mapped front faces a neighbour or the
  carriageway within 2 m. Three of the four Cluckin' Bell picks also found no stock
  building that fits the lot. The door rule is right to refuse (a door marker against a
  wall cannot be used); a better front choice (another wall of the lot) is the fix,
  not done.

Build 2 has the same counts (oysters 2/7, jumps 20/48, 41 pickups not written: one more
spray tag than spike 43, 64/69): the water that would hold the oysters is still not
drawn.

## 6. Safe-house garage pads

Done by a sub-agent (`generate/garagepads.py`, `build/glue/garagepads.py`). The house
plan is made after the terrain tiles are written, so each pad is its own small model,
as the road-sign plates are: a 0.5 m grid inside the exact footprint of the stock
garage box (5.0 x 6.5 m, corners within 1 cm), draped 5 cm over the terrain, textured
with the stock car-park tarmac look (`tarmac_service`, from the user's install at build
time, `models/saegpad.txd`) with a 15 cm off-white line round its edge. Collision is
bounds only (cars stand on the ground). Files: `garagepads.ide`, `.ipl`, `.col`; model
names `saegp_<garage name>` (stable). The garage itself (type, box, `grge` line) is
unchanged (tested). No kerbs, walls or roof. Where a sidewalk overlaps the street end of
the pad, the sidewalk draws over it. Preflight against the real install wrote the TXD,
one DFF, IDE, COL and IPL (`local/spikes/d46/padpre/`). Lock Haven gets pads too, and
its road-sign model ids shift up by the number of pads (the sign id pool skips them).

### Mapped garages (owner's decision: prefer mapped garages; the pad is the fallback)

**Done: the selection rule and the facts.** `generate/house_garages.py`:

- A candidate is a mapped footprint (not machine-derived) tagged `building=garage`,
  `garages` or `carport` (or with the data's class `garage`; a class inferred by rule,
  such as the size-based outbuildings, does not count), whose centre is within 35 m
  (`REACH_M`) of the house's and not nearer to another dwelling's centre.
- Its inside (the smallest enclosing rectangle less 0.2 m walls) must take the stock box
  5.0 x 6.5 m with the open side on a side at least 5.0 m long; the open side is the side
  facing a vehicle road within 40 m (`ACCESS_M`) whose straight way to the road crosses
  no other building. A row (`building=garages`) gives one bay, at the end nearest the
  house. The box (four ground corners, open side first) lies inside the walls.
- Every safe house now carries `garage_support` in `safehouses.json` (written by the
  build): `supported`, `footprint` (stable feature id), `reason` when not ("no mapped
  garage nearby", "footprint too small (a x b m inside, the box needs 5.0 x 6.5 m)", "no
  car access to its open side", "the mapped garage is nearer another house"), `box`,
  `inside_m`; and `garage_chosen`. The build log's safe-house line counts them.
- The user's choice: `settings.safe_houses.garage_choice = {"<pick id or house id>":
  false}` switches one house's garage off (and `true` back on), keyed by the stable ids,
  so it survives rebuilds; choosing a house itself already goes through the pick
  overrides (by stable pick id).
- Tests: `test_house_garages.py` (box inside the walls facing the street, too small,
  the neighbour's garage, no road, an inferred outbuilding is not mapped),
  `test_safe_houses.py` (the fact in the JSON, garage off by pick id and by house id,
  the setting read).

**Numbers (measured offline with `local/spikes/d46/garages.py` on the built safe houses;
buildings untyped there, so "nearer another house" sees only mapped dwellings):
Bellefonte 0 of 11 houses, Lock Haven 0 of 12, all "no mapped garage nearby".** Mapped
garage footprints are rare in both towns: 10 on Bellefonte, 21 on Lock Haven (OSM
`building=garage`; Overture's other footprints are `building=yes`). The 1288 (Bellefonte)
"garages" of the build log are classes inferred by size and position (outbuildings).
Taking those as a second tier would give many houses a garage; that is the owner's call
(they are guesses, though usually right for a detached shed behind a house).

**Not done (needs the buildings stage, other agents were in those files):**

1. The selection must run before the buildings stage (it only needs the picks, the
   footprints and the roads), and the chosen footprints be built as an open garage:
   walls on three sides and a roof (solid and walkable), no wall on the open side, floor
   at ground level, the stock box inside; the house plan then uses that box instead of
   the pad box (`HouseGarage` from `GarageSupport.box`, z from the floor).
2. "Prefer houses that have one" when seeding safe houses by rule belongs to the app's
   scan (`api/` lane): score a house pick up when its building has a supported garage.
3. **The door, by data alone (read from the user's files, not tried):** stock garage
   doors are ordinary objects whose IDE flags carry the garage-door bit (2048), e.g.
   `DYN_GARAGE_DOOR` (id 1508, flags 2176) in `data/maps/generic/dynamic2.ide`, which our
   builds keep (generic IDEs are not stock-exterior files, so its model stays in the slim
   base archive); safe-house doors such as `savehousegdoor_SFS` (10671, 2048) and
   `cjgaragedoor` (17951, 2048) are in exterior IDEs we drop. The game ties a door to a
   garage by finding a garage-door object at the garage's front (`CGarage` door search,
   gta-reversed as documentation), so placing one stock door object (an IPL `inst`) in
   the open side should make it open on approach and close behind the car; its size
   (DYN_GARAGE_DOOR's opening) must match the 5 m bay, to be measured from its DFF. Not
   placed in this pass: spike 37 proved the doorless box, and a door adds a test of its
   own.
4. The driveway from the open side to the road: the forecourt/driveway rule
   (`forecourtglue`) and the spike 47 rail and kerb gaps take a garage front as one more
   drive-in site.

**What the app screen needs to show** (no UI built, app/ is frozen): per safe-house
candidate its name, size and price, and a garage line from `garage_support`: "Garage:
mapped garage <footprint> (fits)" with an on/off switch (`garage_choice`), or "No
garage: <reason>"; a map marker at the box; and, while mapped garages are not built yet,
that the garage is the marked pad beside the door.

## 7. Two additions from spike 47

- **A shop under a roof on posts gets a door on its site.** Spike 47 took the door off a
  pick whose building is a roof on posts (a fuel canopy). `restarts.DoorFinder` (shared
  by shop doors and respawn points) now gives such a pick the door of the nearest walled
  building with a street front whose centre is within `ROOF_SITE_M` (40 m) of the
  roof's; with none, the pick is left out and the findings get a "shops" stage note.
  Bellefonte build 2: `twenty_four_seven/osm:node/13000302540` (under canopy
  `gers:41e2ca27...`) has its door on `gers:c9269561...`. Lock Haven's 24/7 under the
  truck-stop canopy near (844, -657) takes the same rule (not built here). Test:
  `test_restarts.py::test_a_pick_under_a_roof_on_posts_takes_the_door_of_its_walled_neighbour`.
- **Stop during a build.** `saearth.heartbeat.beat()` is called once per unit in the long
  loops (buildings: one per building in `build_building_meshes`; streetscape: steps
  edges, paved building rings, sidewalk chains, walk edges, door walks; models: one per
  radar tile). While a build runs, `pipeline.run` hooks it to `Progress.pulse`, which
  repeats the last progress report and so runs the stop check, at most once a second.
  Nothing built depends on it (only when the check runs). Test:
  `test_build.py::test_a_heartbeat_runs_the_stop_check_inside_a_stage`. Not measured with
  a real Stop press; loops not covered: facade texture composition, name-sign planning
  and the stock stand-in writer (other agents' files were in flight).

## The builds

Command (both): `SAEARTH_LIBRARY=local/spikes/d46/library python tools/dev.py engine
build bellefonte-pa` (the app's build path, app defaults from the recipe), into the
private library copy: `local/spikes/d46/library/maps/bellefonte-pa/build/` (report
files) and its `build/out/`. Build 1: 14:45 to 15:00 (15 min); its reports are kept in
`local/spikes/d46/build1/`. Build 2 (after the spike 47 merge, the roof-door rule and the
heartbeat): 15:46 to 16:03 (17 min); same findings as build 1. Nothing was installed or
run in game.

## In-game checks wanted (Bellefonte, game coordinates)

1. West High Street over Spring Creek (-294, -27): the deck now reaches over the 1.3 m
   approach piece; the creek here is **not drawn** (quad budget), so check only that the
   deck and its ends ride well.
2. Willowbank Street / South Water Street (-404, -439): road at grade, no water drawn,
   no step.
3. The low service bridge (-729, -2925): no water over the deck, water on either side.
4. A buffered creek beside mapped buildings, Logan Branch near (600, -2050): no trench,
   no water under the buildings.
5. The starter safe house's garage pad, about (325, -83): the painted rectangle sits on
   the ground at the garage box; park fully inside the line, walk away until the garage
   closes, come back: the car must still be there. Then park half out and confirm the
   stock game removes it (the reason for the pad).
6. Respawn points: hospital (-282, 12) and (1440, 346); police (137, 87), (2597, -2298),
   (-393, 299): get wasted and busted near each.
7. The 24/7 whose canopy pick moved its door to the walled shop beside it (pick
   `twenty_four_seven/osm:node/13000302540`): the door marker works.

## For the owner

- `GENERATOR_VERSION`: every map's output changes from several lanes today; not bumped
  here (other agents are mid-flight).
- Lock Haven loses two Ammu-Nation stand-ins (hardware stores), one hospital and one
  police stand-in. Keep the stand-ins for gameplay ("GTA first") or keep the stricter
  tags?
- The quad budget choice above (which water a town gets).

## Follow-up A: the water budget (offline, `roadwater.py` and `visarea.py`)

**Rule** (`water._choose_groups`, used by `cover_water`):
- **Full stock limits.** The budget is now the game's: 301 quads (`MAX_QUADS`), 1021
  distinct corners (`MAX_CORNERS`) and 701 block entries. Corners are shared between
  quads with the same x, y and z (`CWaterLevel::AddWaterLevelVertex`, gta-reversed read
  as documentation), so the old 255 = 1021 / 4 margin was not needed.
- **Score.** Each level group scores its water area, raised by up to `TOWN_BONUS`
  (3 times) in proportion to the road surface within 60 m of it (streets and bridges
  beside the water, a proxy for town).
- **Choice.** Distinct corners are the limit that binds, and groups at different levels
  share none. So the kept set is the most total score that fits the corner budget
  (exact, a knapsack by dynamic programming). It is then checked against quads and block
  entries, dropping the least score per corner until those fit. Deterministic; ties by
  level.

A version that ranked by score alone (with a bonus per road cell) dropped four Lock
Haven pieces for small town canals. Ranking by score per corner did the same. Both
were rejected.

**Bellefonte:**
- Quads 255 -> 292; water visible in game (rectangle over ground below its level,
  2 m samples) 72,364 -> 81,352 m2.
- Gained:
  - downtown Spring Creek reach 2 (`osm:relation/7136036#2`): 114,088 m2 of
    rectangles, 20,160 m2 visible;
  - Logan Branch arm `osm:way/749105492#0` (2,644 m2 visible);
  - the reservoir `osm:way/862882580` (1,400 m2);
  - the canal `osm:way/1098139036` (476 m2).
- Lost: `osm:relation/21676317#1`, a river reach (15,692 m2 visible).
- Still dropped:
  - Spring Creek reach 1 (26,888 m2): needs 196 quads for its winding channel;
  - Logan Branch and Buffalo Run reaches;
  - `21676317#0` (162 quads).

**Lock Haven:**
- Quads 253 -> 284; visible 1,511,984 -> 1,513,668 m2.
- Every piece drawn before is drawn the same; one added: the canal
  `osm:way/274464893#1` (1,684 m2).
- Terrain moved at 22 grid nodes by up to 2.4 m: banks of the pieces whose drop or keep
  changed.

**Not done: simplifying the quads of large far bodies.** Spring Creek reach 1 would need
a coarser cover; a strip that winds through 12.5 m cells takes about one quad per
bend. Left as is.

**Decks and culverts with the creek drawn: still no deck clears drawn water on
Bellefonte (0, before 1).**
- The West High Street, Water Street and High Street bridges stand over reach 2 of
  Spring Creek.
- That reach has one flat level (225.0 m) over 2.2 km of the creek's fall.
- The 12.5 m terrain grid has almost no node inside the 15 m channel there, so the
  ground under the bridges reads 226.6 to 227 m, above that level.
- The water is drawn (rectangles), but it shows only where the ground dips below 225 m,
  downstream of the bridges.
- A creek narrower than two grid cells needs its bed carved along its centreline, not
  only at the grid nodes inside its outline. That belongs to the carve (`carve_water`),
  not the budget, and is not done.

Oysters were picked in the dropped reaches and the hidden ones need water at least 1 m
deep. They should recover only where the new water is drawn and deep. Not measured:
pickups are placed in a full build; the owner's rebuild will show it in the pickups
line.

## Follow-up B: pale panels floating at the Lock Haven edge

**Identified** from `local/spikes/d41c/data/maps/saearth/edge.ipl`: the two panels near
(2669, -3000) are `bar_barriergate1` (stock generic barriers IDE, a chain-link gate on
posts) at (2646.7, -2995.8) and (2687.1, -2992.4). They are the map edge's "gate in the
fence" for the footway `osm:way/1056522248` where it leaves the core.

Two faults:
- **No fence.** That stretch is woods with the edge thicket (spike 41), so there is no
  fence and the gate stands alone.
- **Floating.** Every edge block stood on the highest ground under its footprint, so a
  gate across a slope floated over the downhill side. The pale speckled look is the
  gate's chain-link texture seen without the fence around it.

**Rules** (`mapedge.plan_edge` and `place_blocks`):
- A path's gate is placed only where at least one side of its gap has a drawn fence
  (`edge_wood` or `edge_wall`). Beside a thicket, a cliff or water it is left out; the
  invisible wall stays.
- Every edge block stands on the lowest ground under its footprint: it sinks into the
  uphill side instead of floating.

On d41c 7 of Lock Haven's 8 path gates go, including both in the picture: (2477, -2994),
(2645, -2997), (2688, -2994), (2992, -1186), (2992, -2780), (2992, -2018),
(2992, -1523).

Tests: `test_mapedge.py::test_a_path_gate_needs_a_fence_beside_it` and
`test_a_block_across_a_slope_sinks_instead_of_floating`.

In game, untested: after the rebuild, the barest wooded edge at (2669, -3000) shows no
panel.

## Follow-up C: narrow creeks show under their bridges (offline)

**What was wrong.**
- Downtown Spring Creek is 11 to 19 m wide.
- The 12.5 m terrain grid has almost no node inside it, so the carve could not lower the
  terrain below the water: the water was drawn but hidden.
- Its reach profile had no samples through town (bins need three grid nodes), so a
  2.2 km reach stood flat at its lowest level.
- Each reach is its own water plane, so one-metre steps along a narrow creek used up the
  1021-corner budget.

**Rules** (`water.py`):
1. **Channel cut.** A river or canal narrower than `CHANNEL_WIDTH_M` (20 m mean width,
   twice the area over the outline) gets the four nodes of every terrain cell its water
   passes through cut to `CHANNEL_DEPTH_M` (0.8 m) under its level.
   - Those nodes count as that reach's water, so a dropped reach restores them.
   - Roads that are not bridges keep their ground.
   - A buffered river still cuts no trench through high ground.
2. **Profile samples.** A narrow river's profile bins with too few grid nodes are
   sampled on its own lattice cells, so the reach profile follows the fall through town.
3. **Reach steps.** A narrow river starts a new reach after `NARROW_STEP_M` (2.5 m) of
   fall instead of 1 m (fewer planes, the cut channel carries the step).
4. **Shared planes.** Water levels within 1 cm are one plane (`LEVEL_SNAP_M`), so
   adjacent pieces of one river share corners.
5. **Decks over buffered water.** Mapped decks are now lengthened over buffered rivers
   too, once that water is drawn. No deck is still invented over buffered water.
   Lengthened pieces are low findings, invented decks medium.

**Numbers** (water the game shows: a rectangle over ground below its level, 2 m samples):

| | Bellefonte | Lock Haven |
|---|---|---|
| Spike 43 / committed a39b988 | 72,364 / 81,352 m2 | 1,511,984 / 1,513,668 m2 |
| Now | **149,540 m2** | **1,520,368 m2** |
| Quads | 288 | 277 |

**Lock Haven, per piece** (against a39b988):

| Piece | Change (m2) |
|---|---|
| `osm:way/1393004888` | +7,336 (now drawn) |
| `osm:way/1123179183` | +2,440 |
| `osm:way/882559472` | +724 |
| `osm:way/1311136947` | +308 |
| `osm:way/274464893` | -1,968 |
| `osm:way/274203127` | -804 |
| Susquehanna `osm:relation/17264773` | -816 (its edge, the 1 cm level snap) |
| Lake `osm:way/274311303` | -516 |

The road graph and all decks are unchanged on Lock Haven, and its 6 decks over water keep
their clearance.

**Bellefonte bridges:**
- The High Street bridge (`osm:way/301348233`) now stands over drawn water with 1.02 m of
  clearance.
- 23 approach pieces are lengthened over Logan Branch, Buffalo Run and Spring Creek.
- One causeway finding is real: the farm track `osm:way/1366034949#0` over Buffalo Run
  at (-2206, -770).

**Still dropped:**
- Spring Creek's reaches 1, 2 and 4 to 6, including the West High Street reach (level
  225.3 m), by the corner budget.
- Parts of Logan Branch and Buffalo Run.

Simplifying the cover of large distant bodies was not done: on Bellefonte the binding
pieces are the winding creeks themselves (Spring Creek reach 2 alone needs 115 quads and
407 corners), not a large far lake. Tests: `test_water_carve.py`
(`test_a_narrow_creek_between_grid_nodes_gets_its_channel_cut`), and the deck tests
updated.

## Follow-up D: safe-house garages, by preference

**Preference per house** (`house_garages.find_garage`, used by `safe_houses`):
1. **A tagged garage:** `building=garage|garages|carport` or the data's class `garage`.
2. **A small outbuilding beside the house:** class inferred by rule (`garage` or
   `shed`), floor 36 to 90 m2 (`OUTBUILDING_M2`: the stock box needs 5.4 x 6.9 m inside
   its walls; larger ones are barns or workshops), attached or not.
3. **A marked pad** (the spike 46 pad beside the door).
4. **None.**

For tiers 1 and 2 the building's centre must be within 35 m of the house's, not nearer
another dwelling's centre, with an open side facing a road within 40 m with no building
in between, and the box must fit inside 0.2 m walls.

**Building them.**
- The choice is made before the buildings are built (`houses.preselect_garages`).
- The chosen footprint is left out of the extruded buildings and built as a drive-in
  garage (`garagepads.shell_mesh`):
  - walls on the three closed sides of its enclosing rectangle, from 0.3 m under the
    lowest ground to 3.6 m over the highest;
  - a roof slab, solid and walkable on top;
  - no wall on the open side, floor on the ground;
  - its own collision (walls and roof); stock concrete wall look.
- The stock hide-out box sits inside the walls, so "fully inside the building" is "fully
  inside the box".
- **Door:** a stock `DYN_GARAGE_DOOR` (id 1508) stands in the middle of the open side,
  facing out, by data only. Switch: `BuildOptions.garage_doors` (default on, a map
  setting). The game ties a garage-door object near a garage's front to it; I read this
  from the data, it is not tested, and the door model's width against the 5 m bay is not
  measured.
- **Not done:** the driveway from the open side to the road (the forecourt rule) and
  the spike 47 kerb and rail gaps for it.

**Facts and choices.**
- Each house's `garage_support` in `safehouses.json` now has `kind` (`tagged`,
  `outbuilding`, `pad`, `none`).
- Pad garages are a low finding `garage_open_pad` ("A car not fully inside the marked
  space is removed when you walk away"), and the user can switch them off per house
  (`safe_houses.garage_choice`). The api lane may want a title for this kind in
  `api/findings.py` `KIND_TITLES`.

**Numbers** (offline; buildings typed as in the build, the safe-house picks as they are):

| | Tagged | Outbuilding | Pad | None |
|---|---|---|---|---|
| Bellefonte (12 picks) | 0 | 0 | 9 | the rest |
| Lock Haven (12 picks) | 0 | 0 | 6 | the rest |

- Bellefonte reasons: 8 have no garage or outbuilding within 35 m, 3 have one nearer
  another house, 1 has no house building.
- Lock Haven: 11 none nearby.
- The pad counts are from the last builds (Bellefonte build 2, Lock Haven d41c).

The picks come from the app's scan, and the scan does not prefer houses with a garage.
"Prefer houses with a real garage when seeding" belongs in the scan (`api/` lane):
score a safe-house candidate up when `find_garage` supports it. Not done here.

Tests:
- `test_house_garages.py`: outbuilding second; the walls are the footprint with the open
  side on the street; a tagged garage wins; too big is not used.
- `test_garage_pads.py`: three walls, a roof and an open front; the door spot; the writer
  with and without doors.
- `test_safe_houses.py`: a built garage is used and the box is inside it, the other
  house gets a pad, the open-pad finding.

**In game, to check:**
- Drive into a drive-in garage, walk away, come back: the car is kept.
- Save and load.
- Stand on the roof: it is solid.
- The door opens on approach and closes behind the car; if it misbehaves, set
  `garage_doors` off.

## Follow-up E: a plugin option to keep a car that sticks out (described, not built)

**Where the game decides** (gta-reversed, read as documentation;
`source/game_sa/Garage.cpp`):
- `CGarage::StoreAndRemoveCarsForThisHideOut` (0x449900) runs from `CGarage::Update`
  (0x44AA50) once a hide-out's door has closed and the player is away.
- For every vehicle whose position is inside the garage and which is not a mission
  vehicle, it stores the car only when `!EntityHasASphereWayOutsideGarage(vehicle, 1.0f)`
  (0x449050). It then removes and deletes every such vehicle, stored or not.
- So a car whose centre is inside but which sticks out is deleted and not stored.

**The change.**
- Replace 0x449900 in the runtime plugin (plugin-sdk, a full function replacement of
  about 25 lines) with a copy that skips `CWorld::Remove` / `delete` for a vehicle that
  failed the sphere test.
- That car then stays in the world as an ordinary parked car.
- A per-map setting in `saearth-map.ini` would switch it.

**Risks:**
- The kept car is not stored: the game's streaming may still remove it once the player
  is far away, and a save does not keep it.
- The garage door closes on it. Stock doors clip through; a door object from data may
  push the car.
- Other hide-out code paths remove cars too and are not covered by this change:
  `RemoveCarsBlockingDoorNotInside` (0x449690), and `TidyUpGarage` /
  `TidyUpGarageClose` (0x449C50 / 0x449D10).
- It changes stock behaviour for every hide-out on the map.

**The alternative:** store the car even when it sticks out (drop the sphere test). It
comes back where it stood, and is restored partly outside the box.
