"""Rivers and lakes: polygons, water levels, carved beds and the game's water rectangles.

Pipeline, in the order the functions must run (each takes the previous one's result,
which enforces it):

1. ``build_water_bodies(raw, frame)``: OSM water areas (closed ways and multipolygon
   relations with islands as inner rings) and waterway centrelines become local-metre
   water bodies, rasterised on a 2 m lattice (``LATTICE_M``) clipped to the core
   extent. Polygons that overlap become one body; bodies that only touch keep their own
   identity (a tributary keeps its own level). Rivers and canals with no mapped area are
   buffered from their centreline by their ``width`` tag; a river with no width tag
   takes the width of its valley floor in the terrain when the caller passes it
   (``valley_width``). Bodies under
   ``MIN_BODY_AREA_M2`` are dropped and listed.
2. ``estimate_levels(bodies, heights, ...)``: one flat water level per body, or for a
   river a few flat reaches stepping down along it, joined by short rapids
   (``ReachRamp``, see ``estimate_levels``). Use the heights from the elevation data
   before any road grading.
3. Roads: ``grade_terrain(..., road_clearance_m=...)`` from ``saearth.generate.roads``.
4. ``carve_water(road_grade, graph, levels)``: lowers the graded grid inside the water to
   a bed. Takes the road ``GradeResult``, so roads are graded first; ground in the core
   of a road that is not a bridge is never lowered, ground under bridges is. A mapped
   slipway that is a road is the exception: its water end is graded down under the
   surface (``SLIPWAY_GRADE``), so the ramp runs into the water.
5. ``cover_water(carve)``: axis-aligned rectangles at each level that cover the visible
   water, may spill under higher banks, and never cover dry ground below their level.
   A slipway whose water is left out here (the stock limits) is a road again: its
   profile and the ground it sank are put back.
6. ``build_road_meshes(graph, carve.grade)`` so road skirts reach the carved ground.

Output is plain data (``WaterRect``); ``WaterRect.corners(datum)`` gives the four corners
in the stock water.dat order for ``saearth.writers.water``.

Game constraints (stock data/water.dat measured read only, and the research notes):
planes are axis-aligned quads with corners on even metres (flat, except a rapid's,
whose corners stand at two heights: the exe interpolates a quad's corner heights both
for drawing and for the water level, docs/spikes/116), at most 301 quads and
1021 vertices (the stock file has exactly 1021 distinct corners), a per-500 m-block plane
list of 701 entries, and planes touching the +/-3000 border get their outer corners
forced to Z = 0, so rectangles stay ``BORDER_M`` inside the border.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.fetch.water import RawWater
from saearth.generate import _terrain_native
from saearth.generate._roadgrade import (
    SHOULDER_M,
    EdgeProfile,
    GradeResult,
    GridSpec,
    sample_bilinear,
    sample_triangles,
)
from saearth.generate._roadsink import min_along, sink, triangle_weights
from saearth.model.coords import CORE_HALF_M, LocalFrame
from saearth.model.roadgraph import RoadGraph

F64 = NDArray[np.float64]
B = NDArray[np.bool_]

LATTICE_M = 2.0
"""Water lattice cell: every stock water corner is on even metres."""
BORDER_M = 2.0
"""Rectangles stop this far inside the +/-3000 border (border corners are forced to 0)."""
MIN_BODY_AREA_M2 = 2000.0
"""Own choice: smaller ponds are dropped (about a 45 x 45 m pond)."""
MIN_LINE_WIDTH_M = 6.0
"""Own choice: centreline-only waterways narrower than this are not boatable; dropped."""
DEFAULT_LINE_WIDTH_M: Mapping[str, float] = {"river": 20.0, "canal": 10.0, "stream": 3.0}
"""Own estimates for centreline-only waterways with no width tag."""
VALLEY_RISE_M = 0.5
"""Own choice: a river with no width tag is as wide as the ground across it stays
within this much of the ground at its centreline (the valley floor), measured on the
elevation grid (docs/spikes/54). A farmland creek tagged ``waterway=river`` buffered to
the default 20 m stood on its valley sides at Rural Test (docs/spikes/52). The 30 m
elevation data cannot resolve a creek a few metres wide: measured, 1.0 m gives 17 to
20 m on the untagged rivers of three maps, 0.5 m gives 14 to 19 m, 0.3 m 12 to 17 m."""
VALLEY_STEP_M = 25.0
"""Cross-sections of the valley floor are taken this far apart along the line."""
VALLEY_PROBE_M = 1.0
"""Step of the walk out from the centreline across the valley."""

MIN_RIVER_SAMPLES = 20
"""A river or canal is levelled from its interior grid nodes only when it has at least
this many (the reach profile needs them); else from every node inside it."""
LEVEL_PERCENTILE = 25.0
"""Own choice: robust low percentile of interior samples (banks and trees read high)."""
FLAT_SHARE = 0.4
FLAT_BIN_M = 0.05
"""Copernicus GLO-30 is hydro-flattened: lakes and pools read as one exact value (or a
few plateaus stepping down to a dam). When at least ``FLAT_SHARE`` of a lake's or
reservoir's interior samples sit on one ``FLAT_BIN_M`` value, that value is its level:
an impounded surface is flat, and at Lock Haven the dominant plateau (165.0 m) is the
pool, while a low percentile would pick a plateau near the dam."""
REACH_BIN_M = 150.0
REACH_STEP_M = 1.0
"""A river reach ends where its level profile has fallen more than this."""
EDGE_PERCENTILE = 10.0
EDGE_RING_M = (2.0, 6.0)
"""Own choice: the ground just outside a body's edge is the lattice cells this far
outside its outline (other water left out); its ``EDGE_PERCENTILE`` (per chainage bin
for a river) is what the water may not stand more than ``LIP_RANGE_M`` above
(``estimate_levels``). The low percentile, not the minimum, so a ditch mouth or a
culvert in the bank does not lower a whole reach."""
SILL_M = 0.3
"""At a step between two water planes with no rapid between them (two bodies, or a
joint ``estimate_levels`` could not give a rapid) the upper plane's last row of bed
nodes is kept this far under its level, so the step reads as a weir."""
RAMP_GRADE = 0.125
"""Own choice: where two reaches of one river meet, the water falls from one level to
the next on a rapid (``ReachRamp``) at this grade (1 in 8), so the two planes touch and
no dry ground crosses the channel (docs/spikes/116). Before, the upper plane ended on a
sill row of the 12.5 m grid and the lower one began a cell further on: a dry bar
across the river at every step."""
RAMP_MIN_M = 8.0
RAMP_MAX_M = 24.0
"""Own choice: a rapid's length along its axis is the fall over ``RAMP_GRADE``, within
these (a 4 m step, ``STEP_MAX_M``, falls 1 in 6)."""
BANK_GRADE = 0.5
"""Own choice: on a river or canal that is not narrow, a land node within
``BANK_WIDTH_M`` of one of its bed nodes stands at most this much above that node's
water per metre between them (1 in 2, 27 degrees; earth banks stand at 1 in 1.5 to 1
in 3), so the terrain from the bed up the bank, a straight line on the 12.5 m grid,
rises no steeper. The carve lowers it to that where it stood higher: the bank is graded
back instead of left as a cut one terrain cell wide (docs/spikes/116). Measured from the
bed nodes, not the outline, so a bank node just outside the outline is not brought
down to the water, which made the shore flat and the fringe fill then dried the
channel. Never under roads, buildings or other water."""
BANK_WIDTH_M = 25.0
"""Own choice: how far from a bed node the bank is graded (two terrain cells). Ground
rising further than that is left as it is: a steep rest is drawn as rock
(``surfaces``)."""

# Bed depth and the width of the ramp from the bank to full depth, per kind (own
# choices: boats in SA draw about a metre; banks at 1:10 under water).
BED_DEPTH_M: Mapping[str, float] = {
    "sea": 8.0,
    "river": 4.0,
    "canal": 2.5,
    "reservoir": 3.0,
    "lake": 3.0,
    "pond": 1.5,
}
BED_RAMP_M: Mapping[str, float] = {
    "sea": 80.0,
    "river": 40.0,
    "canal": 15.0,
    "reservoir": 30.0,
    "lake": 30.0,
    "pond": 12.0,
}
SMALL_LAKE_M2 = 20000.0
"""Lakes and reservoirs smaller than this are carved like ponds."""

HIDE_MARGIN_M = 0.05
"""Spill under a bank only where the terrain is at least this far above the water."""
NARROW_STEP_M = 2.5
"""A narrow river (``CHANNEL_WIDTH_M``) starts a new reach after this much fall instead
of ``REACH_STEP_M``: each reach is a plane of its own and costs corners, and its cut
channel carries the step (docs/spikes/46)."""
LEVEL_SNAP_M = 0.01
"""Water levels this close are drawn as one plane (``cover_water``)."""
CHANNEL_WIDTH_M = 20.0
"""Own choice: a river or canal narrower than this on average (under about one and a
half terrain cells) gets its channel cut through every terrain cell it crosses, and
its level profile sampled along its own cells where the grid has no node in it."""
CREEK_WIDTH_M = 13.0
"""The handover width between a creek drawn as ground and a channel drawn as water
(docs/spikes/110), for the owner to tune in game. A river or canal reach whose mean
width (``_mean_width``), or that of any reach upstream of it in the same body, is at
least this gets a channel of water; narrower ones are never game water but a creek bed
in the ground (``channelbank.DRY_DEPTH_M``). Why 13 m: the least band of water the 12.5 m terrain
grid draws is one terrain cell between two rows of cut nodes, so a stream narrower than
a cell would be drawn wider than it is; half a metre over the cell keeps the decision
off the cell size itself, and on the three test maps no stream measures between 12.8
and 13.6 m."""
BUFFERED_MAX_ABOVE_M = 3.0
"""Own choice: ground inside a buffered centreline river standing more than this above
its level is left as ground (see ``carve_water``)."""
ROAD_DRY_M = 0.5
"""Own choice: a road that is not a bridge and runs less than this above the water gets
no water under it (SA treats a vehicle near the water plane as in the water)."""
LIP_M = 0.1
"""Bank lip height above the water (see ``carve_water``)."""
LIP_RANGE_M = 0.5
"""Land nodes beside water up to this far below the level get the lip; lower land
is treated as dry land below the water and left alone."""
SPILL_MAX_M = 100.0
"""Own choice: rectangles reach at most this far beyond their water under the banks."""
SLIPWAY_REACH_M = 8.0
"""Own choice: a slipway reaches the water when its dead end is in the mapped water or
within this of it (outlines and ramp ends are drawn a few metres apart)."""
SLIPWAY_GRADE = 0.15
"""Own choice: the steepest a slipway is graded, and its grade under the surface
(boat ramps are built at 12 to 15 %; every stock vehicle drives it)."""
SLIPWAY_DIP_M = 0.6
"""Own choice: a slipway's end lies at least this far under the surface."""
SLIPWAY_MAX_DEPTH_M = 1.5
"""Own choice: a slipway mapped far out into the water goes no deeper than this."""
LOD_STRIDE = 5
"""The stand-in terrain uses every fifth grid sample; spill must hide under it too."""

KIND_PRIORITY = ("sea", "river", "canal", "reservoir", "lake", "pond")
SEA_ID = "sea:ocean"
"""The feature ID of the sea in a map (one body however many ocean tiles it is read
from: ``saearth.fetch.sea``)."""
SEA_LEVEL_M = 0.0
"""The sea's level: real sea level (see ``saearth.generate.sea``)."""
SEA_SNAP_M = 1.5
"""Own choice: a river or lake that touches the sea and whose level comes out within
this of sea level is at sea level (a tidal mouth), so there is no step at the mouth."""

WAVE_AMPLITUDE = 0.051
WAVE_FREQUENCY = 0.102
"""Stock inland water (the 40.6 m lake) uses these wave values on nearly every corner."""


# --------------------------------------------------------------------------------------
# Lattice and rasters
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Lattice:
    """2 m cells over the extent; cell (r, c) spans x lo + c*m .. +m, y lo + r*m .. +m."""

    lo: float
    hi: float
    m: float = LATTICE_M

    @property
    def n(self) -> int:
        return round((self.hi - self.lo) / self.m)

    def x(self, c: NDArray[np.int64] | int) -> F64:
        return np.asarray(self.lo + (np.asarray(c) + 0.5) * self.m, dtype=np.float64)

    def y(self, r: NDArray[np.int64] | int) -> F64:
        return np.asarray(self.lo + (np.asarray(r) + 0.5) * self.m, dtype=np.float64)


@dataclass(frozen=True, eq=False)
class Patch:
    """A boolean mask on the lattice, stored over its bounding rows and columns."""

    r0: int
    c0: int
    mask: B

    @property
    def area_m2(self) -> float:
        return float(self.mask.sum()) * LATTICE_M * LATTICE_M

    def full(self, n: int) -> B:
        out = np.zeros((n, n), dtype=bool)
        h, w = self.mask.shape
        out[self.r0 : self.r0 + h, self.c0 : self.c0 + w] = self.mask
        return out


def dilate(mask: B, cells: int) -> B:
    """Square dilation by ``cells`` (no wrap-around), separable via cumulative sums."""
    if cells <= 0:
        return mask.copy()
    m = mask.astype(np.int32)
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (cells + 1, cells)
        c = np.cumsum(np.pad(m, pad), axis=axis)
        size = c.shape[axis]
        hi = np.take(c, np.arange(2 * cells + 1, size), axis=axis)
        lo = np.take(c, np.arange(0, size - 2 * cells - 1), axis=axis)
        m = ((hi - lo) > 0).astype(np.int32)
    out: B = m > 0
    return out


def _crop(full: B) -> Patch:
    rows = np.nonzero(full.any(axis=1))[0]
    cols = np.nonzero(full.any(axis=0))[0]
    if rows.size == 0:
        return Patch(0, 0, np.zeros((0, 0), dtype=bool))
    r0, r1, c0, c1 = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
    return Patch(r0, c0, full[r0:r1, c0:c1].copy())


def rasterise_rings(rings: Sequence[F64], lat: Lattice) -> B:
    """Even-odd fill of all rings (outer and inner together) by cell centre."""
    n = lat.n
    out = np.zeros((n, n), dtype=bool)
    edges = [np.column_stack([r[:-1], r[1:]]) for r in rings if len(r) >= 4]
    if not edges:
        return out
    e = np.concatenate(edges)  # x1 y1 x2 y2
    x1, y1, x2, y2 = e[:, 0], e[:, 1], e[:, 2], e[:, 3]
    keep = y1 != y2
    x1, y1, x2, y2 = x1[keep], y1[keep], x2[keep], y2[keep]
    ylo, yhi = np.minimum(y1, y2), np.maximum(y1, y2)
    # Rows whose centre y satisfies ylo <= y < yhi.
    r_first = np.clip(np.ceil((ylo - lat.lo) / lat.m - 0.5), 0, n).astype(np.int64)
    r_last = np.clip(np.ceil((yhi - lat.lo) / lat.m - 0.5) - 1, -1, n - 1).astype(np.int64)
    counts = np.maximum(r_last - r_first + 1, 0)
    owner = np.repeat(np.arange(x1.size), counts)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int64)
    row = r_first[owner] + np.arange(int(counts.sum())) - np.repeat(starts, counts)
    yc = lat.y(row)
    xc = x1[owner] + (yc - y1[owner]) * (x2[owner] - x1[owner]) / (y2[owner] - y1[owner])
    order = np.lexsort((xc, row))
    row, xc = row[order], xc[order]
    # Pair crossings within each row: (0,1), (2,3), ...
    same = np.ones(row.size, dtype=bool)
    rank = np.arange(row.size) - np.searchsorted(row, row, side="left")
    a = rank % 2 == 0
    ia = np.nonzero(a & same)[0]
    ia = ia[ia + 1 < row.size]
    ia = ia[row[ia + 1] == row[ia]]
    xa, xb, rr = xc[ia], xc[ia + 1], row[ia]
    c_start = np.clip(np.ceil((xa - lat.lo) / lat.m - 0.5), 0, n).astype(np.int64)
    c_end = np.clip(np.ceil((xb - lat.lo) / lat.m - 0.5), 0, n).astype(np.int64)
    diff = np.zeros((n, n + 1), dtype=np.int32)
    np.add.at(diff, (rr, c_start), 1)
    np.add.at(diff, (rr, c_end), -1)
    out = np.cumsum(diff[:, :n], axis=1) > 0
    return out


def rasterise_rings_each(rings: Sequence[F64], lat: Lattice) -> B:
    """Union of the cells inside each ring (every ring filled on its own, so touching or
    nested outlines do not cancel out as in an even-odd fill)."""
    out = np.zeros((lat.n, lat.n), dtype=bool)
    for ring in rings:
        if len(ring) < 3:
            continue
        x0, y0 = ring.min(axis=0)
        x1, y1 = ring.max(axis=0)
        c0 = max(0, math.floor((x0 - lat.lo) / lat.m))
        c1 = min(lat.n, math.ceil((x1 - lat.lo) / lat.m) + 1)
        r0 = max(0, math.floor((y0 - lat.lo) / lat.m))
        r1 = min(lat.n, math.ceil((y1 - lat.lo) / lat.m) + 1)
        if c1 <= c0 or r1 <= r0:
            continue
        gx, gy = np.meshgrid(lat.x(np.arange(c0, c1)), lat.y(np.arange(r0, r1)))
        inside = _points_in_ring(gx.ravel(), gy.ravel(), ring).reshape(gx.shape)
        out[r0:r1, c0:c1] |= inside
    return out


