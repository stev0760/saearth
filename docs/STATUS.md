# Project status

**Start here (2026-11-30, version 0.7.8).** What is in work, in what order, and what is
parked: `docs/PLAN.md`. To build from a fresh clone: `BUILDING.md`. How a release is
made: `docs/release.md`. What is known to be wrong or missing, for users:
`KNOWN_ISSUES.md`; what each version changed: `CHANGELOG.md`. This page is the record of
what works and of every decision, oldest first below; the newest decisions are at the
end. Write-ups of what was run and seen: `docs/spikes/` (69 to 76 cover 0.7.0: missions
that cannot break, fast and durable builds, Overture downloads, the economy and betting,
story structure, safe houses, fuel stations, power lines; 77 covers 0.7.2 to 0.7.6:
garage doors, built garages and Pay 'n' Spray bays; 78 the certificate check of 0.7.8;
79 a Pay 'n' Spray standing a metre above its forecourt, and the assistant connection's
errors and answer sizes; 80 the game freezing near a fuel station whose canopy model was
defined twice, fixed in generator 18, not yet released; 81 the sea, first stage, in
generator 19, not yet released).

State on 2026-12-04: unreleased, generator 30 (`docs/spikes/94`). The beige haze seen
on many maps was the game's own bottom clouds, flat sheets at 160 to 190 m that on the
stock map touch only Mount Chiliad; each map now puts them as high over its own roads
as the stock map does (142.8 m over the median road; the build writes the height, the
plugin moves the band), so towns stay clear and mountains reach into them. Seen in
game on a rural map and Graaff-Reinet; Lock Haven's game files unchanged. Needs the
new plugin and a rebuild.

State on 2026-12-03, afternoon: unreleased, generator 29 (`PLAN.md`, "Biome and locale
sessions"; `docs/spikes/89` to `92`). The map's biome and locale in the app (BL-3);
Nordic and post-Soviet presets (BL-8); the mediterranean biome with wet and dry Cs
places told apart by land cover, and the US West Coast locale (BL-11, BL-6); one ridge
along British and Irish terraces; zone names for places named in another script. Seen
in game in the smoke copy on Kiruna, Murmansk, Astoria, San Luis Obispo and Cork.

State on 2026-12-03: 0.8.1 (generator 25, plugin with the larger building pool;
`docs/spikes/87`, `88`; `CHANGELOG.md`). The Cork play
test's queue as general rules: the shop-entry crash (the game's building pool was
full; the plugin raises it), town traffic speed, respect for the first gang mission,
garages only where one fits and with a driveway, nothing put inside a solid thing
(parked cars, restart points, place points, boats at piers), no rail or parapet in a
carriageway, a game shop front only on a shop with an entrance. Each was seen in game
on Cork in the smoke copy except recruiting itself, which the owner confirmed working
on 0.7.10. Report 182's junction
is a known issue (crowded junctions on dense maps come out mangled; the owner,
2026-12-03). What is open: `PLAN.md`, the play-test queue and "Night
of 2026-12-02".

State on 2026-12-02: 0.8.0 (generator 24) gives maps a country and region and takes
their look from it: a European town style for central Europe and a British Isles style
for Ireland and the United Kingdom, white road markings there, driving on the left as a
map setting, the boreal biome (spikes 82 to 86). Cork is the dense left-hand test map;
the owner's play test of it is in `PLAN.md` (PT-1 to PT-5).

State on 2026-12-01: 0.7.10 (generator 21) adds the sea (coasts and tidal estuaries at sea
level, joined to the game's own ocean), piers, beaches on sea shores, and fixes the freeze
of a model defined twice (spikes 80, 81); Astoria and Lunenburg are the coastal test maps.

State on 2026-11-30: the tool is packaged as a Windows application (a folder with an exe,
no installer) and the owner has built and played maps with the packaged application.
0.7.9 (generator 17) levels the ground at the stock Pay 'n' Spray buildings so a car
drives in, and fixes the assistant (MCP) connection's errors and answer sizes (spike 79);
maps built before must be built again. 0.7.8 fixes downloads that failed on some computers with "certificate has expired"
(spike 78). 0.7.7 is the alpha release for friends' testing; it differs from 0.7.6 only in the
app's map view (OpenStreetMap's tile policy: its own User-Agent, the credit always
shown). 0.7.6 was the alpha release candidate: a map built from scratch by it was launched in
game by the assistant (it starts, its garages and spray bay look as designed), and the
owner tried a built garage briefly by hand ("the garage works, and looks good"). Not
yet tried in game by anyone: a respray in a built bay with its new door. The stock Pay
'n' Spray building: driven into and its door cycled by the assistant in game after the
fix of spike 79 (0.7.9). The assistant (MCP) connection was
first used by the owner on 2026-11-30 and failed (spike 79); the fix was replayed over
stdio against a copy of his map, not yet used by him. The
release workflow (`.github/workflows/release.yml`) built v0.7.6 and v0.7.7; the v0.7.7
zip it made was started by the assistant with a test library (app, engine, map view).

Last updated: 2026-11-26 (spike 28, the town's frame time, collision face groups,
crowns and stand-ins; before it spike 27, performance and distance; spike 26 and
map assembly moved into the engine, see below). This is the page to read first. It says what works, what
does not, and where the details are.

## Where things stand

**Build in the app (2026-11-26 afternoon).** Map assembly is in the engine
(`saearth.build`); `tools/spikes/realterrain.py` is a thin wrapper over it and builds
the same bytes as before. The app's wizard and Library now build a map, install it
into the game copy (several maps kept, one switched on), and start the game. Proven:
Lock Haven built through the engine path equals the spike build byte for byte (apart
from the findings file's `source` line); details, the second place and what is still
missing in `research/app-first-run.md`, last section.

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
  least as wide as the game's lanes, with bridge decks; side streets meet main roads
  on one junction surface with a level landing (`spikes/22`);
- bridges built from rules with stock textures (`spikes/21`): barrier parapets outside
  the lanes, piers that keep clear of what passes beneath and stand in the river,
  abutment walls, plate-girder decks under rail beds on bridges, sidewalks along decks,
  stock lamps on long town bridges; W-beam guardrails on bridge approaches, high fills
  and both edges of the narrow motorway median (`saearth.generate.bridges`, sizes in the
  regional preset);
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
- about 6,800 stock trees, street lamps, traffic lights and other street furniture;
  traffic stops at the lights on red;
- forest stands (`spikes/24`): the mapped woods filled with about 385,000 trees built
  into the terrain tiles from stock bark and leaf textures (a trunk and six leaf cards
  each, a mean spacing of 6 m, a ragged edge, kinds by the regional preset's `forest`
  table), every trunk a collision box; long-range crowns made from the same trees;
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
- respawn at the hospital and police picks of the service scan: wasted or busted, the
  player comes back on the ground outside the nearest picked building, facing the
  street (`spikes/20`);
- the ground level of the streetscape (`spikes/23`): mapped footways, paths and
  cycleways as paved walks; mapped steps as stairs on the real slope with handrails and
  a stairs-ramp collision (the player walks up them); kerbed sidewalks along
  residential, downtown and campus streets by the regional preset (kerb 0.15 m, as
  stock kerbs); paved ground round downtown buildings; mapped entrances as the doors,
  the facade's door piece where the door markers are, and a walk with steps from every
  door to the street; the levee raised as a bank along the mapped dykes;
- stock shops behind generated doors (`--shops`, `--garages`, `spikes/20`): a door
  marker per pick leads into the stock interior and back out to that door; our own
  script starts the user's stock shop scripts. Ammu-Nation and Burger Shot bought from
  in game, Cluckin' Bell, pizza and tattoo menus shown, gyms and 24/7s as rooms; every
  Ammu-Nation tier by default and $500 at a new game (recipe settings); the stock
  Pay 'n' Spray building stands in at the picks (a car driven in with two stars is
  resprayed, the door closes and opens, the car drives out); radar and pause map icons;
- pickups and collectibles from the pickup layer (`--pickups`, default all,
  `spikes/25`): weapons, armour, police bribes and parachutes made by our script as the
  stock script makes them (collected in game, back after 6 minutes), oysters,
  horseshoes and snapshots counted by the game with the map's own totals ("SNAPSHOT 1
  OUT OF 25", completion bonus at the map's total), spray tags on built walls (sprayed
  in game, the Grove tag over the rival one), unique stunt jumps with the stock ramp
  beside the road (one flown and completed in game), hidden special vehicles as car
  generators (kart, Leviathan, Vortex seen). Lock Haven: 259 pickups and collectibles,
  39 tags, 6 stunt jumps, 10 hidden vehicles; picks the build cannot place are
  findings. One teleport place per kind (`pickup_<kind>`).

