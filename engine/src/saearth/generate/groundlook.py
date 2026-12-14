"""Ground looks: which texture each terrain cell is drawn with, and its vertex colours.

San Andreas has no terrain splatting. A tile is one model; each triangle has one
material. This module gives every terrain cell a *look* (a texture key such as
``grass_field`` or ``wood``), splits the tile mesh by look and keeps the vertex colour
as tint and shading:

- **Look per cell.** From the ground surface classes (``generate.surfaces``) through
  ``GROUND_LOOK``. Cells under a road (``UNDER_ROAD``, 16 % of a town) are drawn as
  what they would be without the road, so the visible verge is grass, not tarmac.
- **Soft class boundaries.** Each node gets the mean texture colour of the cells
  around it (``node_colours``). A vertex of a triangle with look L is coloured
  ``NEUTRAL * node colour / mean(L) * shade``: inside an area the texture shows at its
  own colour; across a boundary the colour ramps over one cell while the texture
  detail switches. Vertices are duplicated where looks meet.
- **UVs in world metres** per look, with a repeat that divides the 250 m tile
  (``snap_period``), so texture repeats line up across tile seams.
- **Stand-ins** (``lod_colours``) get the box-filtered mean colour of the cells they
  cover, the colour the textured tiles average to from far away.

The game doubles prelit colours on our materials (ambient and diffuse 0, spike 03), so
``NEUTRAL`` 128 shows a texture at its stored brightness. Pure array work: same input,
same output.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate.surfaces import Surface

F64 = NDArray[np.float64]

NEUTRAL = 128.0
"""Vertex colour that shows a texture at its stored brightness (the game doubles it)."""

GROUND_LOOK: Mapping[Surface, str] = {
    Surface.FIELD: "grass_field",
    Surface.URBAN_GRASS: "grass_lawn",
    Surface.PARK_GRASS: "grass_park",
    Surface.SCRUB: "scrub",
    Surface.WOOD_EDGE: "wood_edge",
    Surface.WOOD: "wood",
    Surface.ROCK: "rock",
    Surface.BANK: "bank",
    Surface.PAVED: "paved",
    Surface.RIVER_BED: "river_bed",
    Surface.CREEK_BED: "creek_bed",
}
"""The one table from ground surface class to look. ``UNDER_ROAD`` has no entry: it
takes the look of the class the cell would have without the road."""

FALLBACK = Surface.FIELD


def snap_period(metres: float, tile_m: float = 250.0) -> float:
    """The repeat closest to ``metres`` that fits a whole number of times in a tile."""
    if metres <= 0:
        raise ValueError("repeat must be positive")
    return tile_m / max(1, round(tile_m / metres))


def appearance_classes(
    classes: NDArray[np.integer],
    without_road: NDArray[np.integer] | None = None,
    table: Mapping[Surface, str] | None = None,
) -> NDArray[np.uint8]:
    """Surface classes to draw: ``UNDER_ROAD`` and ``RAIL`` cells (drawn over by the
    road or the railway bed) take the class from ``without_road`` (the same
    classification with no road and rail layers), else ``FALLBACK``. Any class without
    a look in ``table`` (``GROUND_LOOK`` when None) becomes ``FALLBACK`` too."""
    table = GROUND_LOOK if table is None else table
    c = np.asarray(classes).astype(np.uint8).copy()
    under = (c == Surface.UNDER_ROAD) | (c == Surface.RAIL)
    if without_road is not None:
        w = np.asarray(without_road).astype(np.uint8)
        if w.shape != c.shape:
            raise ValueError(f"without_road has shape {w.shape}, expected {c.shape}")
        c[under] = w[under]
    known = np.zeros(256, dtype=bool)
    known[[int(s) for s in table]] = True
    c[~known[c]] = int(FALLBACK)
    return c


@dataclass(frozen=True)
class LookSet:
    """The looks in use, in a fixed order, with their mean colours and repeats."""

    names: tuple[str, ...]
    means: F64
    """(n, 3) mean RGB of each look's texture, 0..255."""
    periods: F64
    """(n,) metres per texture repeat."""
    targets: F64 | None = None
    """(n, 3) colour each look should read as on average; the texture mean when None.
    A target other than the mean tints the stock texture (a greener forest floor)."""

    def index(self, name: str) -> int:
        return self.names.index(name)

    def target_colours(self) -> F64:
        return self.means if self.targets is None else self.targets

    @classmethod
    def build(
        cls,
        means: Mapping[str, Sequence[float]],
        periods: Mapping[str, float],
        tints: Mapping[str, Sequence[float]] | None = None,
    ) -> LookSet:
        names = tuple(sorted(means))
        tints = tints or {}
        return cls(
            names,
            np.array([list(means[n])[:3] for n in names], dtype=np.float64),
            np.array([periods[n] for n in names], dtype=np.float64),
            np.array([list(tints.get(n, means[n]))[:3] for n in names], dtype=np.float64),
        )


