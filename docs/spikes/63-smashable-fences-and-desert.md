# Spike 63: smashable field fences, and the first desert map

Date: 2026-11-28. **Offline only.** No game was launched; nothing in `local/work-copy`
was touched; the owner's library (`local/library`) was only read. Builds and data are in
the private library `local/spikes/b63/library`; scripts, renders and logs are in
`local/spikes/b63/`. Nothing here has been seen in game.

Words used:
- **measured**: counted from build files, logs or offline scripts;
- **inferred**: my reading, not checked in game.

The owner's verdict on spike 57's fields (this morning) was "Smashable fences!". Part A
makes the field fences knock-over objects. Part B builds the first desert map, Socorro,
New Mexico, and tunes the arid biome on it.

## A. Smashable field fences

### Answer in short

- **Pieces.** Field fences are now stock knock-over ranch-fence pieces
  (`DYN_F_R_WOOD_1b` and `DYN_F_R_WOOD_1`, 4.67 m long), laid end to end along the free
  field sides. No static field fence is left; hedges stay solid.
- **Why these pieces:**
  - They are in the kept `generic` IDE, so they are free: no copy entry and no new id.
  - The user's own `object.dat` gives them a row with special response 4 ("fence part",
    the same as the stock breakable fences), so a car smashes them.
  - The stock game places 322 of them, 170 in the countryside (measured).
- **Budget.** At most `field_pieces` (1,500) per map. Pieces are ranked by chunks of five
  along a run, nearest a carriageway first (roads, tracks, driveways) or a farm building:
  where a player actually drives through them. The rest of the boundary is left open.
- **Pool guard.** Field fences are its new class 0, thinned before the lived-in kit. The
  build writes them into their own `fieldfence*.ipl` files, nearest first, and the guard
  drops lines from the far end.
- **Road signs first.** The knock-over road signs no longer count the fence pieces when
  they reserve their Dummys room. On a full map the fences give way, not the signs.
- **Rural Test** (second build, measured):
  - 3,852 pieces wanted (18.0 km); the cap keeps 1,500;
  - the guard then thins 184 to fit today's 4,000 pool, leaving 1,316 pieces (6.1 km);
  - all 670 sign posts still knock over;
  - Dummys at game start: 3,850 (budget 3,850).

### Which pieces read well

| Model | Length | Triangles | Texture | Stock placements |
|---|---|---|---|---|
| `DYN_F_R_WOOD_1b` | 4.67 m | 348 | `break_f_w` | 233 (134 in the country) |
| `DYN_F_R_WOOD_1` | 4.67 m | 252 | `break_f_w` | 89 (36 in the country) |
| `DYN_F_WOOD_2` (plank fence) | 5.45 m | 260 | `break_fence1` | 500 |
| `cxreffencesld` (board fence) | 11.6 m | - | `country_breakable` | 636; not in a kept IDE (copy cost) |

The "R" ranch pieces are the rail-style pieces Red County uses. Two of them are picked per
piece by hash, so a run varies. The picture is not judged up close: that is an in-game check.
At 4.67 m a kilometre is 214 pieces.

### Counts and pools for the six maps

"Wanted" is the field fence length the generator-8 builds logged, divided by 4.67 m and
cut by the 13 % that Rural Test lost to ground steps (measured there: 3,852 of 4,437).
Only Rural Test was built with the new rule; the other rows are estimates.

| Map | Field fence (gen 8) | Pieces wanted | Dummys now | + all wanted | + capped (1,500) | Pieces kept at today's 4,000 pool |
|---|---|---|---|---|---|---|
| Rural Test | 20,720 m | 3,852 (measured) | 2,534 | 6,386 | 4,034 | 1,316 (measured) |
| Kiruna | 19,585 m | about 3,640 | 2,624 | 6,264 | 4,124 | about 1,226 |
| Bellefonte | 10,856 m | about 2,020 | 2,158 | 4,178 | 3,658 | 1,500 |
| Lock Haven | 5,673 m | about 1,050 | 2,879 | 3,929 | 3,929 | about 970 |
| York | 1,686 m | about 310 | 3,808 | 4,118 | 4,118 | about 40 |
| Cochem | 1,669 m | about 310 | 2,011 | 2,321 | 2,321 | about 310 |

- **Dummys pool.**
  - Fencing every wanted metre would need about 6,400 (Rural Test, Kiruna).
  - With the 1,500 cap the worst map needs 4,124 (Kiruna) and 4,118 (York).
  - **Asked: 5,000**, so every map keeps its full capped fence with at least 700 to spare.
