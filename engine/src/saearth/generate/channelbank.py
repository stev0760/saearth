"""The ground of narrow channels: banks that follow the stream's own line
(docs/spikes/110, the smooth shore).

A channel (``water.carve_water``: a narrow river or canal reach at least
``water.CREEK_WIDTH_M`` wide) is not cut into the 12.5 m terrain grid. Its shape is a
surface in the plane instead, ``ChannelCut.visible``: at a point near the channel the
ground drawn is the terrain cut down to a bed under the reach's level inside the mapped
outline, rising from the water's edge as a bank to the terrain around. The shore, where
that ground crosses the water's level, is the mapped outline itself; the water's
rectangles may lie wide under the banks, as the stock map's do, and the banks hide them.

- **The cut.** At a point, ``sd`` is its signed distance to the outline (negative
  inside; a centreline river's to its line less half its width). Inside, the bed is the
  level less ``DEPTH_M``, reached from the edge at the bank's slope. Outside, the bank
  rises at ``BANK_SLOPE`` (and steeper further out, ``BANK_CURVE``) until it meets the
  terrain, which it never raises, except for a lip ``LIP_M`` over the level in the first
  ``LEVEE_M`` outside, so the water never shows on ground lower than its level beside
  the stream.
- **Which channel.** Each point belongs to the reach whose water lies nearest
  (``ZONE_M`` at most), found on the water's 2 m lattice; a point nearest to other water
  (a broad river at a mouth, a creek) or to none is not cut.
- **Reach steps.** Where a reach meets a lower reach of the same stream, its ground in
  the last ``SILL_M`` (inside the outline and its lip) stays ``SILL_LIFT_M`` over its
  own level: a weir, and the upper water ends on it.
- **Roads.** The ground of a road that is not a bridge (half width plus shoulder) is
  never cut; from its edge the bank may fall at most ``ROAD_SLOPE`` (1:1).

``channel_ground`` turns the cut into drawn ground for the tiles: every terrain cell
where the cut changes the ground is drawn as a finer mesh (``SUB`` by ``SUB`` squares
per cell, the grid's own diagonal), and every cell next to one as its plain ground on
the same finer squares (shared edges then have the same vertices). Under them the
grid's nodes inside that area are lowered below the finer ground, so the plain grid,
which stays in the model and its collision, never shows through; the area's outer
edge is plain grid, so the finer ground meets the terrain without a gap.
Deterministic: array work in fixed order.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.surfaces import Surface
from saearth.model import coords

if TYPE_CHECKING:
    from saearth.generate.water import Lattice, WaterLevels

F64 = NDArray[np.float64]
B = NDArray[np.bool_]

DEPTH_M = 1.0
"""Own choice: the bed lies this far under the reach's level, reached at the bank's
slope (2 m in from the edge)."""
BANK_SLOPE = 0.5
BANK_CURVE = 0.05
"""Own choice: the bank rises at 1:2 at the water's edge and steeper further out (by
``BANK_CURVE`` per metre), so a stream in a valley side is not a trench of half the
valley's width."""
LIP_M = 0.15
LEVEE_M = 3.0
"""Own choice: the first ``LEVEE_M`` outside the outline stand at least ``LIP_M`` over
the level (the lip reached at the bank's slope). One slope through the shore keeps the
line where the drawn ground meets the water on the outline (a kink there would draw a
zigzag on the finer ground's 2 m triangles)."""
ZONE_M = 30.0
"""Points further than this from a channel's water are never cut."""
SILL_M = 4.0
SILL_LIFT_M = 0.1
"""At a reach step the upper reach's last ``SILL_M`` stay this far over its level."""
ROAD_SLOPE = 1.0
ROAD_REACH_M = 40.0
"""The bank falls from a road's edge at most 1:1, measured up to this far from the
road's line."""
SUB = 6
"""Squares per terrain cell side in the finer ground (12.5 m / 6: about 2.1 m)."""
SUB_COL = 3
"""Squares per terrain cell side in the finer ground's collision where it is not flat
(12.5 m / 3: about 4.2 m; a divisor of ``SUB``, so its vertices are the drawn
ground's). Measured in game (docs/spikes/110): the drawn ground's own squares as
collision cost about 40 % of the frame rate along Bellefonte's channels; the game's
line tests try every face of a tile's collision."""
COL_FLAT_M = 0.1
"""A changed cell whose drawn ground lies within this of the two triangles through its
corners collides as those two triangles (the flat bed under the water, the plain
ground beside a groove)."""
CHANGED_M = 1e-3
"""A cell is drawn finer when the cut moves its ground by more than this anywhere."""
UNDER_M = 0.5
"""The plain grid under the finer ground lies at least this far under it."""
BED_LOOK_M = 0.5
"""Finer faces whose three corners lie this far under the water's level are drawn as
bed (stones), the shallower ones as bank: the change of look lies under the water,
not as teeth along the shore."""
BUCKET_M = 32.0

BED_SURFACE = Surface.RIVER_BED
WET_SURFACE = Surface.CREEK_BED
"""The ground classes whose looks the faces under the water, and the wet strip and dry
beds, are drawn with."""

DRY_DEPTH_M = 0.5
DRY_RAMP_M = 1.0
"""Own choice: a dry bed (a creek, or a channel the stock limits leave out) is a groove
this deep under the ground inside its outline, reached this far in from its edge."""
DRY_ZONE_M = 8.0
"""Points further than this from a dry bed's water cells are never grooved."""
WET_M = 0.4
WET_REACH_M = 3.0
"""Ground less than ``WET_M`` over the water's level and at most ``WET_REACH_M`` from
the outline is drawn wet (the creek bed's dark stones): the strip along the
waterline."""
MIN_RING_M2 = 100.0
"""Outline rings (a member polygon, an island) smaller than this are not shores: a
tiny island or scrap of outline would draw a grass speck in the water."""
SIMPLIFY_M = 1.0
"""Outlines are simplified (Douglas-Peucker) within this tolerance: notches and
spikes narrower than about a metre are smoothed away."""

FACE_GROUND = 0
FACE_BED = 2
FACE_WET = 3
"""Wet strip along the waterline (``WET_M``)."""
FACE_DRY = 4
"""A dry bed's groove."""


def _shift(a: NDArray[Any], dr: int, dc: int, fill: object) -> NDArray[Any]:
    """``a`` moved by (dr, dc): out[r, c] = a[r - dr, c - dc]."""
    out = np.full_like(a, fill)
    rows, cols = a.shape
    rs = slice(max(dr, 0), rows + min(dr, 0))
    rd = slice(max(-dr, 0), rows + min(-dr, 0))
    cs = slice(max(dc, 0), cols + min(dc, 0))
    cd = slice(max(-dc, 0), cols + min(-dc, 0))
    out[rs, cs] = a[rd, cd]
    return out


