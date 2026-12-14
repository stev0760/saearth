"""The always-drawn far land: the scenic ring's bands and the floor under the core.

The core's ground is drawn by the tile models (to their draw distance) and their
stand-ins (to ``lod_distance`` times the game's draw-distance factor, measured from
each stand-in's own tile centre). The scenic ring is drawn always. Before spike 31 the
ring had a hole exactly the size of the core and an inner rim sunk only 6 m on 250 m
chords, so the sky showed through:

- wherever a stand-in was not drawn: beyond 1,500 m times the factor (the core is
  6 km wide, so from anywhere inside some of it is always that far), on the one tile
  that has no stand-in (``options.BAD_STANDIN_TILES``), and while a stand-in streams
  back in and fades up from transparent;
- wherever the core's edge between two ring samples lay more than 6 m below the
  ring's straight chord (a valley crossing the edge): the ring's rim then stands above
  the core's edge and the gap under it looks through to the culled back of the ring;
- likewise at the joint of the ring's inner and outer bands (1 km chords, 20 m sink).

The rule here (docs/spikes/31-night-ground-ring.md): **the always-drawn far mesh has no
hole, and every rim of a coarser surface lies on or below the finer surface it meets.**

- Under the core the inner band continues as a *floor* on a ``FLOOR_STEP_M`` grid. Each
  floor vertex lies at the lowest core ground within reach of every floor triangle that
  uses it (``lower_envelope``: the tiles' 12.5 m ground and the stand-ins' coarser,
  sunk ground both count), minus ``FLOOR_MARGIN_M``. A linear triangle never rises above
  its highest corner, so the floor is below every drawn top surface of the core at every
  point and only shows where those are not drawn.
- The floor's boundary vertices are the ring's inner rim, at ``FLOOR_STEP_M`` along the
  core's edge, so the rim is below the core edge everywhere (no 250 m chords). The ring
  cells next to the core are fans from that fine rim to the ring's own samples.
- The outer band's inner rim (``band_b``) takes, at each of its vertices, the lowest
  drawn height of the inner band's outer edge along both segments it starts, minus
  ``BAND_MARGIN_M``.

``FLOOR_MARGIN_M`` (3 m) is two depth steps of a 24-bit depth buffer at the farthest
distance where a stand-in and the floor are both drawn on foot: stand-in 1,500 m times
the factor 1.8 is 2,700 m; near clip 0.3 m (the on-foot cameras); one step there is
2,700^2 / (0.3 * 2^24) = 1.45 m. Cameras with a nearer clip (0.05 m in some vehicle
views, read in gta-reversed) have coarser steps and may flicker the floor through flat
stand-ins far away: an in-game check (spike 31).

Everything is plain arrays (metres, game frame, rows south to north); the mesh is
returned as ``FarMesh`` and turned into a model by the build. Measures of the rule
(``rim_rise``, ``floor_clearance``, ``coverage``) work on any such mesh, so the
offline check runs on the build's own output (``tools/spikes/seams.py``).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

F64 = NDArray[np.float64]
U8 = NDArray[np.uint8]

FLOOR_STEP_M = 50.0
"""Floor grid under the core and the ring's rim spacing along the core edge."""
FLOOR_MARGIN_M = 3.0
"""Floor below the lowest core ground near it (see the module docstring)."""
FLOOR_DEEP_MARGIN_M = 12.0
"""The floor's margin deep inside the core (see ``floor_margin``)."""
FLOOR_DEEPEN_M = (250.0, 750.0)
"""The margin grows from ``FLOOR_MARGIN_M`` to ``FLOOR_DEEP_MARGIN_M`` between these
distances inside the core edge."""
BAND_MARGIN_M = 1.0
"""The outer band's rim below the inner band's outer edge."""
LOD_PAD_M = 25.0
"""Reach added to the envelope window: one stand-in grid step (its triangles span the
floor's cell boundary by up to this)."""


def running_min(a: F64, radius: int, axis: int) -> F64:
    """Minimum over a window of ``2 * radius + 1`` samples along ``axis`` (clipped at
    the ends)."""
    out = a.copy()
    n = a.shape[axis]
    for k in range(1, radius + 1):
        if k >= n:
            break
        lo = [slice(None)] * a.ndim
        hi = [slice(None)] * a.ndim
        lo[axis] = slice(0, n - k)
        hi[axis] = slice(k, n)
        out[tuple(lo)] = np.minimum(out[tuple(lo)], a[tuple(hi)])
        out[tuple(hi)] = np.minimum(out[tuple(hi)], a[tuple(lo)])
    return out


