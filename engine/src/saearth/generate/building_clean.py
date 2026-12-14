"""Cleaning for machine-derived building footprints (Overture's ML datasets).

Footprints traced by machine learning on imagery (Microsoft ML Buildings, Google Open
Buildings) differ from mapped ones in known ways: edges a little off square, stair-step
outlines, blobs where a row of houses was seen as one roof, detections that are cars,
containers or solar panels, and footprints over a road or water where the imagery
misled the model. Overture conflates them with OpenStreetMap but not perfectly. The
rules below apply only to buildings with ``Building.machine`` set; mapped footprints
are never changed here (an Overpass build is untouched).

In order (``clean_machine_footprints``):

1. Square up: a footprint whose every edge longer than ``ORTHO_IGNORE_M`` is within
   ``ORTHO_TOL_DEG`` of one main axis or its perpendicular is redrawn with exactly
   square corners (``orthogonalise``): edges are grouped into runs along the two axes,
   each run is put on its length-weighted mean line, and the corners are where those
   lines meet. Rejected (outline kept) when the result self-intersects or changes the
   area by more than ``ORTHO_MAX_AREA_CHANGE``.
2. Vertex budget: Douglas-Peucker from ``SIMPLIFY_START_M``, doubling the tolerance
   until at most ``MACHINE_MAX_POINTS`` points are left (``fit_vertex_budget``).
3. Minimum area ``MACHINE_MIN_AREA_M2``: smaller detections are dropped.
4. Duplicates: a machine footprint that shares at least ``DUPLICATE_SHARE`` of its own
   area, or of the other's, with a mapped footprint or with a larger machine footprint
   already kept is dropped (the mapped one wins; between machine footprints, the larger).
5. Off roads and water: a machine footprint reaching more than the road tolerance into
   a vehicle carriageway, or standing in mapped water, is dropped
   (``saearth.generate.buildings.find_overlaps``; mapped buildings there are only
   flagged, as before).
6. Shared walls: machine footprints have no shared nodes, so ``attached`` is decided by
   geometry: at least ``ATTACH_MIN_M`` of outline within ``ATTACH_GAP_M`` of another
   building. Both buildings are then attached (flat roofs, as for terraces).

Every drop is reported with its reason. All thresholds are own choices, stated with the
measurement that led to them in docs/spikes/15-overture-buildings.md.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from saearth.generate._buildgeom import simplify_ring
from saearth.generate.buildings import find_overlaps
from saearth.generate.water import WaterBuild
from saearth.model.buildings import (
    Building,
    BuildingSet,
    DroppedShape,
    oriented,
    points_in_rings,
    ring_centroid,
    self_intersections,
    signed_area,
)
from saearth.model.roadgraph import RoadGraph

F64 = NDArray[np.float64]

__all__ = [
    "ATTACH_GAP_M",
    "ATTACH_MIN_M",
    "DUPLICATE_SHARE",
    "MACHINE_MAX_POINTS",
    "MACHINE_MIN_AREA_M2",
    "ORTHO_TOL_DEG",
    "CleanResult",
    "clean_machine_footprints",
    "fit_vertex_budget",
    "orthogonalise",
    "overlap_share",
]

ORTHO_TOL_DEG = 12.0
"""Own choice: ML outlines of square buildings come out a few degrees off."""
ORTHO_IGNORE_M = 1.0
"""Own choice: edges shorter than this are stair-step noise and do not decide."""
ORTHO_MAX_AREA_CHANGE = 0.10
MACHINE_MAX_POINTS = 16
"""Own choice: Microsoft footprints in the Lock Haven box have p90 9 and at most 32
points; 16 keeps L and T shapes."""
SIMPLIFY_START_M = 0.5
"""Own choice: about the outline accuracy of a footprint traced on 30-50 cm imagery."""
MACHINE_MIN_AREA_M2 = 20.0
"""Own choice: Overture's buildings guide warns that ML output includes containers,
carports and solar panels; a single garage is about 18-25 m2."""
DUPLICATE_SHARE = 0.3
"""Own choice: shared area as a share of either footprint."""
ATTACH_GAP_M = 0.6
ATTACH_MIN_M = 3.0
"""Own choices: row houses traced separately leave a gap of a few decimetres."""
_BUCKET_M = 50.0


@dataclass(frozen=True, eq=False)
class CleanResult:
    buildings: BuildingSet
    squared: int
    """Machine footprints redrawn with square corners."""
    simplified: int
    """Machine footprints thinned to the vertex budget."""
    dropped: tuple[tuple[str, str], ...]
    """(building ID, reason) dropped here, sorted."""
    attached: int
    """Buildings newly marked attached by geometry."""

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for _, why in self.dropped:
            key = why.split(":", 1)[0]
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items()))


# --------------------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------------------


def _main_axis(ring: F64) -> float:
    """Length-weighted main direction of the edges, modulo 90 degrees (radians)."""
    d = np.roll(ring, -1, axis=0) - ring
    length = np.hypot(d[:, 0], d[:, 1])
    angle = np.arctan2(d[:, 1], d[:, 0])
    c = float((length * np.cos(4 * angle)).sum())
    s = float((length * np.sin(4 * angle)).sum())
    return math.atan2(s, c) / 4.0


def orthogonalise(
    ring: F64,
    tol_deg: float = ORTHO_TOL_DEG,
    *,
    ignore_m: float = ORTHO_IGNORE_M,
    max_area_change: float = ORTHO_MAX_AREA_CHANGE,
) -> F64 | None:
    """The ring with square corners, or None when it is not close to square (see the
    module docstring). Orientation is kept."""
    n = len(ring)
    if n < 4:
        return None
    theta = _main_axis(ring)
    c, s = math.cos(theta), math.sin(theta)
    rot = np.array([[c, s], [-s, c]])
    local = ring @ rot.T
    d = np.roll(local, -1, axis=0) - local
    length = np.hypot(d[:, 0], d[:, 1])
    horizontal = np.abs(d[:, 0]) >= np.abs(d[:, 1])
    ax, ay = np.abs(d[:, 0]), np.abs(d[:, 1])
    off = np.degrees(np.arctan2(np.minimum(ax, ay), np.maximum(ax, ay)))
    if bool((off[length > ignore_m] > tol_deg).any()):
        return None
    # Start where the class changes, so runs do not wrap round the start.
    change = [i for i in range(n) if horizontal[i] != horizontal[i - 1]]
    if not change:
        return None
    start = change[0]
    order = [(start + k) % n for k in range(n)]
    runs: list[tuple[bool, float, float]] = []  # (horizontal, weighted sum, weight)
    for i in order:
        mid = (local[i] + local[(i + 1) % n]) / 2.0
        value = float(mid[1] if horizontal[i] else mid[0])
        w = max(float(length[i]), 1e-6)
        if runs and runs[-1][0] == bool(horizontal[i]):
            h, sv, sw = runs[-1]
            runs[-1] = (h, sv + value * w, sw + w)
        else:
            runs.append((bool(horizontal[i]), value * w, w))
    if len(runs) < 4 or len(runs) % 2:
        return None
    lines = [(h, sv / sw) for h, sv, sw in runs]
    corners = []
    for k in range(len(lines)):
        h0, v0 = lines[k]
        _, v1 = lines[(k + 1) % len(lines)]
        corners.append((v1, v0) if h0 else (v0, v1))
    out_local = np.asarray(corners, dtype=np.float64)
    out: F64 = out_local @ rot
    # Drop zero-length edges left by runs that collapsed.
    keep = np.hypot(*(np.roll(out, -1, axis=0) - out).T) > 1e-6
    out = out[keep]
    if len(out) < 4 or self_intersections(out):
        return None
    before, after = signed_area(ring), signed_area(out)
    if before == 0 or after * before <= 0 or abs(after - before) > max_area_change * abs(before):
        return None
    return out


def fit_vertex_budget(
    ring: F64, max_points: int = MACHINE_MAX_POINTS, start_m: float = SIMPLIFY_START_M
) -> F64:
    """Douglas-Peucker with a doubling tolerance until at most ``max_points`` are left
    and the ring is still simple; the input when no tolerance gets there."""
    if len(ring) <= max_points:
        return ring
    tol = start_m
    for _ in range(12):
        out = simplify_ring(ring, tol)
        if 3 <= len(out) <= max_points and not self_intersections(out):
            return out
        tol *= 2.0
    return ring


def _sample_points(ring: F64, area: float) -> F64:
    """Grid points inside ``ring``, about 2000 at most."""
    step = max(0.5, math.sqrt(max(area, 1.0) / 2000.0))
    x0, y0 = ring.min(axis=0)
    x1, y1 = ring.max(axis=0)
    gx, gy = np.meshgrid(np.arange(x0 + step / 2, x1, step), np.arange(y0 + step / 2, y1, step))
    x, y = gx.ravel(), gy.ravel()
    inside = points_in_rings(x, y, [ring])
    out: F64 = np.column_stack([x[inside], y[inside]])
    return out


def overlap_share(a: Building, b: Building) -> float:
    """Shared area as a share of the smaller of the two footprints (sampled)."""
    small, big = (a, b) if a.area_m2 <= b.area_m2 else (b, a)
    pts = _sample_points(small.outer, small.area_m2)
    if small.holes and len(pts):
        pts = pts[~points_in_rings(pts[:, 0], pts[:, 1], small.holes)]
    if len(pts) == 0:
        return 0.0
    return float(points_in_rings(pts[:, 0], pts[:, 1], big.rings).mean())


def _edge_points(ring: F64, step: float = 0.5) -> F64:
    pts = []
    for p, q in zip(ring, np.roll(ring, -1, axis=0), strict=True):
        k = max(math.ceil(float(np.hypot(*(q - p))) / step), 1)
        t = (np.arange(k) + 0.5) / k
        pts.append(p + t[:, None] * (q - p))
    out: F64 = np.vstack(pts)
    return out


def _near_length(points: F64, ring: F64, gap: float, step: float = 0.5) -> float:
    a = ring
    b = np.roll(ring, -1, axis=0)
    d = b - a
    dd = np.maximum((d * d).sum(axis=1), 1e-18)
    rel = points[:, None, :] - a[None]
    t = np.clip((rel * d[None]).sum(axis=2) / dd[None], 0.0, 1.0)
    dist = np.hypot(*np.moveaxis(rel - t[..., None] * d[None], -1, 0)).min(axis=1)
    return float((dist <= gap).sum()) * step


# --------------------------------------------------------------------------------------
# The pass
# --------------------------------------------------------------------------------------


def _buckets(buildings: Sequence[Building], pad: float) -> dict[tuple[int, int], list[int]]:
    out: dict[tuple[int, int], list[int]] = {}
    for i, b in enumerate(buildings):
        x0, y0 = b.outer.min(axis=0) - pad
        x1, y1 = b.outer.max(axis=0) + pad
        for cx in range(math.floor(x0 / _BUCKET_M), math.floor(x1 / _BUCKET_M) + 1):
            for cy in range(math.floor(y0 / _BUCKET_M), math.floor(y1 / _BUCKET_M) + 1):
                out.setdefault((cx, cy), []).append(i)
    return out


def _near(b: Building, buckets: dict[tuple[int, int], list[int]], pad: float) -> list[int]:
    x0, y0 = b.outer.min(axis=0) - pad
    x1, y1 = b.outer.max(axis=0) + pad
    found: set[int] = set()
    for cx in range(math.floor(x0 / _BUCKET_M), math.floor(x1 / _BUCKET_M) + 1):
        for cy in range(math.floor(y0 / _BUCKET_M), math.floor(y1 / _BUCKET_M) + 1):
            found.update(buckets.get((cx, cy), ()))
    return sorted(found)


def _boxes_meet(a: Building, b: Building, pad: float = 0.0) -> bool:
    return bool(
        (a.outer.min(axis=0) - pad <= b.outer.max(axis=0)).all()
        and (b.outer.min(axis=0) - pad <= a.outer.max(axis=0)).all()
    )


Box = tuple[float, float, float, float]


def _box(b: Building) -> Box:
    """The outer ring's (x0, y0, x1, y1)."""
    x0, y0 = b.outer.min(axis=0).tolist()
    x1, y1 = b.outer.max(axis=0).tolist()
    return x0, y0, x1, y1