_STEPS8 = ((0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1))


def _grow_labels(label: NDArray[np.int32], steps: int) -> NDArray[np.int32]:
    """Every unlabelled cell within ``steps`` cells (8-neighbour rings) of a labelled one
    takes the label of the first neighbour in ``_STEPS8`` order that had one the ring
    before: a deterministic nearest label."""
    out = label.copy()
    for _ in range(steps):
        before = out.copy()
        for dr, dc in _STEPS8:
            moved = _shift(before, dr, dc, -1)
            take = (out < 0) & (moved >= 0)
            out[take] = moved[take]
    return out


def _dilate8(mask: B, steps: int) -> B:
    out = mask.copy()
    for _ in range(steps):
        nxt = out.copy()
        for dr, dc in _STEPS8:
            nxt |= _shift(out, dr, dc, False)
        out = nxt
    return out


@dataclass(frozen=True, eq=False)
class Outline:
    """The edges a channel body is measured from: segments (x0, y0, x1, y1), for an
    outline the side its water lies on (+1 left of the segment, -1 right, 0 unknown),
    and for a centreline river half its width (``offset``)."""

    segs: F64
    side: NDArray[np.int8]
    offset: float


@dataclass(frozen=True, eq=False)
class RoadLines:
    """Segments (x0, y0, x1, y1) of the roads that are not bridges, each with the half
    width of its ground (half the carriageway plus the shoulder)."""

    segs: F64
    half: F64


@dataclass(frozen=True, eq=False)
class ChannelCut:
    """The channels' ground as a surface (module notes). Lattice arrays cover the window
    ``r0, c0`` .. of the water's lattice."""

    lattice_lo: float
    lattice_m: float
    r0: int
    c0: int
    owner: NDArray[np.int16]
    """Per lattice cell: the channel region it belongs to, -1 for none."""
    sill: B
    roads: RoadLines
    levels: F64
    """Per region (``WaterLevels.regions``): its level (real metres)."""
    region_body: NDArray[np.int32]
    """Per region: its body's index in ``outlines`` (-1 for regions with none)."""
    outlines: tuple[Outline, ...]
    body_mask: Mapping[int, tuple[int, int, B]] = field(default_factory=dict)
    """Body index -> its water cells (r0, c0, mask) for the inside test."""
    near: NDArray[np.int16] | None = None
    """Per lattice cell: the nearest region of any water within ``DRY_ZONE_M`` (-1)."""
    dry: NDArray[np.bool_] | None = None
    """Per region: a dry bed (grooved, no water)."""

    def as_dry(self, regions: Sequence[int]) -> ChannelCut:
        """The cut with these channel regions drawn as dry beds instead (left out of the
        water for the stock limits)."""
        if not len(regions):
            return self
        owner = self.owner.copy()
        owner[np.isin(owner, np.asarray(sorted(regions), dtype=np.int16))] = -1
        dry = np.zeros(self.levels.size, dtype=bool) if self.dry is None else self.dry.copy()
        dry[np.asarray(sorted(regions), dtype=np.int64)] = True
        return replace(self, owner=owner, dry=dry)

    @property
    def empty(self) -> bool:
        wet = bool((self.owner >= 0).any())
        return not wet and not (self.dry is not None and bool(self.dry.any()))

    def dry_owners(self, x: F64, y: F64) -> NDArray[np.int64]:
        """Per point: the dry bed whose groove it may lie in (-1 for none)."""
        if self.near is None or self.dry is None:
            return np.full(np.shape(x), -1, dtype=np.int64)
        r, c, ok = self._cells(x, y)
        own = np.where(ok, self.near[r, c], -1).astype(np.int64)
        return np.where((own >= 0) & self.dry[np.maximum(own, 0)], own, -1)

    def _cells(self, x: F64, y: F64) -> tuple[NDArray[np.int64], NDArray[np.int64], B]:
        c = np.floor((x - self.lattice_lo) / self.lattice_m).astype(np.int64) - self.c0
        r = np.floor((y - self.lattice_lo) / self.lattice_m).astype(np.int64) - self.r0
        rows, cols = self.owner.shape
        ok = (r >= 0) & (r < rows) & (c >= 0) & (c < cols)
        return np.where(ok, r, 0), np.where(ok, c, 0), ok

    def owners(self, x: F64, y: F64) -> NDArray[np.int64]:
        """Per point: the channel whose ground it lies in, else the dry bed, else -1."""
        r, c, ok = self._cells(x, y)
        wet = np.where(ok, self.owner[r, c], -1).astype(np.int64)
        return np.where(wet >= 0, wet, self.dry_owners(x, y))

    def wet_owners(self, x: F64, y: F64) -> NDArray[np.int64]:
        r, c, ok = self._cells(x, y)
        return np.where(ok, self.owner[r, c], -1).astype(np.int64)

    def distance(self, x: F64, y: F64) -> F64:
        """Per point: signed distance to the outline of the channel or dry bed it lies
        by (negative inside); +inf where none is near."""
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        own = self.owners(x, y)
        out = np.full(x.shape, np.inf)
        bodies = np.where(own >= 0, self.region_body[np.maximum(own, 0)], -1)
        for b in sorted(set(bodies.tolist())):
            if b < 0:
                continue
            m = bodies == b
            out[m] = self.signed_distance(b, x[m], y[m])
        return out

    def signed_distance(self, body: int, x: F64, y: F64) -> F64:
        """Signed distance of points to a body's outline (negative inside); +inf where
        no edge lies within ``ZONE_M`` plus a bucket."""
        o = self.outlines[body]
        if o.segs.shape[0] == 0:
            # Every edge cleaned away (no shore left): no outline near any point.
            return np.full(np.shape(x), np.inf)
        d, idx, side = _nearest(o.segs, x, y, ZONE_M + 2.0)
        if o.offset > 0.0:
            return np.where(idx >= 0, d - o.offset, np.inf)
        seg_side = np.where(idx >= 0, o.side[np.maximum(idx, 0)], 0)
        inside = seg_side * side > 0
        unknown = (seg_side == 0) & (idx >= 0)
        if unknown.any():
            inside[unknown] = self._in_body(body, x[unknown], y[unknown])
        return np.where(idx >= 0, np.where(inside, -d, d), np.inf)

    def _in_body(self, body: int, x: F64, y: F64) -> B:
        if body not in self.body_mask:
            return np.zeros(x.shape, dtype=bool)
        r0, c0, mask = self.body_mask[body]
        return _mask_hits(self.lattice_lo, self.lattice_m, r0, c0, mask, x, y)

    def visible(self, x: F64, y: F64, ground: F64) -> tuple[F64, F64]:
        """(drawn ground, water level) at points, given the terrain there (real metres):
        the terrain where no channel cuts it (level NaN)."""
        v, level, _, _ = self.surface(x, y, ground)
        return v, level

    def surface(self, x: F64, y: F64, ground: F64) -> tuple[F64, F64, F64, B]:
        """``visible``, the points' signed distance to their channel's outline (NaN
        where none) and whether a dry bed's groove draws them."""
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        h = np.asarray(ground, dtype=np.float64)
        out = h.copy()
        level = np.full(x.shape, np.nan)
        dist = np.full(x.shape, np.nan)
        dry_bed = np.zeros(x.shape, dtype=bool)
        self._wet(x, y, h, out, level, dist)
        self._dry(x, y, h, out, dry_bed)
        cut = np.isfinite(level) | dry_bed
        sel = np.flatnonzero(cut)
        # Roads: their ground (half width + shoulder) is never cut, and the bank falls
        # from its edge at most ``ROAD_SLOPE``; measured to the road's own line, so the
        # bank's edge along a road is as smooth as the road.
        if sel.size and self.roads.segs.shape[0]:
            d, idx, _ = _nearest(self.roads.segs, x[sel], y[sel], ROAD_REACH_M)
            near = idx >= 0
            dr = np.where(near, d - self.roads.half[np.maximum(idx, 0)], np.inf)
            dr = np.maximum(dr, 0.0)
            v = out[sel]
            lifted = np.where(near, np.maximum(v, h[sel] - dr * ROAD_SLOPE), v)
            out[sel] = lifted
            dry_bed[sel] &= lifted < h[sel] - 0.05
        return out, level, dist, dry_bed

    def _dry(self, x: F64, y: F64, h: F64, out: F64, dry_bed: B) -> None:
        own = self.dry_owners(x, y)
        sel = np.flatnonzero(own >= 0)
        if sel.size == 0:
            return
        bodies = self.region_body[own[sel]]
        sd = np.full(sel.size, np.inf)
        for b in sorted(set(bodies.tolist())):
            if b < 0:
                continue
            m = bodies == b
            sd[m] = self.signed_distance(b, x[sel[m]], y[sel[m]])
        depth = DRY_DEPTH_M * np.clip(-sd / DRY_RAMP_M, 0.0, 1.0)
        groove = np.where(np.isfinite(sd), h[sel] - depth, h[sel])
        lower = groove < out[sel] - 1e-9
        out[sel] = np.minimum(out[sel], groove)
        dry_bed[sel] = lower & (depth > 0.05)

    def _wet(self, x: F64, y: F64, h: F64, out: F64, level: F64, dist: F64) -> None:
        r, c, ok = self._cells(x, y)
        own = np.where(ok, self.owner[r, c], -1).astype(np.int64)
        sel = np.flatnonzero(own >= 0)
        if sel.size == 0:
            return
        bodies = self.region_body[own[sel]]
        sd = np.full(sel.size, np.inf)
        for b in sorted(set(bodies.tolist())):
            if b < 0:
                continue
            m = bodies == b
            sd[m] = self.signed_distance(b, x[sel[m]], y[sel[m]])
        keep = np.isfinite(sd)
        sel, sd = sel[keep], sd[keep]
        if sel.size == 0:
            return
        lv = self.levels[own[sel]]
        hh = h[sel]
        # One slope through the shore (the bank's, ``BANK_SLOPE``), so the line where
        # the drawn ground crosses the water's level is the outline itself on the
        # finer ground's triangles, not a zigzag round a kink at the edge.
        bed = np.maximum(lv - DEPTH_M, lv + BANK_SLOPE * sd)
        out_d = np.maximum(sd, 0.0)
        bank = lv + out_d * (BANK_SLOPE + BANK_CURVE * out_d)
        v = np.minimum(hh, np.where(sd < 0.0, bed, bank))
        levee = (sd >= 0.0) & (sd < LEVEE_M)
        v = np.where(levee, np.maximum(v, lv + np.minimum(BANK_SLOPE * sd, LIP_M)), v)
        sill = self.sill[r[sel], c[sel]] & (sd < LEVEE_M)
        v = np.where(sill, np.maximum(v, lv + SILL_LIFT_M), v)
        out[sel] = v
        level[sel] = lv
        dist[sel] = sd


