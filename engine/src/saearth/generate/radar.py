"""The map picture: the in-game radar and pause-menu map drawn from our own layers.

San Andreas draws the HUD radar and the pause map from 144 textures, ``radar00`` to
``radar143``, each in its own TXD of the same name: a 12 x 12 grid over the 6 x 6 km
world, 500 m per tile. This module renders one north-up picture of the core from the
world-model layers (ground classes, water, roads by class, buildings, paved areas) in
a clean map style, and cuts it into those tiles (``radar_tiles``). The same picture
serves as a preview for the app.

Tile order, as the game numbers them: tile ``row * 12 + col``, row 0 at the north edge
(y = +3000), col 0 at the west edge (x = -3000). Pixel row 0 of a tile is its north
edge.

Pure array work on synthetic or real layers; no game files.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.generate import roadlook
from saearth.generate._propfeatures import fill_even_odd
from saearth.generate.surfaces import Surface
from saearth.model.roadgraph import RoadEdge

F64 = NDArray[np.float64]
U8 = NDArray[np.uint8]
Rgb = tuple[int, int, int]

GRID = 12
TILE_PX = 128


@dataclass(frozen=True)
class RadarStyle:
    ground: Mapping[Surface, Rgb]
    default_ground: Rgb
    water: Rgb
    stream_bed: Rgb
    building: Rgb
    building_edge: Rgb
    paved: Rgb
    road: Mapping[str, Rgb]
    """Road colour by class group (``roadlook.GROUP_OF`` values)."""
    road_edge: Rgb
    road_min_px: float = 2.0
    """Roads are drawn at least this wide so small streets stay visible."""
    rail: Rgb = (84, 84, 92)
    """Railways: a thin dark line with cross ticks (the usual map sign)."""
    rail_px: float = 1.6
    tick_every_px: float = 6.0
    tick_half_px: float = 2.2


CLEAN = RadarStyle(
    ground={
        Surface.FIELD: (170, 190, 130),
        Surface.URBAN_GRASS: (176, 188, 150),
        Surface.PARK_GRASS: (140, 186, 120),
        Surface.SCRUB: (160, 172, 120),
        Surface.WOOD_EDGE: (120, 160, 100),
        Surface.WOOD: (96, 140, 86),
        Surface.ROCK: (160, 150, 135),
        Surface.BANK: (160, 180, 130),
        Surface.PAVED: (190, 188, 182),
        Surface.RIVER_BED: (110, 150, 200),
        # A dry creek bed reads as ground, not water (docs/spikes/110).
        Surface.CREEK_BED: (164, 154, 132),
    },
    default_ground=(170, 190, 130),
    water=(110, 150, 200),
    stream_bed=(164, 154, 132),
    building=(150, 132, 120),
    building_edge=(110, 96, 88),
    paved=(196, 194, 188),
    road={
        "motorway": (236, 186, 90),
        "main": (250, 236, 170),
        "minor": (250, 250, 250),
        "service": (232, 232, 228),
        "track": (196, 170, 130),
        "runway": (120, 120, 124),
    },
    road_edge=(120, 120, 120),
)
"""A plain map style: soft land colours, white streets, yellow main roads, orange
motorways."""


@dataclass(frozen=True)
class RoadLine:
    points: F64
    """(n, 2) metres."""
    width_m: float
    group: str


@dataclass(frozen=True)
class RailLine:
    points: F64
    """(n, 2) metres."""
    main: bool = True
    """Running line (ticks) or siding and yard track (plain thin line)."""


@dataclass(frozen=True)
class MapLayers:
    """What the radar picture is drawn from. Every layer may be empty."""

    extent: tuple[float, float]
    """(lo, hi) of the square core in metres (the same both ways)."""
    cell_classes: NDArray[np.uint8] | None = None
    """Ground ``Surface`` per cell, row 0 at the south edge (as ``generate.surfaces``)."""
    cell_spacing: float = 12.5
    water_rings: Sequence[Sequence[F64]] = ()
    water_lines: Sequence[tuple[F64, float]] = ()
    """Streams and other waterways mapped as centre lines: (points (n, 2) metres, width
    in metres), drawn in the water colour at least ``road_min_px / 2`` wide."""
    paved_rings: Sequence[Sequence[F64]] = ()
    building_rings: Sequence[Sequence[F64]] = ()
    building_colours: Sequence[Rgb] = ()
    """One fill colour per entry of ``building_rings`` (the roof colour of textured
    buildings); empty: every building in the style's colour."""
    roads: Sequence[RoadLine] = field(default_factory=tuple)
    rails: Sequence[RailLine] = field(default_factory=tuple)
    streams: tuple[float, float, NDArray[np.uint8]] | None = None
    """Narrow streams on a lattice (lowest corner, cell size, per cell 1 a channel's
    water, 2 a dry bed, 0 neither; ``channelbank.far_cells``): water in the water colour,
    beds in ``stream_bed``; a pixel any part of which lies on one is drawn."""


