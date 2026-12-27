"""Bridges over water by rule: decks follow the mapped water, not only the bridge tag.

``plan_water_decks(graph, water)`` runs after ``roads.ground_shallow_bridges`` and before
``gradesep.plan_grade_separations``. It looks at every vehicle road against the water
areas the water stage will carve (``water.build_water_bodies``: mapped water areas, and
rivers buffered from their centreline) and applies three rules, in this order:

1. **A mapped bridge reaches past its water.** Where the water under a bridge runs on
   past the end of the bridge way (mapped wider than the bridge, or a river buffered
   wider than it is), the deck is lengthened into the approach road
   until it reaches ``DECK_MARGIN_M`` past the water. The approach must be a single
   at-grade road at that node (as in ``gradesep``); otherwise the shortfall is listed.
2. **A crossing with no bridge tag.** A road that crosses water (water on both sides of
   it at the middle of the wet stretch) with no bridge at either end gets a deck
   invented over the wet stretch plus the margin, when the stretch is longer than
   ``CULVERT_MAX_M`` and no longer than ``MAX_DECK_M``.

Rule 2 uses mapped water areas only: a river buffered from its centreline
(``water.DEFAULT_LINE_WIDTH_M`` when the way has no width tag) is a guess of its width,
so no deck is invented over it. Rule 1 follows any water the stage carves, buffered or
mapped: once the water is drawn, a deck that stops short of it leaves a causeway.
3. **A culvert.** A shorter wet stretch stays a road on the ground: the road is a
   culvert, and the water stage leaves the water out under its carriageway
   (``water.carve_water`` protects the road core, ``cover_water`` never draws water
   under a road that is not a bridge).

A road running along the shore (water on one side only) is left alone. A hand edit
``deck="ground"`` on an edge keeps it on the ground. New pieces are named as in
``gradesep`` (``<edge id>~g<k>``) and flagged ``RoadEdge.invented_bridge``.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from saearth.generate._roadgrade import GradeResult
from saearth.generate.gradesep import DECK_MARGIN_M, _split_spans
from saearth.generate.water import Lattice, WaterBuild, WaterCover
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

CULVERT_MAX_M = 6.0
"""Own choice: water up to this long along the road passes under it in a culvert (the
same width under which a centreline-only stream is not drawn at all,
``water.MIN_LINE_WIDTH_M``)."""
MAX_DECK_M = 120.0
"""Own choice: an invented deck is never longer than this (longer wet stretches are a
road through mapped water, more likely a mapping fault than a missing bridge)."""
STEP_M = 0.5
"""Sampling step along the road centreline."""
SIDE_M = 3.0
"""The sides of the road are tested this far past the carriageway edge."""
GAP_M = 2.0
"""Wet stretches closer than this along a road are one stretch."""


@dataclass(frozen=True)
class WaterDeckPlan:
    lengthened: tuple[tuple[str, str], ...] = ()
    """(new deck piece id, why) for decks lengthened into an approach."""
    invented: tuple[tuple[str, str], ...] = ()
    """(new deck piece id, why) for decks invented over a crossing with no bridge tag."""
    culverts: tuple[tuple[str, float], ...] = ()
    """(edge id, wet metres) for crossings kept on the ground as culverts."""
    short: tuple[tuple[str, str, float], ...] = ()
    """(bridge edge, water body, metres) where the deck could not be lengthened."""
    skipped: tuple[tuple[str, str], ...] = ()
    """(edge id, why) for wet stretches no rule builds (along the shore, too long, a
    buffered centreline, a hand edit)."""

    def note(self) -> str:
        return (
            f"water decks: {len(self.lengthened)} deck pieces lengthened over water, "
            f"{len(self.invented)} invented, {len(self.culverts)} culverts, "
            f"{len(self.short)} decks short of their water, {len(self.skipped)} wet "
            "stretches left on the ground"
        )


def _labels(water: WaterBuild) -> tuple[NDArray[np.int32], list[bool], list[str]]:
    """Lattice of body index (-1 dry), whether each body is a mapped area, body ids."""
    lat = water.lattice
    label = np.full((lat.n, lat.n), -1, dtype=np.int32)
    mapped: list[bool] = []
    ids: list[str] = []
    for k, body in enumerate(water.bodies):
        p = body.patch
        h, w = p.mask.shape
        view = label[p.r0 : p.r0 + h, p.c0 : p.c0 + w]
        view[p.mask & (view < 0)] = k
        mapped.append(bool(body.rings))
        ids.append(body.id)
    return label, mapped, ids


def _at(label: NDArray[np.int32], lat: Lattice, x: F64, y: F64) -> NDArray[np.int32]:
    c = np.floor((x - lat.lo) / lat.m).astype(np.int64)
    r = np.floor((y - lat.lo) / lat.m).astype(np.int64)
    ok = (c >= 0) & (c < lat.n) & (r >= 0) & (r < lat.n)
    out = np.full(x.shape, -1, dtype=np.int32)
    out[ok] = label[r[ok], c[ok]]
    return out


F64 = NDArray[np.float64]


@dataclass(frozen=True)
class _Wet:
    a: float
    b: float
    body: int
    crossing: bool


def _wet_stretches(e: RoadEdge, label: NDArray[np.int32], lat: Lattice) -> list[_Wet]:
    pts = np.asarray(e.points, dtype=np.float64)
    seg = np.hypot(*np.diff(pts, axis=0).T)
    length = float(seg.sum())
    if length <= 0:
        return []
    n = max(2, math.ceil(length / STEP_M) + 1)
    s = np.linspace(0.0, length, n)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    x = np.interp(s, cum, pts[:, 0])
    y = np.interp(s, cum, pts[:, 1])
    lab = _at(label, lat, x, y)
    wet = np.nonzero(lab >= 0)[0]
    if wet.size == 0:
        return []
    runs: list[list[int]] = [[int(wet[0]), int(wet[0])]]
    for i in wet[1:]:
        if s[i] - s[runs[-1][1]] <= GAP_M:
            runs[-1][1] = int(i)
        else:
            runs.append([int(i), int(i)])
    out: list[_Wet] = []
    off = e.width_m / 2.0 + SIDE_M
    for i0, i1 in runs:
        mid = (i0 + i1) // 2
        j0, j1 = max(0, mid - 1), min(n - 1, mid + 1)
        dx, dy = x[j1] - x[j0], y[j1] - y[j0]
        dl = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / dl, dx / dl
        sides = _at(
            label,
            lat,
            np.array([x[mid] + nx * off, x[mid] - nx * off]),
            np.array([y[mid] + ny * off, y[mid] - ny * off]),
        )
        bodies = lab[i0 : i1 + 1]
        body = int(np.bincount(bodies[bodies >= 0]).argmax())
        # A sample marks the half step either side of it.
        a = max(0.0, float(s[i0]) - STEP_M / 2)
        b = min(length, float(s[i1]) + STEP_M / 2)
        out.append(_Wet(a, b, body, bool((sides >= 0).all())))
    return out


def plan_water_decks(
    graph: RoadGraph,
    water: WaterBuild | None,
    *,
    culvert_max_m: float = CULVERT_MAX_M,
    max_deck_m: float = MAX_DECK_M,
    margin_m: float = DECK_MARGIN_M,
) -> tuple[RoadGraph, WaterDeckPlan]:
    """Lengthen and invent decks over water (see the module docstring)."""
    if water is None or not water.bodies:
        return graph, WaterDeckPlan()
    lat = water.lattice
    label, mapped, body_ids = _labels(water)
    edges = {e.id: e for e in graph.edges}
    adj: dict[str, list[RoadEdge]] = {n.id: [] for n in graph.nodes}
    for e in graph.edges:
        if e.for_vehicles:
            adj.setdefault(e.start, []).append(e)
            adj.setdefault(e.end, []).append(e)

    def approach(node: str, eid: str) -> RoadEdge | None:
        others = [o for o in adj.get(node, []) if o.id != eid]
        if len(others) != 1:
            return None
        o = others[0]
        if o.bridge or o.tunnel or o.deck == "ground":
            return None
        return o

    def bridge_at(node: str, eid: str) -> bool:
        return any(o.bridge for o in adj.get(node, []) if o.id != eid)

    spans: dict[str, list[tuple[float, float, str]]] = {}
    kinds: dict[str, str] = {}
    culverts: list[tuple[str, float]] = []
    short: list[tuple[str, str, float]] = []
    skipped: list[tuple[str, str]] = []
    for e in sorted(edges.values(), key=lambda v: v.id):
        if not e.for_vehicles or e.tunnel:
            continue
        stretches = _wet_stretches(e, label, lat)
        if not stretches:
            continue
        length = e.length
        for w in stretches:
            body = body_ids[w.body]
            if e.bridge:
                # Rule 1, from the deck's side: water within the margin of an end.
                for gap, node in ((w.a, e.start), (length - w.b, e.end)):
                    need = margin_m - gap
                    if need <= 1e-6:
                        continue
                    nxt = approach(node, e.id)
                    if nxt is None:
                        if not bridge_at(node, e.id) and len(adj.get(node, [])) > 1:
                            short.append((e.id, body, round(need, 2)))
                        continue
                    reach = min(need, nxt.length)
                    span = (0.0, reach) if nxt.start == node else (nxt.length - reach, nxt.length)
                    spans.setdefault(nxt.id, []).append((*span, f"deck of {e.id} over {body}"))
                    kinds[nxt.id] = "lengthened"
                    if need - reach > 1e-6:
                        short.append((e.id, body, round(need - reach, 2)))
                continue
            if e.deck == "ground":
                skipped.append((e.id, "kept on the ground by a hand edit"))
                continue
            at_start = w.a <= STEP_M and bridge_at(e.start, e.id)
            at_end = w.b >= length - STEP_M and bridge_at(e.end, e.id)
            if at_start or at_end:
                # Rule 1, from the approach's side: the water runs on past the bridge.
                if at_start:
                    spans.setdefault(e.id, []).append(
                        (0.0, min(length, w.b + margin_m), f"deck lengthened over {body}")
                    )
                if at_end:
                    spans.setdefault(e.id, []).append(
                        (max(0.0, w.a - margin_m), length, f"deck lengthened over {body}")
                    )
                kinds[e.id] = "lengthened"
                continue
            wet_m = w.b - w.a
            if not mapped[w.body]:
                # A buffered centreline is a guess of the width: no deck is invented
                # over it (a mapped bridge next to it is lengthened, above).
                if w.crossing and wet_m > culvert_max_m:
                    skipped.append((e.id, f"{wet_m:.0f} m over {body}, a buffered centreline"))
                continue
            if not w.crossing:
                skipped.append((e.id, f"along the shore of {body}"))
                continue
            if wet_m <= culvert_max_m:
                culverts.append((e.id, round(wet_m, 1)))
                continue
            if wet_m + 2 * margin_m > max_deck_m:
                skipped.append((e.id, f"{wet_m:.0f} m over {body}, too long for a deck"))
                continue
            spans.setdefault(e.id, []).append(
                (max(0.0, w.a - margin_m), min(length, w.b + margin_m), f"deck over {body}")
            )
            kinds.setdefault(e.id, "invented")

    out_edges: dict[str, RoadEdge] = dict(edges)
    new_nodes: list[RoadNode] = []
    lengthened: list[tuple[str, str]] = []
    invented: list[tuple[str, str]] = []
    for eid in sorted(spans):
        e = edges[eid]
        why = "; ".join(sorted({w for _, _, w in spans[eid]}))
        target = lengthened if kinds[eid] == "lengthened" else invented
        pieces, nodes, flags = _split_spans(e, spans[eid])
        if len(pieces) == 1:
            if flags[0]:
                out_edges[eid] = replace(e, bridge=True, invented_bridge=True)
                target.append((eid, why))
            continue
        del out_edges[eid]
        new_nodes.extend(nodes)
        for piece in pieces:
            out_edges[piece.id] = piece
            if piece.invented_bridge:
                target.append((piece.id, why))
    if not lengthened and not invented:
        new_graph = graph
    else:
        new_graph = graph.with_edges(
            (out_edges[k] for k in sorted(out_edges, key=_order_key(graph))), new_nodes
        )
    return new_graph, WaterDeckPlan(
        lengthened=tuple(sorted(lengthened)),
        invented=tuple(sorted(invented)),
        culverts=tuple(sorted(culverts)),
        short=tuple(sorted(set(short))),
        skipped=tuple(sorted(set(skipped))),
    )


def _order_key(graph: RoadGraph) -> Callable[[str], tuple[int, str]]:
    """Keep the graph's edge order; new pieces take their parent's place."""
    rank = {e.id: k for k, e in enumerate(graph.edges)}

    def key(eid: str) -> tuple[int, str]:
        base = eid.split("~g")[0] if eid not in rank else eid
        while base not in rank and "~g" in base:
            base = base.rsplit("~g", 1)[0]
        return (rank.get(base, len(rank)), eid)

    return key


def visible_water(cover: WaterCover, grade: GradeResult) -> Callable[[float, float], bool]:
    """``f(x, y) -> bool``: water is drawn at (x, y) in the game. ``cover`` is the
    ``water.WaterCover`` and ``grade`` the final ``GradeResult``: a point is water when a
    rectangle covers it and the ground there is below the rectangle's level (a rectangle
    spills under higher banks, where it is hidden)."""
    from saearth.generate._roadgrade import GridSpec, sample_bilinear

    h = np.asarray(grade.heights, dtype=np.float64)
    spec = GridSpec(grade.spacing, grade.origin[0], grade.origin[1], h.shape[0], h.shape[1])
    rects = tuple(cover.rects)
    x0 = np.array([r.x0 for r in rects])
    x1 = np.array([r.x1 for r in rects])
    y0 = np.array([r.y0 for r in rects])
    y1 = np.array([r.y1 for r in rects])
    lv = np.array([r.level_m for r in rects])
    cut = getattr(cover, "channel_cut", None)

    def test(x: float, y: float) -> bool:
        if not rects:
            return False
        hit = (x0 <= x) & (x <= x1) & (y0 <= y) & (y <= y1)
        if not hit.any():
            return False
        g = float(sample_bilinear(h, spec, np.array([x]), np.array([y]))[0])
        if cut is not None:
            # A channel's ground is its banks' (``channelbank``, docs/spikes/110).
            g = float(cut.visible(np.array([x]), np.array([y]), np.array([g]))[0][0])
        # A rapid's surface falls along it (``water.WaterRect.z_at``).
        tops = np.array(
            [
                float(rects[i].z_at(x, y)) if getattr(rects[i], "sloped", False) else lv[i]
                for i in np.flatnonzero(hit)
            ]
        )
        return bool((g < tops - VISIBLE_MARGIN_M).any())

    return test


VISIBLE_MARGIN_M = 0.05
"""Ground this close under a water level counts as dry (the bank lip)."""


def causeway_stretches(
    e: RoadEdge, visible: Callable[[float, float], bool], *, culvert_max_m: float = CULVERT_MAX_M
) -> tuple[list[tuple[float, float, float]], float]:
    """Stretches of an at-grade road with drawn water on both sides, longer than a
    culvert: [(x, y, metres)] at their middles, and the metres kept as culverts."""
    pts = np.asarray(e.points, dtype=np.float64)
    seg = np.hypot(*np.diff(pts, axis=0).T)
    length = float(seg.sum())
    if length <= 0:
        return [], 0.0
    n = max(2, math.ceil(length / STEP_M) + 1)
    s = np.linspace(0.0, length, n)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    x = np.interp(s, cum, pts[:, 0])
    y = np.interp(s, cum, pts[:, 1])
    off = e.width_m / 2.0 + SIDE_M
    both = np.zeros(n, dtype=bool)
    for i in range(n):
        j0, j1 = max(0, i - 1), min(n - 1, i + 1)
        dx, dy = x[j1] - x[j0], y[j1] - y[j0]
        dl = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / dl, dx / dl
        both[i] = visible(x[i] + nx * off, y[i] + ny * off) and visible(
            x[i] - nx * off, y[i] - ny * off
        )
    out: list[tuple[float, float, float]] = []
    culvert = 0.0
    i = 0
    while i < n:
        if not both[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and both[j + 1]:
            j += 1
        metres = float(s[j] - s[i]) + STEP_M
        mid = (i + j) // 2
        if metres <= culvert_max_m:
            culvert += metres
        else:
            out.append((float(x[mid]), float(y[mid]), metres))
        i = j + 1
    return out, culvert
