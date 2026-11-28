"""A limit on how far road grading may move the ground away from the road itself.

Road grading sets the ground under each road to its profile and blends the ground
beside it back to the terrain on side slopes. On a steep valley side (Cochem's Moselle
slopes) that blend can cut or fill more than 25 m a grid cell or two off the road
(docs/spikes/54-five-map-faults.md, section 10). Like the rail cut cap
(``rail.RailOptions.cut_cap_m``), a grid node off the road keeps the terrain beyond
``CAP_M``: its change is clipped to the cap, and each road with clipped nodes gets one
finding. Nodes on a road's own carriageway (within ``CORE_M`` of its centre line plus
half its width) are never clipped: the road must stand on its ground; a change beyond
the cap there is a finding of its own (high).

Writes world-model layers only (a new height grid and findings).
"""

from __future__ import annotations

import dataclasses
import itertools
import math

import numpy as np
from numpy.typing import NDArray

from saearth.generate._roadgrade import GradeResult
from saearth.generate.analysis import Finding, make
from saearth.model.roadgraph import RoadGraph

CAP_M = 25.0
"""Own choice, the rail cut cap's value: the most road grading may move a grid node off
the carriageway."""
CORE_M = 2.0
"""Margin past half the road width that still counts as the road's own ground."""
NEAR_M = 80.0
"""A clipped node is put on the nearest vehicle road within this distance."""


@dataclasses.dataclass(frozen=True)
class CapResult:
    grade: GradeResult
    findings: tuple[Finding, ...]
    clipped_nodes: int
    worst_m: float
    """The largest change asked for (before clipping), signed."""

    def note(self) -> str:
        return (
            f"road grading cap {CAP_M:.0f} m: {self.clipped_nodes} nodes off the road clipped "
            f"(most asked {self.worst_m:+.1f} m), {len(self.findings)} findings"
        )


def _distance_to_edges(
    xs: NDArray[np.float64], ys: NDArray[np.float64], graph: RoadGraph
) -> tuple[NDArray[np.float64], list[str], NDArray[np.float64]]:
    """Per point: distance to the nearest vehicle edge's centre line, its ID, its half
    width."""
    best = np.full(len(xs), math.inf)
    ids = [""] * len(xs)
    half = np.zeros(len(xs))
    for e in sorted(graph.edges, key=lambda e: e.id):
        if not e.for_vehicles or e.bridge or e.tunnel:
            continue
        p = np.asarray(e.points, dtype=np.float64)
        for a, b in itertools.pairwise(p):
            d = b - a
            den = float(d @ d)
            t = (
                np.zeros(len(xs))
                if den <= 0
                else np.clip(((xs - a[0]) * d[0] + (ys - a[1]) * d[1]) / den, 0.0, 1.0)
            )
            dist = np.hypot(xs - (a[0] + t * d[0]), ys - (a[1] + t * d[1]))
            better = dist < best
            best[better] = dist[better]
            half[better] = e.width_m / 2.0
            for k in np.flatnonzero(better):
                ids[int(k)] = e.id
    return best, ids, half


def cap_grading(
    before: NDArray[np.floating], grade: GradeResult, graph: RoadGraph, cap_m: float = CAP_M
) -> CapResult:
    """``grade`` with every off-road node's change clipped to ``cap_m`` (module notes).
    ``before`` is the grid road grading started from."""
    h0 = np.asarray(before, dtype=np.float64)
    h1 = np.asarray(grade.heights, dtype=np.float64)
    delta = h1 - h0
    over = np.argwhere(np.abs(delta) > cap_m)
    if over.size == 0:
        return CapResult(
            grade, (), 0, float(delta.flat[np.argmax(np.abs(delta))]) if delta.size else 0.0
        )
    xs = (grade.origin[0] + over[:, 1] * grade.spacing).astype(np.float64)
    ys = (grade.origin[1] + over[:, 0] * grade.spacing).astype(np.float64)
    dist, ids, half = _distance_to_edges(xs, ys, graph)
    out = h1.copy()
    by_edge: dict[tuple[str, bool], list[tuple[float, float, float]]] = {}
    clipped = 0
    for k, (r, c) in enumerate(over):
        d = float(delta[r, c])
        on_road = dist[k] <= half[k] + CORE_M
        if not on_road:
            out[r, c] = h0[r, c] + math.copysign(cap_m, d)
            clipped += 1
        eid = ids[k] if dist[k] <= NEAR_M else ""
        by_edge.setdefault((eid, bool(on_road)), []).append((d, float(xs[k]), float(ys[k])))
    findings: list[Finding] = []
    for (eid, on_road), items in sorted(by_edge.items()):
        d, x, y = max(items, key=lambda t: (abs(t[0]), t[1], t[2]))
        what = "cut" if d < 0 else "fill"
        feats = [eid] if eid else [f"grid:{round(x)}:{round(y)}"]
        if on_road:
            findings.append(
                make(
                    "road_grade_extreme",
                    "high",
                    (x, y),
                    feats,
                    f"Road {eid or 'here'} needs a {what} of {abs(d):.0f} m under its own "
                    f"carriageway (limit {cap_m:.0f} m off the road). The road is built as "
                    "graded; check its profile: a bridge or tunnel may be missing in the data.",
                    (),
                    {"change_m": round(d, 1), "nodes": len(items)},
                )
            )
        else:
            findings.append(
                make(
                    "road_grade_capped",
                    "medium",
                    (x, y),
                    feats,
                    f"Grading beside road {eid or 'here'} would {what} the ground {abs(d):.0f} m "
                    f"(limit {cap_m:.0f} m). The terrain is kept beyond the limit at "
                    f"{len(items)} grid nodes: a steeper bank stays beside the road.",
                    (),
                    {"change_m": round(d, 1), "nodes": len(items)},
                )
            )
    worst = float(delta.flat[np.argmax(np.abs(delta))])
    new = dataclasses.replace(grade, heights=out.astype(np.float32))
    return CapResult(new, tuple(findings), clipped, worst)