def lower_envelope(
    heights: NDArray[np.floating],
    spacing: float,
    step: float = FLOOR_STEP_M,
    pad_m: float = LOD_PAD_M,
    sink: float = 0.0,
) -> F64:
    """Floor heights on a ``step`` grid over the same square as ``heights`` (a node
    grid at ``spacing``, ``step`` a multiple of it): each floor node is the lowest
    height within ``step + pad_m`` of it (a square window), minus ``sink``. A floor
    triangle's corners are each below every height within its own cell, so the whole
    triangle is (``floor_clearance`` measures it)."""
    h = np.asarray(heights, dtype=np.float64)
    k = round(step / spacing)
    if abs(k * spacing - step) > 1e-6 or (h.shape[0] - 1) % k:
        raise ValueError(f"step {step} must be a whole number of grid steps that tiles the grid")
    r = math.ceil((step + pad_m) / spacing - 1e-9)
    env = running_min(running_min(h, r, 0), r, 1)
    out: F64 = env[::k, ::k] - sink
    return out


def floor_margin(n: int, step: float, half: float) -> F64:
    """The floor's depth under the core's lowest ground, per floor node: 3 m within
    250 m of the edge (where the rim meets the ring and the corner tile without a
    stand-in is seen close by), 12 m from 750 m inside. Deep inside, the floor is only
    seen beyond the stand-ins' reach, but from high ground the stand-ins are drawn up to
    2.2 times further (the game's altitude stretch for long-range models, read in
    ``CRenderer::ConstructRenderList``), out to about 5.9 km, where a depth step at near
    clip 0.3 m is about 7 m: a 3 m floor could show through flat valley floors there."""
    t = -half + np.arange(n) * step
    inside = half - np.maximum(np.abs(t)[None, :], np.abs(t)[:, None])
    lo, hi = FLOOR_DEEPEN_M
    k = np.clip((inside - lo) / (hi - lo), 0.0, 1.0)
    out: F64 = FLOOR_MARGIN_M + (FLOOR_DEEP_MARGIN_M - FLOOR_MARGIN_M) * k
    return out


@dataclass(frozen=True)
class Grid:
    """A square node grid over [-half, half]^2 (row = y index, col = x index)."""

    z: F64
    spacing: float
    half: float
    rgb: U8
    """Ground colour per node (n, n, 3)."""
    cover: F64
    """Forest cover per node, 0 or 1."""

    @property
    def n(self) -> int:
        return int(self.z.shape[0])

    def index(self, v: float) -> int:
        k = (v + self.half) / self.spacing
        i = round(k)
        if abs(k - i) > 1e-6:
            raise ValueError(f"{v} is not on the grid")
        return int(i)


@dataclass(frozen=True)
class FarMesh:
    positions: F64
    triangles: NDArray[np.int64]
    colors: U8
    """RGBA per vertex."""
    uvs: F64
    canopy: NDArray[np.bool_]
    """Per triangle: drawn as forest canopy (its own vertices, crown material)."""

    @property
    def vertex_count(self) -> int:
        return int(self.positions.shape[0])

    @property
    def triangle_count(self) -> int:
        return int(self.triangles.shape[0])


ColourFn = Callable[[float, float, float, bool], tuple[int, int, int]]


