# Overture buildings: reading a box, coverage, cleaning, budget

Done on 2026-11-24 without the game. Release 2026-11-18.0 (the latest in
https://stac.overturemaps.org/catalog.json on that date). Everything below was run on
the dev machine; nothing here was seen in game.

## Why

The owner, who knows the town: driving North Fairview Street away from the university
there is "a neighborhood with a lot of housing, mix of student and families. It's all
field and grass and trees in our mod", and it goes on like that through Flemington to
Mill Hall. OpenStreetMap has 1287 buildings in the 6 x 6 km core and none has a height.
Decision 0008 already picked Overture for production; its buildings theme merges
OpenStreetMap with machine-learning footprints.

## Reading a box without the planet

The buildings theme is 512 GeoParquet files (278 GB) per type. Three facts make a box
cheap to read:

1. The STAC collection of a type
   (`https://stac.overturemaps.org/<release>/buildings/building/collection.json`, 109 KB)
   lists the bounding box of every file; the files are spatially partitioned. Lock
   Haven falls in one file of 512 (`part-00057`, 618 MB). Each file's STAC item gives
   its https link and size.
2. Each file's footer (1.5 MB here) holds min/max statistics of the `bbox.xmin` ..
   `bbox.ymax` columns per row group (256 row groups of about 2.4 MB). Two row groups
   meet the Lock Haven core.
3. S3 answers HTTP range requests, so only the footer and those two row groups are
   transferred.

Measured for the Lock Haven core (buildings type, release 2026-11-18.0, Windows dev
machine on a home connection; "peak" is the process's peak working set):

| Route | Transferred | Requests | Time | Peak memory | Notes |
|---|---|---|---|---|---|
| **pyarrow + own range reads (chosen)** | 6.7 MB | 6 | 4.3 s | 205 MB (55 MB is imports) | STAC to pick files, footer stats to pick row groups, one range read per row group |
| same, also `building_part` | 11.9 MB | 11 | 6.6 s | 205 MB | parts add 5.1 MB for no rows here |
| same, first version without coalescing | 6.6 MB | 92 | 33 s | 112 MB | one request per column chunk |
| DuckDB 2.0.1 + httpfs, the one known file | 6.2 MiB | (n/a) | 2.4 s | 131 MB | needs the file picked first (STAC) |
| DuckDB 2.0.1 + httpfs, glob over the release | 412.7 MiB | (n/a) | 43.9 s | 2.27 GB | reads all 512 footers |
| overturemaps 2.1.1 CLI (`download --bbox`) | about 8.5 MB | (n/a) | 3.2 s | 152 MB | bytes from the network-card counter, approximate |
| pyarrow route, 40 x 40 km box | 32.0 MB | 21 | 19.6 s | 403 MB | 3 files, 35,306 buildings |

The pyarrow rows use the engine's padded core box (5864 rows). The DuckDB, CLI and
uncoalesced rows were measured earlier on a slightly wider hand-made box (3.2 km each
way, 5994 rows); the difference in bytes is small because the same two row groups are
read.

A second read of the same box comes from the cache in 0.09 s with no request.

DuckDB also downloads its httpfs extension (17.5 MB) from extensions.duckdb.org into
the user profile at first use: a second network dependency, outside our cache and hard
to bundle. The overturemaps CLI does the same STAC and row-group pruning but brings
click, tqdm, pyfiglet, colorama, orjson and shapely, and its network calls cannot be
swapped for a test double. The chosen route needs only pyarrow, and its one network
function (`RangeGetter`: url and optional byte range) is replaced by a fake in the
tests, which write a small GeoParquet file and check that the far file and the far row
group are never read.

## What Overture has for Lock Haven

Inside the padded box: 5864 features, 1323 from OpenStreetMap and 4541 from Microsoft
ML Buildings. No Google Open Buildings and no Esri Community Maps here (the 40 km box
has 984 Esri ones, around other towns). No building parts.

- Every one of the 1287 buildings the Overpass path builds is in Overture, found by the
  OSM record id each Overture row carries (`w1318919251@1`).
- Heights: no mapped height at all. 4539 of the 4541 Microsoft footprints carry a
  Microsoft height, and 941 of the 1323 OpenStreetMap footprints also got one from
  Microsoft (Overture records the source per property: `/properties/height` from
  `Microsoft ML Buildings`). Floors: 13, all from OSM. Roof data: none. Names: 203.
- Microsoft heights are low: median 3.5 m (p10 1.9, p90 5.0, max 16.9) on Microsoft
  footprints; OSM houses that have one have a median of 4.5 m (147 houses); the 12
  buildings with both a floor count and a Microsoft height have a median of 2.45 m per
  floor (a 4-floor dormitory at 10.6 m, a 2-floor house at 4.9 m, a 6-floor school at
  7.0 m). 544 rows are under 2 m (497 of the buildings kept in the core).
- Licences in the rows: OpenStreetMap ODbL-1.0, Microsoft ML Buildings ODbL-1.0.
- Footprints: Microsoft outlines are nearly all squared already (corners 0.1 to 0.3
  degrees off), median 4 corners, p90 8, at most 31. Areas p10 58 m2, median 133 m2,
  p90 245 m2, largest 5152 m2.

## What the engine does with it

`saearth.fetch.overture_buildings` reads and caches the box (key: release, types and
box; the parsed rows stored as canonical JSON named by their SHA-256). The default
release is pinned; `"latest"` is resolved to an id before the key is made. Overture
keeps a release about 60 days, so 2026-11-18.0 leaves the bucket around mid-January
2027: a box already cached keeps working, a new box then needs `DEFAULT_RELEASE` bumped
or `"latest"`.

`saearth.model.building_sources.overture_raw` puts the rows into the raw form the
existing building model reads, so all later rules run unchanged:

- IDs are GERS IDs (`gers:<uuid>`); the OSM ID of an OSM-derived footprint is kept on
  the building (`Building.osm_ref`).
- Vertices become nodes keyed by their coordinates at 1e-7 degrees, so OSM footprints
  that share a corner share a node again and the attached-wall rule still works.
- With the Overpass data for the box at hand (the dev setup), an OSM-derived footprint
  takes its OSM tags as they are: `building=roof` canopies, amenity and shop uses,
  names, addresses; campus outlines are copied too. Without it, tags are made from
  Overture's `class`, `names`, floors, mapped height and roof fields, and Overture
  classes the OSM table lacks (`shelter`, `library`, `post_office`, ...) and its
  `subtype` decide the class.
- A height from a machine-learning dataset is never written as a mapped height; it is
  kept as an estimate.

Of the 1287 OSM buildings, 1280 come out identical to the Overpass path in class,
building value, name and shared walls; 7 differ (3 untyped buildings now classed
commercial from Overture's subtype, the rest now attached to a Microsoft neighbour).

`saearth.generate.building_clean.clean_machine_footprints` then cleans the Microsoft
footprints only (mapped footprints are never changed):

| Step | Lock Haven core |
|---|---|
| Machine footprints in the core | 4401 |
| Squared (all edges within 12 degrees of two axes) | 4389 |
| Thinned to 16 points | 13 |
| Dropped, under 20 m2 | 34 |
| Dropped, 30 % or more shared with a mapped or larger footprint | 0 (Overture had already removed twins) |
| Dropped, reaching more than 0.5 m into a drawn carriageway | 95 (53 service, 41 residential, 1 primary) |
| Dropped, standing in mapped water | 1 |
| Kept | 4271 |
| Newly marked attached (outline within 0.6 m of a neighbour for 3 m or more) | 130 |

The carriageway test uses the roads as drawn, widened to the game's lanes (8.2 m for a
1 + 1 road), so a footprint at the edge of a narrow street can be dropped although it
stands off the mapped kerb. Mapped buildings in the same place are flagged, not
removed, as before (51 in this build, 45 with Overpass).

Heights (`decide_heights`): mapped height first, then floors times the class's storey
height, then the class rule by footprint area. A Microsoft height replaces the class
rule only when it is more than 1 m taller (`ESTIMATE_POLICY = "raise"`). With the
numbers above that is 132 buildings (2.4 %); 4554 keep the rule; 13 use their floors;
none has a mapped height. `estimates="use"` (the estimate is the wall height whenever
present) would give 4686 estimated walls and a visibly lower town. This is the first
open question for the owner.

Roofs: 2576 gabled and 910 hipped (up from 442 and 122), 2020 flat, 52 canopies.

Classes of the Microsoft footprints, all untyped and so decided by area: 3558 house,
402 garage, 222 commercial (300 to 1500 m2), 60 shed, 19 industrial, 10 university (on
the campus). 36 of the "commercial" ones are in the owner's corridors below (median
403 m2): in a residential street these are more likely apartment blocks or a row of
houses seen as one roof, drawn as a flat two-storey shop box.

## The owner's neighbourhood

North Fairview Street is about 1 km long and wholly inside the core: it runs from
Bellefonte Avenue north to West Water Street at the campus. Away from the university
is south: South Fairview Street, then Bellefonte Avenue west to Flemington. Mill Hall's
village point lies 320 m outside the core's south edge. Buildings with their centre
within 150 m of the street (or 500 m of a place):

| Where | Overpass | Overture | of which machine |
|---|---|---|---|
| North Fairview Street | 62 | 224 | 162 |
| South Fairview Street | 11 | 442 | 431 |
| Bellefonte Avenue west of Fairview (towards Flemington) | 18 | 425 | 407 |
| Flemington village, 500 m | 13 | 528 | |
| Core corner towards Mill Hall, 500 m | 23 | 76 | |

The "field and grass" south of North Fairview is where most of the new houses are.

## Budget

Built with `tools/spikes/realterrain.py --roads --water --buildings --buildings-source
overture --out <scratch>` (no game), and the same with the default source:

| | Overpass (1287) | Overture (5558) | Limit |
|---|---|---|---|
| Largest tile model (tile 277) | 5437 vertices, 5591 faces | 5452 vertices, 5600 faces | 65535 |
| Largest tile collision (tile 277) | 4246 vertices, 5458 faces, 69,260 bytes | 4252 vertices, 5467 faces, 69,368 bytes | 65535; 72 KB loaded in game (spike 06) |
| Largest stand-in | 1634 vertices, 837 faces | 1969 vertices, 1002 faces (tile 225) | 65535 |
| Building triangles, all tiles | 25,493 in 126 tiles | 89,642 in 342 tiles | |
| Most buildings in one tile | 76 | 97 (tile 225: 2628 vertices, 1362 triangles of building) | |

The largest tiles are downtown, where the road surface dominates; buildings add little
there because downtown was already mapped. No tile is near a limit and no collision
entry is larger than the 72 KB already loaded in game, so no split rule was needed.
Building stages take 13 s (Overpass path: 0.5 s) and the meshes 14 s (3.6 s).

## Attribution

The build prints the inputs and the credits for the datasets of the buildings actually
kept (`BuildingInputs.describe()` and `.credits(building_set)`). For this build:

> © OpenStreetMap contributors. Available under the Open Database License
> (https://www.openstreetmap.org/copyright). Global ML Building Footprints. Licensed by
> Microsoft under the Open Database License. Buildings from Overture Maps Foundation,
> overturemaps.org, release 2026-11-18.0.

Wording from https://docs.overturemaps.org/attribution/ ("Last updated on May 15,
2026"). Google Open Buildings and Esri Community Maps (CC BY 4.0 each) are added only
when a map uses them. The spike script prints these lines; writing them into the map
folder is not wired yet.

## Not tested, and what to photograph

Nothing from Overture has been seen in game. Worth a picture: South Fairview Street and
the streets off it; Bellefonte Avenue towards Flemington; Flemington itself; a block
where Microsoft houses meet OSM ones downtown; row houses marked attached (flat roofs);
a large Microsoft "commercial" footprint, especially the 36 along Fairview and
Bellefonte Avenue; canopies on their posts (unchanged); any house left standing on a
road.

## Open questions for the owner

1. Microsoft heights: keep raising only (default), use them as wall heights, or ignore
   them?
2. IDs: OSM-derived buildings get their GERS ID, with the OSM ID kept beside it. Hand
   edits keyed by an OSM ID (the findings fixes) need to match either; today the spike
   matches on the building ID only.
3. Machine footprints on a drawn carriageway are dropped (95 here, 41 beside
   residential streets because roads are drawn at the game's lane width). Drop, or keep
   and flag like mapped ones?
4. Building parts cost 5 MB per read here for nothing; keep reading them everywhere
   (they matter in cities with mapped tall buildings)?
5. Without Overpass (production), OSM-derived footprints lose amenity, shop, address
   and campus data until the tag files of decision 0008 exist.
6. Untyped machine footprints of 300 to 1500 m2 become commercial by the area rule. In
   residential areas they are probably apartments or terraces; should the class follow
   the surrounding land use (residential land use would make them apartments)?

## In-game check (2026-11-25, main session)

Run: the usual build with `--buildings-source overture`, then
`run_unattended.py --shots local/spikes/verify/night1.txt --label night1` (muted).
No crash. Pools at start: building 6863/13000, ptrsingle 44935/70000 (was 38001).

Seen in `local/shots/night1/`: the housing along Fairview Street and toward
Flemington is now present as rows of pitched-roof houses (`fairview_air`,
`flemington_air`, `bellefonte_air`); South Hanna Street passes under both motorway
decks with traffic on both levels (`hanna_north`, `hanna_side`).

Not checked: a car driven under the decks, the other raised crossings up close, the
attached-row marking, buildings left standing on roads.

`--buildings-source` now defaults to `overture`.
