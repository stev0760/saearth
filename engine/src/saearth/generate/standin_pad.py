"""Level pads and foundation skirts under stock models placed as buildings.

A stock model (a stand-in of ``saearth.generate.standins`` or a service's stock
exterior of ``saearth.generate.business.place_exteriors``) has a flat floor. On sloping
ground it either hangs over the downhill side with a view under it, or sinks into the
uphill side (docs/spikes/54, fault 3: Bellefonte's chapel 9.3 m over the hill, Rural
Test's Ammu-Nation 3.7 m). The rules here:

- **Slope limit.** The terrain mesh under the model's footprint may differ by at most
  ``PAD_RELIEF_MAX_M`` between its lowest and highest point. Above that the stock model
  is not used and the generated building (with its own foundation) stays.
- **Level pad.** The pad's floor is the middle of that range, so the ground is cut on
  the uphill side and built up on the downhill side by at most half the limit each.
  Every grid node of every terrain cell that touches the footprint (plus
  ``PAD_MARGIN_M``) is set to the floor, so all terrain triangles under the model lie
  at its floor; outside that ring the ground returns to its own height over one cell.
  Nodes near a carriageway are left alone (the roads are already draped).
- **Skirt.** Wherever the ground along the footprint's outline still lies below the
  floor (a node left alone near a road, a later stage that lowered the ground), a
  foundation strip hangs from the floor to ``SKIRT_DEPTH_M`` below the ground, drawn
  and in the collision, so there is never a view or a way under the model.

Everything here works on height grids and plain arrays (rule 6); nothing is random.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate._buildgeom import ground_extremes
from saearth.generate._roadgrade import GridSpec, sample_triangles

F64 = NDArray[np.float64]
I64 = NDArray[np.int64]

PAD_RELIEF_MAX_M = 3.0
"""Own choice: a stock model stands on a pad only where the ground under its footprint
rises by at most this much (cut and fill at most 1.5 m each). Measured on the five maps
of 2026-11-27 (docs/spikes/54): Bellefonte's chapel 9.5 m, Rural Test's Ammu-Nation
3.5 m and two barns 7.8 and 5.8 m are over it; the stock churches of Lock Haven and
Kiruna (0.2 to 0.8 m) are under it."""
PAD_MARGIN_M = 0.5
"""The pad reaches this far past the footprint before the cells it touches are taken."""
SKIRT_DEPTH_M = 0.5
"""The skirt reaches this far below the ground it hangs to."""
SKIRT_MIN_GAP_M = 0.05
"""A piece of outline whose ground lies less than this below the floor gets no skirt."""
SKIRT_INSET_M = 0.1
"""The skirt stands this far inside the model's outline, behind its walls' base."""
SKIRT_STEP_M = 2.0
"""The skirt follows the ground in pieces at most this long."""


def footprint_ring(x: float, y: float, heading_deg: float, dims: Mapping[str, Any]) -> F64:
    """The model's footprint rectangle (``catalog.query.model_dimensions``: ``width``,
    ``depth``, ``angle``, ``cx``, ``cy`` in the model's frame) placed with its origin at
    (x, y), turned counter-clockwise by ``heading_deg``; counter-clockwise ring (4, 2)."""
    h = math.radians(heading_deg)
    a = math.radians(float(dims["angle"]))
    hw, hd = float(dims["width"]) / 2.0, float(dims["depth"]) / 2.0
    out = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        lx, ly = sx * hw, sy * hd
        mx = float(dims["cx"]) + lx * math.cos(a) - ly * math.sin(a)
        my = float(dims["cy"]) + lx * math.sin(a) + ly * math.cos(a)
        out.append(
            (x + mx * math.cos(h) - my * math.sin(h), y + mx * math.sin(h) + my * math.cos(h))
        )
    ring = np.asarray(out, dtype=np.float64)
    if _area2(ring) < 0:
        ring = ring[::-1].copy()
    return ring


def _area2(ring: F64) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def relief(ring: F64, heights: NDArray[np.floating], spec: GridSpec) -> tuple[float, float]:
    """(lowest, highest) terrain-mesh height under the ring."""
    return ground_extremes((np.asarray(ring, dtype=np.float64),), heights, spec)


def slope_reason(
    ring: F64,
    heights: NDArray[np.floating],
    spec: GridSpec,
    limit_m: float = PAD_RELIEF_MAX_M,
) -> str | None:
    """Why a stock model with this footprint cannot stand here (None: it can)."""
    lo, hi = relief(ring, heights, spec)
    if hi - lo > limit_m:
        return f"the ground under it rises {hi - lo:.1f} m (limit {limit_m:g} m)"
    return None


def _cells_touching(ring: F64, spec: GridSpec, margin: float) -> list[tuple[int, int]]:
    """(row, col) of the cells (SW node index) whose square meets the ring grown by
    ``margin`` (separating-axis test of two convex polygons)."""
    centre = ring.mean(axis=0)
    grown = np.array(
        [
            centre + (p - centre) * (1.0 + margin / max(float(np.hypot(*(p - centre))), 1e-6))
            for p in ring
        ]
    )
    s = spec.spacing
    c0 = max(math.floor((grown[:, 0].min() - spec.x0) / s), 0)
    c1 = min(math.floor((grown[:, 0].max() - spec.x0) / s), spec.cols - 2)
    r0 = max(math.floor((grown[:, 1].min() - spec.y0) / s), 0)
    r1 = min(math.floor((grown[:, 1].max() - spec.y0) / s), spec.rows - 2)
    axes = [np.array([1.0, 0.0]), np.array([0.0, 1.0])]
    for p, q in zip(grown, np.roll(grown, -1, axis=0), strict=True):
        d = q - p
        n = float(np.hypot(*d))
        if n > 1e-9:
            axes.append(np.array([-d[1], d[0]]) / n)
    out = []
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            x0, y0 = spec.x0 + c * s, spec.y0 + r * s
            sq = np.array([[x0, y0], [x0 + s, y0], [x0 + s, y0 + s], [x0, y0 + s]])
            if all(
                (sq @ ax).max() >= (grown @ ax).min() and (grown @ ax).max() >= (sq @ ax).min()
                for ax in axes
            ):
                out.append((r, c))
    return out


def pad_nodes(ring: F64, spec: GridSpec, margin: float = PAD_MARGIN_M) -> list[tuple[int, int]]:
    """(row, col) of every grid node of every terrain cell that touches the ring grown
    by ``margin``, sorted: the nodes that must all stand at one height for every terrain
    triangle under the ring to lie at it."""
    nodes: set[tuple[int, int]] = set()
    for r, c in _cells_touching(np.asarray(ring, dtype=np.float64), spec, margin):
        nodes.update(((r, c), (r, c + 1), (r + 1, c), (r + 1, c + 1)))
    return sorted(nodes)


@dataclass(frozen=True)
class Pads:
    floors: Mapping[str, float]
    """Floor height (the pad level) by ID."""
    changed: int
    """Grid nodes moved."""
    max_cut_m: float = 0.0
    max_fill_m: float = 0.0
    """Largest cut and fill at a pad node (the cells around the footprint included)."""
    kept: Mapping[str, int] = field(default_factory=dict)
    """Pad nodes left alone near a carriageway, by ID (the skirt covers the gap)."""


def level_pads(
    heights: NDArray[np.floating],
    spec: GridSpec,
    rings: Sequence[tuple[str, F64]],
    keep: Callable[[F64], NDArray[np.bool_]] | None = None,
    *,
    margin: float = PAD_MARGIN_M,
) -> Pads:
    """Set the pad nodes of each ring (``_cells_touching``) to its floor, the middle of
    the ground's range under the ring, in place. ``keep(points)`` marks nodes that must
    not move (near a carriageway). Rings in the given order; a node shared by two pads
    takes the later one."""
    floors: dict[str, float] = {}
    kept: dict[str, int] = {}
    changed = 0
    cut = fill = 0.0
    for key, ring in rings:
        ring = np.asarray(ring, dtype=np.float64)
        lo, hi = relief(ring, heights, spec)
        floor = (lo + hi) / 2.0
        floors[key] = floor
        ordered = pad_nodes(ring, spec, margin)
        if not ordered:
            continue
        pts = np.array(
            [[spec.x0 + c * spec.spacing, spec.y0 + r * spec.spacing] for r, c in ordered]
        )
        frozen = keep(pts) if keep is not None else np.zeros(len(ordered), dtype=bool)
        for (r, c), fz in zip(ordered, frozen, strict=True):
            if fz:
                kept[key] = kept.get(key, 0) + 1
                continue
            old = float(heights[r, c])
            if abs(old - floor) > 1e-6:
                cut = max(cut, old - floor)
                fill = max(fill, floor - old)
                heights[r, c] = floor
                changed += 1
    return Pads(floors, changed, cut, fill, dict(sorted(kept.items())))


@dataclass(frozen=True)
class Skirt:
    positions: F64
    """(n, 3) local metres."""
    triangles: I64
    """(m, 3), facing out of the ring."""
    runs: F64
    """(n,) distance along the outline at each vertex (texture ``u`` in metres)."""
    max_gap_m: float
    length_m: float
    """Outline length that has a skirt."""


def skirt(
    ring: F64,
    floor: float,
    heights: NDArray[np.floating],
    spec: GridSpec,
    *,
    inset: float = SKIRT_INSET_M,
    depth: float = SKIRT_DEPTH_M,
    min_gap: float = SKIRT_MIN_GAP_M,
    step: float = SKIRT_STEP_M,
) -> Skirt | None:
    """A foundation strip round a counter-clockwise ring from ``floor`` down to
    ``depth`` below the terrain mesh, in pieces at most ``step`` long, where the ground
    lies at least ``min_gap`` below the floor (None when it nowhere does)."""
    ring = np.asarray(ring, dtype=np.float64)
    if _area2(ring) < 0:
        ring = ring[::-1]
    centre = ring.mean(axis=0)
    inner = np.array(
        [
            p + (centre - p) * min(inset / max(float(np.hypot(*(centre - p))), 1e-6), 0.5)
            for p in ring
        ]
    )
    pos: list[list[float]] = []
    tri: list[list[int]] = []
    runs: list[float] = []
    run = 0.0
    gap_max = 0.0
    length = 0.0
    for a, b in zip(inner, np.roll(inner, -1, axis=0), strict=True):
        edge = float(np.hypot(*(b - a)))
        if edge < 1e-6:
            continue
        n = max(1, math.ceil(edge / step))
        ts = np.linspace(0.0, 1.0, n + 1)
        pts = a + np.outer(ts, b - a)
        g = sample_triangles(heights, spec, pts[:, 0], pts[:, 1])
        for k in range(n):
            g0, g1 = float(g[k]), float(g[k + 1])
            gap = floor - min(g0, g1)
            if gap >= min_gap:
                gap_max = max(gap_max, gap)
                length += edge / n
                i = len(pos)
                u0, u1 = run + edge * ts[k], run + edge * ts[k + 1]
                p0, p1 = pts[k], pts[k + 1]
                pos += [
                    [p0[0], p0[1], min(g0, floor) - depth],
                    [p1[0], p1[1], min(g1, floor) - depth],
                    [p1[0], p1[1], floor],
                    [p0[0], p0[1], floor],
                ]
                runs += [u0, u1, u1, u0]
                # Counter-clockwise ring: faces the right of a -> b, the outside (the
                # winding of ``buildings._walls``).
                tri += [[i, i + 1, i + 2], [i, i + 2, i + 3]]
        run += edge
    if not pos:
        return None
    return Skirt(
        np.asarray(pos, dtype=np.float64),
        np.asarray(tri, dtype=np.int64),
        np.asarray(runs, dtype=np.float64),
        gap_max,
        length,
    )
