"""Forest cover and canopy for the far land (the scenic ring and the floor under the
core), from the same forest the near stands are planted from.

There is no land-cover data outside the core: the map data is fetched for the core
only. So the ring's cover is *inferred* from the core's own mapped cover
(``fit_cover``): the share of forest among core ring samples by slope and by height
relative to the surroundings (valley floor, slope, ridge), then applied to every ring
sample (``predict_cover``) and turned into coherent woods and clearings by a smooth
seeded noise (``patch_cover``). A core without mapped woods gives a treeless ring; a
desert core gives a desert ring. Where the core's own sample count in a class is too
small the class falls back to its slope band, then to the core's overall share.

The canopy itself is drawn three ways, all in the stand crowns' own colour and light
(``saearth.generate.stands.crown_look``, docs/spikes/28):

- the ring's forest faces on a speckled canopy texture whose mean is the crown
  texture's colour (``canopy_speckle``), lifted ``LIFT_SHARE`` of the trees' height;
- near the core, the *belt*: lumpy crowns (``saearth.generate.canopy``) at the forest
  stand-ins' own density next to the edge and at a quarter of it further out
  (``belt_points``), so the trees do not stop at the core's edge;
- further out, crowns on ridge tops only (``ridge_points``), where the canopy makes
  the skyline.

Every choice is a hash of a key and integer coordinates (rule 8).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate.canopy import CanopyPoints, hash01

F64 = NDArray[np.float64]
U8 = NDArray[np.uint8]

SLOPE_BINS = (0.0, 3.0, 6.0, 10.0, 15.0, 20.0, 30.0)
"""Lower edges of the slope classes, degrees."""
TPI_BINS = (-math.inf, -30.0, -10.0, 10.0, 30.0)
"""Lower edges of the relative-height classes, metres above the mean within
``TPI_RADIUS_M`` (valley floor, lower slope, mid, upper slope, ridge)."""
TPI_RADIUS_M = 1000.0
MIN_SAMPLES = 12
"""A class with fewer core samples falls back to its slope band, then to the whole
core's share."""
PATCH_CELL_M = 750.0
"""Size of the noise that turns the cover share into woods and clearings."""
LIFT_SHARE = 0.55
"""Canopy surface above the ground, as a share of the trees' mean height: the crowns'
waist (``canopy.LUMPY_RINGS``)."""
SPECKLE_PX = 256
SPECKLE_TILE_M = 160.0
"""The speckled canopy texture repeats every this many metres (0.625 m a pixel, as the
first 64 px, 40 m texture; four times the repeat, so the pattern is not seen to repeat
over a hillside, docs/spikes/39)."""
SPECKLE_CROWNS = 416
"""Crowns drawn in one repeat of the texture (about one per 60 m2, the stand
spacing's crowns seen from above)."""
SPECKLE_GAP = 0.42
"""Brightness of the gaps between crowns."""


def slope_deg(z: F64, spacing: float) -> F64:
    dz_dy, dz_dx = np.gradient(np.asarray(z, dtype=np.float64), spacing)
    out: F64 = np.degrees(np.arctan(np.hypot(dz_dx, dz_dy)))
    return out


def relative_height(z: F64, spacing: float, radius_m: float = TPI_RADIUS_M) -> F64:
    """Height above the mean of a square window of about ``radius_m`` (edges clipped)."""
    z = np.asarray(z, dtype=np.float64)
    r = max(1, round(radius_m / spacing))
    pad = np.pad(z, r, mode="edge")
    c = np.cumsum(np.cumsum(pad, axis=0), axis=1)
    c = np.pad(c, ((1, 0), (1, 0)))
    n = z.shape[0]
    m = z.shape[1]
    k = 2 * r + 1
    total = c[k : k + n, k : k + m] - c[0:n, k : k + m] - c[k : k + n, 0:m] + c[0:n, 0:m]
    out: F64 = z - total / (k * k)
    return out