def _mask_hits(lo: float, m: float, r0: int, c0: int, mask: B, x: F64, y: F64) -> B:
    """Whether points fall in the lattice cells of ``mask`` (its first cell at r0, c0)."""
    c = np.floor((x - lo) / m).astype(np.int64) - c0
    r = np.floor((y - lo) / m).astype(np.int64) - r0
    ok = (r >= 0) & (r < mask.shape[0]) & (c >= 0) & (c < mask.shape[1])
    out = np.zeros(np.shape(x), dtype=bool)
    out[ok] = mask[r[ok], c[ok]]
    return out


def _nearest(segs: F64, x: F64, y: F64, reach: float) -> tuple[F64, NDArray[np.int64], F64]:
    """Per point: distance to the nearest segment within ``reach`` (inf when none), its
    index (-1), and the point's side of it (+1 left, -1 right). Ties go to the lower
    index."""
    n = x.size
    dist = np.full(n, np.inf)
    idx = np.full(n, -1, dtype=np.int64)
    side = np.zeros(n)
    if n == 0 or segs.shape[0] == 0:
        return dist, idx, side
    bx = np.floor(x / BUCKET_M).astype(np.int64)
    by = np.floor(y / BUCKET_M).astype(np.int64)
    lo_x = np.floor((np.minimum(segs[:, 0], segs[:, 2]) - reach) / BUCKET_M).astype(np.int64)
    hi_x = np.floor((np.maximum(segs[:, 0], segs[:, 2]) + reach) / BUCKET_M).astype(np.int64)
    lo_y = np.floor((np.minimum(segs[:, 1], segs[:, 3]) - reach) / BUCKET_M).astype(np.int64)
    hi_y = np.floor((np.maximum(segs[:, 1], segs[:, 3]) + reach) / BUCKET_M).astype(np.int64)
    keys = bx * 1_000_003 + by
    order = np.argsort(keys, kind="stable")
    sk = keys[order]
    starts = np.flatnonzero(np.r_[True, sk[1:] != sk[:-1]])
    ends = np.r_[starts[1:], sk.size]
    for s, e in zip(starts.tolist(), ends.tolist(), strict=True):
        pts = order[s:e]
        kx, ky = int(bx[pts[0]]), int(by[pts[0]])
        cand = np.flatnonzero((lo_x <= kx) & (hi_x >= kx) & (lo_y <= ky) & (hi_y >= ky))
        if cand.size == 0:
            continue
        ax, ay, ex, ey = (segs[cand, i] for i in range(4))
        dx, dy = ex - ax, ey - ay
        dd = np.maximum(dx * dx + dy * dy, 1e-12)
        px, py = x[pts][:, None], y[pts][:, None]
        t = np.clip(((px - ax) * dx + (py - ay) * dy) / dd, 0.0, 1.0)
        d = np.hypot(px - (ax + t * dx), py - (ay + t * dy))
        k = np.argmin(d, axis=1)
        best = d[np.arange(pts.size), k]
        near = best <= reach
        p = pts[near]
        j = cand[k[near]]
        dist[p] = best[near]
        idx[p] = j
        cross = (segs[j, 2] - segs[j, 0]) * (y[p] - segs[j, 1]) - (segs[j, 3] - segs[j, 1]) * (
            x[p] - segs[j, 0]
        )
        side[p] = np.where(cross >= 0.0, 1.0, -1.0)
    return dist, idx, side


