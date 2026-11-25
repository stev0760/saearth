# Project status

Last updated: 2026-11-25. This is the page to read first. It says what works, what
does not, and where the details are. `docs/HANDOFF.md` is the original plan; where the
two differ, this page and the linked write-ups reflect what was actually found.

## Where things stand

The project is in a viability study. The test case is Lock Haven, PA. The goal of the
study is a finished recreation of that town that proves the tool works, then other
places. Nothing has been announced or released.

Lock Haven currently runs in the stock San Andreas 1.0 US executable, with no limit
adjuster and no Sanny Builder, as:

- real terrain for the 6 x 6 km core from Copernicus elevation data, with collision;
- a scenic ring of real terrain out to 20 km;
- no stock map: the stock exterior is removed and a story-free script written by the
  engine boots the game;
- roads from map data, graded into the terrain and laid on it level across their
  smoothed profile, with grass verges down to the ground (`spikes/19`), drawn at
  least as wide as the game's lanes, with bridge decks;
- traffic and pedestrians following generated path files;
- the Susquehanna and other water at measured levels, with carved beds;
- 5558 buildings from Overture (OpenStreetMap plus Microsoft footprints, `spikes/15`)
  as extruded footprints, textured from the user's own install (`--facades`, default
  on, `spikes/18`): clapboard and brick houses with shingled, slate or metal roofs,
  porches, stoops and chimneys; brick main-street blocks with shopfronts and parapets;
  metal and concrete industry with loading docks; churches with steeples. Untyped
  footprints take a class from the land use around them through a regional preset
  (`data/presets/ne-us-small-town.txt`); two small churches are a stock country
  church (`--standins`);
- about 7000 stock trees, street lamps, traffic lights and other street furniture;
  traffic stops at the lights on red.
- ground surface types on the terrain collision, so the game scatters grass
  (`--surfaces`, needs the runtime plugin), and tree crowns in the long-range
  stand-ins (`--tree-lods`);
- zones and place names from map data (`--zones`): 340 nested boxes, 44 names on
  screen, "Lock Haven" as the whole-map name, no stock zone name anywhere in the core;
- parked vehicles (`--parked`): 450 generators made by the script at every new game
  (cars in car parks, Dodos on the apron, fire engines, police cars, ambulances, a
  helicopter on the hospital pad, a dinghy at the slipway);
- the airfield as flat paved ground (runway, taxiways, apron; grass runway graded
  only), drivable;
- ground and road textures taken from the user's own install at build time: ground
  by surface class with tinted vertex colours, roads with US markings composed on
  stock tarmac, car parks draped as asphalt, distant stand-ins coloured to match
  (`spikes/16`);
- the HUD radar and the pause map drawn from our own layers (`spikes/16`);
- the freight railway through town (`--rail`, `spikes/17`): random trains run on our
  own track file (there-and-back past the map edges), the track bed graded into the
  ground and drawn with stock rail textures (main line, branch, second track, yard and
  sidings), level crossings with the stock barriers that lower for a train, approach
  path nodes so traffic waits, the railway on the radar; freight-only trains and a
  speed cap as per-map plugin settings (`saearth-map.ini`).

All of it was built and checked through an unattended, muted test harness that starts
the game, takes pictures and reports crashes.

## What exists in the repo

| Area | State |
|---|---|
| Engine core (`saearth`): recipe, library, stable IDs, override log, coordinates | Done, tested |
| Front doors: CLI, JSON-RPC, MCP (library and findings tools) | Done, tested |
| "Needs a look" list: findings with stable ids, review and fixes through the override log | Engine stage and functions done, tested; written by the spike build (`spikes/14`) |
| Desktop app shell with Library screen | Runs; a stand-in for the designed UI |
| Writers: DFF (several materials per model), COL, IMG, TXD (also copies stored textures), IDE, IPL, gta.dat, water.dat, minimal main.scm, path files, PNG | Done, tested; several proven in game |
| Readers: DFF, COL, IMG, TXD (stored form and decoded) | Done, tested on synthetic data |
| Looks: ground looks, road looks and markings, paved areas, radar picture | Done, tested; seen in game (`spikes/16`) |
| Buildings: regional preset, typing by land use, facades and roofs composed from stock pieces, shape extras, stock stand-ins | Done, tested; seen in game (`spikes/18`) |
| Fetch stages: elevation (Copernicus), roads, water, buildings (OpenStreetMap; Overture) | Done; the OpenStreetMap ones are for development only; Overture buildings read by box from the release files (`spikes/15`) |
| Generate stages: height grid, roads and grading, path nodes, water, buildings, props | Done, tested, proven in game |
| Stock model catalogue | Built and tested; trees and street furniture are placed from it |
| Runtime plugin: crash logging, unattended test mode, pool and frame-rate logging | Works on the dev machine |
| Railway: track files, bed grading and drawing, level crossings, station fetch, map settings | Engine stage and writers done, tested; seen in game (`spikes/17`); wired into the spike build |
| Map assembly | **Still in spike scripts** (`tools/spikes/`), not in the engine's build stage |

