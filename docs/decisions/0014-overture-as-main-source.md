# 0014: Overture Maps as the main map-data source, OpenStreetMap through Overpass where Overture lacks it

Date: 2026-11-28. Status: **accepted** (owner, 2026-11-28). Follows decision 0008 ("Overpass is
a development tool only; before a release, roads, buildings, water and land use come from
Overture"). Measurements: `docs/spikes/55-map-data-sources.md`.

## What was found (2026-11-28)

- **Overture can be read by box for every theme** with the reader buildings already use
  (STAC file boxes, parquet footer statistics, one range request per row group; no new
  dependency): `saearth.fetch.overture.fetch_overture(cache, "theme/type", box)`, cached by
  release, type, columns and box. York's 6 x 6 km core (spike 55): about 180 MB
  transferred in about 60 s for all eight types, against a few tens of MB for the
  OpenStreetMap layers through Overpass; the row groups are large, so most bytes read
  are thrown away. A public bucket, no rate limit, no shared server load.
- **Base themes keep the OpenStreetMap tags and ids.** `base/land`, `land_use`, `water`
  and `infrastructure` rows carry `source_tags` (the OSM tags) and a record id like
  `w123@4`, which gives the engine's own `osm:way/123`. A converter to the engine's
  per-source raw layers can therefore keep today's stable ids (rule 7).
- **Transportation keeps the ids at junctions but not the way detail.** Segments are OSM
  ways split at every connector (York: 2.2 segments per residential way), each with the
  way's record id (`w6735416@3`); connectors carry the OSM node id (`n8838186677@2`,
  9,809 of 10,081 in York); shape points between connectors have no id. The road-node
  tags the engine uses are in `base/infrastructure` as points with their OSM node ids
  (York: crossings 680/680, traffic signals 163/163, stop 130/130, give way 11/11 against
  OSM), so they could be rejoined by node id. What Overture does not carry: `lanes`
  (on 10 % of York's OSM road ways) and turn lanes, `sidewalk*` on the road (4 %;
  Overture has only separately drawn sidewalks), `step_count`, `handrail*`, `junction`,
  `parking:*`, the mapped `layer` (level rules on 1 %), most `highway=pedestrian` ways
  (4.4 km in OSM against 0.2 km), and `railway=level_crossing` nodes (63 in OSM, no such
  class in Overture's infrastructure for York). It adds 204 TomTom-only segments
  (10.3 km, class "unknown", no OSM id).

## Decision (proposed)

Per layer, the main source and the fallback:

| Layer (data source id) | Main source | From OSM/Overpass, because Overture lacks it |
|---|---|---|
| buildings | Overture buildings (already) | building tags: `building=*` details, roofs, `building:part` levels where OSM has them (already the `building_tags` source) |
| places | Overture places (already) | OSM shops and services (`pois`): opening details, `shop=*` values Overture's categories fold together |
| land use and cover areas (`land_use` areas) | Overture `base/land_use` + `base/land` (OSM-derived, ids kept) | trees as points (`natural=tree`), `natural=tree_row`, street furniture (benches, bins, hydrants, lamps, post boxes, bollards) where `base/infrastructure` lacks the class |
| water (`water`) | Overture `base/water` (OSM-derived, ids kept) | none expected; to be checked by a converter test against Overpass on the five maps |
| core land cover (`land_cover`) | ESA WorldCover 10 m (decision 0015) | n/a |
| ring land cover (`ring_land_cover`) | Overpass today; Overture `base/land_use`/`land` or WorldCover later (decision 0013) | n/a |
| roads (`roads`) | **OpenStreetMap through Overpass** | `lanes`, `lanes:*`, turn lanes, `sidewalk*`, `step_count`, `handrail*`, `junction`, `parking:*`, `layer` as mapped, pedestrian ways; and ids for shape points (a road graph from Overture would key its pieces differently from today's maps). Node tags exist in Overture (`base/infrastructure`) except level crossings. |
| railways and stations (`railways`) | OpenStreetMap through Overpass | level crossings (node tags), sidings and yards as tagged, ditches and drains |
| flood banks (`banks`) | OpenStreetMap through Overpass | `man_made=dyke|embankment` (not a reliable Overture class) |
| small things (`kit`) | OpenStreetMap through Overpass | barriers (fences, walls, hedges, guard rails), power poles and lines, advertising, vending machines, masts, silos, chimneys; Overture `infrastructure` has some of these classes, not all, and without the detail tags |
| car parks and airfields (`airfields`) | OpenStreetMap through Overpass | `parking_space`, parking lanes, aeroway detail, slipways and marinas as tagged |
| districts (`districts`) | OpenStreetMap through Overpass | `place=*` nodes and named land use; Overture `divisions` has admin areas but not neighbourhood names everywhere |
| turn restrictions, maxspeed | OSM (roads) | Overture has `prohibited_transitions` and `speed_limits` on segments, but keyed by segment and connector ids; usable only with a road graph built from Overture |

In short: Overture for footprints, places, and the polygon layers of land use and water
(through converters that keep `osm:` ids); OpenStreetMap through Overpass, now as **two
combined requests per map** (spike 55, part 1), for roads, rail and the small detail
layers. Decision 0008's later step (our own static extracts from the OSM planet for
detail tags) remains the way off the public Overpass service for a release.

Built and proven tonight: the combined Overpass requests, the general Overture reader
and the York comparison, and a prototype converter (spike code) that rebuilds the
`land_use` layer from Overture base rows through the engine's own parser with the same
ids (York 741 of 742 areas and 877 of 877 points; Lock Haven 708 of 708 and 398 of
398). **Not built into the engine**: the converters as fetch stages for `land_use` and
`water`, and the per-map choice of source. Each map's source should be pinned in its recipe when
it is first fetched (as the weather is), so an existing map never switches source, and
ids, silently.

## Licences (read 2026-11-28 from the source of docs.overturemaps.org/attribution,
`OvertureMaps/docs`, `docs/_generated_attribution.mdx`)

