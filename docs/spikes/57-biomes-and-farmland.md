# Spike 57: biome scaffold and farmland

> Since spike 63 (2026-11-28) field fences are stock knock-over pieces, not static
> panels, and the arid biome is tuned on Socorro, NM. See
> `docs/spikes/63-smashable-fences-and-desert.md`.

Date: 2026-11-28, night. **Offline only.** No game was launched; nothing in
`local/work-copy` or `local/library` was written. Builds ran on a private copy of the
library, `local/spikes/b57/library`. It holds the owner's cache plus the WorldCover cache
of spike 55, copied read-only from `local/spikes/m55/library`. Scripts, plots and build
logs are in `local/spikes/b57/`.

Words used:
- **measured**: counted from the build's files, its log or the stage script;
- **inferred**: my reading, not checked in game.

Nothing in this write-up has been seen in game. Section 8 lists the checks wanted.

## Answer in short

- **Biome scaffold.** One table, `data/biomes/biomes.txt`, picks a map's regional look
  from the Koeppen-Geiger class that already picks its weather. The table covers:
  - open ground and lawn (look and collision surface);
  - the wood mix, on top of the preset's forest table;
  - field looks, field boundaries, field-edge and orchard trees, the layout numbers;
  - the building preset (logged only).

  Two biomes ship:
  - `temperate` is every map so far. Its ground tables equal the stock ones; only
    farmland cells change.
  - `arid` (BW and BS classes) is an untested stub.
- **Rural Test gets farmland** (measured, second full build):
  - 193 fields: 152 crop (11.2 km2), 40 pasture (2.0 km2) and one mapped meadow. Fields
    cover 35 % of the core, against 1.07 km2 of mapped farmland before.
  - 184 of the fields come from the spike 55 land cover. That layer is the source of
    nearly all of it.
  - 20.3 km of rail fence (637 runs), 12.5 km of hedge (265 runs) and 7,492 field-edge
    trees in the forest models.
  - 111 buildings typed as farm (barn looks), against 4 before.
  - 333 bales and 26 parked farm vehicles (17 tractors).
- **Cost on Rural Test:**
  - building-pool instances: about +330 (the bales);
  - Dummy pool: unchanged (2,534 against 2,531 in the first build; the bales have no
    object.dat entry);
  - parked vehicles: +24 farm vehicles, taken from the car-park share of the fixed 450;
  - fences and hedges: +80,000 render and +46,500 collision triangles in the
    streetscape models;
  - trees: 7,492 more trees in the forest models (4 % of their 181,000);
  - textures: 4 more ground textures (`saeground.txd` +0.2 MB);
  - draw calls: on average 1.25 more ground materials per tile in the 439 tiles that hold
    fields (at most 4).

  Everything is inside the caps the build already enforces.
- **Not seen in game.** The fence picture turned a quarter, the CORNFIELD plants, the
  hedge and tree-line density and the solid fences are the first things to look at
  (section 8).

## 1. What was built

New files:
- `data/biomes/biomes.txt`: the biome table (names only). Its format is in its header,
  summarised in section 2.
- `engine/src/saearth/generate/biome.py`: reads the table and picks a map's biome.
- `engine/src/saearth/generate/farmland.py`: the field layout, field sides, tree points,
  farm tracks and farm-building typing. It is a world-model layer and writes no SA file.
- `engine/src/saearth/build/glue/farmglue.py`: joins these to the build.
- `engine/tests/test_farmland.py`: 32 tests. They need no game files and no network; the
  land-cover layer is synthetic.

Shared files touched (small and additive):

