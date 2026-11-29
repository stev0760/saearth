# Spike 71: new maps download from Overture, not the public Overpass queue

Date: 2026-11-29. Lane: `engine/src/saearth/fetch/`, `api/mapdata.py`. No game was
launched; no library map was renamed or deleted; experiments used scratch caches under
`local/spikes/m71/` (untracked). New test area: Astoria, Oregon (46.1879, -123.8313),
never fetched before. Second area: Lock Haven.

Running note (keep at the top while the job runs):
- Code done and committed (d6ee42a, 32af5d5, 8ce26da). Measurements below.
- Not finished: the one build from converted data (the new area in the dev library) was
  stopped at 76 % by the session's low-memory guard, not by an error; it is to be run
  again when the machine is free (`python tools/dev.py engine build astoria-or`).

## What was built

- `saearth.fetch.overture_osm`: Overture rows back into OpenStreetMap elements
  (`OsmStore`, `build_store`) and an evaluator that answers each fetch stage's own
  Overpass query from them (`answer`). The stage then checks and caches the answer
  under its own key, so `build/cached.py`, the pipeline and the generator are unchanged.
  - Base themes (land, land use, water, infrastructure): each row is the OSM element in
    its `sources` record (`w123@4`), with its `source_tags` and its primary name.
  - Transportation: each segment is cut into the stretches of the OSM ways it was
    merged from (its `sources` with `between` ranges, snapped to vertices), and the
    stretches of one way are chained back into that way. Junction connectors carry the
    OSM node id. Tags are made from class, subclass (links, driveways, alleys, sidewalks,
    crossings), road flags (bridge, tunnel), surface, speed limits, width, plain access
    rules (one-way, closed) and level rules (layer). Rail: class to `railway=*`,
    abandoned and disused flags. TomTom-only segments (no OSM record) are left out.
  - Divisions: place nodes with the OSM place node id (the `/properties/geometry`
    source when the division is a boundary relation); municipal areas as
    `boundary=administrative` relations with their OSM relation ids.
- `saearth.fetch.osm_details`: one small Overpass request that completes what Overture
  does not carry: the tags of every road and rail way (`out tags`, no geometry),
  pedestrian ways and old rail lines with geometry, small-things points (masts,
  flagpoles, picnic tables, vending machines, advertising), municipal boundary tags,
  place nodes and a few kinds of named places. `overlay_tags` puts these onto the
  rebuilt ways by id, so with the details a road has exactly OSM's tags.
- `saearth.fetch.ring_cover`: the scenic ring's land cover from ESA WorldCover (125 m
  cells, majority class, OSM-meaning tags) instead of the 50 km Overpass request.
- `saearth.fetch.mapdata`: `data_source` (`overture` or `overpass`). For `overture` the
  converted queries are answered from Overture, the ring from WorldCover, and the rest
  go to Overpass as one combined request that runs at the same time as the Overture,
  WorldCover, elevation, footprint and place downloads. Fallbacks: Overture unreadable
  means those stages go to Overpass in one more combined request; WorldCover unreadable
  means the ring asks Overpass; details missing or from a stale mirror (data more than
  60 days older than the Overture release) means the converted layers use Overture's
  own attributes and are made again, with the same ids, at the next download.
- `api/mapdata.py`: the source is pinned in the recipe (`settings.map_data`) at the
  first download (`pin_data_source`); `describe_data_sources` and `data_credits` show
  the real provider and licence of each layer for that source.
- Tests (offline, made-up rows): `engine/tests/test_overture_osm.py`.

## Ids (rule 7)

Decided and written into decision 0014 (addendum). In short: converted elements keep
their OSM ids, not GERS ids, so a feature has one id whichever service delivered it;
a map already fetched from Overpass is pinned to Overpass and never re-fetched anyway;
synthetic ids (at or above 2^52) only for shape points, ring ways and ring areas, keyed
by position or parent, never by row order, never feature ids.

## Download times (measured, 2026-11-29 morning UTC, fresh empty caches, ring 25 km)