- **Double-link pointer nodes.** One per dummy, object, vehicle and ped in a sector list.
  Today's 8,000 against the 4,000 pool leaves about 4,000 for the rest.
  **Asked: 10,000** with the 5,000 Dummys pool, the same headroom plus margin.
- **Objects pool (350; dummies near the player become objects).** Measured: the worst
  80 m disc on Rural Test holds 65 movable placements, 62 of them fence pieces, at
  (-150, 2038), a pasture lined on both sides of a road. Generator 8 without fences had
  30. That is far under 350, so no change is asked.
- **Building pool:** unchanged by the pieces. The static field fence geometry is gone:
  kit fence triangles on Rural Test fell from 136,940 render + 74,912 collision to
  94,672 + 53,778.

### What the plugin lane needs (exact)

- **`plugin/src/main.cpp`:** `kDummyPool = 5000` (was 4000), `kPtrDoublePool = 10000`
  (was 8000).
- **Engine, the same day:**
  - `roadsignglue.DUMMY_POOL = 5000`;
  - `poolguard.DUMMY_BUDGET = 4850`.

  I left both at 4,000 and 3,850, so builds made before the plugin change keep fitting
  today's plugin. With the old values, the guard thins fences first, as above.
- **Map settings,** written by the build as today (`saearth-map.ini`):

      [limits]
      dummy_pool=5000
      dummies=<the build's estimate, for example 4034 on Rural Test with the full 1,500>

### Look problem from the smoke tests: woods over fields?

Measured with `scripts/overlap.py` on the owner's cached data and the current rules.
**No: the test spots were simply not fields.**

| Point | Land cover there | In a field? | Nearest field |
|---|---|---|---|
| (300, -380), owner's report | WOODED | no | 83 m |
| (415, -57), owner's report | GRASSLAND (lawn among houses, not pasture) | no | 191 m |
| (300, -400), the car launch | WOODED | no | 67 m |

These are spike 52's "missing trees" reports. The land cover now plants trees there, as
the owner asked. Overlap between the two lanes:
- 0.001 km2 of the 13.0 km2 of fields lies in mapped woods;
- 0.100 km2 (0.8 %) lies in land-cover wood cells, all where a field outline simplified
  to 9 m reaches a few metres into a wood edge.

Fixed anyway: a terrain cell whose centre is in an unmapped land-cover wood is no longer
field ground (`farmglue.cells`), so the forest's trees never stand on crop rows.

### Five close-up spots (Rural Test)

Each spot was checked against the rebuilt generator-8 map
(`local/library/maps/rural-test/build`) where that map can show it: the
collision surfaces of the spot's terrain tile, and the bales in its kit files. The gate is
from the fence-piece build in `local/spikes/b63`.

| # | What | Spot (x, y) | Checked |
|---|---|---|---|
| 1 | Crop field with rows | (-315, -810), 166 m inside `worldcover:cropland/98_314/0_0` (15 ha) | the tile has 344 CORNFIELD faces |
| 2 | Ploughed field | (1793, -2736), 160 m inside `a map feature` (36 ha) | 586 DIRT faces |
| 3 | Pasture with fence and gate | gate at (2319, 1682): a service way through a pasture, 20 pieces within 25 m on both sides (fence build). Pasture interior: (2710, -2865), 8.5 ha | 284 GRASS_LONG_LUSH faces in the pasture tile |
| 4 | Hedge line | (2165, -21), the middle of a 649 m crop side away from any wood; (-452, 1453) is the next | hedge runs are drawn models, not in a file the script reads; the side is in the layout |
| 5 | Farmyard with bales | (1397, -2058): 12 bales within 40 m in the built kit files | read from the built `kit*.ipl` |

The gate and fence spot only exists in a build with this change. The generator-8 map has
the static fence there.

## B. The first desert map: Socorro, New Mexico

### The place and the build

- **Recipe.** "Socorro, New Mexico", centre (34.0584, -106.8780), shifted east of the
  town centre so the Rio Grande runs through the core. 6 x 6 km, ring 20 km.
- **Climate.** Koeppen class **BSk**, so the arid biome is chosen by the climate rule.
  The weather profile is semi-arid; the cycle has sandstorms (2 of 64 hours).
- **Data.** Fetched into `local/spikes/b63/library` through the combined requests:
  - Overpass was busy twice; the third run filled everything;
  - land cover from WorldCover;
  - services and pickups scanned.
- **Build** with the shipped code (`saearth build socorro-new-mexico`):
  `local/spikes/b63/library/maps/socorro-new-mexico/build`. **This is the folder for the
  game lane's smoke test.** It needs the runtime plugin, as every map does.

### The arid table as tuned (`data/biomes/biomes.txt`)