def _classes(slope: F64, tpi: F64) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    s = np.searchsorted(np.asarray(SLOPE_BINS), slope, side="right") - 1
    t = np.searchsorted(np.asarray(TPI_BINS), tpi, side="right") - 1
    return np.clip(s, 0, len(SLOPE_BINS) - 1), np.clip(t, 0, len(TPI_BINS) - 1)


@dataclass(frozen=True)
class CoverTable:
    share: F64
    """Forest share per (slope class, relative-height class)."""
    samples: NDArray[np.int64]
    overall: float

    def lines(self) -> list[str]:
        rows = []
        for i, lo in enumerate(SLOPE_BINS):
            cells = " ".join(
                f"{self.share[i, j]:.2f}({self.samples[i, j]})" for j in range(len(TPI_BINS))
            )
            rows.append(f"slope >= {lo:g}: {cells}")
        return [f"core forest share {self.overall:.2f}", *rows]


def fit_cover(slope: F64, tpi: F64, forest: F64, mask: NDArray[np.bool_]) -> CoverTable:
    """The forest share of the samples under ``mask`` (the core) by class.
    ``forest`` is each sample's forest weight, 0..1."""
    s, t = _classes(slope[mask], tpi[mask])
    f = np.asarray(forest, dtype=np.float64)[mask]
    ns, nt = len(SLOPE_BINS), len(TPI_BINS)
    total = np.zeros((ns, nt))
    count = np.zeros((ns, nt), dtype=np.int64)
    np.add.at(total, (s, t), f)
    np.add.at(count, (s, t), 1)
    overall = float(f.mean()) if f.size else 0.0
    band_total = total.sum(axis=1)
    band_count = count.sum(axis=1)
    band = np.where(band_count >= MIN_SAMPLES, band_total / np.maximum(band_count, 1), overall)
    share = np.where(count >= MIN_SAMPLES, total / np.maximum(count, 1), band[:, None])
    return CoverTable(share=share, samples=count, overall=overall)


def predict_cover(table: CoverTable, slope: F64, tpi: F64) -> F64:
    s, t = _classes(slope, tpi)
    out: F64 = table.share[s, t]
    return out


def smooth_noise(x: F64, y: F64, cell: float, key: str) -> F64:
    """Value noise in [0, 1): a hash per lattice node, smoothly interpolated."""
    fx, fy = np.asarray(x) / cell, np.asarray(y) / cell
    i0, j0 = np.floor(fy).astype(np.int64), np.floor(fx).astype(np.int64)
    ty, tx = fy - i0, fx - j0
    ty = ty * ty * (3 - 2 * ty)
    tx = tx * tx * (3 - 2 * tx)

    def h(i: NDArray[np.int64], j: NDArray[np.int64]) -> F64:
        return hash01(key, i, j)

    out: F64 = (
        h(i0, j0) * (1 - tx) * (1 - ty)
        + h(i0, j0 + 1) * tx * (1 - ty)
        + h(i0 + 1, j0) * (1 - tx) * ty
        + h(i0 + 1, j0 + 1) * tx * ty
    )
    return out


def patch_cover(share: F64, x: F64, y: F64, key: str = "ring-cover") -> F64:
    """1 where a sample is wooded, 0 where not: the share against two octaves of
    smooth noise, rescaled so the wooded fraction follows the share."""
    n = 0.65 * smooth_noise(x, y, PATCH_CELL_M, key) + 0.35 * smooth_noise(
        x, y, PATCH_CELL_M / 3.0, key + "/2"
    )
    # The sum of two uniform-ish noises is peaked; map it through its own rank so a
    # share of 0.6 woods about 60 % of the samples.
    flat = n.ravel()
    rank = np.empty(flat.size)
    order = np.argsort(flat, kind="stable")
    rank[order] = (np.arange(flat.size) + 0.5) / max(flat.size, 1)
    out: F64 = (rank.reshape(n.shape) < share).astype(np.float64)
    return out