| | new area, before | new area, after | Lock Haven, before | Lock Haven, after |
|---|---|---|---|---|
| total | **404 s** | **172 s** | **633 s, and failed** | **330 s** |
| Overpass, core request | 65 s (10 sources, slot free) | 150 s (6 parts; main server busy, answered by the second server) | 342 s, then every OSM source failed (502/504 from both servers) | 310 s (busy, both servers) |
| Overpass, ring request | 318 s (busy, retried) | none | 290 s, failed (busy) | none |
| Overture rows, 8 types (4 at a time) | none | 22 s, 145 MB read | none | 20 s, 149 MB read |
| WorldCover ring | none | about 9 s (1.1 MB), during the Overpass wait | none | 9 s (1.3 MB) |
| everything else (elevation, footprints, places, core land cover) | about 20 s | about 20 s (now during the Overpass wait) | about 20 s | about 20 s |

Read in plain words:
- Without Overpass the new-area data arrives in about 40 seconds (Overture 22 s and
  WorldCover in parallel with elevation, footprints and places). The scenic ring's wait
  (318 s on the new area) is gone.
- One Overpass request remains, and it sets the time. With a free slot it took about
  55 s (first after-run on the new area, before a fix; that run was stopped). Tonight
  the main server was busy on every run after the first, and the second server
  (overpass.kumi.systems) took 127 to 242 s per try. So **after = about 60 s when
  Overpass has a free slot, several minutes when it is busy.**
- The second server's data is old: its answer to the new area's after-run carried the
  data time **2026-06-01**, six months behind the main server (spike 55 saw the same).
  The details from that answer are now refused by the stale-mirror rule; the building
  details and shops from it are cached as they came (the same happens today on the
  old path).

Through the engine's own front door (`python tools/dev.py engine maps fetch astoria-or`,
the new area created as a map in the dev library, empty of its data): **54 s, complete
and usable**, pinned `map_data: overture` in its recipe. The Overpass part was answered
by the second server, data of 2026-07-28; the details from it were refused as stale
(the first version of that rule still cached them; fixed in 8ce26da), so this map's
roads carry Overture's own attributes until a fresh details answer comes.

## What the generator receives (measured: the stages' own parsers and builders)

`local/spikes/m71/measure.py` (roads through `build_graph`, water through
`build_water_bodies`, land use through `build_prop_features`, rail lines, small things,
names for districts), 6 x 6 km core.

Lock Haven: the library's Overpass cache (fetched earlier) against Overture 2026-11-18.0
plus details (main server, 2026-11-29):
- Roads: 5,592 edges both; **5,563 edge ids identical**; nodes 4,019 both; km by class
  equal to 0.01 km in every class (motorway 13.60, primary 15.62, residential 79.59,
  service 86.26, footway 71.30, ...); lanes, sidewalks, bridges 3.61 km, one-way
  32.05 km, layers, names (364 street names) all equal. The 29 other edges are 3 primary
  ways created in OSM after Overture's snapshot (1.6 km, missing) and their neighbours.
- Rail: 61 of 63 lines shared, sidings, spurs, yards, crossovers equal; 2 abandoned
  lines missing (in OSM tagged both as a rail trail and abandoned rail; the current
  OSM no longer returns them as such).
- Water: 18 bodies both, same ids, same cells (456,581).
- Land use: 693 of 693 area ids, 391 of 391 point ids, 53 tree rows; areas equal except
  wood 129.7 / 129.0 km2, nature reserve 799 / 790 km2, residential 5.25 / 5.67 km2
  (large multipolygons clipped differently, data age; as in spike 55).
- Small things: barriers, substations, masts, flagpoles, picnic and toilets equal. Power
  towers and poles in the core equal (191); outside the core the Overpass answer has
  more (the full length of each line), which the core does not use.
- Names for districts: 61 of 62 shared; townships keep their full names ("... Township")
  from the details; Overture adds two state forest names; one state park name missing.

New area: Overpass (main server, 2026-11-29) against Overture plus details from the
**six-month-old mirror** (so these differences are mostly the stale details, not
Overture):
- Roads: 5,407 / 5,297 edges, 5,210 ids shared; km by class equal to 0.3 km
  (residential 50.53 / 50.69, trunk 12.02 / 12.02, footway 79.6 / 78.3); bridges,
  one-way, layers, junctions, steps and street names (199) equal; lanes mapped
  39.9 / 34.5 km, sidewalk tags 8.1 / 15.4 km. 96 ways (5.8 km) of the Overpass side
  have other ids on the Overture side (ways split in OSM since; the road itself is
  there under the old id).