| File | Change |
|---|---|
| `build/pipeline.py` | 10 one-to-three-line hooks: choose the biome; lay out fields after water; road meshes from the farm-track copy of the graph; extra land-use areas for typing; farmyards for parking; field edges to the kit; the field layer and biome to surfaces and texturing; the biome's wood mix; field trees merged into the stands |
| `build/options.py` | `farmland` (default on) and `biome` (empty: by climate); recipe setting `"farmland": false` |
| `generate/surfaces.py` | six new classes `FIELD_1..FIELD_6` (appended; no class renumbered); `GroundLayers.fields`; `SurfaceGrid.overrides` (per-map SA ids) |
| `generate/groundlook.py` | `appearance_classes` and `look_indices` take an optional look table (default: the stock `GROUND_LOOK`) |
| `generate/plantbudget.py` | scatter and twin entries for CORNFIELD (40) and P_SAND_ARID (76) |
| `generate/kit.py` | rule `fields` (field fences, hedges, tree points) with its own caps; `KitPlan.field_trees` |
| `generate/kit_style.py` | keys `fences rails, turned`, `budget field_m, field_trees` |
| `generate/kit_fences.py` | a "turned" look role (picture turned a quarter) |
| `build/glue/kitglue.py`, `texturing.py`, `groundcover.py`, `build/terrain.py` | pass the new inputs through; the radar inverts the biome's look table |
| `data/kit/stock-kit.txt` | `fences rails=fence_rails turned=rails`; `budget field_m=40000 field_trees=15000` |
| `data/textures/stock-looks.txt` | 7 looks: `field_rows`, `field_ploughed`, `field_stubble`, `field_pasture`, `desert_scrub`, `desert_dirt`, `fence_rails` |
| `data/presets/ne-us-small-town.txt` | `kit farm bales=3` (was 6) |
| `tests/test_surfaces.py` | the farmland slots may share an SA id (set by the biome) |

Not touched: the fetch stages, `AREA_KINDS`, the forest stand planner, the forest
glue's signature, the plugin, the script and the app.

## 2. The biome table

One file, `data/biomes/biomes.txt`. Each line is `<head> <biome> key=value ...`:

| Line | Says |
|---|---|
| `biome <name> climates=<Koeppen classes>\|default preset=<preset> [tested=no]` | which climate classes select the biome; `default` is the biome of every other class |
| `ground <biome> open\|lawn look=<look> surface=<SA surface>` | the default open ground (`FIELD`) and the lawn round buildings (`URBAN_GRASS`); no line keeps the stock tables |
| `woods <biome> mix=<forest mix>` | the forest mix of a wood with no `leaf_type`, on top of the preset's `forest` table |
| `field <biome> crop\|pasture\|meadow\|orchard looks=<look>:<SA surface>:<weight>,...` | the ground of farmland by use; no field lines means no farmland |
| `bound <biome> <use> fence= hedge= trees= [fence_look=] [height=]` | the share of a field's sides that get a fence, a hedge or a tree line |
| `trees <biome> hedgerow\|orchard kinds=<kind>:<w>,... spacing= scale= ...` | field-edge and orchard trees, as kinds of the preset's `forest kind` lines |
| `fields <biome> min= max= simplify= cut= clear= wood_clear= pasture_min= pasture_clear= near= track_share= yards=` | the layout numbers |

How it is chosen: the recipe's `"biome"` setting (or the `biome` build option) wins. Otherwise the
Koeppen-Geiger class of the map's centre is used, the class that picks the weather
(`saearth.model.weather.koppen_class`). A class no biome names falls to the default.
The building preset a biome names is logged only. `opts.building_preset` cannot tell
"left at its default" from "set", so the biome does not override it. Both biomes name
the one preset that exists, `ne-us-small-town`.

Two biomes ship:

- **temperate** (`climates=default`): no `ground` line, so its ground tables equal the
  stock ones (a test checks this). It has the field, bound, trees and fields lines of
  section 3.
- **arid** (`BWh, BWk, BSh, BSk`), a stub:
  - open ground `desert_scrub` (`des_scrub1`) on `P_SAND_ARID`, whose stock surface
    scatters the game's own desert plants (Joshua trees, desert bushes);
  - lawn `desert_dirt` (`des_dirt1`) on `DIRT`, so no lawn clutter;
  - `woods mix=needleleaved`;
  - no field lines, so no farmland.

  **The arid stub is not tuned and not tested in game, and no arid map was built.** Of
  the golden recipes, `recipes/san-diego-ca.json` is BSh by the climate grid (measured
  with `koppen_class`; Denver is Dfa and stays temperate). San Diego will take the arid
  ground the next time it is built. To keep its old look, set `"biome": "temperate"`
  in the recipe.

## 3. Farmland rules

### Where fields come from (`farmland.layout_fields`)