class _Builder:
    """Vertices keyed by (x, y) on a 1 m lattice and a canopy flag; triangles wound
    counter-clockwise from above."""

    def __init__(
        self,
        z_of: Callable[[float, float], float],
        rgb_of: Callable[[float, float], tuple[int, int, int]],
        canopy_rgb_of: Callable[[float, float], tuple[int, int, int]],
        uv_tile: float,
    ) -> None:
        self.z_of = z_of
        self.rgb_of = rgb_of
        self.canopy_rgb_of = canopy_rgb_of
        self.uv_tile = uv_tile
        self.keys: dict[tuple[int, int, bool], int] = {}
        self.pos: list[tuple[float, float, float]] = []
        self.col: list[tuple[int, int, int]] = []
        self.tri: list[tuple[int, int, int]] = []
        self.flag: list[bool] = []

    def vertex(self, x: float, y: float, canopy: bool) -> int:
        key = (round(x), round(y), canopy)
        idx = self.keys.get(key)
        if idx is None:
            z = self.z_of(x, y)
            idx = len(self.pos)
            self.keys[key] = idx
            self.pos.append((x, y, z))
            self.col.append(self.canopy_rgb_of(x, y) if canopy else self.rgb_of(x, y))
        return idx

    def triangle(self, pts: list[tuple[float, float]], canopy: bool) -> None:
        (ax, ay), (bx, by), (cx, cy) = pts
        if (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) < 0:
            pts = [pts[0], pts[2], pts[1]]
        self.tri.append(tuple(self.vertex(x, y, canopy) for x, y in pts))  # type: ignore[arg-type]
        self.flag.append(canopy)

    def mesh(self, z_origin: float) -> FarMesh:
        pos = np.array(self.pos, dtype=np.float64).reshape(-1, 3)
        pos[:, 2] -= z_origin
        n = len(self.pos)
        colors = np.empty((n, 4), dtype=np.uint8)
        colors[:, :3] = np.array(self.col, dtype=np.int64).reshape(-1, 3).clip(0, 255)
        colors[:, 3] = 255
        uvs = pos[:, :2] / self.uv_tile
        return FarMesh(
            positions=pos,
            triangles=np.array(self.tri, dtype=np.int64).reshape(-1, 3),
            colors=colors,
            uvs=uvs,
            canopy=np.array(self.flag, dtype=bool),
        )


def _bilinear(g: Grid, field: F64, x: float, y: float) -> float:
    fx = min(max((x + g.half) / g.spacing, 0.0), g.n - 1.0)
    fy = min(max((y + g.half) / g.spacing, 0.0), g.n - 1.0)
    c0, r0 = min(int(fx), g.n - 2), min(int(fy), g.n - 2)
    tx, ty = fx - c0, fy - r0
    return float(
        field[r0, c0] * (1 - tx) * (1 - ty)
        + field[r0, c0 + 1] * tx * (1 - ty)
        + field[r0 + 1, c0] * (1 - tx) * ty
        + field[r0 + 1, c0 + 1] * tx * ty
    )


def _canopy_face(covers: list[float]) -> bool:
    return sum(covers) >= 2.0 - 1e-9