def canopy_speckle(colour: tuple[float, float, float], px: int = SPECKLE_PX) -> U8:
    """The far canopy texture (px x px RGBA, wrapping): ``SPECKLE_CROWNS`` round crowns
    on a jittered grid (so neither clumped nor in rows), of varied size and tone, lit
    from the south-west as the game's sun is baked (``terrain.SUN``), on dark gaps; a
    smooth tone drift across the tile hides the repeat further; scaled so its mean
    colour is ``colour`` (the stand crowns' texture), so at the distance where its mips
    average out it is the crowns' colour."""
    side = max(1, round(math.sqrt(SPECKLE_CROWNS)))
    cell = px / side
    mi, mj = np.meshgrid(np.arange(side), np.arange(side), indexing="ij")
    gi, gj = mi.ravel(), mj.ravel()
    cx = (gj + 0.1 + 0.8 * hash01("speckle/x", gi, gj)) * cell
    cy = (gi + 0.1 + 0.8 * hash01("speckle/y", gi, gj)) * cell
    rad = (0.55 + 0.35 * hash01("speckle/r", gi, gj)) * cell
    tone = 0.85 + 0.3 * hash01("speckle/t", gi, gj)
    img = np.full((px, px), SPECKLE_GAP)
    reach = math.ceil(rad.max()) + 1
    offs = np.arange(-reach, reach + 1)
    for k in range(cx.size):
        xs = (np.floor(cx[k]).astype(int) + offs) % px
        ys = (np.floor(cy[k]).astype(int) + offs) % px
        dx = (np.floor(cx[k]) + offs + 0.5 - cx[k])[None, :]
        dy = (np.floor(cy[k]) + offs + 0.5 - cy[k])[:, None]
        d = np.hypot(dx, dy) / rad[k]
        # Brighter towards the sun's side (north-west in the texture's v-down rows).
        lit = 1.0 + 0.35 * np.clip((-dx + dy) / (rad[k] * 1.4142), -1, 1)
        val = np.where(d < 1.0, tone[k] * lit * (1.0 - 0.45 * d * d), 0.0)
        block = img[np.ix_(ys, xs)]
        img[np.ix_(ys, xs)] = np.maximum(block, val)
    # A smooth drift of +-8 % over the tile (one period, so the texture still wraps).
    yy, xx = np.mgrid[0:px, 0:px].astype(np.float64) / px * 2 * np.pi
    a, b = 2 * np.pi * hash01("speckle/drift", 0), 2 * np.pi * hash01("speckle/drift", 1)
    img = img * (1.0 + 0.05 * np.sin(xx + a) * np.cos(yy + b) + 0.03 * np.sin(2 * yy - xx + b))
    rgb = img[..., None] * np.asarray(colour, dtype=np.float64)[None, None, :]
    rgb *= np.asarray(colour) / np.maximum(rgb.reshape(-1, 3).mean(axis=0), 1e-6)
    out = np.empty((px, px, 4), dtype=np.uint8)
    out[..., :3] = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
    out[..., 3] = 255
    return out


def _jittered(
    x0: float, y0: float, x1: float, y1: float, cell: float, key: str
) -> tuple[F64, F64, NDArray[np.int64], NDArray[np.int64]]:
    """One point per cell of a global ``cell`` grid within the box, jittered in it."""
    i = np.arange(math.floor(y0 / cell), math.ceil(y1 / cell))
    j = np.arange(math.floor(x0 / cell), math.ceil(x1 / cell))
    gi, gj = np.meshgrid(i, j, indexing="ij")
    ii, jj = gi.ravel(), gj.ravel()
    x = (jj + 0.15 + 0.7 * hash01(key + "/x", ii, jj)) * cell
    y = (ii + 0.15 + 0.7 * hash01(key + "/y", ii, jj)) * cell
    keep = (x >= x0) & (x < x1) & (y >= y0) & (y < y1)
    return x[keep], y[keep], ii[keep], jj[keep]


@dataclass(frozen=True)
class CrownSize:
    radius_m: float
    height_m: float
    spacing_m: float
    """Mean distance between the forest stand-in's crowns (one per ``CROWN_EVERY`` stand
    trees)."""