def _pixel_grid(extent: tuple[float, float], size: int) -> tuple[float, float]:
    """(x of pixel column 0 centre, metres per pixel)."""
    lo, hi = extent
    step = (hi - lo) / size
    return lo + step / 2, step


def _fill(img: U8, rings: Sequence[F64], colour: Rgb, extent: tuple[float, float]) -> None:
    """Fill rings (even-odd) into a north-up image, limited to their bounding box."""
    size = img.shape[0]
    x0, step = _pixel_grid(extent, size)
    lo, hi = extent
    pts = np.concatenate([np.asarray(r, dtype=np.float64)[:, :2] for r in rings if len(r) >= 3])
    if pts.size == 0:
        return
    c0 = max(int(np.floor((pts[:, 0].min() - x0) / step)), 0)
    c1 = min(int(np.ceil((pts[:, 0].max() - x0) / step)), size - 1)
    # Image rows go north to south: row i is at y = hi - step / 2 - i * step.
    r0 = max(int(np.floor((hi - step / 2 - pts[:, 1].max()) / step)), 0)
    r1 = min(int(np.ceil((hi - step / 2 - pts[:, 1].min()) / step)), size - 1)
    if c1 < c0 or r1 < r0:
        return
    # fill_even_odd counts rows from the south: flip the window.
    south_row = size - 1 - r1
    rows = r1 - r0 + 1
    cols = c1 - c0 + 1
    mask = fill_even_odd(
        [np.asarray(r, dtype=np.float64)[:, :2] for r in rings],
        x0 + c0 * step,
        lo + step / 2 + south_row * step,
        step,
        (rows, cols),
    )[::-1]
    img[r0 : r1 + 1, c0 : c1 + 1, :3][mask] = colour


def _line(img: U8, pts: F64, half_px: float, colour: Rgb, extent: tuple[float, float]) -> None:
    size = img.shape[0]
    x0, step = _pixel_grid(extent, size)
    hi = extent[1]
    # Pixel coordinates (column, row) of the polyline.
    px = (pts[:, 0] - x0) / step
    py = (hi - step / 2 - pts[:, 1]) / step
    rgb = np.array(colour, dtype=np.uint8)
    for k in range(len(px) - 1):
        ax, ay, bx, by = px[k], py[k], px[k + 1], py[k + 1]
        c0 = max(int(np.floor(min(ax, bx) - half_px - 1)), 0)
        c1 = min(int(np.ceil(max(ax, bx) + half_px + 1)), size - 1)
        r0 = max(int(np.floor(min(ay, by) - half_px - 1)), 0)
        r1 = min(int(np.ceil(max(ay, by) + half_px + 1)), size - 1)
        if c1 < c0 or r1 < r0:
            continue
        cc, rr = np.meshgrid(np.arange(c0, c1 + 1), np.arange(r0, r1 + 1))
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        t = (
            np.zeros_like(cc, dtype=np.float64)
            if length2 == 0
            else np.clip(((cc - ax) * dx + (rr - ay) * dy) / length2, 0.0, 1.0)
        )
        d = np.hypot(cc - (ax + t * dx), rr - (ay + t * dy))
        img[r0 : r1 + 1, c0 : c1 + 1, :3][d <= half_px] = rgb


GROUP_ORDER = ("track", "service", "minor", "main", "motorway", "runway")


def _streams(
    img: U8,
    streams: tuple[float, float, NDArray[np.uint8]],
    style: RadarStyle,
    extent: tuple[float, float],
) -> None:
    """A pixel any part of which lies on a stream takes its kind (water first), so a
    stream a few metres wide still draws a line."""
    lo_s, m, cells = streams
    lo, hi = extent
    size = img.shape[0]
    step = (hi - lo) / size
    sub = max(1, int(np.ceil(step / m)))
    off = (np.arange(sub) + 0.5) / sub * step
    xs = lo + step * np.arange(size)
    ys = hi - step * np.arange(size)
    kinds = np.zeros((size, size), dtype=np.uint8)
    for dy in off:
        r = np.clip(np.floor((ys - dy - lo_s) / m).astype(np.int64), 0, cells.shape[0] - 1)
        for dx in off:
            c = np.clip(np.floor((xs + dx - lo_s) / m).astype(np.int64), 0, cells.shape[1] - 1)
            k = cells[r[:, None], c[None, :]]
            kinds = np.where((k == 1) | ((k == 2) & (kinds == 0)), k, kinds)
    img[kinds == 1, :3] = style.water
    img[kinds == 2, :3] = style.stream_bed


