"""The look of the long-range stand-ins: a small picture of each tile made at build time
(docs/spikes/27-performance-and-distance.md).

Stock stand-ins are textured with small textures (32 to 128 px), not plain vertex
colour. Here one picture of the whole core is drawn from the layers the detailed models
are made of, at ``PX_PER_TILE`` pixels per 250 m tile (about 2 m a pixel): the ground's
own colour as the stand-in has always had it (the look colours box-filtered and shaded,
``texturing.lod_colours``), with the roads, car parks, railways and building roofs drawn
over it. Each tile's stand-in takes its square of the picture by plan position; its
vertex colours are neutral, so the picture is the colour seen in game.

Pure computation (arrays in, arrays out); the build writes the textures.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate import radar
from saearth.model import coords

PX_PER_TILE = 128
NEUTRAL = 128
"""Stand-in vertex colour: the game shows a prelit colour about twice as bright as
written, so 128 shows a texture as it is."""

F64 = NDArray[np.float64]
U8 = NDArray[np.uint8]
Rgb = tuple[int, int, int]


@dataclass(frozen=True)
class Overlay:
    """What is drawn over the ground colour, in game colours (0..255)."""

    roads: Sequence[tuple[F64, float, Rgb]] = ()
    """(centre line (n, 2) metres, half width in metres, colour)."""
    paved: Sequence[tuple[Sequence[F64], Rgb]] = ()
    """(rings, colour) of paved areas (car parks, the airfield)."""
    buildings: Sequence[tuple[Sequence[F64], Rgb]] = ()
    """(rings, roof colour)."""
    rails: Sequence[tuple[F64, float, Rgb]] = ()


def ground_picture(
    node_rgb: NDArray[np.floating], spacing: float, px_per_tile: int = PX_PER_TILE
) -> U8:
    """The core's ground colour (``node_rgb``: per height node, row 0 at the south edge)
    sampled bilinearly at every pixel centre of a north-up picture of
    ``tiles per side x px_per_tile`` pixels. Returns (size, size, 4) RGBA."""
    per_side = round(2 * coords.CORE_HALF_M / coords.TILE_M)
    size = per_side * px_per_tile
    lo, hi = -coords.CORE_HALF_M, coords.CORE_HALF_M
    step = (hi - lo) / size
    xs = lo + step * (np.arange(size) + 0.5)
    ys = hi - step * (np.arange(size) + 0.5)
    rgb = np.asarray(node_rgb, dtype=np.float64)
    fx = np.clip((xs - lo) / spacing, 0, rgb.shape[1] - 1.000001)
    fy = np.clip((ys - lo) / spacing, 0, rgb.shape[0] - 1.000001)
    c0 = np.floor(fx).astype(np.int64)
    r0 = np.floor(fy).astype(np.int64)
    tx = (fx - c0)[None, :, None]
    ty = (fy - r0)[:, None, None]
    a = rgb[r0][:, c0]
    b = rgb[r0][:, c0 + 1]
    c = rgb[r0 + 1][:, c0]
    d = rgb[r0 + 1][:, c0 + 1]
    out = (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty
    img = np.empty((size, size, 4), dtype=np.uint8)
    img[..., :3] = np.clip(np.rint(out), 0, 255).astype(np.uint8)
    img[..., 3] = 255
    return img


def draw_overlay(img: U8, overlay: Overlay) -> U8:
    """Paved areas, roads, railways and roofs over the ground, in that order."""
    extent = (-coords.CORE_HALF_M, coords.CORE_HALF_M)
    step = (extent[1] - extent[0]) / img.shape[0]
    for rings, colour in overlay.paved:
        radar._fill(img, [np.asarray(r)[:, :2] for r in rings], colour, extent)
    for pts, half, colour in overlay.roads:
        if len(pts) >= 2:
            radar._line(img, np.asarray(pts)[:, :2], max(half / step, 0.5), colour, extent)
    for pts, half, colour in overlay.rails:
        if len(pts) >= 2:
            radar._line(img, np.asarray(pts)[:, :2], max(half / step, 0.5), colour, extent)
    for rings, colour in overlay.buildings:
        radar._fill(img, [np.asarray(r)[:, :2] for r in rings], colour, extent)
    return img


def tile_square(img: U8, index: int, px_per_tile: int = PX_PER_TILE) -> U8:
    """The tile's square of the north-up core picture, (px, px, 4)."""
    col, row = coords.tile_col_row(index)
    per_side = img.shape[0] // px_per_tile
    r0 = (per_side - 1 - row) * px_per_tile
    c0 = col * px_per_tile
    return np.ascontiguousarray(img[r0 : r0 + px_per_tile, c0 : c0 + px_per_tile])


def tile_uvs(local_xy: F64, px_per_tile: int = PX_PER_TILE) -> F64:
    """UVs into a tile's square for points in the tile's frame (origin at the tile
    centre), half a pixel in from the edges so neighbours do not bleed in."""
    half = coords.TILE_M / 2
    u = (np.asarray(local_xy)[:, 0] + half) / coords.TILE_M
    v = (half - np.asarray(local_xy)[:, 1]) / coords.TILE_M
    inset = 0.5 / px_per_tile
    u = inset + np.clip(u, 0.0, 1.0) * (1 - 2 * inset)
    v = inset + np.clip(v, 0.0, 1.0) * (1 - 2 * inset)
    return np.column_stack([u, v])
