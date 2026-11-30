# Data sources for production: what to use, what to avoid, what it costs

Research date: 2026-11-24. Research only; nothing was installed or changed in the repo.
Every statement below was read from the official page named next to it, on this date. Where a page showed a date, it is given; many policy pages show none, and that is said. Figures marked "measured" were taken here with read-only HTTP HEAD requests or bucket listings. Figures marked "estimate" are my arithmetic, not a vendor statement. "NOT VERIFIED" means I could not load an official page or run the test.

## 1. Summary for the owner

Most of the pipeline's data sits in public cloud buckets meant to be read directly (Overture, Copernicus, WorldCover, USGS), so it can take tens of thousands of users. Three things in the current plan are not safe:

1. **Overpass (the dev shortcut) cannot be the production path.** The overpass-api.de policy says an app's usage "counts towards the sum of requests made by all your users", the server "is overloaded", and commercial use should use self-hosted or paid servers.
2. **Overture keeps each release for about 60 days only.** A map "pinned" to a release id stops being re-fetchable two months later. The user's snapshot cache is the only durable copy, and a shared recipe naming an Overture release will not be reproducible unless we archive that release's slice.
3. **Overture's own PMTiles say "Don't use these tiles in production".** The BeamNG.Earth notes describe a project using them as its default; we should not copy that. Overture's road schema also has no field for traffic signals and no explicit sidewalk or lane-count fields, so the "detail tags" in the design still need an OSM source.

The responsible hosting piece is small: one static, read-only bucket of pre-cut OSM tag shards (optionally a basemap mirror and an Overture slice archive). On free-egress object storage this is estimated at well under a few dollars a month at every volume (section 8).

## 2. Recommendation table

| Kind of data | Use in production | Fallback | Avoid | Reason |
|---|---|---|---|---|
| Roads, buildings, water, land use | Overture GeoParquet, bbox read direct from public S3 | Overture Azure copy; user's cache | Overture `overturemaps-extras` PMTiles | Tiles labelled not for production |
| OSM detail tags (sidewalk, crossing, signals, lanes, surface, levels) | Our own static tag shards on free-egress storage, rebuilt monthly from the OSM planet | Geofabrik regional extract (opt-in, large) | overpass-api.de at app scale | Shared across all users, "do not expect high reliability" |
| Elevation, ring and default | Copernicus GLO-30 (GLO-90 far ring), AWS open data | GLO-90 | OpenTopography | Public bucket, no key; OpenTopography keyed and capped |
| Elevation, core, US | USGS 3DEP 1 m COG via TNM API and `prd-tnm` S3 | 3DEP 1/3 arc-second, then GLO-30 | OpenTopography 3DEP | Public domain, unmetered S3 |
| Elevation, core, elsewhere | GLO-30; national lidar via Mapterhorn as optional layer | GLO-30 | Mapterhorn as only path | Sponsor-funded, no SLA |
| Land cover | ESA WorldCover v200 (2021) COG on AWS | v100 (2020) | none | CC BY 4.0, public bucket |
| Canopy height | Meta/WRI CHMv2 after a spike | WorldCover tree class + OSM trees | unlicensed sources | Resolution and tiling not stated on registry |
| 2D basemap | Vector layer built from our own snapshot, or a mirrored PMTiles extract | Protomaps extract that WE copy once to our own bucket; users read ours | tile.openstreetmap.org; shared Protomaps API key | OSM bans offline use; API free for non-commercial only |
| Place search | Bundled gazetteer from Overture divisions/places | Nominatim on button press, 1 req/s | Nominatim autocomplete; Photon public API in bulk | Policy forbids; Photon "will be throttled" |
| Water, coast | Overture base water; OSM water polygons if needed | Overture only | none | Same ODbL family |
| Boundaries, driving side | Overture divisions `norms.driving_side` | Shipped country table | none | Field exists in the schema |

## 3. Overture Maps

**What it is.** A monthly open global map dataset (transportation, buildings, places, base, divisions, addresses) published as GeoParquet in public cloud storage. https://docs.overturemaps.org/getting-data/ (page "Last updated on Oct 27, 2026").

**Where.** S3 `s3://overturemaps-us-west-2/release/<RELEASE>/theme=<theme>/type=<type>/` and Azure `https://overturemapswestus2.blob.core.windows.net/release/<RELEASE>`. https://docs.overturemaps.org/getting-data/cloud-sources/ (no date). Community mirrors listed: BigQuery, Databricks, Fused, Source Cooperative, Snowflake, Wherobots. The page makes no fair-use, rate-limit or egress statement. No account or key (AWS CLI examples use `--no-sign-request`).

**Layout (measured by listing the bucket, release 2026-11-18.0):**