def _points_in_ring(x: F64, y: F64, ring: F64) -> B:
    inside = np.zeros(x.shape, dtype=bool)
    px, py = ring[:, 0], ring[:, 1]
    qx, qy = np.roll(px, -1), np.roll(py, -1)
    for ax, ay, bx, by in zip(px, py, qx, qy, strict=True):
        cross = (ay > y) != (by > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = ax + (y - ay) * (bx - ax) / (by - ay)
        inside ^= cross & (x < xi)
    return inside


def rasterise_line(points: F64, width: float, lat: Lattice) -> B:
    """Cells whose centre lies within width / 2 of the polyline."""
    n = lat.n
    out = np.zeros((n, n), dtype=bool)
    drawn = rasterise_line_patch(points, width, lat)
    if drawn is not None:
        r0, c0, patch = drawn
        out[r0 : r0 + patch.shape[0], c0 : c0 + patch.shape[1]] = patch
    return out


def rasterise_line_patch(points: F64, width: float, lat: Lattice) -> tuple[int, int, B] | None:
    """``rasterise_line`` over the rows and columns its segments reach only: (first row,
    first column, mask), or None when no segment reaches the lattice. Each segment is
    drawn with the very expressions of the full-lattice rule, into its own box."""
    n = lat.n
    half = width / 2.0
    boxes: list[tuple[int, int, int, int, float, float, float, float]] = []
    for (ax, ay), (bx, by) in itertools.pairwise(points):
        c0 = max(math.floor((min(ax, bx) - half - lat.lo) / lat.m), 0)
        c1 = min(math.ceil((max(ax, bx) + half - lat.lo) / lat.m), n - 1)
        r0 = max(math.floor((min(ay, by) - half - lat.lo) / lat.m), 0)
        r1 = min(math.ceil((max(ay, by) + half - lat.lo) / lat.m), n - 1)
        if c1 < c0 or r1 < r0:
            continue
        boxes.append((r0, r1, c0, c1, ax, ay, bx, by))
    if not boxes:
        return None
    pr0 = min(b[0] for b in boxes)
    pr1 = max(b[1] for b in boxes)
    pc0 = min(b[2] for b in boxes)
    pc1 = max(b[3] for b in boxes)
    out = np.zeros((pr1 - pr0 + 1, pc1 - pc0 + 1), dtype=bool)
    for r0, r1, c0, c1, ax, ay, bx, by in boxes:
        gx, gy = np.meshgrid(lat.x(np.arange(c0, c1 + 1)), lat.y(np.arange(r0, r1 + 1)))
        dx, dy = bx - ax, by - ay
        dd = dx * dx + dy * dy
        t = np.clip(((gx - ax) * dx + (gy - ay) * dy) / dd, 0.0, 1.0) if dd > 0 else 0.0
        dist = np.hypot(gx - (ax + t * dx), gy - (ay + t * dy))
        out[r0 - pr0 : r1 - pr0 + 1, c0 - pc0 : c1 - pc0 + 1] |= dist <= half
    return pr0, pc0, out


# --------------------------------------------------------------------------------------
# 1. Bodies
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class WaterLine:
    """A waterway centreline in local metres."""

    feature_id: str
    kind: str
    name: str | None
    points: F64
    width_m: float | None


@dataclass(frozen=True, eq=False)
class WaterBody:
    id: str
    """``water:`` plus the smallest member feature ID: stable across rebuilds."""
    kind: str
    name: str | None
    feature_ids: tuple[str, ...]
    patch: Patch
    rings: tuple[F64, ...]
    """Local-metre rings of the member polygons (outer and inner; empty for buffered
    centrelines)."""

    @property
    def area_m2(self) -> float:
        return self.patch.area_m2


@dataclass(frozen=True, eq=False)
class WaterBuild:
    lattice: Lattice
    bodies: tuple[WaterBody, ...]
    lines: tuple[WaterLine, ...]
    dropped: tuple[tuple[str, str], ...]
    dry: Patch | None = None
    """Lattice cells inside mapped building outlines (``dry_rings``): the bank grading
    of ``carve_water`` leaves the ground under and beside them as it is."""


def _area_kind(tags: Mapping[str, str]) -> str | None:
    if tags.get("waterway") == "riverbank":
        return "river"
    if tags.get("landuse") in ("reservoir", "basin"):
        return "reservoir" if tags["landuse"] == "reservoir" else "pond"
    if tags.get("natural") != "water":
        return None
    sub = tags.get("water", "lake")
    return {
        "river": "river",
        "oxbow": "lake",
        "canal": "canal",
        "lake": "lake",
        "reservoir": "reservoir",
        "stream": "river",
        "pond": "pond",
        "basin": "pond",
        "wastewater": "pond",
        "lagoon": "lake",
    }.get(sub, "pond")


def _rings_from_ways(ways: list[tuple[str, ...]]) -> tuple[list[tuple[str, ...]], int]:
    """Join ways that share end nodes into closed rings. Returns rings and the number
    of chains that did not close (closed with a straight chord)."""
    pending = [list(w) for w in ways if len(w) >= 2]
    rings: list[tuple[str, ...]] = []
    open_count = 0
    while pending:
        ring = pending.pop(0)
        while ring[0] != ring[-1]:
            for i, w in enumerate(pending):
                if w[0] == ring[-1]:
                    ring += w[1:]
                elif w[-1] == ring[-1]:
                    ring += w[-2::-1]
                elif w[-1] == ring[0]:
                    ring = w[:-1] + ring
                elif w[0] == ring[0]:
                    ring = w[:0:-1] + ring
                else:
                    continue
                pending.pop(i)
                break
            else:
                open_count += 1
                ring = [*ring, ring[0]]
        rings.append(tuple(ring))
    return rings, open_count


Terrain = tuple[NDArray[np.floating], float, tuple[float, float]]
"""A height grid, its spacing and the (x, y) of its first node."""


def valley_width(
    points: F64,
    terrain: Terrain,
    *,
    lo: float = MIN_LINE_WIDTH_M,
    hi: float = DEFAULT_LINE_WIDTH_M["river"],
) -> float | None:
    """The width of the valley floor along a centreline: at cross-sections every
    ``VALLEY_STEP_M``, the ground is walked out from the centreline on both sides until
    it rises ``VALLEY_RISE_M`` over the centre's ground (at most ``hi / 2`` each side);
    the width is the median over the sections, clamped to ``lo .. hi``. ``None`` when no
    section lies on the grid."""
    h = np.asarray(terrain[0], dtype=np.float64)
    spacing, (x0, y0) = float(terrain[1]), terrain[2]
    spec = GridSpec(spacing, float(x0), float(y0), h.shape[0], h.shape[1])
    x1, y1 = x0 + (spec.cols - 1) * spacing, y0 + (spec.rows - 1) * spacing
    p = np.asarray(points, dtype=np.float64)
    if len(p) < 2:
        return None
    seg = np.hypot(*np.diff(p, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    if s[-1] <= 0:
        return None
    at = np.arange(VALLEY_STEP_M / 2, s[-1], VALLEY_STEP_M)
    if at.size == 0:
        at = np.array([s[-1] / 2])
    k = np.clip(np.searchsorted(s, at, side="right") - 1, 0, len(seg) - 1)
    t = (at - s[k]) / np.maximum(seg[k], 1e-9)
    c = p[k] + (p[k + 1] - p[k]) * t[:, None]
    d = (p[k + 1] - p[k]) / np.maximum(seg[k], 1e-9)[:, None]
    nrm = np.column_stack([-d[:, 1], d[:, 0]])
    offs = np.arange(VALLEY_PROBE_M, hi / 2 + 1e-9, VALLEY_PROBE_M)
    margin = hi / 2 + spacing
    ok = (c[:, 0] > x0 + margin) & (c[:, 0] < x1 - margin)
    ok &= (c[:, 1] > y0 + margin) & (c[:, 1] < y1 - margin)
    if not ok.any():
        return None
    c, nrm = c[ok], nrm[ok]
    zc = sample_bilinear(h, spec, c[:, 0].copy(), c[:, 1].copy())
    width = np.zeros(len(c))
    for side in (1.0, -1.0):
        q = c[:, None, :] + side * offs[None, :, None] * nrm[:, None, :]
        z = sample_bilinear(h, spec, q[..., 0].ravel(), q[..., 1].ravel()).reshape(q.shape[:2])
        high = z > zc[:, None] + VALLEY_RISE_M
        first = np.where(high.any(axis=1), np.argmax(high, axis=1), len(offs))
        # The floor reaches halfway to the first probe that rises out of it.
        width += np.where(first > 0, offs[np.maximum(first - 1, 0)], 0.0) + VALLEY_PROBE_M / 2
    return float(np.clip(np.median(width), lo, hi))


def build_water_bodies(
    raw: RawWater,
    frame: LocalFrame,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    *,
    min_area_m2: float = MIN_BODY_AREA_M2,
    dry_rings: Sequence[F64] = (),
    terrain: Terrain | None = None,
    sea: Sequence[F64] = (),
) -> WaterBuild:
    """See the module docstring, step 1. ``sea``: the rings of the sea (outer and inner,
    an even-odd fill; ``saearth.fetch.sea``), one water body of kind ``sea`` that every
    mapped water area overlapping it joins. ``dry_rings``: outlines of mapped buildings. A
    river buffered from its centreline is a guess of its width, so it never covers a
    mapped building (docs/spikes/46); mapped water areas are kept as mapped.
    ``terrain``: the elevation grid (before grading); with it a river with no width tag
    is buffered to its valley floor (``valley_width``) instead of the default."""
    lat = Lattice(extent[0], extent[1])
    dry = rasterise_rings_each(dry_rings, lat) if dry_rings else None
    n = lat.n
    projected: dict[str, tuple[float, float]] = {}

    def xy(refs: Sequence[str]) -> F64 | None:
        pts = []
        for ref in refs:
            if ref not in raw.nodes:
                return None
            if ref not in projected:
                projected[ref] = frame.to_local(*raw.nodes[ref])
            pts.append(projected[ref])
        return np.asarray(pts, dtype=np.float64)

    dropped: list[tuple[str, str]] = []
    polygons: list[tuple[str, str, str | None, list[F64]]] = []
    ways = {w.feature_id: w for w in raw.ways}
    for rel in raw.relations:
        tags = rel.tag_map()
        kind = _area_kind(tags)
        if kind is None or tags.get("type") != "multipolygon":
            continue
        if tags.get("intermittent") == "yes":
            dropped.append((rel.feature_id, "intermittent"))
            continue
        rings_xy: list[F64] = []
        opened = 0
        for role in ("outer", "inner"):
            member_ways = [
                ways[m.ref].node_refs
                for m in rel.members
                if m.kind == "way" and m.ref in ways and (m.role or "outer") == role
            ]
            rings, open_count = _rings_from_ways(member_ways)
            opened += open_count
            for ring in rings:
                pts = xy(ring)
                if pts is not None:
                    rings_xy.append(pts)
        if opened:
            dropped.append((rel.feature_id, f"{opened} ring(s) did not close; closed straight"))
        polygons.append((rel.feature_id, kind, tags.get("name"), rings_xy))
    lines: list[WaterLine] = []
    for way in raw.ways:
        tags = way.tag_map()
        kind = _area_kind(tags)
        refs = way.node_refs
        if kind is not None and len(refs) >= 4 and refs[0] == refs[-1]:
            if tags.get("intermittent") == "yes":
                dropped.append((way.feature_id, "intermittent"))
                continue
            pts = xy(refs)
            if pts is not None:
                polygons.append((way.feature_id, kind, tags.get("name"), [pts]))
        elif tags.get("waterway") in ("river", "canal", "stream") and tags.get("tunnel") is None:
            pts = xy(refs)
            if pts is None or len(pts) < 2:
                continue
            width = None
            text = tags.get("width", "").split(";")[0].strip().removesuffix("m").strip()
            try:
                width = float(text) if text else None
            except ValueError:
                width = None
            lines.append(WaterLine(way.feature_id, tags["waterway"], tags.get("name"), pts, width))
    if sea:
        polygons.append((SEA_ID, "sea", None, [np.asarray(r, dtype=np.float64) for r in sea]))

    # Paint polygons; overlapping ones merge (union-find), touching ones do not.
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.get(x, x) != x:
            x = parent[x]
        return x

    label = np.full((n, n), -1, dtype=np.int32)
    info = sorted(polygons, key=lambda p: p[0])
    masks: list[B] = []
    for k, (fid, _, _, poly_rings) in enumerate(info):
        mask = rasterise_rings(poly_rings, lat)
        masks.append(mask)
        if not mask.any():
            continue
        for other in np.unique(label[mask & (label >= 0)]):
            a, b = find(fid), find(info[int(other)][0])
            if a != b:
                parent[max(a, b)] = min(a, b)
        label[mask & (label < 0)] = k
    # Centreline-only rivers and canals: buffer them where no area covers them.
    for line in sorted(lines, key=lambda w: w.feature_id):
        width = line.width_m or DEFAULT_LINE_WIDTH_M[line.kind]
        if line.width_m is None and line.kind == "river" and terrain is not None:
            width = valley_width(line.points, terrain) or width
        mask = rasterise_line(line.points, width, lat)
        if dry is not None:
            mask &= ~dry
        if not mask.any():
            continue
        covered = float((mask & (label >= 0)).sum()) / float(mask.sum())
        if covered > 0.5:
            continue
        if width < MIN_LINE_WIDTH_M:
            dropped.append((line.feature_id, f"{line.kind} centreline {width:.1f} m wide"))
            continue
        k = len(info)
        info.append((line.feature_id, line.kind, line.name, []))
        masks.append(mask)
        label[mask & (label < 0)] = k

    groups: dict[str, list[int]] = {}
    for k, (fid, _, _, _) in enumerate(info):
        if masks[k].any():
            groups.setdefault(find(fid), []).append(k)
    bodies: list[WaterBody] = []
    for root in sorted(groups):
        members = groups[root]
        full = np.zeros((n, n), dtype=bool)
        for k in members:
            full |= label == k
        kinds = [info[k][1] for k in members]
        kind = min(kinds, key=KIND_PRIORITY.index)
        names = sorted({name for k in members if (name := info[k][2])})
        patch = _crop(full)
        body = WaterBody(
            id=f"water:{root}",
            kind=kind,
            name=names[0] if names else None,
            feature_ids=tuple(sorted(info[k][0] for k in members)),
            patch=patch,
            rings=tuple(r for k in members for r in info[k][3]),
        )
        if body.area_m2 < min_area_m2:
            dropped.append((body.id, f"{body.area_m2:.0f} m2 is below {min_area_m2:.0f} m2"))
            continue
        bodies.append(body)
    return WaterBuild(
        lat,
        tuple(bodies),
        tuple(lines),
        tuple(sorted(dropped)),
        dry=_crop(dry) if dry is not None and dry.any() else None,
    )


# --------------------------------------------------------------------------------------
# 2. Levels
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class WaterRegion:
    """One flat water surface: a whole body or one reach of a river."""

    body_id: str
    reach: int
    kind: str
    level_m: float
    """Real elevation (the caller subtracts the datum)."""
    patch: Patch
    chainage: tuple[float, float] | None = None
    samples: int = 0
    spread_m: float = 0.0
    """p90 - p10 of the samples used, a quality hint."""


@dataclass(frozen=True, eq=False)
class ReachRamp:
    """A rapid where two reaches of one river meet (``estimate_levels``): a band of the
    lower reach's cells, ``lo_m`` to ``hi_m`` along x (``axis`` 0) or y (1), whose
    surface falls linearly from the upper level to the lower one. Its edges are lattice
    lines, so its rectangles are quads with two corners at each level and meet the two
    level planes edge to edge (``cover_water``)."""

    body_id: str
    upper: int
    """Reach number of the upper reach."""
    lower: int
    """Reach number of the lower reach (the band's cells are in it)."""
    axis: int
    lo_m: float
    hi_m: float
    z_lo_m: float
    """Surface at ``lo_m`` (real metres)."""
    z_hi_m: float
    patch: Patch

    @property
    def name(self) -> str:
        return f"{self.body_id}#{self.upper}>{self.lower}"

    def z_at(self, x: F64, y: F64) -> F64:
        c = np.asarray(x if self.axis == 0 else y, dtype=np.float64)
        t = np.clip((c - self.lo_m) / (self.hi_m - self.lo_m), 0.0, 1.0)
        out: F64 = self.z_lo_m + (self.z_hi_m - self.z_lo_m) * t
        return out


@dataclass(frozen=True, eq=False)
class WaterLevels:
    build: WaterBuild
    regions: tuple[WaterRegion, ...]
    profiles: Mapping[str, tuple[F64, F64, F64]] = field(default_factory=dict)
    """Body ID -> (bin chainage, bin level, level profile) for rivers: the profile is
    the running minimum downstream of the bin levels capped by their edge ground."""
    ramps: tuple[ReachRamp, ...] = ()
    """The rapids between reaches of one river (``RAMP_GRADE``)."""
    ramp_notes: tuple[str, ...] = ()
    """Reach joints left without a rapid, each with the reason."""


def _grid_nodes_in(patch: Patch, lat: Lattice, spec: GridSpec) -> tuple[F64, F64, B]:
    """Grid nodes whose lattice cell is in the patch: x, y and an 'interior' flag
    (all four grid neighbours also in the patch)."""
    h, w = patch.mask.shape
    if h == 0:
        return np.zeros(0), np.zeros(0), np.zeros(0, dtype=bool)
    x_lo = lat.lo + patch.c0 * lat.m
    y_lo = lat.lo + patch.r0 * lat.m
    c0 = math.ceil((x_lo - spec.x0) / spec.spacing)
    c1 = math.floor((x_lo + w * lat.m - spec.x0) / spec.spacing)
    r0 = math.ceil((y_lo - spec.y0) / spec.spacing)
    r1 = math.floor((y_lo + h * lat.m - spec.y0) / spec.spacing)
    cols = np.arange(max(c0, 0), min(c1, spec.cols - 1) + 1)
    rows = np.arange(max(r0, 0), min(r1, spec.rows - 1) + 1)
    gx, gy = np.meshgrid(spec.x0 + cols * spec.spacing, spec.y0 + rows * spec.spacing)

    def inside(x: F64, y: F64) -> B:
        cc = np.floor((x - lat.lo) / lat.m).astype(np.int64) - patch.c0
        rr = np.floor((y - lat.lo) / lat.m).astype(np.int64) - patch.r0
        ok = (cc >= 0) & (cc < w) & (rr >= 0) & (rr < h)
        out = np.zeros(x.shape, dtype=bool)
        out[ok] = patch.mask[rr[ok], cc[ok]]
        return out

    x, y = gx.ravel(), gy.ravel()
    ins = inside(x, y)
    s = spec.spacing
    interior = ins & inside(x + s, y) & inside(x - s, y) & inside(x, y + s) & inside(x, y - s)
    return x[ins], y[ins], interior[ins]


def _stem(body: WaterBody, lines: Sequence[WaterLine], lat: Lattice) -> F64 | None:
    """The longest chain of same-named centreline ways through the body."""
    mask = body.patch.full(lat.n)
    cand = []
    for line in lines:
        if line.kind not in ("river", "canal") or (body.name and line.name != body.name):
            continue
        cc = np.floor((line.points[:, 0] - lat.lo) / lat.m).astype(np.int64)
        rr = np.floor((line.points[:, 1] - lat.lo) / lat.m).astype(np.int64)
        ok = (cc >= 0) & (cc < lat.n) & (rr >= 0) & (rr < lat.n)
        if ok.any() and mask[rr[ok], cc[ok]].mean() > 0.3:
            cand.append(line)
    if not cand:
        return None

    # Join pieces end to end, longest path by repeated farthest search.
    def key(p: F64) -> tuple[int, int]:
        return (round(float(p[0]) * 100), round(float(p[1]) * 100))

    adj: dict[tuple[int, int], list[tuple[tuple[int, int], WaterLine, bool]]] = {}
    for line in sorted(cand, key=lambda w: w.feature_id):
        a, b = key(line.points[0]), key(line.points[-1])
        adj.setdefault(a, []).append((b, line, True))
        adj.setdefault(b, []).append((a, line, False))

    def farthest(start: tuple[int, int]) -> tuple[tuple[int, int], list[tuple[WaterLine, bool]]]:
        best: dict[tuple[int, int], tuple[float, list[tuple[WaterLine, bool]]]] = {start: (0.0, [])}
        frontier = [start]
        while frontier:
            nxt = []
            for node in sorted(frontier):
                dist, path = best[node]
                for other, line, fwd in adj.get(node, []):
                    if any(line is p[0] for p in path):
                        continue
                    length = float(np.hypot(*np.diff(line.points, axis=0).T).sum())
                    if other not in best or best[other][0] < dist + length:
                        best[other] = (dist + length, [*path, (line, fwd)])
                        nxt.append(other)
            frontier = nxt
        end = max(best, key=lambda k: (best[k][0], k))
        return end, best[end][1]

    def path_length(path: list[tuple[WaterLine, bool]]) -> float:
        return sum(float(np.hypot(*np.diff(line.points, axis=0).T).sum()) for line, _ in path)

    # The candidates need not be one chain: a short unnamed side arm and the river's
    # own centreline do not touch. Each connected group gets its longest path and the
    # longest of those is the stem (a search from one fixed end point would keep
    # whichever group holds that point: at Durango a 182 m arm, which put the whole
    # river on one level over about 35 m of fall).
    path: list[tuple[WaterLine, bool]] = []
    best_len = 0.0
    seen: set[tuple[int, int]] = set()
    for start in sorted(adj):
        if start in seen:
            continue
        group = {start}
        todo = [start]
        while todo:
            node = todo.pop()
            for other, _, _ in adj[node]:
                if other not in group:
                    group.add(other)
                    todo.append(other)
        seen |= group
        end, _ = farthest(start)
        _, here = farthest(end)
        length = path_length(here)
        if here and length > best_len + 1e-9:
            path, best_len = here, length
    if not path:
        return None
    parts = [(line.points if fwd else line.points[::-1]) for line, fwd in path]
    return np.concatenate([parts[0], *[p[1:] for p in parts[1:]]])


def _chainage(stem: F64, x: F64, y: F64) -> F64:
    """Arc length of the nearest stem point for each (x, y)."""
    a, b = stem[:-1], stem[1:]
    d = b - a
    seg = np.hypot(d[:, 0], d[:, 1])
    s0 = np.concatenate([[0.0], np.cumsum(seg)[:-1]])
    out = np.empty(x.size)
    for i in range(0, x.size, 4096):
        px, py = x[i : i + 4096, None], y[i : i + 4096, None]
        dd = np.maximum(seg * seg, 1e-12)
        t = np.clip(((px - a[:, 0]) * d[:, 0] + (py - a[:, 1]) * d[:, 1]) / dd, 0.0, 1.0)
        dist = np.hypot(px - (a[:, 0] + t * d[:, 0]), py - (a[:, 1] + t * d[:, 1]))
        k = np.argmin(dist, axis=1)
        out[i : i + 4096] = s0[k] + t[np.arange(k.size), k] * seg[k]
    return out


def _plateau(z: F64) -> float | None:
    """The dominant flattened value, when one holds at least ``FLAT_SHARE`` of samples."""
    keys = np.round(z / FLAT_BIN_M).astype(np.int64)
    values, counts = np.unique(keys, return_counts=True)
    k = int(np.argmax(counts))
    if counts[k] < FLAT_SHARE * z.size:
        return None
    return float(np.median(z[keys == values[k]]))


def _running_min(values: F64) -> F64:
    """The lower envelope downstream: each value is the lowest of itself and all before
    it. Unlike a fitted mean it never stands above any value (docs/spikes/52 and 54: an
    isotonic fit averaged a dip and the bump after it into a level 6 m above the dip)."""
    return np.minimum.accumulate(np.asarray(values, dtype=np.float64))


def _edge_ring(body: WaterBody, lat: Lattice, wet: B) -> tuple[F64, F64]:
    """Lattice cell centres just outside the body (``EDGE_RING_M``), not in any water."""
    pad = math.ceil(EDGE_RING_M[1] / lat.m) + 1
    h, w = body.patch.mask.shape
    r0, c0 = body.patch.r0 - pad, body.patch.c0 - pad
    m = np.zeros((h + 2 * pad, w + 2 * pad), dtype=bool)
    m[pad : pad + h, pad : pad + w] = body.patch.mask
    outer = dilate(m, math.ceil(EDGE_RING_M[1] / lat.m))
    inner = dilate(m, max(math.floor(EDGE_RING_M[0] / lat.m), 0))
    ring = outer & ~inner
    rr, cc = np.nonzero(ring)
    rr, cc = rr + r0, cc + c0
    ok = (rr >= 0) & (rr < lat.n) & (cc >= 0) & (cc < lat.n)
    rr, cc = rr[ok], cc[ok]
    dry = ~wet[rr, cc]
    return lat.x(cc[dry]), lat.y(rr[dry])


def _edge_cap(z: F64) -> float:
    """The highest level the water may have over this edge ground."""
    return float(np.percentile(z, EDGE_PERCENTILE)) + LIP_RANGE_M


def _stem_point(stem: F64, s: float) -> F64:
    """The point at arc length ``s`` along the stem (clamped to its ends)."""
    seg = np.hypot(*np.diff(stem, axis=0).T)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    s = min(max(s, 0.0), float(cum[-1]))
    k = int(np.clip(np.searchsorted(cum, s, side="right") - 1, 0, seg.size - 1))
    t = (s - cum[k]) / max(float(seg[k]), 1e-9)
    out: F64 = stem[k] + t * (stem[k + 1] - stem[k])
    return out


RAMP_TANGENT_M = 15.0
"""The flow direction at a joint is taken over this much stem on either side."""


def _joint_ramp(
    body: WaterBody,
    stem: F64,
    s_cut: float,
    downstream: bool,
    piece: NDArray[np.int32],
    up: int,
    dn: int,
    lv_up: float,
    lv_dn: float,
    taken: B,
    lat: Lattice,
) -> tuple[NDArray[np.int32], B, int, float, float, bool] | str:
    """The rapid at one reach joint (``RAMP_GRADE``), or why there is none.

    The flow at the joint (the stem over ``RAMP_TANGENT_M`` either side of the cut, in
    the downstream direction) picks the lattice axis it is closer to. Near the joint
    (the two reaches' cells within ``1.5`` mean widths plus the rapid's length of the
    stem point at the cut, ``taken`` cells of earlier rapids left alone) the cells are
    split on that axis instead of by chainage: upstream of the band to the upper reach,
    the band and beyond it to the lower one. ``piece`` (body patch shape, the piece of
    each cell) is not changed; the new one is returned with the band, the axis, the
    band's coordinates and whether the upstream side is the low coordinate side. No
    rapid when the split would leave the two reaches touching outside the band (a bend
    at the joint) or either reach without cells near it."""
    a = _stem_point(stem, s_cut - RAMP_TANGENT_M)
    b = _stem_point(stem, s_cut + RAMP_TANGENT_M)
    t = (b - a) if downstream else (a - b)
    if float(np.hypot(*t)) < 1e-6:
        return "no flow direction at the joint"
    axis = 0 if abs(float(t[0])) >= abs(float(t[1])) else 1
    up_low = float(t[axis]) > 0  # the flow runs towards higher coordinates
    fall = max(lv_up - lv_dn, 0.0)
    length = min(max(fall / RAMP_GRADE, RAMP_MIN_M), RAMP_MAX_M)
    length = lat.m * math.ceil(length / lat.m - 1e-9)
    centre = _stem_point(stem, s_cut)
    lo = lat.lo + lat.m * round((float(centre[axis]) - length / 2 - lat.lo) / lat.m)
    hi = lo + length
    h, w = piece.shape
    cy, cx = np.meshgrid(
        lat.y(np.arange(h) + body.patch.r0), lat.x(np.arange(w) + body.patch.c0), indexing="ij"
    )
    pair = ((piece == up) | (piece == dn)) & ~taken
    width = _mean_width(pair, lat)
    reach = 1.5 * width + length
    near = pair & (np.hypot(cx - centre[0], cy - centre[1]) <= reach)
    coord = cx if axis == 0 else cy
    band = near & (coord >= lo) & (coord < hi)
    if not band.any():
        return "no water in the band"
    upstream = (coord < lo) if up_low else (coord >= hi)
    out = piece.copy()
    out[near] = dn
    out[near & upstream] = up
    is_up = out == up
    rest = (out == dn) & ~band
    pad_up = np.pad(is_up, 1)
    touching = rest & (pad_up[:-2, 1:-1] | pad_up[2:, 1:-1] | pad_up[1:-1, :-2] | pad_up[1:-1, 2:])
    if touching.any():
        return "the reaches meet outside the rapid (a bend at the joint)"
    if not is_up.any() or not rest.any():
        return "a reach has no water beside the rapid"
    return out, band, axis, float(lo), float(hi), up_low


def estimate_levels(
    build: WaterBuild,
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    *,
    percentile: float = LEVEL_PERCENTILE,
    step_m: float = REACH_STEP_M,
    body_steps: Mapping[str, float] | None = None,
) -> WaterLevels:
    """Water levels from the elevation data (which records the water surface).

    Samples are the height-grid nodes inside each body, interior ones (all four grid
    neighbours also in the water) when there are at least five, so banks and bank trees
    do not count. A lake or pond gets its flattened plateau when the data has one
    (``FLAT_SHARE``), else the ``percentile`` of them. A river (or canal) is
    measured along its centreline (the longest chain of same-named waterway ways, else
    the body's principal axis): samples go into ``REACH_BIN_M`` bins by chainage, each
    bin gets the ``percentile``, the bin profile is made non-increasing downstream
    (the running minimum, below; downstream is the direction the profile falls), and a new
    reach starts wherever the profile has fallen more than ``step_m`` below the first
    bin of the current reach. Each reach is flat at the lowest level it spans.
    ``body_steps`` gives a river or canal body that is not narrow a step of its own in
    place of ``step_m`` (``fit_water``: fewer reaches where the stock limits cannot draw
    them all).

    No water stands above the ground (docs/spikes/54): a bin's value is capped at
    ``LIP_RANGE_M`` over the ground just outside the body there (``EDGE_PERCENTILE`` of
    the ``EDGE_RING_M`` ring; a lake or pond over its whole ring), and the profile is the
    running minimum downstream (the lower envelope), not a fitted mean, so a reach never
    stands above the data at any of its bins. Where the data rises again downstream
    (a culvert embankment, a wooded bank read as canopy) the water stays at the lower
    level and the carve leaves the higher ground dry.

    Where two reaches of a river that is not narrow meet, the water falls from one level
    to the next on a rapid (``_joint_ramp``, ``RAMP_GRADE``): near the joint the cells
    are split on a lattice line across the flow instead of by chainage, with a band of
    the lower reach's cells between whose surface falls linearly along that axis. The
    carve cuts the ground under it and the cover draws it with sloped quads that meet
    both level planes edge to edge, so no dry ground crosses the channel. A joint where
    that split would leave the two reaches touching (a bend) keeps the chainage split
    and the sill (``WaterLevels.ramp_notes``).
    """
    h = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(float(spacing), float(origin[0]), float(origin[1]), h.shape[0], h.shape[1])
    lat = build.lattice
    regions: list[WaterRegion] = []
    profiles: dict[str, tuple[F64, F64, F64]] = {}
    ramps: list[ReachRamp] = []
    ramp_notes: list[str] = []
    wet = np.zeros((lat.n, lat.n), dtype=bool)
    for body in build.bodies:
        ph, pw = body.patch.mask.shape
        wet[body.patch.r0 : body.patch.r0 + ph, body.patch.c0 : body.patch.c0 + pw] |= (
            body.patch.mask
        )
    for body in build.bodies:
        if body.kind == "sea":
            regions.append(WaterRegion(body.id, 0, "sea", SEA_LEVEL_M, body.patch))
            continue
        ex, ey = _edge_ring(body, lat, wet)
        inside_grid = (ex >= spec.x0) & (ey >= spec.y0)
        inside_grid &= ex <= spec.x0 + (spec.cols - 1) * spec.spacing
        inside_grid &= ey <= spec.y0 + (spec.rows - 1) * spec.spacing
        ex, ey = ex[inside_grid], ey[inside_grid]
        ez = sample_bilinear(h, spec, ex, ey) if ex.size else np.zeros(0)
        x, y, interior = _grid_nodes_in(body.patch, lat, spec)
        # Interior nodes only when there are enough of them: a narrow river (a
        # centreline buffered to a few cells) has almost no interior node, and a few
        # samples would give it one flat level over its whole fall.
        enough = MIN_RIVER_SAMPLES if body.kind in ("river", "canal") else 5
        if interior.sum() >= enough:
            x, y = x[interior], y[interior]
        if x.size == 0:
            rr, cc = np.nonzero(body.patch.mask)
            x, y = lat.x(cc + body.patch.c0), lat.y(rr + body.patch.r0)
        z = sample_bilinear(h, spec, x, y)
        level = float(np.percentile(z, percentile))
        if body.kind in ("lake", "reservoir", "pond") and z.size >= 20:
            plateau = _plateau(z)
            if plateau is not None:
                level = plateau
        if ez.size >= 5:
            level = min(level, _edge_cap(ez))
        flat = WaterRegion(
            body.id,
            0,
            body.kind,
            level,
            body.patch,
            samples=int(z.size),
            spread_m=float(np.percentile(z, 90) - np.percentile(z, 10)),
        )
        if body.kind not in ("river", "canal") or z.size < 20:
            regions.append(flat)
            continue
        stem = _stem(body, build.lines, lat)
        if stem is None:
            pts = np.column_stack([x, y])
            centre = pts.mean(axis=0)
            _, _, vt = np.linalg.svd(pts - centre, full_matrices=False)
            axis = vt[0] if vt[0][0] >= 0 else -vt[0]
            span = (pts - centre) @ axis
            stem = np.stack([centre + axis * (span.min() - 1), centre + axis * (span.max() + 1)])
        s = _chainage(stem, x, y)
        # Where the grid nodes leave a stretch without samples (a channel narrower than
        # the terrain grid), the water's own lattice cells along it stand in, so the
        # profile follows the fall there too (docs/spikes/46).
        narrow = _mean_width(body.patch.mask, lat) < CHANNEL_WIDTH_M
        body_step = (body_steps or {}).get(body.id, step_m)
        lr, lc = np.nonzero(body.patch.mask)
        lx, ly = lat.x(lc + body.patch.c0), lat.y(lr + body.patch.r0)
        ls = _chainage(stem, lx, ly)
        lo_s, hi_s = min(float(s.min()), float(ls.min())), max(float(s.max()), float(ls.max()))
        edges = np.arange(lo_s, hi_s + REACH_BIN_M, REACH_BIN_M)
        idx = np.clip(np.searchsorted(edges, s, side="right") - 1, 0, edges.size - 1)
        lidx = np.clip(np.searchsorted(edges, ls, side="right") - 1, 0, edges.size - 1)
        bins = []
        for k in range(edges.size):
            zz = z[idx == k]
            if zz.size < 3 and narrow:
                cells = np.nonzero(lidx == k)[0]
                if cells.size >= 3:
                    zz = sample_bilinear(h, spec, lx[cells], ly[cells])
            if zz.size >= 3:
                bins.append(
                    (
                        float(edges[k] + REACH_BIN_M / 2),
                        float(np.percentile(zz, percentile)),
                        zz.size,
                    )
                )
        if len(bins) < 2:
            regions.append(flat)
            continue
        bc = np.array([b[0] for b in bins])
        bl = np.array([b[1] for b in bins])
        downstream = np.polyfit(bc, bl, 1)[0] <= 0
        order = np.argsort(bc) if downstream else np.argsort(-bc)
        # The ground beside each bin caps it (no sheet over lower ground at its edge).
        capped = bl.copy()
        if ez.size:
            es = _chainage(stem, ex, ey)
            eidx = np.clip(np.searchsorted(edges, es, side="right") - 1, 0, edges.size - 1)
            centre_bin = np.clip(
                np.searchsorted(edges, bc - REACH_BIN_M / 2, side="right") - 1, 0, edges.size - 1
            )
            for j, kb in enumerate(centre_bin):
                ring_z = ez[eidx == kb]
                if ring_z.size >= 5:
                    capped[j] = min(capped[j], _edge_cap(ring_z))
        iso = np.empty_like(bl)
        iso[order] = _running_min(capped[order])
        profiles[body.id] = (bc, bl, iso)
        # Reaches in downstream order.
        cuts: list[float] = []
        reach_levels: list[float] = []
        ref = iso[order[0]]
        low = ref
        for prev, k in itertools.pairwise(order):
            # A bin lowered by the ground at its edge starts a reach of its own, so the
            # water upstream keeps its own level instead of sinking to the low bank.
            capped_here = capped[k] < bl[k] - SILL_M and ref - iso[k] > SILL_M
            if capped_here or ref - iso[k] > (NARROW_STEP_M if narrow else body_step):
                cuts.append((bc[prev] + bc[k]) / 2)
                reach_levels.append(low)
                ref = iso[k]
            low = iso[k]
        reach_levels.append(low)
        if not cuts:
            regions.append(
                replace(flat, level_m=float(low), chainage=(float(s.min()), float(s.max())))
            )
            continue
        # Split the body's cells by their chainage.
        rr, cc = np.nonzero(body.patch.mask)
        cs = _chainage(stem, lat.x(cc + body.patch.c0), lat.y(rr + body.patch.r0))
        bounds = [-math.inf, *sorted(cuts), math.inf]
        levels_by_bound = reach_levels if downstream else reach_levels[::-1]
        piece = np.full(body.patch.mask.shape, -1, dtype=np.int32)
        for k in range(len(bounds) - 1):
            sel = (cs >= bounds[k]) & (cs < bounds[k + 1])
            piece[rr[sel], cc[sel]] = k
        # Rapids where the reaches meet (``RAMP_GRADE``): each joint's cells are split
        # on a lattice line across the flow, with a band between that falls from one
        # level to the next. A narrow river's steps are its channel's (``channelbank``).
        if not narrow:
            band_any = np.zeros(body.patch.mask.shape, dtype=bool)
            for k in range(1, len(bounds) - 1):
                up, dn = (k - 1, k) if downstream else (k, k - 1)
                lv_up, lv_dn = float(levels_by_bound[up]), float(levels_by_bound[dn])
                made = _joint_ramp(
                    body,
                    stem,
                    float(bounds[k]),
                    downstream,
                    piece,
                    up,
                    dn,
                    lv_up,
                    lv_dn,
                    band_any,
                    lat,
                )
                up_no = up if downstream else len(bounds) - 2 - up
                dn_no = dn if downstream else len(bounds) - 2 - dn
                if isinstance(made, str):
                    ramp_notes.append(f"{body.id}#{up_no}>{dn_no}: {made}")
                    continue
                piece, band, axis, lo, hi, up_low = made
                band_any |= band
                z_lo, z_hi = (lv_up, lv_dn) if up_low else (lv_dn, lv_up)
                ramps.append(
                    ReachRamp(
                        body.id,
                        up_no,
                        dn_no,
                        axis,
                        lo,
                        hi,
                        z_lo,
                        z_hi,
                        _crop(Patch(body.patch.r0, body.patch.c0, band).full(lat.n)),
                    )
                )
        for k in range(len(bounds) - 1):
            sel = piece[rr, cc] == k
            if not sel.any():
                continue
            mask = np.zeros_like(body.patch.mask)
            mask[rr[sel], cc[sel]] = True
            sub = _crop(Patch(body.patch.r0, body.patch.c0, mask).full(lat.n))
            reach_no = k if downstream else len(bounds) - 2 - k
            in_reach = (s >= bounds[k]) & (s < bounds[k + 1])
            zz = z[in_reach] if in_reach.any() else z
            regions.append(
                WaterRegion(
                    body.id,
                    reach_no,
                    body.kind,
                    float(levels_by_bound[k]),
                    sub,
                    chainage=(float(max(bounds[k], s.min())), float(min(bounds[k + 1], s.max()))),
                    samples=int(zz.size),
                    spread_m=float(np.percentile(zz, 90) - np.percentile(zz, 10)),
                )
            )
    regions = _snap_to_sea(regions, lat)
    regions.sort(key=lambda r: (r.body_id, r.reach))
    # A reach snapped to the sea takes its rapid's end with it.
    level_of = {(r.body_id, r.reach): r.level_m for r in regions}
    for i, m in enumerate(ramps):
        up_low = m.z_lo_m >= m.z_hi_m
        lv_up, lv_dn = level_of[(m.body_id, m.upper)], level_of[(m.body_id, m.lower)]
        ramps[i] = replace(m, z_lo_m=lv_up if up_low else lv_dn, z_hi_m=lv_dn if up_low else lv_up)
    ramps.sort(key=lambda m: (m.body_id, m.upper))
    return WaterLevels(build, tuple(regions), profiles, tuple(ramps), tuple(ramp_notes))


def _snap_to_sea(regions: list[WaterRegion], lat: Lattice) -> list[WaterRegion]:
    """Regions that touch the sea and stand within ``SEA_SNAP_M`` of its level take it
    (``SEA_SNAP_M``)."""
    seas = [r for r in regions if r.kind == "sea"]
    if not seas:
        return regions
    sea = np.zeros((lat.n, lat.n), dtype=bool)
    for r in seas:
        sea |= r.patch.full(lat.n)
    near = dilate(sea, 1)
    out = []
    for r in regions:
        if r.kind != "sea" and abs(r.level_m - SEA_LEVEL_M) <= SEA_SNAP_M:
            p = r.patch
            h, w = p.mask.shape
            if (near[p.r0 : p.r0 + h, p.c0 : p.c0 + w] & p.mask).any():
                r = replace(r, level_m=SEA_LEVEL_M)
        out.append(r)
    return out


# --------------------------------------------------------------------------------------
# 4. Carving
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SlipwayRamp:
    """A slipway road graded into the water (``carve_water``)."""

    edge_id: str
    at_end: bool
    """The water end is the edge's end (else its start)."""
    region: int
    """Index of the water region it runs into."""
    level_m: float
    end_z: float
    """Road height at the water end, after grading."""
    lowered_m: float
    """How far the water end came down."""
    grade: float
    """Grade of the ramp above the waterline."""
    wet_m: float
    """Length of the ramp under the surface."""
    before: EdgeProfile | None = field(default=None, compare=False, repr=False)
    """The road's profile before it was graded into the water (``carve_water``)."""
    water_node: str = field(default="", compare=False)
    """The road node at the water end."""
    node_z: float | None = field(default=None, compare=False)
    """That node's height before (None: the grade had none)."""
    nodes: tuple[int, ...] = field(default=(), compare=False, repr=False)
    """Grid nodes (flat indices) the ramp sank."""
    sunk_from: tuple[float, ...] = field(default=(), compare=False, repr=False)
    """Their heights before it sank them (carved and lipped), in ``nodes`` order."""

    @property
    def under_m(self) -> float:
        """Depth of the water over the ramp's end (negative: it ends dry)."""
        return self.level_m - self.end_z


@dataclass(frozen=True, eq=False)
class WaterCarve:
    levels: WaterLevels
    grade: GradeResult
    """The road grade result with ``heights`` carved: hand this to build_road_meshes."""
    bed: NDArray[np.bool_]
    """Grid nodes that are water bed (carved, or already under the level inside water)."""
    depth: NDArray[np.float64]
    """Water depth at each grid node (0 on land)."""
    road_dry: Patch
    """Lattice cells under roads that are not bridges: never water."""
    road_level: NDArray[np.float64]
    """Road surface height on those cells (NaN elsewhere), full lattice."""
    roads_in_water: tuple[str, ...]
    """Vehicle edges that are not bridges or tunnels but cross mapped water."""
    protected_nodes: int
    node_region: NDArray[np.int32]
    """Region index of each grid node inside water (-1 on land)."""
    before: NDArray[np.float32]
    """The road-graded heights before carving."""
    road_nodes: NDArray[np.bool_]
    """Grid nodes in the core of a road that is not a bridge (never moved here)."""
    levels_at_nodes: NDArray[np.float64]
    """Water level at each grid node inside water (-inf on land)."""
    lip_nodes: int = 0
    """Land nodes raised into the bank lip."""
    bank_nodes: int = 0
    """Land nodes lowered to grade a river's bank back (``BANK_GRADE``)."""
    bank_region: NDArray[np.int32] | None = None
    """Per node: the region whose bank it was lowered for, -1 elsewhere (a region the
    stock limits leave out gets its bank back, ``cover_water``)."""
    slipways: tuple[SlipwayRamp, ...] = ()
    """Mapped slipways graded down into the water (their profiles in ``grade``)."""
    slipway_notes: tuple[str, ...] = ()
    """Mapped slipways left as they were, each with the reason."""
    creek_regions: frozenset[int] = frozenset()
    """Regions narrower than ``CREEK_WIDTH_M``: never water, their bed is ground."""
    channel_regions: frozenset[int] = frozenset()
    """Narrow regions (under ``CHANNEL_WIDTH_M``) at least ``CREEK_WIDTH_M`` wide: a cut
    channel of water (``_band``)."""
    outline_stats: Any = None
    """What the channels' outline cleaning removed (``channelbank.OutlineStats``)."""
    creek_beds: Mapping[int, CreekBed] = field(default_factory=dict)
    """Every narrow region's creek bed: carved here for the creeks, and by
    ``cover_water`` for a channel the stock limits leave out."""
    creek_cells: NDArray[np.bool_] | None = None
    """Terrain cells (node grid shape minus one) drawn as creek bed."""
    channel_cut: Any = None
    """The channels' ground as a surface (``channelbank.ChannelCut``), or None."""


@dataclass(frozen=True, eq=False)
class CreekBed:
    """A creek's bed in the ground (``_creek_bed``): grid nodes (flat indices) and the
    height each is lowered to at most, and the terrain cells (flat indices of the cell
    grid) its look covers."""

    nodes: NDArray[np.int64]
    z: F64
    cells: NDArray[np.int64]


def _region_lookup(levels: WaterLevels) -> tuple[NDArray[np.int32], F64]:
    n = levels.build.lattice.n
    label = np.full((n, n), -1, dtype=np.int32)
    lvl = np.array([r.level_m for r in levels.regions])
    for k, region in enumerate(levels.regions):
        p = region.patch
        h, w = p.mask.shape
        view = label[p.r0 : p.r0 + h, p.c0 : p.c0 + w]
        view[p.mask] = k
    return label, lvl


def _ramp_lookup(levels: WaterLevels) -> NDArray[np.int32]:
    """Per lattice cell: the index of the rapid (``WaterLevels.ramps``) whose band holds
    it, -1 elsewhere."""
    n = levels.build.lattice.n
    out = np.full((n, n), -1, dtype=np.int32)
    for i, m in enumerate(levels.ramps):
        p = m.patch
        h, w = p.mask.shape
        out[p.r0 : p.r0 + h, p.c0 : p.c0 + w][p.mask] = i
    return out


def _ramp_pairs(levels: WaterLevels) -> set[tuple[int, int]]:
    """(upper, lower) region indices joined by a rapid."""
    index = {(r.body_id, r.reach): k for k, r in enumerate(levels.regions)}
    out: set[tuple[int, int]] = set()
    for m in levels.ramps:
        a, b = index.get((m.body_id, m.upper)), index.get((m.body_id, m.lower))
        if a is not None and b is not None:
            out.add((a, b))
    return out


def _nearest_edge(ex: F64, ey: F64, ez: F64, x: F64, y: F64, reach: float) -> tuple[F64, F64]:
    """Per point: the distance to the nearest of the points (ex, ey) within ``reach``
    (``inf`` beyond) and that point's ``ez``. Ties go to the first in input order."""
    dist = np.full(x.size, np.inf)
    val = np.full(x.size, np.nan)
    if ex.size == 0 or x.size == 0:
        return dist, val
    kb = (np.floor(ex / reach).astype(np.int64), np.floor(ey / reach).astype(np.int64))
    order = np.lexsort((np.arange(ex.size), kb[1], kb[0]))
    sx, sy, sz = ex[order], ey[order], ez[order]
    keys = kb[0][order] * 1_000_003 + kb[1][order]
    kx, ky = np.floor(x / reach).astype(np.int64), np.floor(y / reach).astype(np.int64)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            want = (kx + dx) * 1_000_003 + (ky + dy)
            lo = np.searchsorted(keys, want, side="left")
            hi = np.searchsorted(keys, want, side="right")
            counts = hi - lo
            if not counts.any():
                continue
            owner = np.repeat(np.arange(x.size), counts)
            starts = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int64)
            j = lo[owner] + np.arange(int(counts.sum())) - np.repeat(starts, counts)
            d = np.hypot(x[owner] - sx[j], y[owner] - sy[j])
            # The nearest per owner, ties to the lowest sorted index (stable).
            pick = np.lexsort((j, d, owner))
            first = np.ones(pick.size, dtype=bool)
            first[1:] = owner[pick][1:] != owner[pick][:-1]
            best = pick[first]
            o = owner[best]
            better = d[best] < dist[o]
            dist[o[better]] = d[best][better]
            val[o[better]] = sz[j[best]][better]
    dist[dist > reach] = np.inf
    return dist, val


def _grade_banks(
    h: F64,
    spec: GridSpec,
    eligible: B,
    inside: B,
    keep: B,
    region: NDArray[np.int32],
    level: F64,
) -> tuple[F64, NDArray[np.int32]]:
    """Land beside rivers graded back (``BANK_GRADE``, ``BANK_WIDTH_M``): each land node
    within ``BANK_WIDTH_M`` of a bed node of an ``eligible`` region (``region``, the
    node's region inside water, -1 on land; ``level``, the water over it) is lowered to
    at most that water plus ``LIP_M`` plus ``BANK_GRADE`` times its distance from that
    node, never raised: the terrain between a bed node and a bank node, a straight line
    on the 12.5 m grid, then rises no steeper than ``BANK_GRADE`` from the water. Nodes
    inside water and ``keep`` nodes (roads, buildings, other water's banks) stay.
    Returns the heights and, per node, the region it was lowered for (-1 where it was
    not)."""
    served = np.full(h.shape, -1, dtype=np.int32)
    bed = (region >= 0) & eligible[np.maximum(region, 0)] & ~keep
    land = region < 0
    pad = np.pad(land, 1, constant_values=False)
    beside = pad[:-2, 1:-1] | pad[2:, 1:-1] | pad[1:-1, :-2] | pad[1:-1, 2:]
    beside |= pad[:-2, :-2] | pad[:-2, 2:] | pad[2:, :-2] | pad[2:, 2:]
    edge_nodes = bed & beside
    rr, cc = np.nonzero(edge_nodes)
    if rr.size == 0:
        return h, served
    ex = np.asarray(spec.x0 + cc * spec.spacing, dtype=np.float64)
    ey = np.asarray(spec.y0 + rr * spec.spacing, dtype=np.float64)
    ez = level[rr, cc]
    ek = region[rr, cc]
    reach = BANK_WIDTH_M + 1e-6
    ring = math.ceil(BANK_WIDTH_M / spec.spacing)
    near = edge_nodes.copy()
    for _ in range(ring):
        p = np.pad(near, 1, constant_values=False)
        near = near | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
        near |= p[:-2, :-2] | p[:-2, 2:] | p[2:, :-2] | p[2:, 2:]
    cand = land & ~inside & ~keep & near
    ids = np.flatnonzero(cand.ravel())
    row, col = np.divmod(ids, spec.cols)
    px = np.asarray(spec.x0 + col * spec.spacing, dtype=np.float64)
    py = np.asarray(spec.y0 + row * spec.spacing, dtype=np.float64)
    dist, nearest = _nearest_edge(ex, ey, np.arange(ex.size, dtype=np.float64), px, py, reach)
    hit = np.isfinite(dist)
    edge = nearest[hit].astype(np.int64)
    cap = ez[edge] + LIP_M + BANK_GRADE * dist[hit]
    flat = h.ravel().copy()
    sel = ids[hit]
    lower = flat[sel] > cap + 1e-9
    flat[sel[lower]] = cap[lower]
    served.ravel()[sel[lower]] = ek[edge[lower]]
    return flat.reshape(h.shape), served


def _bank_distance(
    water: B, lat: Lattice, x: F64, y: F64, reach: float, open_sea: B | None = None
) -> F64:
    """Distance from points to the nearest non-water cell centre, capped at ``reach``.
    The box's edge is a bank, except where ``open_sea`` is at the edge: the sea goes on
    past the box, so its bed keeps its depth to the border."""
    pad = np.pad(water, 1, constant_values=False)
    if open_sea is not None and open_sea.any():
        beyond = np.pad(open_sea, 1, mode="edge")
        beyond[1:-1, 1:-1] = False
        pad |= beyond
    edge = water & ~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:])
    rr, cc = np.nonzero(edge)
    if rr.size == 0 or x.size == 0:
        return np.full(x.size, reach)
    # Outside cells next to the edge cells are the bank: use the edge cell centre minus
    # half a cell as the bank position (conservative by at most 1 m).
    bx, by = lat.x(cc), lat.y(rr)
    bucket = reach
    kb = (np.floor(bx / bucket).astype(np.int64), np.floor(by / bucket).astype(np.int64))
    order = np.lexsort((kb[1], kb[0]))
    bx, by = bx[order], by[order]
    keys = kb[0][order] * 1_000_003 + kb[1][order]
    out = np.full(x.size, reach)
    kx, ky = np.floor(x / bucket).astype(np.int64), np.floor(y / bucket).astype(np.int64)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            want = (kx + dx) * 1_000_003 + (ky + dy)
            lo = np.searchsorted(keys, want, side="left")
            hi = np.searchsorted(keys, want, side="right")
            counts = hi - lo
            owner = np.repeat(np.arange(x.size), counts)
            starts = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int64)
            j = lo[owner] + np.arange(int(counts.sum())) - np.repeat(starts, counts)
            d = np.hypot(x[owner] - bx[j], y[owner] - by[j]) - lat.m / 2
            np.minimum.at(out, owner, np.maximum(d, 0.0))
    return out


