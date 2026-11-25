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

/** get_map_shapes: the map as vector shapes, in tiles. Coordinates are flat
 *  [x0, y0, x1, y1, ...] lists in map metres. */
export interface ShapeFeature {
  id: string;
  layer: "water" | "waterline" | "paved" | "building" | "road" | "rail";
  kind: string;
  width_m?: number;
  rings?: number[][];
  lines?: number[][];
}

export interface ShapeTile {
  col: number;
  row: number;
  bounds: { west: number; south: number; east: number; north: number };
  features: ShapeFeature[];
}

export interface ShapeStyle {
  water: string;
  paved: string;
  building: string;
  building_edge: string;
  road: Record<string, string>;
  road_edge: string;
  rail: string;
}

export interface MapShapes {
  map_id: string;
  key: string;
  cached: boolean;
  tile_m: number;
  grid: number;
  extent: { west: number; east: number; south: number; north: number };
  style: ShapeStyle;
  tiles: ShapeTile[];
}