def _boxes_meet_b(a: Box, b: Box, pad: float = 0.0) -> bool:
    """``_boxes_meet`` on boxes from ``_box``: the same comparisons."""
    return a[0] - pad <= b[2] and a[1] - pad <= b[3] and b[0] - pad <= a[2] and b[1] - pad <= a[3]


def _near_b(box: Box, buckets: dict[tuple[int, int], list[int]], pad: float) -> list[int]:
    """``_near`` on a box from ``_box``."""
    x0, y0 = box[0] - pad, box[1] - pad
    x1, y1 = box[2] + pad, box[3] + pad
    found: set[int] = set()
    for cx in range(math.floor(x0 / _BUCKET_M), math.floor(x1 / _BUCKET_M) + 1):
        for cy in range(math.floor(y0 / _BUCKET_M), math.floor(y1 / _BUCKET_M) + 1):
            found.update(buckets.get((cx, cy), ()))
    return sorted(found)


def clean_machine_footprints(
    bset: BuildingSet,
    roads: RoadGraph | None = None,
    water: WaterBuild | None = None,
    *,
    min_area_m2: float = MACHINE_MIN_AREA_M2,
    max_points: int = MACHINE_MAX_POINTS,
) -> CleanResult:
    """The cleaning pass of the module docstring. Deterministic: buildings are visited
    in ID order (duplicates: area order, then ID) and the output is sorted by ID."""
    dropped: list[tuple[str, str]] = []
    squared = simplified = 0
    shaped: list[Building] = []
    for b in sorted(bset.buildings, key=lambda x: x.id):
        if not b.machine:
            shaped.append(b)
            continue
        outer = b.outer
        square = orthogonalise(outer)
        if square is not None:
            outer = square
            squared += 1
        thin = fit_vertex_budget(outer, max_points)
        if len(thin) < len(outer):
            simplified += 1
            outer = thin
        outer = oriented(outer, ccw=True)
        area = abs(signed_area(outer)) - sum(abs(signed_area(h)) for h in b.holes)
        if area < min_area_m2:
            dropped.append((b.id, f"small: {area:.1f} m2 is below {min_area_m2:.0f} m2"))
            continue
        if outer is not b.outer:
            b = replace(b, outer=outer, area_m2=area, centroid=ring_centroid(outer))
        shaped.append(b)

    # Duplicates: mapped footprints first, then machine ones by falling area.
    order = sorted(shaped, key=lambda x: (x.machine, -x.area_m2 if x.machine else 0.0, x.id))
    kept: list[Building] = []
    kept_box: list[Box] = []
    grid: dict[tuple[int, int], list[int]] = {}
    for b in order:
        box = _box(b)
        if b.machine:
            hit = None
            for i in _near_b(box, grid, 0.0):
                other = kept[i]
                if not _boxes_meet_b(box, kept_box[i]):
                    continue
                share = overlap_share(b, other)
                if share >= DUPLICATE_SHARE:
                    hit = (other, share)
                    break
            if hit is not None:
                kind = "machine" if hit[0].machine else "mapped"
                dropped.append(
                    (b.id, f"duplicate: {hit[1] * 100:.0f} % shared with {kind} {hit[0].id}")
                )
                continue
        kept.append(b)
        kept_box.append(box)
        x0, y0, x1, y1 = box
        for cx in range(math.floor(x0 / _BUCKET_M), math.floor(x1 / _BUCKET_M) + 1):
            for cy in range(math.floor(y0 / _BUCKET_M), math.floor(y1 / _BUCKET_M) + 1):
                grid.setdefault((cx, cy), []).append(len(kept) - 1)

    # Off carriageways and water.
    machine = [b for b in kept if b.machine]
    if machine and (roads is not None or water is not None):
        overlaps = find_overlaps(machine, roads, water)
        why: dict[str, str] = {}
        for r in overlaps.roads:
            why[r.building_id] = f"on road: reaches {r.depth_m:.1f} m into {r.highway} {r.edge_id}"
        for w in overlaps.water:
            why.setdefault(w.building_id, f"in water: {w.area_m2:.0f} m2 of {w.body_id}")
        dropped += sorted(why.items())
        kept = [b for b in kept if b.id not in why]

    # Shared walls by geometry for machine footprints (and their neighbours).
    kept.sort(key=lambda x: x.id)
    buckets = _buckets(kept, ATTACH_GAP_M)
    boxes = [_box(b) for b in kept]
    newly: set[int] = set()
    for i, b in enumerate(kept):
        if not b.machine or b.attached:
            continue
        pts = _edge_points(b.outer)
        for j in _near_b(boxes[i], buckets, ATTACH_GAP_M):
            if j == i or not _boxes_meet_b(boxes[i], boxes[j], ATTACH_GAP_M):
                continue
            if _near_length(pts, kept[j].outer, ATTACH_GAP_M) >= ATTACH_MIN_M:
                newly.update((i, j))
    final = [
        replace(b, attached=True) if i in newly and not b.attached else b
        for i, b in enumerate(kept)
    ]
    attached = sum(1 for i in newly if not kept[i].attached)
    all_dropped = tuple(sorted(dropped))
    notes = (
        *bset.notes,
        f"machine footprints: {squared} squared, {simplified} thinned, {len(all_dropped)} "
        f"dropped, {attached} marked attached",
    )
    by_id = {b.id: b for b in bset.buildings}
    where = dict(bset.dropped_where)
    for bid, _why in all_dropped:
        src = by_id.get(bid)
        if src is not None:
            where[bid] = DroppedShape(
                round(float(src.centroid[0]), 2),
                round(float(src.centroid[1]), 2),
                round(float(src.area_m2), 1),
                bool(src.machine),
            )
    out_set = BuildingSet(
        tuple(final),
        bset.campuses,
        tuple(sorted((*bset.dropped, *all_dropped))),
        bset.repaired,
        notes,
        {k: where[k] for k in sorted(where)},
    )
    return CleanResult(out_set, squared, simplified, all_dropped, attached)