1. **Mapped fields** first, kept whole:
   - `landuse=farmland` is crop;
   - `orchard` is orchard;
   - `meadow` is meadow.

   The use is read from the area's `landuse` tag. The props stage's `AREA_KINDS` are
   left alone: meadow stays "grass" for pickups, zones and parks.
2. **Land cover** (spike 55 interface) is used only on cells no OSM area maps. It is
   read through one adapter, `farmland.cover_adapter`.
   - **Cuts first.** Cells within `cut` (4 m) plus half the width of any road or track,
     or of any waterway, are removed, and so are water areas. Woods are not cropland, so
     tree lines cut too.
   - **Pieces.** 4-connected pieces are traced with the land-cover module's own
     `trace_regions`. Pieces under `min` (4,000 m2) are dropped.
   - **Crop.** Every cropland piece becomes crop fields.
   - **Strips.** A crop piece over `max` (16 ha) is cut into strips of equal cell count
     across its principal axis. Real fields are long and narrow.
   - **Pasture.** A grassland piece is pasture only when it is at least `pasture_min`
     (2 ha) and at most a quarter of it lies within `pasture_clear` (30 m) of built-up
     cells. Other grass is lawns and verges and is left as it is.
   - **Outlines** are simplified with Douglas-Peucker at `simplify` (9 m). A traced
     10 m cell edge is a staircase; 6 m left the stair steps (see the plots).
   - **Ids:** `worldcover:cropland/<row>_<col>`, plus `/<strip>_<piece>` for a strip.
3. **Look.** Each field takes one look of its use by a SHA-256 hash of its id, so
   neighbours differ. Temperate looks:

| Use | Looks (weight) | SA surface | Why |
|---|---|---|---|
| crop | `field_rows` `sw_crops` (3) | CORNFIELD (40) | Red County's crop-row texture; the stock surface grows its tall field plants |
| crop | `field_ploughed` `desmud` (2) | DIRT (26) | bare earth, dirt grip and dust |
| crop | `field_stubble` `grassdead1` (2) | GRASS_SHORT_DRY (12) | dry stubble, dry short grass |
| pasture, meadow, orchard | `field_pasture` `grassdeep256` | GRASS_LONG_LUSH (11) | a deeper, rougher grass than the open-ground `grasstype4` |

The textures were chosen by eye from a contact sheet of the user's install
(`local/spikes/b57/sheet_ground.png`). `sw_crops`, `grassdead1` and `sw_farmroad01` are
the textures of the stock farmland models `CE_farmland01..04` (txd `ce_ground11`). Crop
rows run north-south on every field: the UVs are in world metres.

### Ground (`surfaces`, `groundlook`)

- Farmland cells get `FIELD_1..FIELD_6`, one slot per distinct look-and-surface pair of
  the biome.
- Fields beat open ground, the 40 m lawn halo round buildings, parks and scrub. Woods,
  rock, banks, paving, roads, rail and river beds beat fields.
- Fields never take cells in mapped residential, commercial or industrial land, nor a
  building's own cells or the cells beside it, so a farmhouse keeps its yard.
- The collision surface comes from the biome (`SurfaceGrid.overrides`), resolved by
  name against the install's `surfinfo.dat`. So tyres, footsteps and grass scatter
  follow it.
- CORNFIELD and GRASS_LONG_LUSH scatter plants; they are in the plant budget.

### Boundaries (`farmland.field_sides`, kit rule `fields`)

- A field's outline is split into sides at turns over 30 degrees. Sides under 20 m stay
  open.
- Each side becomes a fence, a hedge, a tree line or nothing, by a hash of field id and
  side number against the biome's shares:
  - pasture: fence 1.0;
  - crop: hedge 0.15, trees 0.4;
  - meadow: fence 0.3, trees 0.2;
  - orchard: fence 0.5.
