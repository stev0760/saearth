// Basemap for the 2D view.
//
// Which provider the released app uses is an open question (docs/HANDOFF.md section
// 12, item 4). Until it is decided, development uses the public OpenStreetMap raster
// tiles, which are fine for light dev use but not for a shipped app. Override with:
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
      attribution: "&copy; OpenStreetMap contributors",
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
