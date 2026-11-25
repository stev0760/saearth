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

/** get_world_map: the map picture and where it sits in map metres. */
export interface WorldExtent {
  west: number;
  east: number;
  south: number;
  north: number;
  frame: string;
  orientation: string;
  metres_per_px: number;
}

export interface WorldMapPicture {
  map_id: string;
  path: string;
  format: string;
  size: number;
  sizes: number[];
  key: string;
  cached: boolean;
  extent: WorldExtent;
  notes: string[];
  data_base64?: string;
}

/** One marker from list_map_markers. Text in it comes from map data: show it, never
 *  interpret it. */
export interface MapMarker {
  id: string;
  layer: string;
  kind: string;
  x: number;
  y: number;
  heading_deg: number | null;
  label: string;
  state: string;
  movable: boolean;
  data: Record<string, unknown>;
}

export interface MarkerLayer {
  id: string;
  label: string;
  available: boolean;
  default_visible: boolean;
  note: string;
  count: number;
  markers: MapMarker[];
}

export interface MapMarkers {
  map_id: string;
  extent: { west: number; east: number; south: number; north: number };
  layers: MarkerLayer[];
}