## Not built yet

- Moving map assembly out of `tools/spikes/realterrain.py` into the engine, with the
  override log replayed, preflight checks and proper errors.
- A second regional building preset (only `ne-us-small-town` exists); stock
  stand-ins beyond barns, small churches and fuel canopies; interiors behind doors.
- Timecyc presets. Zone names cannot be edited yet: they are to be
  hand-editable in the wizard later, keyed on the stable district ID
  (`zone:osm:relation/...`); historic or nostalgic naming is a wizard job too.
- Population: stock GTA population behaviour is kept by default (stock population
  types per zone, stock popcycle, including the night-time street life); a calmer
  population would only ever be an optional setting.
- Shops and interiors (spike 3 has not been run), missions, gang territory.
- Editor, previews, suitability report.
- The switch from Overpass to Overture and our own tag files (decision 0008); buildings
  are done (`spikes/15`), roads, water and land use are not.
- Linux has not been tried at all. CI has never run (nothing is pushed).

## Findings that changed the plan

Details and evidence are in the linked documents.

- **Scenery outside the world box renders without a limit adjuster** when an object's
  bounds touch the box. Practical reach is about 20 km. (`spikes/01-scenic-ring.md`)
- **A mod's gta.dat and water.dat replace the stock files** under ModLoader; they are
  not merged. (`spikes/01`, `spikes/05-water.md`)
- **The stock game's store of object definitions is already full.** A map needs a slim
  replacement gta3.img without the stock exterior, built locally from the user's own
  archive. (`spikes/02-empty-world.md`, `spikes/03-real-terrain.md`)
- **Long-range objects must not carry collision**, ordinary tiles keep a draw distance
  of 299, and every placed object needs a collision entry. (`spikes/03`)
- **Path files can be generated from a road graph**; nobody appears to have done this
  before. The third-party library reads one field of these files from the wrong
  place, so the engine uses its own codec. (`spikes/04-generated-paths.md`,
  `research/path-nodes-format.md`)
- **Stock buildings are mostly one-off pieces.** Generated buildings are the main
  route for houses and downtown; stock models suit props, outbuildings and industry.
  (`research/stock-catalog-survey.md`)
- **pydelatin now ships Windows wheels**, so the fallback the handoff asked about is
  not needed. (`decisions/0003`)

## Known problems

- A long-range stand-in on the north-west corner tile crashes the game; cause unknown.
  The build leaves that one out. (`spikes/03`)
- Fixed cameras above about 600 m photograph only sky. Unexplained.
- Thin bright slivers show at some tile seams.
- Two main roads (High Street, Hogan Boulevard) cross water as causeways because the
  map data lacks a bridge tag; 45 buildings overlap a carriageway (43 at mapped
  widths). Both are now on the "needs a look" list (`findings.json`, 189 entries for
  Lock Haven, `saearth findings list` and the MCP tools), each with fixes that are
  override-log edits; nothing is fixed automatically. (`spikes/14`)
- Widening roads to the game's lanes makes close carriageways overlap (unconnected
  pairs 195 to 533, crossings included); split one-way pairs a few metres apart need
  a rule. (`spikes/10`)
- Traffic lights: a light now tries the other kerb, further back and the far side
  before giving up, and an approach without a light is left unlit in the path files
  too: 61 lights for 61 lit approaches (4 approaches unlit). The shot list is split
  into groups (`--shots`) and the harness timeout follows from it. (`spikes/12`)