def _road_footprint(
    graph: RoadGraph,
    grade: GradeResult,
    lat: Lattice,
    near: B,
    widen: float,
    water: B,
    skip: Collection[str] = (),
) -> tuple[B, B, F64, list[str], B]:
    """For vehicle roads that are not bridges or tunnels, near water: the widened core
    (carving protection), the surface footprint (half width + shoulder) with the road
    surface height on it, the IDs of edges whose carriageway crosses ``water``, and the
    surface footprint of those roads alone (no bridges). Bridge decks add their
    footprint and deck height only (no protection), so a deck less than ``ROAD_DRY_M``
    above the water gets none drawn over it (docs/spikes/46). Edges in ``skip``
    (slipways graded into the water) are left out of all of them."""
    n = lat.n
    protect = np.zeros((n, n), dtype=bool)
    surface = np.zeros((n, n), dtype=bool)
    ground = np.zeros((n, n), dtype=bool)
    zmap = np.full((n, n), np.nan)
    crossing: list[str] = []
    for e in graph.edges:
        if not e.for_vehicles or e.tunnel or e.id in skip:
            continue
        prof = grade.profiles.get(e.id)
        if prof is None:
            continue
        xy, z = prof.xy, prof.z
        cc = np.floor((xy[:, 0] - lat.lo) / lat.m).astype(np.int64)
        rr = np.floor((xy[:, 1] - lat.lo) / lat.m).astype(np.int64)
        ok = (cc >= 0) & (cc < n) & (rr >= 0) & (rr < n)
        if not ok.any() or not near[rr[ok], cc[ok]].any():
            continue
        half = e.width_m / 2.0 + SHOULDER_M
        # Each mask over the rows and columns it reaches (``rasterise_line_patch``): the
        # same cells as the full-lattice masks, without a lattice-sized array per edge.
        if not e.bridge:
            drawn = rasterise_line_patch(xy, 2.0 * (half + widen), lat)
            if drawn is not None:
                r0, c0, m = drawn
                protect[r0 : r0 + m.shape[0], c0 : c0 + m.shape[1]] |= m
        foot = rasterise_line_patch(xy, 2.0 * half, lat)
        if not e.bridge:
            core = rasterise_line_patch(xy, e.width_m, lat)
            if core is not None:
                r0, c0, m = core
                if (m & water[r0 : r0 + m.shape[0], c0 : c0 + m.shape[1]]).any():
                    crossing.append(e.id)
        if foot is None:
            continue
        r0, c0, m = foot
        if not e.bridge:
            ground[r0 : r0 + m.shape[0], c0 : c0 + m.shape[1]] |= m
        r_idx, c_idx = np.nonzero(m)  # row-major, as over the full lattice
        if r_idx.size == 0:
            continue
        r_idx = r_idx + r0
        c_idx = c_idx + c0
        px, py = lat.x(c_idx), lat.y(r_idx)
        zc = _nearest_profile_z(xy, z, px, py, half)
        current = zmap[r_idx, c_idx]
        zmap[r_idx, c_idx] = np.where(np.isnan(current), zc, np.minimum(current, zc))
        surface[r0 : r0 + m.shape[0], c0 : c0 + m.shape[1]] |= m
    return protect, surface, zmap, sorted(crossing), ground