BRIDGE_BUILDING_TAGS = frozenset({"bridge", "bridge_structure"})
"""``building=bridge`` in OpenStreetMap; Overture classes it ``bridge_structure``."""
BRIDGE_SAMPLE_M = 2.0
"""Bridge decks are tested every this many metres along their centre line."""


def drop_bridge_structures(
    bset: BuildingSet, roads: RoadGraph | None
) -> tuple[BuildingSet, tuple[tuple[str, str], ...]]:
    """Buildings mapped as a bridge that a vehicle road bridge runs through are left
    out: the bridge is drawn from the road, and the outline (often a whole truss or
    span, with its height to the top) would stand as a solid block, as two 61 m
    blocks did by Astoria's bridge (docs/spikes/81). A bridge building with no road
    bridge through it (a skyway between two buildings, with a footway inside) is kept.
    Mapped and machine footprints alike. Returns the set and the (ID, reason) dropped."""
    candidates = [b for b in bset.buildings if b.building_tag in BRIDGE_BUILDING_TAGS]
    decks: list[F64] = []
    for e in roads.edges if roads is not None and candidates else ():
        if not (e.for_vehicles and e.bridge):
            continue
        pts = np.asarray(e.points, dtype=np.float64)
        for p0, p1 in itertools.pairwise(pts):
            n = max(math.ceil(float(np.hypot(*(p1 - p0))) / BRIDGE_SAMPLE_M), 1)
            t = np.linspace(0.0, 1.0, n + 1)[:, None]
            decks.append(p0 + (p1 - p0) * t)
    if not candidates or not decks:
        return bset, ()
    deck = np.concatenate(decks)
    dropped: list[tuple[str, str]] = []
    for b in candidates:
        x0, y0 = b.outer.min(axis=0)
        x1, y1 = b.outer.max(axis=0)
        near = deck[
            (deck[:, 0] >= x0) & (deck[:, 0] <= x1) & (deck[:, 1] >= y0) & (deck[:, 1] <= y1)
        ]
        if near.size and points_in_rings(near[:, 0], near[:, 1], [b.outer]).any():
            dropped.append(
                (b.id, "a bridge structure with a road bridge through it (drawn from the road)")
            )
    if not dropped:
        return bset, ()
    gone = {bid for bid, _ in dropped}
    where = dict(bset.dropped_where)
    for b in bset.buildings:
        if b.id in gone:
            where[b.id] = DroppedShape(
                round(float(b.centroid[0]), 2),
                round(float(b.centroid[1]), 2),
                round(float(b.area_m2), 1),
                bool(b.machine),
            )
    out = BuildingSet(
        tuple(b for b in bset.buildings if b.id not in gone),
        bset.campuses,
        tuple(sorted((*bset.dropped, *dropped))),
        bset.repaired,
        (*bset.notes, f"bridge structures: {len(dropped)} left out (a road bridge runs through)"),
        {k: where[k] for k in sorted(where)},
    )
    return out, tuple(sorted(dropped))