- businesses and name signs (`spikes/26`): service picks read as businesses (shopfront,
  the stock chain's colours, flat roof, awning and the stock sign from the user's
  install; the stock Cluckin' Bell and Ammu-Nation buildings where the lot takes them;
  generated buildings on empty lots such as the 7-Eleven of reports 77/78; stock canopy
  and pumps on fuel forecourts where they fit), and 355 name boards with the places'
  own names from the map data (bundled Noto fonts, HarfBuzz shaping, one atlas per tile;
  eight scripts seen in game); long stairs with handrails at 925 of the 962 doors high
  over the ground; the plugin's streaming budget a per-map setting, default 384 MB with
  an address-space guard.

All of it was built and checked through an unattended, muted test harness that starts
the game, takes pictures and reports crashes.

Installed in the work copy on 2026-11-26 (latest, spike 27, run `p27-final`): the full
build through the engine path (models by kind, textured stand-ins, draw distance by
kind) and the plugin with the raised limits; start a new game. Before that (spike 26,
run `m26-final`): the full
build with business fronts, stock exteriors, generated buildings, fuel canopies, name
signs (real names), long stairs and the 384 MB streaming budget, and the plugin rebuilt
with the budget setting and address-space logging; start a new game. Before that:
the same full build with the
pickups, collectibles, stunt jumps and hidden vehicles of `spikes/25` (run `s25-final`),
the plugin rebuilt with the pickup test commands; start a new game. Before that, on
2026-11-26 (later): the full build of `spikes/23` with
the forest stands of `spikes/24` at a mean spacing of 6 m (the owner picks the density
from `local/shots/compare-24/density/`); start a new game. Before that, on 2026-11-26:
the full build with the streetscape and flood banks of `spikes/23` (spike `realterrain`, the full flag set of `spikes/23`), and the
plugin rebuilt with the `walk` shot command; start a new game. Before that, on
2026-11-25 (late evening): the same full build with the
junction, guardrail, porch, collision-box and garage rules of `spikes/22` (5 stock Pay 'n'
Spray buildings, no doorless box). Before that, on 2026-11-25 (evening): the full build above with the
service restart points and `--shops ammu_nation,burger_shot,cluckin_bell,
well_stacked_pizza,tattoo,gym,twenty_four_seven --garages` (24 doors, 4 stock Pay 'n'
Spray buildings and 1 doorless box, radar icons, $500 start, every weapon tier), now
with the bridge structures and guardrails of `spikes/21` (built by run `bridges-after`)
and the plugin rebuilt with the `clock` command and a launch mode for `push`; start a
new game. Details in `spikes/20` and `spikes/21`.

**Performance and distance (2026-11-26 evening, `spikes/27`).** In game: only the
textured facades move the town frame rate (+6 fps without them; draw calls, not
triangles); the render lists hold at most 292 stand-ins (707 with the dense forest), far
from their 1,000. A tile is now up to three models, each only where its kind exists:
ground (terrain, roads, structures, buildings; its stand-in), streetscape (walks,
steps, kerbs, rails; draw distance 120) and forest (the stand trees and trunk boxes;
draw distance 200; its own crown stand-in, one to one). Any model over 64,000 vertices
is split into sub-tiles by rule, so a build never fails on the limit (Cochem builds;
the 4.5 m forest splits 166 tiles). New models take ids the dropped stock exterior
freed, checked against the user's install at build time (1,191 used of 11,265).
Stand-ins are textured from a picture of the core made at build time (roads, car
parks, roofs, bridge decks) and the crowns stand at the trees' own places. The town
working set at factor 1.8 fell from 187k to 117k triangles (29k at factor 1.0, the
stock town's 28k to 29k), the wood's from 481k to 295k; the frame rates did not change. The
runtime plugin now raises the pointer-node pool to 140,000 (a split map uses 72,000 at
load, over the stock 70,000) and the render lists to 4,000: a split map needs the
plugin. Installed in the work copy: this build through the engine path (identical
in two builds).

**The town's frame time, crowns and stand-ins (2026-11-26 night, `spikes/28`).** Measured
in game with new counters: draw calls do not set the town's frame rate (the town draws
800 to 950 times a frame at about 80 fps, the woods 1,320 at 117); a quarter of the
town's main-thread time was the game's triangle tests against our tile collision, which
had no face groups. Every collision model over 80 faces now has face groups (as stock
models do); that cost is gone. Ground-floor bays and business fronts share two atlas
pages (town materials at factor 1.8 704 to 548, +1.3 % triangles; a full atlas was
measured at about five times the building triangles and refused). Far crowns: one flat
colour derived from the trees' own leaf textures and prelit colours, the trees' lighting,
irregular tree-top shapes, no plaid. Stand-in building masses carry a window texture on
the material they had; stand-in bridges carry piers and parapets. A map that needs the
runtime plugin's raised pools records it in its manifest, `check_build` says so and
`install_map` refuses without a current plugin. All frame-rate numbers are under DXVK
(the owner's install). See the spike for the after runs and what is left.

**Weather, safe houses and saving (2026-11-26 night, `spikes/32`, offline only).** The
build turns the recipe's weather mix into a 64-hour sequence that the runtime plugin
writes into all five of the game's weather lists (showers, storms with lightning, fog,
sandstorms by share; seeded by the map id; test runs stay sunny). Safe houses at the
`safe_house` picks and hand choices: a door into a stock house room, for-sale sign and
price by rule, icons, the stock wardrobe, a hide-out garage where the front yard takes
one, a free starter house (Lock Haven: 12 houses, 6 with a garage, $15,000 to $67,000;
a hand-chosen house is the starter). Saves go to a folder per map and
build inside the work copy through the plugin; save points stay off by default until
the game checks in the spike pass. Nothing of it has been run in the game yet.