def _nearest_profile_z(xy: F64, z: F64, px: F64, py: F64, half: float) -> F64:
    """Per point (cell centres of ``rasterise_line(xy, 2 * half)``): the profile height
    ``z`` at the nearest point of the polyline ``xy``, from its first nearest segment.

    Each segment is measured only against the points near its box: every point lies
    within ``half`` of the polyline (that is how the footprint was drawn), so a segment
    whose box is further than ``half`` plus a margin (far above the rounding of the
    measured distances) is never the nearest nor tied with it. The rest are measured in
    segment order with the very expressions of the full loop (``_nearest_profile_all``),
    so the first nearest segment, and its height, are the same."""
    a, d = xy[:-1], np.diff(xy, axis=0)
    if not (
        xy.dtype == np.float64
        and np.isfinite(xy).all()
        and np.isfinite(px).all()
        and np.isfinite(py).all()
        and math.isfinite(half)
    ):
        return _nearest_profile_all(xy, z, px, py)
    dd = np.maximum((d * d).sum(axis=1), 1e-12)
    best = np.full(px.size, np.inf)
    zc = np.zeros(px.size)
    scale = max(float(np.abs(xy).max()), float(np.abs(px).max()), float(np.abs(py).max()))
    grow = half + 1e-6 * (1.0 + scale + abs(half))
    order = np.argsort(px, kind="stable")
    sx = px[order]
    lo_x = np.minimum(xy[:-1, 0], xy[1:, 0]) - grow
    hi_x = np.maximum(xy[:-1, 0], xy[1:, 0]) + grow
    lo_y = np.minimum(xy[:-1, 1], xy[1:, 1]) - grow
    hi_y = np.maximum(xy[:-1, 1], xy[1:, 1]) + grow
    starts = np.searchsorted(sx, lo_x, side="left")
    ends = np.searchsorted(sx, hi_x, side="right")
    for i in range(a.shape[0]):
        cand = order[starts[i] : ends[i]]
        k = np.sort(cand[(py[cand] >= lo_y[i]) & (py[cand] <= hi_y[i])])
        if k.size == 0:
            continue
        qx, qy = px[k], py[k]
        tt = np.clip(((qx - a[i, 0]) * d[i, 0] + (qy - a[i, 1]) * d[i, 1]) / dd[i], 0.0, 1.0)
        dist = np.hypot(qx - a[i, 0] - tt * d[i, 0], qy - a[i, 1] - tt * d[i, 1])
        better = dist < best[k]
        best[k[better]] = dist[better]
        zc[k[better]] = (z[i] + tt * (z[i + 1] - z[i]))[better]
    if np.isinf(best).any():  # not a footprint of the polyline: measure every segment
        return _nearest_profile_all(xy, z, px, py)
    return zc


def _nearest_profile_all(xy: F64, z: F64, px: F64, py: F64) -> F64:
    """``_nearest_profile_z`` over every segment (the reference rule)."""
    a, d = xy[:-1], np.diff(xy, axis=0)
    dd = np.maximum((d * d).sum(axis=1), 1e-12)
    best = np.full(px.size, np.inf)
    zc = np.zeros(px.size)
    for i in range(a.shape[0]):
        tt = np.clip(((px - a[i, 0]) * d[i, 0] + (py - a[i, 1]) * d[i, 1]) / dd[i], 0.0, 1.0)
        dist = np.hypot(px - a[i, 0] - tt * d[i, 0], py - a[i, 1] - tt * d[i, 1])
        better = dist < best
        best[better] = dist[better]
        zc[better] = (z[i] + tt * (z[i + 1] - z[i]))[better]
    return zc


def _mean_width(mask: B, lat: Lattice) -> float:
    """Mean width of a water patch: twice its area over its outline length."""
    pad = np.pad(mask, 1)
    edge = int((mask & ~pad[:-2, 1:-1]).sum() + (mask & ~pad[2:, 1:-1]).sum())
    edge += int((mask & ~pad[1:-1, :-2]).sum() + (mask & ~pad[1:-1, 2:]).sum())
    return 2.0 * float(mask.sum()) * lat.m / max(edge, 1)


def _narrow_regions(levels: WaterLevels, lat: Lattice) -> list[bool]:
    """Per region: a river or canal reach whose mean width (twice its area over its
    outline length) is under ``CHANNEL_WIDTH_M``."""
    return [
        reg.patch.mask.size > 0
        and reg.kind in ("river", "canal")
        and _mean_width(reg.patch.mask, lat) < CHANNEL_WIDTH_M
        for reg in levels.regions
    ]


def creek_regions(levels: WaterLevels, width_m: float = CREEK_WIDTH_M) -> frozenset[int]:
    """The narrow regions that are creeks, drawn as ground (``CREEK_WIDTH_M``): within
    each body the reaches are taken in downstream order (``estimate_levels`` numbers
    them so), and a reach is a creek while neither it nor any reach upstream of it is
    ``width_m`` wide. A stream so changes at most once, from creek to channel, going
    downstream, however its measured width wavers from reach to reach."""
    lat = levels.build.lattice
    narrow = _narrow_regions(levels, lat)
    by_body: dict[str, list[int]] = {}
    for k, reg in enumerate(levels.regions):
        by_body.setdefault(reg.body_id, []).append(k)
    out: set[int] = set()
    for ks in by_body.values():
        widest = 0.0
        for k in sorted(ks, key=lambda i: levels.regions[i].reach):
            reg = levels.regions[k]
            if reg.patch.mask.size:
                widest = max(widest, _mean_width(reg.patch.mask, lat))
            if narrow[k] and widest < width_m:
                out.add(k)
    return frozenset(out)


def _nearest_water(
    label: NDArray[np.int32], lat: Lattice, x: float, y: float, reach: float
) -> tuple[float, int] | None:
    """(distance, region index) of the nearest water cell centre within ``reach`` of a
    point (0 inside the water), or None. Ties go to the lowest row, then column."""
    c = math.floor((x - lat.lo) / lat.m)
    r = math.floor((y - lat.lo) / lat.m)
    if 0 <= r < lat.n and 0 <= c < lat.n and label[r, c] >= 0:
        return 0.0, int(label[r, c])
    k = math.ceil(reach / lat.m) + 1
    r0, r1 = max(r - k, 0), min(r + k + 1, lat.n)
    c0, c1 = max(c - k, 0), min(c + k + 1, lat.n)
    if r0 >= r1 or c0 >= c1:
        return None
    rr, cc = np.nonzero(label[r0:r1, c0:c1] >= 0)
    if rr.size == 0:
        return None
    d = np.hypot(lat.x(cc + c0) - x, lat.y(rr + r0) - y)
    i = int(np.lexsort((cc, rr, d))[0])
    if d[i] > reach:
        return None
    return float(d[i]), int(label[rr[i] + r0, cc[i] + c0])


def _plan_slipways(
    graph: RoadGraph,
    grade: GradeResult,
    lat: Lattice,
    label: NDArray[np.int32],
    lvl: F64,
    slipways: Collection[str],
) -> tuple[dict[str, EdgeProfile], list[SlipwayRamp], list[str]]:
    """New profiles for the slipway roads that reach the water (``carve_water``), what
    was done per edge, and a note for each one left alone."""
    profiles: dict[str, EdgeProfile] = {}
    ramps: list[SlipwayRamp] = []
    notes: list[str] = []
    if not slipways:
        return profiles, ramps, notes
    degree: dict[str, int] = {}
    for e in graph.edges:
        if e.for_vehicles:
            degree[e.start] = degree.get(e.start, 0) + 1
            degree[e.end] = degree.get(e.end, 0) + 1
    for e in sorted(graph.edges, key=lambda e: e.id):
        if e.source_id not in slipways or not e.for_vehicles or e.bridge or e.tunnel:
            continue
        prof = grade.profiles.get(e.id)
        if prof is None or prof.kind != "graded" or prof.length <= 0.0 or e.start == e.end:
            continue
        ends = []
        joined = False
        for at_start in (True, False):
            i = 0 if at_start else -1
            hit = _nearest_water(
                label, lat, float(prof.xy[i, 0]), float(prof.xy[i, 1]), SLIPWAY_REACH_M
            )
            if hit is None:
                continue
            if degree.get(e.start if at_start else e.end, 0) > 1:
                joined = True
                continue
            ends.append((hit[0], not at_start, hit[1]))
        if not ends:
            notes.append(
                f"slipway {e.id}: its water end joins another road, left as a road"
                if joined
                else f"slipway {e.id}: does not reach the mapped water, left as a road"
            )
            continue
        _dist, from_end, k = min(ends)
        level = float(lvl[k])
        length = prof.length
        d = (length - prof.s) if from_end else prof.s
        order = np.argsort(d, kind="stable")
        cc = np.floor((prof.xy[:, 0] - lat.lo) / lat.m).astype(np.int64)
        rr = np.floor((prof.xy[:, 1] - lat.lo) / lat.m).astype(np.int64)
        ok = (cc >= 0) & (cc < lat.n) & (rr >= 0) & (rr < lat.n)
        wet = np.zeros(d.size, dtype=bool)
        wet[ok] = label[rr[ok], cc[ok]] >= 0
        # The waterline: where the line leaves the mapped water walking up from its
        # end, and never nearer the end than the dip needs at the grade limit.
        dry_first = np.nonzero(~wet[order])[0]
        d_wet = float(d[order][dry_first[0] - 1]) if dry_first.size and dry_first[0] > 0 else 0.0
        if dry_first.size == 0:
            d_wet = length
        d0 = max(d_wet, SLIPWAY_DIP_M / SLIPWAY_GRADE)
        far = int(order[-1])
        z_far = float(prof.z[far])
        run = length - d0
        need = (z_far - level) / run if run > 1e-6 else math.inf
        g = min(SLIPWAY_GRADE, max(need, 0.0))
        ramp = np.where(
            d >= d0,
            level + g * (d - d0),
            level - np.minimum(SLIPWAY_MAX_DEPTH_M, SLIPWAY_GRADE * (d0 - d)),
        )
        # Too short for the grade limit: the ramp keeps the limit from its land end
        # and ends higher than wanted.
        short = z_far - float(ramp[far])
        if short > 1e-9:
            ramp = ramp + short
        z = np.minimum(prof.z, ramp)
        near = int(order[0])
        lowered = float(prof.z[near] - z[near])
        if float((prof.z - z).max()) < 1e-6:
            continue
        profiles[e.id] = replace(prof, z=z)
        ramps.append(
            SlipwayRamp(
                e.id,
                from_end,
                k,
                level,
                float(z[near]),
                lowered,
                float(g),
                float(d[z < level].max()) if (z < level).any() else 0.0,
            )
        )
        if z[near] >= level:
            notes.append(
                f"slipway {e.id}: too short to reach the water at {SLIPWAY_GRADE:.0%}, "
                f"its end is {z[near] - level:.2f} m above the surface"
            )
    return profiles, ramps, notes