def render_map(layers: MapLayers, size: int = GRID * TILE_PX, style: RadarStyle = CLEAN) -> U8:
    """The north-up RGBA picture of the core, ``size`` pixels square."""
    lo, hi = layers.extent
    img = np.zeros((size, size, 4), dtype=np.uint8)
    img[..., :3] = style.default_ground
    img[..., 3] = 255
    if layers.cell_classes is not None:
        classes = np.asarray(layers.cell_classes)
        table = np.zeros((256, 3), dtype=np.uint8)
        table[:] = style.default_ground
        for surface, colour in style.ground.items():
            table[int(surface)] = colour
        x0, step = _pixel_grid(layers.extent, size)
        centres = x0 + np.arange(size) * step
        cols = np.clip(
            ((centres - lo) / layers.cell_spacing).astype(np.int64), 0, classes.shape[1] - 1
        )
        rows_y = hi - step / 2 - np.arange(size) * step
        rows = np.clip(
            ((rows_y - lo) / layers.cell_spacing).astype(np.int64), 0, classes.shape[0] - 1
        )
        img[..., :3] = table[classes[rows][:, cols]]
    if layers.streams is not None:
        _streams(img, layers.streams, style, layers.extent)
    for rings in layers.paved_rings:
        _fill(img, rings, style.paved, layers.extent)
    for rings in layers.water_rings:
        _fill(img, rings, style.water, layers.extent)
    metres_per_px = (hi - lo) / size
    for pts, width in layers.water_lines:
        line = np.asarray(pts, dtype=np.float64)[:, :2]
        if len(line) >= 2:
            half = max(width / metres_per_px, style.road_min_px / 2) / 2
            _line(img, line, half, style.water, layers.extent)
    for rail in sorted(layers.rails, key=lambda r: r.main):
        pts = np.asarray(rail.points, dtype=np.float64)[:, :2]
        _rail(img, pts, rail.main, style, layers.extent)
    ordered = sorted(
        layers.roads,
        key=lambda r: GROUP_ORDER.index(r.group) if r.group in GROUP_ORDER else 0,
    )
    for road in ordered:  # casing first, then fill, so crossings read cleanly
        half = max(road.width_m / metres_per_px, style.road_min_px) / 2 + 0.6
        _line(img, np.asarray(road.points, dtype=np.float64), half, style.road_edge, layers.extent)
    for road in ordered:
        colour = style.road.get(road.group, style.road["minor"])
        half = max(road.width_m / metres_per_px, style.road_min_px) / 2
        _line(img, np.asarray(road.points, dtype=np.float64), half, colour, layers.extent)
    own = len(layers.building_colours) == len(layers.building_rings)
    for k, rings in enumerate(layers.building_rings):
        _fill(img, rings, layers.building_colours[k] if own else style.building, layers.extent)
    return img


def _rail(img: U8, pts: F64, main: bool, style: RadarStyle, extent: tuple[float, float]) -> None:
    """A railway: a thin line, and on running lines short ticks across it."""
    if len(pts) < 2:
        return
    half = style.rail_px / 2 if main else style.rail_px / 3
    _line(img, pts, half, style.rail, extent)
    if not main:
        return
    size = img.shape[0]
    metres_per_px = (extent[1] - extent[0]) / size
    every = style.tick_every_px * metres_per_px
    reach = style.tick_half_px * metres_per_px
    seg = np.hypot(*np.diff(pts, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    for d in np.arange(every / 2, s[-1], every):
        k = min(int(np.searchsorted(s, d, side="right")) - 1, len(pts) - 2)
        a, b = pts[k], pts[k + 1]
        t = (d - s[k]) / max(seg[k], 1e-9)
        c = a + t * (b - a)
        u = (b - a) / max(seg[k], 1e-9)
        n = np.array([-u[1], u[0]]) * reach
        _line(img, np.array([c - n, c + n]), 0.5, style.rail, extent)


def radar_tiles(img: U8, grid: int = GRID) -> dict[int, U8]:
    """Cut a north-up picture into ``grid`` x ``grid`` tiles numbered as the game
    numbers its radar textures (row-major from the north-west corner)."""
    size = img.shape[0]
    if img.shape[1] != size or size % grid:
        raise ValueError(f"picture {img.shape[:2]} is not square or not divisible by {grid}")
    px = size // grid
    return {
        row * grid + col: np.ascontiguousarray(
            img[row * px : (row + 1) * px, col * px : (col + 1) * px]
        )
        for row in range(grid)
        for col in range(grid)
    }


def road_lines(edges: Iterable[RoadEdge]) -> list[RoadLine]:
    """Road lines from road graph edges (vehicle roads only; tunnels left out), grouped
    as ``roadlook`` groups them."""
    out = []
    for e in edges:
        if not e.for_vehicles or e.tunnel or len(e.points) < 2:
            continue
        group = "track" if roadlook.is_unpaved(e) else roadlook.group_of(e)
        out.append(RoadLine(np.asarray(e.points, dtype=np.float64), e.width_m, group))
    return out