| Ground | Look (stock texture) | SA surface | What the game scatters there (stock procobj) |
|---|---|---|---|
| open ground | `desert_scrub` (`des_scrub1`) | P_SAND | cacti (`sjmcacti2`), prickly pear, desert bushes |
| lawn round buildings | `desert_dirt` (`des_dirt1`) | DIRT | nothing |
| steep rock | `desert_rock` (`des_rocky1`) | ROCK_DRY | nothing |
| mapped scrub | `desert_scrub` | P_BUSHYDRY | junipers (`Cedar1-3_PO`), dry bushes |
| land cover bare | `desert_dirt` (2), `desert_hardpan` (`des_dirt2`, 1) | P_SAND, DIRT | cacti; nothing on hardpan |
| land cover shrub | `desert_scrub` | P_SAND_ARID (1), P_BUSHYDRY (2) | Joshua trees; junipers |
| land cover grass | `desert_grass` (`grassdeadbrn256`) | P_GRASS_DRY | dry tall grass |
| mapped fields | `field_rows`, `field_pasture` | CORNFIELD, GRASS_LONG_LUSH | crops, irrigated green |

- **Land cover decides** where anything grows, one look per 50 m block by hash. It is
  used only on ground no OSM area maps.
- **The plant budget** counts the new scatter surfaces (P_SAND, P_GRASS_DRY,
  P_BUSHYDRY) and thins them like grass.
- **Woods** use the broadleaved mix: cottonwoods along water, where the map or the land
  cover shows woods. Shrubland (`scrub=no`) gets no stand trees: a desert's scrub is
  not a young wood.
- **Farmland** comes from mapped fields only (`landcover=no`): the irrigated valley.
  There are no fences or hedges on desert fields, and 4 farmyards at most.
- **The ring and the far land** take the biome's open-ground and rock colours. The ring
  ground used to be hard-wired to `grass_field`; it now follows the biome. For a
  temperate map it is the same look as before.
- **Road signs** stay US (preset unchanged); tracks are dirt as before; 6 service ways
  through fields are drawn as dirt tracks.

### What the build shows (measured)

- **Ground** (`surfaces` line):
  - mapped scrub (desert scrub with junipers) 39.7 %;
  - roads 19.4 %;
  - lawn, now dirt, 9.2 %;
  - woods 9.2 % and wood edge 0.8 %;
  - irrigated fields 10.5 %;
  - land-cover desert looks 3.8 %;
  - open ground 1.7 %.
- **OSM coverage.** OSM maps 89.1 % of this core as land use (1,244 areas), so the
  land-cover looks fill only the unmapped 11 %. Mapped scrub covers the hills.
- **Woods.** 93,472 stand trees, nearly all in the mapped Rio Grande bosque, plus 0.14
  km2 of unmapped land-cover woods. That is "green only along water".
- **Fields.** 95 mapped fields, 4.76 km2 of irrigated valley; 19 farm buildings; 4
  farmyards.
- **Buildings.** 4,632, all typed by the north-eastern preset (see below).
- **Pools:**
  - building pool 9,065 of the 12,400 budget;
  - Dummys 2,609, nothing thinned;
  - worst 80 m disc 51 movable placements at (-1425, -205) downtown: lamps and signs.
- **Scenic ring.** 32 % mapped. Of the mapped part, 10 % is wood (mountain woods in the
  OSM data) and 88 % open; the unmapped part is inferred at the core's 10 % wood share.
  Belt crowns: 1,568.

