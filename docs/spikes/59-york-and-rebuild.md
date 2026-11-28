# Spike 59: York builds; land-cover woods kept cheap; the rebuild of the maps

Date: 2026-11-28. Offline: no game was launched and nothing was installed. York was built
in a private copy of the map-data lane's library (`local/spikes/g59/library-y`). Scripts and
logs are in `local/spikes/g59/`.

Words used:
- **measured**: read from a build's files or log, or from a stage rerun on cached data;
- **inferred**: my reading of those numbers.

## A. York failed at "Terrain tiles": collision out of the COL3 range

### Cause
- A COL3 collision model stores its vertices as 16-bit fixed point, so every vertex must lie
  within 255.99 m of the model's origin. For a tile model that origin is the tile's centre.
- Two things assign collision to a tile whole:
  - building collision goes to the tile holding the building's centroid (`buildings.py`);
  - each structure primitive goes to the tile holding its middle (`bridges._Builder`).
  Neither ever checked the range.
- York (measured on its footprints, `bigshapes.py`) has six mapped buildings reaching 267 to 310 m
  from their tile's centre on one axis, all between 300 and 440 m long:

| Building | Tile | Reach |
|---|---|---|
| `osm:way/79143899` | 422 | y down to -310 m |
| `osm:way/375972609` | 128 | x -294, y +308 m |
| `osm:way/903442717` | 567 | y down to -304 m |
| `osm:way/375972610` | 151 | x up to +292 m |
| `osm:way/79143888` | 473 | y up to +289 m |
| `osm:way/53528500` | 482 | x up to +267 m |

- **Inferred:** the error, "vertex y = -285.2 m" in tiles 560 to 568, is the 423 m long
  footprint `osm:way/903442717` at (913, 2845) in tile 567. The guard below now names the
  features at the bad vertex.
- No other map has a building that long, which is why only York failed.

### Rule (`build/colfit.py`, called in `build/pipeline.py` before the tile models are written)
- **Refit.** Before the tiles are written, each tile's collision is checked: building walls and
  roofs, bridge and roadside structures, and the streetscape. Any triangle that reaches more than
  240 m from its tile's centre is cut at its longest edge until no edge is longer than 100 m, and
  each piece moves to the tile holding its centroid. A piece then lies at most 225 m from its new
  tile's centre on each axis.
  - Nothing is clamped or dropped: a test checks that the total area is unchanged.
  - Surfaces travel with their triangles.
  - The drawn mesh stays where it was; only the collision moves.
- **Guard.** `colfit.check_part` runs before each collision model is written. If a vertex is
  still out of range it raises an error naming the model, the vertex's world position and the
  building footprints within 5 m of it (by GERS id and OSM ref). The writer's own error stays
  behind it.
- **Tests** (`test_colfit.py`): a 600 m wall is cut into at least three tiles, every vertex is in
  range and the area is unchanged; structure surfaces are kept; the guard names the feature.

### The York build (measured, `york-build.log`)
- It now builds: 2,344 s (39 minutes), 463 MB, 2,954 files.
  - "collision refit: 13 triangles moved to the tile they lie in".
  - Findings: high 27 (all `building_dropped`), medium 665, low 2,080, info 116.
  - This build ran before part B: its stands are the land cover's without the thinning
    (49,998 trees, all with trunk collision).