| Type | Files | Total |
|---|---|---|
| transportation/segment | 128 | 72.8 GB |
| transportation/connector | 32 | 25.0 GB |
| buildings/building | 512 | 277.6 GB |
| places/place | 16 | 12.0 GB |
| base/land_cover | 128 | 109.1 GB |
| base/water | 32 | 29.0 GB |
| base/land_use | 32 | 19.1 GB |
| divisions/division_area | 8 | 4.6 GB |

Files are parquet parts of about 0.4 to 0.5 GB each. Rows carry a `bbox` struct (`bbox.xmin` etc.) that DuckDB can use to skip row groups (docs example). S3 supports range reads.

**Extracting a bbox.** Documented routes: the `overturemaps download --bbox=xmin,ymin,xmax,ymax --type=building -f geojson` CLI (docs: "transfers only the data inside your bounding box"), and DuckDB filtering on the `bbox` struct. pyarrow is not covered on that page. `overturemaps` 2.1.1 on PyPI (uploaded 2026-11-10), MIT, Python 3.11 or later, pure wheel, depends on pyarrow, shapely, numpy, orjson, click, tqdm (https://pypi.org/pypi/overturemaps/json). The STAC catalog at https://stac.overturemaps.org/ lists releases (latest 2026-11-18.0) and a `latest.ddb` DuckDB file.

**Bytes a bbox query transfers: measured 2026-11-24** (docs/spikes/15-overture-buildings.md). The STAC collection of each type lists every file's bounding box, so a box opens only the files that meet it (Lock Haven: 1 of 512 building files); each file's footer has min/max statistics of the `bbox` columns per row group, so only the meeting row groups are read with range requests (Lock Haven: 2 of 256). Buildings for the 6 x 6 km Lock Haven core: 6.7 MB in 6 requests, 4.3 s (11.9 MB, 6.6 s with `building_part`, which gives no rows there); 40 x 40 km: 32.0 MB in 21 requests, 19.6 s, 35,306 buildings. DuckDB on the one known file: 6.2 MiB in 2.4 s; DuckDB on a glob of the release: 412.7 MiB, 44 s, 2.3 GB of memory (it reads all 512 footers), plus a 17.5 MB httpfs extension downloaded at first use. The overturemaps CLI: about 8.5 MB, 3.2 s. The engine reads with pyarrow alone (decision 0002). Transportation and base themes not measured yet.

**Release cadence and pinning.** https://docs.overturemaps.org/release-calendar/ (no date). Monthly since October 2023. Major (breaking) schema changes only in March, June, September, December; minor changes any month, "usually not announced in advance". Latest 2026-11-18.0, schema v2.0.0. Tags look like `yyyy-mm-dd.x`. **Public releases are kept for at most 60 days** (confirmed by listing the bucket: only 2026-09-23.1, 2026-10-21.0 and 2026-11-18.0 exist). Changelogs and bridge files stay.

**Licences per theme.** https://docs.overturemaps.org/attribution/ (page "Last updated: May 15, 2026"):

| Theme | Licence |
|---|---|
| Base | ODbL |
| Buildings | ODbL (theme); sources: OpenStreetMap ODbL, Microsoft Global ML Building Footprints ODbL, Google Open Buildings CC BY 4.0, Esri Community Maps CC BY 4.0, plus USGS 3DEP, a Zenodo East Asia set (CC BY 4.0), IGN Spain BTN (CC BY 4.0), City of Vancouver (OGL Vancouver) |
| Divisions | ODbL |
| Transportation | ODbL, plus TomTom credit |
| Places | no theme licence; per source CDLA Permissive 2.0 (most), Apache 2.0 (Foursquare), CC0 (AllThePlaces) |
| Addresses | per country (CC BY 4.0, CC0, DL-DE-BY-2.0, others) |

Exact wording on that page: "© OpenStreetMap contributors. Available under the Open Database License." (Base, Buildings, Divisions, Transportation); buildings also "Global ML Building Footprints. Licensed by Microsoft under the Open Database License.", "Google Open Buildings. Available under CC BY 4.0.", "Esri Community Maps contributors. Available under CC BY 4.0." (each needed only when a map uses that source; every row names its dataset and licence in `sources`, re-read 2026-11-24); "Data from TomTom." (Transportation); "Copyright 2024 Foursquare Labs, Inc. All rights reserved." (Places, Foursquare); optional general citation "Overture Maps Foundation, overturemaps.org"; Explorer example "© OpenStreetMap contributors, Overture Maps Foundation".

**Schema: carried and not carried.**
- Segment fields (https://docs.overturemaps.org/schema/reference/transportation/segment/): `class`, `subclass`, `subtype`, `road_surface`, `road_flags`, `width_rules`, `speed_limits`, `access_restrictions`, `level_rules`, `names`, `connectors`, `routes`, `destinations`, `prohibited_transitions`, `sources`. The transportation guide (https://docs.overturemaps.org/guides/transportation/) lists `footway` with `sidewalk` and `crosswalk` subclasses, so sidewalks and crossings exist as separate line segments where OSM maps them that way. There is no field for traffic signals, no lane-count field in the list, and no on-road `sidewalk=both` style tag. The guide does not list which OSM tags are dropped. Treat anything not in the schema as absent.
- Building fields, seen in a real sample (Lock Haven, spike 15): no mapped heights; Microsoft heights on 94 % of footprints but low (about 2.5 m per mapped floor); 13 floor counts, all from OSM; no roof data; each row carries the OSM record id (`w123@4`) when OSM-derived. Schema (https://docs.overturemaps.org/schema/reference/buildings/building/): `height`, `num_floors`, `num_floors_underground`, `min_height`, `roof_shape`, `roof_height`, `roof_material`, `roof_color`, `roof_direction`, `facade_color`, `facade_material`, `class`, `subtype`, `has_parts`, `is_underground`. The buildings guide says "Many Overture Maps buildings are derived from ML sources", with lower precision especially in the Global South, and ML output can include containers, carports and solar panels. It gives no height-coverage statistics.
- Divisions: `norms.driving_side` with values `left` or `right` (https://docs.overturemaps.org/schema/reference/divisions/types/norms/ and `.../common/scoping/side/`).
- Joining to OSM tags: each segment's `sources` entries show `dataset: OpenStreetMap` and a `record_id` like `w338134264@15` (way id and version) in the docs examples, so a join key to the OSM way exists in principle. The page does not say how ways are split into segments, or whether one segment can combine several OSM records (an example combined two relation records and a way). NOT VERIFIED: one-to-many behaviour; test with a sample.
- Not carried or not documented: embankments, traffic signals, crossing node tags, lanes, `sidewalk=*` on roads, shop/amenity detail beyond Places categories. Verify each field with a real sample.

**Overture PMTiles.** `https://overturemaps-extras-us-west-2.s3.us-west-2.amazonaws.com/tiles/<RELEASE>/<THEME>.pmtiles`. The cloud-sources page says "Don't use these tiles in production"; https://docs.overturemaps.org/examples/overture-tiles/ ("Last updated on Aug 10, 2026") says they are "not designed to be a production-ready cartographic basemap". The host in the BeamNG notes (`tiles.overturemaps.org/...`) returned HTTP 400 when I tested it.

**Reliability.** Public buckets, no SLA stated; releases disappear after 60 days; minor schema changes can arrive unannounced, so parse defensively and record the schema version in the snapshot manifest.

**Python libraries (PyPI JSON read 2026-11-24, Python 3.12):**

| Library | Version | Licence | cp312 wheels, Windows and Linux |
|---|---|---|---|
| duckdb | 2.0.1 | MIT (classifier) | yes (abi3) |
| pyarrow | 26.0.1 | Apache-2.0 | yes |
| shapely | 2.2.0 | BSD-3 | yes |
| geopandas | 1.2.0 | BSD-3 | pure Python |
| overturemaps | 2.1.1 | MIT | pure Python |
| pystac-client | 0.9.1 | Apache-2.0 | pure Python |
| obstore | 0.12.1 | MIT (classifier) | yes (abi3) |

Choose one parquet reader (pyarrow or duckdb) to limit PyInstaller size; bundle sizes NOT VERIFIED.

## 4. OpenStreetMap, Overpass, extracts

**Overpass main instance.** https://wiki.openstreetmap.org/wiki/Overpass_API (page last edited 22 November 2026). Rules: no more than 10,000 queries per day and 1 GB per day, 10 minutes total processing, and "Regular use should divide these by 100"; for apps, "the usage counts towards the sum of requests made by all your users"; identify the app via User-Agent or Referer; no parallel running of scripts; "Commercial use should use self-hosted or paid Overpass servers"; after a 429 or 406 "pause for 30 seconds"; "Nowadays this server is overloaded - be mindful of that, do not overconsume resources and do not expect high reliability." Cache, rate-limit and use extracts for large needs.

**Other public instances (same page).** VK Maps (Russia): "no requests limitations". Private.coffee: no rate limit, asks for advance notice of large-scale use. NextGIS: no limits, asks for an API key. Dresel systems: 4 parallel queries per IP. AC3 (Colombia): 20 parallel. Spainip.es: rate-limited gateway, experimental. Overpass.ch: free tier 10k requests per month, 30 per minute. Geofabrik, Tracestrack, Overspan: payment required. Most are volunteer servers; relying on them from a distributed app has the same risk as the main one.

**Paid hosted Overpass.** https://overpass.ch/ (no date): free plan 10,000 queries a month, no commercial use; paid Overpass from $25 a month for 100,000 queries, 2 parallel queries, commercial use; dedicated server from $649 a month. Terms page not read. A single shared key would be used up at about 100,000 builds a month.

**Regional extracts.** Geofabrik https://download.geofabrik.de/ (no date): `.osm.pbf` per region, "normally updated every day", ODbL with attribution to "OpenStreetMap Contributors and Geofabrik GmbH". Continent sizes: Europe 33.1 GB, Asia 15.4 GB, North America 18.2 GB. https://download.geofabrik.de/technical.html states no bandwidth limit or bulk rule, and says older timestamped files are deleted after a while. NOT VERIFIED whether an unwritten fair-use limit exists. Not suitable for every user to download.

**OSM planet.** https://wiki.openstreetmap.org/wiki/Planet.osm (figures as of 2026-11-01): planet PBF 89.1 GB; weekly full files; minutely, hourly and daily diffs. AWS open data `s3://osm-planet-eu-central-1/` and `s3://osm-planet-us-west-2/`; the page says AWS buckets have "unlimited bandwidth" and "No AWS account required" (also https://registry.opendata.aws/osm/); `osm-pds` (us-east-1) holds cloud-native analytics data in an unnamed format. This is the input for our own monthly tag-shard job. **OSM US Layercake (candidate alternative for tags).** https://layercake.openstreetmap.us/ and https://openstreetmap.us/our-work/layercake/ (newest news item Sep 8, 2026): OSM split into thematic layers as GeoParquet; the docs say tools fetch only the parts they need with HTTP range requests; data credited to OpenStreetMap contributors under the ODbL. The pages do NOT state geographic coverage (the BeamNG notes say outside-US coverage is undetermined), the URL layout, the update cadence, or any fair-use or app terms. It is run by a US non-profit with unstated capacity. Treat it as a candidate to test as the tag source or fallback, not as proven; if a spike shows it is global, fresh and tolerant of direct reads, our own tag shards become the fallback instead of the primary.

Python reader: `osmium` 4.3.2, BSD-2-Clause, cp312 wheels for Windows and Linux.

**OSM standard tile server.** https://operations.osmfoundation.org/policies/tiles/ (no date; "may change at any time"). Forbidden: bulk downloading including "pre-seeding areas, building tile archives"; "Offline use is not permitted on tile.openstreetmap.org"; generic library User-Agents (python-requests, okhttp, curl are blocked). Allowed: normal interactive viewing, stable identifying User-Agent, honour cache headers (keep at least 7 days if you cannot read them), visible attribution "© OpenStreetMap contributors". Not usable for an offline basemap.

**Nominatim.** https://operations.osmfoundation.org/policies/nominatim/ (no date): maximum 1 request per second; client-side autocomplete is not allowed; stock User-Agents "will not do"; apps should be switchable off without an update; "If at all possible, set up a proxy and also enable caching".

## 5. Elevation

**Copernicus GLO-30 and GLO-90 (already in `dem.py`).** https://registry.opendata.aws/copernicus-dem/ (no date; data is the 2021 release). Buckets `copernicus-dem-30m` and `copernicus-dem-90m`, eu-central-1, Cloud Optimized GeoTIFF, anonymous access, update frequency "None". Licence: "available on a free basis for the general public" under the Copernicus licence. Measured: both support `Accept-Ranges: bytes`; one GLO-30 tile (N51 E000) is 30.9 MB, one GLO-90 tile 3.7 MB (Last-Modified 2022-05-09). Naming (https://copernicus-dem-30m.s3.amazonaws.com/readme.html): `Copernicus_DSM_COG_10_N51_00_E000_00_DEM` (10 = arc-seconds for GLO-30, 30 for GLO-90). Known issues from that readme: a surface model (includes buildings and vegetation), some countries' GLO-30 tiles not public, ocean has no tiles (treat as zero), edge rows trimmed. `dem.py` downloads whole tiles; a 6 x 6 km box is usually one tile (about 31 MB) and a 40 x 40 km box touches 1 to 4 tiles (31 to 124 MB). Range reads would cut that to roughly 1 MB (estimate) and are worth doing at scale.

Attribution, two official wordings:
- AWS registry: "Copernicus Digital Elevation Model (DEM) was accessed on DATE from https://registry.opendata.aws/copernicus-dem."
- Copernicus Data Space page (https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM): "© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved", and for modified data a "produced using Copernicus WorldDEM-30" statement. That page lists releases 2019_1 to 2024_1 (latest July 2024); the AWS buckets carry the 2021 release, which cannot change underneath us, so it is a stable pin.

**USGS 3DEP.** https://www.usgs.gov/3d-elevation-program/about-3dep-products-services (no date): "All 3DEP products are available, free of charge and without use restrictions". Products: 1 m (project-based, partial coverage; a seamless 1 m product "in production since mid-2025" in 10 x 10 km COG tiles), 1/3 arc-second (full US, about 10 m), 1 arc-second. The page names no credit line; the AWS lidar registry says "US Government Public Domain".
- TNM Access API (measured): `GET https://tnmaccess.nationalmap.gov/api/v1/products?datasets=Digital Elevation Model (DEM) 1 meter&bbox=minLon,minLat,maxLon,maxLat&prodFormats=GeoTIFF&max=5` returned 12 items for a San Francisco test box, each with `downloadURL`, `sizeInBytes`, `boundingBox`, `lastUpdated`. The documentation page loaded only as a title, so rate limits are NOT VERIFIED.
- S3 (measured): `https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects/<project>/TIFF/USGS_1M_<utm>_<xy>_<project>.tif`; one 10 x 10 km tile is 86 MB; range requests work. 1/3 arc-second: `.../Elevation/13/TIFF/current/n38w123/USGS_13_n38w123.tif`, 223 MB, range requests work.
- Estimate: a 6 x 6 km box at 1 m is about 30 MB compressed from 1 to 4 tiles. Do not fetch 1 m beyond the core (40 x 40 km would be about 1.4 GB).
- Point clouds: `usgs-lidar-public` (EPT, us-west-2) free; `usgs-lidar` is Requester Pays, so avoid (https://registry.opendata.aws/usgs-lidar/).
- Libraries: `rasterio` 1.5.2 (BSD-3, Python 3.12 or later, cp312 wheels both OSes), `pyproj` 3.8.0 (MIT, wheels both OSes), `rio-cogeo` 7.0.4 (BSD-3, pure).

**OpenTopography.** https://opentopography.org/developers (no date): keys required; free limits per 24 hours are 200 calls for academics and 50 for non-academics; 3DEP 1 m limited to academic users; "Integrating the API into commercial software requires an Enterprise API key"; keys may not be shared or embedded in an app. Not usable by a distributed app.

**Mapterhorn.** https://mapterhorn.com data-access, FAQ and attribution pages (none dated). Terrarium-encoded 512 px WebP at `https://tiles.mapterhorn.com/{z}/{x}/{y}.webp`; PMTiles at `https://download.mapterhorn.com/` (planet z0-12 measured at 355.6 GB; higher-zoom regional files; `download_urls.json`). FAQ: commercial and non-commercial use allowed subject to source licences; offline use and caching allowed "to the best of the project's knowledge"; "Currently it does not have rate-limiting"; use `pmtiles extract` for bulk; sponsor-funded, Cloudflare R2 support. No licence of its own; the attribution file (https://download.mapterhorn.com/attribution.json) lists 151 sources (national lidar for US, Canada, Australia, NZ, many European countries, Japan) under CC BY 4.0, public domain, Licence Ouverte 2.0, DL-DE, OGL, CC0 and others. Use as an optional high-resolution layer, never the only path.

## 6. Land cover and trees

**ESA WorldCover.** https://esa-worldcover.org/en/data-access (no date) and https://registry.opendata.aws/esa-worldcover-vito/. v100 (2020, released October 2021) and v200 (2021, released October 2022); not strictly comparable. Bucket `esa-worldcover`, eu-central-1, 3 x 3 degree COG tiles, 11 classes, anonymous. Measured: `v200/2021/map/ESA_WorldCover_10m_2021_v200_N51E000_Map.tif` is 37.1 MB with range support. Licence CC BY 4.0. Attribution: "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium". Range-read estimate: under 1 MB for 6 km, a few MB for 40 km.

**Canopy height.** Meta/WRI CHMv2, https://registry.opendata.aws/dataforgood-fb-forestsv2/ (no date; announced March 2026 per search results). `s3://dataforgood-fb-data/forests/v2/global/dinov3_global_chm_v2_ml3/`, us-east-1, GeoTIFF, CC BY 4.0. Citation: "Meta and World Resources Institute (WRI), 2026, Version 2 High Resolution Canopy Height Maps (CHMv2)"; imagery credit Vantor (© 2016). Resolution, tiling and COG status are NOT stated, so "1.2 m" from the BeamNG notes is NOT VERIFIED. Update frequency "TBD". v1 is at https://registry.opendata.aws/dataforgood-fb-forests/ (CC BY 4.0, "Meta and WRI 2024", Maxar imagery).

## 7. Basemap, geocoding, other layers

**Protomaps.** https://docs.protomaps.com/basemaps/downloads (no date). Daily planet builds, listed at https://maps.protomaps.com/builds; the page says hotlinking "is discouraged" and to copy the tileset to your own storage. Measured: `https://build.protomaps.com/20261123.pmtiles` exists, 139.7 GB, range requests work (the URL pattern is my probe; the docs do not state it). Retention: past week plus latest per patch version; BLAKE3 hashes. The basemap is "an Open Database License (ODbL) Produced Work"; OpenStreetMap attribution required; generator code is open source. Extraction: `pmtiles extract SRC OUT --bbox=minLon,minLat,maxLon,maxLat --maxzoom=N` (https://docs.protomaps.com/pmtiles/cli); source must be clustered; `--minzoom` can need many more requests; each added zoom level roughly doubles size. `go-pmtiles` is BSD-3-Clause and a single binary (https://github.com/protomaps/go-pmtiles; its releases list did not load). Python `pmtiles` 3.8.1, BSD-3, pure wheel.
- Extract size for 6 x 6 and 40 x 40 km: NOT MEASURED.
- Hosted API (https://protomaps.com/api, no date): "free for non-commercial use", key required, commercial use via GitHub Sponsors, limits not stated. One key shared by every user of a tool is not what that model expects.
- Hosting cost: the Protomaps calculator (https://docs.protomaps.com/deploy/cost) for 1,000 GB egress and 110 GB stored shows $119.56 a month on AWS (CloudFront $100) and $11.45 on Cloudflare (includes the $5 Workers plan).

**OpenFreeMap.** https://openfreemap.org/tos/ ("last updated November 24, 2026") and https://openfreemap.org/quick_start/. Free "as-is", no warranties, may be discontinued without notice. Offline downloads at most 3,000 tiles and 50 MB, at most 4 parallel requests, unique identifying User-Agent; "Automated data collection is prohibited, except for offline downloads". Example attribution "© OpenMapTiles Data from OpenStreetMap". Planet images are offered for self-hosting. Good for a live online basemap, too small a cap for a per-map offline file.

**VersaTiles.** https://docs.versatiles.org/ (open-source ecosystem, "Released under Unlicense"). Its public-server guide URL returned 404, so terms, limits and attribution for tiles.versatiles.org are NOT VERIFIED. Do not depend on it.

**Our own basemap.** The editor needs roads, buildings, water, parks and labels, all in the snapshot already. Cutting a small vector-tile file from the snapshot removes every basemap dependency and every extra attribution beyond OSM and Overture. Tooling (tippecanoe, planetiler) was not researched for packaging here; I recommend a spike before committing to Protomaps.

**Geocoding.** Nominatim rules above. Photon (https://photon.komoot.io/, no date): "please be fair - extensive usage will be throttled", no numbers, no availability guarantee, source at github.com/komoot/photon. Overture places (12.0 GB planet, mostly CDLA Permissive 2.0) and divisions (ODbL; names, hierarchy, population) can build a small offline gazetteer of towns and districts shipped as a static file. Street-level search is unnecessary for choosing a 6 km box.

**Water and coast.** Overture base `water` (ODbL). OSM water polygons and coastlines at https://osmdata.openstreetmap.de/ (shapefiles derived from OSM; size, cadence and licence not on the page I read, so NOT VERIFIED; ODbL expected).

**Boundaries and driving side.** Overture divisions: `division_area`, `division_boundary`, `norms.driving_side`; derived from OSM and geoBoundaries, published as ODbL (https://docs.overturemaps.org/guides/divisions/).

## 8. Architecture: staying serverless

**Safe from every user's machine (public buckets, no key, built for direct reads):** Overture GeoParquet; Copernicus GLO-30/90; WorldCover; CHMv2; USGS 3DEP via TNM API and `prd-tnm` S3 (cache the tile list; TNM limits unverified); Mapterhorn as an optional extra with an off switch.

**Not safe per user at scale:** overpass-api.de and other volunteer Overpass servers; tile.openstreetmap.org; Nominatim beyond a user-triggered single search; a shared Protomaps API key; hotlinking Protomaps daily builds; OpenTopography.

**Worth hosting ourselves (one static bucket):**
1. **OSM tag shards.** A monthly job reads the OSM planet from the AWS open-data bucket, keeps only the tags we use (sidewalk, crossing, signals, lanes, surface, levels, shop/amenity), and writes small tiled files to a free-egress bucket. A build reads 1 to 4 shards for its bbox. This is a derived OSM database, so ODbL share-alike applies to the shards; publishing them openly satisfies it.
2. **Overture slice archive (optional).** Store the same bbox-tiled slices of each monthly Overture release we ship against, so recipes stay reproducible past 60 days.
3. **A tiny remote config file** that can disable or redirect a source without an app update.
4. Basemap: generated from the snapshot (no hosting) or one mirrored Protomaps extract.

**Cost estimate.** Prices: Cloudflare R2 (https://developers.cloudflare.com/r2/pricing/, no date): $0.015 per GB-month, Class A $4.50 per million, Class B $0.36 per million, egress free, free tier 10 GB-month, 1 million Class A and 10 million Class B per month. Backblaze B2 (https://www.backblaze.com/cloud-storage/pricing): from $6.95 per TB-month, egress free up to 3x stored then $0.01 per GB. Assumptions (mine): 40 GB stored (tag shards plus Overture slice archive); a build reads 20 MB from us in 40 range requests; the monthly rebuild runs on a rented machine for a few hours (price not researched; estimate $5 to $20 a month).

| Builds a month | Egress | Reads | R2 bill excluding rebuild machine |
|---|---|---|---|
| 1,000 | 20 GB | 40 thousand | about $0.45 (storage above free tier) |
| 10,000 | 200 GB | 400 thousand | about $0.45 |
| 100,000 | 2 TB | 4 million | about $0.45 (reads inside the free 10 million) |

On a conventional CDN at the $0.10 per GB the Protomaps calculator implies for CloudFront, the same traffic would be about $2, $20 and $200 a month. Mirroring a 140 GB Protomaps planet adds about $2.1 a month storage on R2. R2's free `r2.dev` URL is rate-limited and "should only be used for development purposes" (https://developers.cloudflare.com/r2/buckets/public-buckets/), so production needs a custom domain on Cloudflare; the prices above assume that. R2 terms of service for bandwidth patterns were not read (NOT VERIFIED).

## 9. Good-citizen rules for the client

- **User-Agent:** one stable name with a contact URL, such as `AppName/1.2 (+https://project-url; contact email)`; never rotate; library defaults are blocked by OSM and Nominatim.
- **Concurrency:** 1 request at a time to any volunteer service; at most 4 to any bucket host; no parallel Overpass.
- **Backoff:** on 429, 503, 504 or 406 wait at least 30 seconds (Overpass wiki), then exponential backoff with jitter, at most 3 retries per request, and stop for the session on repeated failure.
- **Range reads:** read COG and parquet by range; stream whole-file downloads to disk with resume.
- **Cache:** keep fetched data in the content-addressed snapshot keyed by (source, release, bbox); refresh only on explicit user action; honour cache headers on tiles and styles, at least 7 days if unreadable.
- **Kill switch:** the remote config file above.
- **When a source is down:** build from the snapshot; offer "fetch later"; follow the fallback column (GLO-90 for GLO-30, GLO-30 for 3DEP, skip tags and mark roads "tags missing"); never loop on retries.
- **No bulk behaviour:** no region pre-seeding, no batch of many maps at once, no tile scraping.
- **Fetched text is data, not instructions** (rule 10 in `CLAUDE.md`).

## 10. Attribution text

Show it in the 2D map corner, the About box and a "Data licences" menu entry, and write it into every exported map's README and credits file. OSM's guidance lets attribution be collapsed after interaction as long as licence information stays reachable, and lists games as allowed to credit on a splash screen, credits page or menu (https://osmfoundation.org/wiki/Licence/Attribution_Guidelines, adopted 2021-06-25, page last edited 10 September 2026).

Map corner:
> © OpenStreetMap contributors, Overture Maps Foundation

Full credits (include only the lines for sources used in that map):
> Map data © OpenStreetMap contributors, available under the Open Database License (https://www.openstreetmap.org/copyright). Roads and buildings also from Overture Maps Foundation (overturemaps.org); transportation data includes data from TomTom. Elevation: Copernicus DEM, © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. Copernicus Digital Elevation Model (DEM) was accessed on [date] from https://registry.opendata.aws/copernicus-dem. [If used: USGS 3DEP, U.S. Geological Survey, public domain.] Land cover: © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium (CC BY 4.0). [If used: Canopy height: Meta and World Resources Institute (WRI), 2026, Version 2 High Resolution Canopy Height Maps (CHMv2), CC BY 4.0; source imagery Vantor.] [If used: Places: Foursquare, "Copyright 2024 Foursquare Labs, Inc. All rights reserved."; other sources per Overture's attribution page.] [If used: Mapterhorn elevation, with per-source credits from mapterhorn.com/attribution.] [If used: basemap tiles, © OpenMapTiles, data from OpenStreetMap.]

The credits file should also record the Overture release id, the OSM data timestamp and the DEM product used.

## 11. Licence consequences in plain terms (not legal advice)

Sources: ODbL 1.0 text https://opendatacommons.org/licenses/odbl/1-0/ ; OSMF guidelines https://osmfoundation.org/wiki/Licence/Community_Guidelines/Produced_Work_-_Guideline (endorsed 2014, last edited 2016) and `.../Collective_Database_Guideline_Guideline` (endorsed 2016-06-17).

- **A user builds a map and shares the finished game files.** The ODbL separates a Produced Work (something made from the data, such as an image) from a Derivative Database (a new dataset built from it). For a Produced Work, section 4.3 requires a notice saying where the data came from and that it is under the ODbL; share-alike (4.4) applies to Derivative Databases, not Produced Works. Game models, placement files and path files look much closer to a Produced Work than to a database, but this is not settled: the OSMF guideline says a result meant for extracting the original data is a database. Intermediate layers (snapshots, GeoJSON, road graphs) shared publicly are Derivative Databases and must be offered under the ODbL.
- **Section 4.6:** for a Produced Work or Derivative Database you must offer recipients a machine-readable copy of either the database or "a file containing all of the alterations made to the Database or the method of making the alterations". A published recipe that regenerates the map can serve as the "method", so sharing a recipe is the easy path.
- **A user shares only a recipe** (bbox, options, release ids, edit log, no map data). No database is distributed, so the ODbL is not triggered by the recipe; the recipient fetches data and attributes it themselves. Recipes that name an Overture release become unfetchable after about 60 days unless we archive it (section 8) or offer "use latest".
- **Our code stays MIT.** Share-alike concerns the data, not the code. Tag shards we publish are an ODbL derived database and must be labelled so.
- **Mixing OSM-derived and other data** (for example GLO-30 heights joined onto OSM roads): per the collective-database guideline, share-alike reaches only the OSM part if the other data never references OSM; joining by key counts as a reference, so keep layers separable in exported data.
- **Attribution is required** for a produced game map; OSM waives it only for tiny uses (static images under 100 features or 10,000 m2).
- **Places** mix CDLA Permissive 2.0 (attribution only) and per-source terms; keep each record's `sources` field if we export places.

## 12. Decisions for the owner (with recommendation)

1. **Replace Overpass before any public release?** Yes. Overture plus our own tag shards. Keep Overpass only as an opt-in developer tool within the policy.
2. **Host anything ourselves?** Yes, one static bucket on a free-egress store (tag shards, optional Overture slice archive, remote config). Estimated under about $1 a month at 100,000 builds, plus a monthly rebuild machine.
3. **60-day Overture retention?** The user's cache is the pin; archive slices of each release we ship against; support "use latest" in recipes.
4. **Basemap?** Generate from the snapshot first; else mirror a Protomaps extract; never hotlink; never OSM standard tiles.
5. **Geocoding?** Shipped offline gazetteer from Overture divisions and places, plus a button-triggered Nominatim lookup within its policy; no autocomplete.
6. **Canopy height?** Optional until a spike confirms CHMv2 resolution, tiling and read cost; otherwise WorldCover tree cover.
7. **Elevation outside the US?** GLO-30 default; national lidar via Mapterhorn as optional layer with per-source credits.
8. **ODbL stance?** State in the README that exported maps are treated as a Produced Work with the notice above and that sharing intermediate data layers carries the ODbL; get a short legal read before the first public release.
9. **Overture themes to fetch?** Transportation, buildings, base water and land use, divisions. Skip land_cover (109 GB; WorldCover covers it); take places only if the gazetteer needs them.

## 13. What I could not verify

- Real bytes transferred by an Overture bbox query: measured for buildings (see section 3 and spike 15); transportation, base water and land use not yet.
- OSM US Layercake coverage, URL layout, cadence and terms (not stated on its pages); one-to-many mapping of Overture segments to OSM ways.
- Which OSM tags Overture drops (guides do not list them); per-field coverage of lanes and signals.
- Protomaps extract size for either box; go-pmtiles release and platform list (page did not load).
- TNM Access API rate limits and docs (page returned only a title).
- Geofabrik fair-use limits (none stated), OSM water polygons licence and size, VersaTiles public server terms (404), Photon numeric limits.
- CHMv2 resolution and tiling; the "1.2 m" figure in the BeamNG notes.
- Whether Mapterhorn's "no rate-limiting" survives mass use; its coverage and docs pages did not load.
- R2 terms of service; AWS egress prices (I used the Protomaps calculator's implied $0.10 per GB).
- Any Overture or AWS statement on how many users may read the buckets; none found, and the AWS Open Data sponsorship terms were not read.
- Legal reading of "Produced Work" for a generated game map; the cited texts are the licence and OSMF guidelines, not advice.
- Most policy pages show no date (OSM tile and Nominatim policies, Protomaps, Overpass.ch, Photon, Geofabrik); treat all as "as of 2026-11-24".