**Road signs, street names and real business names (2026-11-27, `spikes/35`, offline
only).** Sign posts from the map data and per-region rules (`data/presets/road-signs.txt`
and the preset's `roadsign` lines): stop and give way (13 mapped, the rest by a fallback
rule on minor arms at major roads), one way and no entry, dead ends, railway advance
warnings, pedestrian crossings, stock junction warnings, street name blades at named
junctions, and motorway exit boards whose text the game draws with its own sign font
(the 2d-effect mechanism, world coordinates, unproven in game). Lock Haven: 493 posts,
165 street names, 3 exit boards, none in a keep-out. Generic businesses (barber, tattoo,
gym, bar, car dealer) show their real name; every matched shop keeps a front and sign
without a door (49 more); buildings behind their car park get a sign front, which fixes
the blank shopping centre (its pick building had no street front and blanked every
tenant's board). The driving side is the map's one setting (`driving_side`, PLAN BL-9e);
the sign stage takes it from there, not from a preset.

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
| Forest stands: the regional preset's `forest` table, the stand rule, trees built from stock textures into the tile models, trunk boxes, crowns from the stands (`generate.forest_style`, `generate.stands`, `generate.treekit`); NumPy DFF encoder (byte for byte as rwfury) | Done, tested; seen in game (`spikes/24`); wired into the spike build (`--stands`, default) |
| Runtime plugin: crash logging, unattended test mode, pool and frame-rate logging | Works on the dev machine |
| Bridges and roadside: parapets, piers, abutments, rail decks, sidewalks, lamps, guardrails (`generate.bridges`, style in the regional preset) | Engine stage done, tested; seen in game (`spikes/21`); wired into the spike build |
| Streetscape ground layer: walks, stairs, sidewalks and kerbs, door walks, mapped entrances, downtown paving (`generate.streetscape`, `street` lines of the regional preset); flood banks (`fetch.banks`, `generate.banks`) | Engine stages done, tested; seen in game (`spikes/23`); wired into the spike build |
| Businesses and name signs: business fronts, stock exteriors, generated buildings on empty lots, fuel canopies (`generate.business`, `data/services/stock-fronts.txt`, preset `business` lines); name boards (`generate.signs`, `generate.signboards`, preset `sign` lines); text shaping and drawing with bundled fonts (`saearth.text`); long stairs at high doors | Engine stages done, tested; seen in game (`spikes/26`); wired into the spike build |
| Railway: track files, bed grading and drawing, level crossings, station fetch, map settings | Engine stage and writers done, tested; seen in game (`spikes/17`); wired into the spike build |
| Map assembly (`saearth.build`): options, cache-only inputs, the pipeline, `.partial` folder, manifest, build log; install and switch maps in the work copy (`saearth.setup.profiles`); engine functions `check_build`, `set_build_switches`, `build_map`, `get_build_status`, `install_map`, `list_installed_maps`, `activate_map`, `deactivate_map`, `remove_installed_map`, `launch_game`, `read_runtime_log` | Done 2026-11-26: moved from `tools/spikes/realterrain.py` byte for byte (`research/app-first-run.md`, last section); the app builds, installs and starts maps; the moved glue is still untyped and not yet split into compute and writers |

## Not built yet

- Map assembly is in the engine now, but the glue it carries (`saearth.build.glue`,
  `saearth.build.pipeline`) is untyped and still mixes computing and writing in places
  (the tile loop, the radar, the tree IDEs, the findings); preflight checks are not
  written. Maps are built 6 x 6 km only (a smaller box is refused by `check_build`).
- A second regional building preset (only `ne-us-small-town` exists); stock
  stand-ins beyond barns, small churches and fuel canopies; interiors behind doors.
- Timecyc presets. Zone names cannot be edited yet: they are to be
  hand-editable in the wizard later, keyed on the stable district ID
  (`zone:osm:relation/...`); historic or nostalgic naming is a wizard job too.
- Population: stock GTA population behaviour is kept by default (stock population
  types per zone, stock popcycle, including the night-time street life); a calmer
  population would only ever be an optional setting.
- Shops beyond the ones proven in `spikes/20` (barber and clothes purchases, casinos,
  bars, minigames, schools, safe houses and save points), Pay 'n' Spray bays inside
  generated buildings, missions, gang territory.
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
- **pydelatin now ships Windows wheels**, so a fallback is not needed. (`decisions/0003`)

## Known problems

- (2026-11-26) Fixed in `spikes/27`: a crowded old-town tile passed the game's 65,535
  vertices per model (Cochem). Models are now split by kind and by sub-tile; Cochem
  builds and runs. What is broken there (roads too wide for the old town, rail beds cut
  into the hill, natural banks along the built waterfront) is in `spikes/27`. A scenic
  ring that crosses a Copernicus latitude band edge (50, 60, 70, 80 degrees) works (the
  DEM mosaic resamples; `generate.heightgrid`).
- (2026-11-26, `spikes/27`) The town frame rate (76 to 82 fps in the town sweep against
  113 to 130 elsewhere) is draw calls: about 700 materials in the town working set,
  mostly facade and roof textures. Fewer triangles did not help. A facade atlas is the
  likely fix; not started.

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
- Woods are filled with stand trees within 300 m of the camera (`spikes/24`); beyond,
  the long-range crowns are still stylised blobs and end with the tile stand-ins at
  1500 m (`spikes/09`, `spikes/16`). The map folder grew from 185 to 678 MB with the
  stands at 6 m.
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

### Bridges and motorways (2026-11-25, `spikes/21`)

- Decks were bare slabs with no supports, their undersides showing road markings from
  below. They now have barrier parapets, a concrete fascia and underside, piers,
  abutment walls and lamps on long town bridges; rail beds on bridges have plate-girder
  decks; sidewalks mapped beside decks are drawn. Seen in game.
- A parapet stood across the motorway at four deck ends in the first structures run (a
  car at 29 m/s flipped on it). Cause: a road piece split at a grid line beside an
  unsplit one made their shared edge look like an outer edge. Fixed in the road
  surface; the same fix removed verges and faces hung from those joints.
- Cars launched at 25 m/s into a parapet or the median guardrail stop and stay on the
  road; drives at 18 to 29 m/s over and under every motorway overpass and over the river
  bridge keep four wheels down. Trains and level crossings as before.
- Still open: no motorway shoulders, gore markings or signs; every bridge a beam bridge;
  bridges are not in the long-range stand-ins; one lamp pole that seems to reach below a
  deck from the side, unexplained.

## Decisions made

`docs/decisions/` holds one short file per decision. The ones that shape everything:

- 0006: stock executable; ASI plugins, limit adjusters, CLEO and our own reverse
  engineering are all allowed; the exe is never modified or shipped.
- 0007: users can add their own models and textures.
- 0008: data sources for production; Overpass is a development tool only.

Early open questions that are now settled: whether a limit adjuster may be
used (yes, when needed); whether Sanny Builder is required for a basic map (no).
Still open: which limit adjuster and when; how shops get their scripts (`spikes/20`
answers it technically: our own script plus the user's script.img, with the user's
script tables copied at build time; the owner's questions are listed there); a legal read
on the map-data licence before any release. The name is settled (decision 0009).

Settled by the owner on 2026-11-25:

- Footprints with no type in the map data take a class from land use, neighbours and
  the street they face (`spikes/18`).
- The gta-reversed project may be read as documentation of how the stock exe behaves.
  Its code is not copied and the game still runs on the stock exe (decision 0006).
- Commits stay local until the owner asks for a push.
- The world map's 2.9 m per pixel picture is enough for now; revisit after real use.
- Turning a service spot's door direction on the world map is required (done).
- A generated map starts with the pause map fogged, as the stock game does; revealing
  it is an option for later (`spikes/16`, follow-up).
- Shops (`spikes/20`): the built script may carry the streamed-script and model-name
  tables read from the user's own main.scm at build time (map folder only), and the
  repo may hold stock marker, script and model names and global offsets as interop
  facts.
- A new game starts with $500: a per-map setting (`start_money` in the recipe's
  settings, default 500); a sandbox economy and progression come later.
- Ammu-Nation offers every weapon tier by default (`weapon_tiers`: `all`, or `stock`
  for the first tier only).
- Pay 'n' Spray: a stock spray garage stands in at each pick for now; deeper
  integration into generated buildings comes later.

## What "done" means (owner, 2026-11-25)

The tool is not done until it works end to end as the desktop app, for a person with
no AI help, and is intuitive enough to figure out without instructions. The owner's
acceptance tests, in order:

1. A new city built start to finish in the desktop app alone, no agent involved.
2. The same again with the MCP server running and a Claude session helping.
3. The same with other AI agents, to see how other models handle the MCP tools.

Every capability must therefore be reachable from the app; AI is only a faster way
through the same engine functions. People far from the test places, in other
countries, are expected users: nothing may assume the United States (traffic side,
street widths, building presets, place-name scripts, shop chains, data coverage).

## The detail pass (owner, 2026-11-25)

Saves wait until builds are stable; a pure sandbox does not need them yet. The detail
pass, in the owner's order, all as general rules for any place:

1. Bridges and motorways that look right: decks, parapets, piers, abutments, divided
   carriageways, barriers, ramps. Stock assets where they fit, generated geometry
   from rules otherwise. First pass done 2026-11-25 (`spikes/21`): parapets, piers,
   abutments, rail decks, sidewalks, lamps, guardrails and the median; open: shoulders,
   gore markings, signs, truss and arch types, bridges in the stand-ins, the map edge.
   Owner's answers for the next pass (2026-11-25, nothing changed yet): town bridges
   of this kind take globe lamps, not cobra heads; tall lamps belong on large highway
   bridges. Motorway-class roads have medians (to confirm with the owner: a rail on
   each edge as now, or one central barrier). Paved shoulders: probably yes. Signs:
   stock sign models for now; generated signs from real data later (BeamNG.Earth does
   this). Truss and arch bridges wait until a test place has one.
2. Streetscape by kind of area: side streets, car parks and paved ground next to
   buildings, so a downtown reads as a downtown, a campus as a campus, a park as a
   park, a residential neighbourhood as a neighbourhood. Ground layer done 2026-11-26
   (`spikes/23`): walks, stairs, sidewalks and kerbs, door walks with steps, mapped
   entrances, downtown paving, flood banks. Open: the lived-in kit, street trees and
   planting downtown, sidewalk pedestrian paths, doors high above the ground on slopes.
3. Distant stand-ins and how things appear and load, last, because they must be built
   from the finished detail. The owner has a video on how the stock map was built for
   its original console and may supply a transcript.

## Owner's play-test of 2026-11-25 evening (reports 59 to 76 in `local/reports/3/`)

Verdict: a very good base from generation alone (nothing is fixed by hand); the feel
of the town is right; it reads as unfinished. Motorways feel fine as they are and the
median reads correctly (keep a rail on each edge). Tattoo, gym, food shops and the
Pay 'n' Spray work. In the owner's order of weight:

- Roads: steps and wedges where a side street or service road meets a main street,
  worst on hills (reports 59 to 65, 72, 76, 79; cars get stuck); a wall face standing
  in a lane (67); a guardrail across a side street mouth (73); a gap between verge and
  ground that a bike falls into (74, 75). Fixed 2026-11-25 except 74/75 (`spikes/22`):
  grading put a side street's correction on its first few metres; mouths with a lip
  over 0.1 m from 429 to 62 of 4,233, `junction_step` findings for the rest; the cost
  is steeper ramps into steep side streets and more grade change near junctions.
- A porch has no collision: the player stands waist-deep in it (66). Fixed: porches,
  posts and stoops collide (`spikes/22`).
- A large building flickers in and out (68, 69): a tile drew the plant beyond its own
  collision box, which is what the game streams by; fixed by rule (`spikes/22`). One
  Pay 'n' Spray works with no building (70): a pick with no footprint; the stock
  building now stands on open ground there. A 7-Eleven door on an empty lot (77, 78):
  no footprint in the data; a small generated building per service kind is the open
  question (`spikes/22`, section 6).
- Water near the west map edge the owner got stuck in (71): a water body cut by the
  core edge to a 22 x 60 m strip; not changed.
- Collectibles were not found: they were not written into the game. Done 2026-11-26
  (`spikes/25`): every kind is written; teleport places `pickup_<kind>`.
- Service buildings (food shops and so on) look like any other building and must be
  recognisable; large stores and warehouses are bland. Generated signs from the real
  places are wanted at some point; fine polish by an agent over MCP is the very last
  step for a user. First pass done 2026-11-26 (`spikes/26`): business fronts, stock
  exteriors, generated buildings, name signs and big boards on big stores. Open
  questions for the owner in `spikes/26` (large-address flag, real names on picks,
  CJK font, bidi scope).
- Downtown needs sidewalks, paving between buildings, decorative trees and detail.
  Sidewalks, kerbs and paving done 2026-11-26 (`spikes/23`); trees and detail open.
- Wooded hills need dense forest; this is a biome question to solve by rule (other
  places will be farmland). Done 2026-11-26 (`spikes/24`): forest stands from the
  preset's `forest` table; the density is the owner's pick.

## Plans agreed with the owner on 2026-11-25 night

- App work (`docs/research/app-first-run.md`, decision 0010 proposed): setup screen
  and new-map wizard exist; build and install from the app is the largest gap.
- Streetscape and lived-in pass, by rule, in three layers (the ground layer of the
  first two is done: `spikes/23`). Where the map says so:
  mapped steps become stairs with a handrail on the real slope, mapped footways become
  paved walks, mapped entrances get the door (and the door piece is aligned with it).
  Where the map is silent: a door on the street side and a walk from door to street,
  turning into steps where the ground drops. The lived-in look: a kit per kind of
  area in the regional preset (porches, stoops, fences, hedges, driveways, bins,
  mailboxes, sheds, poles), seeded so neighbours differ and rebuilds repeat. The
  rules for silent maps must carry a town alone; mapped detail is a bonus (Lock
  Haven is unusually well mapped: 944 footways, 61 steps, 179 entrances). One-off
  features go to hand edits or the final assistant pass.
- Dykes and banks: OpenStreetMap has the levee as `man_made=dyke` lines (19 lines,
  about 11.9 km, no height) which the fetch does not request; the 30 m elevation
  data cannot show it. Done 2026-11-26 (`spikes/23`): fetched (new data source "Flood
  banks"), raised by rule, roads cut through, override hook per bank. Rule: raise a bank along a mapped dyke like a railway bed
  (sloped grass sides, flat crest), draw a footway that runs along it on top.
  Height: a preset default with an editor override; finer elevation data where a
  country publishes it is an optional source for later.
- Service picks with no building at the site (the owner's fuel station, reports 77
  and 78): to be given a visible structure by rule; service buildings in general
  must be recognisable (stock exteriors where the lot takes them, a sign band and
  colours per kind otherwise). Generated signs from real place data later.
- Dense forest: not more objects (budget 7000 for the map; 1051 forest trees placed)
  but stands of real trees as one model per patch, solid trunks where reachable.
  Done 2026-11-26 (`spikes/24`): the stands live inside the tile models (model ids
  run out at 19,999; the map uses them to 19,825), every trunk collides; densities
  12, 8, 6 and 4.5 m filmed for the owner, 6 m installed.
  Measure first how dense a patch can be, with pictures at several densities for
  the owner. The same mechanism serves every vegetated biome with a different table.
  ESA WorldCover as a land-cover fallback when a second test place needs it.
- Rule sets expected overall (estimate): about 8 biomes and 8 to 10 building and
  street presets within what stock art can carry; each new test place should force
  one of each. Presets are text files users can write.
- Motorway median: settled, a rail on each edge as built.

## Settled by the owner on 2026-11-26 morning

- Streaming memory: raise the limit; the tool is for modern PCs, it only must not
  crash. Done 2026-11-26 (`spikes/26`): `streaming_memory_mb` recipe setting, default
  384 MB; the exe's 2 GB address space is the real ceiling (512 MB filled left 333 MB). Forest stays at 6 m mean spacing (the installed density; the owner raised
  the limit rather than thinning).
- No cap on road steepness: keep the real-world data.
- A service pick with no building gets a small generated building. Service buildings
  must look like businesses (a food shop must not look like a house; a barber can be
  a plainer shopfront). Signs for businesses, downtown included, are generated from
  the map data: the place's own name as text on a sign on the building. The name is
  map data read at build time on the user's machine; no logo, mark or brand asset is
  in the repo or shipped (standing rule).
- Levee: as built is close to real (the trail drops under the bridge on a long grade,
  the road runs from the levee top onto the bridge). Keep; no ramp rule.
- Doors high above the ground on slopes: build long stairs. Done 2026-11-26
  (`spikes/26`): 925 of 962 (30 over the 8 m limit, 7 with no room).
- Completed collectible sets: stock reward weapons at the player start until safe
  houses exist. Safe houses are the next gameplay feature.
- App: decision 0010 (place search) accepted; the app may download ModLoader and the
  ASI loader itself with the user's consent.

## Order of work affirmed by the owner on 2026-11-26

From the three research notes (`research/stock-model-effects.md`,
`stock-world-dressing.md`, `stock-streaming-and-standins.md`):

1. Performance and distance: slim kerbs and sidewalks (the town draws about 3.5 times
   a stock town's triangles; sidewalks and kerbs are 35 % of them), forest out of the
   ground tile into its own models with one-to-one stand-ins, no model over the
   vertex limit (a dense old town fails to build today: Cochem), textured stand-ins
   that include bridges and buildings, draw distance by kind, reuse of free model ids.
   Done 2026-11-26 (`spikes/27`); open: the town's draw calls (facade atlas), the
   owner's questions there (forest density first).
2. Night and ground: night vertex colours (lit storeys), the plant budget so grass
   draws, clutter by surface type (`procobj.dat`), weather.
3. Road signs: exit text through the stock sign-text effect where the sign font has
   the letters, stock regulatory signs, generated street name signs.
4. Safe houses; then the lived-in kit with lights and pedestrian spots.

Weather (owner): a mix per map (sunny, cloudy, rain, fog, storm), a default picked by
rule from the place's climate, choosable in the wizard; test runs stay forced sunny.

Water (owner): the stock game has no climbable ladders, so no water without a walkable
way out: exits along built edges by rule, and a water-trap check after the build
(also closes report 71). Needed before built waterfronts (Cochem) and Cork.

Test places: Lock Haven; Cochem, Germany (second, kept as a standing test: similar
valley terrain, narrow streets, built waterfront); Kiruna, Sweden built and ran from
the app with defaults; Cork last.

## Next steps, in order

0. In hand after 2026-11-25: service spot scan (`research/service-spots.md`), the
   world map view in the app, level hillside roads (`spikes/19`). Queue: the build
   writes the places file and script into the library so the world map's place and
   respawn layers fill without a hand copy; pickups and collectibles as
   the next candidate layer on the same pattern as service spots; a fuel station and
   a 24/7 may share one site, and fuel stations of convenience-store brands should
   score higher as a 24/7; fuel picks drive the stock canopy and pump stand-ins.

1. The owner's look at the textured town (`spikes/18`, "what still looks wrong").
   (Facades are done: `spikes/18`. The railway is done: `spikes/17`; open for the
   owner: freight only and the speed cap are on in the test map only as a comparison;
   rail bridges and stations with real stops are untested.)
2. Zone name editing in the wizard. (Radar, paved car parks and ground and road
   textures are done: `spikes/16`.)
3. (Done 2026-11-26: map assembly is in the engine; the app builds, installs and plays.)
4. A second, different place.

## Deferred ideas

- Make the 6 x 6 km core recommended but optional. The size is the stock game's own
  boundary (path grid, collision streaming, water, radar, zones). Larger worlds need a
  limit adjuster that extends the world bounds; not investigated. Keep the engine's
  own model free of the 6 km assumption so this stays possible.
- Left-hand traffic and narrow streets matter for most places outside North America,
  not only for Cork. A suitability report should warn about them before a build. See
  `research/road-width-and-markings.md`.
- Left-hand traffic works from the path files alone (spike 82, in game on Lock Haven
  and Cork). Since 2026-12-02 it is the map setting `driving_side` (app: build settings,
  "Traffic drives on the"), which also moves signs, signals, street furniture, kerbside
  parking and bridge lamps to the left. Cork fits the game's navi limit only just; a
  denser town is refused at the paths stage with a plain message. Left-hand road
  markings are still open (PLAN BL-9a). The plugin route (BL-9b) is a working
  prototype behind the recipe setting `lane_mirror` (spike 93, in game on Lock Haven,
  Graaff-Reinet and Cork): the plugin mirrors the game's lanes, so the paths stay
  two-way and no map is refused. Open: a jam seen at one Graaff-Reinet junction with
  the mirror on, not explained; turns by lane not yet measured. Whether it replaces the
  split route is the owner's call.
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
- An area editor on the world map: the user draws an area and a kind is placed at
  random (seeded) inside it. First use: spray tags clustered in chosen
  neighbourhoods; the same tool would suit gang territories and zone edits. Until
  then spray tags stay evenly spread (owner, 2026-11-25).
- Local and regional assets (owner, 2026-11-25): users, or an AI agent over MCP,
  model a regional or local thing (for example a regional fuel-station chain's
  building) from the user's own photos, import it as a user asset (decision 0007)
  and have it stand in wherever the map data matches (a brand or tag rule), or at
  one hand-picked spot. Needs: a model import function (mesh, textures, collision
  through our own writers), a per-user asset library, a matching rule beside the
  stock stand-ins, and MCP tools to place an asset, build, and get pictures back
  from the game. Hard rule from the owner: no real-world assets (brand
  marks, branded models or textures) ever go in the repo, tests, examples or presets
  we ship; what a user makes for their own map is their own business.
- The shop-door experiment (spike 3) is the gateway: it shows how much of the base
  game runs without the story script.

## Where to find things

| You want | Read |
|---|---|
| The rules | `CLAUDE.md` |
| How to set up and run | `README.md`, `docs/dev-setup.md`, `plugin/README.md` |
| What each experiment found | `docs/spikes/` |
| Engine limits and prior art | `docs/research/prior-art-and-limits.md` |
| How other projects do roads and buildings | `docs/research/beamng-earth-notes.md`, `docs/research/brick-island-notes.md` |
| Path file format | `docs/research/path-nodes-format.md` |
| Zones, place names, parked vehicles | `docs/research/zones-and-names.md`, `docs/research/parked-vehicles.md`, `docs/spikes/12-zones-parked-airfield.md` |
| What the stock game's models can offer | `docs/research/stock-catalog-survey.md` |
| Data providers, terms and costs | `docs/research/data-sources-for-production.md` |

## Owner's play-test and decisions of 2026-11-26 evening

Play-test of the spike 27 build (reports 80 to 92, `local/reports/6`). Not yet fixed:

- Door walks with railings cross the carriageway (80, 83, 84, 85, 92); one straight
  stair climbs to a door three or four storeys up (81, 82). Rule wanted: a walk ends at
  the first sidewalk or kerb and never crosses a road; long stairs switch back or the
  door moves to street level.
- Roofs have no collision (88). Every roof must be solid.
- The scenic ring has no trees and no night colours, and gaps show between it and the
  near terrain (86, 87, 90, 91, 92).
- Pay 'n' Spray and fuel stations need paved forecourts and a driveway; only 2 of 6
  fuel stations got pumps. Every fuel station should get them.
- The High Street bridge is a through truss in reality; a truss generator is planned
  with the later bridge and quay work (type from `bridge:structure` where mapped,
  otherwise a pin or hand edit; plain beam by default).
- Name-sign height stays as is; the Rec Center sign is left to a hand edit.

Decisions:

- Generic businesses (bars, gyms, barbers, tattoo and similar) show their real name
  from map data and work as the stock business; chain-style ones keep stock parody
  brands. Barbers become a working class. Girlfriend content deferred.
- Safe houses without a garage are valid; houses can be seeded by rule or chosen by hand.
- Police: main-town zones get the city police car, outlying and rural zones the ranger.
  Custom police lettering is a possible later extra (repaint from the user's own files).
- Power lines and poles belong to the lived-in pass.
- Map size stays 6 x 6 km (smaller only for genuine small islands); larger deferred.
- Stability matters more than frame rate; the owner's game runs through an old DXVK.
- The overnight run starts with a stock-map benchmark (fixed routes, 3 runs averaged),
  then stairs, roofs and forecourts, then the order affirmed above.
- Co-op: CoopAndreas researched (`docs/research/coop-multiplayer.md`). Owner's direction:
  build our own co-op mod designed for our maps, as the LAST item of work; working with
  the CoopAndreas developers is not ruled out. Their code is GPL-3.0 and must not be
  copied into this MIT project.

Gameplay loop, agreed outline:

- Tongue-in-cheek opening: CJ wakes up in a strange place; text boxes and camera shots,
  no voices. Stock help boxes as the tutorial.
- Gangs hold the zones the user paints in the wizard (defaults by rule); the stock
  territory system runs on our zones. CJ can recruit, explained in early missions.
- Whole map open from the start; no district gating.
- Contacts are invented characters from the stock pedestrian cast with generated names,
  never real people; editable in the wizard so users can write their own story.
- Missions come from templates filled from the map. First to build: territory takeover
  and one delivery template (deliveries can be dealing, packages and so on).
- Taxi, paramedic, firefighter and vigilante are wanted as in stock, not tied to story.
  How to carry them over (from the user's own script at build time, or rewritten) is
  not yet researched.

## Frame-rate baseline, stock map against Lock Haven (2026-11-27 night, `spikes/29`)

A canned benchmark now exists: `python tools/dev.py py tools/spikes/benchmark.py run
--world stock|lock-haven --copy <game copy>` drives fixed routes (in
`tools/spikes/benchmark_routes.json`) three times, unattended and muted, and writes
average fps, 1% and 0.1% lows, worst frame and run-to-run spread to `local/bench/`. Under
DXVK, three runs each: stock 110 to 123 fps on every route, Lock Haven 82 to 111. The
Lock Haven town (downtown 82, centre 84, residential 92) is 24 to 33 % below the stock
city, while its side town, forest road and motorway are 9 to 10 % below their stock
counterparts. Spread 0.4 to 4.7 % (one disturbed route 8.5 %); no crash. The stock
world runs near a pacing ceiling of the exe (frames come in pairs held to about 16.7
ms), so its numbers understate its headroom. The comparison without DXVK was not
obtained: the game stopped at the intro movie. Details and how to rerun:
`docs/spikes/29-benchmark.md`.

## Owner's decisions of 2026-11-27 morning

All agreed by the owner in one pass (numbers as put to them):

1. Doors up to about 5 m above the street get a switchback stair; higher doors move to
   ground level (was 8 m).
2. A tree that collides with a stair is nudged aside by up to a few metres, dropped only
   if nothing fits.
3. Businesses whose front is blocked by a building get no forecourt: hand edits.
4. Mod garages get the stock mod garage building, as Pay 'n' Spray did.
5. Fetch real land-cover data for the scenic ring instead of inferring forest from slope.
6. Lit upper-storey windows at night: in the lived-in pass.
7. Map edge barrier: a dense tree thicket in woods, a fence in open land.
8. The road-verge notch of reports 74/75 gets a general road-grading rule.
9. Teleport-back margins stay (25 m ground, 150 m air, 1,500 m sea), to be judged in play.
10. Open-sea edges for coast and island maps wait for a coastal test place.
11. A shop matched to a chain but without a working door shows its real name; the stock
    parody brand then always means the shop can be entered.
12. Stop by rule on the minor arm at a major road stays for the North American preset.
13. Speed-limit signs wait for the stock sign search (`docs/research/stock-road-signs.md`).
14. Street-name post cap raised to about 300.
15. Game-drawn exit signs keep the stock navy board.
16. Driving side becomes one map-wide setting when a left-hand test place comes. Done
    2026-12-02 with Cork as the place (`driving_side`, PLAN BL-9e).
17. Deleting single kit objects from the app or MCP comes with the area editor.
18. The climate grid (decision 0012): licence reviewed and the decision accepted by the owner on 2026-11-27.
19. Lock Haven's weather mix is judged in play.
20. Pins live in the override log: accepted.
21. `CLAUDE.md` layout and commands updated (done 2026-11-27).
22. CJK sign fonts: download on demand with consent, like the other add-ons.
23. The large-address flag may be set on the exe of the game COPY only, opt-in. Decision
    0006 needs an amendment to say so. Never the original install.
24. Keep both the library build and the installed copy of a map for now.
25. Ultimate ASI Loader: test in the next game session.
26. Forest spacing of 6 m is confirmed by the owner: "reads as forest but it's still open
    enough to move through". Street detail distance of 120 m still to be judged.
27. Push after the combined build is checked and item 18 is settled.

Also: saving goes on by default once proven safe; the free starter house takes the
cheapest stock room with a wardrobe; no fallback utility poles downtown; back-lot
fences by rule are on. The stock stop-sign and speed-limit question is SETTLED by an exhaustive
visual search of both archives (`docs/research/stock-road-signs.md`, 12,876 of 14,224
textures viewed, every model and all 489 game-drawn sign texts checked): there is no
stock stop sign and no stock speed-limit sign as a placeable object. The STOP picture
exists only on a gate box, two police buildings and the island roadblock barricades;
the only speed picture is an unused "SCHOOL ZONE 15 M.P.H." quarter of the traffic-light
atlas. Stop, yield, one-way, no-entry and speed-limit signs are therefore generated
plates (STOP reuses the stock picture from the user's install at build time). Do not
reopen this without new evidence such as an object id or stock map coordinates.

## First combined build of the overnight work (2026-11-27, `spikes/36`)

Spikes 29 to 35 were built together for the first time (`local/spikes/c36f`, the
harness flags plus `--safe-houses`). The build is deterministic and boots and plays
without a crash. In game:

- **Building pool** at game init: 10,567 of 13,000. The plugin does not raise it.
- **Passes**:
  - exit-sign text;
  - the switchback stair (landing fix) and the pumps (pipeline fix);
  - edge put-backs, fences and closures;
  - walking into the starter house, the wardrobe, a purchase, weather;
  - road and street-name signs;
  - night;
  - kit fences solid.
- **Saving is blocked**: the plugin's user-files redirect does not hold. The game's
  buffer is back on Documents before the first frame, so the save gate stays shut and
  the owner's settings file is still exposed. Documents was unchanged in every run.
- **New visible problems**:
  - motorway traffic queues at the edge closures;
  - fuel pumps on a sidewalk, and a canopy off its pad;
  - a utility pole on a sidewalk;
  - the shopping centre is a blank wall.
- **One fix**: kit fences are now a keep-out for the sign stage, with a test.
- **Product path**: `saearth build` uses the same switches as the harness except a
  25 km ring.

Details, the benchmark and the installed state: `docs/spikes/36-combined-build.md`.

## Owner's decisions of 2026-11-27 midday

- Names in a script the bundled fonts do not cover: use anglicized text for now
  (`name:en`, then `int_name`, then another Latin-script name tag). This replaces
  downloading CJK fonts on demand for the time being.
- Biomes other than temperate (desert first) are wanted soon: default ground, plant
  list, clutter and a building style chosen from the climate class that already picks
  the weather. Not started.
- Order after the current follow-up batch: the owner plays Lock Haven; the app is used
  to build more worlds and its UX is tested; MCP testing; then story and missions.
- Police by zone (owner, 2026-11-27, final): stock behaviour. Main-town zones are city
  level; outlying zones are countryside level, which gives the ranger and sheriff and,
  as in the stock game, no ambulance or fire engine. Data only (spike 40); the plugin
  hook that was briefly planned is withdrawn.
- Wooded map edges: no wooden fence where the edge thicket is planted (owner).

## Owner's play-test of 2026-11-27 afternoon (build d41c)

- Generated road signs on posts (street names, stop, speed limit and the rest) must be
  knock-over objects like stock lamp posts; utility poles stay solid like trees.
  In work (spike 44).
- Sign posts and plate backs are flat white and jarring: stock metal texture and
  proper day/night shading wanted (in spike 44).
- Unsignalled four-way junctions have no stop signs and traffic jams up there (owner:
  not a big deal). To look into: stop signs inferred where none are mapped, and whether
  the path data can give cars a give-way pattern without a traffic light.
- Utility poles look good (owner). Next detail pass: cables strung between the poles,
  ending at realistic termination points (down into the ground at the end of a run,
  service drops to buildings). See docs/research/lived-in-kit.md steps 3 and 4.
- All-way stops: use the traffic-light timing without a light object (owner's
  decision); inferred stop signs where none are mapped. In work (spike 45).
- Confirmed by the owner in play on d41c: the weather works and feels right; the far
  forest looks much better; at a wooded map edge on foot (after crashing a plane in
  the trees) the guard holds and he cannot fall off the map. Speed-limit boards look
  odd (F8 report to come).
- Wooded map edge, owner's verdict in play: the thicket hides the edge, no fence is
  needed, and the invisible wall stopping you short of the rim makes it read as a
  drop-off into endless dense forest. Keep as built. Flat or open places are untested.
- Crash when redefining controls in the options menu (owner, in play on d41c). Not
  yet reproduced; the logs were overwritten by the next launch. To reproduce with a
  map active and with none, and with the user-folder redirect in mind (the settings
  file is written from that menu).
- Far forest on the hills, owner in play on d41c: "very convincing"; the real clear-cut
  patterns show (from the ring's mapped land cover, decision 0013) and the flickering
  is gone. Keep as built.
- F8 reports 95-112 (owner, d41c), as he explained them: 95 one-way plate reads "WAY";
  96-97 floating graffiti in Hoberman Park; 98 four-way jam; 99 speed-limit board looks
  fake (huge, low, tiny number); 100-103 doors and shopfronts glow flat orange at dusk;
  104 stair across a shop front whose door is at ground level; 105 reference picture
  of the wooded edge (keep); 106 guard rail blocks a Pay 'n' Spray entrance; 107 and
  112 big stores and the hospital as plain blocks (partly hand-edit territory); 108
  exit board blank glowing white at night; 109-111 fuel station with a huge blank grey
  box, nothing like a fuel station. In work (spike 47).
- Larger than 6 x 6 km (owner, 2026-11-27): wanted as an experiment, later. Decided:
  no scale shrinking ("too janky"); the only route is extending the engine's world
  grids in the plugin, with a research pass first. Not started.
  Order (owner): after the full gameplay loop is built and other biomes are tested.
- Redefine Controls crash (2026-11-27): caused by the owner's own widescreen ASI, not by
  this project (docs/spikes/48). Owner: no action here; he will look into it himself
  against the base game. Closed for us.
- Safe-house garages (owner, 2026-11-27): prefer mapped garages and carports built as
  real enterable garages with the stock garage box inside; the marked pad is only the
  fallback. Not urgent, but the work has to be done. In work with spike 46.
  Not every safe house can have a garage: the tool shows per house whether a garage is
  supported (and why not) and lets the user choose, as a customization (owner).
- Safe-house garages, owner's decision (2026-11-27): a garage may be a small detached
  outbuilding beside the house, OR a clearly marked pad on a driveway, alley or street
  (as GTA IV does). He will judge the pad by feel in play.
  Follow-up (owner): a deleted car is not acceptable as the normal case. Avoid the pad
  where possible (outbuilding garages first; pad only as the last resort), and the
  tool must flag pad garages to the user with the risk stated.
- Map data downloads are not production-ready (owner agreed, 2026-11-27): the public
  OSM query service is busy too often and is not meant for an app's traffic. Staged
  for tonight: (1) combine the roughly 15 queries per map into two or three; (2)
  Overture Maps cloud files as the main source for buildings, roads, places and land
  cover, the public service as fallback, with a licence note like decisions 0012 and
  0013. Care: changing the queries must not throw away the caches of maps already
  downloaded.
- Farmland (owner, 2026-11-27, seeing Rural Test): southern PA reads as
  different from central PA already, but open land needs farmland character like the
  stock Red County: crop-field ground, barns, silos, field fences, hay bales, farm
  tracks. To do with the biome work (ground, plants, clutter and building style chosen
  from land cover and climate), not before.
- Priority (owner, 2026-11-27 evening): gameplay next, ahead of biomes and farmland.
  First steps per docs/research/gameplay-loop-plan.md: shared mission groundwork in
  our script, the firefighter job lifted from the user's own script as the first proof,
  then territory takeover and one delivery template, the opening and tutorial.
- Rural Test, owner in play (2026-11-27 evening): works well, Lock Haven
  works better. Too few trees where there should be woods (to investigate: woods not
  mapped as areas in the map data, versus our forest rule or plant budget); farmland
  missing (noted). Sound effects sometimes drop out while music keeps playing: he has
  seen this on the stock game on this machine too, so probably not ours; to check
  cheaply whether our maps make it more likely.
- Rural Test: a whole big-box store building is missing (owner, in play). It is
  in the map data (a 24/7 pick "stands in a mapped building" at game position
  (1076, 2620)), so the build dropped it: 376 buildings were dropped on this map and
  the log does not say why for each. To find the cause and to make every dropped
  building a finding with its reason.
- Bellefonte, owner in play (2026-11-27 evening): "almost as good as Lock Haven; we
  definitely nailed this region", dense trees and mountains work very well. Faults
  (F8 filed): a church that stands partly on a hill, with a view under it; the same
  fault as the Ammu-Nation in the rural test town (reports 113-114): a stock stand-in model on
  sloping ground with nothing beneath it; floating water patches near a corner of the
  map.
- SilentPatch (owner, 2026-11-27): add it to the app's Setup as a recommended add-on
  (it fixes the stock car-explosion crash, which ended two of his sessions today, and
  many other stock bugs). Licence note needed like the other add-ons.
- Cochem, owner in play (2026-11-27 evening): "very cool", works well. Faults (F8
  filed): a Pay 'n' Spray that is invisible, placed at the side of a narrow road (it
  could sit further back; that road looks like a main road that should be two lanes);
  a giant, jarring pit with the highway running through it (to check: a mapped tunnel
  built as an open cutting, versus real relief); the stock safe-house porch column
  blocks the steps (same on the Lock Haven safe house, minor). One F8 is a reference
  picture of very nice scenery on a hilltop.
- Kiruna, owner in play (2026-11-27 evening): "cool", no other major issues; a new game
  starts CJ inside a giant building (the start point is the map centre with no check:
  must be outdoors, ideally at the starter safe house); the session ended with the
  car-explosion crash again (third session of three). Flat, wooded, lake country works
  as a GTA map; "rural temperate maps seem to do OK".
- Rural Test is the weakest map so far (owner, 2026-11-27 night): far too
  few trees (field and road edges should be bordered by dense trees as on Bellefonte),
  random water patches, missing farmland and structures. He needs to know whether it
  is missing map data (then hand or agent edits) or our rules. Diagnosis in work
  (spike 52).
- App UI (owner): choosing a map in the library and running it from Build / In the
  Game feels disjointed. To be reworked by the coordinator directly, not delegated.
- SilentPatchSA 1.1 build 34.1 installed in the game copy at his request for the
  explosion crash. It also changes how the user-files folder is found, which is the
  routine our plugin replaces: saving and the settings file location must be
  re-checked with both loaded.
- With SilentPatch the owner sees a huge frame-rate increase (2026-11-27 night, by eye).
  All benchmark numbers so far (spike 29 baselines, c36f, d41c) were taken without it:
  re-run stock and our maps with it before comparing anything again.
- Farm feel (owner, Rural Test): pasture and field fences are missing, and with them
  the distinctive look of farms (no animals is fine). Belongs with the farmland work:
  fences along pasture and field boundaries by rule, since farm fences are rarely
  mapped.
- SilentPatch confirmed by the owner in play (2026-11-27 night): cars can be blown up
  without the crash. So SilentPatch is the fix; the plugin's own shadow workaround
  (commit fe100d4, which also stalled the game at start-up) is to be removed from the
  plugin source, not shipped.
- Owner's decisions, 2026-11-27 night: (1) satellite land cover inside the core is
  accepted (trees and farmland where the map data has no area); (2) SilentPatch is a
  default add-on in Setup, skippable; (3) stand-ins are allowed for gun shops (hospital
  and police stay strict); (4) disused railways are drawn as disused track with no
  trains, for the lived-in look. Also tonight: scaffold basic biome work and get
  farmland and the missing trees in, so Rural Test improves. Gameplay stays the main
  focus after that. His observation: not every place makes an interesting sandbox map; flat farm
  country is not, and more detail will help.
- Plan for 2026-11-28 (owner): test MCP hand edits for final map polish on Lock Haven
  (the candidates he named: the university campus, the Rec Center as the gym, building
  signs, the big stores and hospital), then build the first missions for Lock Haven.

## Owner's decisions of 2026-11-28 morning (after the night's work, v0.6.0)

1. Field fences must be smashable (knock-over), not solid.
2. Collectibles count toward a map's completion total as in the stock game.
3. Real shops win over stand-ins for every service: agreed.
4. A car blocking a garage entrance from outside: leave the stock behaviour for now.
5. Contacts show a radar blip only when they have a mission, as in the stock game.
6. Overture as the main data source (decision 0014): accepted.
Also: the dust cloud in aerial pictures is the game's own cloud effect, nothing to fix;
York's dropped buildings are probably at the map edge, he will judge by feel.
- Field fences (owner, 2026-11-28): stock fences are supposed to stop a car; use the
  stock Red County fence with its stock behaviour and do not tune further ("not worth
  nitpicking on").
