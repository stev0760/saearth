// Drawing the world map on a canvas: the engine's map picture (raster) when zoomed
// out, and the engine's vector shapes (get_map_shapes) when zoomed in, cross-faded by
// zoom. Shapes are turned into one Path2D per tile and style once, in map metres, so
// a frame is a handful of fills and strokes per tile whatever the number of buildings.

import type { ShapeFeature, ShapeStyle, ShapeTile } from "$lib/types";

/** Screen = translate + picture pixel * scale (the view of WorldMap). */
export interface View {
  tx: number;
  ty: number;
  scale: number;
  width: number;
  height: number;
  dpr: number;
}

export interface Frame {
  west: number;
  north: number;
  metresPerPx: number;
  pictureSize: number;
}

const ROAD_ORDER = ["track", "service", "minor", "main", "motorway", "runway"];

interface PreparedTile {
  key: string;
  water: Path2D;
  paved: Path2D;
  buildings: Path2D;
  waterLines: Map<number, Path2D>;
  railMain: Path2D;
  railSiding: Path2D;
  /** Road paths by "group|width", drawn in ROAD_ORDER. */
  roads: Map<string, Path2D>;
  features: number;
}

function addRings(path: Path2D, rings: number[][]) {
  for (const ring of rings) {
    if (ring.length < 6) continue;
    path.moveTo(ring[0], ring[1]);
    for (let i = 2; i < ring.length; i += 2) path.lineTo(ring[i], ring[i + 1]);
    path.closePath();
  }
}

function addLines(path: Path2D, lines: number[][]) {
  for (const line of lines) {
    if (line.length < 4) continue;
    path.moveTo(line[0], line[1]);
    for (let i = 2; i < line.length; i += 2) path.lineTo(line[i], line[i + 1]);
  }
}

function pathFor<K>(map: Map<K, Path2D>, key: K): Path2D {
  let path = map.get(key);
  if (!path) {
    path = new Path2D();
    map.set(key, path);
  }
  return path;
}

export function prepareTile(tile: ShapeTile): PreparedTile {
  const t: PreparedTile = {
    key: `${tile.col}_${tile.row}`,
    water: new Path2D(),
    paved: new Path2D(),
    buildings: new Path2D(),
    waterLines: new Map(),
    railMain: new Path2D(),
    railSiding: new Path2D(),
    roads: new Map(),
    features: tile.features.length,
  };
  for (const f of tile.features as ShapeFeature[]) {
    switch (f.layer) {
      case "water":
        addRings(t.water, f.rings ?? []);
        break;
      case "paved":
        addRings(t.paved, f.rings ?? []);
        break;
      case "building":
        addRings(t.buildings, f.rings ?? []);
        break;
      case "waterline":
        addLines(pathFor(t.waterLines, Math.round((f.width_m ?? 3) * 2) / 2), f.lines ?? []);
        break;
      case "rail":
        addLines(f.kind === "main" ? t.railMain : t.railSiding, f.lines ?? []);
        break;
      case "road": {
        const width = Math.round((f.width_m ?? 6) * 2) / 2;
        addLines(pathFor(t.roads, `${f.kind}|${width}`), f.lines ?? []);
        break;
      }
    }
  }
  return t;
}