def look_indices(
    appearance: NDArray[np.integer], looks: LookSet, table: Mapping[Surface, str] | None = None
) -> NDArray[np.int64]:
    """Index into ``looks.names`` per cell (looks by ``table``, ``GROUND_LOOK`` when
    None)."""
    looks_of = GROUND_LOOK if table is None else table
    table_idx = np.full(256, -1, dtype=np.int64)
    for surface, name in looks_of.items():
        if name in looks.names:
            table_idx[int(surface)] = looks.index(name)
    out = table_idx[np.asarray(appearance).astype(np.uint8)]
    if (out < 0).any():
        fallback = looks_of[FALLBACK]
        if fallback not in looks.names:
            raise ValueError(f"look {fallback!r} missing from the look set")
        out[out < 0] = looks.index(fallback)
    return out


def node_colours(cell_rgb: F64) -> F64:
    """(rows + 1, cols + 1, 3): the mean colour of the (up to four) cells at each node."""
    rgb = np.asarray(cell_rgb, dtype=np.float64)
    p = np.pad(rgb, ((1, 1), (1, 1), (0, 0)), mode="edge")
    out: F64 = (p[:-1, :-1] + p[:-1, 1:] + p[1:, :-1] + p[1:, 1:]) / 4.0
    return out


def hillshade(heights: F64, spacing: float, sun: Sequence[float]) -> F64:
    """Per node shading factor, about 0.45 (away from the sun) to 1.2 (facing it)."""
    dz_dy, dz_dx = np.gradient(np.asarray(heights, dtype=np.float64), spacing)
    normal = np.stack([-dz_dx, -dz_dy, np.ones_like(dz_dx)], axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    light = np.clip(normal @ np.asarray(sun, dtype=np.float64), 0.0, 1.0)
    out: F64 = 0.45 + 0.75 * light
    return out


@dataclass(frozen=True)
class GroundTileMesh:
    """One tile's textured ground: arrays for ``saearth.writers.mesh.TriMesh``.

    Triangles are in the order of the plain grid mesh (cells south to north, west to
    east, two per cell), so collision materials per face stay valid. ``face_looks``
    indexes ``LookSet.names``."""

    positions: F64
    uvs: F64
    colors: NDArray[np.uint8]
    triangles: NDArray[np.int64]
    face_looks: NDArray[np.int64]


def ground_tile(
    heights: F64,
    spacing: float,
    origin_xy: tuple[float, float],
    row0: int,
    col0: int,
    steps: int,
    cell_looks: NDArray[np.int64],
    node_rgb: F64,
    shade: F64,
    looks: LookSet,
    shift: tuple[float, float, float],
    *,
    neutral: float = NEUTRAL,
) -> GroundTileMesh:
    """The textured mesh of one tile: cells ``row0 .. row0 + steps`` by
    ``col0 .. col0 + steps`` of the node grid ``heights``.

    ``cell_looks``, ``node_rgb`` (target colour per node) and ``shade`` cover the whole
    grid. Positions are minus ``shift`` (the tile's origin). UVs are metres from the
    tile's south-west corner divided by the look's repeat.
    """
    h = np.asarray(heights, dtype=np.float64)
    looks_here = np.asarray(cell_looks[row0 : row0 + steps, col0 : col0 + steps], dtype=np.int64)
    n_looks = len(looks.names)
    side = steps + 1
    grid_i, grid_j = np.meshgrid(np.arange(steps), np.arange(steps), indexing="ij")
    ii, jj, ll = grid_i.ravel(), grid_j.ravel(), looks_here.ravel()
    # Corners a (i, j), b (i, j + 1), c (i + 1, j), d (i + 1, j + 1) of every cell; one
    # vertex per (node, look).
    corner_i = np.stack([ii, ii, ii + 1, ii + 1], axis=1)
    corner_j = np.stack([jj, jj + 1, jj, jj + 1], axis=1)
    keys = (corner_i * side + corner_j) * n_looks + ll[:, None]
    unique, inverse = np.unique(keys.ravel(), return_inverse=True)
    inverse = inverse.reshape(-1, 4)
    look = unique % n_looks
    node = unique // n_looks
    vi, vj = node // side, node % side
    r, c = row0 + vi, col0 + vj
    x = origin_xy[0] + c * spacing
    y = origin_xy[1] + r * spacing
    x0 = origin_xy[0] + col0 * spacing
    y0 = origin_xy[1] + row0 * spacing
    positions = np.column_stack([x - shift[0], y - shift[1], h[r, c] - shift[2]])
    period = looks.periods[look]
    uvs = np.column_stack([(x - x0) / period, (y - y0) / period])
    tint = (
        neutral
        * np.asarray(node_rgb, dtype=np.float64)[r, c]
        / np.maximum(looks.means[look], 1.0)
        * np.asarray(shade, dtype=np.float64)[r, c][:, None]
    )
    colors = np.column_stack([np.clip(np.rint(tint), 0, 255), np.full(len(unique), 255.0)]).astype(
        np.uint8
    )
    a, b, cc, d = inverse[:, 0], inverse[:, 1], inverse[:, 2], inverse[:, 3]
    tris = np.stack([np.stack([a, b, d], axis=1), np.stack([a, d, cc], axis=1)], axis=1)
    return GroundTileMesh(
        positions.astype(np.float64),
        uvs.astype(np.float64),
        colors,
        tris.reshape(-1, 3).astype(np.int64),
        np.repeat(ll, 2).astype(np.int64),
    )


@dataclass(frozen=True)
class DrapedLook:
    """How faces lying on the ground (road verges) are drawn to match it."""

    face_looks: NDArray[np.int64]
    """Per face: index into ``LookSet.names`` of the cell under its centroid."""
    colors: NDArray[np.uint8]
    """Per face corner (n, 3, 4): the tinted, shaded colour the ground has there."""
    uvs: F64
    """Per face corner (n, 3, 2): world metres over the look's repeat."""


def draped_look(
    triangles: F64,
    spacing: float,
    origin_xy: tuple[float, float],
    cell_looks: NDArray[np.int64],
    node_rgb: F64,
    shade: F64,
    looks: LookSet,
    *,
    neutral: float = NEUTRAL,
) -> DrapedLook:
    """The ground's own look for faces lying on it: each face (n, 3, 3+, local metres)
    takes the look of the grid cell under its centroid, and each corner the colour the
    ground mesh has there (``ground_tile``'s tint, interpolated between the nodes) and
    world-aligned UVs of that look, so a verge reads as the ground it meets."""
    tri = np.asarray(triangles, dtype=np.float64)
    rows, cols = np.asarray(cell_looks).shape
    cen = tri[:, :, :2].mean(axis=1)
    fc = np.clip(np.floor((cen[:, 0] - origin_xy[0]) / spacing), 0, cols - 1).astype(np.int64)
    fr = np.clip(np.floor((cen[:, 1] - origin_xy[1]) / spacing), 0, rows - 1).astype(np.int64)
    look = np.asarray(cell_looks, dtype=np.int64)[fr, fc]
    look = np.where(look < 0, 0, look)
    # Bilinear node colour and shade at every corner.
    x = tri[:, :, 0].ravel()
    y = tri[:, :, 1].ravel()
    gx = np.clip((x - origin_xy[0]) / spacing, 0.0, cols - 1e-9)
    gy = np.clip((y - origin_xy[1]) / spacing, 0.0, rows - 1e-9)
    c0 = np.floor(gx).astype(np.int64)
    r0 = np.floor(gy).astype(np.int64)
    u = (gx - c0)[:, None]
    v = (gy - r0)[:, None]
    rgb = np.asarray(node_rgb, dtype=np.float64)
    sh = np.asarray(shade, dtype=np.float64)[..., None]

    def bil(a: F64) -> F64:
        out: F64 = (
            a[r0, c0] * (1 - u) * (1 - v)
            + a[r0, c0 + 1] * u * (1 - v)
            + a[r0 + 1, c0] * (1 - u) * v
            + a[r0 + 1, c0 + 1] * u * v
        )
        return out

    corner_look = np.repeat(look, 3)
    tint = neutral * bil(rgb) / np.maximum(looks.means[corner_look], 1.0) * bil(sh)
    colors = np.column_stack([np.clip(np.rint(tint), 0, 255), np.full(x.size, 255.0)]).astype(
        np.uint8
    )
    period = looks.periods[corner_look]
    uvs = np.column_stack([x / period, y / period])
    return DrapedLook(look, colors.reshape(-1, 3, 4), uvs.reshape(-1, 3, 2))


def cell_colours(cell_looks: NDArray[np.int64], looks: LookSet) -> F64:
    """(rows, cols, 3) target colour of each cell's look (its tint, else the texture
    mean)."""
    out: F64 = looks.target_colours()[np.asarray(cell_looks)]
    return out


def lod_colours(cell_rgb: F64, stride: int) -> F64:
    """Colour per stand-in node (every ``stride``-th grid node): the mean colour of the
    ``stride`` x ``stride`` cells centred on it (fewer at the grid edge)."""
    rgb = np.asarray(cell_rgb, dtype=np.float64)
    rows, cols, _ = rgb.shape
    half = stride // 2
    out = np.zeros((rows // stride + 1, cols // stride + 1, 3))
    c = np.zeros((rows + 1, cols + 1, 3))
    c[1:, 1:] = rgb.cumsum(0).cumsum(1)
    for i in range(out.shape[0]):
        r0, r1 = max(0, i * stride - half), min(rows, i * stride + half)
        for j in range(out.shape[1]):
            c0, c1 = max(0, j * stride - half), min(cols, j * stride + half)
            total = c[r1, c1] - c[r0, c1] - c[r1, c0] + c[r0, c0]
            out[i, j] = total / max(1, (r1 - r0) * (c1 - c0))
    return out


def tile_skirts(
    heights: F64,
    spacing: float,
    origin_xy: tuple[float, float],
    row0: int,
    col0: int,
    steps: int,
    stride: int,
    depth: float,
    shift: tuple[float, float, float],
) -> tuple[F64, NDArray[np.int64], NDArray[np.int64]]:
    """Vertical strips hanging ``depth`` metres below the four edges of a tile mesh
    that uses every ``stride``-th node, facing outwards.

    Where a tile meets a neighbour drawn at another detail (its long-range stand-in),
    the two edges differ and the sky shows through the crack; the strips close it.
    Where both neighbours are at the same detail the strips stay inside the ground.

    Returns (positions minus ``shift``, triangles, node index (row, col) of each
    vertex's top as one flat index ``r * cols + c``) so the caller can colour them.
    """
    h = np.asarray(heights, dtype=np.float64)
    cols = h.shape[1]
    count = steps // stride
    idx = np.arange(count + 1) * stride
    # Edges walked counter-clockwise seen from above: south (west to east), east (south
    # to north), north (east to west), west (north to south). Outside is on the right.
    ks = [int(k) for k in idx]
    south = [(row0, col0 + k) for k in ks]
    east = [(row0 + k, col0 + steps) for k in ks]
    north = [(row0 + steps, col0 + steps - k) for k in ks]
    west = [(row0 + steps - k, col0) for k in ks]
    pos: list[tuple[float, float, float]] = []
    tris: list[tuple[int, int, int]] = []
    nodes: list[int] = []
    for edge in (south, east, north, west):
        for (ra, ca), (rb, cb) in itertools.pairwise(edge):
            base = len(pos)
            for r, c, dz in ((ra, ca, 0.0), (rb, cb, 0.0), (rb, cb, depth), (ra, ca, depth)):
                x = origin_xy[0] + c * spacing
                y = origin_xy[1] + r * spacing
                pos.append((x - shift[0], y - shift[1], float(h[r, c]) - dz - shift[2]))
                nodes.append(r * cols + c)
            # Walking a -> b with the outside on the right, the outward face is
            # (a, b_low, b) ... wound counter-clockwise seen from outside.
            tris += [(base, base + 2, base + 1), (base, base + 3, base + 2)]
    return (
        np.array(pos, dtype=np.float64),
        np.array(tris, dtype=np.int64),
        np.array(nodes, dtype=np.int64),
    )