def _ramp_triangles(prof: EdgeProfile, before: F64, half: float, from_end: bool) -> F64:
    """The ramp's surface as triangles (n, 3, 3): a ribbon of half width ``half`` over
    the stretches of the profile that were lowered (``before`` holds the heights before),
    run on level by ``SHOULDER_M`` past its water end."""
    xy, z = prof.xy, prof.z
    if not from_end:
        xy, z, before = xy[::-1], z[::-1], before[::-1]
    step = xy[-1] - xy[-2]
    n = float(np.hypot(*step))
    if n > 1e-9:
        xy = np.vstack([xy, xy[-1] + step / n * SHOULDER_M])
        z = np.append(z, z[-1])
        before = np.append(before, before[-1])
    changed = z < before - 1e-6
    changed[-1] = changed[-2]
    tang = np.gradient(xy, axis=0)
    norm = np.hypot(tang[:, 0], tang[:, 1])
    tang = tang / np.where(norm > 1e-9, norm, 1.0)[:, None]
    side = np.column_stack([-tang[:, 1], tang[:, 0]]) * half
    left = np.column_stack([xy + side, z])
    right = np.column_stack([xy - side, z])
    tris = []
    for i in range(len(z) - 1):
        if changed[i] or changed[i + 1]:
            tris.append((left[i], right[i], left[i + 1]))
            tris.append((right[i], right[i + 1], left[i + 1]))
    if not tris:
        return np.zeros((0, 3, 3))
    return np.array(tris, dtype=np.float64)


def carve_water(
    road_grade: GradeResult,
    graph: RoadGraph,
    levels: WaterLevels,
    *,
    slipways: Collection[str] = (),
    creek_width_m: float = CREEK_WIDTH_M,
) -> WaterCarve:
    """Carve every water region's bed into the road-graded grid.

    The bed is the region's level minus a depth that rises from 0 at the bank to the
    kind's ``BED_DEPTH_M`` over ``BED_RAMP_M`` (smoothstep), so boats keep water under
    them away from the bank and the bank is a slope, not a cliff. A grid node is only
    ever lowered. Nodes in the core of a vehicle road that is not a bridge or a tunnel
    (half width + shoulder + one cell diagonal, as in grading) are never lowered; under
    bridges the bed is carved. At a step between two reaches of one river the upper
    reach's nodes next to the lower reach stay ``SILL_M`` under the upper level.

    ``slipways`` are the feature IDs of mapped slipways (``leisure=slipway`` ways,
    matched to road edges through ``RoadEdge.source_id``). A slipway road whose dead
    end lies in the mapped water or within ``SLIPWAY_REACH_M`` of it is a ramp, not a
    road in water: its profile is lowered to meet the water where the line enters it
    and runs on down at ``SLIPWAY_GRADE`` to at least ``SLIPWAY_DIP_M`` (at most
    ``SLIPWAY_MAX_DEPTH_M``) under the surface at its end. Above the waterline it
    takes the least grade that reaches from its land end, never more than
    ``SLIPWAY_GRADE``; a ramp too short for that ends higher and is noted. The ground
    under the lowered stretch is sunk to the ramp (``_roadsink.sink``), nodes it takes
    under the level become that region's water, and the bed beyond the end is carved
    like any other, so a vehicle drives down the road and on into the water. The edge
    is not protected, not listed in ``roads_in_water`` and gets water drawn over it.
    The profile and the node height in ``grade`` are the lowered ones.

    Narrow rivers and canals (under ``CHANNEL_WIDTH_M``, docs/spikes/110) are not
    carved into the grid. Their ground is a surface of its own (``channel_cut``,
    ``channelbank``): those under ``creek_width_m`` (``creek_regions``) are creeks,
    never water, a shallow dry groove inside their outline; the others are channels, a
    bed under their level inside the outline and banks rising from the water's edge.
    The tiles draw that surface as a finer mesh over the grid.
    """
    if road_grade.spacing <= 0:
        raise ValueError("carve_water needs the GradeResult of grade_terrain (roads first)")
    h0 = np.asarray(road_grade.heights, dtype=np.float64)
    spec = GridSpec(road_grade.spacing, *road_grade.origin, h0.shape[0], h0.shape[1])
    lat = levels.build.lattice
    label, lvl = _region_lookup(levels)
    water = label >= 0
    narrow = np.array(_narrow_regions(levels, lat), dtype=bool)
    creeks = creek_regions(levels, creek_width_m)
    channels = frozenset(int(k) for k in np.nonzero(narrow)[0]) - creeks
    # A creek is not water for the roads that cross it nor for a slipway.
    if creeks:
        dry_label = label.copy()
        dry_label[np.isin(label, sorted(creeks))] = -1
    else:
        dry_label = label

    # Grid nodes: which region holds them.
    xs = spec.x0 + np.arange(spec.cols) * spec.spacing
    ys = spec.y0 + np.arange(spec.rows) * spec.spacing
    gx, gy = np.meshgrid(xs, ys)
    cc = np.clip(np.floor((gx - lat.lo) / lat.m).astype(np.int64), 0, lat.n - 1)
    rr = np.clip(np.floor((gy - lat.lo) / lat.m).astype(np.int64), 0, lat.n - 1)
    region = label[rr, cc]
    inside = (region >= 0) & (gx >= lat.lo) & (gx <= lat.hi) & (gy >= lat.lo) & (gy <= lat.hi)
    if creeks:
        inside &= ~np.isin(region, sorted(creeks))

    widen = spec.spacing * math.sqrt(2.0)
    near = dilate(water, math.ceil(50.0 / lat.m))
    ramp_profiles, ramps, ramp_notes = _plan_slipways(
        graph, road_grade, lat, dry_label, lvl, frozenset(slipways)
    )
    protect, surface, zmap, crossing, _road_ground = _road_footprint(
        graph, road_grade, lat, near, widen, dry_label >= 0, frozenset(ramp_profiles)
    )
    protected = inside & protect[rr, cc]

    # A map whose water is all too small to keep (mountain creeks) has no region: no
    # node is inside one and there is no level to look up.
    if lvl.size:
        level = np.where(inside, lvl[np.maximum(region, 0)], np.nan)
    else:
        level = np.full(region.shape, np.nan)
    # On a rapid the water stands at the rapid's surface over the node.
    ramp_lab = _ramp_lookup(levels)
    node_ramp = np.where(inside, ramp_lab[rr, cc], -1)
    for i, m in enumerate(levels.ramps):
        on = node_ramp == i
        if on.any():
            level[on] = m.z_at(gx[on], gy[on])
    ramp_pairs = _ramp_pairs(levels)
    kinds = [r.kind for r in levels.regions]
    areas = {b.id: b.area_m2 for b in levels.build.bodies}
    depth_full = np.zeros(len(levels.regions))
    ramp_full = np.ones(len(levels.regions))
    for k, r in enumerate(levels.regions):
        kind = kinds[k]
        if kind in ("lake", "reservoir") and areas.get(r.body_id, 0.0) < SMALL_LAKE_M2:
            kind = "pond"
        depth_full[k] = BED_DEPTH_M[kind]
        ramp_full[k] = BED_RAMP_M[kind]
    ids = np.nonzero(inside.ravel())[0]
    px, py = gx.ravel()[ids], gy.ravel()[ids]
    reg = region.ravel()[ids]
    sea_ids = [k for k, r in enumerate(levels.regions) if r.kind == "sea"]
    open_sea = np.isin(label, sea_ids) if sea_ids else None
    dist = _bank_distance(
        water, lat, px, py, float(ramp_full.max()) if ramp_full.size else 1.0, open_sea
    )
    t = np.clip(dist / ramp_full[reg], 0.0, 1.0)
    depth_target = depth_full[reg] * t * t * (3 - 2 * t)
    # At a rapid the ground between two nodes is a straight line under a surface that
    # falls: nodes on the rapid and a grid cell either side of it are carved from the
    # surface one grid cell downstream of them, so no stretch of the triangles between
    # stands above the falling water (near the banks the bed has almost no depth).
    bed_level = level.copy()
    index_of = {(r.body_id, r.reach): k for k, r in enumerate(levels.regions)}
    reach_cells = math.ceil(spec.spacing / lat.m) + 1
    for m in levels.ramps:
        pair = [index_of.get((m.body_id, m.upper)), index_of.get((m.body_id, m.lower))]
        p = m.patch
        ph, pw = p.mask.shape
        local = dilate(np.pad(p.mask, reach_cells), reach_cells)
        lr = rr - (p.r0 - reach_cells)
        lc = cc - (p.c0 - reach_cells)
        ok = (lr >= 0) & (lr < ph + 2 * reach_cells) & (lc >= 0) & (lc < pw + 2 * reach_cells)
        near = np.zeros(rr.shape, dtype=bool)
        near[ok] = local[lr[ok], lc[ok]]
        near &= inside & np.isin(region, [k for k in pair if k is not None])
        if not near.any():
            continue
        down = spec.spacing if m.z_hi_m < m.z_lo_m else -spec.spacing
        bx = gx[near] + (down if m.axis == 0 else 0.0)
        by = gy[near] + (down if m.axis == 1 else 0.0)
        bed_level[near] = np.minimum(bed_level[near], m.z_at(bx, by))
    bed = bed_level.ravel()[ids] - depth_target

    # Sills at steps: nodes next to a region with a lower level keep the sill, so the
    # step between two water planes reads as a weir (a dam), not an open gap.
    flat = h0.ravel().copy()
    for dx, dy in ((spec.spacing, 0), (-spec.spacing, 0), (0, spec.spacing), (0, -spec.spacing)):
        qc = np.clip(np.floor((px + dx - lat.lo) / lat.m).astype(np.int64), 0, lat.n - 1)
        qr = np.clip(np.floor((py + dy - lat.lo) / lat.m).astype(np.int64), 0, lat.n - 1)
        other = label[qr, qc]
        step = (other >= 0) & (other != reg) & (lvl[np.maximum(other, 0)] < lvl[reg] - 1e-6)
        if ramp_pairs:
            # Two reaches joined by a rapid have no sill: the rapid carries the step.
            n_reg = len(levels.regions)
            keys = np.array(sorted(a * n_reg + b for a, b in ramp_pairs), dtype=np.int64)
            joined = np.isin(reg.astype(np.int64) * n_reg + np.maximum(other, 0), keys)
            step &= ~joined & (node_ramp.ravel()[ids] < 0)
        bed = np.where(step, np.maximum(bed, level.ravel()[ids] - SILL_M), bed)
    keep = ~protected.ravel()[ids]
    # Narrow channels are cut as bands below, not ramped from their banks.
    keep &= ~narrow[reg]
    # A river buffered from its centreline is a guess of its outline: where the ground
    # inside it stands well above its level (a valley side, an embankment over a
    # culvert), it is not water and no trench is cut (docs/spikes/46).
    body_index = {b.id: k for k, b in enumerate(levels.build.bodies)}
    region_buffered = np.array(
        [not levels.build.bodies[body_index[r.body_id]].rings for r in levels.regions], dtype=bool
    )
    if region_buffered.any():
        high = flat[ids] - level.ravel()[ids] > BUFFERED_MAX_ABOVE_M
        keep &= ~(region_buffered[reg] & high)
    new_vals = np.where(keep, np.minimum(flat[ids], bed), flat[ids])
    flat[ids] = new_vals
    carved = flat.reshape(h0.shape)

    # Narrow channels (docs/spikes/46, 110): a channel's ground is not cut into the
    # 12.5 m grid but drawn from its own surface (``channelbank``): a bed under its
    # level inside the mapped outline and banks rising from the water's edge, so the
    # shore follows the outline. The cover reads that surface for the channels' water.
    from saearth.generate import channelbank

    # The creeks' cells are not water a point may belong to: at a creek's mouth the
    # ground is the channel's bank.
    seed = np.where(np.isin(label, sorted(creeks)), -1, label) if creeks else label
    road_lines = [
        (np.asarray(e.points, dtype=np.float64), e.width_m / 2.0 + SHOULDER_M)
        for e in sorted(graph.edges, key=lambda q: q.id)
        if e.for_vehicles and not e.bridge and not e.tunnel and len(e.points) >= 2
    ]
    # Creeks are dry beds of the same surface: a shallow groove inside their outline,
    # no water (docs/spikes/110).
    outline_stats = channelbank.OutlineStats()
    channel_cut = channelbank.build_cut(
        levels,
        sorted(channels),
        seed,
        road_lines,
        dry=sorted(creeks),
        near_label=label,
        stats=outline_stats,
    )

    # Bank lip: land nodes next to water that sit within LIP_RANGE_M below the level up
    # to LIP_M above it are raised to level + LIP_M, so the water's edge is a clean
    # crossing of the terrain and the cover can spill under the bank (elevation data
    # often records a flat strip at water level beside the mapped shore). Lower land is
    # left alone: it is dry land below the water and the cover avoids it. Ground under
    # roads is never raised.
    node_level = np.where(inside, level, -np.inf)
    lip = np.full(h0.shape, -np.inf)
    for axis, shift in ((0, 1), (0, -1), (1, 1), (1, -1)):
        moved = np.full(h0.shape, -np.inf)
        src = [slice(None), slice(None)]
        dst = [slice(None), slice(None)]
        src[axis] = slice(0, -1) if shift > 0 else slice(1, None)
        dst[axis] = slice(1, None) if shift > 0 else slice(0, -1)
        moved[tuple(dst)] = node_level[tuple(src)]
        lip = np.maximum(lip, moved)
    road_nodes = protect[rr, cc]
    raise_to = lip + LIP_M
    raise_me = (
        ~inside
        & np.isfinite(lip)
        & ~road_nodes
        & (carved < raise_to)
        & (carved >= lip - LIP_RANGE_M)
    )
    carved = np.where(raise_me, raise_to, carved)
    # Banks graded back (``BANK_GRADE``): rivers and canals drawn as water on the grid,
    # not channels (their banks are their own surface) nor creeks. Roads, buildings
    # and the banks of other water stay as they are.
    eligible = np.array(
        [
            r.kind in ("river", "canal") and not narrow[k] and k not in creeks
            for k, r in enumerate(levels.regions)
        ],
        dtype=bool,
    )
    banks_graded = 0
    bank_region = np.full(h0.shape, -1, dtype=np.int32)
    if eligible.any():
        keep_nodes = road_nodes.copy()
        if levels.build.dry is not None:
            dry_cells = dilate(levels.build.dry.full(lat.n), math.ceil(spec.spacing / lat.m))
            keep_nodes |= dry_cells[rr, cc]
        other_water = (label >= 0) & ~eligible[np.maximum(label, 0)]
        if other_water.any():
            keep_nodes |= dilate(other_water, math.ceil(2 * spec.spacing / lat.m))[rr, cc]
        carved, bank_region = _grade_banks(
            carved,
            spec,
            eligible,
            inside,
            keep_nodes,
            np.where(inside, region, -1).astype(np.int32),
            np.where(inside, level, -np.inf),
        )
        banks_graded = int((bank_region >= 0).sum())
    depth = np.zeros(h0.shape)
    dflat = depth.ravel()
    dflat[ids] = np.maximum(level.ravel()[ids] - new_vals, 0.0)
    depth = dflat.reshape(h0.shape)
    # Slipways: the ground goes under the lowered ramp, after the lip so it stays
    # there. A node the ramp takes under the level is that region's water from here on
    # (the cover then draws water over the ramp), and none of them is raised again.
    profiles = road_grade.profiles
    node_heights = road_grade.node_heights
    if ramps:
        by_id = {e.id: e for e in graph.edges}
        node_heights = dict(node_heights)
        done: list[SlipwayRamp] = []
        for ramp in ramps:
            e = by_id[ramp.edge_id]
            new = ramp_profiles[ramp.edge_id]
            old = road_grade.profiles[ramp.edge_id]
            tris = _ramp_triangles(new, old.z, e.width_m / 2.0 + SHOULDER_M, ramp.at_end)
            sunk = sink(carved, spec, tris, 0.0, spread="above")
            moved = sunk < carved - 1e-9
            sunk_idx = np.flatnonzero(moved)
            sunk_from = tuple(float(v) for v in carved.ravel()[sunk_idx])
            carved = sunk
            take = moved & ~inside & (carved < ramp.level_m)
            inside[take] = True
            region[take] = ramp.region
            level[take] = ramp.level_m
            wet = moved & inside
            depth[wet] = np.maximum(level[wet] - carved[wet], 0.0)
            road_nodes = road_nodes | moved
            water_node = e.end if ramp.at_end else e.start
            node_z = node_heights.get(water_node)
            if water_node in node_heights:
                node_heights[water_node] = ramp.end_z
            done.append(
                replace(
                    ramp,
                    before=old,
                    water_node=water_node,
                    node_z=node_z,
                    nodes=tuple(int(i) for i in sunk_idx),
                    sunk_from=sunk_from,
                )
            )
        ramps = done
        profiles = {k: ramp_profiles.get(k, v) for k, v in road_grade.profiles.items()}
        node_heights = dict(sorted(node_heights.items()))
    bed_mask = depth > 0
    diff = carved - np.asarray(road_grade.heights, dtype=np.float64)
    grade = replace(
        road_grade,
        heights=carved.astype(np.float32),
        profiles=profiles,
        node_heights=node_heights,
        max_cut_m=max(road_grade.max_cut_m, float(-diff.min()) if diff.size else 0.0),
        max_raise_m=max(road_grade.max_raise_m, float(diff.max()) if diff.size else 0.0),
    )
    return WaterCarve(
        levels=levels,
        grade=grade,
        bed=bed_mask,
        depth=depth,
        road_dry=_crop(surface),
        road_level=zmap,
        roads_in_water=tuple(crossing),
        node_region=np.where(inside, region, -1).astype(np.int32),
        before=np.asarray(road_grade.heights, dtype=np.float32),
        road_nodes=road_nodes,
        levels_at_nodes=np.where(inside, level, -np.inf),
        protected_nodes=int(protected.sum()),
        lip_nodes=int(raise_me.sum()),
        bank_nodes=banks_graded,
        bank_region=bank_region,
        slipways=tuple(ramps),
        slipway_notes=tuple(ramp_notes),
        creek_regions=creeks,
        channel_regions=channels,
        outline_stats=outline_stats,
        channel_cut=channel_cut,
    )


# --------------------------------------------------------------------------------------
# 5. Rectangles
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class WaterRect:
    """An axis-aligned water quad (local metres, even coordinates) at a real level."""

    x0: float
    y0: float
    x1: float
    y1: float
    level_m: float
    body_id: str
    reach: int
    axis: int = -1
    """-1 for a level plane. A rapid between two reaches (``ReachRamp``) slopes along
    x (0) or y (1): its surface is ``edge_levels[0]`` at its low edge on that axis and
    ``edge_levels[1]`` at its high edge, and ``level_m`` is the higher of the two."""
    edge_levels: tuple[float, float] = (0.0, 0.0)

    @property
    def sloped(self) -> bool:
        return self.axis >= 0

    def z_at(self, x: F64 | float, y: F64 | float) -> F64:
        """The surface height at points inside the rectangle (real metres)."""
        px = np.asarray(x, dtype=np.float64)
        if not self.sloped:
            return np.full(px.shape, self.level_m)
        c = px if self.axis == 0 else np.asarray(y, dtype=np.float64)
        lo, hi = (self.x0, self.x1) if self.axis == 0 else (self.y0, self.y1)
        t = np.clip((c - lo) / max(hi - lo, 1e-9), 0.0, 1.0)
        out: F64 = self.edge_levels[0] + (self.edge_levels[1] - self.edge_levels[0]) * t
        return out

    def corners(self, datum: float = 0.0) -> tuple[tuple[float, float, float], ...]:
        """(x, y, z) in the stock water.dat order: (min x, min y), (max x, min y),
        (min x, max y), (max x, max y), with z = level - datum (a rapid's corners at
        its two edge levels: the exe interpolates a quad's corner heights for the water
        level as well as for drawing, docs/spikes/05-water.md)."""
        z = self.level_m - datum
        if not self.sloped:
            return (
                (self.x0, self.y0, z),
                (self.x1, self.y0, z),
                (self.x0, self.y1, z),
                (self.x1, self.y1, z),
            )
        lo, hi = self.edge_levels[0] - datum, self.edge_levels[1] - datum
        if self.axis == 0:
            return (
                (self.x0, self.y0, lo),
                (self.x1, self.y0, hi),
                (self.x0, self.y1, lo),
                (self.x1, self.y1, hi),
            )
        return (
            (self.x0, self.y0, lo),
            (self.x1, self.y0, lo),
            (self.x0, self.y1, hi),
            (self.x1, self.y1, hi),
        )


