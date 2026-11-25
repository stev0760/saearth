# 0008: Data sources for production

Date: 2026-11-24. Status: accepted (owner agreed to the recommendations in
docs/research/data-sources-for-production.md).

## Decision

- Overpass is a development tool only. Before any public release, roads, buildings,
  water and land use come from Overture files read by bounding box, and detail tags
  (signals, lanes, sidewalks) from our own static files built from the OpenStreetMap
  planet.
- We will host one small static, read-only bucket (tag files, optionally archived
  Overture slices, a remote config). Not needed until a release is close.
- Overture releases last about 60 days. The user's cache is the durable copy; recipes
  support "use latest"; we archive slices of releases we ship against.
- The editor basemap is drawn from our own fetched data. Never the public
  OpenStreetMap tile server.
- Place search uses a bundled offline gazetteer plus a single lookup on button press.
- Get a short legal read on the map-data licence before the first public release.

## Until then

The OpenStreetMap fetch stages built for the spikes stay in use. The road graph and
water models are source-neutral, so the Overture switch is its own piece of work.
First step when it starts: measure how much an Overture bounding-box read downloads
for a 6 x 6 km and a 40 x 40 km box.

## Measured (2026-11-24, spike 15)

- Buildings from Overture are in the engine (`saearth.fetch.overture_buildings`): the
  STAC catalogue picks the files that meet the box, the parquet footer statistics pick
  the row groups, and only those are read with range requests, by pyarrow alone (no
  DuckDB: a glob read took 413 MiB and 2.3 GB of memory, and its httpfs extension is a
  separate download). Lock Haven 6 x 6 km: 6.7 MB, 4.3 s (11.9 MB with building parts);
  40 x 40 km: 32 MB, 20 s. Cached by release and box; the default release is pinned
  (2026-11-18.0) and "latest" resolves to an id first.
- Lock Haven core: 1287 OpenStreetMap plus 4271 Microsoft ML footprints after cleaning
  (5558, from 1287). The spike script takes `--buildings-source osm|overture`; the
  default stays `osm` until the in-game check.
- Until the tag files exist, OSM tags of OSM-derived footprints come from the Overpass
  cache when present.