- Rail: 67 of 67 ids; tram lines, sidings and spurs equal; abandoned 4 / 2, disused 4 / 6.
- Water: 7 bodies, same ids and names, cells 461,882 / 461,883.
- Land use: 402 shared areas of 414 / 404; wood 13.72 / 13.63 km2; points equal but one.
- Names: 59 shared of 63 / 61; a village place node and a hospital name were missing
  (the details request now asks for place nodes and named campuses; not re-measured
  live).
- Scenic ring: Overpass knew 28 % of the ring (72 % unknown, filled today by the cover
  inferred from the core); WorldCover knows all of it: wood 50 %, open 9 %, water 40 %
  (the Columbia estuary and the sea). Lock Haven: wood 76.6 / 82.5 %, unknown 16.4 / 0 %.
  Only read, never seen in game.

## What still comes from Overpass, and why

In the one remaining request:
- Building details (`building_tags`): which building is a shop, church or school, roofs,
  addresses. Overture's buildings carry a class and roof shape but not the amenity, shop
  and address tags the building styles use.
- Shops and services (`pois`): OSM shops and amenities are not in Overture's base
  themes (Overture places are a separate, already used source).
- Car parks and airfields (`airfields`): hangars, fire stations, police, car repair,
  parking spaces are not in the base themes (11 of 19 aeroway ways at Lock Haven).
- Flood banks (`banks`): `man_made=dyke|embankment` is not in the base themes
  (19 at Lock Haven, 0 from Overture).
- Railway stations (`stations`): not checked to be complete in Overture; kept.
- The details part: lanes, sidewalks, steps, junction, access and mapped layers on roads;
  service and usage tags on rail (sidings, spurs, yards); pedestrian ways; some old rail
  lines; small-things points the infrastructure theme lacks; full township names.

## Not done, or only read