def belt_points(
    cover_at: Callable[[F64, F64], F64],
    core_half: float,
    belt_m: float,
    near_m: float,
    size: CrownSize,
    key: str = "belt",
    *,
    tone_spread: float = 0.25,
    clump_radius: float = 1.6,
) -> CanopyPoints:
    """Crowns in the band ``core_half`` .. ``core_half + belt_m`` (Chebyshev distance
    from the centre): within ``near_m`` of the core edge at the stand-ins' own spacing
    and size, beyond it at twice the spacing and ``clump_radius`` times the radius
    (clumps). A crown stands where ``cover_at(x, y)`` (0..1) exceeds a hash; its tone
    is 1 +- ``tone_spread``."""
    parts = []
    outer = core_half + belt_m
    for zone, (cell, rscale, d0, d1) in enumerate(
        (
            (size.spacing_m, 1.0, 0.0, near_m),
            (2.0 * size.spacing_m, clump_radius, near_m, belt_m),
        )
    ):
        if d1 <= d0:
            continue
        x, y, ii, jj = _jittered(-outer, -outer, outer, outer, cell, f"{key}/{zone}")
        d = np.maximum(np.abs(x), np.abs(y)) - core_half
        keep = (d > d0) & (d <= d1)
        x, y, ii, jj = x[keep], y[keep], ii[keep], jj[keep]
        c = np.asarray(cover_at(x, y), dtype=np.float64)
        keep = hash01(f"{key}/{zone}/k", ii, jj) < c
        x, y, ii, jj = x[keep], y[keep], ii[keep], jj[keep]
        radius = size.radius_m * rscale * (0.85 + 0.3 * hash01(f"{key}/{zone}/r", ii, jj))
        height = size.height_m * (0.85 + 0.3 * hash01(f"{key}/{zone}/h", ii, jj))
        tone = 1.0 + tone_spread * (2 * hash01(f"{key}/{zone}/t", ii, jj) - 1)
        angle = 2 * np.pi * hash01(f"{key}/{zone}/a", ii, jj)
        parts.append(CanopyPoints(x, y, radius, height, tone, angle))
    return CanopyPoints.join(parts)


def ridge_nodes(z: F64, cover: F64, rise_m: float) -> NDArray[np.bool_]:
    """Wooded ring samples at least ``rise_m`` above the mean of their eight
    neighbours: the tops the skyline runs along."""
    z = np.asarray(z, dtype=np.float64)
    pad = np.pad(z, 1, mode="edge")
    n, m = z.shape
    total = np.zeros_like(z)
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            total += pad[1 + dr : 1 + dr + n, 1 + dc : 1 + dc + m]
    out: NDArray[np.bool_] = (z - total / 8.0 >= rise_m) & (np.asarray(cover) > 0.5)
    return out


def ridge_points(
    xs: F64, ys: F64, per_node: int, spread_m: float, size: CrownSize, key: str = "ridge"
) -> CanopyPoints:
    """``per_node`` clump crowns (twice the stand-in crown radius) scattered within
    ``spread_m`` of each ridge sample."""
    xs = np.asarray(xs, dtype=np.float64)
    ys = np.asarray(ys, dtype=np.float64)
    if xs.size == 0:
        return CanopyPoints.join([])
    node = np.repeat(np.arange(xs.size), per_node)
    sub = np.tile(np.arange(per_node), xs.size)
    ix = np.round(xs[node]).astype(np.int64)
    iy = np.round(ys[node]).astype(np.int64)
    x = xs[node] + spread_m * (2 * hash01(key + "/x", ix, iy, sub) - 1)
    y = ys[node] + spread_m * (2 * hash01(key + "/y", ix, iy, sub) - 1)
    radius = 2.0 * size.radius_m * (0.8 + 0.4 * hash01(key + "/r", ix, iy, sub))
    height = size.height_m * (0.9 + 0.3 * hash01(key + "/h", ix, iy, sub))
    tone = 1.0 + 0.25 * (2 * hash01(key + "/t", ix, iy, sub) - 1)
    angle = 2 * np.pi * hash01(key + "/a", ix, iy, sub)
    return CanopyPoints(x, y, radius, height, tone, angle)