- The game has no stop-sign model. (`spikes/07-props.md`)
- Ground surfaces scatter grass, but no procedural trees appear in woods; long-range
  tree crowns are stylised pyramids and end with the tile stand-ins at 1500 m.
  (`spikes/09-surfaces-and-tree-lods.md`)
- Cars queue at red lights about 15 m back from the junction centre: the stop node
  sits 16 m out (stock-like) and the game stops cars in the 12 m before the link's
  midpoint. A shorter stop link is untried. (`spikes/08-traffic-lights.md`)
- Fifteen small water pieces were dropped to stay inside the stock water limit.
- Coverage of buildings in OpenStreetMap is thin for Lock Haven, and no building has a
  mapped height. Overture adds 4271 Microsoft footprints (the owner's missing
  neighbourhoods south of North Fairview Street and towards Flemington); Overture has
  no mapped heights either, and Microsoft's are low, so they only raise the class rule
  (`spikes/15`). The default source switches after an in-game check.

### Reported by the owner after the first play session (2026-11-24)

- Roads stood above the ground behind vertical edges and were hard to drive on and
  off. Fixed: roads are now draped on the graded terrain 5 cm above it, and roads
  that run close together at different heights keep their own beds. Edge samples
  more than 30 cm proud went from 11.4% to 0.30%, and skirts from 188k triangles to
  2.4k. Left: retaining faces 3 to 7.7 m tall where two roads are stacked on a
  hillside 12 to 25 m apart. (`spikes/10-drivable-roads.md`)
- Roads were narrower than the game's lanes, so traffic hung off the edge. The game
  spaces lanes 5.4 m apart (read from the executable). Routed roads are now drawn at
  least 8.2 m wide for 1 + 1 and one-way two-lane roads; the mapped width is kept in
  the model. This is a stopgap until the plugin sets the lane spacing. In the pictures
  traffic stays on the tarmac. (`spikes/10`, `research/road-width-and-markings.md`)
- No respawn point and a 4-star wanted level when heading west past the university
  (stock locked-city rule). Fixed in the script and checked unattended in game: no
  stars with stat 181 = 4 (4 stars with it at 0), wasted and busted both respawn at
  the player start. Stock Area 69 and naval-base footprints give no stars or SAMs on
  our map. (`spikes/11-play-testing-aids.md`)
- Floating flat pieces in the university courtyard and near the Jay Street bridge:
  these were canopies (`building=roof`, shelters) drawn as slabs with no supports,
  not bridge decks. They now stand on posts, seen in game. Bridges with nothing under
  them (no drop, and no road or water crossing beneath) are now built as road.
  (`spikes/10`)
- Hills turn transparent for a moment where nearby terrain and its distant stand-in
  hand over. Distant tree crowns are plainly triangles. Cause found on 2026-11-25:
  the stock 50 MB streaming memory fills, the streamer throws stand-ins out and each
  one fades back in from transparent; the plugin now raises the memory to 256 MB and
  keeps every long-range model loaded. Crowns are round now. (`spikes/16`)
- Each respawn moves the clock on 12 hours (stock behaviour, confirmed in game).
- For play-testing, the plugin now has teleport (F7/F6), report (F8) and "what is
  ahead" (F9) keys (`plugin/README.md`).
- Zones, parked vehicles and the airfield were added after this session and checked
  unattended in game (`spikes/12-zones-parked-airfield.md`). Car parks are still drawn
  as grass; a paved surface for them is next.

### Reported by the owner after the second play session (2026-11-24, 58 reports)

- **Invisible walls** (42 of the 58 reports). Cause, proven with the game's own line
  test: zero-area faces in the draped road surface's collision. The game turns such a
  face into an endless north-south plane across its whole 250 m tile (our tiles have no
  face groups). Fixed in the collision writer, which now leaves zero-area faces out
  (1513 in this build); after the rebuild no line test at any report spot hits a wall.
  (`spikes/13-invisible-walls.md`)
- **Falling through the ground** was the map edge: past +-3000 there is no collision and
  a vehicle drops about 40 m into an invisible sea at z 0 (air meter shown). The
  motorway runs straight off the map at both ends, so normal highway driving gets there. How the
  edge should be guarded is the owner's choice; options are listed in spike 13.
