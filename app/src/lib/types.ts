// Shapes returned by engine functions (engine/src/saearth/api).

import type { FeatureCollection } from "geojson";

export interface Recipe {
  name: string;
  center: [lat: number, lon: number];
  core_km: number;
  ring_km: number;
  settings: Record<string, unknown>;
  generator_version: number | null;
  snapshot_id: string | null;
}

export interface MapSummary {
  map_id: string;
  recipe: Recipe;
}

export interface Ping {
  pong: true;
  version: string;
  generator_version: number;
  library: string;
}

export interface Area {
  lat: number;
  lon: number;
  core_km: number;
  ring_km: number;
}

export type AreaOverlay = FeatureCollection;
