"""Keep-out tests for the props stage (private to ``generate.props``).

- ``SegmentIndex``: road or path centrelines with a half width, on a uniform grid, for
  the clearance beyond the carriageway (or path) edge and the nearest centreline.
- ``BuildingIndex``: building rings (holes included) on a grid; a point is blocked
  when it is inside a building or closer than a margin to one of its walls.
- ``WaterMask``: the water bodies' lattice cells (``saearth.generate.water``), dilated
  by a margin.
- ``Occupancy``: accepted placements with a clearance radius each.

Everything is deterministic: segments and buildings keep their input order, which the
caller sorts by stable ID.
"""

from __future__ import annotations

import math
import weakref
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate import _terrain_native
from saearth.generate._propfeatures import points_inside
from saearth.generate._vec import clip
from saearth.generate.water import WaterBuild, dilate

F64 = NDArray[np.float64]
CELL_M = 40.0
"""Grid cell of the segment and building indices."""


@dataclass(frozen=True)
class Nearest:
    distance: float
    """Distance to the centreline."""
    clearance: float
    """Distance beyond the edge (distance minus half width); negative inside."""
    px: float
    py: float
    tx: float
    ty: float
    """Unit direction of the segment (its edge's point order)."""
    segment: int


def _segment_cells_loop(data: F64, reach: float) -> dict[tuple[int, int], list[int]]:
    """The cells (row, column) each segment's box (padded by its half width and the
    reach) touches, segment by segment: the reference."""
    cells: dict[tuple[int, int], list[int]] = {}
    for i, (ax, ay, bx, by, half, _) in enumerate(data):
        pad = half + reach
        c0, c1 = (
            math.floor((min(ax, bx) - pad) / CELL_M),
            math.floor((max(ax, bx) + pad) / CELL_M),
        )
        r0, r1 = (
            math.floor((min(ay, by) - pad) / CELL_M),
            math.floor((max(ay, by) + pad) / CELL_M),
        )
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                cells.setdefault((r, c), []).append(i)
    return cells


def _segment_cells(data: F64, reach: float) -> dict[tuple[int, int], list[int]]:
    """``_segment_cells_loop`` for finite segments over arrays: the same boxes from the
    same floors, the (segment, row, column) triples in the loop's order, so every cell
    lists its segments in order and the cells come in the order the loop meets them."""
    if data.shape[0] == 0:
        return {}
    ax, ay, bx, by, half = data[:, 0], data[:, 1], data[:, 2], data[:, 3], data[:, 4]
    pad = half + reach
    c0 = np.floor((np.minimum(ax, bx) - pad) / CELL_M).astype(np.int64)
    c1 = np.floor((np.maximum(ax, bx) + pad) / CELL_M).astype(np.int64)
    r0 = np.floor((np.minimum(ay, by) - pad) / CELL_M).astype(np.int64)
    r1 = np.floor((np.maximum(ay, by) + pad) / CELL_M).astype(np.int64)
    nc = np.maximum(c1 - c0 + 1, 0)
    nr = np.maximum(r1 - r0 + 1, 0)
    counts = nc * nr
    total = int(counts.sum())
    if total == 0:
        return {}
    seg = np.repeat(np.arange(data.shape[0], dtype=np.int64), counts)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    local = np.arange(total, dtype=np.int64) - np.repeat(starts, counts)
    width = np.maximum(nc[seg], 1)
    rows = r0[seg] + local // width
    cols = c0[seg] + local % width
    # Grouped by cell over arrays: a stable sort by cell keeps each cell's segments in
    # triple order, and the cells are listed by their first triple, as the loop met them.
    rmin, cmin = int(rows.min()), int(cols.min())
    span = int(cols.max()) - cmin + 1
    if span * (int(rows.max()) - rmin + 1) >= 1 << 62:  # no one key per cell: one by one
        loose: dict[tuple[int, int], list[int]] = {}
        for i, r, c in zip(seg.tolist(), rows.tolist(), cols.tolist(), strict=True):
            loose.setdefault((r, c), []).append(i)
        return loose
    key = (rows - rmin) * span + (cols - cmin)
    order = np.argsort(key, kind="stable")
    skey = key[order]
    starts = np.flatnonzero(np.r_[True, skey[1:] != skey[:-1]])
    ends = np.r_[starts[1:], skey.size]
    first = order[starts]  # the first triple of each cell (stable: the smallest)
    sseg = seg[order]
    cells: dict[tuple[int, int], list[int]] = {}
    for g in np.argsort(first, kind="stable").tolist():
        t = int(first[g])
        cells[(int(rows[t]), int(cols[t]))] = sseg[starts[g] : ends[g]].tolist()
    return cells