def band_a(
    ring: Grid,
    floor: Grid | None,
    core_half: float,
    reach: float,
    lift: F64,
    canopy_rgb: Callable[[float, float], tuple[int, int, int]],
    z_origin: float,
    *,
    uv_tile: float = 40.0,
    hole_sink: float = 6.0,
) -> FarMesh:
    """The inner band from the core edge (or, with ``floor``, from the map centre) to
    ``reach``, on the ring's grid; ``lift`` (per ring node, metres) raises the canopy
    over forest. Without a floor this is the old band (a hole the size of the core, the
    inner rim on the ring's chords sunk ``hole_sink``), kept for comparisons."""
    step = ring.spacing
    count = round(2 * reach / step)

    def inside(x: float, y: float) -> bool:
        return max(abs(x), abs(y)) <= core_half + 1e-6

    def ring_node(x: float, y: float) -> tuple[int, int]:
        return ring.index(y), ring.index(x)

    def z_of(x: float, y: float) -> float:
        if floor is not None and inside(x, y):
            return float(floor.z[floor.index(y), floor.index(x)])
        r, c = ring_node(x, y)
        z = float(ring.z[r, c]) + float(lift[r, c])
        if floor is None and inside(x, y):
            z = float(ring.z[r, c]) - hole_sink
        return z

    def rgb_of(x: float, y: float) -> tuple[int, int, int]:
        if floor is not None and inside(x, y):
            v = floor.rgb[floor.index(y), floor.index(x)]
        else:
            r, c = ring_node(x, y)
            v = ring.rgb[r, c]
        return (int(v[0]), int(v[1]), int(v[2]))

    def cover_of(x: float, y: float) -> float:
        if floor is not None and inside(x, y):
            return float(floor.cover[floor.index(y), floor.index(x)])
        r, c = ring_node(x, y)
        return float(ring.cover[r, c])

    b = _Builder(z_of, rgb_of, canopy_rgb, uv_tile)

    def quad(xs: list[tuple[float, float]]) -> None:
        a, bb, d, c = xs
        for tri in ((a, bb, d), (a, d, c)):
            b.triangle(list(tri), _canopy_face([cover_of(*p) for p in tri]))

    if floor is not None:
        fs = floor.spacing
        nf = round(2 * core_half / fs)
        for i in range(nf):
            for j in range(nf):
                x0, y0 = -core_half + j * fs, -core_half + i * fs
                quad([(x0, y0), (x0 + fs, y0), (x0 + fs, y0 + fs), (x0, y0 + fs)])
    for i in range(count):
        for j in range(count):
            x0, y0 = -reach + j * step, -reach + i * step
            x1, y1 = x0 + step, y0 + step
            if (
                x0 >= -core_half - 1e-6
                and x1 <= core_half + 1e-6
                and y0 >= -core_half - 1e-6
                and y1 <= core_half + 1e-6
            ):
                continue  # inside the core: the floor (or the old hole)
            corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            on_edge = [inside(x, y) for x, y in corners]
            if floor is None or sum(on_edge) < 2:
                quad(corners)
                continue
            # A cell whose inner side lies on the core edge: a fan from the floor's
            # fine rim on that side to the cell's two outer corners.
            k = on_edge.index(True)
            if not on_edge[(k + 1) % 4]:
                k = (k - 1) % 4
            p, q = corners[k], corners[(k + 1) % 4]
            o_q, o_p = corners[(k + 2) % 4], corners[(k + 3) % 4]
            m = round(step / floor.spacing)
            rim = [
                (p[0] + (q[0] - p[0]) * t / m, p[1] + (q[1] - p[1]) * t / m) for t in range(m + 1)
            ]
            half_m = m // 2
            for t in range(m):
                far = o_p if t < half_m else o_q
                tri = [rim[t], rim[t + 1], far]
                b.triangle(tri, _canopy_face([cover_of(*v) for v in tri]))
            tri = [rim[half_m], o_q, o_p]
            b.triangle(tri, _canopy_face([cover_of(*v) for v in tri]))
    return b.mesh(z_origin)


def band_b(
    ring: Grid,
    stride: int,
    hole: float,
    reach: float,
    lift: F64,
    canopy_rgb: Callable[[float, float], tuple[int, int, int]],
    z_origin: float,
    *,
    uv_tile: float = 40.0,
    rim_rule: bool = True,
    hole_sink: float = 20.0,
) -> FarMesh:
    """The outer band from ``hole`` to ``reach`` on every ``stride``-th ring sample. With
    ``rim_rule`` its inner rim vertices lie at the lowest drawn height of the inner
    band's outer edge (ring samples plus lift) along the two segments each vertex
    starts, minus ``BAND_MARGIN_M``; without it the old rule (sunk ``hole_sink``)."""
    step = ring.spacing * stride
    count = round(2 * reach / step)
    drawn = ring.z + lift

    def on_rim(x: float, y: float) -> bool:
        return abs(max(abs(x), abs(y)) - hole) < 1e-6

    def rim_z(x: float, y: float) -> float:
        best = math.inf
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for t in range(round(step / ring.spacing) + 1):
                px, py = x + dx * t * ring.spacing, y + dy * t * ring.spacing
                if on_rim(px, py) and max(abs(px), abs(py)) <= hole + 1e-6:
                    best = min(best, float(drawn[ring.index(py), ring.index(px)]))
        return best - BAND_MARGIN_M

    def z_of(x: float, y: float) -> float:
        r, c = ring.index(y), ring.index(x)
        if on_rim(x, y):
            return rim_z(x, y) if rim_rule else float(ring.z[r, c]) - hole_sink
        return float(drawn[r, c])

    def rgb_of(x: float, y: float) -> tuple[int, int, int]:
        v = ring.rgb[ring.index(y), ring.index(x)]
        return (int(v[0]), int(v[1]), int(v[2]))

    def cover_of(x: float, y: float) -> float:
        return float(ring.cover[ring.index(y), ring.index(x)])

    b = _Builder(z_of, rgb_of, canopy_rgb, uv_tile)
    for i in range(count):
        for j in range(count):
            x0, y0 = -reach + j * step, -reach + i * step
            x1, y1 = x0 + step, y0 + step
            if (
                x0 >= -hole - 1e-6
                and x1 <= hole + 1e-6
                and y0 >= -hole - 1e-6
                and y1 <= hole + 1e-6
            ):
                continue
            a, bb, d, c = (x0, y0), (x1, y0), (x1, y1), (x0, y1)
            for tri in ((a, bb, d), (a, d, c)):
                b.triangle(list(tri), _canopy_face([cover_of(*p) for p in tri]))
    return b.mesh(z_origin)


