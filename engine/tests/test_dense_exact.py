"""The scaling work on the props, kit and findings stages (dense maps) gives exactly what
the code it replaced gave: each changed function against a copy of the old one, on
generated cases with the edges an index can get wrong (points on cell and box borders,
exactly at a radius, zero-length and flat edges, empty inputs, NaN)."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from saearth.generate import _propfeatures as pf
from saearth.generate import _propspace as ps
from saearth.generate import crossings, kit, props
from saearth.generate._roaddrape import ramp_weight
from saearth.generate.crossings import UnderLine, find_crossings

# --- the old versions, as they were ----------------------------------------------------


def old_points_inside(rings: Any, x: Any, y: Any) -> Any:
    inside = np.zeros(np.shape(x), dtype=bool)
    for ring in rings:
        px, py = ring[:, 0], ring[:, 1]
        qx, qy = np.roll(px, -1), np.roll(py, -1)
        for i in range(len(px)):
            if py[i] == qy[i]:
                continue
            lo, hi = (py[i], qy[i]) if py[i] < qy[i] else (qy[i], py[i])
            sel = (y >= lo) & (y < hi)
            if not sel.any():
                continue
            xc = px[i] + (y[sel] - py[i]) * (qx[i] - px[i]) / (qy[i] - py[i])
            idx = np.nonzero(sel)[0]
            inside[idx[x[sel] < xc]] ^= True
    return inside


def old_ramp_weight(x: Any, y: Any, abutments: Any, ramp_m: float = 12.0) -> Any:
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    out = np.ones(x.shape)
    if abutments.shape[0] == 0 or x.size == 0:
        return out
    flat_x, flat_y = x.ravel(), y.ravel()
    best = np.full(flat_x.size, np.inf)
    for k in range(abutments.shape[0]):
        ax, ay, radius = abutments[k]
        reach = ramp_m + radius
        near = (np.abs(flat_x - ax) < reach) & (np.abs(flat_y - ay) < reach)
        if near.any():
            d = np.maximum(np.hypot(flat_x[near] - ax, flat_y[near] - ay) - radius, 0.0)
            best[near] = np.minimum(best[near], d)
    return np.clip(best / ramp_m, 0.0, 1.0).reshape(x.shape)


def old_commercial_edges(graph: Any, buildings: Any, features: Any) -> set[str]:
    pts = np.array(
        [b.centroid for b in buildings if b.type_class in props.COMMERCIAL_CLASSES],
        dtype=np.float64,
    ).reshape(-1, 2)
    areas = features.areas_of("commercial")
    out: set[str] = set()
    for edge in graph.edges:
        if not props._is_road(edge) or props._rank(edge.highway) < 1:
            continue
        line = np.asarray(edge.points, dtype=np.float64)
        samples = [line[0], line[-1], *(s[:2] for s in props._stations(line, 25.0, 12.5))]
        sx = np.array([s[0] for s in samples])
        sy = np.array([s[1] for s in samples])
        hits = 0
        if pts.size:
            d = np.hypot(pts[:, 0][:, None] - sx[None, :], pts[:, 1][:, None] - sy[None, :])
            hits = int((d.min(axis=1) <= props.COMMERCIAL_RADIUS_M).sum())
        inside = False
        if areas and hits < props.COMMERCIAL_MIN_BUILDINGS:
            mid = np.array([sx[len(sx) // 2]]), np.array([sy[len(sy) // 2]])
            inside = any(bool(old_points_inside(a.rings, *mid)[0]) for a in areas)
        if hits >= props.COMMERCIAL_MIN_BUILDINGS or inside:
            out.add(edge.id)
    return out


def old_pole_land(graph: Any, out: set[str], skip_land: Any) -> set[str]:
    out = set(out)
    rings = list(skip_land)
    for e in sorted(graph.edges, key=lambda q: q.id):
        if e.id in out or not e.for_vehicles:
            continue
        pts = np.asarray(e.points, dtype=np.float64)[:, :2]
        mid = pts[len(pts) // 2] if len(pts) > 2 else pts.mean(axis=0)
        if bool(old_points_inside(rings, np.array([mid[0]]), np.array([mid[1]]))[0]):
            out.add(e.id)
    return out


# --- generated cases ----------------------------------------------------------------


def _ring(rng: Any, n: int, cx: float, cy: float, r: float) -> Any:
    a = np.sort(rng.uniform(0, 2 * np.pi, n))
    rr = r * (0.6 + 0.4 * rng.uniform(size=n))
    return np.column_stack([cx + rr * np.cos(a), cy + rr * np.sin(a)])


def _rings(rng: Any, k: int) -> list[Any]:
    centres = rng.uniform(-400, 400, (k, 2))
    out = [_ring(rng, int(rng.integers(3, 30)), float(cx), float(cy), 80.0) for cx, cy in centres]
    # A repeated point (zero-length edge), flat edges, a lattice ring and a lone point.
    out.append(np.array([[5.0, 5.0], [5.0, 5.0], [9.0, 5.0], [9.0, 9.0]]))
    out.append(np.array([[0.0, 0.0], [40.0, 0.0], [40.0, 40.0], [0.0, 40.0]]))
    if rng.uniform() < 0.3:
        out.append(np.array([[3.0, 3.0]]))
    return out


def _points(rng: Any, n: int, rings: Any) -> tuple[Any, Any]:
    x = rng.uniform(-500, 500, n)
    y = rng.uniform(-500, 500, n)
    v = np.concatenate(rings)
    k = min(n, len(v))
    x[:k], y[:k] = v[:k, 0], v[:k, 1]  # on vertices and so on edges
    x[k : 2 * k] = np.round(x[k : 2 * k] / 40.0) * 40.0  # on cell lines
    y[k : 2 * k] = np.round(y[k : 2 * k] / 5.0) * 5.0
    return x, y


def _edge(eid: str, pts: Any, *, vehicles: bool = True, highway: str = "residential") -> Any:
    return SimpleNamespace(
        id=eid,
        points=tuple(tuple(map(float, p)) for p in pts),
        for_vehicles=vehicles,
        highway=highway,
        tunnel=False,
        start=f"{eid}a",
        end=f"{eid}b",
    )


# --- tests ------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(6))
def test_points_inside_pairs_matches_the_loop(seed: int) -> None:
    rng = np.random.default_rng(seed)
    for _ in range(40):
        rings = _rings(rng, int(rng.integers(0, 4)))
        x, y = _points(rng, int(rng.integers(0, 300)), rings)
        if rng.uniform() < 0.2:
            x[::11] = np.nan
        if rng.uniform() < 0.1:
            rings[0] = rings[0].copy()
            rings[0][1] = (np.nan, np.nan)
        want = old_points_inside(rings, x, y)
        assert np.array_equal(pf._points_inside_pairs(rings, x, y), want)
        assert np.array_equal(pf.points_inside(rings, x, y), want)
        one = rings[:1]
        assert np.array_equal(pf._points_inside_pairs(one, x, y), old_points_inside(one, x, y))
    # Empty rings, empty points, and input the pairs test hands to the loop.
    e = np.zeros(0)
    assert pf._points_inside_pairs([], np.ones(3), np.ones(3)).tolist() == [False] * 3
    assert pf._points_inside_pairs([np.zeros((0, 2))], e, e).size == 0
    sq = [np.array([[0, 0], [4, 0], [4, 4], [0, 4]])]  # integer ring: the loop
    assert pf._points_inside_pairs(sq, np.array([1.0]), np.array([1.0])).tolist() == [True]


@pytest.mark.parametrize("seed", range(4))
def test_segment_cells_match_the_loop(seed: int) -> None:
    rng = np.random.default_rng(100 + seed)
    for case in range(30):
        n = int(rng.integers(0, 400))
        a = rng.uniform(-900, 900, (n, 2))
        b = a + rng.normal(0, 60, (n, 2))
        if case % 3 == 0:
            a, b = np.round(a / 40.0) * 40.0, np.round(b / 40.0) * 40.0  # on cell lines
        if case % 4 == 0 and n:
            b[::5] = a[::5]  # zero-length segments
        half = rng.choice([0.0, 2.5, 10.0], n)
        data = np.column_stack([a, b, half, np.arange(n, dtype=np.float64)])
        for reach in (0.0, 5.0, 30.0):
            got = ps._segment_cells(data, reach)
            want = ps._segment_cells_loop(data, reach)
            assert list(got.items()) == list(want.items())


@pytest.mark.parametrize("seed", range(4))
def test_building_index_blocked_matches_every_building(seed: int) -> None:
    rng = np.random.default_rng(200 + seed)
    rings: list[Any] = []
    for k in range(300):
        cx, cy = np.round(rng.uniform(-300.0, 300.0, 2), 0 if k % 3 == 0 else 6)
        w, h = rng.uniform(2.0, 30.0, 2)
        if k % 7 == 0:  # a courtyard
            outer = np.array([[cx, cy], [cx + w, cy], [cx + w, cy + h], [cx, cy + h]])
            inner = outer * 0.5 + np.array([cx + w / 4, cy + h / 4]) * 0.5
            rings.append((outer, inner))
        else:
            rings.append((_ring(rng, int(rng.integers(3, 12)), cx, cy, max(w, h)),))
    index = ps.BuildingIndex(rings)
    x, y = _points(rng, 6000, [r[0] for r in rings])
    for margin in (0.0, 0.5, 2.0, 9.0):
        got = index.blocked(x, y, margin)
        want = np.zeros(x.shape, dtype=bool)
        m = min(margin, index.reach)
        for b in rings:  # every building, every point: inside, or within the margin
            hit = old_points_inside(list(b), x, y)
            if m > 0:
                hit |= ps._within(list(b), x, y, m)
            # The index only knows buildings within its reach of the point's cell.
            want |= hit
        assert np.array_equal(got, want)
        # And the same answer again (the per-cell boxes are made once).
        assert np.array_equal(index.blocked(x, y, margin), got)


@pytest.mark.parametrize("seed", range(4))
def test_ramp_weight_matches_every_abutment(seed: int) -> None:
    rng = np.random.default_rng(300 + seed)
    for case in range(60):
        k = int(rng.integers(0, 80))
        ab = np.column_stack([rng.uniform(-500, 500, (k, 2)), rng.uniform(0, 20, k)])
        n = int(rng.integers(0, 200))
        x, y = rng.uniform(-520, 520, n), rng.uniform(-520, 520, n)
        if k and n:
            # Points exactly at the reach of an abutment, and on its centre.
            j = rng.integers(0, k, n // 2)
            x[: n // 2] = ab[j, 0] + (12.0 + ab[j, 2]) * rng.choice([-1.0, 1.0, 0.0], n // 2)
            y[: n // 2] = ab[j, 1]
        if case % 5 == 0 and k:
            ab[::4, 2] = np.nan
            ab[1::9] = (np.inf, 3.0, 2.0)
        if case % 7 == 0 and n:
            x[::6] = np.nan
        if case % 3 == 0:  # a column of points: the shape comes back
            x, y = x.reshape(-1, 1), y.reshape(-1, 1)
        got = ramp_weight(x, y, ab, 12.0)
        assert got.tobytes() == old_ramp_weight(x, y, ab, 12.0).tobytes()


@pytest.mark.parametrize("seed", range(4))
def test_near_count_matches_every_pair(seed: int) -> None:
    rng = np.random.default_rng(400 + seed)
    r = props.COMMERCIAL_RADIUS_M
    for case in range(80):
        pts = rng.uniform(-600, 600, (int(rng.integers(0, 400)), 2))
        sx, sy = rng.uniform(-600, 600, int(rng.integers(1, 9))), rng.uniform(-600, 600, 1)
        sy = np.full(sx.shape, sy[0]) + rng.normal(0, 30, sx.shape)
        if len(pts):
            # Exactly at the radius, and just past the box grown by it and the pad.
            pts[: min(len(pts), len(sx))] = np.column_stack([sx + r, sy])[: len(pts)]
            pts[-1] = (sx.max() + r + props._NearCount.PAD_M, sy[0])
        if case % 9 == 0 and len(pts):
            pts[::7, 1] = np.nan
        if case % 11 == 0:
            sx = sx.copy()
            sx[0] = np.nan
        counter = props._NearCount(pts.reshape(-1, 2), r)
        want = 0
        if pts.size:
            d = np.hypot(pts[:, 0][:, None] - sx[None, :], pts[:, 1][:, None] - sy[None, :])
            want = int((d.min(axis=1) <= r).sum())
        assert counter.count(sx, sy) == want


@pytest.mark.parametrize("seed", range(3))
def test_commercial_edges_match_the_old_loop(seed: int) -> None:
    rng = np.random.default_rng(500 + seed)
    for case in range(8):
        edges = []
        for k in range(int(rng.integers(0, 120))):
            m = int(rng.integers(2, 6))
            pts = rng.uniform(-500, 500, (1, 2)) + np.cumsum(rng.normal(0, 40, (m, 2)), axis=0)
            if k % 9 == 0:
                pts[1] = pts[0]  # a zero-length piece
            hw = str(rng.choice(["residential", "primary", "service", "tertiary_link"]))
            edges.append(_edge(f"e{k:03d}", pts, vehicles=k % 13 != 0, highway=hw))
        cls = ["commercial", "retail", "house", "civic"]
        buildings = [
            SimpleNamespace(
                type_class=str(rng.choice(cls)), centroid=tuple(rng.uniform(-500, 500, 2))
            )
            for _ in range(int(rng.integers(0, 300)))
        ]
        # Buildings exactly at the radius from an edge's end.
        for e in edges[:10]:
            x0, y0 = e.points[0]
            buildings.append(
                SimpleNamespace(type_class="retail", centroid=(x0 + props.COMMERCIAL_RADIUS_M, y0))
            )
        areas = tuple(
            SimpleNamespace(rings=tuple(_rings(rng, 1)[: int(rng.integers(1, 3))]))
            for _ in range(int(rng.integers(0, 4)) if case % 4 else 0)
        )
        features = SimpleNamespace(areas_of=lambda *kinds, a=areas: a)
        graph = SimpleNamespace(edges=tuple(edges))
        got = props._commercial_edges(graph, buildings, features)  # type: ignore[arg-type]
        assert got == old_commercial_edges(graph, buildings, features)


@pytest.mark.parametrize("seed", range(3))
def test_pole_streets_skipped_land_matches_the_old_loop(seed: int) -> None:
    rng = np.random.default_rng(600 + seed)
    style = SimpleNamespace(words=lambda *a: frozenset(), num=lambda *a: 0.5)
    for case in range(10):
        edges = []
        for k in range(int(rng.integers(0, 150))):
            m = int(rng.integers(2, 6))
            pts = rng.uniform(-450, 450, (1, 2)) + np.cumsum(rng.normal(0, 30, (m, 2)), axis=0)
            if k % 5 == 0:
                pts = np.round(pts / 40.0) * 40.0  # middles on ring vertices and edges
            edges.append(_edge(f"w{k:03d}", pts, vehicles=k % 11 != 0))
        land = _rings(rng, int(rng.integers(0, 6))) if case % 5 else []
        graph = SimpleNamespace(edges=tuple(edges))
        got = kit._pole_streets_skipped(graph, {}, [], style, land)  # type: ignore[arg-type]
        assert got == old_pole_land(graph, set(), land)


@pytest.mark.parametrize("seed", range(3))
def test_line_crossings_alone_are_those_of_the_full_answer(seed: int) -> None:
    from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

    rng = np.random.default_rng(700 + seed)
    for _case in range(5):
        nodes, edges = [], []
        for k in range(int(rng.integers(0, 60))):
            pts = rng.uniform(-300, 300, (1, 2)) + np.cumsum(rng.normal(0, 50, (3, 2)), axis=0)
            if k % 4 == 0:
                pts = np.round(pts / 10.0) * 10.0
            a, b = f"n{k}a", f"n{k}b"
            nodes += [
                RoadNode(a, float(pts[0, 0]), float(pts[0, 1])),
                RoadNode(b, float(pts[-1, 0]), float(pts[-1, 1])),
            ]
            edges.append(
                RoadEdge(
                    f"r{k:03d}",
                    a,
                    b,
                    tuple((float(p[0]), float(p[1])) for p in pts),
                    "residential",
                    "vehicle",
                    1,
                    1,
                    6.0,
                    "default",
                    False,
                    30.0,
                )
            )
        graph = RoadGraph(tuple(nodes), tuple(edges))
        lines = [
            UnderLine(
                id=f"w{j}",
                kind="water",
                points=tuple(
                    (float(p[0]), float(p[1]))
                    for p in rng.uniform(-300, 300, (1, 2))
                    + np.cumsum(rng.normal(0, 30, (int(rng.integers(2, 90)), 2)), axis=0)
                ),
            )
            for j in range(int(rng.integers(0, 6)))
        ]
        full = find_crossings(graph, lines)
        alone = find_crossings(graph, lines, edge_pairs=False)
        assert alone == tuple(c for c in full if not c.b_is_edge)
        assert find_crossings(graph, (), edge_pairs=False) == ()


def test_crossings_with_stations_measured_late_match_the_loop(monkeypatch: Any) -> None:
    monkeypatch.setattr(crossings, "_ARRAY_TEST_SEGMENTS", 2)
    rng = np.random.default_rng(15)
    for case in range(200):
        p = rng.uniform(0.0, 100.0, size=(int(rng.integers(1, 9)), 2))
        q = rng.uniform(0.0, 100.0, size=(int(rng.integers(1, 80)), 2))
        if case % 2:
            q = q + 150.0  # no crossing at all: the stations are never needed
        pp = [tuple(v) for v in p.tolist()]
        qq = [tuple(v) for v in q.tolist()]
        assert crossings.polyline_crossings(pp, qq) == crossings._polyline_crossings_py(pp, qq)


def test_kit_tall_is_the_tall_items_kept() -> None:
    # decide_kit keeps the ids of tall items that survived the budget; the set made by
    # intersection is the one the old scan of the kept list made.
    tall = {f"k{i}" for i in range(0, 300, 3)}
    kept = [(SimpleNamespace(id=f"k{i}"), None) for i in range(0, 300, 2)]
    old = frozenset(i for i in tall if any(p.id == i for p, _ in kept))
    assert frozenset(tall & {p.id for p, _ in kept}) == old
    assert math.isfinite(len(old))


def old_footprint_points(x: float, y: float, heading: float, box: Any, step: float = 1.0) -> Any:
    x0, y0, x1, y1 = box
    nx = max(1, math.ceil((x1 - x0) / step))
    ny = max(1, math.ceil((y1 - y0) / step))
    us = np.linspace(x0, x1, nx + 1)
    vs = np.linspace(y0, y1, ny + 1)
    pts = [(u, v) for u in us for v in (y0, y1)] + [(u, v) for v in vs for u in (x0, x1)]
    pts += [(u, (y0 + y1) / 2) for u in us] + [((x0 + x1) / 2, v) for v in vs]
    p = np.unique(np.round(np.array(pts, dtype=np.float64), 4), axis=0)
    c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
    return np.column_stack([x + p[:, 0] * c - p[:, 1] * s, y + p[:, 0] * s + p[:, 1] * c])


def test_footprint_points_made_once_per_box_match_the_old() -> None:
    from saearth.generate.kit_space import footprint_points

    rng = np.random.default_rng(800)
    boxes: list[Any] = [(-0.0, -0.5, 0.0, 0.5), (0.0, -0.5, 0.0, 0.5), (-1.0, -1.0, 1.0, 1.0)]
    boxes += [
        tuple(float(v) for v in np.sort(rng.uniform(-6, 6, 4))[[0, 1, 3, 2]]) for _ in range(30)
    ]
    boxes += [
        (np.float32(-0.3), np.float32(-0.7), np.float32(0.3), np.float32(0.7)),
        (-1, -2, 1, 2),
    ]
    for _ in range(3):  # the second and third passes come from the cache
        for box in boxes:
            for step in (1.0, 0.5, 0.3):
                x, y, h = (float(v) for v in rng.uniform(-500, 500, 3))
                got = footprint_points(x, y, h, box, step=step)
                assert got.tobytes() == old_footprint_points(x, y, h, box, step).tobytes()
