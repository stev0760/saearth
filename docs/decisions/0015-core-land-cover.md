# 0015: Unmapped woods in the core come from ESA WorldCover 10 m (CC BY 4.0)

Date: 2026-11-28. Status: **accepted (owner, 2026-11-27)**: the owner accepted a satellite
land-cover source for the core on the night of 2026-11-27, subject to this licence
review, which holds (below). Measurements: `docs/spikes/55-map-data-sources.md`.

## Decision

- **Source.** ESA WorldCover 10 m 2021 v200 (Zanaga et al. 2022,
  https://doi.org/10.5281/zenodo.7254221), read from the public AWS Open Data bucket
  `s3://esa-worldcover` (eu-central-1) over HTTPS, as one window of the 3 x 3 degree
  cloud-optimised tile(s) covering the core: a few hundred KB and 2 to 4 range requests
  per map (`saearth.fetch.worldcover`, data source `land_cover`, optional). No account,
  no key.
- **Rule.** OpenStreetMap land use stays the first word. The satellite class is used only
  on 10 m cells whose centre lies in no mapped OSM area that says what is on the ground:
  every cached area with a `landuse`, `leisure`, `amenity`, `natural`, `aeroway` or
  `man_made` tag (`saearth.generate.landcover.mapped_land_use`), not counting
  designations and lines (nature reserves, protected areas, tree rows, cliffs, dykes:
  `NOT_COVER`). There, for the forest (`saearth.build.glue.forest.land_cover_areas`):
  tree cover becomes forest stands under the preset's unchanged stand rule; cells
  within 20 m of a building are left to the town (garden and street trees are the props
  stage's); gaps up to about 60 m wide between mapped woods stay open (cuts, rides,
  power lines); pieces under 300 m2 are dropped. Cropland and grassland/pasture are
  exposed as cells and polygons; the farmland lane (spike 57) builds its fields from
  them.
- **Switch.** Build option `land_cover`, default on; recipe setting `"land_cover": false`
  turns it off. **It controls both lanes**: the forest's unmapped woods and the farmland
  lane's land-cover fields. A map without the download builds as before.
- **Overture `land_cover`** (derived from WorldCover, polygons generalised per zoom level)
  was looked at and not chosen for the core: it is the same data simplified, published
  under the base theme's ODbL, and its file for this region is 893 MB across 128 row
  groups, while the raw 10 m window is ~200 KB. It remains a candidate for the scenic
  ring (decision 0013's open question).

## Licence review

Not legal advice. Read on 2026-11-28 (a fetch tool summarising pages; quotes as reported)
and in the data file itself.

- ESA data-access page (https://esa-worldcover.org/en/data-access): "The ESA WorldCover
  product is provided free of charge, without restriction of use. For the full license
  information see the Creative Commons Attribution 4.0 International License", and
  "Publications, models and data products that make use of these datasets must include
  proper acknowledgement". Map attribution template: "© ESA WorldCover project [year] /
  Contains modified Copernicus Sentinel data ([year]) processed by ESA WorldCover
  consortium".
- AWS Open Data registry (https://registry.opendata.aws/esa-worldcover-vito/): licence
  "CC-BY 4.0", managed by VITO.
- The GeoTIFF we read carries the same in its own metadata (read with GDAL from tile
  N39W078): `license: CC-BY 4.0 - https://creativecommons.org/licenses/by/4.0/`,
  `copyright: ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data
  (2021) processed by ESA WorldCover consortium`.
- Not read: the VITO "Terms and conditions" page linked from the data-access page, and
  the ESA FAQ (404).

What CC BY 4.0 asks of us (as in decision 0012): credit, the licence name and link, and
a statement that the material was modified. We modify it (resampled to the map's local
10 m grid, reclassified into nine classes, masked by OSM land use, traced into
polygons), so the credit says "modified". Commercial use and redistribution are allowed.
CC BY has no share-alike, so it does not bind our MIT code or the other data. The grant
is irrevocable for the copy obtained (CC FAQ, decision 0012).

Where the credit goes:
- `Source.attribution` of `land_cover` in `saearth.fetch.mapdata` (shown in the app's
  download list with the licence and link): "© ESA WorldCover project 2021 / Contains
  modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium",
  licence "CC BY 4.0".
- A build that used it: the forest line of the build log names the source; the map's
  credits must list the line above with "CC BY 4.0, modified (resampled, reclassified,
  masked by OpenStreetMap land use)". Users share recipes, not built maps (rule 3); the
  data itself is never in the repository or a release bundle (it is fetched by the user).
- The app's credits page (app lane, not done here): add the same line and the DOI.

Risk: low. The licence is stated identically on the producer's page, the AWS registry
and inside the file. Open: the VITO terms page was not read.