Renders (offline, `scripts/render.py`; the stand-in picture draped on the elevation,
land-cover woods in the crown colour; not the game's renderer):
- `local/spikes/b63/soc_v1_top.png`: top-down;
- `local/spikes/b63/soc_v1_oblique.png`: from the south-west.

They show:
- a tan desert town with dirt yards;
- green irrigated fields in a patchwork along the valley;
- the dark green bosque ribbon along the river;
- tan scrub hills to the east.

The black square in the north-west corner is a tile without a stand-in picture (the
render's gap, not the map's). The same renders of Rural Test are
`nf_gen8_top.png` and `nf_gen8_oblique.png`, for comparison.

### Not tuned yet (said plainly)

- **Desert plants** are the game's own procedural objects on those surfaces. Their
  density is the stock rows' spacing (10 to 23 m) thinned by the plant budget. How
  sparse they look is an in-game check; the offline renders cannot show them.
- **The ring's inferred woods.** The unmapped 68 % of the ring takes the core's 10 %
  wood share by slope and relative height, so valley floors far out may show green
  crowns where no bosque stands. Not changed tonight: the mapped part is right, and the
  inferred share is the core's own.
- **Street and park trees** in town come from the catalogue's street-tree role, the same
  as on temperate maps (green broadleaves). Parks are drawn as green park grass
  (irrigated parks: plausible).
- **Buildings: no `sw-us-desert-town` preset was added.** The stock game has the pieces
  for one. Adding it needs the facade measurements of spike 47 (glass panes, bays) and
  a build to judge. As a table of names without that, it would not clearly be an
  improvement, so the buildings keep the north-eastern preset. The pieces it would use
  (names from the user's install):
  - adobe walls `des_adobewall1/2/3` (`des_clifftown`), doors `des_adobedoor1/2/3` and
    windows `des_adobewin1/2/3`;
  - stucco `sun_plasterwall` (already a look) and `des_dustconc`;
  - ranch walls `des_ranchwall1/2` and `des_logwall` (`des_ranch`);
  - old-west boards `des_woodslats1/2`, `des_greyslats`, `des_ghotwood1`
    (`oldwest`, `des_wtownmain`);
  - desert-town shopfronts `des_creamshopwin` and `des_woodshopwin1` (already used),
    `des_shopwin1`, `des_shfront1`;
  - roofs: flat (stock tar), `des_oldtinroof`, `corr_roof1`, `des_shingles`;
  - classes: house as adobe or stucco with flat roofs and parapets; commercial as stucco
    or brick with shopfronts; barns as `des_woodslats` with tin roofs.

### In-game checks wanted (Socorro)

| # | Where (x, y) | Look for |
|---|---|---|
| 1 | (-1359, -47) | Downtown: dirt yards instead of lawn, no grass clutter, buildings in the NE preset's looks |
| 2 | (633, 266) | The bosque: cottonwood-like broadleaf stands along the Rio Grande, the river water |
| 3 | (125, 1625) and (125, -1492) | Irrigated fields: crop rows and green pasture in a desert valley |
| 4 | (2273, 266) | Scrub hills: desert scrub ground, junipers and dry bushes, their density |
| 5 | (-1125, 875) | Sand with cacti and prickly pear (P_SAND), and Joshua trees where shrub land is unmapped (tile at (-1625, 2875)) |
| 6 | the ring from a hill | Desert-coloured far land; how much green far canopy shows |
| 7 | a sandstorm | the weather cycle's 2 sandstorm hours |
| 8 | frame rate | procedural desert objects plus 93,000 bosque trees |

## Checks wanted for part A (Rural Test, with this change)

| # | Where (x, y) | Look for |
|---|---|---|
| 1 | (2319, 1682) | Pieces on both sides of the service way: do the rails read as a ranch fence; a car smashes through; pieces stand upright on the slope |
| 2 | (-150, 2038) | The densest fence spot (62 pieces in 80 m): Objects pool and frame rate while smashing |
| 3 | (-315, -810) | Crop rows close up |
| 4 | (1793, -2736) | Ploughed field |
| 5 | (2165, -21) | Hedge line |
| 6 | (1397, -2058) | Bales at a farmyard |

## Files touched (this spike)

- **Engine:**
  - `generate/kit.py`: field fence pieces, ranking, their own cap; later stages keep off
    them;
  - `generate/kit_style.py`: key `field_pieces`;
  - `build/glue/kitglue.py`: `fieldfence*.ipl` written nearest first;
  - `build/poolguard.py`: class 0, field fences;
  - `build/glue/roadsignglue.py`: the sign room ignores fence pieces;
  - `generate/biome.py`: `cover` lines; ground keys `rock` and `scrub`; `woods ...
    scrub=no`; `fields ... landcover=no`;
  - `generate/surfaces.py`: slots 7 and 8;
  - `generate/plantbudget.py`: P_SAND, P_GRASS_DRY and P_BUSHYDRY scatter and their
    twins;
  - `generate/farmland.py`: mapped fields only when `landcover=no`;
  - `build/glue/farmglue.py`: land-cover looks, no field ground in land-cover woods,
    `without_fields`, shrubland without stands;
  - `build/glue/texturing.py`: the ring's ground follows the biome;
  - `build/pipeline.py`: the cover layer also without farmland; field cells with the
    land-cover layer.
- **Data:**
  - `data/kit/stock-kit.txt`: `kit model fieldfence ...`, `budget field_pieces=1500`;
  - `data/biomes/biomes.txt`: the tuned arid table and its format;
  - `data/textures/stock-looks.txt`: `desert_hardpan`, `desert_grass`, `desert_rock`.
- **Tests:** `test_farmland.py` (pieces, gates, cap order, cover looks, arid table) and
  `test_poolguard.py` (field fences first).

`python tools/dev.py check` passes: 1,914 passed, 14 skipped; ruff and mypy clean.