def _simplify(ring: F64, tol: float) -> F64:
    """Douglas-Peucker of a closed ring (first point repeated last), keeping its first
    point; a ring that would fall under four points is kept as it is."""
    pts = np.asarray(ring, dtype=np.float64)
    if len(pts) < 5:
        return pts
    keep = np.zeros(len(pts), dtype=bool)
    keep[0] = keep[-1] = True
    # The far point from the first splits the closed ring into two open runs.
    far = int(np.argmax(np.hypot(*(pts - pts[0]).T)))
    keep[far] = True
    stack = [(0, far), (far, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        seg = pts[b] - pts[a]
        ln = float(np.hypot(*seg))
        mid = pts[a + 1 : b]
        if ln < 1e-9:
            d = np.hypot(*(mid - pts[a]).T)
        else:
            d = np.abs(seg[0] * (mid[:, 1] - pts[a, 1]) - seg[1] * (mid[:, 0] - pts[a, 0])) / ln
        k = int(np.argmax(d))
        if d[k] > tol:
            keep[a + 1 + k] = True
            stack += [(a, a + 1 + k), (a + 1 + k, b)]
    out = pts[keep]
    return out if len(out) >= 4 else pts


def _ring_area(ring: F64) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return float(abs(np.dot(x[:-1], y[1:]) - np.dot(x[1:], y[:-1])) / 2.0)


@dataclass
class OutlineStats:
    """What the outline cleaning took away (``build_cut``)."""

    rings_dropped: int = 0
    area_dropped_m2: float = 0.0
    points_before: int = 0
    points_after: int = 0
    edges_not_shore: int = 0


def build_cut(
    levels: WaterLevels,
    channels: Sequence[int],
    label: NDArray[np.int32],
    road_lines: Sequence[tuple[F64, float]],
    dry: Sequence[int] = (),
    near_label: NDArray[np.int32] | None = None,
    stats: OutlineStats | None = None,
) -> ChannelCut | None:
    """The cut of these channel regions and dry beds (``levels.regions`` indices).
    ``label``: the region of every lattice cell whose water a point may belong to for a
    channel (-1 for none: the creeks are left out, so the ground at a creek's mouth is
    the channel's bank); ``near_label`` (default ``label``): the same for a dry bed's
    groove (every water); ``road_lines``: the lines of roads that are not bridges,
    each with the half width of its ground. ``stats`` gathers what the outline cleaning
    removed (``MIN_RING_M2``, ``SIMPLIFY_M``, edges with water on both sides)."""
    from saearth.generate.water import _stem

    if not channels and not dry:
        return None
    lat: Lattice = levels.build.lattice
    regions = levels.regions
    every = sorted({*channels, *dry})
    zone = math.ceil(ZONE_M / lat.m)
    r_lo = min(regions[k].patch.r0 for k in every) - zone - 2
    c_lo = min(regions[k].patch.c0 for k in every) - zone - 2
    r_hi = max(regions[k].patch.r0 + regions[k].patch.mask.shape[0] for k in every) + zone + 2
    c_hi = max(regions[k].patch.c0 + regions[k].patch.mask.shape[1] for k in every) + zone + 2
    r_lo, c_lo = max(r_lo, 0), max(c_lo, 0)
    r_hi, c_hi = min(r_hi, lat.n), min(c_hi, lat.n)
    win = label[r_lo:r_hi, c_lo:c_hi]
    grown = _grow_labels(win.astype(np.int32), zone) if channels else np.full(win.shape, -1)
    chan = np.asarray(sorted(channels), dtype=np.int32)
    owner = np.where(np.isin(grown, chan), grown, -1).astype(np.int16)
    all_win = (label if near_label is None else near_label)[r_lo:r_hi, c_lo:c_hi]
    near = _grow_labels(all_win.astype(np.int32), math.ceil(DRY_ZONE_M / lat.m)).astype(np.int16)
    dry_flag = np.zeros(len(regions), dtype=bool)
    dry_flag[np.asarray(sorted(dry), dtype=np.int64)] = True
    rsegs: list[F64] = []
    rhalf: list[F64] = []
    lo_x = lat.lo + c_lo * lat.m - ROAD_REACH_M
    hi_x = lat.lo + c_hi * lat.m + ROAD_REACH_M
    lo_y = lat.lo + r_lo * lat.m - ROAD_REACH_M
    hi_y = lat.lo + r_hi * lat.m + ROAD_REACH_M
    for pts, half in road_lines:
        line = np.asarray(pts, dtype=np.float64)[:, :2]
        if len(line) < 2:
            continue
        sg = np.column_stack([line[:-1], line[1:]])
        keep = (
            (np.maximum(sg[:, 0], sg[:, 2]) >= lo_x)
            & (np.minimum(sg[:, 0], sg[:, 2]) <= hi_x)
            & (np.maximum(sg[:, 1], sg[:, 3]) >= lo_y)
            & (np.minimum(sg[:, 1], sg[:, 3]) <= hi_y)
        )
        if keep.any():
            rsegs.append(sg[keep])
            rhalf.append(np.full(int(keep.sum()), float(half)))
    roads = RoadLines(
        np.concatenate(rsegs) if rsegs else np.zeros((0, 4)),
        np.concatenate(rhalf) if rhalf else np.zeros(0),
    )
    # Bodies and their outlines.
    bodies = levels.build.bodies
    body_index = {b.id: i for i, b in enumerate(bodies)}
    chan_bodies = sorted({body_index[regions[k].body_id] for k in every})
    outlines: list[Outline] = []
    body_slot: dict[int, int] = {}
    body_mask: dict[int, tuple[int, int, B]] = {}
    for bi in chan_bodies:
        body = bodies[bi]
        p = body.patch
        slot = len(outlines)
        body_slot[bi] = slot
        body_mask[slot] = (p.r0, p.c0, p.mask)
        rings = []
        for ring in body.rings:
            if len(ring) < 4:
                continue
            area = _ring_area(ring)
            if area < MIN_RING_M2:
                if stats is not None:
                    stats.rings_dropped += 1
                    stats.area_dropped_m2 += area
                continue
            simple = _simplify(ring, SIMPLIFY_M)
            if stats is not None:
                stats.points_before += len(ring)
                stats.points_after += len(simple)
            rings.append(simple)
        if rings:
            segs = np.concatenate([np.column_stack([r[:-1], r[1:]]) for r in rings]).astype(
                np.float64
            )
            mid = (segs[:, :2] + segs[:, 2:]) / 2.0
            d = segs[:, 2:] - segs[:, :2]
            ln = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)
            nrm = np.column_stack([-d[:, 1], d[:, 0]]) / ln[:, None]
            probe = 2.5
            left = _mask_hits(
                lat.lo,
                lat.m,
                p.r0,
                p.c0,
                p.mask,
                mid[:, 0] + probe * nrm[:, 0],
                mid[:, 1] + probe * nrm[:, 1],
            )
            right = _mask_hits(
                lat.lo,
                lat.m,
                p.r0,
                p.c0,
                p.mask,
                mid[:, 0] - probe * nrm[:, 0],
                mid[:, 1] - probe * nrm[:, 1],
            )
            side = np.where(left & ~right, 1, np.where(right & ~left, -1, 0)).astype(np.int8)
            # An edge with water on both sides (two member polygons overlapping) or on
            # neither is not a shore: measured to it, the water would draw a shallow
            # ridge, an island of grass, along it.
            shore = side != 0
            if stats is not None:
                stats.edges_not_shore += int((~shore).sum())
            if shore.any():
                segs, side = segs[shore], side[shore]
            outlines.append(Outline(segs, side, 0.0))
        else:
            stem = _stem(body, levels.build.lines, lat)
            if stem is None or len(stem) < 2:
                outlines.append(Outline(np.zeros((0, 4)), np.zeros(0, np.int8), 0.0))
                continue
            length = float(np.hypot(*np.diff(stem, axis=0).T).sum())
            half = max(body.area_m2 / max(length, 1.0) / 2.0, 1.0)
            segs = np.column_stack([stem[:-1], stem[1:]]).astype(np.float64)
            outlines.append(Outline(segs, np.zeros(segs.shape[0], np.int8), half))
    region_body = np.full(len(regions), -1, dtype=np.int32)
    for k in every:
        region_body[k] = body_slot[body_index[regions[k].body_id]]
    levels_arr = np.array([r.level_m for r in regions], dtype=np.float64)
    # Weirs: a reach's cells next to a lower reach of the same stream.
    sill = np.zeros(owner.shape, dtype=bool)
    cells = math.ceil(SILL_M / lat.m)
    for k in sorted(channels):
        lower = [
            j
            for j in channels
            if j != k
            and regions[j].body_id == regions[k].body_id
            and levels_arr[j] < levels_arr[k] - 0.01
        ]
        if not lower:
            continue
        mine = owner == k
        if not mine.any():
            continue
        sill |= mine & _dilate8(np.isin(owner, np.asarray(lower, dtype=np.int16)), cells)
    return ChannelCut(
        lat.lo,
        lat.m,
        r_lo,
        c_lo,
        owner,
        sill,
        roads,
        levels_arr,
        region_body,
        tuple(outlines),
        body_mask,
        near,
        dry_flag,
    )


def cell_min(
    cut: ChannelCut, h: F64, spec: GridSpec, lat: Lattice, r0: int, c0: int, rows: int, cols: int
) -> tuple[NDArray[np.int64], F64]:
    """For the lattice cells of a block: the channel region whose ground each lies in
    (-1 for none), and the lowest drawn ground over each (sampled at its corners, edge
    middles and middle; ``h`` the terrain grid in real metres)."""
    xs = lat.lo + (c0 + np.arange(cols)) * lat.m
    ys = lat.lo + (r0 + np.arange(rows)) * lat.m
    gx, gy = np.meshgrid(xs + lat.m / 2, ys + lat.m / 2)
    own = cut.owners(gx.ravel(), gy.ravel()).reshape(rows, cols)
    zone = own >= 0
    out = np.full((rows, cols), np.inf)
    if not zone.any():
        return own, out
    zr, zc = np.nonzero(zone)
    cx = lat.lo + (c0 + zc) * lat.m
    cy = lat.lo + (r0 + zr) * lat.m
    offs = (0.0, 0.5, 1.0)
    best = np.full(zr.size, np.inf)
    for fx in offs:
        for fy in offs:
            px = np.asarray(cx + fx * lat.m - (1e-6 if fx == 1.0 else 0.0), dtype=np.float64)
            py = np.asarray(cy + fy * lat.m - (1e-6 if fy == 1.0 else 0.0), dtype=np.float64)
            g = sample_triangles(h, spec, px, py)
            v, _ = cut.visible(px, py, g)
            best = np.minimum(best, v)
    out[zr, zc] = best
    return own, out


@dataclass(frozen=True, eq=False)
class ChannelTile:
    """One tile's finer ground: map x, y and game Z per vertex, triangles, per face its
    kind (``FACE_*``) and its terrain cell (flat index of the cell grid)."""

    positions: F64
    triangles: NDArray[np.int64]
    kinds: NDArray[np.int8]
    cells: NDArray[np.int64]


@dataclass(frozen=True, eq=False)
class ChannelGround:
    draw_heights: F64
    """The grid drawn under the finer ground (game Z): its nodes inside the finer area
    lowered (``UNDER_M``)."""
    changed: B
    """Cells (node grid shape minus one) drawn finer because the cut changes them."""
    covered: B
    """Cells the finer ground covers (the changed ones and their neighbours)."""
    tiles: Mapping[int, ChannelTile]
    triangles: int
    lowered_nodes: int
    col_tiles: Mapping[int, ChannelTile] = field(default_factory=dict)
    """The same ground as collision, on ``SUB_COL`` squares a cell side."""
    col_triangles: int = 0

    def note(self) -> str:
        return (
            f"channel banks: {int(self.changed.sum())} cells drawn finer, "
            f"{int(self.covered.sum())} covered, {self.triangles} triangles "
            f"({self.col_triangles} as collision), "
            f"{self.lowered_nodes} grid nodes lowered under them"
        )


def _sub_points(
    cells_r: NDArray[np.int64],
    cells_c: NDArray[np.int64],
    spacing: float,
    origin: tuple[float, float],
) -> tuple[F64, F64]:
    """Sub-vertex positions (n cells, (SUB + 1)^2), row-major in each cell."""
    t = np.arange(SUB + 1) / SUB
    ii, jj = np.meshgrid(t, t, indexing="ij")
    x = origin[0] + (cells_c[:, None] + jj.ravel()[None, :]) * spacing
    y = origin[1] + (cells_r[:, None] + ii.ravel()[None, :]) * spacing
    return x, y


def _sub_triangles(sub: int = SUB) -> NDArray[np.int64]:
    side = sub + 1
    tris = []
    for i in range(sub):
        for j in range(sub):
            a = i * side + j
            b, c = a + 1, a + side
            d = c + 1
            tris += [(a, b, d), (a, d, c)]
    return np.asarray(tris, dtype=np.int64)


PROP_CLEAR_M = 5.0
"""Props (trees, street furniture) stand at least this far outside a stream's outline:
a tree on the cut bank stood with its crown over the water (docs/spikes/110)."""
FAR_WATER_RGB = (46, 96, 98)
"""Own choice: the colour a channel's water is painted in the far stand-ins' picture
(the game's inland water as it reads from far off, measured by eye on the pictures)."""
FAR_BED_RGB = (104, 98, 84)
"""Own choice: a dry bed's colour in that picture: the river bed's stones it is drawn
with (their mean is 116,108,95), a little darker for the shade; a stony line, not a
dark one."""


def far_cells(
    levels: WaterLevels, wet: Sequence[str], dry: Sequence[str]
) -> tuple[float, float, NDArray[np.uint8]]:
    """The water's lattice (lowest corner, cell size) and per cell what the far
    stand-in's picture shows (docs/spikes/110): 1 a channel's water (``wet``: regions
    as ``body#reach``), 2 a dry bed (``dry``), 0 the ground. Beyond the tiles' draw
    distance the stand-in's plain ground stands over a channel's water; the picture
    keeps the stream in view."""
    lat = levels.build.lattice
    out = np.zeros((lat.n, lat.n), dtype=np.uint8)
    names = {f"{r.body_id}#{r.reach}": k for k, r in enumerate(levels.regions)}
    for value, group in ((2, dry), (1, wet)):
        for name in sorted(group):
            k = names.get(name)
            if k is None:
                continue
            p = levels.regions[k].patch
            hh, ww = p.mask.shape
            view = out[p.r0 : p.r0 + hh, p.c0 : p.c0 + ww]
            view[p.mask] = value
    return lat.lo, lat.m, out


def _split_faces(
    pts: F64,
    tris: NDArray[np.int64],
    kinds: NDArray[np.int8],
    fields: F64,
    which: int,
    kind: int,
) -> tuple[F64, NDArray[np.int64], NDArray[np.int8], F64]:
    """Ground faces (``FACE_GROUND``) cut along the line where the vertex field
    ``fields[:, which]`` (linear over each face) crosses 0; the parts under 0 become
    ``kind``. A new vertex lies on its edge, so the shape does not change; it is
    computed from the edge's two ends in a fixed order, so the face across the edge in
    the next cell gets the very same vertex."""
    f = fields[:, which]
    ft = f[tris]
    ground = kinds == FACE_GROUND
    neg = ft < 0.0
    whole_neg = ground & neg.all(axis=1)
    cross = ground & neg.any(axis=1) & ~neg.all(axis=1)
    out_k = kinds.copy()
    out_k[whole_neg] = kind
    if not cross.any():
        return pts, tris, out_k, fields
    new_pts: list[F64] = []
    new_fields: list[F64] = []
    new_tris: list[tuple[int, int, int]] = []
    new_kinds: list[int] = []
    base = len(pts)

    def cut(a: int, b: int) -> int:
        ia, ib = (a, b) if tuple(pts[a, :2]) <= tuple(pts[b, :2]) else (b, a)
        t = f[ia] / (f[ia] - f[ib])
        new_pts.append(pts[ia] + (pts[ib] - pts[ia]) * t)
        new_fields.append(fields[ia] + (fields[ib] - fields[ia]) * t)
        return base + len(new_pts) - 1

    for fi in np.flatnonzero(cross).tolist():
        a, b, c = (int(i) for i in tris[fi])
        order = [a, b, c]
        sign = [f[i] < 0.0 for i in order]
        # Rotate so the lone vertex (alone on its side) comes first; winding kept.
        lone = next(
            i for i in range(3) if sign[i] != sign[(i + 1) % 3] and sign[i] != sign[(i + 2) % 3]
        )
        v0, v1, v2 = order[lone], order[(lone + 1) % 3], order[(lone + 2) % 3]
        p01, p02 = cut(v0, v1), cut(v0, v2)
        lone_kind = kind if f[v0] < 0.0 else FACE_GROUND
        rest_kind = FACE_GROUND if f[v0] < 0.0 else kind
        new_tris += [(v0, p01, p02), (p01, v1, v2), (p01, v2, p02)]
        new_kinds += [lone_kind, rest_kind, rest_kind]
    keep = ~cross
    pts2 = np.vstack([pts, np.asarray(new_pts)])
    fields2 = np.vstack([fields, np.asarray(new_fields)])
    tris2 = np.vstack([tris[keep], np.asarray(new_tris, dtype=np.int64)])
    kinds2 = np.concatenate([out_k[keep], np.asarray(new_kinds, dtype=np.int8)])
    return pts2, tris2, kinds2, fields2


def _ring_cell(
    r: int,
    c: int,
    changed: B,
    real: F64,
    spacing: float,
    origin: tuple[float, float],
    sub: int = SUB,
) -> tuple[F64, NDArray[np.int64]]:
    """The plain ground of a cell beside a changed one: its two triangles (SW, SE, NE)
    and (SW, NE, NW), each a fan from its middle over its edges, an edge shared with a
    changed cell split at the finer squares' vertices, so it meets them exactly."""
    crows, ccols = changed.shape
    x0 = origin[0] + c * spacing
    y0 = origin[1] + r * spacing
    corner = {
        "a": (x0, y0, real[r, c]),
        "b": (x0 + spacing, y0, real[r, c + 1]),
        "c": (x0, y0 + spacing, real[r + 1, c]),
        "d": (x0 + spacing, y0 + spacing, real[r + 1, c + 1]),
    }

    def split(u: str, w: str, nr: int, nc: int) -> list[tuple[float, float, float]]:
        p0, p1 = np.asarray(corner[u]), np.asarray(corner[w])
        fine = 0 <= nr < crows and 0 <= nc < ccols and bool(changed[nr, nc])
        n = sub if fine else 1
        return [tuple(p0 + (p1 - p0) * i / n) for i in range(n)]

    pts: list[tuple[float, float, float]] = []
    tris: list[tuple[int, int, int]] = []
    for ring in (
        split("a", "b", r - 1, c) + split("b", "d", r, c + 1) + split("d", "a", -1, -1),
        split("a", "d", -1, -1) + split("d", "c", r + 1, c) + split("c", "a", r, c - 1),
    ):
        base = len(pts)
        # The middle of the triangle's three corners (the ring starts at a corner).
        corners = [np.asarray(q) for q in ring if any(np.allclose(q, v) for v in corner.values())]
        mid = tuple(np.mean(np.asarray(corners), axis=0))
        pts.append(mid)
        pts.extend(ring)
        n = len(ring)
        for i in range(n):
            tris.append((base, base + 1 + i, base + 1 + (i + 1) % n))
    return np.asarray(pts, dtype=np.float64), np.asarray(tris, dtype=np.int64)


def channel_ground(
    heights: F64,
    spacing: float,
    origin: tuple[float, float],
    cut: ChannelCut,
    datum: float,
    planes: Sequence[tuple[float, float, float, float, float]] = (),
) -> ChannelGround:
    """The finer ground of the channels over the final grid ``heights`` (game Z, node
    (0, 0) at ``origin``) and the grid to draw under it (module notes). ``planes``: the
    water drawn (min x, min y, max x, max y, real level). Outside a channel's outline
    under its own water the ground is kept at its lip (``LIP_M``): stages after the
    water (rail beds, the ground settled under roads) may have lowered the terrain
    there, and the water must not show on it."""
    h = np.asarray(heights, dtype=np.float64)
    real = h + datum
    rows, cols = h.shape
    spec = GridSpec(spacing, origin[0], origin[1], rows, cols)
    crows, ccols = rows - 1, cols - 1
    # Candidate cells: those with a lattice cell of a channel's zone or a dry bed's
    # water, and their ring.
    zone_cells = cut.owner >= 0
    if cut.near is not None and cut.dry is not None:
        zone_cells = zone_cells | ((cut.near >= 0) & cut.dry[np.maximum(cut.near, 0)])
    lr, lc = np.nonzero(zone_cells)
    lx = cut.lattice_lo + (lc + cut.c0 + 0.5) * cut.lattice_m
    ly = cut.lattice_lo + (lr + cut.r0 + 0.5) * cut.lattice_m
    tc = np.clip(np.floor((lx - origin[0]) / spacing).astype(np.int64), 0, ccols - 1)
    tr = np.clip(np.floor((ly - origin[1]) / spacing).astype(np.int64), 0, crows - 1)
    cand = np.zeros((crows, ccols), dtype=bool)
    cand[tr, tc] = True
    # The channels' own water: rectangles at a channel's level.
    owned = np.unique(cut.owner[cut.owner >= 0]).astype(np.int64)
    chan_levels = cut.levels[owned] if owned.size else np.zeros(0)
    own_planes = [p for p in planes if chan_levels.size and np.abs(chan_levels - p[4]).min() < 1e-6]
    # Cells under that water whose ground now lies under it outside the water's zone
    # (a later stage lowered it): drawn too, at the lip.
    corner_min = np.minimum(
        np.minimum(real[:-1, :-1], real[:-1, 1:]), np.minimum(real[1:, :-1], real[1:, 1:])
    )
    for x0, y0, x1, y1, z in own_planes:
        c0 = max(math.floor((x0 - origin[0]) / spacing), 0)
        c1 = min(math.ceil((x1 - origin[0]) / spacing), ccols)
        r0 = max(math.floor((y0 - origin[1]) / spacing), 0)
        r1 = min(math.ceil((y1 - origin[1]) / spacing), crows)
        if c1 > c0 and r1 > r0:
            cand[r0:r1, c0:c1] |= corner_min[r0:r1, c0:c1] < z + LIP_M + 0.5
    cand = _dilate8(cand, 1)
    cr, cc = np.nonzero(cand)
    sx, sy = _sub_points(cr, cc, spacing, origin)
    g = sample_triangles(real, spec, sx.ravel(), sy.ravel())
    v, lvl, sdist, dry_bed = cut.surface(sx.ravel(), sy.ravel(), g)
    # A dry bed's look keeps its groove's depth before any lift under a channel's water
    # (where a dry reach meets the water it runs on into the wet strip).
    groove = np.where(dry_bed, g - v, 0.0)
    if own_planes:
        px, py = sx.ravel(), sy.ravel()
        # Outside a channel's outline (or outside every channel's zone) and under its
        # water, the ground stands at least at the lip.
        dry = ~(np.isfinite(sdist) & (sdist < 0.0))
        idx = np.flatnonzero(dry)
        if idx.size:
            lift = np.full(idx.size, -np.inf)
            # A finer square beside a rectangle's edge has corners on both sides: the
            # lift reaches one square past the edge, so no sliver of the square dips
            # under the water inside it.
            m = 1.5 * spacing / SUB
            for x0, y0, x1, y1, z in own_planes:
                hit = (
                    (px[idx] >= x0 - m)
                    & (px[idx] <= x1 + m)
                    & (py[idx] >= y0 - m)
                    & (py[idx] <= y1 + m)
                )
                own_ok = ~np.isfinite(lvl[idx]) | (np.abs(lvl[idx] - z) < 1e-6)
                ramp = np.where(
                    np.isfinite(sdist[idx]), np.minimum(BANK_SLOPE * sdist[idx], LIP_M), LIP_M
                )
                lift = np.where(hit & own_ok, np.maximum(lift, z + ramp), lift)
            v[idx] = np.maximum(v[idx], lift)
    v = v.reshape(sx.shape)
    g = g.reshape(sx.shape)
    lvl = lvl.reshape(sx.shape)
    dry_bed = dry_bed.reshape(sx.shape)
    groove = groove.reshape(sx.shape)
    sdist = sdist.reshape(sx.shape)
    moved = np.abs(v - g).max(axis=1) > CHANGED_M
    changed = np.zeros((crows, ccols), dtype=bool)
    changed[cr[moved], cc[moved]] = True
    covered = _dilate8(changed, 1)
    # Lowest drawn ground per cell (changed: its sub-vertices; others: its corners).
    low = np.full((crows, ccols), np.inf)
    low[cr, cc] = v.min(axis=1)
    corner_min = np.minimum(
        np.minimum(real[:-1, :-1], real[:-1, 1:]), np.minimum(real[1:, :-1], real[1:, 1:])
    )
    low = np.where(np.isfinite(low), np.minimum(low, corner_min), corner_min)
    # Nodes with all four cells covered are inside the area: lowered under it.
    inside = np.zeros((rows, cols), dtype=bool)
    inside[1:-1, 1:-1] = covered[:-1, :-1] & covered[:-1, 1:] & covered[1:, :-1] & covered[1:, 1:]
    around = np.full((rows, cols), np.inf)
    around[1:-1, 1:-1] = np.minimum(
        np.minimum(low[:-1, :-1], low[:-1, 1:]), np.minimum(low[1:, :-1], low[1:, 1:])
    )
    draw = real.copy()
    draw[inside] = np.minimum(real[inside], around[inside] - UNDER_M)
    # The finer faces, tile by tile.
    sub_tris = _sub_triangles()
    nsub = (SUB + 1) ** 2
    pos_of = {
        (int(a), int(b)): k for k, (a, b) in enumerate(zip(cr.tolist(), cc.tolist(), strict=True))
    }
    per_tile: dict[
        int, list[tuple[F64, NDArray[np.int64], NDArray[np.int8], NDArray[np.int64]]]
    ] = {}
    col_tile: dict[
        int, list[tuple[F64, NDArray[np.int64], NDArray[np.int8], NDArray[np.int64]]]
    ] = {}
    col_tris = _sub_triangles(SUB_COL)
    step = SUB // SUB_COL
    col_pick = np.asarray(
        [i * step * (SUB + 1) + j * step for i in range(SUB_COL + 1) for j in range(SUB_COL + 1)],
        dtype=np.int64,
    )
    corner_pick = np.asarray([0, SUB, SUB * (SUB + 1), (SUB + 1) ** 2 - 1], dtype=np.int64)
    corner_tris = _sub_triangles(1)
    total = 0
    col_total = 0
    vr, vc = np.nonzero(covered)
    for r, c in zip(vr.tolist(), vc.tolist(), strict=True):
        cell = r * ccols + c
        x0 = origin[0] + c * spacing
        y0 = origin[1] + r * spacing
        if changed[r, c]:
            k = pos_of[(r, c)]
            p = np.column_stack([sx[k], sy[k], v[k] - datum])
            tri = sub_tris
            vl = np.where(np.isnan(lvl[k]), 1e6, v[k] - lvl[k])
            # Bed: under the water at all three corners (seen through the water only).
            # Wet: the strip up to ``WET_M`` over the water; dry bed: a groove deeper
            # than half its depth. Both are cut along their own line across the finer
            # squares (``_split_faces``), so their edge is a smooth line, not the
            # squares' steps. Everything else, the bank too, is the ground beside it.
            under = (vl[tri] < -BED_LOOK_M).all(axis=1)
            depth = groove[k]
            # Wet only along the shore: low ground further from the water (a hollow
            # beside a channel, under its level but with no water drawn) is ground.
            shore = np.where(np.isnan(sdist[k]), 1e6, sdist[k] - WET_REACH_M)
            fields = np.column_stack([np.maximum(vl - WET_M, shore), DRY_DEPTH_M / 2 - depth])
            kinds = np.where(under, FACE_BED, FACE_GROUND).astype(np.int8)
            # Collision: every ``step``-th vertex; a face's kind by its corners (the
            # surface it gives, not a look: no cut along the lines).
            pick, ctris = col_pick, col_tris
            if _flat_cell(p[:, 2]):
                pick, ctris = corner_pick, corner_tris
            cp = p[pick]
            cvl = vl[pick][ctris]
            cdepth = depth[pick][ctris].mean(axis=1)
            cshore = shore[pick][ctris].min(axis=1)
            ckinds = np.full(len(ctris), FACE_GROUND, dtype=np.int8)
            ckinds[(cvl.min(axis=1) < WET_M) & (cshore < 0.0)] = FACE_WET
            ckinds[cdepth > DRY_DEPTH_M / 2] = FACE_DRY
            ckinds[(cvl < -BED_LOOK_M).all(axis=1)] = FACE_BED
            col_part = (cp, ctris, ckinds)
            p, tri, kinds, fields = _split_faces(p, tri, kinds, fields, 0, FACE_WET)
            p, tri, kinds, fields = _split_faces(p, tri, kinds, fields, 1, FACE_DRY)
        else:
            # A neighbour of a changed cell: its own plain ground, on the same finer
            # squares, so the edge it shares with a changed cell has the same vertices
            # (no hairline crack down to the lowered grid and the water under it).
            # Only its edges shared with a changed cell carry the finer vertices; each
            # half of the cell is a fan from its own middle, on its own plane.
            p, tri = _ring_cell(r, c, changed, real, spacing, origin)
            p[:, 2] -= datum
            kinds = np.zeros(len(tri), dtype=np.int8)
            # Its collision: the cell's own two triangles at the ground's height. The
            # changed cell beside it keeps the shared edge's ground (within
            # ``CHANGED_M``), so its collision vertices lie on that edge.
            cp = np.array(
                [
                    (x0, y0, real[r, c]),
                    (x0 + spacing, y0, real[r, c + 1]),
                    (x0 + spacing, y0 + spacing, real[r + 1, c + 1]),
                    (x0, y0 + spacing, real[r + 1, c]),
                ],
                dtype=np.float64,
            )
            cp[:, 2] -= datum
            ctri = np.array([(0, 1, 2), (0, 2, 3)], dtype=np.int64)
            col_part = (cp, ctri, np.zeros(2, dtype=np.int8))
        tile = coords.tile_index(x0 + spacing / 2, y0 + spacing / 2)
        per_tile.setdefault(tile, []).append((p, tri, kinds, np.full(len(tri), cell, np.int64)))
        total += len(tri)
        col_tile.setdefault(tile, []).append((*col_part, np.full(len(col_part[1]), cell, np.int64)))
        col_total += len(col_part[1])
    del nsub
    return ChannelGround(
        draw - datum,
        changed,
        covered,
        _join_tiles(per_tile),
        total,
        int((draw < real - 1e-9).sum()),
        _join_tiles(col_tile),
        col_total,
    )


def _flat_cell(z: F64) -> bool:
    """Whether a changed cell's drawn heights (its (SUB + 1)^2 vertices, row-major) lie
    within ``COL_FLAT_M`` of the two triangles through its corners (SW, SE, NE) and
    (SW, NE, NW)."""
    g = z.reshape(SUB + 1, SUB + 1)
    za, zb, zc, zd = g[0, 0], g[0, SUB], g[SUB, 0], g[SUB, SUB]
    t = np.arange(SUB + 1) / SUB
    w, u = np.meshgrid(t, t, indexing="ij")  # w along rows (north), u along columns
    lower = za + u * (zb - za) + w * (zd - zb)
    upper = za + w * (zc - za) + u * (zd - zc)
    plane = np.where(u >= w, lower, upper)
    return bool(np.abs(g - plane).max() <= COL_FLAT_M)


def _join_tiles(
    per_tile: Mapping[
        int, list[tuple[F64, NDArray[np.int64], NDArray[np.int8], NDArray[np.int64]]]
    ],
) -> dict[int, ChannelTile]:
    tiles: dict[int, ChannelTile] = {}
    for t in sorted(per_tile):
        parts = per_tile[t]
        offs = np.cumsum([0] + [len(p[0]) for p in parts[:-1]])
        tiles[t] = ChannelTile(
            np.concatenate([p[0] for p in parts]),
            np.concatenate([p[1] + o for p, o in zip(parts, offs, strict=True)]),
            np.concatenate([p[2] for p in parts]),
            np.concatenate([p[3] for p in parts]),
        )
    return tiles
