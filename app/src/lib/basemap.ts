// Basemap for the 2D view: OpenStreetMap's own raster tiles, viewed live.
//
// The owner's choice (docs/decisions/0008-data-sources.md, 2026-11-30), used within
// the tile usage policy (https://operations.osmfoundation.org/policies/tiles/):
// the app names itself in its User-Agent (app/src-tauri/src/lib.rs), the credit is
// always on the map (AreaMap.svelte), only the tiles in view are requested, and
// nothing is stored for offline use or fetched ahead. Scripted runs of the UI use
// VITE_BASEMAP=none, so that no script pans the map over their server.
// Override with:
//   VITE_BASEMAP_STYLE_URL=<MapLibre style URL>   use another style
//   VITE_BASEMAP=none                              no basemap, overlay only

import type { StyleSpecification } from "maplibre-gl";

const BACKGROUND = "#1b1f24";

const blank: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: "background", type: "background", paint: { "background-color": BACKGROUND } }],
};

const osmRaster: StyleSpecification = {
  version: 8,
  sources: {
    basemap: {
      type: "raster",
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256,
      maxzoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    },
  },
  layers: [
    { id: "background", type: "background", paint: { "background-color": BACKGROUND } },
    {
      id: "basemap",
      type: "raster",
      source: "basemap",
      paint: { "raster-saturation": -0.6, "raster-brightness-max": 0.75 },
    },
  ],
};

export function basemapStyle(): StyleSpecification | string {
  const url = import.meta.env.VITE_BASEMAP_STYLE_URL as string | undefined;
  if (url) return url;
  return import.meta.env.VITE_BASEMAP === "none" ? blank : osmRaster;
}