function roadKeys(tiles: PreparedTile[]): string[] {
  const keys = new Set<string>();
  for (const t of tiles) for (const k of t.roads.keys()) keys.add(k);
  const rank = (k: string) => {
    const i = ROAD_ORDER.indexOf(k.split("|")[0]);
    return i < 0 ? 2 : i;
  };
  return [...keys].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

/** How far the shapes are faded in at this zoom (0: picture only, 1: shapes only).
 *  The picture is sharp up to about one picture pixel per screen pixel. */
export function shapeMix(scale: number): number {
  const from = 1.1;
  const to = 1.9;
  return Math.min(Math.max((scale - from) / (to - from), 0), 1);
}

export function drawMap(
  ctx: CanvasRenderingContext2D,
  view: View,
  frame: Frame,
  full: HTMLImageElement | null,
  ground: HTMLImageElement | null,
  tiles: PreparedTile[],
  style: ShapeStyle | null,
): void {
  const { dpr, tx, ty, scale } = view;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = 1;
  ctx.fillStyle = "#11151a";
  ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);
  const mix = style ? shapeMix(scale) : 0;

  ctx.setTransform(dpr * scale, 0, 0, dpr * scale, dpr * tx, dpr * ty);
  ctx.imageSmoothingEnabled = scale < 1;
  if (full && mix < 1) ctx.drawImage(full, 0, 0);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  if (ground && mix > 0) {
    ctx.globalAlpha = mix;
    ctx.drawImage(ground, 0, 0);
  }
  if (!style || mix <= 0 || tiles.length === 0) {
    ctx.globalAlpha = 1;
    return;
  }

  // Map metres: x east, y north.
  const k = scale / frame.metresPerPx;
  ctx.setTransform(
    dpr * k,
    0,
    0,
    -dpr * k,
    dpr * (tx - frame.west * k),
    dpr * (ty + frame.north * k),
  );
  const px = 1 / k; // one screen pixel in metres
  ctx.globalAlpha = mix;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";

  ctx.fillStyle = style.water;
  for (const t of tiles) ctx.fill(t.water, "evenodd");
  ctx.strokeStyle = style.water;
  for (const t of tiles) {
    for (const [width, path] of t.waterLines) {
      ctx.lineWidth = Math.max(width, 2 * px);
      ctx.stroke(path);
    }
  }
  ctx.fillStyle = style.paved;
  for (const t of tiles) ctx.fill(t.paved, "evenodd");

  ctx.strokeStyle = style.rail;
  ctx.lineWidth = Math.max(1.6, 2 * px);
  for (const t of tiles) ctx.stroke(t.railMain);
  ctx.lineWidth = Math.max(1.0, 1.2 * px);
  for (const t of tiles) ctx.stroke(t.railSiding);

  const keys = roadKeys(tiles);
  const edge = Math.max(0.6, 1.2 * px);
  ctx.strokeStyle = style.road_edge;
  for (const key of keys) {
    const width = Math.max(Number(key.split("|")[1]), 3 * px);
    ctx.lineWidth = width + 2 * edge;
    for (const t of tiles) {
      const path = t.roads.get(key);
      if (path) ctx.stroke(path);
    }
  }
  for (const key of keys) {
    const [group, w] = key.split("|");
    ctx.strokeStyle = style.road[group] ?? style.road.minor;
    ctx.lineWidth = Math.max(Number(w), 3 * px);
    for (const t of tiles) {
      const path = t.roads.get(key);
      if (path) ctx.stroke(path);
    }
  }

  ctx.fillStyle = style.building;
  ctx.strokeStyle = style.building_edge;
  ctx.lineWidth = Math.max(0.15, 1.3 * px);
  for (const t of tiles) {
    ctx.fill(t.buildings, "evenodd");
    ctx.stroke(t.buildings);
  }
  ctx.globalAlpha = 1;
}

/** Tiles (col, row) that the view shows, plus a margin of one tile. */
export function visibleTiles(
  view: View,
  frame: Frame,
  tileM: number,
  grid: number,
): Array<[number, number]> {
  const k = view.scale / frame.metresPerPx;
  const west = frame.west + (0 - view.tx) / k;
  const east = frame.west + (view.width - view.tx) / k;
  const north = frame.north - (0 - view.ty) / k;
  const south = frame.north - (view.height - view.ty) / k;
  const lo = frame.west;
  const clamp = (v: number) => Math.min(Math.max(v, 0), grid - 1);
  const c0 = clamp(Math.floor((west - lo) / tileM) - 1);
  const c1 = clamp(Math.floor((east - lo) / tileM) + 1);
  const r0 = clamp(Math.floor((south - lo) / tileM) - 1);
  const r1 = clamp(Math.floor((north - lo) / tileM) + 1);
  const out: Array<[number, number]> = [];
  for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) out.push([c, r]);
  return out;
}

export type { PreparedTile };