Not legal advice. Verbatim from the file:

- **Buildings**: "License for theme: ODbL". Sources: "© OpenStreetMap contributors.
  Available under the Open Database License."; "Esri Community Maps contributors.
  Available under CC BY 4.0."; "Global ML Building Footprints. Licensed by Microsoft under
  the Open Database License."; "Google Open Buildings. Available under CC BY 4.0."; USGS
  3DEP; and regional sources (for example LINZ, CC BY 4.0).
- **Transportation**: "License for theme: ODbL". "© OpenStreetMap contributors. Available
  under the Open Database License."; "Data from TomTom."
- **Base** (land, land use, land cover, water, infrastructure, bathymetry): "License for
  theme: ODbL". "© OpenStreetMap contributors. Available under the Open Database
  License."; "ESA WorldCover. © ESA WorldCover project 2020 / Contains modified Copernicus
  Sentinel data (2020) processed by ESA WorldCover consortium. Available under CC BY 4.0
  DEED"; ETOPO1 ("Open Data Commons Public Domain Dedication and License"); GLOBathy
  ("CC0 1.0 (assumed)").
- **Divisions**: "License for theme: ODbL"; OSM and Esri Community Maps (CC BY 4.0).
- **Places**: no theme licence; per source: Meta, Microsoft, PinMeTo, Krick, RenderSEO,
  DAC, BrightQuery, Birdeye, Uberall, OpenTravel Alliance "Available under CDLA
  Permissive 2.0"; Foursquare "Available under Apache 2.0" (with "Copyright 2024
  Foursquare Labs, Inc. All rights reserved." and a change note); AllThePlaces "CC0 1.0".
- **Addresses**: "The addresses data comes from a variety of sources. All carry
  permissive open licenses. Some have special terms or require attribution." (not used).
- The page's own suggested line for ODbL: "© OpenStreetMap contributors, Overture Maps
  Foundation"; for publications: "Overture Maps Foundation, overturemaps.org".

What this means for us:
- Every Overture theme we would use except places is **ODbL**, like the Overpass data we
  use today: a built map is a Produced Work and needs the OSM attribution; a derived
  database we *publish* would be share-alike. We publish none: data is fetched on the
  user's machine into the user's cache (rules 1 and 3).
- Places (CDLA Permissive 2.0, Apache 2.0, CC0) only ask for attribution and, for
  Apache 2.0, the notice; no share-alike.
- CC BY 4.0 parts (Esri, Google, WorldCover inside base) ask for credit and a note of
  changes.
