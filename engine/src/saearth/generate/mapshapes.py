"""The map as vector shapes, cut into square tiles, for drawing the world map sharp when
zoomed in (the map picture of ``saearth.generate.radar`` gets soft past about 3 m per
pixel).

Input is the same ``MapLayers`` the picture is drawn from, with one stable feature id
per shape (``saearth.generate.poi_inputs.LayerIds``). Output is one list of features
per tile of ``TILE_M`` metres, tile (col, row) spanning x lo + col * TILE_M and
y lo + row * TILE_M (row 0 at the south edge). Each feature is

    {"id": .., "layer": "water" | "waterline" | "paved" | "building" | "road" | "rail",
     "kind": .., "width_m": .., "rings": [[x0, y0, x1, y1, ...], ...]}   areas
                                         "lines": [[x0, y0, ...], ...]   lines

with coordinates in map metres (x east, y north, from the centre), rounded to 1 cm,
as flat lists. Areas (water, paved) are clipped to the tile exactly; draw them
even-odd. Lines (roads, railways, waterways) are clipped to the tile grown by
``LINE_MARGIN_M`` so strokes join across tile edges; a client drawing several tiles
draws each layer for all tiles before the next layer. Buildings are not cut: each is
in the tile that holds its outline's first point, so an outline stays one closed shape.
A feature cut by a tile edge keeps its id in every tile it reaches.

Pure geometry; deterministic; no game files.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate.radar import MapLayers

F64 = NDArray[np.float64]
Rect = tuple[float, float, float, float]
"""(west, south, east, north)."""

TILE_M = 500.0
LINE_MARGIN_M = 20.0
"""Lines reach this far past their tile so wide roads join without a seam."""
DECIMALS = 2


def tile_grid(extent: tuple[float, float], tile_m: float = TILE_M) -> int:
    """Tiles per side over the square extent."""
    lo, hi = extent
    return max(1, int(np.ceil((hi - lo) / tile_m - 1e-9)))


def tile_rect(col: int, row: int, extent: tuple[float, float], tile_m: float = TILE_M) -> Rect:
    lo, hi = extent
    w = lo + col * tile_m
    s = lo + row * tile_m
    return (w, s, min(w + tile_m, hi), min(s + tile_m, hi))


def tiles_for(
    rect: Rect, extent: tuple[float, float], tile_m: float = TILE_M
) -> list[tuple[int, int]]:
    """Tiles (col, row) that overlap ``rect``, row-major from the south-west."""
    lo, _ = extent
    n = tile_grid(extent, tile_m)
    w, s, e, nn = rect
    c0 = max(int(np.floor((w - lo) / tile_m)), 0)
    c1 = min(int(np.ceil((e - lo) / tile_m)) - 1, n - 1)
    r0 = max(int(np.floor((s - lo) / tile_m)), 0)
    r1 = min(int(np.ceil((nn - lo) / tile_m)) - 1, n - 1)
    return [(c, r) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]


def _flat(points: F64) -> list[float]:
    return [round(float(v), DECIMALS) + 0.0 for v in np.asarray(points)[:, :2].ravel()]


def clip_ring(ring: F64, rect: Rect) -> F64 | None:
    """Sutherland-Hodgman: the part of a ring inside an axis-aligned rectangle (for
    even-odd fills of concave rings the result may run along the rectangle's edge,
    which fills correctly). None when less than a triangle is left."""
    pts = np.asarray(ring, dtype=np.float64)[:, :2]
    if len(pts) > 1 and np.array_equal(pts[0], pts[-1]):
        pts = pts[:-1]
    w, s, e, n = rect
    for axis, bound, keep_low in ((0, w, False), (0, e, True), (1, s, False), (1, n, True)):
        if len(pts) == 0:
            return None
        out: list[F64] = []
        prev = pts[-1]
        prev_in = prev[axis] <= bound if keep_low else prev[axis] >= bound
        for cur in pts:
            cur_in = cur[axis] <= bound if keep_low else cur[axis] >= bound
            if cur_in != prev_in:
                t = (bound - prev[axis]) / (cur[axis] - prev[axis])
                out.append(prev + t * (cur - prev))
            if cur_in:
                out.append(cur)
            prev, prev_in = cur, cur_in
        pts = np.asarray(out, dtype=np.float64).reshape(-1, 2)
    return pts if len(pts) >= 3 else None


def clip_polyline(points: F64, rect: Rect) -> list[F64]:
    """The pieces of a polyline inside an axis-aligned rectangle (Liang-Barsky per
    segment, joined where they touch)."""
    pts = np.asarray(points, dtype=np.float64)[:, :2]
    w, s, e, n = rect
    pieces: list[list[F64]] = []
    current: list[F64] = []
    for a, b in itertools.pairwise(pts):
        d = b - a
        t0, t1 = 0.0, 1.0
        inside = True
        for p, q in ((-d[0], a[0] - w), (d[0], e - a[0]), (-d[1], a[1] - s), (d[1], n - a[1])):
            if p == 0:
                if q < 0:
                    inside = False
                    break
                continue
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                inside = False
                break
        if not inside:
            if len(current) >= 2:
                pieces.append(current)
            current = []
            continue
        start, end = a + t0 * d, a + t1 * d
        if current and np.allclose(current[-1], start):
            current.append(end)
        else:
            if len(current) >= 2:
                pieces.append(current)
            current = [start, end]
        if t1 < 1.0:
            pieces.append(current)
            current = []
    if len(current) >= 2:
        pieces.append(current)
    return [np.asarray(p, dtype=np.float64) for p in pieces]


def _bbox(rings: Iterable[Any]) -> Rect:
    pts = np.concatenate([np.asarray(r, dtype=np.float64)[:, :2] for r in rings])
    return (
        float(pts[:, 0].min()),
        float(pts[:, 1].min()),
        float(pts[:, 0].max()),
        float(pts[:, 1].max()),
    )


def _grow(rect: Rect, by: float) -> Rect:
    return (rect[0] - by, rect[1] - by, rect[2] + by, rect[3] + by)


def tile_shapes(
    layers: MapLayers,
    ids: Any,
    tile_m: float = TILE_M,
) -> dict[tuple[int, int], list[dict[str, Any]]]:
    """Every tile's features (see the module docstring). ``ids`` holds one id per
    entry of each layer list (``poi_inputs.LayerIds``); every tile of the grid is in
    the result, empty ones too."""
    extent = layers.extent
    n = tile_grid(extent, tile_m)
    out: dict[tuple[int, int], list[dict[str, Any]]] = {
        (c, r): [] for r in range(n) for c in range(n)
    }

    def areas(layer: str, kind: str, items: Sequence[Sequence[F64]], names: Sequence[str]) -> None:
        for fid, rings in zip(names, items, strict=True):
            rings = [np.asarray(r, dtype=np.float64) for r in rings if len(r) >= 3]
            if not rings:
                continue
            for c, r in tiles_for(_bbox(rings), extent, tile_m):
                rect = tile_rect(c, r, extent, tile_m)
                cut = [x for x in (clip_ring(ring, rect) for ring in rings) if x is not None]
                if cut:
                    out[(c, r)].append(
                        {"id": fid, "layer": layer, "kind": kind, "rings": [_flat(x) for x in cut]}
                    )

    def lines(
        layer: str, items: Sequence[tuple[F64, str, float | None]], names: Sequence[str]
    ) -> None:
        for fid, (pts, kind, width) in zip(names, items, strict=True):
            pts = np.asarray(pts, dtype=np.float64)[:, :2]
            if len(pts) < 2:
                continue
            reach = LINE_MARGIN_M + (width or 0.0) / 2
            for c, r in tiles_for(_grow(_bbox([pts]), reach), extent, tile_m):
                rect = _grow(tile_rect(c, r, extent, tile_m), reach)
                cut = clip_polyline(pts, rect)
                if cut:
                    feature: dict[str, Any] = {
                        "id": fid,
                        "layer": layer,
                        "kind": kind,
                        "lines": [_flat(x) for x in cut],
                    }
                    if width is not None:
                        feature["width_m"] = round(float(width), 2)
                    out[(c, r)].append(feature)

    areas("water", "water", layers.water_rings, ids.water_rings)
    lines(
        "waterline",
        [(p, "water", float(wd)) for p, wd in layers.water_lines],
        ids.water_lines,
    )
    areas("paved", "paved", layers.paved_rings, ids.paved_rings)
    lines(
        "rail",
        [(r.points, "main" if r.main else "siding", None) for r in layers.rails],
        ids.rails,
    )
    lines("road", [(r.points, r.group, float(r.width_m)) for r in layers.roads], ids.roads)
    lo = extent[0]
    for fid, rings in zip(ids.building_rings, layers.building_rings, strict=True):
        if not rings or len(rings[0]) < 3:
            continue
        x0, y0 = (float(v) for v in np.asarray(rings[0])[0, :2])
        c = min(max(int((x0 - lo) // tile_m), 0), n - 1)
        r = min(max(int((y0 - lo) // tile_m), 0), n - 1)
        out[(c, r)].append(
            {
                "id": fid,
                "layer": "building",
                "kind": "building",
                "rings": [_flat(np.asarray(ring, dtype=np.float64)) for ring in rings],
            }
        )
    for feats in out.values():
        feats.sort(key=lambda f: (_LAYER_ORDER[f["layer"]], f["id"]))
    return out


_LAYER_ORDER = {"water": 0, "waterline": 1, "paved": 2, "rail": 3, "road": 4, "building": 5}
"""Drawing order, bottom first."""