- Nothing was tested in game.
- A full build from converted data: the new area (`astoria-or` in the dev library, roads
  with Overture's own attributes because the details were refused as stale) passed the
  service and pickup scans and the build ran through roads grading, river beds, flood
  banks, road surfaces and bridges, buildings, all 576 terrain tiles and the scenic ring
  with no error or missing input, then was stopped at 76 % ("stand-ins, signs and
  radar") by the session's low-memory guard while other builds ran. Not finished; no
  output to compare yet.
- The ring from WorldCover changes how the far land looks where OSM maps little (the
  new area: from 72 % unknown to fully known); read only.
- TomTom-only roads in Overture are left out (Lock Haven 30 segments, class unknown).

## Layercake: could it answer the Overpass request that is left? (2026-11-29, afternoon)

Read-only research for the owner. Read from: openstreetmap.us/our-work/layercake,
layercake.openstreetmap.us (home, layers, the highways, POIs and buildings layer pages;
the docs page says "Coming soon"), the README of github.com/osmus/layercake, and
BeamNG.Earth's SOURCES.md (documentation only; no code read). Measured: HTTP headers of
five layer files, and footer and range reads of the highways file
(`local/spikes/m71/lcmeta.py`, generic client name, nothing else in the requests).

**What it is.** "Thematic extracts of OpenStreetMap data in cloud-native file formats",
a project of OpenStreetMap US (creator and maintainer Jake Low), code CC0, data
© OpenStreetMap contributors under the ODbL (the same licence we credit today). Marked
"still experimental, and may change as it evolves"; "does not apply any quality
assurance checks". No terms of use, rate limits or update schedule are written down.
Hosting (measured): `data.openstreetmap.us`, behind Cloudflare, byte ranges allowed, no
key. Every file is replaced in place under the same name; all five checked carry
Last-Modified Sunday 2026-11-22 (one observation: probably a weekly rebuild, not
stated). There are no dated releases to pin, so a map's data would be frozen only by
our own cache, as with Overpass.

**Coverage: the whole planet** (the layers page: each layer is a single GeoParquet file
covering the whole planet). So it would work for any place a user picks.

**Layers** (from the layers page; sizes measured): addresses 5.0 GiB, boundaries 1.9,
buildings 43.1, highways 27.1 (29.1 GB), parks 0.7, POIs 4.4, settlements 0.2,
waterways 7.5, wetlands 2.4. There is **no** railway, land-use, aeroway, barrier,
power, man_made or public-transport layer.

**Ids.** Every layer has `type` and `id` columns (int64) plus `version` and
`timestamp`: OSM element ids are kept, so tags could be put onto our rebuilt ways by
the same id, as the details request does now. (The highways layer is ways and some
points; it has no node lists, so it gives tags, not junctions. Our geometry and
junction node ids would still come from Overture.)

**Against what still comes from Overpass** (our list, spike 71):

| what | Layercake |
|---|---|
| road extras: lanes, sidewalk, access, layer, surface, maxspeed, width, oneway, bridge, tunnel, service, footway | **yes** (highways columns) |
| road extras: `lanes:forward/backward`, `sidewalk:left/right/both`, `junction`, `step_count`, `handrail*` | **no** (not in the highways schema) |
| pedestrian ways | probably (highway values are not listed); geometry yes, node ids no |
| rail extras: siding, spur, yard, usage; old rail lines | **no** (no railway layer) |
| small things: masts, flagpoles, towers, picnic tables, vending machines, advertising | **no** (none of `man_made`, `advertising`; picnic and vending only if they fall in POIs) |
| place nodes | **yes** (settlements layer) |
| municipal boundary tags | probably (boundaries layer; columns not read) |
| named schools, hospitals, colleges | **yes** (POIs: `amenity`, `education`, `healthcare`) |
| building details: levels, height, roof shape, levels and height | **yes** (buildings) |
| building details: amenity, shop on the building | **partly** (not in buildings; a building tagged as a shop or church is in POIs with `building`, joinable by id) |
| building details: addresses | **partly** (addresses layer, points; joining them to footprints is new work) |
| shops and services | **mostly** (POIs: amenity, shop, craft, healthcare, leisure, office, tourism). Not `aeroway`, `railway`, `man_made`, `emergency` as selectors |
| car parks and airfields (aeroway, hangars, parking spaces, slipways, piers) | **no** (no such layer; fire stations and police would be in POIs) |
| flood banks (`man_made=dyke/embankment`) | **no** |
| railway stations | **no** (not a POI selector) |

**Reading by area (measured).** GeoParquet with a `bbox` column; the highways file is
sorted by place: 2,482 row groups of about 123,000 rows (42 MB each); the footer is
9.3 MB (one 2-request read, 2.2 s). Its row-group statistics put Lock Haven's box (the
core plus 500 m) in **2 row groups** and Astoria's in 3. Reading the 16 tag columns we
would need, without geometry, for Lock Haven: **13.2 MB in 41 requests, 19.4 s**
(9.3 MB of it the footer), 245,760 rows read, 2,820 of them in the box. With geometry
the same two groups are 28 MB. Most of the cost is the footer, read again each time the
file changes (weekly); per map it is small. The other layers were not range-read; the
POI and buildings files are larger (4.4 and 43 GiB) and their footers would cost
similar or more. The "detail ring" (the scenic ring) needs none of these layers.

**Recommendation.** Worth doing only for part of the request, and not enough to retire
it. Layercake can replace the road-tag part of the details (lanes, sidewalk, access,
layer, surface, maxspeed, width) with no queue, for the whole world, and probably the
place nodes and named campuses; with more work, most of shops and services (POIs) and
the roof and level tags of buildings. It cannot replace: rail details and old lines,
car parks and airfields, flood banks, stations, the small things, the shop and address
tags on buildings as one source (two joins instead), and the road tags it lacks
(`lanes:forward/backward`, `sidewalk:*` sides, `junction`, steps). So an Overpass
request would remain for those, smaller but still in the same queue: the wait the owner
sees would not go away, it would only shrink. Rough size if wanted: a Layercake reader
on the existing Overture reader (the same range and row-group code; a day), tag overlay
from highways and settlements (half a day, the overlay exists), POIs into the shops
stage (one to two days, its tag set differs from our query), building roof tags (a
day), plus comparison runs; and the risks of an experimental, unversioned source.
Since the owner accepts the remaining wait, I would not start this now; if Overpass
gets worse, the road-tag part is the first piece to move.
