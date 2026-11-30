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
  OpenStreetMap tile server. (Replaced on 2026-11-30, see the addendum at the end.)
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

## Addendum, 2026-11-30: the 2D basemap

The owner's decision: the app keeps OpenStreetMap's own raster tiles
(`tile.openstreetmap.org`) under its 2D map view; he likes that view, and the app is
expected to stay niche. This replaces the basemap line above. It is used within the
tile usage policy as read on 2026-11-30 (https://operations.osmfoundation.org/policies/tiles/,
no date on the page), which allows live viewing by apps and forbids bulk downloads,
offline use, pre-emptive fetching and scripted panning:

- The app names itself in its User-Agent, `SAndboxEarth/<version>` (the owner's
  wording), set on the window in `app/src-tauri/src/lib.rs`. Before 0.7.7 it sent the
  stock WebView2 one.
- The credit "(c) OpenStreetMap contributors" is always on the map, bottom right, and
  links to the copyright page. Before 0.7.7 it folded into a button once the map moved.
- Only the tiles in view are requested; the browser's own cache keeps them as the
  server's headers say. Nothing is prefetched, stored for offline use or scanned.
- Scripted runs of the UI set `VITE_BASEMAP=none`, so no script pans the map over
  their server.

The policy says access may be blocked without notice if a use degrades the service.
If that happens, the map's own outline still draws and only the background goes
blank; the fallback then is a basemap drawn from the map's own data or another
provider.