# ---------------------------------------------------------------------------------------
# Measures (the offline check of the rule)


def surface_z(
    positions: F64, triangles: NDArray[np.integer], xs: F64, ys: F64, *, take: str = "max"
) -> F64:
    """Height of the mesh at each (x, y): the highest (``take="max"``) or lowest
    triangle covering the point, NaN where none does. By the compiled module when it is
    installed (``generate._terrain_native``), the same numbers."""
    from saearth.generate import _terrain_native

    got = _terrain_native.mesh_surface_z(positions, triangles, xs, ys, take == "max")
    if got is not None:
        return got
    return _surface_z_py(positions, triangles, xs, ys, take=take)


def _surface_z_py(
    positions: F64, triangles: NDArray[np.integer], xs: F64, ys: F64, *, take: str = "max"
) -> F64:
    """``surface_z`` in numpy: the reference."""
    xs = np.asarray(xs, dtype=np.float64).ravel()
    ys = np.asarray(ys, dtype=np.float64).ravel()
    out = np.full(xs.size, np.nan)
    if xs.size == 0 or len(triangles) == 0:
        return out
    cell = 100.0
    gx = np.floor(xs / cell).astype(np.int64)
    gy = np.floor(ys / cell).astype(np.int64)
    order = np.lexsort((gx, gy))
    buckets: dict[tuple[int, int], NDArray[np.int64]] = {}
    keys = np.stack([gy[order], gx[order]], axis=1)
    if keys.size:
        change = np.flatnonzero(np.any(np.diff(keys, axis=0) != 0, axis=1)) + 1
        starts = np.concatenate([[0], change])
        ends = np.concatenate([change, [len(order)]])
        for s, e in zip(starts, ends, strict=True):
            buckets[(int(keys[s, 0]), int(keys[s, 1]))] = order[s:e]
    p = np.asarray(positions, dtype=np.float64)
    t = np.asarray(triangles, dtype=np.int64)
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    lo = np.minimum(np.minimum(a, b), c)
    hi = np.maximum(np.maximum(a, b), c)
    for k in range(len(t)):
        idx_parts = [
            buckets[(r, q)]
            for r in range(math.floor(lo[k, 1] / cell), math.floor(hi[k, 1] / cell) + 1)
            for q in range(math.floor(lo[k, 0] / cell), math.floor(hi[k, 0] / cell) + 1)
            if (r, q) in buckets
        ]
        if not idx_parts:
            continue
        idx = np.concatenate(idx_parts)
        px, py = xs[idx], ys[idx]
        x0, y0, z0 = a[k]
        x1, y1, z1 = b[k]
        x2, y2, z2 = c[k]
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            continue
        w0 = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / den
        w1 = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / den
        w2 = 1.0 - w0 - w1
        ok = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
        if not ok.any():
            continue
        z = w0[ok] * z0 + w1[ok] * z1 + w2[ok] * z2
        cur = out[idx[ok]]
        if take == "max":
            out[idx[ok]] = np.where(np.isnan(cur), z, np.maximum(cur, z))
        else:
            out[idx[ok]] = np.where(np.isnan(cur), z, np.minimum(cur, z))
    return out


def edge_points(half: float, spacing: float) -> tuple[F64, F64]:
    """Points along the four sides of the square [-half, half]^2, ``spacing`` apart."""
    t = np.arange(-half, half + 1e-6, spacing)
    xs = np.concatenate([t, t, np.full_like(t, -half), np.full_like(t, half)])
    ys = np.concatenate([np.full_like(t, -half), np.full_like(t, half), t, t])
    return xs, ys


