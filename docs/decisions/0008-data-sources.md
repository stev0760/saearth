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