- The limits, against the build log and the placements (spike 49's `summary.py`):

| Limit | York | Limit or pool | What the build does at the limit |
|---|---|---|---|
| Building pool (static IPL instances, plus 279 of the game's own) | 11,767 | 13,000 (90 %) | Nothing explicit. The kit's caps (60 a tile, 1,500 poles, 14,550 objects) and the props budget (7,000) hold it. **A city larger than York would pass it: a guard is wanted (not done).** |
| Dummy pool (dynamic objects, plus 53) | 3,804 | 4,000, plugin-raised (95 %) | Knock-over signs take only the room left (892 of 892 here, room 988); beyond that they stay fixed. |
| Water quads | 279 | 301 (93 %) | The water budget drops the smallest pieces and names them (0 dropped). |
| Water corners | 1,004 | 1,021 (98 %) | As above. **York is at the edge.** |
| Water block entries | 326 | 701 | |
| World-cell pointer nodes | 74,320 | 70,000 stock, 140,000 with the plugin | Needs the runtime plugin; recorded in the manifest. |
| Model ids | 2,274 used, 10,136 left | | |
| Double-link nodes | not estimated offline | 8,000, plugin-raised | Lock Haven logged 3,104 in game (spike 49). |
| Largest models | ground 16,046 vertices, collision 17,288 vertices / 171,604 bytes | 65,535 per model | Split rule unchanged; nothing split. |

- Other York numbers:
  - buildings 15,074, with 1,803 dropped;
  - props at the 7,000 budget (lamps 4,955 -> 1,853, trees 11,828 -> 4,329);
  - parked vehicles at the 450 cap (5,952 lot candidates);
  - 13,049 vehicle path nodes; zones coarsened to a 150 m grid to fit 339 boxes;
  - pickups: 109 not written;
  - 900 sign posts, with 350 all-way stop signs over the control cap.

## B. Land-cover woods kept cheap

### What the trees cost (read from the code and spikes 24, 27 and 55)
- Every stand tree is drawn in its tile's forest model: 30 vertices and 18 triangles.
- With trunk collision on (the preset says `forest collide reach=all`), each tree also gets a COL
  box in that tile's collision.
- Each tile with trees has one forest model and one stand-in made of crowns.
- Lock Haven and Bellefonte already carry about 400,000 trees and ran at 119 to 124 fps in the
  forest (spike 24). Their total trees are therefore within what runs.
- The new costs are of two kinds:
  - forest models and stand-ins in tiles that had no wood: forest stand-ins rise to about 500
    against the 470 that runs today;
  - trunk boxes in large unmapped woods that nobody drives through.

### Rule (`generate/stands.thin_unmapped`, `build/glue/forest.py`)
The rule applies only to trees of the land cover's woods. Mapped woods are untouched: their trees
are found by planning the mapped woods alone, which yields the same trees.
1. **Small woodlots alone in a tile.** A 250 m tile with no mapped-wood tree and fewer than 150
   land-cover trees (`LAND_COVER_TILE_MIN`, about half a hectare at 6 m spacing) loses those
   trees. That tile then needs no forest model or stand-in.
2. **Trunk collision near roads only.** Land-cover trees more than 30 m from a road or walk
   (`LAND_COVER_COLLIDE_M`) are drawn without a trunk box. Mapped woods keep the preset's rule.

The spacing is not widened: the owner likes the dense look where woods are real, and the land
cover's woods are real woods. The build log's stands line now reports the thinning.

### Numbers (offline rerun of the stands)
Flat ground; keep-outs from roads only; the land-cover cache of `local/spikes/m55/library-on2`.
The absolute numbers are a little above a build's.

| Map | Mapped woods only | With land cover (before) | With land cover, thinned (after) |
|---|---|---|---|
| Rural Test | 10,654 trees, 27 forest tiles, 10,654 boxes | 187,665 trees, 474 tiles, 187,665 boxes | 179,698 trees, **308 tiles**, **34,603 boxes** |
| Lock Haven | 403,499 / 448 / 403,499 | 445,927 / 511 / 445,927 | 444,196 / **469** / **412,755** |
| Bellefonte | 402,942 / 480 / 402,942 | 418,606 / 505 / 418,606 | 417,941 / **485** / **407,095** |

- Rural Test keeps 96 % of its trees (166 tiles of small woodlots left out, 7,967 trees). It
  loses 153,000 trunk boxes and about 140,000 render triangles.
- Lock Haven is back under the 470 precedent.
- Bellefonte is at 485. Its mapped woods alone already take 480 tiles in this rerun; the owner's
  build had 470 stand-ins.
- **In game (wanted):**
  - Rural Test: a land-cover wood away from roads looks as dense as before, and a car on a
    road beside it still stops at the trees within 30 m.
  - Bellefonte: the frame rate over the far forest is not worse than the build that runs today.

Tests: `test_landcover_thin.py`, for the tile rule and for collision near roads.

## C. The rebuild (measured, owner's library `local/library`)

### How it was run
- Built from the frozen worktree `local/tmp-wt-head` at 94dadff (A and B in; D not), through
  `local/spikes/g59/eng.sh` (PYTHONPATH to its `engine/src`), on the product path with the
  default switches. Side jobs stayed off. Two builds ran at a time. Nothing was installed.
- **York:** the owner's own entry `york` was used (6 km core, 20 km ring). No duplicate was made.
- **Fetch:** `maps fetch` on all six maps. `land_cover` was fetched for every map and
  `ring_land_cover` was already cached, so no map built without land cover. York took 348 s; the
  others took 3 to 8 s.
- **Scans:** the preflight flagged only York's service and pickup scans. I ran:
  - `pickups scan york`;
  - `services scan` on all six (for the new gun-shop rules);
  - `story scan` on all six (no map had a story layer).
- Logs are in `local/spikes/g59/logs/`. The figures below come from `report.py` (output
  `report.txt`).

### Builds

| Map | Time | Folder | Findings high / medium / low / info |
|---|---|---|---|
| Lock Haven | 1,379 s | 900 MB | 1 / 178 / 494 / 34 |
| Bellefonte | 1,102 s | 836 MB | 6 / 634 / 279 / 15 |
| Rural Test | 813 s | 449 MB | 6 / 249 / 518 / 15 |
| Kiruna | 1,005 s | 900 MB | 13 / 250 / 784 / 37 |
| Cochem | 1,486 s | 516 MB | 3 / 1,763 / 400 / 36 |
| York | 2,691 s | 452 MB | 21 / 742 / 2,099 / 110 |

### The new finding kinds

| Map | building_dropped | building_replaced | garage_open_pad | road_grade_capped |
|---|---|---|---|---|
| Lock Haven | 305 | 15 | 6 | 0 |
| Bellefonte | 508 | 43 | 9 | 0 |
| Rural Test | 375 | 72 | 10 | 0 |
| Kiruna | 845 | 13 | 2 | 0 |
| Cochem | 696 | 12 | 1 | 1 |
| York | 1,836 | 13 | 2 | 0 |

`rail_cut_too_deep` does not appear on any map.

### Pools and limits
York's 11,767 static placements in A is the reference for the building pool.

| Map | Building pool (of 13,000) | Dummies (of 4,000) | Water quads (of 301) | Water corners (of 1,021) | Model ids left | Pointer nodes (plugin: 140,000) |
|---|---|---|---|---|---|---|
| Lock Haven | 9,899 | 2,879 | 284 | **1,018** | 9,932 | 78,025 |
| Bellefonte | 10,077 | 2,158 | 288 | **1,017** | 9,821 | 80,223 |
| Rural Test | 10,523 | 2,534 | 120 | 435 | 9,860 | 76,830 |
| Kiruna | 10,341 | 2,624 | 163 | 603 | 9,827 | 79,765 |
| Cochem | 9,216 | 2,011 | 57 | 219 | 9,770 | 79,092 |
| York | 11,359 | **3,808** | 276 | 991 | 10,482 | 72,505 |

- Lock Haven and Bellefonte are 3 to 4 corners under the water budget. The budget drops the
  smallest pieces by name, so that limit has a guard.
- York's dummies are 192 under the plugin's pool.

### Trees and fields
In the table, "after" is after the land-cover thinning of B: trees are the stand trees less those
left out, and boxes are the trunk collision boxes.

| Map | Trees after | Trunk boxes after | Land-cover trees (left out, tiles) | Forest models / stand-ins | Fields (mapped + from land cover) |
|---|---|---|---|---|---|
| Lock Haven | 416,503 | 391,517 | 32,955 (1,497 in 39) | 479 / 471 | 38 (6 + 32) |
| Bellefonte | 392,656 | 383,636 | 12,438 (861 in 22) | 520 / 510 | 67 (7 + 60) |
| Rural Test | 166,368 | 30,153 | 164,012 (7,857 in 173) | 453 / 438 | 193 (9 + 184) |
| Kiruna | 443,883 | 429,935 | 15,259 (182 in 8) | 510 / 506 | 29 (0 + 29) |
| Cochem | 201,704 | 201,177 | 2,116 (103 in 5) | 558 / 550 | 249 (248 + 1) |
| York | 41,187 | 14,503 | 43,068 (7,308 in 200) | 117 / 114 | 14 (1 + 13) |

- Forest stand-ins run from 438 to 550.
- The earlier Cochem build (spike 54, 548 forest stand-ins) is the highest count that has run in
  game. Bellefonte at 510 and Kiruna at 506 are mostly their mapped woods (inferred).
- Rural Test's stand-ins are 438, not the 502 of spike 55, and it has 157,000 fewer trunk boxes
  than spike 55's land-cover build.

## D. A guard for the game's placement pools (`build/poolguard.py`)

### What was there
- **Dummy pool:** the knock-over signs already took only the room left, and the build raised an
  error above 4,000 (`roadsignglue.record_limits`).
- **Water:** it already has its budget. The smallest pieces are dropped by name to stay under 301
  quads, 1,021 corners and 701 block entries.
- **Building pool** (static placements, 13,000): nothing. York came to 11,767.

### Rule
This is the last placement step. It runs after every placement file is written and before the
dummy estimate.
1. Count both pools from the written files. A placement goes to the dummy pool when its model has
   a row in the object.dat the map runs with (the user's plus the map's own), and to the building
   pool otherwise. The game's own 279 static and 53 dummy placements are added.
   - On York's output this gives exactly the figures above: 11,767 and 3,804.
2. If a count passes its budget, optional placements are left out by class in this fixed order:
   1. lived-in kit objects, utility poles last;
   2. generic street props (bins, benches, bollards, post boxes, hydrants, small bushes, rubbish
      bags);
   3. hay bales and field clutter;
   4. street-name posts, those at the junctions with the fewest distinct street names first.

   The budgets keep headroom: 12,400 of the 13,000 buildings, 3,850 of the 4,000 dummies.
   - Within a class the order is a fixed hash of the placement, so the thinning spreads evenly
     over the map.
   - A dummy-pool overrun thins only dynamic placements.
   - Buildings, roads, terrain, shop fronts, safe houses, pickups, lamps, traffic lights and
     trees are never thinned.
   - The log line "placement pools: ..." says what was thinned.
   - A medium `placements_thinned` finding lists the counts.
3. If it still does not fit, the build stops with a plain error.

### Tests and numbers
- `test_poolguard.py`, on a synthetic over-full map:
  - thinning goes in order down to exactly the budget (kit before poles before bins);
  - lamps, terrain and shop fronts are kept;
  - a dummy overrun touches only dynamic placements;
  - a map that cannot fit stops with the plain error.
- York's own output (measured with `poolcount.py`) is under both budgets, so nothing is thinned.
  With a test budget of 11,000 the guard leaves out 767 kit objects.
- This came after the frozen worktree (94dadff), so **the rebuilds in C do not have it**.