- **App credits** (app lane): "© OpenStreetMap contributors, Overture Maps Foundation"
  (ODbL, link openstreetmap.org/copyright); "Overture Maps Foundation, overturemaps.org";
  Microsoft Global ML Building Footprints (ODbL); Esri Community Maps contributors and
  Google Open Buildings (CC BY 4.0) where those footprints occur; the places sources as
  listed above when places are used; ESA WorldCover (decision 0015); Copernicus DEM
  (decision 0008).
- **Build credit lines**: the build log already lists building credits per dataset
  (`building credits:`); the same per-dataset list should come from
  `saearth.fetch.overture.datasets(rows)` for every Overture layer a build reads, and
  the forest line names WorldCover.
- Decision 0008 still asks for a short legal read before a public release; this note
  does not replace it.

## Dependencies

None added. Overture is read with pyarrow (already a dependency), WorldCover with a
small TIFF directory reader and zlib (standard library), Overpass with urllib.

## Open for the owner

1. Accept Overture as the main source for buildings, places, and (after the converters
   are built and checked on the five maps) land-use and water polygons, with roads,
   rail and detail layers staying on OpenStreetMap?
2. Pin the data source per map in the recipe when it is first fetched (recommended)?
3. Overture's transportation attribution lists "Data from TomTom." with no licence named;
   the theme licence is ODbL. If TomTom-only segments are ever used, confirm the terms.
4. Until the static OSM extracts of decision 0008 exist, is two combined requests per
   new map to the public Overpass service acceptable for a release? (Overpass's usage
   policy asks for moderate use; two requests per new map is moderate, a dozen was not.)

## Addendum (2026-11-29, spike 71): the converters are built; how ids are chosen

The converters this decision planned are now in the engine (`saearth.fetch.overture_osm`,
`osm_details`, `ring_cover`; wired in `saearth.fetch.mapdata`). They go further than the
table above: roads and railways are rebuilt from Overture segments too, because the
owner's objection to Overpass is the wait, and the road ids can be kept (below).
Measurements: `docs/spikes/71-overture-downloads.md`.

**Which source a map uses (pinned).** Recipe setting `map_data`, written at the map's
first download (`api/mapdata.pin_data_source`):

- `overpass`: a map whose roads are already in the cache from Overpass (every map made
  before this change). It keeps fetching exactly as before. Its cache entries are never
  requested again anyway (a cached key is never re-asked), so its ids cannot change;
  the pin also covers a later query-version bump.
- `overture`: every new map. Roads, rail lines and drains, water, land use and trees,
  power lines, fences and walls, and place and district names are answered from the
  Overture rows; the scenic ring's land cover from ESA WorldCover. One combined Overpass
  request is still sent for what Overture lacks (building details, shops and services,
  car parks and airfields, stations, flood banks) plus a small details part (all road
  and rail way tags without geometry, pedestrian and old rail ways, small-things points,
  municipal boundary tags, a few kinds of named places). It runs at the same time as the
  Overture reads.

**Ids (rule 7).** Every converted element keeps its OpenStreetMap id (`osm:way/123`,
`osm:node/45`, `osm:relation/6`), taken from the Overture row's source record
(`w123@4`), not the GERS id. `saearth.model.ids` prefers GERS; this is a deliberate
exception so that a feature has the same id whichever service delivered it. Road edges
are `osm:way/<id>#<k>` exactly as from Overpass: the ways are rebuilt from the
segments' per-way stretches and split at the same shared nodes (Lock Haven: 5,563 of
5,592 edge ids the same as the Overpass build; the rest are ways changed in OSM between
the two snapshots). Points without an id of their own (shape points, multipolygon ring
ways, ring land-cover areas) get synthetic ids at or above 2^52, keyed by position or by
their parent and place, never by row order; they are never feature ids. Rows with no OSM
record (TomTom-only roads, class "unknown") are left out.

**Stability across Overture releases.** The ids are OSM's, so they are as stable as the
OSM elements themselves (the same promise an Overpass map has), and independent of how
Overture cuts or merges segments from one release to the next. GERS ids, which Overture
promises to keep for the same real-world feature, are still used for buildings and
places, as before. The release is pinned in code (`DEFAULT_RELEASE`) and the converted
answers are stored in the stages' caches, so a built map's data does not change when
Overture publishes.