- The kit cuts every side with its own keep-outs: carriageway, walks, stairs,
  buildings, water and the extra keep-out layers. On top of that:
  - nothing within `clear` (3 m) of a carriageway edge, so a track or driveway that
    enters leaves a gate about its width plus 6 m;
  - nothing within `wood_clear` (12 m) of a mapped wood or scrub, a land-cover wood or
    a mapped tree row (planted already; a fence there would stand in the trees);
  - a side within 2 m of a fence already planned is that fence, so two neighbouring
    fields share one.
  - mapped barriers win. Mapped hedges, fences and walls are built by the kit's
    existing `fences` rule (the generator-faults lane's code, untouched). An inferred
    field fence, hedge or tree point within 2 m of any mapped `barrier` line is left
    out, whether that line was built or not. Mapped tree rows count as planted already
    (12 m). Added after the builds above; tested by
    `test_mapped_barriers_win_over_inferred_edges`.
- **Fence:** generated geometry like the kit's wood fences: a double-faced panel 1.2 m
  high with one collision face. It uses the stock ranch rail picture `des_woodrails`
  (`des_ranch`, 1-bit alpha), drawn turned a quarter. Its vertical slats become about
  four rails and its two rails become a post every 2.5 m.
  - This is not the stock countryside fence model. `cxreffencesld` (board fence),
    `cxreffence` and `cxreffencemsh` are copy-cost dynamic objects (Dummy pool), and
    1 km of them is about 90 objects. No stock post-and-rail or post-and-wire model or
    alpha texture exists in the install's catalogue (searched by name: section 6).
  - Knock-over: as the kit already decides for its generated fences, these are static
    and solid. A car stops at them. See section 8 (gameplay).
- **Hedge:** the kit's existing solid hedge block (`wall_hedge`, 1.6 x 0.9 m).
- **Tree line:** a point every 5 m, jittered, 1.5 m inside the field. The kit drops points
  on keep-outs, near roads (3 m), within 1 m of a field fence and near woods. The forest
  stage builds the rest into the forest tile models (the edge thicket's pattern):
  - kinds `hazel:3, ash:1, elm:1` of the preset's `forest` table;
  - scale 0.35 to 0.8;
  - every trunk collides;
  - no object slot.
  The hashes key on the point's id, so a tree keeps its look when others come or go.
- **Orchard:** rows 6 m apart along the field's long axis, a tree every 5 m, at least
  4 m inside the outline. Scale 0.3 to 0.4 of hazel. Rural Test has no orchard.
- **Caps** (kit budget): `field_m=40000` metres of field fence and hedge,
  `field_trees=15000` trees, thinned by hash when over.

### Farm buildings, farmyards, tracks

- **Typing.** Every field is a `farmland` land-use area for typing. A building within
  `near` (40 m) of a field that no field and no other land use holds gets a small
  `farmland` box at its centre. The preset's existing `landuse farmland 40:shed
  250:house inf:farm` row then types it by size, and a farm building gets the barn
  facades already in the preset (`barn`, `barnwood`). The existing stand-in rule may put
  a stock barn on it (`standin farm models=...`), unchanged.
- **Bales:** the kit's existing `farm` rule, now 3 bales a farm building (was 6).
- **Farmyards:** up to `yards` (12) boxes of 70 x 70 m round the biggest farm buildings
  outside mapped farmyards, at least 150 m apart. They are added to the parking sites,
  so the existing parking rule `farm` parks a tractor and a pickup there, inside the
  parking budget.
- **Farm tracks:** a service way with no surface tag that has fields on both sides for
  at least 60 % of its length is drawn as a dirt track. Only the road meshes take that
  copy of the graph. `highway=track` was dirt already.

## 4. Rural Test: numbers

Two full builds of Rural Test, both with farmland on, same library copy:
- Run 1 (`local/spikes/b57/nf_on_run1.build-log.jsonl`) used the first parameters:
  outline tolerance 6 m, sides from 8 m, 6 bales a barn, no farmyards.
- Run 2 (`nf_on_run2.build-log.jsonl`) is the shipped state.

There was no farmland-off build. "Before" is the library's own build of 16:44
(`local/library/maps/rural-test/build/build-log.jsonl`, read only). That
build predates other agents' changes tonight, so only rows that farmland alone explains
are compared.

| | Before (library 16:44) | Run 1 | Run 2 (shipped) |
|---|---|---|---|
| fields (crop / pasture / meadow) | none (1.07 km2 mapped, no rule) | 152 / 40 / 1 | 152 / 40 / 1 |
| field area, km2 | 0 | 13.2 | 13.2 |
| terrain cells that are field ground | 0 | 35.0 % | 35.0 % |
| ground looks / ground TXD | 10 / 10.61 MB | 14 / 10.78 MB | 14 / 10.78 MB |
| field fences: runs, metres | 0 | 1,286 runs, 22,729 m | 637 runs, 20,325 m |
| field hedges: runs, metres | 0 | 762 runs, 15,657 m | 265 runs, 12,548 m |
| all kit fence geometry, render + collision triangles | 56,126 + 28,084 | 150,150 + 83,076 | 136,216 + 74,562 |
| field-edge trees (forest models) | 0 | 8,887 | 7,492 |
| tree points the kit refused (keep-outs, roads, woods) | - | 10,176 | 8,759 |
| farm-class buildings after typing | 4 | 117 | 111 |
| buildings typed by `landuse:farmland` | 0 | 510 | 496 |
| bales (kit) | 22 | 700 | 333 |
| parked farm vehicles | 2 | 2 | 26 (17 tractors) |
| car-park cars (fixed total of 450) | 373 | 373 | 349 |
| Dummy pool at game start (logged) | 2,548 | 2,531 | 2,534 |
| text IPL instances in `out` (building-pool estimate) | 11,503 | - | 12,845 |
| service ways drawn as dirt tracks | - | 0 | 0 |

Notes on the table (measured unless marked):
- **Typing.** Before, 414 buildings defaulted to commercial and only 265 stayed so after
  typing. With farmland, 200 stay commercial. The roughly 65 big untyped footprints that
  move from "commercial by size" to farm are barns beside fields (inferred). That is
  part of why "barns did not look like barns": they were getting shopfront walls.
- **IPL instances.** The +1,342 instances are not all farmland: the other lanes changed
  the build too. Farmland's own share is the +311 bales (inferred from the kit counts).
- **Trees.** Field trees are 4 % of the 181,398 trees in the forest models. Almost all
  of the rest are the land-cover woods of spike 55, not this lane. Each is a stand tree
  (6 cards and a trunk, 30 vertices) with a trunk collision box.
- **Caps.** Neither the field fence cap (40,000 m: 32,873 m used) nor the tree cap
  (15,000) was reached. The kit's object caps were not touched: bales count against the
  kit's per-km2 and per-tile caps as before.
- **Draw calls.** Counted on the layout (`scripts/pastures.py`):
  - 439 of the 576 tiles hold field ground;
  - extra field looks per tile: 0 in 137 tiles, 1 in 212, 2 in 174, 3 in 51, 4 in 2;
  - mean 1.25.

  Each look is one more material split in that tile's ground model (spike 28's cost).
  Fences and hedges add at most two materials to a tile's streetscape model (rails,
  hedge). Frame rate was not measured (offline).
- **Farm tracks.** No service way with an untagged surface has fields on both sides for
  60 % of its length (measured; 1 at 30 %). That the farm lanes in the data are
  `highway=track`, and so dirt already, is inferred: they were not counted.

Run time of the farmland stage itself: the layout takes 3.5 s and the stage script
end-to-end 12 s (measured). The full builds took about 25 to 30 minutes each, with four
other agents' builds running on the same machine.

## 5. Lock Haven: nothing regresses

One full build of Lock Haven with farmland on (`local/spikes/b57/lh.build-log.jsonl`),
compared with the library's build of 16:52. That build is older than other lanes'
changes tonight, so only the rows farmland explains are listed.

Proof that nothing else moves (measured, `scripts/lhproof.py` on Lock Haven's own roads,
buildings and map data, flat ground): with the field layer on and off,
- 12,981 of 230,400 cells change, and every one of them becomes a field slot;
- the cells they take were open ground (12,711) and lawn (270);
- every other cell has the same class.

The unit test `test_fields_change_only_their_cells` checks the same rule on a synthetic
scene, and `test_temperate_keeps_the_stock_ground` checks that the temperate look table
equals the stock one outside field slots.

| | Library 16:52 | With farmland |
|---|---|---|
| fields | 0 | 38: 21 crop (1.25 km2; 6 mapped), 17 pasture (0.81 km2) |
| field ground share | 0 | 5.5 % of cells |
| ground looks | 10 | 14 |
| field fences / hedges | 0 | 5,673 m (190 runs) / 1,421 m (30 runs) |
| kit fence geometry, render + collision triangles | 55,772 + 27,886 | 72,016 + 36,784 |
| field-edge trees | 0 | 1,068 |
| farm-class buildings | 0 | 14 (the largest 1,791 m2; the rest 260 to 475 m2) |
| bales | 0 | 39 |
| parked farm vehicles / car-park cars | 0 / 356 | 22 / 329 |
| Dummy pool (logged) | 2,883 | 2,881 |

The 22 farm vehicles come from 11 farmyards round 14 small farm buildings. On a town map
that is a fair share of the 450 generators; `yards` in the table sets it (inferred: 6
might suit a town better). The building classes outside farm moved by at most 8 (for
example commercial 222 to 214, garage 579 to 573). Those are big untyped footprints
beside fields that are now farm, plus other lanes' changes.

## 6. Plots

Top-down plots from the stage script (`scripts/stage.py`), drawn on cached data with
the shipped parameters. Fence and hedge sides are drawn before the kit's keep-out cut:
the roads, buildings, water and wood edges cut them further in the build.

Key:
- crop looks: tan (rows), brown (ploughed), pale (stubble);
- pasture: light green;
- land-cover wood: dark green;
- roads: grey; waterways: blue;
- fence sides: red; hedge sides: dark green lines; tree-line points: dark dots.

| File | What |
|---|---|
| `local/spikes/b57/nf_fields_final.png` | Rural Test core, 2 m a pixel |
| `local/spikes/b57/nf_zoom_se.png` | 1.2 km window at (-500..700, -1600..-400), 1 m a pixel: a large cropland piece cut into strips, hedges and tree lines on their sides |
| `local/spikes/b57/nf_zoom_pasture.png` | (1050..1850, -1500..-770): the biggest pastures, ringed by woods, so most of their fence is left out at the wood edge |
| `local/spikes/b57/lh_fields.png` | Lock Haven core: little farmland, mapped fields on the river flats |
| `local/spikes/b57/sheet_ground.png`, `sheet_fence.png`, `sheet_fence2.png` | contact sheets the looks were picked from (stock textures, local only) |

A first layout (outline tolerance 6 m, sides from 8 m) left the 10 m staircases of the
traced cells and gave a fence or tree line to every stair step. The 9 m tolerance and
20 m minimum side fixed that (measured: fence sides 3,224 to 1,435, hedge sides 1,413 to
502). No in-game screenshots: this lane may not run the game.

## 7. Limits and open points

- **Solid fences against GTA driving.** The kit's generated fences are static: a car
  stops at a field fence, as at a garden fence today. Stock Red County fences are
  breakable (dynamic, Dummy pool). 20 km of pasture fence on Rural Test is mostly
  along wood edges and roads (inferred from the plots). If the owner finds it gets in
  the way, two cheap choices exist:
  - collision off for field fences, by a new key;
  - fewer fenced sides, by `bound pasture fence=`.
- **The fence picture is turned.** `des_woodrails` is a slatted ranch panel. Turned a
  quarter, it should read as four rails with posts 2.5 m apart. Unseen; it may read as
  a slatted fence lying on its side.
- **Draw distance.** Fences and hedges live in the streetscape models, drawn to 120 m
  (`street_distance`). Tree lines live in the forest models (200 m) and their crowns
  join the long-range stand-ins.
- **CORNFIELD.** The stock plants.dat gives CORNFIELD tall plants (scale about 2.1 to
  2.6). Whether they read as corn rows or as tall grass is unseen. The plant budget
  thins them like other grass.
- **Crop rows run north-south** on every field (world-metre UVs). Turning rows per field
  needs per-field UVs in the ground mesh: not done.
- **Land-cover grass among buildings is left alone.** A grass piece is pasture only when
  at most a quarter of it is within 30 m of built-up cells. Built-up cells in WorldCover
  include roads, so many small pastures by roads are open ground, not pasture.
- **Not fetched:** `landuse=vineyard` and `landuse=farmyard` are not in the core props
  query (the fetch lane's files). Farmyard areas come from the parking sites, as the
  parking rule already did. Vineyards are a gap; changing the query changes cache keys.
- **Barn size.** A big untyped footprint in or beside a field becomes a barn. The
  largest on Rural Test is 2,296 m2 at (-1852, -1202) and on Lock Haven 1,791 m2 at
  (-2258, -1059) (measured with `scripts/farms.py`). Nothing near warehouse size came up.
  A `farm_max` key would be the guard if one does. (-219, -115) on Rural Test, 897 m2,
  is near the town edge: worth a look in game.
- **The pause map and radar** have no colour for the field classes. Fields show as the
  default ground colour, so the radar does not show the patchwork.
- **The land cover is built twice** per build: once here, right after water (fields cut
  roads, typing and the kit need it early), and again in the forest stage by the land
  cover lane. Both use the same "mapped" mask, as the map-data lane asked:
  `landcover.mapped_land_use(cached.land_use_docs(...))`, every cached OSM land-use
  area. The two builds above used the earlier mask (props areas only: 21.0 % of Rural
  Test's core against 21.1 %). The stage script with the new mask gives 194 fields
  instead of 193 (measured). It costs about 2 s.
- **A map with no woods at all** gets field trees with the preset's kinds all the same
  (`stands.kinds` falls back to the style's kinds); not tested on such a map.
- **The arid stub** changes the open ground of any BW or BS map:
  - `P_SAND_ARID` scatters the game's Joshua trees and desert bushes as procedural
    objects;
  - its no-scatter twin is `WASTEGROUND`;
  - the plant budget counts it.

  None of this has been built or seen. San Diego is BSh.
- **Biome presets:** the biome names a preset but does not override `building_preset`
  (decided above; an owner question once a second preset exists).

## 8. In-game checks wanted

No game was launched. Coordinates are map metres (game x, y). The fence and hedge spots
are the middles of sides before the kit's keep-out cut: the build may have cut that
exact stretch, so look along the field edge nearby. The plugin agent or the
owner can look with the teleport. Build: the shipped state on Rural Test (run 2's code).

| # | Where (x, y) | Look for |
|---|---|---|
| 1 | (100, -1000), and (-200, -1300) | Crop strips: the three crop looks side by side; seams between looks; crop rows (sw_crops) at 6.25 m repeat; tall CORNFIELD plants on the rows look; tyres and footsteps on DIRT and dry grass |
| 2 | (-28, 1952) | A pasture rail fence: does the turned ranch panel read as rails between posts? Alpha edges; both faces drawn; the fence follows the ground; a gate gap where a track enters |
| 3 | (1460, -1130) | The biggest pasture: rough grass look (grassdeep256), plants on GRASS_LONG_LUSH; little fence where woods ring it |
| 4 | (2165, -21) | A hedge along a crop field side (1.6 m solid block); is it too regular, too long? |
| 5 | (-2722, -1484); also (-1852, -1202), the largest barn | A farm building with bales: barn walls and roof, bales by the wall; a tractor or pickup in the farmyard nearby if this is one of the 12 |
| 6 | (1700, -2850) | The largest mapped field (`a map feature`, 36 ha): one look over the whole field, edge trees |
| 7 | any field edge | Tree lines: small hazel, ash and elm trees 5 m apart; trunks collide; crowns at range |
| 8 | drive across fields | Gameplay: can you drive across fields freely? How often does a solid fence or hedge stop the car? (owner's call) |
| 9 | Lock Haven, river flats (-1300, 2100) | The mapped fields there; nothing else on the map changed look |
| 10 | frame rate | The fixed-route benchmark on Rural Test, before and after (with SilentPatch, per STATUS) |

Not to check yet: the arid stub (no map built).

## 9. Collision range (question from the map-data lane)

The York build with land cover and farmland on failed at the terrain tiles with a
collision vertex 285 m from its origin. What farmland writes as collision:

- **Field ground.** No geometry of its own: only the surface id of existing terrain
  faces changes.
- **Fences and hedges.** `kit_fences.fence_structures`, the same path as the kit's lot
  fences. Every run is resampled at 1 m and kept every second point, so no segment is
  longer than about 2 m. Each segment goes to the tile that holds its midpoint, so its
  vertices stay within about 2 m of that tile (at most about 127 m from a tile centre).
  A field polygon's size never reaches the geometry: sides are cut into these short
  segments first.
- **Field trees.** Stand trees, placed in the tile of their own position, with the
  stands' trunk boxes.

So farmland should not be able to put a vertex 285 m from a tile origin (inferred from
the code; both farmland builds here, Rural Test and Lock Haven, finished without the
error). York itself was not built in this lane.