class SegmentIndex:
    """Polyline segments (ax, ay, bx, by, half width, owner) on a uniform grid."""

    def __init__(
        self,
        segments: Sequence[tuple[float, float, float, float, float, int]] | F64,
        reach: float = 30.0,
    ) -> None:
        self.data = (
            np.array(segments, dtype=np.float64) if len(segments) else np.zeros((0, 6), np.float64)
        )
        self.reach = reach
        cells = (
            _segment_cells(self.data, reach)
            if np.isfinite(self.data[:, :5]).all()
            else _segment_cells_loop(self.data, reach)
        )
        self._cells: dict[tuple[int, int], list[int]] | None = cells
        self._arrays = {k: np.array(v, dtype=np.int64) for k, v in cells.items()}
        self._prep: dict[tuple[int, int], tuple[NDArray[np.int64], tuple[F64, ...]]] = {}

    @property
    def cells(self) -> dict[tuple[int, int], list[int]]:
        """Cell -> the segments in it, in order (the lists ``_arrays`` holds)."""
        if self._cells is None:
            self._cells = {k: v.tolist() for k, v in self._arrays.items()}
        return self._cells

    def __getstate__(self) -> dict[str, object]:
        """Pickled without the cells' lists (made again from their arrays when asked
        for) and the per-cell columns cache: a worker process is sent a fraction of
        the memory, and every answer is the same."""
        state = dict(self.__dict__)
        state["_cells"] = None
        state["_prep"] = {}
        return state

    def __setstate__(self, state: dict[str, object]) -> None:
        """Also an index pickled before ``cells`` became a property (stored work of an
        earlier build keeps one): its lists become ``_cells``."""
        state = dict(state)
        if "cells" in state:
            state["_cells"] = state.pop("cells")
        state.setdefault("_cells", None)
        state.setdefault("_prep", {})
        self.__dict__.update(state)

    def _candidates(self, x: float, y: float) -> NDArray[np.int64]:
        key = (math.floor(y / CELL_M), math.floor(x / CELL_M))
        return self._arrays.get(key, np.zeros(0, dtype=np.int64))

    def _cell(self, key: tuple[int, int]) -> tuple[NDArray[np.int64], tuple[F64, ...]] | None:
        """A cell's segments and their (ax, ay, bx, by, half, dx, dy, dd) columns, made
        once per cell (each column as every query made it before: the same arithmetic
        on the same values)."""
        got = self._prep.get(key)
        if got is None:
            idx = self._arrays.get(key)
            if idx is None or idx.size == 0:
                return None
            s = self.data[idx]
            ax, ay, bx, by, half = s[:, 0], s[:, 1], s[:, 2], s[:, 3], s[:, 4]
            dx, dy = bx - ax, by - ay
            dd = np.maximum(dx * dx + dy * dy, 1e-12)
            got = (idx, (ax, ay, bx, by, half, dx, dy, dd))
            self._prep[key] = got
        return got

    def nearest(self, x: float, y: float) -> Nearest | None:
        """The segment whose edge is closest (smallest clearance), within the reach."""
        cell = self._cell((math.floor(y / CELL_M), math.floor(x / CELL_M)))
        if cell is None:
            return None
        idx, (ax, ay, _bx, _by, half, dx, dy, dd) = cell
        t = clip(((x - ax) * dx + (y - ay) * dy) / dd, 0.0, 1.0)
        px, py = ax + t * dx, ay + t * dy
        dist = np.hypot(x - px, y - py)
        clear = dist - half
        k = int(np.argmin(clear))
        length = math.sqrt(float(dd[k]))
        return Nearest(
            float(dist[k]),
            float(clear[k]),
            float(px[k]),
            float(py[k]),
            float(dx[k]) / length,
            float(dy[k]) / length,
            int(idx[k]),
        )

    def nearest_many(self, x: F64, y: F64) -> list[Nearest | None]:
        """``nearest`` for many points at once (the same result for each point: its
        cell's segments, the same arithmetic, the first smallest clearance)."""
        x = np.asarray(x, dtype=np.float64).ravel()
        y = np.asarray(y, dtype=np.float64).ravel()
        out: list[Nearest | None] = [None] * x.size
        if x.size == 0:
            return out
        rows = np.floor(y / CELL_M)
        cols = np.floor(x / CELL_M)
        groups: dict[tuple[int, int], list[int]] = {}
        for i, key in enumerate(zip(rows.tolist(), cols.tolist(), strict=True)):
            groups.setdefault((int(key[0]), int(key[1])), []).append(i)
        for key, members in groups.items():
            cell = self._cell(key)
            if cell is None:
                continue
            idx, columns = cell
            sel = np.array(members, dtype=np.int64)
            ax, ay, _bx, _by, half, dx, dy, dd = (c[None, :] for c in columns)
            qx, qy = x[sel][:, None], y[sel][:, None]
            t = clip(((qx - ax) * dx + (qy - ay) * dy) / dd, 0.0, 1.0)
            px, py = ax + t * dx, ay + t * dy
            dist = np.hypot(qx - px, qy - py)
            clear = dist - half
            ks = np.argmin(clear, axis=1)
            for j, k in enumerate(ks.tolist()):
                length = math.sqrt(float(dd[0, k]))
                out[members[j]] = Nearest(
                    float(dist[j, k]),
                    float(clear[j, k]),
                    float(px[j, k]),
                    float(py[j, k]),
                    float(dx[0, k]) / length,
                    float(dy[0, k]) / length,
                    int(idx[k]),
                )
        return out

    def clearance_except(
        self,
        x: float,
        y: float,
        owners: set[int] | frozenset[int],
        along: tuple[float, float] | None = None,
        max_deg: float = 30.0,
    ) -> float:
        """Distance beyond the nearest edge of a segment whose owner is not in
        ``owners`` (and, with ``along``, that runs within ``max_deg`` of that direction
        either way), for one point (``reach`` when none is near)."""
        idx = self._candidates(x, y)
        if idx.size == 0:
            return self.reach
        s = self.data[idx]
        keep = ~np.isin(s[:, 5].astype(np.int64), np.array(sorted(owners), dtype=np.int64))
        if along is not None:
            dx, dy = s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]
            norm = np.maximum(np.hypot(dx, dy), 1e-9)
            cos = np.abs(dx * along[0] + dy * along[1]) / norm
            keep &= cos >= math.cos(math.radians(max_deg))
        s = s[keep]
        if s.shape[0] == 0:
            return self.reach
        ax, ay, bx, by, half = s[:, 0], s[:, 1], s[:, 2], s[:, 3], s[:, 4]
        dx, dy = bx - ax, by - ay
        dd = np.maximum(dx * dx + dy * dy, 1e-12)
        t = clip(((x - ax) * dx + (y - ay) * dy) / dd, 0.0, 1.0)
        clear = np.hypot(x - (ax + t * dx), y - (ay + t * dy)) - half
        return float(min(float(clear.min()), self.reach))

    def hits(self, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
        """``clearance(x, y) < margin``; by the compiled module when it is installed
        (``_terrain_native``), the same answer."""
        if self.data.shape[0]:
            got = _terrain_native.segment_hits(self, x, y, margin, CELL_M)
            if got is not None:
                return got
        out: NDArray[np.bool_] = self.clearance(x, y) < margin
        return out

    def clearance(self, x: F64, y: F64) -> F64:
        """Distance beyond the nearest edge for many points (``reach`` when none is
        near: the index only knows segments within its reach of a cell)."""
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        out = np.full(x.shape, self.reach)
        if x.size == 0 or self.data.shape[0] == 0:
            return out
        keys = np.floor(y / CELL_M).astype(np.int64) * 1_000_003 + np.floor(x / CELL_M).astype(
            np.int64
        )
        order = np.argsort(keys, kind="stable")
        sorted_keys = keys[order]
        starts = np.flatnonzero(np.r_[True, sorted_keys[1:] != sorted_keys[:-1]])
        ends = np.r_[starts[1:], len(order)]
        for s0, s1 in zip(starts, ends, strict=True):
            pts = order[s0:s1]
            px0, py0 = float(x[pts[0]]), float(y[pts[0]])
            cell = self._cell((math.floor(py0 / CELL_M), math.floor(px0 / CELL_M)))
            if cell is None:
                continue
            ax, ay, _bx, _by, half, dx, dy, dd = (c[None, :] for c in cell[1])
            qx, qy = x[pts][:, None], y[pts][:, None]
            t = clip(((qx - ax) * dx + (qy - ay) * dy) / dd, 0.0, 1.0)
            dist = np.hypot(qx - (ax + t * dx), qy - (ay + t * dy)) - half
            out[pts] = np.minimum(dist.min(axis=1), self.reach)
        return out


_CELL_BOXES: weakref.WeakKeyDictionary[
    BuildingIndex, dict[tuple[int, int], tuple[F64, F64, F64, F64]]
] = weakref.WeakKeyDictionary()
"""Per index: its cells' building boxes as arrays (``BuildingIndex._cell_boxes``)."""


class BuildingIndex:
    """Building rings on a grid; ``blocked`` = inside a building or within ``margin``
    of one of its rings."""

    def __init__(self, buildings: Sequence[tuple[F64, ...]], reach: float = 5.0) -> None:
        self.buildings = [tuple(np.asarray(r, dtype=np.float64) for r in b) for b in buildings]
        self.reach = reach
        self.cells: dict[tuple[int, int], list[int]] = {}
        self._boxes: list[tuple[float, float, float, float]] = []
        """Per building: the smallest and largest x and y of all its rings' points."""
        for i, rings in enumerate(self.buildings):
            allp = np.concatenate(rings)
            self._boxes.append(
                (
                    float(allp[:, 0].min()),
                    float(allp[:, 0].max()),
                    float(allp[:, 1].min()),
                    float(allp[:, 1].max()),
                )
            )
            x0, y0 = allp.min(axis=0) - reach
            x1, y1 = allp.max(axis=0) + reach
            for r in range(math.floor(y0 / CELL_M), math.floor(y1 / CELL_M) + 1):
                for c in range(math.floor(x0 / CELL_M), math.floor(x1 / CELL_M) + 1):
                    self.cells.setdefault((r, c), []).append(i)

    def blocked(self, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        out = np.zeros(x.shape, dtype=bool)
        if x.size == 0 or not self.buildings:
            return out
        margin = min(margin, self.reach)
        groups: dict[tuple[int, int], list[int]] = {}
        # The cell of each point: floor(v / CELL_M) on the same doubles as one at a time.
        rows = np.floor(y.ravel() / CELL_M).tolist()
        cols = np.floor(x.ravel() / CELL_M).tolist()
        for i, (r, c) in enumerate(zip(rows, cols, strict=True)):
            groups.setdefault((int(r), int(c)), []).append(i)
        for key, members in groups.items():
            ids = self.cells.get(key)
            if not ids:
                continue
            sel = np.array(members, dtype=np.int64)
            qx, qy = x[sel], y[sel]
            hit = np.zeros(sel.size, dtype=bool)
            if len(ids) > 1:
                # The buildings whose box (grown by the margin, the same sums as below)
                # holds none of the points are passed over at once: below, their test
                # finds no point near and changes nothing. The rest go in their order.
                bx0s, bx1s, by0s, by1s = self._cell_boxes(key, ids)
                lx, hx = bx0s - margin, bx1s + margin
                ly, hy = by0s - margin, by1s + margin
                some = (
                    (qx[None, :] >= lx[:, None])
                    & (qx[None, :] <= hx[:, None])
                    & (qy[None, :] >= ly[:, None])
                    & (qy[None, :] <= hy[:, None])
                ).any(axis=1)
                ids = [b for b, s in zip(ids, some.tolist(), strict=True) if s]
            for b in ids:
                rings = self.buildings[b]
                bx0, bx1, by0, by1 = self._boxes[b]
                near = (
                    (qx >= bx0 - margin)
                    & (qx <= bx1 + margin)
                    & (qy >= by0 - margin)
                    & (qy <= by1 + margin)
                    & ~hit
                )
                if not near.any():
                    continue
                nx, ny = qx[near], qy[near]
                inside = points_inside(rings, nx, ny)
                if margin > 0 and not inside.all():
                    inside |= _within(rings, nx, ny, margin)
                hit[np.flatnonzero(near)[inside]] = True
            out[sel] = hit
        return out

    def _cell_boxes(self, key: tuple[int, int], ids: list[int]) -> tuple[F64, F64, F64, F64]:
        """The boxes (x0, x1, y0, y1 as arrays) of a cell's buildings, made once."""
        # Kept beside the index, not in it: a stored stage state stays as it was.
        cache = _CELL_BOXES.setdefault(self, {})
        got = cache.get(key)
        if got is None:
            rows = np.array([self._boxes[b] for b in ids], dtype=np.float64).reshape(-1, 4)
            got = (rows[:, 0], rows[:, 1], rows[:, 2], rows[:, 3])
            cache[key] = got
        return got


def _within(rings: Sequence[F64], x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
    out = np.zeros(x.shape, dtype=bool)
    for ring in rings:
        ax, ay = ring[:, 0], ring[:, 1]
        bx, by = np.roll(ax, -1), np.roll(ay, -1)
        dx, dy = bx - ax, by - ay
        dd = np.maximum(dx * dx + dy * dy, 1e-12)
        qx, qy = x[:, None], y[:, None]
        t = clip(((qx - ax) * dx + (qy - ay) * dy) / dd, 0.0, 1.0)
        d = np.hypot(qx - (ax + t * dx), qy - (ay + t * dy))
        out |= d.min(axis=1) < margin
    return out


class WaterMask:
    """Water body cells on the water lattice, dilated by ``margin`` (whole cells)."""

    def __init__(self, water: WaterBuild | None, margin: float = 2.0) -> None:
        self.lattice = water.lattice if water is not None else None
        self.mask: NDArray[np.bool_] | None = None
        if water is None or not water.bodies:
            return
        lat = water.lattice
        full = np.zeros((lat.n, lat.n), dtype=bool)
        for body in water.bodies:
            h, w = body.patch.mask.shape
            if h and w:
                full[body.patch.r0 : body.patch.r0 + h, body.patch.c0 : body.patch.c0 + w] |= (
                    body.patch.mask
                )
        self.mask = dilate(full, max(1, math.ceil(margin / lat.m)))

    def wet(self, x: F64, y: F64) -> NDArray[np.bool_]:
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        if self.mask is None or self.lattice is None:
            return np.zeros(x.shape, dtype=bool)
        lat = self.lattice
        c = np.floor((x - lat.lo) / lat.m).astype(np.int64)
        r = np.floor((y - lat.lo) / lat.m).astype(np.int64)
        ok = (c >= 0) & (c < lat.n) & (r >= 0) & (r < lat.n)
        out = np.zeros(x.shape, dtype=bool)
        out[ok] = self.mask[r[ok], c[ok]]
        return out


class Occupancy:
    """Accepted placements as discs; a new disc may not overlap an old one."""

    CELL = 10.0

    def __init__(self) -> None:
        self.cells: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
        self.max_radius = 0.0

    def free(self, x: float, y: float, radius: float) -> bool:
        reach = radius + self.max_radius
        c0, c1 = math.floor((x - reach) / self.CELL), math.floor((x + reach) / self.CELL)
        r0, r1 = math.floor((y - reach) / self.CELL), math.floor((y + reach) / self.CELL)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                for ox, oy, orad in self.cells.get((r, c), ()):
                    if (x - ox) ** 2 + (y - oy) ** 2 < (radius + orad) ** 2:
                        return False
        return True

    def add(self, x: float, y: float, radius: float) -> None:
        key = (math.floor(y / self.CELL), math.floor(x / self.CELL))
        self.cells.setdefault(key, []).append((x, y, radius))
        self.max_radius = max(self.max_radius, radius)
