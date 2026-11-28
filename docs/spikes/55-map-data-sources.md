# Spike 55: map data sources (combined Overpass requests, Overture, core land cover)

Date: 2026-11-27/28, night. Lane: `engine/src/saearth/fetch/`, `api/mapdata.py`, the
core land-cover layer and the point where forest stands read it. No game was launched;
nothing in `local/work-copy` was touched; experiments use the private library
`local/spikes/m55/library` (a copy of the owner's cache and the five recipes).

## Interface: the core land-cover layer (stable; other lanes read it)

Written first so the farmland and biome lane can build on it. Status: implemented as
described below (see section 3 for numbers).

- **Source.** ESA WorldCover 10 m 2021 v200 (CC BY 4.0), one window read of the public
  cloud-optimised tile(s) covering the core, through the replaceable range-GET of the
  fetch stages. Data source id `land_cover` (`saearth.fetch.mapdata.SOURCES`), cache
  `<cache>/worldcover/`. Fetch stage: `saearth.fetch.worldcover.fetch_worldcover(cache_dir,
  south, west, north, east, *, get=..., offline=False) -> WorldCoverFetch` (raw class
  codes on the source grid, 1/12000 degree, north-up).
- **Read it in a build** (cache only, never the network):
  `saearth.build.cached.core_land_cover(cache, frame, extent) -> WorldCoverFetch | None`
  (`.data` is the `WorldCover`; None: not downloaded, the build notes it and carries on
  as before).
- **Build the layer:** `saearth.generate.landcover.core_layer(cover, frame, extent,
  mapped_areas) -> LandCoverLayer`. `mapped_areas` are the OSM areas that count as "OSM
  already says what is here": use
  `saearth.generate.landcover.mapped_land_use(saearth.build.cached.land_use_docs(cache,
  frame, extent), frame)`, every cached OSM area with a `landuse`, `leisure`, `amenity`,
  `natural`, `aeroway` or `man_made` tag (from the land use, small things, districts,
  car parks and building-tag answers), less designations and lines (`NOT_COVER`:
  nature reserves, protected areas, tree rows, cliffs, dykes, ...). **Both lanes must
  use this same mask**, or they plant the same strip twice. The pipeline builds the
  layer once after the props stage (`land_layer` in `saearth.build.pipeline`, before
  the zones stage) and the forest reads it; the farm lane currently builds its own
  copy earlier (`farmglue.plan_layout`) and should pass the same `mapped_land_use`
  areas.
- **`LandCoverLayer`** (`saearth.generate.landcover`):
  - `classes`: `uint8` array, shape `(rows, cols)`, **10 m cells in the map's local
    frame** (`LocalFrame`, metres east `x` and north `y` of the recipe centre). Cell
    `(r, c)` covers `x0 + c*10 .. x0 + (c+1)*10`, `y0 + r*10 .. y0 + (r+1)*10`, with
    `(x0, y0) = (extent[0], extent[0])` (the core's south-west corner; row 0 is the
    south edge, rows grow north). For the 6 km core: 600 x 600, origin (-3000, -3000).
    Resampled nearest-neighbour from WorldCover at the cell centre.
  - class values (`saearth.generate.landcover.Cover`, an `IntEnum`):
    `NODATA 0, WOODED 1, SHRUB 2, GRASSLAND 3 (grass and pasture), CROPLAND 4, BUILT 5,
    BARE 6 (bare, sparse, snow), WATER 7, WETLAND 8 (herbaceous wetland and mangrove)`.
    WorldCover codes: 10 -> WOODED, 20 -> SHRUB, 30 -> GRASSLAND, 40 -> CROPLAND,
    50 -> BUILT, 60 and 70 -> BARE, 80 -> WATER, 90 and 95 -> WETLAND, 100 (moss) ->
    GRASSLAND.
  - `mapped`: `bool` array, same shape: True where the cell centre lies inside any OSM
    mapped land-use or cover area (`mapped_areas`). **"Only where OSM has no mapped
    area" is `~layer.mapped`.** Nothing from the layer is used on a mapped cell.
  - `spacing_m` (10.0), `origin` (`(x0, y0)`), `source` (credit line), `notes`.
  - `unmapped(*classes) -> bool array`: cells of those classes outside every mapped area.
  - `areas(cls, *, min_area_m2, kind, id_prefix, exclude) -> tuple[PropArea, ...]`: the unmapped
    cells of one class as polygons (`saearth.generate._propfeatures.PropArea`: closed
    rings in local metres, even-odd, outer and holes together), traced on the cell
    edges, pieces smaller than `min_area_m2` dropped. Ids are
    `worldcover:<class>/<row>_<col>` (lower-case class name; row and column of the
    piece's first cell in row-major order), stable for the same data and box, and they
    sort after `osm:` ids. Tags: `(("landcover", "<class>"), ("source", "esa_worldcover"))`.
    `exclude`: an optional bool grid of cells to leave out as well.
  - Helpers in the same module: `mapped_mask(areas, lo, spacing_m, shape)` (rasterise
    areas onto the grid), `near_points(...)`, `grow`, `shrink`, `enclosed_gaps(mask,
    cells)` (gaps a closing fills).
- **Who uses what.**
  - Forest stands (this lane): `areas(Cover.WOODED, kind="wood", ...)` joins the areas
    `forest.plan` fills, so unmapped woods get stand trees at the preset's spacing rule,
    unchanged. Mapped OSM woods are untouched (their cells are `mapped`). Two
    forest-only exclusions (`saearth.build.glue.forest.land_cover_areas`): cells within
    20 m of a building (garden and street trees, `YARD_M`) and gaps up to ~60 m wide
    between mapped woods (cuts and rides, `CLEARING_CELLS`); pieces under 300 m2 dropped.
  - Farmland and biome lane (not this lane): `unmapped(Cover.CROPLAND)` and
    `unmapped(Cover.GRASSLAND)` (cells) or `areas(Cover.CROPLAND, ...)` /
    `areas(Cover.GRASSLAND, ...)` (polygons) for field ground, fences and hedgerows
    from field boundaries, farm clutter. Tree lines and woods are this lane's; field-edge
    hedges and fences are that lane's.
- **Build switch.** `BuildOptions.land_cover`, default on; recipe setting
  `"land_cover": false` turns it off (not an app switch yet); spike wrapper flag
  `tools/spikes/realterrain.py --no-land-cover`. The same switch also controls the
  farmland lane's land-cover fields. Off, or the source not downloaded: the
  forest is exactly as before (Kiruna byte check, section 1).

## 1. Combined Overpass requests (task 1)

### What changed

- `saearth.fetch.overpass_batch` (new) and `saearth.fetch.mapdata.fetch`: the
  OpenStreetMap queries of every source still missing are captured (each stage run once
  against a throwaway cache with a recording post that answers "empty"; the real cache
  is never touched by that), joined into **one request for the core** (all eleven
  queries: roads, water, building tags, land use, shops, car parks, railways, stations,
  banks, small things, districts) and the ring's land-cover query goes **alone** (it is
  the only ring query). Each part keeps its own box: a global `[bbox:...]` is written
  into each of its query statements (Overpass allows one global box per request; it
  applies to query statements only, exactly like an inline box). After each part a
  derived element `make saearth_part index="k"; out;` marks the end of its output.
- The answer is cut at the markers; each part becomes an answer with the combined
  answer's header (`osm3s`, the data timestamp) and that part's elements in server
  order. Then every stage runs as before against the real cache with a post that answers
  its query from the parts, so each stage checks and stores its answer under **its own
  key, through its own code**. Existing caches stay valid; nothing downstream changed.
- Failure handling: a `remark` (server timeout or memory error) or a missing marker:
  nothing is kept and each source asks alone, as before. Busy after the existing retry
  rule (second server at once, 30 s countdown, both again): every source of that group
  is reported busy and retryable, **without** a dozen more requests.
- Politeness: requests one at a time (unchanged). Before each request to
  overpass-api.de its status page is read (short 10 s GET, `Network.status`, set only
  for the real network) and, when it says no slot is free, the fetch counts down the
  seconds it names (at most 90). A generic User-Agent `SAndboxEarth/0.5.0 (saearth
  engine)` for every fetch stage (`saearth.fetch.USER_AGENT`; no user, machine or project
  details). Seen tonight: the status page answers 406 to curl's default User-Agent.
- `fetch(..., combine=False)` sends one request per source, as before.
- Tests (offline): `engine/tests/test_overpass_batch.py`: every query the stages send
  can be combined; the global-box rewrite; unknown shapes are left alone; one request
  for the core fills exactly the cache entries a request per source fills (a fake
  Overpass that executes combined queries); an incomplete combined answer falls back to
  per-source; a busy one does not fan out; the marker checks; the status-page wait.

### Live check: the split is faithful (tested against the public server)

`local/spikes/m55/livecheck.py`: a 1 x 1 km core at Lock Haven, the eleven core
queries once combined (one request) and once one by one (eleven requests), each into
its own empty cache, then every cache entry compared element by element.
Run at 02:43 to 03:07 UTC on 2026-11-28, one request at a time (measured):

- **Combined**: 1 request, the eleven cache entries written within about a minute of
  the start (the file times; the script's timing line was lost to a truncated log).
- **One by one**: 10 requests over 23.5 minutes (each 27 to 48 s on the server, plus
  busy waits: overpass-api.de answered busy repeatedly, the 30 s countdown ran several
  times, and the railway source's second query, stations, failed after the full retry
  rule). One source (districts) was answered by the fallback server
  `overpass.kumi.systems`.
- Compared element by element, parsed: **9 of 9 comparable entries identical** (roads
  4,830 elements, water 246, building tags 4,409, land use 5,116, shops 69, car parks 44,
  railway lines 136, banks 148, small things 347; stations empty in both). The tenth,
  districts, differs (682 against 675 elements) because the fallback server's data
  timestamp was **2026-07-28**, four months older than overpass-api.de's (2026-11-28):
  not the split, a stale mirror.

Finding (measured): the second public server serves a database months behind the main
one. A fetch that falls back to it mixes OpenStreetMap snapshots across sources of one
map. The combined request makes that less likely (one request, one server, one
timestamp for all eleven sources); the per-source fallback can still do it. Each cache
entry records its `osm_base`, so the mix is visible. Left for the owner: drop the second
server, or keep it and note the timestamp in the download report.

### Existing maps download nothing (measured)

`local/spikes/m55/fetchproof.py` runs `mapdata.fetch` for the five maps in a copy of the
owner's library (`local/spikes/m55/library`, the cache copied as it was) with a network
whose post, get and download all raise and are counted:

    bellefonte-pa            16 cached                         network calls: 0
    lock-haven-pa            16 cached                         network calls: 0
    rural-test   16 cached                         network calls: 0
    cochem                   15 cached, land_cover missing     network calls: 1 (WorldCover)
    kiruna                   15 cached, land_cover missing     network calls: 1 (WorldCover)

Every source that existed before tonight is found in the cache for all five maps; the
only thing a fetch would download is the new optional `land_cover` source (about
150-300 KB). (Bellefonte, Lock Haven and Rural Test show 16 because their land cover
was fetched into this copy for section 3.)

### Built output is byte-identical (measured)

Kiruna, built twice from the same cache (copies of the owner's, as downloaded before
tonight) and the same snapshot of `data/presets`, at the same moment, twice over:

1. First pair (22:10): "before" = the engine tree with this lane's changes taken out
   (`local/spikes/m55/make_before.py`: `fetch/` as before tonight, the forest,
   cached-read, runner, options and pipeline hunks removed); "after" = the same tree
   with them. `tools/spikes/outhash.py`: **SAME**, 3,152 files, 871.5 MB.
2. Second pair (23:30, the final code, after the mask change, the layer's move to the
   props stage and `--no-land-cover`): "before" = the final tree with the build-side
   wiring taken out (the land-cover layer and its woods in the pipeline, the forest
   glue as before tonight; `make_before2.py`); the fetch modules and cached reads stay,
   because the farmland lane now imports them, and a build reads only the cache.
   **SAME**, 3,153 files, 871.5 MB (`local/spikes/m55/hash-kiruna-before3.json`).

Kiruna has no land cover downloaded, so the switch is on but finds nothing. (Snapshots
were needed because other lanes changed generator code and presets during the night; a
first attempt failed on another lane's in-progress preset change.)

## 2. Overture as the main source (task 2)

### What was built

- `saearth.fetch.overture` (new): any Overture `theme/type` for a box, read with the
  reader buildings already use (STAC file boxes, parquet footer statistics, one range
  request per row group), rows kept as plain JSON (geometry as WKB), cached by release,
  type, columns and box, offline-testable, one replaceable range GET. Types with column
  lists: `transportation/segment`, `transportation/connector`, `base/land`,
  `base/land_use`, `base/land_cover`, `base/water`, `base/infrastructure`,
  `divisions/division_area`. Helpers: `osm_record(row)` (the engine's `osm:way/123`
  from a record id `w123@4`), `datasets(rows)` (per-dataset counts for credits).
- No new dependency (pyarrow was already one).
- Not built: converters from these rows to the engine's per-source layers, and the
  per-recipe source pin. Why not tonight, and the plan: decision 0014.

### York: what Overture has against OpenStreetMap (measured, `local/spikes/m55/york.py`)

The York core box (6 x 6 km), Overture release 2026-11-18.0 against Overpass data of
2026-11-28 03:08 UTC. Lengths and areas inside the core.

Reading Overture for this box: 8 types, 183 MB transferred in 83 requests, about 62 s
(segments 34 MB / 13.8 s, connectors 3.1 MB / 3.5 s, land 26 MB / 7.0 s, land use
6.7 MB / 5.7 s, water 21.8 MB / 5.3 s, infrastructure 22.9 MB / 10.4 s, land cover
23 MB / 5.3 s, division areas 42 MB / 11.1 s). Most bytes are row groups shared with
the neighbourhood: a 6 km box costs about ten times the OpenStreetMap answer (17 MB for
all twelve Overpass sources).

Roads (OSM ways against Overture road segments, km):

| class | OSM | Overture |
|---|---|---|
| service | 314.1 (3,213 ways) | 313.6 (2,989 segments) |
| residential | 251.5 (1,046) | 251.7 (2,333) |
| footway | 65.4 (1,440) | 64.7 (731) |
| tertiary | 46.3 | 46.4 |
| primary | 31.3 | 31.8 |
| secondary | 17.4 | 17.6 |
| motorway (+ links) | 12.1 + 3.7 | 15.8 (links folded in, `subclass=link`) |
| trunk (+ links) | 12.1 + 1.2 | 13.3 |
| unclassified | 12.7 | 12.7 |
| pedestrian | 4.4 | 0.2 |
| "unknown" (TomTom only) | 0 | 10.3 (193 segments) |
| total | 793.1 | 798.2 |

- Geometry and classes agree almost exactly: Overture's roads are OpenStreetMap's (7,325
  of 7,529 segments carry an OSM record id), split at every junction (2.2 segments per
  residential way). 204 segments come from TomTom alone (10.3 km of class "unknown",
  no OSM counterpart): Overture **adds** roads OSM lacks here, untyped.
- `pedestrian` areas/ways mostly missing in Overture (4.4 km against 0.2).
- Way tags, share of road ways or segments: lanes OSM 10 %, Overture none;
  sidewalk OSM 4 %, Overture none (only separately mapped sidewalks, `subclass=sidewalk`);
  maxspeed 8 % / speed_limits 7 %; surface 40 % / 37 %; width 1 % / 1 %; oneway 17 % /
  access_restrictions 22 % (heading-based); layer: level_rules 1 %.
- Connectors carry the OSM node id (`n8838186677@2`; 9,809 of 10,081), so junction
  nodes keep `osm:node/...` ids; shape points between connectors have no id.
- Node tags: **present in Overture `base/infrastructure` as points with the OSM node
  id**: crossings 680 / 680, traffic signals 163 / 163, stop 130 / 130, give way 11 / 11,
  power poles 130 / 130, single trees (`base/land`, class tree) 551 / 551, benches
  10 / 10, hydrants 3 / 3. So a road converter could rejoin them by node id.
- Railways: standard gauge 31.1 km in both.

Areas (closed OSM ways only on the OSM side; Overture polygons, km2):
- Land use is OpenStreetMap's, one to one, with its tags (`source_tags`) and ids:
  industrial 1.49 / 1.49, quarry 0.98 / 0.98, college 0.72 / 0.72, retail 0.52 / 0.51,
  residential 0.50 / 0.50, commercial 0.44 / 0.44, recreation ground 0.37 / 0.38,
  pitch 0.28 / 0.30, scrub 0.15 / 0.15. Overture also has the multipolygon relations
  the simple OSM count missed (golf course 0.74, river 0.50). 3,461 of 3,462 base rows
  carry OSM `source_tags` and an OSM record id.
- Overture `land_cover` (WorldCover-derived): 107 polygons for the whole box, zoom
  8-15, forest 2.40 km2, shrub 5.06, barren 1.34, **urban 0.48** (the city of York!):
  generalised far beyond use at 10 m. The raw WorldCover window (section 3) is the right
  source for the core.
- Divisions: 20 areas (locality 9, neighbourhood 4, ...) against 42 OSM neighbourhood
  nodes: OSM's place nodes stay the source of district names.

Conclusion (inferred from the numbers): Overture's base themes and road network here
are OpenStreetMap's own data, a few weeks older, keyed by the same ids, plus TomTom
roads. For our layers it removes the load on the public Overpass server but not the
dependence on OpenStreetMap; what it lacks are the way tags we use for lanes and
sidewalks, pedestrian areas, and the detail layers. Decision 0014 has the table.

### A converter keeps the ids and the layer (prototype, measured)

`local/spikes/m55/ovprops.py` (spike code, not the engine) rebuilds the `land_use`
layer (trees, tree rows, land-use areas, street furniture) from Overture `base/land`,
`base/land_use` and `base/infrastructure` rows: each row's OSM record id becomes the
element id, its `source_tags` the tags, the props query's own tag lists the filter;
shape points and the ring ways of multipolygons get synthetic ids above 2^52 (never a
feature id). The result goes through the engine's own Overpass parser and
`build_prop_features`, and is compared with the layer from Overpass:

| | York | Lock Haven |
|---|---|---|
| area ids (Overpass / Overture / shared) | 742 / 741 / 741 | 708 / 708 / 708 |
| point ids | 877 / 877 / 877 | 398 / 398 / 398 |
| tree rows | 3 / 3 | 53 / 53 |
| areas by kind, km2 (Overpass / Overture) | equal to 0.01 except parking 0.88 / 0.94, sport 0.78 / 1.15 | equal except wood 163.98 / 163.12, reserve 799.0 / 789.6, residential 5.13 / 5.54 |
| points by kind | all equal (trees 551, signals 163, stops 130, ...) | all equal (trees 354, signals 27, ...) |

The remaining differences are data age (Overture's OSM snapshot is weeks older than
Overpass's) and how very large multipolygons are clipped; the ids, which hand edits
key on, are the same. Inferred: the same holds for `water` (base/water carries
`source_tags` and record ids too). Not built into the engine tonight: the converter as a
fetch stage, choosing it per map (pinned in the recipe), and the byte check of a build
from it.

## 3. Land cover inside the core (task 3)

### Source chosen: ESA WorldCover 10 m, read directly

- `saearth.fetch.worldcover` (new): one window of the public cloud-optimised 3 x 3
  degree tile(s) on AWS Open Data, read with our own small TIFF directory reader and
  zlib (rasterio's file-like `opener=` failed inside rasterio 1.5.2 with an internal
  `_handle_crswkt` error, and GDAL's `/vsicurl` would bypass the replaceable network
  function). Checked pixel for pixel against GDAL reading the same window: identical
  (660 x 840 pixels near Rural Test).
- Cost per map (measured): Rural Test 147 KB in 2 requests (1.6 s), Lock Haven 157 KB
  in 3, Bellefonte 306 KB in 3, York 73 KB. The tile's own metadata says
  `license: CC-BY 4.0`.
- Overture `land_cover` was evaluated and not chosen (section 2: 107 generalised
  polygons for York, "urban" 0.48 km2 for a city of 6 x 6 km).
- Licence review and the owner's acceptance: decision 0015 (accepted, owner 2026-11-27).

### The layer and the rule

Interface at the top of this note. The forest takes the unmapped `WOODED` (and
`SHRUB`, as scrub) cells, less two exclusions, as wood areas that `forest.plan` fills
with the unchanged stand rule (6 m spacing, ragged thinned edge, slope and rock rules,
clearances):
- within 20 m of a building (Overture footprints): garden and street trees, which the
  satellite sees as tree cover; left to the props stage;
- gaps up to about 60 m wide between mapped woods (a closing of 3 cells): mappers leave
  power-line cuts, pipelines, rides and tracks out of a wood on purpose. Before this
  rule, Bellefonte's straight cuts through its mapped forest filled with trees
  (`local/spikes/m55/pics/bellefonte-pa-landcover.png` shows them now kept open).
Pieces under 300 m2 are dropped. New areas have ids `worldcover:wooded/<row>_<col>`,
sorted after every `osm:` id, so where a cell-edge outline overlaps a mapped wood the
point goes to the mapped wood: the trees inside mapped woods are exactly those of a
build without land cover (unit test `test_mapped_woods_keep_their_trees_when_land_
cover_adds_a_neighbour`).

### What the data says (measured, `lcstats.py`, `canopy.py`, `picture.py`)

| | Rural Test | Lock Haven | Bellefonte | York |
|---|---|---|---|---|
| core under mapped OSM land use (every land-use area, `mapped_land_use`) | 21.1 % | 70.8 % | 69.4 % | 25.7 % |
| WorldCover tree cover, whole core | 39.2 % | 64.1 % | 61.9 % | |
| WorldCover tree cover inside mapped OSM woods | 99.2 % | 98.8 % | 99.4 % | |
| tree cover outside mapped land use | 29.4 % | 11.5 % | 9.1 % | |
| left to the town (within 20 m of a building) | 7.3 % of the core | 2.5 % | 3.1 % | |
| kept open between mapped woods (cuts, rides) | 0.1 % | 2.4 % | 2.8 % | |
| woods added (pieces of 300 m2 or more) | **7.93 km2 (22.0 % of the core), 365 areas** | 2.31 km2 (6.4 %), 512 areas | 1.06 km2 (2.9 %), 448 areas | 2.73 km2 |
| mapped OSM wood in the core | 0.43 km2 | 15.6 km2 | 15.7 km2 | 0.28 km2 |

The mask first took only the props stage's areas (land use, woods, parks, car parks);
the advisor review pointed out that this left schools, colleges, quarries, stadiums
and hospitals unmasked and counted nature reserves (a designation, not a cover) as
mapped. With every land-use area and without designations, the added woods changed by
-0.14 km2 at Lock Haven, -0.08 at Bellefonte, -0.16 at York (campus groves and quarry
edges no longer planted) and +0.06 at Rural Test (a reserve no longer masks).

Against spike 52's independent estimate from the surface model (Rural Test: real tree
cover 8 to 25 % of the core, the map data holding 5 to 14 % of it): the added 22.0 %
plus the mapped 1.2 % lies inside that range, near its top. Cell by cell
(`canopy.py`, spike 52's height-above-envelope grid):
- 88 % of the Rural Test cells the surface model calls tall (5 m or more above the
  local floor) on open land outside mapped woods are WorldCover tree cover;
- WorldCover's unmapped tree cells are tall in the surface model as often as mapped OSM
  woods are (35 % against 38 %; the surface model's opening flattens wood interiors, so
  neither is near 100 %); its cropland and grassland cells are tall in 2 %.
- Bellefonte: WorldCover's unmapped tree cells are tall in only 6 %; these are mostly
  thin edges along mapped woods and town trees, where the 30 m surface model shows
  little. The added area there is small (3.2 % of the core).

Narrow tree lines: 10 m cells keep strips of one cell and more (the Rural Test
valley strips, field-edge belts and the stream lines at Lock Haven are kept); single
rows of trees narrower than about 10 m show broken or not at all; lone field trees and
single-row hedges are lost (as spike 52 predicted). Mapped `natural=tree_row` lines are
still planted by the props stage as before.

### Builds before and after (measured from the build logs; nothing seen in game)

Built with the engine CLI into private libraries: "off" in `library-b` with
`"land_cover": false` in the recipe, "on" in `library-on2` with the final code (every
land-use area masked). Same cache otherwise. The tree changed under the builds: the
farmland lane's code went live during the night (its field hedgerows appear in the
later builds), so Rural Test off (built before it) and on differ in that too; Lock
Haven and Bellefonte off and on both have it. Triangles: 18 per stand tree (6 leaf cards
and a 3-sided trunk) plus a 12-triangle trunk box in collision.

| | Rural Test off | Rural Test on | Lock Haven off | Lock Haven on | Bellefonte off | Bellefonte on |
|---|---|---|---|---|---|---|
| woods added from land cover | | 7.98 km2, 363 areas | | 2.32 km2, 512 areas | | 1.08 km2, 451 areas |
| stand candidates at 6 m | 12,164 | 233,482 | 435,442 | 498,497 | 441,489 | 470,639 |
| stand trees | 10,213 | **174,220** (+164,007) | 385,045 | **418,000** (+32,955, +8.6 %) | 381,079 | **393,517** (+12,438, +3.3 %) |
| edge thicket (map edge) | 796 | 796 | 20,192 | 20,192 | 11,240 | 11,240 |
| trees in forest models | 11,009 in 27 tiles | 182,508 in 517 tiles | 405,874 in 454 tiles | 439,260 in 509 tiles | 392,955 in 488 tiles | 407,357 in 531 tiles |
| forest models / stand-ins | 27 / 27 | 517 / 502 | 457 / 444 | 512 / 499 | 488 / 478 | 531 / 522 |
| largest forest model (vertices; limit 64,000) | 43,680 | 52,020 | 63,780 (1 split) | 63,780 (1 split) | 63,870 | 63,870 |
| model ids left (of the install's free ids) | 10,766 | 9,732 | 9,999 | 9,871 | 9,935 | 9,797 |
| world-cell pointer nodes (stock 70,000; plugin 140,000) | 60,947 | 79,536 | 75,021 | 78,495 | 76,563 | 80,447 |
| render triangles added (forest) | | +2.95 M | | +0.59 M | | +0.22 M |
| collision trunk boxes added (stand trees) | | +164,007 | | +32,955 | | +12,438 |

Rural Test "on" also carries 7,492 hedgerow trees and 184 fields from the farmland
lane's use of the same layer (not this lane's work); its street models went from 429 to
494 and its world cells include them.

Mapped woods: on real geometry (`local/spikes/m55/subset.py`, flat ground, no
keep-outs), every stand tree of the mapped woods is kept when the land-cover woods are
added: Lock Haven 406,006 of 406,006, Bellefonte 406,027 of 406,027, Rural Test 10,740
of 10,740. In the full builds the counts differ slightly because land-cover trees next
to mapped woods take their own cells and keep-out space (the thicket at Lock Haven is
unchanged, 20,192 in both). The stand-ins (crowns) follow the stands, so they change
only where trees were added.

The limits (measured numbers, inferred meaning):
- World-cell pointer nodes: every map already passes the stock 70,000 and relies on the
  runtime plugin's 140,000; with land cover Rural Test goes to 79,536, Lock Haven to
  78,495 and Bellefonte to 80,447, within the raised pool.
- Model ids: about 130 (Lock Haven) to 1,030 (Rural Test) more; at least 9,700 left.
- Forest models and stand-ins: Lock Haven on 499, Rural Test on 502, Bellefonte on 522
  stand-ins (from 444, 27 and 478). The most that runs in game today is Bellefonte's
  owner build, 470. **All three are above that precedent**, by 30 to 50: the land cover
  adds a little wood to many tiles that had none, and each such tile gets a forest model
  and a stand-in (Bellefonte: +44 models for +3.3 % trees). Spike 27 counted at most 707 stand-ins
  in the render list with the dense forest, against the game's 1,000; whether 30 more
  forest stand-ins in the whole map move that peak is not known without a game run.
- Vertex limit per model: unchanged (the existing split rule; no new split needed).
- Frame rate: not measured. Lock Haven gains 8.6 % trees, Bellefonte 3.3 %; Rural Test
  goes from almost none to fewer than Bellefonte or Lock Haven already carry.
- A possible cut if the stand-in count matters in game (not done): skip land-cover
  woods smaller than a threshold in tiles that have no other wood, so no tile gets a
  forest model for a few trees.

### Lowering the terrain under woods by a canopy height: evaluated, not done

Spike 52 noted that the elevation (Copernicus GLO-30) is a surface model, so unmapped
woods stand as bare humps. Measured on spike 52's 10 m grid of height above a local
lower envelope (`canopy.py`), Rural Test, open land:
- WorldCover's unmapped tree cells: median 2.7 m above the envelope, 75th percentile
  7.0 m, 35 % at 5 m or more; mapped OSM woods: median 3.3 m, 38 % at 5 m or more;
  cropland and grassland cells: median 0.0 m, 2 % at 5 m or more.
- So under most wooded cells the 30 m surface model already sits within a few metres of
  the ground (radar penetration and the 30 m footprint smooth the canopy), and under a
  third it stands 5 to 15 m high.

A constant "canopy height" cut under every wooded cell would therefore dig pits where
the model is already near the ground; a per-cell cut by the height above the envelope
would remove the humps, but it changes the terrain under roads, streams and water levels
(spike 52's floating water is the same surface-model effect) and belongs with the
terrain lane's rules, not here. Not simple and not clearly right: **not done**. What
land cover does change: the humps of unmapped woods now carry stand trees, so they read
as wooded hills rather than bare ones. Recommended for the terrain lane: a canopy
correction limited to WorldCover tree cells where the height above the envelope is
5 m or more, smoothed, applied before the water-level and road-grading rules, and
checked against mapped woods (which have the same humps today).

## 4. York, Pennsylvania end to end (task 4)

Recipe `recipes/york-pa.json` (core 6 km, ring 15 km) in an empty private library
(`local/spikes/m55/library-y`), fetched with `mapdata.fetch` (the app's download step)
on 2026-11-28 at 03:08 UTC.

**Not met as asked:** "the public Overpass service switched off where Overture
suffices". No Overture-to-layer converter is wired into the engine (section 2), so every
OpenStreetMap layer still came from Overpass, now as two requests. The evidence that
Overture would suffice for the `land_use` layer is the prototype converter (York 741 of
742 area ids and 877 of 877 point ids the same; section 2).

### Timing (measured)

| step | time |
|---|---|
| the core's eleven OpenStreetMap queries, **one combined request** | 57.5 s (0.1 to 57.6 s) |
| elevation, core and wide (Copernicus, 4 tiles) | 6.6 s |
| scenic ring elevation | (cached from the step before) |
| the ring's land-cover query (Overpass, alone) | 56.1 s |
| land cover (WorldCover, 73 KB) | 2.9 s |
| roads, water ... (all answered from the combined request) | under 1 s together |
| buildings (Overture, footprints and parts) | 12.1 s |
| places (Overture) | 5.4 s |
| **total, empty cache to complete** | **141.8 s, 16 of 16 sources, 2 Overpass requests, no busy answer** |

Cache sizes: OpenStreetMap 17 MB (the ring's land cover 8.8 MB of it), elevation 86 MB,
Overture 34 MB, WorldCover 73 KB. All eleven core answers carry the same data
timestamp (one snapshot). For comparison, the same eleven queries one by one for a
1 x 1 km box took 23.5 minutes tonight with the server busy (section 1).

### The layers against Overture

Section 2 ("York: what Overture has").

### The York build

Built once in `local/spikes/m55/library-y` after the fetch (the two scans first: the
build refuses without them). **It failed at "Terrain tiles", tile 560 to 568 of 576,
after 41 minutes**: `ValueError: vertex 2951 y=-285.224 m is outside the COL3 range of
+-255.99 m around the model origin` in `writers/col.py`, from a part's triangle-mesh
collision (`pipeline.write_part`). That is the collision file format's coordinate
limit (COL3 stores vertices as 16-bit fixed point, +-256 m from the model origin): some
piece of collision geometry was assigned to a tile model while lying 285 m south of
that model's origin. Stand trees cannot cause it (their collision is boxes, not a
triangle mesh, and each tree belongs to the tile it stands in; inferred from the code,
not tested). Since no build log is written on failure, the pool estimates were not
reached.

**Tested: land cover is not the cause.** The same York build with `"land_cover": false`
(which also turns off the farmland lane's land-cover fields) fails at the same place
with the same vertex (`vertex 2951 y=-285.224 m`, 32 minutes,
`local/spikes/m55/logs/york-build-nolc.log`). The fault is in another lane: a piece of
York's map data (a long structure, wall, fence, deck or walk run assigned to one
tile) produces collision 285 m from its tile's origin, past the COL3 format's +-256 m
limit, and the builder does not split or re-origin it. A third build with land cover on
and `"farmland": false` fails identically (same vertex, `york-build-nofarm.log`), so the
farmland lane is ruled out too; the piece comes from an older stage (roads, bridges,
streetscape, buildings or the map edge). This is the limit York hit: the collision coordinate range per model, before any pool or id limit.

## Files

Engine (this lane):
- `engine/src/saearth/fetch/overpass_batch.py` (new): combine, split, capture, replay.
- `engine/src/saearth/fetch/mapdata.py`: combined requests, status-page wait, the
  `land_cover` source, `capture_queries`, `land_cover_bbox`, `Network.status`.
- `engine/src/saearth/fetch/worldcover.py` (new): WorldCover window reader and cache.
- `engine/src/saearth/fetch/overture.py` (new): any Overture type by box.
- `engine/src/saearth/fetch/__init__.py`: `USER_AGENT`; `roads.py`, `dem.py`,
  `geocode.py`, `overture_buildings.py` use it.
- `engine/src/saearth/generate/landcover.py` (new): the layer, masks, polygons,
  `mapped_land_use`.
- `engine/src/saearth/build/cached.py`: `core_land_cover`, `land_use_docs`.
- `engine/src/saearth/build/glue/forest.py`: `land_cover_layer`, `land_cover_areas`,
  `extra_areas` of `plan`.
- `engine/src/saearth/build/pipeline.py`: the layer after the props stage, its woods
  into `forest.plan`.
- `engine/src/saearth/build/options.py` (`land_cover`), `runner.py` (`land_cover` as an
  optional source), `engine/src/saearth/api/mapdata.py` (texts).
- `tools/spikes/realterrain.py`: `--no-land-cover`.
- Tests: `engine/tests/test_overpass_batch.py`, `engine/tests/test_core_land_cover.py`.
- Docs: this note, `docs/decisions/0014-overture-as-main-source.md` (proposed),
  `docs/decisions/0015-core-land-cover.md` (accepted, owner 2026-11-27).

Spike scripts and outputs: `local/spikes/m55/` (`livecheck.py`, `fetchproof.py`,
`make_before.py`, `build.sh`, `chain.sh`, `lcstats.py`, `canopy.py`, `picture.py` and
`pics/`, `maskcheck.py`, `subset.py`, `york.py`, `ovcheck.py`, `ovprops.py`,
`logstats.py`, `logs/`). Private libraries there: `library` (copy of the owner's cache
plus land cover), `library-b` (off builds), `library-on2` (on builds), `library-k2/k3`
(Kiruna byte check), `library-y`, `library-y2` (York). Engine snapshots for the byte
check: `local/m55before`, `local/m55after` (outside `local/spikes` because the engine
finds `data/` by its depth below the repository).

## What is left

1. Wire the Overture converters as fetch stages (`land_use` first, then `water`), with
   the data source pinned per map in the recipe; then a York fetch with Overpass only
   for roads, rail and the detail layers (decision 0014).
2. Owner: the stale fallback server (`overpass.kumi.systems` answered with data four
   months old); keep, drop, or report the timestamp.
3. In game: Rural Test with land cover (trees in the reported spots 135-139), and the
   forest stand-in count (499 to 522 against 470 in game today).
4. The farmland lane should take its mask from `mapped_land_use` too (section at the
   top).
5. York's COL3 range failure (another lane: tiles or the piece assigned to them).
6. The ring could take WorldCover too (decision 0013's open question); and a terrain
   canopy correction for the terrain lane (section 3).
7. App: credits lines for WorldCover and the Overture themes (decisions 0014, 0015); a
   `land_cover` app switch if wanted.