@dataclass(frozen=True, eq=False)
class WaterCover:
    rects: tuple[WaterRect, ...]
    unique_corners: int
    block_entries: int
    """Sum over rectangles of the 500 m water blocks each overlaps."""
    blocks_used: int
    water_area_m2: float
    """Visible water required (lattice cells in water with terrain below the level)."""
    covered_area_m2: float
    spill_area_m2: float
    """Covered cells outside the water polygons (hidden under banks)."""
    uncovered_area_m2: float
    """Required cells left uncovered (should be 0)."""
    flooded_dry_m2: float
    """Covered cells outside water whose terrain is below the level (must be 0)."""
    grade: GradeResult
    """Final heights (carved, lipped, fringes filled): hand this to build_road_meshes."""
    filled_nodes: int
    dropped_regions: tuple[tuple[str, str], ...]
    bed: NDArray[np.bool_]
    """Grid nodes that are under water in the final heights (for a river-bed colour)."""
    hidden_regions: tuple[str, ...] = ()
    """Regions (``body#reach``) with no quad left: all their water was a fringe narrower
    than a quad and was filled, so they show no water."""
    block_list: int = 0
    """Entries of the game's shared block list taken (``block_list_cost``, at most
    ``MAX_BLOCK_LIST``)."""
    creek_cells: NDArray[np.bool_] | None = None
    """Terrain cells (node grid shape minus one) drawn with the creek look: the creeks'
    beds and those of the channels left out for the stock limits."""
    creeks: tuple[str, ...] = ()
    """Regions (``body#reach``) drawn as creek beds, never water (``CREEK_WIDTH_M``)."""
    channels: tuple[str, ...] = ()
    """Regions drawn as a channel of water."""
    narrow_bed: NDArray[np.bool_] | None = None
    """The nodes of ``bed`` in a channel's or a creek's region. Their cells keep the
    ground class they would have without the water (the finer ground draws the bed and
    banks, ``channelbank``): a river-bed or bank class on whole cells would draw a
    staircase of looks beside the smooth shore (docs/spikes/110)."""

    @property
    def class_bed(self) -> NDArray[np.bool_]:
        """The bed the ground classes see: ``bed`` without ``narrow_bed``."""
        if self.narrow_bed is None:
            return self.bed
        out: NDArray[np.bool_] = self.bed & ~self.narrow_bed
        return out

    channels_as_creeks: tuple[str, ...] = ()
    """Channels the stock limits left out, drawn as creek beds instead (also in
    ``dropped_regions``)."""
    channel_cut: Any = None
    """The drawn channels' ground as a surface (``channelbank.ChannelCut``, the channels
    left out removed), for the tiles' finer ground; None when there is none."""
    bed_cells: NDArray[np.bool_] | None = None
    """Terrain cells kept free of trees and kit: the creek beds' and the cells whose
    ground a channel's banks change (docs/spikes/110)."""
    slipways: tuple[SlipwayRamp, ...] = ()
    """The slipways graded into water that is kept (``WaterCarve.slipways`` less those
    whose water was left out)."""
    slipway_notes: tuple[str, ...] = ()
    """``WaterCarve.slipway_notes`` and a note for each slipway made a road again."""
    ramps: tuple[str, ...] = ()
    """The rapids drawn (``ReachRamp.name``)."""
    ramps_left_out: tuple[tuple[str, str], ...] = ()
    """The rapids not drawn, each with the reason."""


def _cell_min_terrain(
    h: F64,
    spec: GridSpec,
    lat: Lattice,
    r0: int,
    c0: int,
    rows: int,
    cols: int,
    where: B | None = None,
) -> F64:
    """Exact lowest terrain-mesh height over each lattice cell of a block. The terrain is
    linear on each triangle, so over a cell its minimum is at a cell corner, where a cell
    edge crosses a grid line or diagonal, or at a grid vertex inside the cell."""
    out = np.full((rows, cols), np.inf)
    step = 128
    for a in range(0, rows, step):
        b = min(rows, a + step)
        if where is None:
            lo_c, hi_c = 0, cols
        else:
            used = np.nonzero(where[a:b].any(axis=0))[0]
            if used.size == 0:
                continue
            lo_c, hi_c = int(used[0]), int(used[-1]) + 1
        out[a:b, lo_c:hi_c] = _cell_min_rows(h, spec, lat, r0 + a, c0 + lo_c, b - a, hi_c - lo_c)
    return out


def _cell_min_rows(
    h: F64, spec: GridSpec, lat: Lattice, r0: int, c0: int, rows: int, cols: int
) -> F64:
    """Lowest terrain-mesh height over each cell of the block (see ``_cell_min_terrain``),
    by the compiled module when it is installed (``_terrain_native``), the same numbers."""
    module = _terrain_native.native()
    if module is not None:
        got = _terrain_native.cell_min_rows(module, h, spec, lat, r0, c0, rows, cols)
        if got is not None:
            return got
    return _cell_min_rows_py(h, spec, lat, r0, c0, rows, cols)


def _cell_min_rows_py(
    h: F64, spec: GridSpec, lat: Lattice, r0: int, c0: int, rows: int, cols: int
) -> F64:
    """``_cell_min_rows`` in numpy: the reference."""
    xs = lat.lo + (c0 + np.arange(cols + 1)) * lat.m
    ys = lat.lo + (r0 + np.arange(rows + 1)) * lat.m
    gx, gy = np.meshgrid(xs, ys)
    hx_p = np.column_stack([gx[:, :-1].ravel(), gy[:, :-1].ravel()])
    hx_q = np.column_stack([gx[:, 1:].ravel(), gy[:, 1:].ravel()])
    horiz = min_along(h, spec, hx_p, hx_q).reshape(rows + 1, cols)
    vx_p = np.column_stack([gx[:-1, :].ravel(), gy[:-1, :].ravel()])
    vx_q = np.column_stack([gx[1:, :].ravel(), gy[1:, :].ravel()])
    vert = min_along(h, spec, vx_p, vx_q).reshape(rows, cols + 1)
    out: F64 = np.minimum(np.minimum(horiz[:-1], horiz[1:]), np.minimum(vert[:, :-1], vert[:, 1:]))
    # Grid vertices inside the block.
    x_lo, x_hi = xs[0], xs[-1]
    y_lo, y_hi = ys[0], ys[-1]
    gc = np.arange(
        max(math.ceil((x_lo - spec.x0) / spec.spacing), 0),
        min(math.floor((x_hi - spec.x0) / spec.spacing), spec.cols - 1) + 1,
    )
    gr = np.arange(
        max(math.ceil((y_lo - spec.y0) / spec.spacing), 0),
        min(math.floor((y_hi - spec.y0) / spec.spacing), spec.rows - 1) + 1,
    )
    if gc.size and gr.size:
        vr, vc = np.meshgrid(gr, gc, indexing="ij")
        vx = spec.x0 + vc.ravel() * spec.spacing
        vy = spec.y0 + vr.ravel() * spec.spacing
        cc = np.clip(np.floor((vx - lat.lo) / lat.m).astype(np.int64) - c0, 0, cols - 1)
        rr = np.clip(np.floor((vy - lat.lo) / lat.m).astype(np.int64) - r0, 0, rows - 1)
        np.minimum.at(out, (rr, cc), h[vr.ravel(), vc.ravel()])
    return out


def _grow(
    seed: tuple[int, int], free: B, todo: B, order: Sequence[str]
) -> tuple[int, int, int, int]:
    """Grow a rectangle [r0, r1) x [c0, c1) from a seed cell inside ``free``, one side at
    a time in ``order`` until no side grows, each side as far as the strip stays free and
    up to the last strip that still holds a cell to cover."""
    r0, c0 = seed
    r1, c1 = r0 + 1, c0 + 1
    rows, cols = free.shape
    grew = True
    while grew:
        grew = False
        for side in order:
            if side == "right" and c1 < cols:
                ok = free[r0:r1, c1:].all(axis=0)
                run = int(np.argmin(ok)) if not ok.all() else ok.size
                use = todo[r0:r1, c1 : c1 + run].any(axis=0)
                if use.any():
                    c1 += int(np.nonzero(use)[0][-1]) + 1
                    grew = True
            elif side == "left" and c0 > 0:
                ok = free[r0:r1, :c0].all(axis=0)[::-1]
                run = int(np.argmin(ok)) if not ok.all() else ok.size
                use = todo[r0:r1, c0 - run : c0].any(axis=0)[::-1]
                if use.any():
                    c0 -= int(np.nonzero(use)[0][-1]) + 1
                    grew = True
            elif side == "up" and r1 < rows:
                ok = free[r1:, c0:c1].all(axis=1)
                run = int(np.argmin(ok)) if not ok.all() else ok.size
                use = todo[r1 : r1 + run, c0:c1].any(axis=1)
                if use.any():
                    r1 += int(np.nonzero(use)[0][-1]) + 1
                    grew = True
            elif side == "down" and r0 > 0:
                ok = free[:r0, c0:c1].all(axis=1)[::-1]
                run = int(np.argmin(ok)) if not ok.all() else ok.size
                use = todo[r0 - run : r0, c0:c1].any(axis=1)[::-1]
                if use.any():
                    r0 -= int(np.nonzero(use)[0][-1]) + 1
                    grew = True
    return r0, r1, c0, c1


def _shore(
    carve: WaterCarve, ks: Sequence[int], lat: Lattice, r0: int, c0: int, rows: int, cols: int
) -> B:
    """Cells lying wholly in terrain triangles with a vertex in one of the regions ``ks``
    (tested at the centre and near the four corners): where the 12.5 m terrain mesh
    slopes from the carved bed up to the bank, the water's visible edge may fall outside
    the 2 m polygon, and that strip is water."""
    spec = GridSpec(carve.grade.spacing, *carve.grade.origin, *carve.node_region.shape)
    gx, gy = np.meshgrid(lat.x(np.arange(c0, c0 + cols)), lat.y(np.arange(r0, r0 + rows)))
    inset = lat.m / 2 - 1e-3
    out: B = np.ones((rows, cols), dtype=bool)
    in_regions = np.isin(carve.node_region.ravel(), np.asarray(ks))
    for dx, dy in ((0.0, 0.0), (-inset, -inset), (inset, -inset), (-inset, inset), (inset, inset)):
        hit = _carried_by(spec, in_regions, gx.ravel() + dx, gy.ravel() + dy)
        out &= hit.reshape(rows, cols)
    return out


def _carried_by(spec: GridSpec, nodes: B, x: F64, y: F64) -> B:
    """Per point: whether a grid vertex of its terrain triangle with weight over 1e-9 is
    one of ``nodes`` (flat mask of the grid), i.e. ``(nodes[idx] & (w > 1e-9)).any(1)``
    for ``idx, w = triangle_weights(spec, x, y)``, from the same expressions without
    the stacked (n, 3) arrays."""
    fx = np.clip((x - spec.x0) / spec.spacing, 0.0, spec.cols - 1.0)
    fy = np.clip((y - spec.y0) / spec.spacing, 0.0, spec.rows - 1.0)
    c = np.minimum(np.floor(fx).astype(np.int64), spec.cols - 2)
    r = np.minimum(np.floor(fy).astype(np.int64), spec.rows - 2)
    u = fx - c
    v = fy - r
    a = r * spec.cols + c
    cc = a + spec.cols
    d = cc + 1
    lower = u >= v
    # Lower triangle (a, b, d) weights (1 - u, u - v, v); upper (a, d, cc) (1 - v, u, v - u).
    hit: B = nodes[a] & (np.where(lower, 1 - u, 1 - v) > 1e-9)
    hit |= nodes[np.where(lower, a + 1, d)] & (np.where(lower, u - v, u) > 1e-9)
    hit |= nodes[np.where(lower, d, cc)] & (np.where(lower, v, v - u) > 1e-9)
    return hit


_ORDERS = (
    ("right", "up", "left", "down"),
    ("up", "right", "down", "left"),
    ("left", "down", "right", "up"),
    ("down", "left", "up", "right"),
)


MAX_QUADS = 301
"""The stock limit of water quads. Corners are shared between quads when x, y and z
match (``CWaterLevel::AddWaterLevelVertex``, gta-reversed read as documentation), so
the vertex limit is counted on distinct corners (``MAX_CORNERS``)."""
MAX_CORNERS = 1021
MAX_BLOCK_ENTRIES = 701
"""The stock vertex array and per-500 m-block plane list (module docstring)."""
WATER_BLOCK_M = 500.0
MAX_BLOCK_LIST = 700
"""The game keeps one entry per 500 m water block: a block with one plane holds it
there; a block with more points into a shared list (``m_PolyCombos``, 700 entries,
gta-reversed read as documentation) that holds its planes and an end marker. So a
block with k >= 2 planes costs k + 1 of the 700 and a block with one costs none
(``block_list_cost``). The stock water.dat costs 633 by that count; a map over it loses
the planes the list has no room for, and they are simply not there in the game
(docs/spikes/81: a band of the sea missing)."""
TOWN_REACH_M = 60.0
"""Roads within this of a water group count towards its town bonus."""
TOWN_BONUS = 3.0
"""Own choice: a water group's area counts up to this many times more when there is at
least as much road surface within ``TOWN_REACH_M`` of it as it has water (a creek
through a town, its streets and bridges beside it), in proportion below that: town
water wins over a remote pond of the same size, but a big river still beats a ditch."""

MIN_RECT_M2 = 300.0
MIN_RECT_SIDE_M = 6.0
"""Own choice: a candidate rectangle smaller than this (area or shorter side) is not
worth a quad; the fringe it would cover is filled instead (see ``cover_water``)."""
SEA_MIN_RECT_M2 = 2500.0
SEA_MIN_RECT_SIDE_M = 20.0
"""Own choice: the same for the sea, whose long shore would otherwise spend the stock
quads on slivers (Astoria: 299 of 301); a sliver of sea is filled to just above the
water instead (``SHALLOW_M``), which moves the shore by a few metres at most."""
FILL_PASSES = 3
SHALLOW_M = 1.0
"""Only grid nodes at most this far below the level are raised to fill a fringe."""


def _view(a: B, view: int) -> B:
    """The array seen from another corner (so the greedy seeds elsewhere)."""
    if view == 1:
        return a[::-1].copy()
    if view == 2:
        return a[:, ::-1].copy()
    if view == 3:
        return a.T.copy()
    return a.copy()


def _unview(
    box_: tuple[int, int, int, int], view: int, rows: int, cols: int
) -> tuple[int, int, int, int]:
    a0, a1, b0, b1 = box_
    if view == 1:
        return rows - a1, rows - a0, b0, b1
    if view == 2:
        return a0, a1, cols - b1, cols - b0
    if view == 3:
        return b0, b1, a0, a1
    return box_


def _greedy(
    todo: B, free: B, reject_small: bool, min_cells: float, min_side: int
) -> list[tuple[int, int, int, int]]:
    """Seed at the first cell to cover, grow in four side orders, keep the one covering
    most; small candidates are skipped when ``reject_small`` (their fringe is filled).
    By the compiled module when it is installed (``_terrain_native``), the same boxes."""
    module = _terrain_native.native()
    if module is not None:
        got = _terrain_native.greedy(module, todo, free, reject_small, min_cells, min_side)
        if got is not None:
            return got
    return _greedy_py(todo, free, reject_small, min_cells, min_side)


def _greedy_py(
    todo: B, free: B, reject_small: bool, min_cells: float, min_side: int
) -> list[tuple[int, int, int, int]]:
    """``_greedy`` in numpy: the reference."""
    cols = todo.shape[1]
    out: list[tuple[int, int, int, int]] = []
    while todo.any():
        seed = divmod(int(np.argmax(todo)), cols)
        best: tuple[int, int, int, int] | None = None
        best_gain = -1
        for order in _ORDERS:
            a0, a1, b0, b1 = _grow(seed, free, todo, order)
            gain = int(todo[a0:a1, b0:b1].sum())
            if gain > best_gain:
                best, best_gain = (a0, a1, b0, b1), gain
        assert best is not None
        a0, a1, b0, b1 = best
        todo[a0:a1, b0:b1] = False
        if reject_small and ((a1 - a0) * (b1 - b0) < min_cells or min(a1 - a0, b1 - b0) < min_side):
            continue
        free[a0:a1, b0:b1] = False
        out.append(best)
    return out