def grid_height(
    heights: NDArray[np.floating], spacing: float, half: float, xs: F64, ys: F64
) -> F64:
    """Heights of a node grid over [-half, half]^2 at points, by the grid's own two
    triangles per cell (split along the cell's south-west to north-east diagonal, as
    the tile meshes are)."""
    h = np.asarray(heights, dtype=np.float64)
    n = h.shape[0]
    fx = np.clip((np.asarray(xs) + half) / spacing, 0, n - 1 - 1e-9)
    fy = np.clip((np.asarray(ys) + half) / spacing, 0, n - 1 - 1e-9)
    c0 = np.floor(fx).astype(np.int64)
    r0 = np.floor(fy).astype(np.int64)
    tx, ty = fx - c0, fy - r0
    a = h[r0, c0]
    b = h[r0, c0 + 1]
    c = h[r0 + 1, c0]
    d = h[r0 + 1, c0 + 1]
    lower = tx >= ty  # triangle (a, b, d)
    z_lo = a + tx * (b - a) + ty * (d - b)
    z_up = a + ty * (c - a) + tx * (d - c)
    out: F64 = np.where(lower, z_lo, z_up)
    return out


@dataclass(frozen=True)
class SeamReport:
    rim_rise_m: float
    """Highest point of the far mesh's rim above the core's edge, along all four sides
    (positive: a slot the sky shows through)."""
    rim_open_m: float
    """Length of core edge where the rim stands above it."""
    floor_clearance_m: float | None
    """Least depth of the far mesh under the core's ground anywhere inside (None: no
    floor; negative: the floor would show through)."""
    coverage: float
    """Share of the core's area under some far-mesh triangle (1.0: no hole in any load
    state; 0.0: the old hole)."""

    def lines(self) -> list[str]:
        clear = "no floor" if self.floor_clearance_m is None else f"{self.floor_clearance_m:.2f} m"
        return [
            f"rim above the core edge: at most {self.rim_rise_m:.2f} m, "
            f"{self.rim_open_m:.0f} m of edge open",
            f"floor under the core: least clearance {clear}, covers {self.coverage * 100:.1f} %",
        ]


def seam_report(
    mesh_positions: F64,
    mesh_triangles: NDArray[np.integer],
    core_heights: NDArray[np.floating],
    spacing: float,
    core_half: float,
    *,
    sample_m: float | None = None,
    inner_sample_m: float = 25.0,
) -> SeamReport:
    """The rule measured on a far mesh (game frame, absolute heights) against the core
    ground (``core_heights``, a node grid at ``spacing``): along the core edge every
    ``sample_m`` (default: the grid spacing), the far mesh's highest surface just outside
    minus the core's edge height; inside, on a ``inner_sample_m`` grid, the core ground
    minus the far mesh's highest surface under it."""
    step = sample_m or spacing
    ex, ey = edge_points(core_half, step)
    edge_z = grid_height(core_heights, spacing, core_half, ex, ey)
    # Just outside the edge (5 cm): the ring's surface at the rim.
    ox = np.where(np.abs(ex) >= core_half - 1e-6, ex + np.sign(ex) * 0.05, ex)
    oy = np.where(np.abs(ey) >= core_half - 1e-6, ey + np.sign(ey) * 0.05, ey)
    ox = np.clip(ox, -core_half - 0.05, core_half + 0.05)
    oy = np.clip(oy, -core_half - 0.05, core_half + 0.05)
    ring_z = surface_z(mesh_positions, mesh_triangles, ox, oy, take="max")
    rise = ring_z - edge_z
    finite = np.isfinite(rise)
    rim_rise = float(np.nanmax(rise)) if finite.any() else float("nan")
    rim_open = float(step * np.count_nonzero(finite & (rise > 0)))
    t = np.arange(-core_half + inner_sample_m / 2, core_half, inner_sample_m)
    gx, gy = np.meshgrid(t, t)
    gx, gy = gx.ravel(), gy.ravel()
    far = surface_z(mesh_positions, mesh_triangles, gx, gy, take="max")
    covered = np.isfinite(far)
    coverage = float(np.count_nonzero(covered) / covered.size)
    clearance = None
    if covered.any():
        # The core's lowest drawn ground near each point (its own triangles, sampled
        # densely enough: the grid's nodes around the point).
        core = grid_height(core_heights, spacing, core_half, gx, gy)
        gap = core[covered] - far[covered]
        # Core heights may be NaN where the source has none (a measure on built files:
        # a tile without a stand-in); those points are left out.
        clearance = float(np.nanmin(gap)) if np.isfinite(gap).any() else None
    return SeamReport(rim_rise, rim_open, clearance, coverage)