- A vertical line exactly on a tile seam found no ground (spike 11's puzzle): the game
  treats a collision box as open at its faces. Collision boxes are now padded by 5 cm;
  seam lines find the ground. The player never fell through a seam, and the motorway
  has no holes.
- Bumpy roads (3 reports): hillside roads whose draped surface steps 0.2 to 0.5 m and
  tilts up to 0.9 m across the carriageway. Fixed on 2026-11-25 (`spikes/19`): the drape
  followed the 12.5 m grid where it could not hold the road's bed; roads are now level
  across on their smoothed profile with verges to the ground, overlapping carriageways
  share a height, and a ride detector lists what is still rough (`rough_road` findings,
  98 for Lock Haven). Map-wide, cross-fall over 5% went from 3.0% to 0.06% of road
  stations and grade change over 1% per metre from 5.2% to 0.36%; in game a car on the
  reported Renovo Road stretch rolls at most 2.3 degrees instead of 17.9 and keeps four
  wheels down. At level crossings the road follows the rail bed. Follow-up the same
  day: verges take the look of the ground they meet; roads side by side at different
  heights get a bank instead of a wall; the measured drive on two detector-chosen
  curves had been cutting corners off the road, and with a lane-following route rolls
  at most 2.6 degrees at 6 m/s. Barrier arms dropped through the world in both
  section rules (a car touching the arm frees it: the arm has no object.dat entry, so
  its uproot limit is 0); the plugin now holds arms and poles fixed, and no arm fell in
  three runs with trains. Left: a car already on the tracks when the lights come on
  stops there (stock rule; one was hit by a train), and corner-cutters drop onto the
  verge (`spikes/19`).
- **The highway "bridge" that was a jank intersection** (reports 28 and 29): South
  Hanna Street ran into the slab of the Appalachian Throughway decks (-0.24 and 0.59 m
  of free height). The bridge had not been flattened. Every deck was a straight line
  between ground-level ends, and 19 of 25 deck crossings over roads and paths had
  under 2.8 m. Decks now get 5 m headroom over roads and railways (2.5 m over paths),
  on ramps of at most 4 to 8% and graded embankments (36 crossings, all solved).
  Railways and drains are loaded as lines and count as beneath a bridge, so the two
  70 m motorway bridges over the railway are decks again. Built and measured, **not
  yet seen in game**; shot list in `spikes/14-bridges-and-findings.md`.
- The plugin has a new F9 key: a report plus the game's line test straight ahead, with
  the model hit and whether it is drawn, on screen and in the reports file; and test
  commands `rays`, `near`, `vscan`, `push`, `ahead` (`plugin/README.md`).

## Decisions made

`docs/decisions/` holds one short file per decision. The ones that shape everything:

- 0006: stock executable; ASI plugins, limit adjusters, CLEO and our own reverse
  engineering are all allowed; the exe is never modified or shipped.
- 0007: users can add their own models and textures.
- 0008: data sources for production; Overpass is a development tool only.

Open questions from the handoff that are now settled: whether a limit adjuster may be
used (yes, when needed); whether Sanny Builder is required for a basic map (no).
Still open: which limit adjuster and when; how shops get their scripts; a legal read
on the map-data licence before any release. The name is settled (decision 0009).

Settled by the owner on 2026-11-25:

- Footprints with no type in the map data take a class from land use, neighbours and
  the street they face (`spikes/18`).
- The gta-reversed project may be read as documentation of how the stock exe behaves.
  Its code is not copied and the game still runs on the stock exe (decision 0006).
- Commits stay local until the owner asks for a push.
- The world map's 2.9 m per pixel picture is enough for now; revisit after real use.
- Turning a service spot's door direction on the world map is required (done).

## Next steps, in order

0. In hand after 2026-11-25: service spot scan (`research/service-spots.md`), the
   world map view in the app, level hillside roads (`spikes/19`). Queue: the build
   writes the places file and script into the library so the world map's place and
   respawn layers fill without a hand copy; hospital and police picks feed the
   respawn points; the shop-door experiment (spike 3); pickups and collectibles as
   the next candidate layer on the same pattern as service spots; a fuel station and
   a 24/7 may share one site, and fuel stations of convenience-store brands should
   score higher as a 24/7; fuel picks drive the stock canopy and pump stand-ins.

1. The owner's look at the textured town (`spikes/18`, "what still looks wrong").
   (Facades are done: `spikes/18`. The railway is done: `spikes/17`; open for the
   owner: freight only and the speed cap are on in the test map only as a comparison;
   rail bridges and stations with real stops are untested.)
2. Zone name editing in the wizard. (Radar, paved car parks and ground and road
   textures are done: `spikes/16`.)
3. Move map assembly into the engine's build stage.
4. A second, different place.

## Deferred ideas

- Make the 6 x 6 km core recommended but optional. The size is the stock game's own
  boundary (path grid, collision streaming, water, radar, zones). Larger worlds need a
  limit adjuster that extends the world bounds; not investigated. Keep the engine's
  own model free of the 6 km assumption so this stays possible.
- Left-hand traffic and narrow streets matter for most places outside North America,
  not only for Cork. A suitability report should warn about them before a build. See
  `research/road-width-and-markings.md`.
- A dense big-city district as a stress test of object, path and draw-distance limits.

## Notes from the owner (2026-11-25)

- The current Lock Haven map is not a durable artifact. Once the tool generates a
  world well enough, the owner will re-centre the area by hand and regenerate. Do not
  depend on this particular build.
- Map edge: nothing is solid past the boundary and the motorway runs off it. How the
  tool guards the edge is undecided; probably several user-selectable ways (solid
  ground past the edge, roadblocks and barriers, a natural edge, a soft turn-back,
  water). See `spikes/13-invisible-walls.md`.
- Missing buildings can also be filled by an AI agent over MCP comparing the map with
  aerial imagery, as saved edits the user reviews. Check imagery terms first (NAIP is
  public domain in the US; some providers forbid tracing).
- The in-game radar and map still show stock San Andreas; drawing them from our data
  is wanted soon, with ground and road textures. Done 2026-11-25 (`spikes/16`).

## The owner's vision for later stages (2026-11-24)

- After generation the tool scans the map for candidate spots (shops, Pay 'n' Spray,
  safe houses, save points) and the user chooses, moves, adds or removes them in the
  wizard. Whole stock assets (a shop building with its door and interior) may be
  transplanted from the user's own game files.
- Reuse as much of the base game as possible: purchasable safe houses, gang
  territories per zone, stock vehicle jobs. A light "story" layer comes after.
- Missions and activities are the last stage of the pipeline: the mission deck from
  the design doc, plus collectibles placed by criteria (viewpoints, under bridges,
  islands, underwater, per-zone share, graded difficulty), seeded from the recipe and
  hand-adjustable. Prior tools to study: DYOM and CLEO.
- Detail pass before that: facades and stock assets on buildings, pavements and
  kerbs, realistic retaining structures where roads stack on hillsides (walls are the
  accepted placeholder), bridge piers and railings, car parks drawn as paved.
- Fine placement probably wants a 3D builder view with snapping and basic editing
  tools, beyond the flat world map. Undecided until the flat map has been used
  (owner, 2026-11-25).
- Everything the stock sandbox has is in scope for transplanting to a generated map:
  collectibles, hidden weapons and other pickups included, each as a layer the user
  can see and adjust on the world map (owner, 2026-11-25).
- The shop-door experiment (spike 3) is the gateway: it shows how much of the base
  game runs without the story script.

## Where to find things

| You want | Read |
|---|---|
| The original plan and rules | `docs/HANDOFF.md`, `CLAUDE.md` |
| How to set up and run | `README.md`, `docs/dev-setup.md`, `plugin/README.md` |
| What each experiment found | `docs/spikes/` |
| Engine limits and prior art | `docs/research/prior-art-and-limits.md` |
| How other projects do roads and buildings | `docs/research/beamng-earth-notes.md`, `docs/research/brick-island-notes.md` |
| Path file format | `docs/research/path-nodes-format.md` |
| Zones, place names, parked vehicles | `docs/research/zones-and-names.md`, `docs/research/parked-vehicles.md`, `docs/spikes/12-zones-parked-airfield.md` |
| What the stock game's models can offer | `docs/research/stock-catalog-survey.md` |
| Data providers, terms and costs | `docs/research/data-sources-for-production.md` |