def _cover_blocks(
    todo: B,
    free: B,
    r0: int,
    c0: int,
    r1: int,
    c1: int,
    lat: Lattice,
    reject_small: bool,
    min_cells: float,
    min_side: int,
) -> list[tuple[int, int, int, int]]:
    """The greedy cover run inside each 500 m water block of the window on its own (the
    window's rows and columns ``r0..r1``, ``c0..c1`` of the lattice), boxes in window
    cells."""
    rows, cols = r1 - r0, c1 - c0
    size = round(WATER_BLOCK_M / lat.m)
    out: list[tuple[int, int, int, int]] = []
    for br in range(r0 // size, (r1 - 1) // size + 1):
        a_lo, a_hi = max(br * size - r0, 0), min((br + 1) * size - r0, rows)
        for bc in range(c0 // size, (c1 - 1) // size + 1):
            b_lo, b_hi = max(bc * size - c0, 0), min((bc + 1) * size - c0, cols)
            t = todo[a_lo:a_hi, b_lo:b_hi]
            if not t.any():
                continue
            f = free[a_lo:a_hi, b_lo:b_hi]
            best: list[tuple[int, int, int, int]] | None = None
            for view in range(4):
                found = _greedy(_view(t, view), _view(f, view), reject_small, min_cells, min_side)
                mapped = [_unview(b, view, a_hi - a_lo, b_hi - b_lo) for b in found]
                if best is None or len(mapped) < len(best):
                    best = mapped
            assert best is not None
            out += [(a0 + a_lo, a1 + a_lo, b0 + b_lo, b1 + b_lo) for a0, a1, b0, b1 in best]
    return out


def _group_masks(
    carve: WaterCarve,
    label: NDArray[np.int32],
    ks: Sequence[int],
    lat: Lattice,
    r0: int,
    c0: int,
    r1: int,
    c1: int,
    blockwise: bool,
    ramp_lab: NDArray[np.int32] | None = None,
) -> tuple[B, B, B, B, B]:
    """What ``_cover_group`` uses that does not depend on the heights, over its window:
    the group's own cells, the reach of its rectangles, other levels' cells, the shore
    strip (without other levels' cells) and the cells whose water is drawn: the own
    cells and the shore, or for a group of channels their own cells only: their banks
    are drawn from the channels' surface (``channelbank``, docs/spikes/110), so the
    shore is the outline, not the slope of a 12.5 m cell."""
    rows, cols = r1 - r0, c1 - c0
    block_label = label[r0:r1, c0:c1]
    mine = np.isin(block_label, ks)
    if ramp_lab is not None:
        # A rapid's band is its own water (``_cover_ramp``): to a level plane it is
        # water of another level.
        band = ramp_lab[r0:r1, c0:c1] >= 0
        mine &= ~band
        block_label = np.where(band, len(carve.levels.regions), block_label)
    if blockwise:
        # The sea's rectangles may spread anywhere in the 500 m blocks it touches where
        # the near terrain hides them: a broken coast (Lunenburg: 1,034 rings of islands
        # and coves) needed 488 quads under the river rule's 100 m reach and far-terrain
        # test and lost the whole sea to the budget (docs/spikes/81). At long range a thin
        # line of water may then show along the shore.
        size = round(WATER_BLOCK_M / lat.m)
        br = (np.arange(rows) + r0) // size
        bc = (np.arange(cols) + c0) // size
        touched = np.zeros((int(br.max()) + 1, int(bc.max()) + 1), dtype=bool)
        mr, mc = np.nonzero(mine)
        touched[br[mr], bc[mc]] = True
        reach = touched[br][:, bc]
    else:
        reach = dilate(mine, math.ceil(SPILL_MAX_M / lat.m))
    others = (block_label >= 0) & ~mine
    shore = _shore(carve, ks, lat, r0, c0, rows, cols) & ~others
    wet = mine | shore
    if ks and carve.channel_cut is not None and all(k in carve.channel_regions for k in ks):
        # A channel's water is its outline's (the shore its banks draw); under the
        # banks it may spill like any other water.
        wet = mine & ~others
    return mine, reach, others, shore, wet


def _cover_group(
    h: F64,
    spec: GridSpec,
    lod_h: F64,
    lod_spec: GridSpec,
    carve: WaterCarve,
    label: NDArray[np.int32],
    road_dry: B,
    ks: Sequence[int],
    border: int,
    reject_small: bool,
    blockwise: bool = False,
    memo: dict[str, Any] | None = None,
    ramp_lab: NDArray[np.int32] | None = None,
) -> tuple[list[WaterRect], tuple[int, int, int, int], F64, F64]:
    """Greedy cover of one level group. Returns the rectangles, counters (water cells,
    covered, spill, flooded) and the centres of water cells left uncovered.
    ``blockwise`` (the sea): rectangles are grown inside each 500 m water block on its
    own, so a block of open sea is one rectangle and costs the game's shared block list
    nothing (``MAX_BLOCK_LIST``). ``memo`` is a dict the caller keeps across the passes
    of one group: what does not depend on the heights (``_group_masks``) is made once.
    """
    levels = carve.levels
    lat = levels.build.lattice
    first = levels.regions[ks[0]]
    level = first.level_m
    pad = math.ceil(spec.spacing / lat.m) + 1
    r0 = max(min(levels.regions[k].patch.r0 for k in ks) - pad, border)
    c0 = max(min(levels.regions[k].patch.c0 for k in ks) - pad, border)
    r1 = min(
        max(levels.regions[k].patch.r0 + levels.regions[k].patch.mask.shape[0] for k in ks) + pad,
        lat.n - border,
    )
    c1 = min(
        max(levels.regions[k].patch.c0 + levels.regions[k].patch.mask.shape[1] for k in ks) + pad,
        lat.n - border,
    )
    empty = np.zeros(0)
    if r1 <= r0 or c1 <= c0:
        return [], (0, 0, 0, 0), empty, empty
    rows, cols = r1 - r0, c1 - c0
    window = (r0, c0, r1, c1, blockwise)
    if memo is not None and memo.get("window") == window:
        mine, reach, others, shore, wet = memo["masks"]
    else:
        mine, reach, others, shore, wet = _group_masks(
            carve, label, ks, lat, r0, c0, r1, c1, blockwise, ramp_lab
        )
        if memo is not None:
            memo["window"] = window
            memo["masks"] = (mine, reach, others, shore, wet)
    tmin = _cell_min_terrain(h, spec, lat, r0, c0, rows, cols, reach)
    zone = np.zeros_like(reach)
    if carve.channel_cut is not None:
        # Where a channel's banks are drawn, the ground is theirs (``channelbank``).
        from saearth.generate import channelbank

        own, vmin = channelbank.cell_min(carve.channel_cut, h, spec, lat, r0, c0, rows, cols)
        zone = own >= 0
        tmin = np.where(zone, vmin, tmin)
        if all(k in carve.channel_regions for k in ks):
            # The channel's own ground under its level is its water, the outline's
            # cells or not (the outline is measured exactly, the cells on 2 m).
            wet = wet | (np.isin(own, np.asarray(ks)) & ~others)
    lmin = (
        np.full_like(tmin, np.inf)
        if blockwise
        else _cell_min_terrain(lod_h, lod_spec, lat, r0, c0, rows, cols, reach)
    )
    roads = road_dry[r0:r1, c0:c1]
    road_z = carve.road_level[r0:r1, c0:c1]
    road_wet = roads & ~(road_z >= level + ROAD_DRY_M)
    # A channel's banks never stand under its level (``channelbank``: the lip), so its
    # water may lie under them right from the shore.
    near = (tmin >= level + HIDE_MARGIN_M) | (zone & (tmin >= level - 1e-3))
    hidden = near & (lmin >= level + HIDE_MARGIN_M)
    wet_zone = wet
    todo = wet_zone & (tmin < level) & ~road_wet
    free = (todo | (hidden & reach) | (mine & ~road_wet)) & ~others & ~road_wet
    water_cells = int(todo.sum())
    min_cells = (SEA_MIN_RECT_M2 if blockwise else MIN_RECT_M2) / (lat.m * lat.m)
    min_side = math.ceil((SEA_MIN_RECT_SIDE_M if blockwise else MIN_RECT_SIDE_M) / lat.m)
    boxes: list[tuple[int, int, int, int]] | None = None
    if blockwise:
        boxes = _cover_blocks(todo, free, r0, c0, r1, c1, lat, reject_small, min_cells, min_side)
    else:
        for view in range(4):
            found = _greedy(_view(todo, view), _view(free, view), reject_small, min_cells, min_side)
            mapped = [_unview(b, view, rows, cols) for b in found]
            if boxes is None or len(mapped) < len(boxes):
                boxes = mapped
    assert boxes is not None
    covered_mask = np.zeros_like(todo)
    rects: list[WaterRect] = []
    for a0, a1, b0, b1 in sorted(boxes):
        covered_mask[a0:a1, b0:b1] = True
        rects.append(
            WaterRect(
                float(lat.lo + (c0 + b0) * lat.m),
                float(lat.lo + (r0 + a0) * lat.m),
                float(lat.lo + (c0 + b1) * lat.m),
                float(lat.lo + (r0 + a1) * lat.m),
                level,
                first.body_id,
                first.reach,
            )
        )
    covered = int(covered_mask.sum())
    spill = int((covered_mask & ~mine).sum())
    flooded = int((covered_mask & ~(wet_zone | mine | shore) & (tmin < level)).sum())
    left = wet_zone & (tmin < level) & ~road_wet & ~covered_mask
    lr, lc = np.nonzero(left)
    return (
        rects,
        (water_cells, covered, spill, flooded),
        lat.x(lc + c0),
        lat.y(lr + r0),
    )


def _cover_ramp(
    h: F64,
    spec: GridSpec,
    lod_h: F64,
    lod_spec: GridSpec,
    carve: WaterCarve,
    label: NDArray[np.int32],
    ramp_lab: NDArray[np.int32],
    road_dry: B,
    index: int,
    border: int,
) -> tuple[list[WaterRect], int, int]:
    """The quads of one rapid (``ReachRamp``): each spans the band's whole length on its
    axis, so its two corners at each end stand at the two reaches' levels and meet
    their planes edge to edge, and runs across the flow over the lines (one lattice
    cell wide, the band's length long) that hold the rapid's own cells or ground at
    least ``HIDE_MARGIN_M`` above the surface on the full and stand-in terrain; never
    other water or a road less than ``ROAD_DRY_M`` above it. Returns the quads, the
    rapid's cells with water to draw, and how many of them no quad covers."""
    levels = carve.levels
    lat = levels.build.lattice
    m = levels.ramps[index]
    p = m.patch
    h_cells, w_cells = p.mask.shape
    lo = round((m.lo_m - lat.lo) / lat.m)
    hi = round((m.hi_m - lat.lo) / lat.m)
    if m.axis == 0:
        r0, r1, c0, c1 = p.r0, p.r0 + h_cells, lo, hi
    else:
        r0, r1, c0, c1 = lo, hi, p.c0, p.c0 + w_cells
    r0, c0 = max(r0, border), max(c0, border)
    r1, c1 = min(r1, lat.n - border), min(c1, lat.n - border)
    if r1 <= r0 or c1 <= c0:
        return [], 0, 0
    rows, cols = r1 - r0, c1 - c0
    band = ramp_lab[r0:r1, c0:c1] == index
    others = (label[r0:r1, c0:c1] >= 0) & ~band
    gx, gy = np.meshgrid(lat.x(np.arange(c0, c1)), lat.y(np.arange(r0, r1)))
    z = m.z_at(gx, gy)
    # The surface over a cell is highest at its upstream edge.
    z_top = z + abs(m.z_hi_m - m.z_lo_m) / (m.hi_m - m.lo_m) * lat.m / 2
    tmin = _cell_min_terrain(h, spec, lat, r0, c0, rows, cols)
    lmin = _cell_min_terrain(lod_h, lod_spec, lat, r0, c0, rows, cols)
    road_wet = road_dry[r0:r1, c0:c1] & ~(carve.road_level[r0:r1, c0:c1] >= z_top + ROAD_DRY_M)
    todo = band & (tmin < z) & ~road_wet
    hidden = (tmin >= z_top + HIDE_MARGIN_M) & (lmin >= z_top + HIDE_MARGIN_M)
    free = ((band | hidden) & ~others & ~road_wet) | todo
    # Lines across the flow: a row of the band (axis x) or a column (axis y).
    line_free = free.all(axis=1) if m.axis == 0 else free.all(axis=0)
    line_todo = todo.any(axis=1) if m.axis == 0 else todo.any(axis=0)
    rects: list[WaterRect] = []
    covered = np.zeros(line_free.size, dtype=bool)
    k = 0
    n = line_free.size
    while k < n:
        if not line_free[k]:
            k += 1
            continue
        j = k
        while j < n and line_free[j]:
            j += 1
        hits = np.nonzero(line_todo[k:j])[0]
        if hits.size:
            a, b = k + int(hits[0]), k + int(hits[-1]) + 1
            covered[a:b] = True
            box = (c0, c1, r0 + a, r0 + b) if m.axis == 0 else (c0 + a, c0 + b, r0, r1)
            x0, x1 = lat.lo + box[0] * lat.m, lat.lo + box[1] * lat.m
            y0, y1 = lat.lo + box[2] * lat.m, lat.lo + box[3] * lat.m
            lo_m, hi_m = (x0, x1) if m.axis == 0 else (y0, y1)
            ends = (
                float(m.z_at(np.array([lo_m]), np.array([lo_m]))[0]),
                float(m.z_at(np.array([hi_m]), np.array([hi_m]))[0]),
            )
            rects.append(
                WaterRect(
                    float(x0),
                    float(y0),
                    float(x1),
                    float(y1),
                    max(ends),
                    m.body_id,
                    m.lower,
                    axis=m.axis,
                    edge_levels=ends,
                )
            )
        k = j
    left = todo & ~(covered[:, None] if m.axis == 0 else covered[None, :])
    return rects, int(todo.sum()), int(left.sum())


def _blocks_of(q: WaterRect) -> list[tuple[int, int]]:
    """The 500 m water blocks a rectangle lies in (half-open: an edge on a block line
    does not reach into the next block)."""
    bx0 = int((q.x0 + CORE_HALF_M) // WATER_BLOCK_M)
    bx1 = math.ceil((q.x1 + CORE_HALF_M) / WATER_BLOCK_M) - 1
    by0 = int((q.y0 + CORE_HALF_M) // WATER_BLOCK_M)
    by1 = math.ceil((q.y1 + CORE_HALF_M) / WATER_BLOCK_M) - 1
    return [(bx, by) for bx in range(bx0, bx1 + 1) for by in range(by0, by1 + 1)]


def block_list_cost(rects: Sequence[WaterRect]) -> int:
    """Entries of the game's shared block list the rectangles take (``MAX_BLOCK_LIST``)."""
    per: dict[tuple[int, int], int] = {}
    for q in rects:
        for b in _blocks_of(q):
            per[b] = per.get(b, 0) + 1
    return sum(k + 1 for k in per.values() if k >= 2)


def merge_rects(rects: Sequence[WaterRect]) -> list[WaterRect]:
    """Join rectangles of one level that share a whole edge (their union is a rectangle
    of cells that were each allowed), until none do. Keeps the first one's labels."""

    def order(r: WaterRect) -> tuple[float, float, float, float]:
        return (r.y0, r.x0, r.y1, r.x1)

    out = sorted(rects, key=order)
    while True:
        any_merged = False
        for vertical in (False, True):
            if vertical:
                starts = {(r.y0, r.x0, r.x1, r.level_m): i for i, r in enumerate(out)}
            else:
                starts = {(r.x0, r.y0, r.y1, r.level_m): i for i, r in enumerate(out)}
            used: set[int] = set()
            new: list[WaterRect] = []
            for i, r in enumerate(out):
                if i in used:
                    continue
                key = (r.y1, r.x0, r.x1, r.level_m) if vertical else (r.x1, r.y0, r.y1, r.level_m)
                j = starts.get(key)
                if j is None or j == i or j in used:
                    continue
                used.update((i, j))
                new.append(replace(r, x1=out[j].x1, y1=out[j].y1))
                any_merged = True
            new.extend(r for k, r in enumerate(out) if k not in used)
            out = sorted(new, key=order)
        if not any_merged:
            return out


def _choose_groups(
    done: Sequence[tuple[float, list[int], list[WaterRect], tuple[int, int, int, int], int]],
    levels: WaterLevels,
    road_dry: B,
    max_quads: int,
) -> tuple[set[int], dict[int, str]]:
    """Which level groups get drawn, within the stock limits: quads, distinct corners
    and block-list entries. Each group scores its water area, raised by up to
    ``TOWN_BONUS`` for road surface within ``TOWN_REACH_M`` (water people see from
    streets and bridges).
    The kept set has the most total score that fits.
    Returns the kept indices and, for the others, why."""
    lat = levels.build.lattice
    reach_cells = math.ceil(TOWN_REACH_M / lat.m)
    score: list[float] = []
    for _key, ks, _rects, counts, _ in done:
        roads = 0
        for k in ks:
            p = levels.regions[k].patch
            hh, ww = p.mask.shape
            if hh == 0:
                continue
            r0, c0 = max(0, p.r0 - reach_cells), max(0, p.c0 - reach_cells)
            r1, c1 = min(lat.n, p.r0 + hh + reach_cells), min(lat.n, p.c0 + ww + reach_cells)
            local = np.zeros((r1 - r0, c1 - c0), dtype=bool)
            local[p.r0 - r0 : p.r0 - r0 + hh, p.c0 - c0 : p.c0 - c0 + ww] = p.mask
            roads += int((dilate(local, reach_cells) & road_dry[r0:r1, c0:c1]).sum())
        area = counts[0] * lat.m * lat.m
        town = min(1.0, roads * lat.m * lat.m / max(area, 1.0))
        score.append(area * (1.0 + TOWN_BONUS * town))

    def corners_of(rects: Sequence[WaterRect]) -> set[tuple[float, float, float]]:
        return {(x, y, round(z, 5)) for r in rects for (x, y, z) in r.corners()}

    def entries_of(rects: Sequence[WaterRect]) -> int:
        n = 0
        for q in rects:
            bx0 = int((q.x0 + CORE_HALF_M) // 500)
            bx1 = math.ceil((q.x1 + CORE_HALF_M) / 500) - 1
            by0 = int((q.y0 + CORE_HALF_M) // 500)
            by1 = math.ceil((q.y1 + CORE_HALF_M) / 500) - 1
            n += (bx1 - bx0 + 1) * (by1 - by0 + 1)
        return n

    # Corners are the limit that binds; groups at different levels share none, so the
    # choice is a knapsack on distinct corners: the most score that fits (exact, by
    # dynamic programming), then quads and block entries checked, dropping the least
    # score per corner until they fit.
    weight = [len(corners_of(item[2])) for item in done]
    order = sorted(range(len(done)), key=lambda i: done[i][0])
    best = [0.0] * (MAX_CORNERS + 1)
    take: list[list[bool]] = []
    for i in order:
        row = [False] * (MAX_CORNERS + 1)
        w = weight[i]
        for c in range(MAX_CORNERS, w - 1, -1):
            cand = best[c - w] + score[i]
            if cand > best[c] + 1e-9:
                best[c] = cand
                row[c] = True
        take.append(row)
    c = max(range(MAX_CORNERS + 1), key=lambda k: (best[k], -k))
    kept: set[int] = set()
    for pos in range(len(order) - 1, -1, -1):
        if take[pos][c]:
            kept.add(order[pos])
            c -= weight[order[pos]]
    why: dict[int, str] = {}
    while True:
        quads = sum(len(done[i][2]) for i in kept)
        entries = sum(entries_of(done[i][2]) for i in kept)
        listed = block_list_cost([r for i in kept for r in done[i][2]])
        if quads <= max_quads and entries <= MAX_BLOCK_ENTRIES and listed <= MAX_BLOCK_LIST:
            break
        worst = min(kept, key=lambda i: (score[i] / max(weight[i], 1), done[i][0]))
        kept.discard(worst)
        why[worst] = (
            f"quad budget: needs {len(done[worst][2])} quads"
            if quads > max_quads
            else f"block budget: needs {entries_of(done[worst][2])} entries"
            if entries > MAX_BLOCK_ENTRIES
            else f"block list budget: the kept water needs {listed} of {MAX_BLOCK_LIST}"
        )
    for i in range(len(done)):
        if i not in kept and i not in why:
            why[i] = f"corner budget: needs {weight[i]} corners ({len(done[i][2])} quads)"
    return kept, why


def cover_water(carve: WaterCarve, *, max_quads: int = MAX_QUADS) -> WaterCover:
    """Axis-aligned rectangles at each level, and the final heights.

    Regions with the same level are covered together (one plane). Cells to cover are
    those where the final terrain mesh dips below the level, inside the water polygons
    or in a terrain triangle that touches their water (the 12.5 m mesh's shoreline can
    fall a few metres outside the 2 m polygon). A rectangle may also use cells whose
    terrain is at least ``HIDE_MARGIN_M`` above the level on the full terrain mesh and on
    the stand-in (every ``LOD_STRIDE``-th sample), within ``SPILL_MAX_M`` of its water,
    so spill under banks stays hidden near and far. Never usable: other levels' water,
    roads and bridge decks where the surface is less than ``ROAD_DRY_M`` above the level, and
    the ``BORDER_M`` strip along the box edge. Rectangles of one group never overlap.

    Greedy: seed at the first uncovered cell, grow in four side orders, keep the one
    covering most. A candidate smaller than ``MIN_RECT_M2`` / ``MIN_RECT_SIDE_M`` is a
    fringe: instead of a quad, its shallow grid nodes (not under roads) are raised to
    the level plus ``LIP_M`` so the terrain hides it, and the group is covered again (up
    to ``FILL_PASSES`` times; the last pass keeps every rectangle). Raising never floods
    anything. Then the groups to draw are chosen within the stock limits, water people
    will see first (``_choose_groups``); the others are dropped whole and their ground
    restored to the road-graded heights (listed in ``dropped_regions``). A slipway
    graded into a region left out, or into one with no quad left, is a road again
    (``_unramp``). Hand ``cover.grade`` to ``build_road_meshes``.
    """
    levels = carve.levels
    lat = levels.build.lattice
    h = np.asarray(carve.grade.heights, dtype=np.float64).copy()
    spec = GridSpec(carve.grade.spacing, *carve.grade.origin, h.shape[0], h.shape[1])
    if spec.spacing < LATTICE_M:
        raise ValueError("grid spacing must be at least the 2 m water lattice")
    label, _ = _region_lookup(levels)
    road_dry = carve.road_dry.full(lat.n)
    border = round(BORDER_M / lat.m)
    groups: dict[float, list[int]] = {}
    for k, region in enumerate(levels.regions):
        if region.patch.mask.size and k not in carve.creek_regions:
            # Levels within ``LEVEL_SNAP_M`` are one plane: adjacent pieces of one river
            # then share their corners (the stock limit that binds).
            groups.setdefault(round(region.level_m / LEVEL_SNAP_M) * LEVEL_SNAP_M, []).append(k)
    by_size = sorted(
        groups.items(),
        key=lambda kv: (-sum(levels.regions[k].patch.area_m2 for k in kv[1]), kv[0]),
    )
    done: list[tuple[float, list[int], list[WaterRect], tuple[int, int, int, int], int]] = []
    filled = 0
    ramp_lab = _ramp_lookup(levels) if levels.ramps else None
    # The fringe fill never raises ground at a rapid, nor a bed node of a river too
    # narrow for its bed to reach full depth (under twice its ``BED_RAMP_M``) whose four
    # grid neighbours are all its river's water (no shore fringe): a raised node there
    # is a dry bar across the river.
    body_of = {b.id: i for i, b in enumerate(levels.build.bodies)}
    reg_body = np.array([body_of.get(r.body_id, -1) for r in levels.regions] + [-1])
    reg_river = np.array(
        [
            r.kind in ("river", "canal")
            and r.patch.mask.size > 0
            and _mean_width(r.patch.mask, lat) < 2 * BED_RAMP_M[r.kind]
            for r in levels.regions
        ]
        + [False]
    )
    nb = reg_body[np.where(carve.node_region >= 0, carve.node_region, -1)]
    bed_nodes = reg_river[np.where(carve.node_region >= 0, carve.node_region, -1)] & (nb >= 0)
    bed_nodes[0, :] = bed_nodes[-1, :] = False
    bed_nodes[:, 0] = bed_nodes[:, -1] = False
    inner = bed_nodes[1:-1, 1:-1]
    same = nb[1:-1, 1:-1]
    for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        inner &= nb[1 + dr : nb.shape[0] - 1 + dr, 1 + dc : nb.shape[1] - 1 + dc] == same
    joint_nodes = np.zeros(h.shape, dtype=bool)
    if ramp_lab is not None:
        near_band = dilate(ramp_lab >= 0, math.ceil(spec.spacing / lat.m) + 1)
        nx = np.clip(
            np.floor((spec.x0 + np.arange(spec.cols) * spec.spacing - lat.lo) / lat.m).astype(
                np.int64
            ),
            0,
            lat.n - 1,
        )
        ny = np.clip(
            np.floor((spec.y0 + np.arange(spec.rows) * spec.spacing - lat.lo) / lat.m).astype(
                np.int64
            ),
            0,
            lat.n - 1,
        )
        joint_nodes = near_band[np.ix_(ny, nx)]
    for key, ks in by_size:
        level = levels.regions[ks[0]].level_m
        memo: dict[str, Any] = {}  # the group's masks, made once for all its passes
        # A channel's banks are its own surface: no fringe of the grid to fill.
        channel_group = carve.channel_cut is not None and all(
            k in carve.channel_regions for k in ks
        )
        for attempt in range(FILL_PASSES + 1):
            lod_h = h[::LOD_STRIDE, ::LOD_STRIDE]
            lod_spec = GridSpec(
                spec.spacing * LOD_STRIDE, spec.x0, spec.y0, lod_h.shape[0], lod_h.shape[1]
            )
            last = attempt == FILL_PASSES or channel_group
            # The sea's rectangles reach the border: the game's own ocean begins there
            # at the same level (its border corners are forced to Z 0, which is the
            # sea's level under the sea datum).
            is_sea = any(levels.regions[k].kind == "sea" for k in ks)
            edge = 0 if is_sea else border
            rects, counts, lx, ly = _cover_group(
                h,
                spec,
                lod_h,
                lod_spec,
                carve,
                label,
                road_dry,
                ks,
                edge,
                not last,
                is_sea,
                memo,
                ramp_lab=ramp_lab,
            )
            if last or lx.size == 0:
                break
            idx, w = triangle_weights(spec, lx, ly)
            nodes = np.unique(idx[w > 1e-9])
            flat = h.ravel()
            ok = (flat[nodes] >= level - SHALLOW_M) & ~carve.road_nodes.ravel()[nodes]
            ok &= ~joint_nodes.ravel()[nodes] & ~bed_nodes.ravel()[nodes]
            nodes = nodes[ok & (flat[nodes] < level + LIP_M)]
            if nodes.size == 0:
                rects, counts, lx, ly = _cover_group(
                    h,
                    spec,
                    lod_h,
                    lod_spec,
                    carve,
                    label,
                    road_dry,
                    ks,
                    edge,
                    False,
                    is_sea,
                    memo,
                    ramp_lab=ramp_lab,
                )
                break
            flat[nodes] = level + LIP_M
            filled += int(nodes.size)
        done.append((key, ks, merge_rects(rects), counts, int(lx.size)))

    # Rapids: each goes with its lower reach's level group, so the budget keeps or drops
    # them together; one whose upper reach is dropped is dropped after (below).
    ramp_of: dict[int, int] = {}
    ramp_cells: dict[int, tuple[int, int]] = {}
    region_index = {(r.body_id, r.reach): k for k, r in enumerate(levels.regions)}
    if ramp_lab is not None:
        lod_h = h[::LOD_STRIDE, ::LOD_STRIDE]
        lod_spec = GridSpec(
            spec.spacing * LOD_STRIDE, spec.x0, spec.y0, lod_h.shape[0], lod_h.shape[1]
        )
        item_of = {k: i for i, item in enumerate(done) for k in item[1]}
        for i, ramp in enumerate(levels.ramps):
            lower = region_index.get((ramp.body_id, ramp.lower))
            if lower is None or lower not in item_of:
                continue
            rects, wanted, missed = _cover_ramp(
                h, spec, lod_h, lod_spec, carve, label, ramp_lab, road_dry, i, border
            )
            ramp_cells[i] = (wanted, missed)
            j = item_of[lower]
            key, ks, item_rects, counts, uncovered = done[j]
            for q in rects:
                ramp_of[id(q)] = i
            done[j] = (
                key,
                ks,
                [*item_rects, *rects],
                (counts[0] + wanted, counts[1] + wanted - missed, counts[2], counts[3]),
                uncovered + missed,
            )

    # Budget: the stock limits (quads, distinct corners, block entries), water people
    # will see first (docs/spikes/46, see ``_choose_groups``).
    dropped: list[tuple[str, str]] = []
    before = np.asarray(carve.before, dtype=np.float64)
    keep_idx, why_not = _choose_groups(done, levels, road_dry, max_quads)
    kept = [done[i] for i in sorted(keep_idx)]
    kept_regions = {k for item in kept for k in item[1]}
    ramps_drawn: list[str] = []
    ramps_out: list[tuple[str, str]] = []
    for i, ramp in enumerate(levels.ramps):
        upper = region_index.get((ramp.body_id, ramp.upper))
        lower = region_index.get((ramp.body_id, ramp.lower))
        if lower not in kept_regions:
            ramps_out.append((ramp.name, "its lower reach is left out"))
        elif upper not in kept_regions:
            ramps_out.append((ramp.name, "its upper reach is left out"))
        elif i not in ramp_cells or ramp_cells[i][0] == 0:
            ramps_out.append((ramp.name, "no water to draw on it"))
        elif not any(ramp_of.get(id(q)) == i for item in kept for q in item[2]):
            ramps_out.append((ramp.name, "no quad fits between its banks"))
        else:
            ramps_drawn.append(ramp.name)
    dead = {
        i
        for i, ramp in enumerate(levels.ramps)
        if region_index.get((ramp.body_id, ramp.upper)) not in kept_regions
    }
    if dead:
        kept = [
            (key, ks, [q for q in rects if ramp_of.get(id(q), -1) not in dead], counts, unc)
            for key, ks, rects, counts, unc in kept
        ]
    for i, item in enumerate(done):
        if i in keep_idx:
            continue
        _key, ks, rects, _, _ = item
        restore = np.isin(carve.node_region, ks)
        if carve.bank_region is not None:
            # Its graded bank too: no water beside it any more.
            restore |= np.isin(carve.bank_region, ks)
        h[restore] = np.maximum(h[restore], before[restore])
        for k in ks:
            reg = levels.regions[k]
            dropped.append((f"{reg.body_id}#{reg.reach}", why_not[i]))
    done = kept
    # A channel left out is a dry bed instead (docs/spikes/110): its ground is grooved
    # like a creek's (``channelbank``), with no water.
    creek_cells = None
    dropped_names = {d for d, _ in dropped}
    as_creeks = [
        f"{levels.regions[k].body_id}#{levels.regions[k].reach}"
        for k in sorted(carve.channel_regions)
        if f"{levels.regions[k].body_id}#{levels.regions[k].reach}" in dropped_names
    ]
    dropped_ks = [
        k
        for k, r in enumerate(levels.regions)
        if f"{r.body_id}#{r.reach}" in {d for d, _ in dropped}
    ]
    # A slipway into water that is not drawn runs into no water: it is a road again.
    dry_ks = set(dropped_ks) | {k for _, ks, rects, _, _ in done if not rects for k in ks}
    profiles, node_heights, slipways, unramp_notes = _unramp(carve, h, dry_ks)
    final_bed = (
        carve.bed
        & (np.asarray(carve.levels_at_nodes) > h)
        & ~np.isin(carve.node_region, dropped_ks)
    )
    # Groups whose water was filled away entirely (narrow fringes only).
    hidden_regions = [
        f"{levels.regions[k].body_id}#{levels.regions[k].reach}"
        for _, ks, rects, _, _ in done
        if not rects
        for k in ks
    ]
    rects_all = sorted(
        (r for d in done for r in d[2]), key=lambda r: (r.body_id, r.reach, r.y0, r.x0)
    )
    water_cells = sum(d[3][0] for d in done)
    covered = sum(d[3][1] for d in done)
    spill = sum(d[3][2] for d in done)
    flooded = sum(d[3][3] for d in done)
    uncovered = sum(d[4] for d in done)
    corners = {(x, y, round(z, 5)) for r in rects_all for (x, y, z) in r.corners()}
    blocks: set[tuple[int, int]] = set()
    entries = 0
    for q in rects_all:
        bx0 = int((q.x0 + CORE_HALF_M) // 500)
        bx1 = math.ceil((q.x1 + CORE_HALF_M) / 500) - 1
        by0 = int((q.y0 + CORE_HALF_M) // 500)
        by1 = math.ceil((q.y1 + CORE_HALF_M) / 500) - 1
        for bx in range(bx0, bx1 + 1):
            for by in range(by0, by1 + 1):
                blocks.add((bx, by))
                entries += 1
    cell = lat.m * lat.m
    diff = h - np.asarray(carve.grade.heights, dtype=np.float64)
    grade = replace(
        carve.grade,
        heights=h.astype(np.float32),
        profiles=profiles,
        node_heights=node_heights,
        max_raise_m=max(carve.grade.max_raise_m, float(diff.max()) if diff.size else 0.0),
    )
    kept_cut = (
        None
        if carve.channel_cut is None
        else carve.channel_cut.as_dry(
            [
                k
                for k in sorted(carve.channel_regions)
                if f"{levels.regions[k].body_id}#{levels.regions[k].reach}" in dropped_names
            ]
        )
    )
    bed_cells = None
    if kept_cut is not None and not kept_cut.empty:
        from saearth.generate import channelbank

        changed = channelbank.channel_ground(h, spec.spacing, (spec.x0, spec.y0), kept_cut, 0.0)
        bed_cells = changed.changed if bed_cells is None else bed_cells | changed.changed
    return WaterCover(
        rects=tuple(rects_all),
        unique_corners=len(corners),
        block_entries=entries,
        blocks_used=len(blocks),
        water_area_m2=water_cells * cell,
        covered_area_m2=covered * cell,
        spill_area_m2=spill * cell,
        uncovered_area_m2=uncovered * cell,
        flooded_dry_m2=flooded * cell,
        grade=grade,
        filled_nodes=filled,
        dropped_regions=tuple(dropped),
        bed=final_bed,
        narrow_bed=final_bed
        & np.isin(carve.node_region, sorted(carve.channel_regions | carve.creek_regions)),
        hidden_regions=tuple(hidden_regions),
        block_list=block_list_cost(rects_all),
        creek_cells=creek_cells,
        creeks=tuple(
            f"{levels.regions[k].body_id}#{levels.regions[k].reach}"
            for k in sorted(carve.creek_regions)
        ),
        channels=tuple(
            f"{levels.regions[k].body_id}#{levels.regions[k].reach}"
            for k in sorted(carve.channel_regions)
        ),
        channels_as_creeks=tuple(as_creeks),
        channel_cut=kept_cut,
        bed_cells=bed_cells,
        slipways=slipways,
        slipway_notes=(*carve.slipway_notes, *unramp_notes),
        ramps=tuple(ramps_drawn),
        ramps_left_out=tuple(ramps_out),
    )


def _unramp(
    carve: WaterCarve, h: F64, dry: Collection[int]
) -> tuple[
    Mapping[str, EdgeProfile], Mapping[str, float], tuple[SlipwayRamp, ...], tuple[str, ...]
]:
    """Make the slipways into the regions ``dry`` (left out, or with no quad left)
    roads again: each one's profile and water-end node height as they were before
    ``carve_water`` graded it down, and the grid nodes it sank (``h``, changed in place)
    no lower than before it sank them, except a node another, kept, slipway sank or a
    node of water that is kept. Slipways in edge ID order (rule 8). Returns the
    profiles, the node heights, the kept slipways and a note per slipway undone."""
    profiles = dict(carve.grade.profiles)
    node_heights = dict(carve.grade.node_heights)
    kept: list[SlipwayRamp] = []
    gone: list[SlipwayRamp] = []
    for r in sorted(carve.slipways, key=lambda q: q.edge_id):
        (gone if r.region in dry and r.before is not None else kept).append(r)
    if not gone:
        return profiles, node_heights, tuple(carve.slipways), ()
    held = {i for r in kept for i in r.nodes}
    flat = h.ravel()
    region = carve.node_region.ravel()
    notes = []
    for r in gone:
        assert r.before is not None
        profiles[r.edge_id] = r.before
        if r.node_z is None:
            node_heights.pop(r.water_node, None)
        elif r.water_node:
            node_heights[r.water_node] = r.node_z
        idx = np.asarray(r.nodes, dtype=np.int64)
        was = np.asarray(r.sunk_from, dtype=np.float64)
        if idx.size == was.size and idx.size:
            ok = np.asarray([i not in held for i in r.nodes], dtype=bool)
            ok &= (region[idx] < 0) | np.isin(region[idx], sorted(dry))
            flat[idx[ok]] = np.maximum(flat[idx[ok]], was[ok])
        reg = carve.levels.regions[r.region]
        notes.append(
            f"slipway {r.edge_id}: its water ({reg.body_id}#{reg.reach}) is not drawn "
            "(the stock water limits), left as a road"
        )
    return (
        dict(sorted(profiles.items())),
        dict(sorted(node_heights.items())),
        tuple(sorted(kept, key=lambda q: q.edge_id)),
        tuple(notes),
    )


@dataclass(frozen=True)
class CoverCheck:
    """An independent check of a cover against the final grid, on a 1 m point lattice
    inside every rectangle."""

    points: int
    flooded_dry_m2: float
    """Area outside every water polygon, and not in a terrain triangle that touches
    that water, whose terrain mesh is below the rectangle's level (dry land under
    water)."""
    flooded_lod_m2: float
    """The same against the stand-in terrain (every ``LOD_STRIDE``-th sample)."""
    missed_water_m2: float
    """Area inside water polygons, terrain below the level, under no rectangle."""
    overlap_m2: float
    """Area covered by two rectangles."""


def check_cover(carve: WaterCarve, cover: WaterCover, *, step: float = 1.0) -> CoverCheck:
    levels = carve.levels
    lat = levels.build.lattice
    h = np.asarray(cover.grade.heights, dtype=np.float64)
    spec = GridSpec(cover.grade.spacing, *carve.grade.origin, h.shape[0], h.shape[1])
    lod_h = h[::LOD_STRIDE, ::LOD_STRIDE]
    lod_spec = GridSpec(spec.spacing * LOD_STRIDE, spec.x0, spec.y0, lod_h.shape[0], lod_h.shape[1])
    label, _lvl = _region_lookup(levels)
    ramp_lab = _ramp_lookup(levels) if levels.ramps else None
    road = carve.road_dry.full(lat.n)
    dropped = {name for name, _ in cover.dropped_regions}
    count = np.zeros((lat.n * 2, lat.n * 2), dtype=np.int16) if step == 1.0 else None
    flooded = flooded_lod = 0
    total = 0
    for r in cover.rects:
        xs = np.arange(r.x0 + step / 2, r.x1, step)
        ys = np.arange(r.y0 + step / 2, r.y1, step)
        gx, gy = np.meshgrid(xs, ys)
        x, y = gx.ravel(), gy.ravel()
        total += x.size
        cc = np.clip(np.floor((x - lat.lo) / lat.m).astype(np.int64), 0, lat.n - 1)
        rr = np.clip(np.floor((y - lat.lo) / lat.m).astype(np.int64), 0, lat.n - 1)
        if r.sloped:
            ks = [
                k
                for k, g in enumerate(levels.regions)
                if g.body_id == r.body_id
                and min(abs(g.level_m - lv) for lv in r.edge_levels) < 1e-6
            ]
        else:
            ks = [k for k, g in enumerate(levels.regions) if abs(g.level_m - r.level_m) < 1e-6]
        near_water = _carried_by(spec, np.isin(carve.node_region.ravel(), ks), x, y)
        dry = (label[rr, cc] < 0) & ~near_water
        z = sample_triangles(h, spec, x, y)
        zl = sample_triangles(lod_h, lod_spec, x, y)
        top = r.z_at(x, y)
        flooded += int((dry & (z < top)).sum())
        flooded_lod += int((dry & (zl < top)).sum())
        if count is not None:
            ci = np.floor((x - lat.lo) / step).astype(np.int64)
            ri = np.floor((y - lat.lo) / step).astype(np.int64)
            np.add.at(count, (ri, ci), 1)
    missed = 0
    for k, region in enumerate(levels.regions):
        p = region.patch
        if p.mask.size == 0 or f"{region.body_id}#{region.reach}" in dropped:
            continue
        if k in carve.creek_regions:
            continue  # a creek is ground, never water
        rr, cc = np.nonzero(p.mask)
        x = lat.x(cc + p.c0)
        y = lat.y(rr + p.r0)
        border_ok = (np.abs(x) < lat.hi - BORDER_M) & (np.abs(y) < lat.hi - BORDER_M)
        surface = np.full(x.size, region.level_m)
        if ramp_lab is not None:
            on = ramp_lab[rr + p.r0, cc + p.c0]
            for i in np.unique(on[on >= 0]):
                sel = on == i
                surface[sel] = levels.ramps[int(i)].z_at(x[sel], y[sel])
        wet = sample_triangles(h, spec, x, y) < surface
        roads = road[rr + p.r0, cc + p.c0] & ~(
            carve.road_level[rr + p.r0, cc + p.c0] >= region.level_m + ROAD_DRY_M
        )
        if count is not None:
            ci = np.floor((x - lat.lo) / step).astype(np.int64)
            ri = np.floor((y - lat.lo) / step).astype(np.int64)
            missed += int((wet & border_ok & ~roads & (count[ri, ci] == 0)).sum()) * 4
        del k
    overlap = int((count > 1).sum()) if count is not None else 0
    a = step * step
    return CoverCheck(total, flooded * a, flooded_lod * a, float(missed), overlap * a)


# --------------------------------------------------------------------------------------
# Levels the stock limits can draw
# --------------------------------------------------------------------------------------

STEP_GROW_M = 0.5
"""How much a river's reach step grows each time the stock limits leave out one of its
reaches (``fit_water``)."""
STEP_MAX_M = 4.0
"""Own choice: the largest reach step ``fit_water`` gives a river. A river still losing
reaches at this step keeps the gaps (noted)."""


@dataclass(frozen=True, eq=False)
class WaterFit:
    """``estimate_levels``, ``carve_water`` and ``cover_water`` run until no river that
    is not narrow has a gap (``fit_water``)."""

    levels: WaterLevels
    carve: WaterCarve
    cover: WaterCover
    steps: Mapping[str, float]
    """Body ID -> the reach step it was given in place of ``REACH_STEP_M``."""
    gaps: tuple[str, ...] = ()
    """Bodies still with a gap at ``STEP_MAX_M``."""

    def note(self) -> str:
        if not self.steps:
            return "every river drawn whole at its reach step"
        grown = ", ".join(f"{b} {s:g} m" for b, s in sorted(self.steps.items()))
        text = f"reach steps grown so no river has a gap where a reach was left out: {grown}"
        if self.gaps:
            text += f"; still a gap at {STEP_MAX_M:g} m: {', '.join(self.gaps)}"
        return text


def _gapped_rivers(levels: WaterLevels, cover: WaterCover) -> list[str]:
    """River and canal bodies that are not narrow and have a gap: a reach the stock
    limits left out between two reaches that are drawn. A narrow body's reach left out
    is a creek bed by design (``CREEK_WIDTH_M``, spike 110), and a reach left out at
    either end of a river only shortens it (longer reaches would not draw a costly
    head reach either: they would coarsen the whole river for nothing); a gap in a
    river's middle is dry ground between two pools."""
    lat = levels.build.lattice
    wide = {
        b.id
        for b in levels.build.bodies
        if b.kind in ("river", "canal") and _mean_width(b.patch.mask, lat) >= CHANNEL_WIDTH_M
    }
    dropped = {name for name, _ in cover.dropped_regions}
    kept: dict[str, list[int]] = {}
    lost: dict[str, list[int]] = {}
    for r in levels.regions:
        if r.body_id in wide:
            side = lost if f"{r.body_id}#{r.reach}" in dropped else kept
            side.setdefault(r.body_id, []).append(r.reach)
    return sorted(
        b
        for b, reaches in lost.items()
        if b in kept and any(min(kept[b]) < k < max(kept[b]) for k in reaches)
    )


def fit_water(
    build: WaterBuild,
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    road_grade: GradeResult,
    graph: RoadGraph,
    *,
    slipways: Collection[str] = (),
) -> WaterFit:
    """Levels, carve and cover, with no gap in a river that is not narrow.

    A river falling through a map steps down in reaches of ``REACH_STEP_M``, and every
    reach is a water plane of its own whose rectangles share no corner with the next
    one. On a long mountain river the reaches alone can need as many corners as the
    stock file holds (Durango: its river in 24 reaches needs about 1,020 of the 1,021),
    and the cover then leaves reaches out, which leaves dry gaps in the river. Here the
    step of each river with a gap (``_gapped_rivers``) grows by ``STEP_GROW_M`` and the
    three steps run again, until no river has a gap or its step reaches ``STEP_MAX_M``.
    Fewer, longer reaches stand a little lower under their upstream end, which is a
    better look than a river with holes in it. A map with no such gap runs once and is
    unchanged."""
    steps: dict[str, float] = {}
    while True:
        levels = estimate_levels(build, heights, spacing, origin, body_steps=steps)
        carve = carve_water(road_grade, graph, levels, slipways=slipways)
        cover = cover_water(carve)
        gapped = _gapped_rivers(levels, cover)
        grow = [b for b in gapped if steps.get(b, REACH_STEP_M) < STEP_MAX_M - 1e-9]
        if not grow:
            return WaterFit(levels, carve, cover, dict(sorted(steps.items())), tuple(gapped))
        for b in grow:
            steps[b] = min(STEP_MAX_M, steps.get(b, REACH_STEP_M) + STEP_GROW_M)


# --------------------------------------------------------------------------------------
# The water as built
# --------------------------------------------------------------------------------------


class BuiltWater:
    """The water a build draws, for stages that put things on it: at a point, the level
    of the rectangle drawn over it and how deep the final ground lies under that level.
    Both are what the game shows, not what the map data outlines: a mapped outline can
    hold ground the carve left dry (a road, a bank, a body dropped for the budget), and
    a rectangle can spill under a bank that stands above it."""

    def __init__(
        self,
        rects: Sequence[WaterRect],
        heights: NDArray[np.floating],
        spacing: float,
        origin: tuple[float, float],
    ) -> None:
        """``heights`` is the final grid in the rectangles' own datum (real elevation,
        as ``WaterCover.grade``, after every later change to the ground)."""
        self.rects = tuple(rects)
        self.heights = np.asarray(heights, dtype=np.float64)
        self.spec = GridSpec(
            float(spacing),
            float(origin[0]),
            float(origin[1]),
            self.heights.shape[0],
            self.heights.shape[1],
        )

    def level(self, x: F64, y: F64) -> F64:
        """The water level drawn over each point (the highest when planes overlap);
        NaN where no water is drawn."""
        px = np.asarray(x, dtype=np.float64)
        py = np.asarray(y, dtype=np.float64)
        out = np.full(px.shape, np.nan)
        for r in self.rects:
            hit = (px >= r.x0) & (px <= r.x1) & (py >= r.y0) & (py <= r.y1)
            if hit.any():
                out[hit] = np.fmax(out[hit], r.z_at(px[hit], py[hit]))
        return out

    def on_rapid(self, x: F64, y: F64) -> B:
        """Points on a rapid between two reaches (a sloped quad, ``ReachRamp``)."""
        px = np.asarray(x, dtype=np.float64)
        py = np.asarray(y, dtype=np.float64)
        out = np.zeros(px.shape, dtype=bool)
        for r in self.rects:
            if r.sloped:
                out |= (px >= r.x0) & (px <= r.x1) & (py >= r.y0) & (py <= r.y1)
        return out

    def depth(self, x: F64, y: F64) -> F64:
        """Water depth at each point: the drawn level less the terrain mesh. Zero or
        less where the ground stands at or above the level; ``-inf`` where no water is
        drawn. Zero on a rapid (``on_rapid``): nothing is put afloat on falling water."""
        px = np.asarray(x, dtype=np.float64)
        py = np.asarray(y, dtype=np.float64)
        lv = self.level(px, py)
        ground = sample_triangles(self.heights, self.spec, px.ravel(), py.ravel()).reshape(px.shape)
        out: F64 = np.where(np.isfinite(lv), lv - ground, -np.inf)
        out = np.where(self.on_rapid(px, py) & np.isfinite(out), np.minimum(out, 0.0), out)
        return out
