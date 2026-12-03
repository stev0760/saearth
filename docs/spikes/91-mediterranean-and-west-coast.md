# Spike 91: the mediterranean biome and the US West Coast locale (tasks BL-11, BL-6)

Session D of the biome and locale sessions (`docs/PLAN.md`, 2026-12-03). Two pieces:

- **BL-11, the mediterranean biome** for the dry-summer classes Csa, Csb and Csc, from
  the stock game's own Californian palette, with wet and dry places of those classes
  told apart by land cover (Astoria, Oregon, is Csb and wet; San Luis Obispo,
  California, is Csb and dry).
- **BL-6, the US West Coast and Pacific Northwest locale** (`us-west`, regions US-CA,
  US-OR, US-WA) with a preset from San Fierro's palette, and a second preset for the
  mediterranean biome there.

Words used, as in spike 65: **measured** (counted from data, build files, logs or
offline scripts), **rendered** (offline pictures of the map's own models, no game),
**inferred** (my reading, not checked). Nothing here was seen in game: the game was not
started in this session; the shot lists at the end are for the coordinator.

Everything was built in a private library inside the session's worktree
(`local/lib-d/`), from a frozen worktree at the commit (`local/build-wt/`). Contact
sheets, renders and logs are in `local/spikes/bl11-med/` there (local only: they show
stock textures).

## 1. Wet and dry dry-summer places: the land-cover split (measured)

The climate class cannot tell Astoria from San Luis Obispo: both are Csb at their
centres (`koppen_class`, the grid the weather already uses). The land cover can.

**What was measured.** The cached ESA WorldCover of each map's 6 km core, read with the
build's own land-cover code (`cached.core_land_cover`, `landcover.core_layer`), every
10 m cell of the core (360,000), mapped land use or not. Open land is every cell that
is not water, built-up or no data. Script: `local/spikes/bl11-med/cover.py`. Besides
the two test towns, three dry Csa test places of `docs/test-places.md` (Nafplio,
Chefchaouen, Mardin) had only their land cover downloaded (0.3 MB each, no other data,
no build) to see where real Mediterranean towns fall.

| Place | Class | Open land of the core | Trees | Grass | Shrub | Crop | Bare |
|---|---|---|---|---|---|---|---|
| Astoria, OR | Csb | 30.7 % (62.2 % is water) | **84.6 %** | 13.6 % | 0.0 % | 0.0 % | 0.5 % |
| San Luis Obispo, CA | Csb | 65.1 % (34.3 % built) | **31.6 %** | 60.5 % | 4.5 % | 1.9 % | 1.4 % |
| Nafplio, Greece | Csa | 45.2 % (46.0 % water) | **29.5 %** | 37.8 % | 22.0 % | 8.6 % | 0.9 % |
| Chefchaouen, Morocco | Csa | 93.0 % | **24.2 %** | 55.0 % | 14.8 % | 5.4 % | 0.6 % |
| Mardin, Turkey | Csa | 78.3 % (21.7 % built) | **3.9 %** | 86.9 % | 1.2 % | 4.0 % | 4.1 % |

Shares of trees, grass and so on are of the open land. Nafplio's trees are mostly olive
groves, which WorldCover counts as tree cover (inferred from the place).

How stable the figure is inside a core (trees on the open land by distance from the
centre):

| Place | 0 to 1 km | 1 to 2 km | 2 to 3 km | beyond 3 km |
|---|---|---|---|---|
| Astoria | 85.7 % | 87.2 % | 78.0 % | 93.4 % |
| San Luis Obispo | **86.6 %** | 43.9 % | 25.0 % | 26.0 % |
| Nafplio | 25.4 % | 27.9 % | 30.0 % | 31.0 % |
| Chefchaouen | 35.9 % | 22.7 % | 20.6 % | 30.7 % |
| Mardin | 18.2 % | 4.7 % | 2.8 % | 1.6 % |

San Luis Obispo's first kilometre is 86.6 % trees: in a town, once the built-up cells
are taken out, what is left is mostly the canopy of street and garden trees. Over the
whole 6 km core the town is only a part, and the figure is the hills'. Every map's core
is 6 km today (`coords.CORE_HALF_M`, fixed; recipes carry `core_km` 6.0); a smaller core
centred on a town would read a dry town as wet. Said plainly as a limit of the rule.

**The split.** The dry places measure 3.9 to 31.6 % trees, the one wet place 84.6 %.
The limit is the midpoint between Astoria and the highest dry place:
(84.6 + 31.6) / 2 = 58.1, so **58 %**. There is only one wet sample, so the limit is
not tuned on wet places; the gap it sits in is wide (31.6 to 84.6), and the grass share
gives the same split on all five places (Astoria 13.6 % grass, the dry places 37.8 to
86.9 %). Places to expect near the limit, not measured: green Csb coasts with farmland
between woods (Galicia, northern Portugal, inferred).

**The rule in data.** A new key on the biome line, `wooded=<share>:<biome>`
(`data/biomes/biomes.txt`, its header; `saearth.generate.biome`):

    biome mediterranean climates=Csa,Csb,Csc preset=us-california-town tested=no wooded=0.58:temperate

A map whose climate's biome has the key reads its land cover once (`farmglue.
wooded_share`, the same cells and denominator as the measurement above) and takes the
other biome at or above the share. A map with no land cover takes the other biome too,
so it keeps the look it had before this biome existed. A recipe or the app that names a
biome skips the rule. Maps of every other class never read the land cover for this
(tested). The build log's biome line carries the numbers, for example:

    biome: temperate (climate class Csb; open land 84.6% wooded (110412 cells of 10 m), at or over the mediterranean biome's wooded limit 58%: a wet place, temperate); ...

**Weather (CO-9; not changed).** The weather is still chosen by the climate class alone
(`data/weather/profiles.txt`: every Cs class takes `mediterranean`, sunny 72 of 100). The
split would let a wet Cs place take another profile: Astoria, a wet place within 30 km
of the open sea, would fit the Cfb coastal profile `maritime` (sunny 32, cloudy 36,
rain 22, fog 8), and San Luis Obispo would keep `mediterranean`. Whether to do that is
the owner's call (PLAN CO-9); nothing in the weather table was touched.

## 2. The mediterranean biome (looks chosen from contact sheets)

**Where the stock Californian palette is.** Read from the catalog (which stock models
use which textures; `local/spikes/bl11-med/texfind.py`): the Los Santos hills
(`LAhills.ide`) are drawn with `desgreengrass` (35 models), `desertgravelgrass256` (25),
`desertstones256` (23), `desertgryard256` (13), `cs_rockdetail2` (11), `grassdead1` (9)
and the `sw_rockgrass*` blends; Red County (`countrye.ide`) with the same set
(`desgreengrass` 111 models, `desertstones256` 29, `cw2_mountrock` 44).

**Contact sheets** of 25 ground candidates from the user's install, then the finalists
tiled 3 by 3 (`sheet_ground1.png`, `sheet_ground2_tiled.png`), with spike 83's
whole-tile check (top-to-bottom drift, seams against the inside). Rejected as blends
(one ground fading into another; drift 13 to 103 one way or the other): `desgreengrassmix`,
`desertgravelgrass256`, `sw_rockgrassb1`, `sw_rockgrassb2`, `sw_rockgrass1`,
`sw_stonesgrass`, `grassbrn2rockbrng` (drift 13.4 but plainly grass over rock on the
sheet), `desmudgrass`, `newrockgrass_sfw`, `sw_sandgrass`. Rejected as green:
`desgreengrass`, `grass_128hv`, `grassdeep256`, `grassshort2long256`.

| Ground | Look (stock texture) | SA surface | Why |
|---|---|---|---|
| open ground (no land use) | `desert_grass` (`grassdeadbrn256`, already a look) | GRASS_SHORT_DRY | golden summer grass with green flecks, whole-tile (drift 1.0), a full mip chain; `grassdead1` is the same gold but has no mip chain |
| land cover grassland | `desert_grass` 3, `desert_grass` 1 | GRASS_SHORT_DRY, P_GRASS_DRY | the golden hills; a quarter also grows tall grass, flowers and rubble |
| land cover shrub (chaparral) | stock `scrub` | P_BUSHY | the stock bushes; the stand trees of the preset's scrub area stay |
| land cover bare | `dry_stones` (`desertstones256`, new) | DIRT | stony brown dirt of the Los Santos hills, whole-tile (drift 1.9) |
| land cover cropland | `field_stubble` (`grassdead1`) | GRASS_SHORT_DRY | dry stubble where no field is laid out |
| land cover wetland | stock `field_pasture` | GRASS_LONG_LUSH | green marsh grass |
| fields | crop rows, ploughed earth and stubble; golden pasture and meadow; green orchards | CORNFIELD, DIRT, GRASS_SHORT_DRY, GRASS_LONG_LUSH | the Red County farmland looks, dried |
| field edges | rail fences on pasture, a third of crop and meadow sides; no hedges; an oak every 18 m on a tenth of crop sides | | Californian ranch land (inferred) |
| woods | the preset's `broadleaved` mix | | oak woodland |
| lawns, parks, mapped scrub, steep rock | stock | stock | irrigated lawns stay green (GTA first); the stock rock is Red County's |

Eight look and surface pairs, the most a biome may have. Every surface is one the plant
budget already counts (`plantbudget.SCATTER`). GRASS_SHORT_DRY grows the stock
dry-grass plants (plants.dat slot 1, the slot of the desert's dry grass; read from the
file, not seen in game). The street and park props stay the temperate ones (elms, the
Beverly Hills tree); palms in Californian streets would need a props region of their
own (`props.REGIONS`), not done.

## 3. The US West Coast locale and its two presets

**The locale line** (`data/locales/locales.txt`, its own block after `us`):

    locale us-west regions=US-CA,US-OR,US-WA preset=us-west-coast-town arid=sw-us-desert-town mediterranean=us-california-town

Region lines win over the country line, so every other state keeps `us`. Desert
California and the dry east of Oregon and Washington (the arid biome, BWh, BWk, BSh,
BSk) keep the desert town. The wet coast and everything temperate or boreal in the three
states take `us-west-coast-town`.

**Which preset for the mediterranean biome: another one.** The map data says little:
of 2,178 tagged buildings in Astoria's building details, 3 have a material and 94 an
architecture tag (craftsman 20, queen_anne 19, colonial_revival 14, italianate 5,
bungalow 4: wooden houses); of 16,546 in San Luis Obispo's, 13 have a material
(plaster 10, brick 3), 34 a roof shape (flat 19, gabled 13), 10 a roof colour (all
maroon) and 438 are `static_caravan` (`local/spikes/bl11-med/btags.py`; measured). That
little points the same way as the places themselves (inferred, from the towns as they
are): Astoria is painted wooden Victorians and Craftsman houses on a wooded hill; San
Luis Obispo is stucco ranch houses, Spanish-revival houses and a mission, with low tile
roofs. The Pacific Northwest preset would put painted Victorian siding on a Californian
ranch town. So the mediterranean biome on the West Coast takes its own preset,
`us-california-town`, from the same stock palette's Californian half (Los Santos's
stucco and the San Fierro presidio).

**New stock looks** (`data/textures/stock-looks.txt`, "West Coast buildings"), each seen
on a contact sheet of the user's install (`sheet_vic.png`, `sheet_vic2.png`,
`sheet_sf2.png`, `sheet_la.png`, `sheet_glass.png`), with the stock models' own repeat
measured (metres per texture repeat on the models that use it, `uvscale.py`) and the
glass panes on a 5 % grid:

| Look | Stock texture (TXD) | Kind | Stock repeat |
|---|---|---|---|
| `wall_vic_siding` | `gz_vic2c` (vict_sfw) | plain lap siding, pale grey | 6.1 x 6.4 m; drawn 2.0 m (boards about 0.17 m) |
| `sheet_vic` | `gz_vic2b` (vict_sfw) | siding with a dark-framed sash window | 3.1 x 5.7 m |
| `sheet_vic_trim` | `gz_vic5d` (vict_sfw) | siding with a white-trimmed sash window | 3.7 x 5.6 m |
| `sheet_vic_tall` | `gz_vic4b` (slapart01sfe) | siding with a tall three-pane window | 8.1 x 7.2 m |
| `door_vic` | `gz_vicdoor2` (sfvictorian) | front door with its transom | 1.9 x 4.0 m |
| `garage_vic` | `gz_vicdoor1` (sfvictorian) | paneled garage door | 4.4 x 4.0 m |
| `wall_plaster_white` | `sl_whitewood01` (presidio01_sfn) | plain white plaster | 2.0 m |
| `sheet_presidio` | `sl_preswin06` (presidio01_sfn) | white plaster with a multi-pane window | 3.4 x 3.7 m |
| `sheet_presidio_pair` | `sl_preswin04` (presidio01_sfn) | the same with two windows | 3.4 x 3.8 m |
| `door_spanish` | `sl_presdoor02` (presidio01_sfn) | a door behind an iron grille | 1.5 x 2.6 m |
| `roof_shake` | `rooftiles1` (cw_motel1) | grey-brown wood shakes | 3.9 x 2.8 m |

A sheet is drawn one bay wide and one 3 m storey tall (`facades.NOMINAL_STOREY_M`); the
stock rows draw the Victorian sheets about 5.6 m tall, so their boards and windows come
out shorter than in San Fierro (a window about 1.1 by 1.3 to 1.6 m). The Victorian and
presidio pictures are pale grey; the presets' tints give the paint.

**Gaps of the stock set, named plainly.**
- San Fierro's coloured apartment fronts (`ws_apartmentred1`, `ws_apartmentblue1`,
  `ws_apartmentmint1` and the rest) are each four or five storeys and several bays in one
  picture; the facade rule draws a sheet one bay by one storey, so they cannot be used
  without a new rule (a multi-storey sheet).
- The box-house doors (`ws_painted_doors1..3`) hold two doors in one picture; no single
  door can be taken from them.
- The ornate bay window `gz_vic5c` would be squashed to half its height in a 3 m storey.
- No cedar-shingle wall (the Craftsman house of the Pacific Northwest) was found.

**`us-west-coast-town`** (Astoria): houses in San Fierro's painted lap siding (three
sheets, ten paint tints: sky blue, sage, mustard, dusty rose, teal, slate, cream, white,
butter yellow) with the Victorian front door and garage door, a little white clapboard;
no brick houses; pitch 35 degrees, 0.6 m eaves, dark shingles and cedar shakes, porches
on half, chimneys on 0.3. Downtown: the Chinatown brick and stone sheets and painted
stucco with wooden shopfronts. Industry adds weathered boards (the canneries). Woods:
spruce and pine lead (`forest default mixed` = spruce 4, pine 2, ash 1.5, hazel 1),
taller conifers (spruce 20 to 32 m), broadleaves for alder and maple. Bridges, streets,
signs, businesses, the kit and road signs as the north-eastern preset (US practice).

**`us-california-town`** (San Luis Obispo): stucco ranch houses in eight pale tints,
white Spanish-revival (presidio) houses with the grille door, Los Santos's Spanish
stucco sheet, board-sided and stone ranch houses, a few Victorians for the old town;
one storey (`storeys=1`, after the first build, section 5), pitch 22 degrees, 0.6 m
eaves, clay tile on a third, porches on 0.15. Downtown: painted stucco shopfronts,
presidio fronts, the brick and stone sheets. Churches: the mission (plain white plaster
with the church door, clay roof, steeple). Woods: oak woodland (`forest default broadleaved` =
oak 5, hazel 2, elm 1, ash 1; oaks 8 to 15 m, wide), 9 m spacing. Back-yard board fences
round a quarter of the houses.

## 4. Maps outside the scope are unchanged

What decides a map's biome and building preset, tested in `engine/tests/test_west_coast.py`
against the shipped files and against the same files with this session's lines taken
out (the mediterranean biome's lines, the `us-west` locale line), so the tests keep
proving "as before" when other sessions add their own lines:

- every Koeppen class except Csa, Csb and Csc (28 classes, and no class) takes the same
  biome as before, and none of those biomes has a wooded rule; `choose_biome` never
  calls the land-cover reader for them, and its log line keeps its old form;
- the building preset for the temperate, arid and boreal biomes is the same as before
  for Pennsylvania, Rhineland-Palatinate, Cork, Wales, Norrbotten, Murmansk, New Mexico,
  Nevada, Arizona, Colorado, the US without a region and no country at all; Lock Haven's
  (US-PA, temperate) is `ne-us-small-town`;
- the test places' centres have the classes the table expects (Lock Haven Dfa, Cochem
  Cfb, Cork Cfb, Kiruna Dfc, Astoria Csb, San Luis Obispo Csb).

The new looks, presets and biome lines are read only when a map chooses them: every
stage that reads the look table gathers only the looks it needs (`texturing`,
`facades`, `forest`, `bizfronts`, `garagepads`, `roadsignglue`; read in the code, not
built). Nothing in the output hashes the repository's `data` folder: the build
fingerprint (`houses.fingerprint`) and the manifest's `output_sha256` hash the output
files, and the manifest's input reads are the downloaded map data. The `data` folder is
hashed only into the stored world's key (`stages.code_digest`, in `build/stages/`, a
cache outside `build/out/`), so any map's next build without `--full` recomputes its
world once; its output should not change (read in the code). Lock Haven was not built
in this session (its library is not in this session's copy); the byte-for-byte build
at merge is the coordinator's.

What does change, on purpose: every Cs map (its biome, unless its land cover makes it a
wet place or is not downloaded), and every map in California, Oregon or Washington (its
building preset and woods).

## 5. Builds (measured from each build's own log and manifest)

Built with `--full` from a frozen worktree (generator 25), in the session's private
library: Astoria and the first San Luis Obispo build at commit 4d2a2c2, the second San
Luis Obispo build at 19d633e (the Californian preset's one-storey houses and plain
mission walls). Nothing Astoria reads changed between the two commits (the other change
is the wording of a log line for a dry-summer map without land cover).

**Astoria** (copied from `local/spikes/coast/library`, built there at generator 21; its
country source downloaded again into the copy, `maps fetch astoria-or --only country`).
23 min 40 s.

    biome: temperate (climate class Csb; open land 84.6% wooded (110412 cells of 10 m), at or over the mediterranean biome's wooded limit 58%: a wet place, temperate); preset ne-us-small-town (only without a locale); farmland rules
    country: US, region US-OR (Astoria) (Overture division areas)
    locale: us-west
    building preset: us-west-coast-town (the us-west locale's preset)

Manifest: `building_preset` us-west-coast-town, chosen by "the us-west locale's preset";
`country` US, US-OR, locale us-west. Against the generator 21 build of the same data
(its log kept as `astoria-gen21.build-log.jsonl`):

| | generator 21 (north-eastern preset) | this build |
|---|---|---|
| ground surfaces | FIELD 3.6 %, URBAN_GRASS 4.0 %, WOOD 13.2 %, ROCK 0.4 %, PAVED 1.7 %, FIELD_4 1.2 % | the same but PAVED 1.6 % (the ground is unchanged; the 0.1 is from generators 22 to 25, inferred) |
| stand trees | 148,175 (the same 187,653 candidates) | 148,175, the same places |
| stand kinds | oak 46,535, elm 30,857, ash 23,502, hazel 16,517, spruce 16,821, pine 15,916 (22 % conifer) | spruce 70,461, pine 35,119, ash 25,898, hazel 18,636, elm 23, oak 11 (71 % conifer) |
| buildings | 4,150 (95 dropped) | 4,149 (96 dropped) |
| facades | 113 looks, 93 textures | 118 looks, 96 textures (the Victorian siding, sheets, door and garage door, cedar shakes in use) |

The one building more dropped was not looked into.

**San Luis Obispo** (new in the private library at 35.283, -120.660, core 6 km, ring 25
km, map data by the default; downloaded from the public services, three sources needed
two retries while the servers were busy; the service and pickup scans run before the
build). First build 34 min, second 29 min 32 s; the log lines below are the second's
and the first's alike.

    biome: mediterranean (climate class Csb; open land 31.6% wooded (234283 cells of 10 m), under the mediterranean biome's wooded limit 58%); preset us-california-town (only without a locale); farmland rules; NOT tested in game
    country: US, region US-CA (Downtown) (Overture division areas)
    locale: us-west
    building preset: us-california-town (the us-west locale's preset for the mediterranean biome)
    weather: profile mediterranean (default); 64-hour cycle: sunny 45, cloudy 8, rain 5, fog 4, storm 2

- Surfaces: FIELD 3.9 % (golden open ground), FIELD_4 14.4 % (golden grassland and
  pasture, GRASS_SHORT_DRY), SCRUB 10.8 %, URBAN_GRASS 9.7 %, PARK_GRASS 10.7 %, the
  other field and cover slots 0.1 to 1.0 % each; plant budget at most 212 scatter
  faces in a 100 m disc (256 slots).
- Farmland: 74 fields (32 pastures and 4 crop fields from the land cover, 15 crop
  fields, 20 orchards and 3 meadows mapped), 4.8 km2.
- Stand trees: 31,599 at 9 m (oak 16,911, hazel 6,998, ash 3,399, elm 3,275, pine 161),
  all with trunk collision; the land cover added 225 unmapped wood areas and 18
  unmapped scrub areas.
- Buildings: 15,717 (1,062 dropped); facades 138 looks, 119 textures (88 composed, 31
  stock). Model triangles 960,687 in the first build, 838,911 in the second (one-storey
  houses).
- Roofs (both builds the same): clay tile 3,063, brown shingle 2,303, grey shingle
  1,735, dark shingle 716, metal 242, flat 7,658. So **about half the buildings have a
  flat roof**, houses among them: the first build's renders showed ordinary suburban
  houses (a street of 75 houses of median 220 m2 at about (-2300, -2500)) as flat-roofed
  boxes, two storeys high (`renders-slo-build1/slo_suburb.png`). The storeys come from
  the house rule (two storeys over 70 m2), fixed in the preset with `storeys=1` for the
  second build (`slo_suburb.png`: one-storey ranch houses). The flat roofs come from the
  general roof rule: a pitched roof only on a footprint that fills at least 80 % of its
  rectangle (`ROOF_FILL_MIN`), and Californian ranch houses with their garages are L
  shapes. Not changed (it is a rule for every map); clay and shingle roofs are on the
  rectangular half.
- The mission (one OSM outline of 3,730 m2 round a courtyard, class church) is drawn as
  a 12 m flat-roofed block with rows of windows round the courtyard and a plain white
  tower with a clay spire (`slo_mission3.png`): the church rule on a large outline, as
  with Cork's cathedral (PR-3). The windows are from a church facade picked by the
  hash, most likely the white clapboard one (inferred from the picture). Not changed.
- The cell first picked for houses, at (1300, -2500), turned out to be 141 small houses
  (median 83 m2) with a clubhouse and mobile homes near by, drawn as rows of flat
  boxes (`renders-slo-build1/slo_houses.png`); it is not in the shot list.

**Renders** (offline, `local/spikes/bl11-med/render_street.py`, the software rasteriser
of spike 65; leaf cards are drawn without their alpha, so trees look like dark cards;
stock props are not drawn), all in `local/spikes/bl11-med/`:

- Astoria, before and after from the same cameras: `ast_before_houses.png` /
  `ast_after_houses.png`, `ast_before_low.png` / `ast_after_low.png` (pale clapboard and
  red-brick houses become lap siding in sky blue, sage, dusty rose, teal and mustard; no
  brick houses), `ast_before_downtown.png` / `ast_after_downtown.png` (brick blocks with
  painted stucco and wooden shopfronts), `ast_before_hill.png` / `ast_after_hill.png`,
  `ast_after_woods.png` (tall conifer trunks).
- San Luis Obispo, second build: `slo_suburb.png` (one-storey stucco and board ranch
  houses in pale tints, mostly flat roofs, a few clay and shingle roofs),
  `slo_downtown.png` (stucco and Spanish-revival fronts, brick, clay-red spires),
  `slo_mission3.png` (the mission block, above), `slo_mission2.png` (low clay-tile and
  shingle houses of the old town beyond it), `slo_grass.png` (golden hills, rail
  fences, crop rows, oaks), `slo_chaparral.png` (golden hills with oaks and shrubby
  trees), `slo_grass_low.png`, `slo_woods.png`, `slo_houses.png` (the small-house cell).
  The first build's renders are in `renders-slo-build1/`.

**Shot lists for the coordinator** (`tools/spikes/run_unattended.py --shots`; map
coordinates; z read from the build's own models at each spot; the first view waits
longer). Astoria:

    hud 0
    clock 12
    weather 0
    houses_oblique 180.0 -620.0 128.6 300.0 -500.0 68.5 9000
    houses_low 220.0 -560.0 99.5 330.0 -470.0 81.9 4000
    downtown 0.0 -40.0 30.1 150.0 120.0 8.8 4000
    hill_houses -1800.0 -500.0 118.2 -1950.0 -900.0 9.0 4000
    conifers 560.0 -760.0 130.7 700.0 -900.0 108.7 5000

San Luis Obispo:

    hud 0
    clock 12
    weather 0
    suburb -2400.0 -2620.0 70.8 -2300.0 -2500.0 34.0 9000
    downtown -620.0 -620.0 88.0 -450.0 -400.0 64.2 4000
    mission_block -405.0 -150.0 99.9 -405.0 -250.0 70.1 4000
    old_town -360.0 -300.0 108.4 -405.0 -243.0 70.2 4000
    golden_hills -1150.0 -950.0 88.8 -1300.0 -1200.0 55.3 5000
    grass_low -1300.0 -1200.0 64.0 -1240.0 -1150.0 62.0 5000
    chaparral -2100.0 -50.0 380.8 -2300.0 -200.0 212.7 5000
    oak_woods 2150.0 750.0 230.6 2300.0 900.0 132.6 5000

What to look for: the golden grass and its plants up close (`grass_low`), the bushes
on chaparral, the oak woods' leaf masses, the one-storey ranch houses (`suburb`) and
the mission block (`mission_block`); in Astoria the siding and paint at the houses and
the conifer woods on the ridge. `old_town` looks over the mission block at the old
town's pitched roofs.

## 6. Not done, not proven

- **Nothing was seen in game.** The ground, plants, woods and houses of both maps are
  only rendered offline; the shot lists below are for the coordinator. In particular
  not seen: whether GRASS_SHORT_DRY's plants read golden, how P_BUSHY's bushes look on
  chaparral, whether the squashed Victorian sheets read well at street level.
- **The split rests on one wet sample** (Astoria). A green Csb place with more farmland
  between its woods (Galicia, northern Portugal, inferred) could fall under 58 % and
  take the golden look.
- **A smaller core** centred on a town would read a dry town as wet (San Luis Obispo's
  first kilometre is 86.6 % trees on its open land). Every core is 6 km today.
- **Weather** (CO-9) unchanged: Astoria still gets the `mediterranean` profile; what the
  split could mean for it is in section 1, the decision is the owner's.
- **Callers other than the build.** `choose_biome` reads the land cover only when it is
  given the library, frame and extent. The build passes them, and since the merge of
  main into this branch so does the app's automatic biome (`mapstyle.automatic_biome`,
  BL-3; tested with a stand-in land cover, not clicked in the app). Any later caller
  without them gets temperate for a Cs map.
- **About half of San Luis Obispo's buildings have flat roofs**, many houses among them:
  the general roof rule gives a pitched roof only to a footprint that fills 80 % of its
  rectangle, and ranch houses with their garages are L shapes. A rule for every map,
  not changed here (section 5).
- **The mission** is a 12 m flat block with rows of windows round its courtyard (the
  church rule on one large outline, as Cork's cathedral; section 5). Not changed.
- **Street and park props** of the mediterranean biome are the temperate ones (no palms).
- **Stock gaps** named in section 3: the multi-storey San Fierro apartment fronts, the
  two-door pictures, the ornate bay window, a cedar-shingle wall.
- **Lock Haven** not built here; its byte-for-byte check is the coordinator's at merge.
- **GENERATOR_VERSION** not changed (the coordinator's); generated output changes for
  every Cs map and every map in California, Oregon and Washington.
