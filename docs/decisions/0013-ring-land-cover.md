# 0013: The scenic ring's woods come from OpenStreetMap land cover

Date: 2026-11-27. Status: **accepted** (owner, 2026-11-27). This follows the owner's decision 5
of 2026-11-27 ("Fetch real land-cover data for the scenic ring instead of inferring forest
from slope"). Measurements are in `docs/spikes/39-ring-land-cover.md`.

## Decision (proposed)

- **Source.** The ring's cover comes from OpenStreetMap `landuse` and `natural` areas
  (woods, fields, grass, water, built-up land, rock) and `waterway=riverbank`. The query is
  coarse: closed ways under 400 m round are left out. It is fetched through the same
  Overpass path as the core's map data. One request covers the ring's square
  (`saearth.fetch.landcover`, data source `ring_land_cover`). It is cached by the exact
  query text, and that text includes the box, so the 20 km and 25 km rings are two cache
  entries.
- **Rule.** Every area takes a cover class from its tags. Areas are painted on a 62.5 m
  grid, largest first, so the smaller area wins, and water is painted last so it always
  wins. Each 250 m ring sample then takes its share of each class.
  - Where the data knows the ground, the ring is wooded by its share of wood.
  - Where the data says nothing, the old inference from the core still fills in.
  - Unmapped land is never assumed to be open (`saearth.ring.landcover`).
- **Not blocking.** The source is optional (`required: False`). A library downloaded
  before this change still builds: it infers the ring and says so in the build log.

## Licence reasoning

- **Data.** OSM data is ODbL 1.0, the same as the roads, water and land use we already
  fetch (decision 0008). Nothing new is redistributed by the project:
  - the data is downloaded on the user's machine at build time, into the user's cache;
  - the repository and release bundles hold no map data (rule 1 applies to game assets;
    the same practice holds for map data);
  - the code that downloads and reads it is our own, under MIT.
- **Built maps.** What the build makes from the data (tinted ring ground, canopy) is a
  Produced Work under ODbL. It needs the OSM attribution, which the map already carries
  for its other OSM sources (`OSM_ATTRIBUTION` in `saearth.fetch.mapdata`, shown in the
  download list). Users share recipes, not built maps (rule 3).
- **Decision 0008.** That decision says Overpass is a development tool only, and that
  land use should come from Overture before a public release. This stage follows the
  same rule as the core's land use: it uses Overpass now and moves when the others move.
  Its parsed form is source-neutral (classes and polygons), so that move is a change to
  the fetch stage only.

## Alternatives looked at, not chosen now

- **ESA WorldCover 10 m** (2020/2021).
  - Licence: CC BY 4.0, "provided free of charge, without restriction of use". Checked on
    2026-11-27 on esa-worldcover.org/en/data-access.
  - Required credit: "© ESA WorldCover project [year] / Contains modified Copernicus
    Sentinel data ([year]) processed by ESA WorldCover consortium".
  - Why it would help: it is global and complete, so it has no unmapped gaps.
  - Why not now: the files are 3 x 3 degree GeoTIFFs of several hundred MB each. A box
    read needs range requests into the cloud-optimised tiles. The ring needs only a
    coarse share per 250 m.
  - Good candidate to fill the ring where OSM is thin.
- **Overture `base` land cover.** Overture's docs (docs.overturemaps.org/guides/base)
  say it is "derived from ESA WorldCover". Overture's attribution page gives the base
  theme as ODbL, with ESA WorldCover credited under CC BY 4.0.
  - Why it would help: it is read the same way as Overture buildings, by box from
    parquet, and so it fits decision 0008's production path.
  - Recommended as the production source when the Overture switch happens. The licence
    for that use should be checked with the short legal read decision 0008 already asks
    for.

## Open for the owner

- Accept OSM through Overpass for the ring now (as for the core), with Overture land
  cover as the production path?
- Should a later version fill unmapped ring ground from WorldCover or Overture land cover,
  instead of inferring it from the core?
