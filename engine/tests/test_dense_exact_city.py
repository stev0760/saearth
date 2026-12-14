"""The scaling work on the zones, kit and findings stages of a dense city map gives
exactly what the code it replaced gave: each changed function against a copy of the old
one, on generated cases with the edges an index can get wrong (points on cell and box
borders, exactly at a radius, zero-length segments, empty inputs, NaN)."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from saearth.generate import crossings, kit, parking
from saearth.generate import roadsigns as grs
from saearth.generate.buildings import rule_class
from saearth.generate.crossings import UnderLine
from saearth.generate.kit_space import DiscLayer, KitSpace
from saearth.generate.roadsign_rules import parse_roadsign_rules
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

# --- the old versions, as they were ----------------------------------------------------


def old_building_walls(ctx: Any, x0: float, y0: float, x1: float, y1: float) -> list[Any]:
    rings = []
    for b in ctx.building_list:
        bx0, by0 = b.outer.min(axis=0)
        bx1, by1 = b.outer.max(axis=0)
        if bx1 < x0 or bx0 > x1 or by1 < y0 or by0 > y1:
            continue
        rings += list(b.rings)
    return rings


def old_fenced(line: Any, features: Any, clear: float) -> bool:
    ring = np.asarray(line.points, dtype=np.float64)
    a, b = ring[:-1], ring[1:]
    for other in features.lines:
        if other.kind not in ("fence", "wall") or other.id == line.id:
            continue
        pts = np.asarray(other.points, dtype=np.float64)
        d = b - a
        ll = np.maximum((d**2).sum(axis=1), 1e-12)
        for q in pts:
            t = np.clip(((q - a) * d).sum(axis=1) / ll, 0.0, 1.0)
            dist = np.hypot(*(a + d * t[:, None] - q).T)
            if float(dist.min()) <= clear:
                return True
    return False


def old_disc_hits(layer: DiscLayer, x: Any, y: Any, margin: float) -> Any:
    x = np.atleast_1d(np.asarray(x, dtype=np.float64))
    y = np.atleast_1d(np.asarray(y, dtype=np.float64))
    out = np.zeros(x.shape, dtype=bool)
    reach = layer.max_r + margin
    k = max(1, math.ceil(reach / layer.CELL))
    for i in range(x.size):
        cx, cy = math.floor(x[i] / layer.CELL), math.floor(y[i] / layer.CELL)
        hit = False
        for dc in range(-k, k + 1):
            for dr in range(-k, k + 1):
                for dx, dy, dr_ in layer.cells.get((cx + dc, cy + dr), ()):
                    if math.hypot(x[i] - dx, y[i] - dy) < dr_ + margin:
                        hit = True
                        break
                if hit:
                    break
            if hit:
                break
        out[i] = hit
    return out


def old_resample(points: Any, step: float) -> Any:
    seg = np.diff(points, axis=0)
    lens = np.hypot(seg[:, 0], seg[:, 1])
    out = [points[0]]
    for a, d, length in zip(points[:-1], seg, lens, strict=True):
        n = max(1, math.ceil(length / step))
        for i in range(1, n + 1):
            out.append(a + d * (i / n))
    return np.array(out, dtype=np.float64)


def old_wall_nearest(walls: Any, x: float, y: float, reach: float) -> Any:
    if not len(walls.a):
        return None
    d = walls.b - walls.a
    l2 = np.maximum((d * d).sum(axis=1), 1e-12)
    t = np.clip(((np.array([x, y]) - walls.a) * d).sum(axis=1) / l2, 0.1, 0.9)
    q = walls.a + t[:, None] * d
    dist = np.hypot(q[:, 0] - x, q[:, 1] - y)
    k = int(np.argmin(dist))
    if float(dist[k]) > reach:
        return None
    ln = math.sqrt(float(l2[k]))
    n = (float(d[k, 1] / ln), float(-d[k, 0] / ln))
    return (float(q[k, 0]), float(q[k, 1])), n


def old_crossing(self: Any) -> None:
    classes = set(self.rules.words("crossing", "classes"))
    values = set(self.rules.words("crossing", "values"))
    lit = [self.j.xy[n] for n in sorted(self.inp.lit) if n in self.j.xy]
    lit_arr = np.array(lit) if lit else np.zeros((0, 2))
    roads = [
        e
        for e in sorted(self.inp.graph.edges, key=lambda q: q.id)
        if e.for_vehicles and e.highway in classes
    ]
    for pt in sorted(self.inp.crossings, key=lambda q: q.id):
        if pt.tags.get("crossing", "yes") not in values:
            continue
        if (
            len(lit_arr)
            and float(np.hypot(lit_arr[:, 0] - pt.x, lit_arr[:, 1] - pt.y).min()) < 40.0
        ):
            continue
        if self.near_edge(pt.x, pt.y):
            continue
        best = None
        for e in roads:
            p = np.asarray(e.points, dtype=np.float64)[:, :2]
            if not (
                p[:, 0].min() - 2 <= pt.x <= p[:, 0].max() + 2
                and p[:, 1].min() - 2 <= pt.y <= p[:, 1].max() + 2
            ):
                continue
            c = grs._cum(p)
            for k in range(len(p) - 1):
                a, b = p[k], p[k + 1]
                d = b - a
                l2 = float(d @ d) or 1e-12
                t = min(max(float((np.array([pt.x, pt.y]) - a) @ d) / l2, 0.0), 1.0)
                dist = float(np.hypot(*(a + t * d - np.array([pt.x, pt.y]))))
                if dist < 1.5 and (best is None or dist < best[0]):
                    best = (dist, e, float(c[k] + t * math.sqrt(l2)))
        if best is None:
            continue
        _, e, s0 = best
        p = np.asarray(e.points, dtype=np.float64)[:, :2]
        length = float(grs._cum(p)[-1])
        for sign, label in ((-1.0, "a"), (1.0, "b")):
            if e.oneway and sign > 0:
                continue
            opts = []
            n0 = None
            for back in (1.5, 3.0, 5.0):
                s = s0 + sign * back
                if not 0.0 <= s <= length:
                    continue
                q, tan = grs.point_at(p, s)
                travel = tan * (-sign)
                n0 = -travel if n0 is None else n0
                o = q + self.side(travel) * (e.width_m / 2 + self.setback)
                opts.append((o[0], o[1]))
            if n0 is not None:
                self.place(
                    "crossing",
                    f"rsign/crossing/{pt.id}/{label}",
                    "crossing",
                    opts,
                    (n0[0], n0[1]),
                    "mapped",
                )


def old_find_crossings(
    graph: Any, lines: Any = (), *, edges: Any = None, edge_pairs: bool = True
) -> Any:
    keep = None if edges is None else set(edges)
    index: dict[tuple[int, int], list[int]] = {}
    all_edges = graph.edges
    pair_edges = all_edges if edge_pairs else ()
    for k, e in enumerate(pair_edges):
        for c in crossings._cells(e.points, crossings.GRID_M):
            index.setdefault(c, []).append(k)
    out: list[Any] = []
    seen: set[tuple[int, int]] = set()
    for k, e in enumerate(pair_edges):
        cand: set[int] = set()
        for c in crossings._cells(e.points, crossings.GRID_M):
            cand.update(index.get(c, ()))
        for m in sorted(cand):
            if m <= k:
                continue
            o = all_edges[m]
            if keep is not None and e.id not in keep and o.id not in keep:
                continue
            if {e.start, e.end} & {o.start, o.end}:
                continue
            if (k, m) in seen:
                continue
            seen.add((k, m))
            for x, y, sa, sb, ang in crossings._polyline_crossings_py(e.points, o.points):
                out.append(crossings.Crossing(e.id, o.id, True, x, y, sa, sb, ang))
    line_index: dict[tuple[int, int], list[int]] = {}
    for k, line in enumerate(lines):
        for c in crossings._cells(line.points, crossings.GRID_M):
            line_index.setdefault(c, []).append(k)
    for e in all_edges:
        if keep is not None and e.id not in keep:
            continue
        cand = set()
        for c in crossings._cells(e.points, crossings.GRID_M):
            cand.update(line_index.get(c, ()))
        for m in sorted(cand):
            line = lines[m]
            for x, y, sa, sb, ang in crossings._polyline_crossings_py(e.points, line.points):
                out.append(crossings.Crossing(e.id, line.id, False, x, y, sa, sb, ang))
    out.sort(key=lambda c: (c.a, c.b, c.s_a))
    return tuple(out)


def same(a: Any, b: Any) -> bool:
    """Equal, NaN for NaN and bit for bit (0.0 and -0.0 apart)."""
    if isinstance(a, float) and isinstance(b, float):
        return a.hex() == b.hex()
    if isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    return bool(a == b)


# --- parking: building walls -----------------------------------------------------------


def _ring(rng: np.random.Generator, cx: float, cy: float) -> np.ndarray:
    w, h = (float(v) for v in rng.choice([0.0, 1.0, 2.5, 7.0], 2))
    return np.array(
        [[cx, cy], [cx + w, cy], [cx + w, cy + h], [cx, cy + h], [cx, cy]], dtype=np.float64
    )


def _building(rng: np.random.Generator, k: int) -> Any:
    cx, cy = (float(v) for v in rng.integers(-20, 20, 2) * 2.5)
    outer = _ring(rng, cx, cy)
    if k % 17 == 3:
        outer = outer.copy()
        outer[1, 0] = np.nan
    holes = (_ring(rng, cx + 0.5, cy + 0.5),) if k % 5 == 0 else ()
    return SimpleNamespace(id=f"b{k:03d}", outer=outer, rings=(outer, *holes))


@pytest.mark.parametrize("seed", range(6))
def test_building_walls_match_the_loop(seed: int) -> None:
    rng = np.random.default_rng(seed)
    blist = tuple(_building(rng, k) for k in range(int(rng.integers(0, 60))))
    ctx = SimpleNamespace(building_list=blist)
    queries = [(-1e9, -1e9, 1e9, 1e9), (0.0, 0.0, 0.0, 0.0), (np.nan, 0.0, 5.0, 5.0)]
    for _ in range(80):
        x0, y0 = (float(v) for v in rng.integers(-25, 25, 2) * 2.5)
        w, h = (float(v) for v in rng.choice([0.0, 2.5, 5.0, 40.0], 2))
        queries.append((x0, y0, x0 + w, y0 + h))
    for q in queries:
        got = parking._building_walls(ctx, *q)  # type: ignore[arg-type]
        want = old_building_walls(ctx, *q)
        assert [id(r) for r in got] == [id(r) for r in want]


def test_building_walls_other_dtypes_use_the_loop() -> None:
    ring = np.array([[0, 0], [2, 0], [2, 2], [0, 0]], dtype=np.float32)
    ctx = SimpleNamespace(building_list=(SimpleNamespace(outer=ring, rings=(ring,)),))
    for q in ((0.0, 0.0, 1.0, 1.0), (2.0000001, 0.0, 3.0, 1.0), (5.0, 5.0, 6.0, 6.0)):
        got = parking._building_walls(ctx, *q)  # type: ignore[arg-type]
        want = old_building_walls(ctx, *q)
        assert [id(r) for r in got] == [id(r) for r in want]


# --- kit: substation fences, disc layers, resampling -----------------------------------


def _kit_line(lid: str, kind: str, pts: Any) -> kit.KitLine:
    return kit.KitLine(lid, kind, np.asarray(pts, dtype=np.float64), ())


@pytest.mark.parametrize("seed", range(8))
def test_fenced_matches_the_loop(seed: int) -> None:
    rng = np.random.default_rng(seed)
    lines = []
    for k in range(int(rng.integers(0, 40))):
        n = int(rng.integers(1, 6))
        start = rng.integers(-30, 30, 2) * 1.5
        pts = start + np.cumsum(rng.integers(-4, 5, (n, 2)) * 1.0, axis=0)
        if k % 13 == 4:
            pts = pts.copy()
            pts[0, 1] = np.nan
        kind = ("fence", "wall", "hedge", "substation")[k % 4]
        lines.append(_kit_line(f"l{k}", kind, pts))
    subs = [
        _kit_line("s0", "substation", [[0, 0], [6, 0], [6, 6], [0, 6], [0, 0]]),
        _kit_line("s1", "substation", [[10, -3], [13, -3], [13, 0], [10, 0], [10, -3]]),
        _kit_line("s2", "substation", [[1, 1], [1, 1]]),  # zero-length outline
        _kit_line("l1", "substation", [[-5, -5], [5, 5]]),  # shares an id with a fence
    ]
    features = kit.KitFeatures((), tuple(lines + subs), {})
    for clear in (0.0, 1.5, 3.0, 4.5, 1e-9):
        style = SimpleNamespace(num=lambda _s, _k, _d, c=clear: c)
        for s in subs:
            assert kit._fenced(s, features, style) == old_fenced(s, features, clear)  # type: ignore[arg-type]


def test_fenced_exactly_at_clear() -> None:
    sub = _kit_line("s", "substation", [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]])
    for x in (13.0, 13.0 + 1e-12, 13.0 - 1e-12, -3.0, -3.0000001):
        fence = _kit_line("f", "fence", [[x, 5.0], [x, 6.0]])
        features = kit.KitFeatures((), (sub, fence), {})
        style = SimpleNamespace(num=lambda _s, _k, _d: 3.0)
        assert kit._fenced(sub, features, style) == old_fenced(sub, features, 3.0)  # type: ignore[arg-type]


@pytest.mark.parametrize("seed", range(8))
def test_disc_layer_hits_match_the_loop(seed: int) -> None:
    rng = np.random.default_rng(seed)
    layer = DiscLayer("t")
    queries: list[tuple[Any, Any]] = []
    for _round in range(6):
        for _ in range(int(rng.integers(0, 80))):
            x, y = (float(v) for v in rng.integers(-60, 60, 2) * 1.25)
            r = float(rng.choice([0.0, 0.5, 1.0, 8.5, 25.0]))
            layer.add(x, y, r)
        for _ in range(10):
            n = int(rng.integers(0, 30))
            qx = rng.integers(-70, 70, n) * 1.25 + rng.choice([0.0, 0.25, 0.5], n)
            qy = rng.integers(-70, 70, n) * 1.25
            queries.append((qx, qy))
        # Points exactly on cell lines and exactly at a radius from a disc.
        queries.append((np.array([0.0, 20.0, -20.0, 40.0]), np.array([0.0, -20.0, 20.0, 0.0])))
        for margin in (0.0, 0.4, 1.5, 2.0):
            for qx, qy in queries:
                got = layer.hits(qx, qy, margin)
                want = old_disc_hits(layer, qx, qy, margin)
                assert got.tolist() == want.tolist()


def test_disc_layer_hits_at_the_radius_and_odd_inputs() -> None:
    layer = DiscLayer("t", [(0.0, 0.0, 1.0), (19.999, 0.0, 0.0), (3.0, 4.0, 4.0)])
    x = np.array([1.0, -1.0, 0.0, 1.4, 20.0, 3.0, 3.0 + 5.4, 0.0])
    y = np.array([0.0, 0.0, 1.0, 0.0, 0.0, 9.4, 4.0, -0.4])
    for margin in (0.0, 0.4, -0.5, 1e-12):
        assert layer.hits(x, y, margin).tolist() == old_disc_hits(layer, x, y, margin).tolist()
    assert layer.hits(np.zeros(0), np.zeros(0), 0.4).tolist() == []
    assert DiscLayer("e").hits(x, y, 0.4).tolist() == [False] * x.size
    with pytest.raises(ValueError):
        layer.hits(np.array([np.nan]), np.array([0.0]), 0.4)
    inf = DiscLayer("i", [(0.0, 0.0, math.inf)])
    with pytest.raises(OverflowError):
        old_disc_hits(inf, x, y, 0.0)
    with pytest.raises(OverflowError):
        inf.hits(x, y, 0.0)
    nan = DiscLayer("n", [(0.0, 0.0, math.nan)])
    assert nan.hits(x, y, 0.0).tolist() == old_disc_hits(nan, x, y, 0.0).tolist()
    one = layer.hits(2.0, 0.0, 0.4)  # type: ignore[arg-type]
    assert one.tolist() == old_disc_hits(layer, 2.0, 0.0, 0.4).tolist()


@pytest.mark.parametrize("seed", range(6))
def test_resample_matches_the_loop(seed: int) -> None:
    rng = np.random.default_rng(seed)
    for _ in range(60):
        n = int(rng.integers(1, 8))
        pts = rng.normal(0.0, 20.0, (n, 2))
        if n > 2:
            pts[1] = pts[0]  # a zero-length segment
        for step in (1.0, 0.7, 3.0):
            got, want = kit._resample(pts, step), old_resample(pts, step)
            assert got.dtype == want.dtype and got.shape == want.shape
            assert got.tobytes() == want.tobytes()
    ints = np.array([[0, 0], [3, 4]], dtype=np.int64)
    got_ints = kit._resample(ints, 1.0)  # type: ignore[arg-type]
    assert got_ints.tobytes() == old_resample(ints, 1.0).tobytes()
    f32 = np.array([[0.1, 0.2], [3.3, 4.7]], dtype=np.float32)
    got_f32 = kit._resample(f32, 1.0)  # type: ignore[arg-type]
    assert got_f32.tobytes() == old_resample(f32, 1.0).tobytes()
    with pytest.raises(ValueError):
        kit._resample(np.array([[0.0, 0.0], [np.nan, 1.0]]), 1.0)


# --- road signs: crossings and wall plates ---------------------------------------------


def test_wall_index_nearest_matches_every_wall() -> None:
    rng = np.random.default_rng(3)
    blds = []
    for k in range(80):
        cx, cy = (float(v) for v in rng.integers(-40, 40, 2) * 4.0)
        w, h = (float(v) for v in rng.choice([2.0, 4.0, 16.0, 40.0], 2))
        ring = np.array([[cx, cy], [cx + w, cy], [cx + w, cy + h], [cx, cy + h]], dtype=np.float64)
        blds.append(SimpleNamespace(id=f"b{k:02d}", outer=ring))
    walls = grs._WallIndex(blds)  # type: ignore[arg-type]
    for _ in range(600):
        x, y = (float(v) for v in rng.integers(-170, 170, 2) * 1.0)
        for reach in (0.0, 1.0, 4.0, 16.0, 300.0):
            assert same(walls.nearest(x, y, reach), old_wall_nearest(walls, x, y, reach))
    # On a wall line, exactly at the reach, between cells, and odd inputs.
    for x, y, reach in ((0.0, 0.0, 4.0), (16.0, 16.0, 0.0), (-4.0, 2.0, 4.0), (1e9, 0.0, 4.0)):
        assert same(walls.nearest(x, y, reach), old_wall_nearest(walls, x, y, reach))
    for x, y, reach in ((math.nan, 0.0, 4.0), (0.0, 0.0, math.inf), (0.0, 0.0, math.nan)):
        assert same(walls.nearest(x, y, reach), old_wall_nearest(walls, x, y, reach))
    empty = grs._WallIndex([])
    assert empty.nearest(0.0, 0.0, 4.0) is None


RULES = """
roadsign traffic side=left
roadsign place setback=0.45 back=2.0 bottom=2.1 band=0.55 clear=0.25 edge=40 tries=0,2,4,7
roadsign control fallback=give_way major=primary,secondary minor=residential all_way=mapped
roadsign kinds control=no oneway=no dead_end=no rail=no crossing=yes warn=no
roadsign caps total=1000 per_tile=400 names=100 text=5
roadsign crossing classes=primary,secondary values=marked,zebra
roadsign face crossing shape=rect size=0.6x0.6 symbol=triangle
roadsign face give_way shape=triangle_down size=0.9x0.8 border=200,30,30
"""


def _road(eid: str, a: str, b: str, pts: Any, highway: str, oneway: bool) -> RoadEdge:
    return RoadEdge(
        id=eid,
        start=a,
        end=b,
        points=tuple(pts),
        highway=highway,
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=0 if oneway else 1,
        width_m=8.0,
        width_source="default",
        oneway=oneway,
        speed_kmh=50.0,
        name=None,
        source_id=eid.split("#")[0],
    )


@pytest.mark.parametrize("seed", range(4))
def test_crossing_signs_match_the_old_loop(seed: int, monkeypatch: Any) -> None:
    rng = np.random.default_rng(seed)
    nodes, edges = [], []
    for k in range(30):
        x0, y0 = (float(v) for v in rng.integers(-40, 40, 2) * 10.0)
        pts = [(x0, y0)]
        for _ in range(int(rng.integers(1, 4))):
            dx, dy = (float(v) for v in rng.integers(-6, 7, 2) * 10.0)
            pts.append((pts[-1][0] + dx, pts[-1][1] + dy))
        nodes += [RoadNode(f"n{k}a", *pts[0]), RoadNode(f"n{k}b", *pts[-1])]
        hw = ("primary", "secondary", "residential")[k % 3]
        edges.append(_road(f"osm:way/{k}#0", f"n{k}a", f"n{k}b", pts, hw, k % 4 == 1))
    graph = RoadGraph(tuple(nodes), tuple(edges))
    pts_in = []
    for k in range(120):
        e = edges[int(rng.integers(0, len(edges)))]
        i = int(rng.integers(0, len(e.points)))
        x, y = e.points[i]
        off = float(rng.choice([0.0, 0.5, 1.4999, 1.5, 2.0, 3.0]))
        tag = ("marked", "zebra", "unmarked")[k % 3]
        pts_in.append(grs.PointIn(f"osm:node/{k}", x + off, y - off * 0.5, {"crossing": tag}))
    rules = parse_roadsign_rules((RULES, "base"))

    def run() -> Any:
        ks = KitSpace.build(graph=graph, buildings=(), water=None, extent=(-3000.0, 3000.0))
        inputs = grs.SignInputs(graph, grs.SignSpace(ks, 0.55, 0.25), crossings=pts_in)
        return grs.plan_road_signs(inputs, rules, (-3000.0, 3000.0))

    got = run()
    monkeypatch.setattr(grs._Planner, "crossing", old_crossing)
    want = run()
    assert got.posts and got == want


# --- crossings: lines against roads ----------------------------------------------------


def _wiggle(rng: np.random.Generator, n: int, x0: float, y0: float) -> tuple[Any, ...]:
    steps = rng.integers(-3, 4, (n, 2)) * 5.0
    pts = np.array([x0, y0]) + np.cumsum(steps, axis=0)
    return tuple((float(x), float(y)) for x, y in pts)


@pytest.mark.parametrize("seed", range(6))
def test_find_crossings_match_the_old(seed: int) -> None:
    rng = np.random.default_rng(seed)
    nodes, edges = [], []
    for k in range(60):
        pts = _wiggle(
            rng, int(rng.integers(2, 90)), *(float(v) for v in rng.integers(-80, 80, 2) * 5.0)
        )
        if k % 11 == 5:
            pts = (pts[0], pts[0], *pts[1:])  # a zero-length segment
        nodes += [RoadNode(f"n{k}a", *pts[0]), RoadNode(f"n{k}b", *pts[-1])]
        edges.append(_road(f"e{k:02d}", f"n{k}a", f"n{k}b", pts, "residential", False))
    graph = RoadGraph(tuple(nodes), tuple(edges))
    lines = []
    for k in range(25):
        n = int(rng.choice([2, 10, 63, 64, 400]))
        pts = _wiggle(rng, n, *(float(v) for v in rng.integers(-80, 80, 2) * 5.0))
        if k == 7:
            pts = (*pts[:5], (math.nan, 0.0), *pts[5:])
        lines.append(UnderLine(f"w{k:02d}", "water", pts))
    for kw in ({}, {"edge_pairs": False}, {"edges": ["e03", "e10", "e40"]}):
        got = crossings.find_crossings(graph, lines, **kw)
        want = old_find_crossings(graph, lines, **kw)
        assert same([tuple(vars(c).values()) for c in got], [tuple(vars(c).values()) for c in want])
    assert any(not c.b_is_edge for c in crossings.find_crossings(graph, lines))


@pytest.mark.parametrize("seed", range(6))
def test_polyline_crossings_match_the_loop(seed: int) -> None:
    rng = np.random.default_rng(seed)
    for _ in range(80):
        p = _wiggle(rng, int(rng.integers(2, 12)), 0.0, 0.0)
        q = _wiggle(
            rng,
            int(rng.choice([2, 5, 63, 64, 200])),
            *(float(v) for v in rng.integers(-6, 6, 2) * 5.0),
        )
        want = crossings._polyline_crossings_py(p, q)
        assert same(crossings.polyline_crossings(p, q), want)
        pi, qi = crossings._line_info(p), crossings._line_info(q)
        assert same(crossings._crossings_of(p, q, pi, qi), want)
    # Lines that only touch at a box corner, and non-finite points.
    p = ((0.0, 0.0), (10.0, 10.0))
    q = ((10.0, 10.0), (20.0, 0.0), *((20.0 + k, 0.0) for k in range(1, 70)))
    assert same(
        crossings._crossings_of(p, q, crossings._line_info(p), crossings._line_info(q)),
        crossings._polyline_crossings_py(p, q),
    )
    bad = ((math.inf, 0.0), *((float(k), 1.0) for k in range(70)))
    assert crossings._line_info(bad) is None
    assert same(crossings.polyline_crossings(p, bad), crossings._polyline_crossings_py(p, bad))


def old_line_rows(lines: Any) -> Any:
    rows = []
    for n, (pts, half) in enumerate(lines):
        p = np.asarray(pts, dtype=np.float64).reshape(-1, np.asarray(pts).shape[-1])[:, :2]
        if len(p) < 2:
            continue
        k = len(p) - 1
        rows.append(np.column_stack([p[:-1], p[1:], np.full(k, float(half)), np.full(k, float(n))]))
    return np.concatenate(rows) if rows else np.zeros((0, 6), dtype=np.float64)


@pytest.mark.parametrize("seed", range(4))
def test_line_layer_rows_match_line_by_line(seed: int) -> None:
    from saearth.generate.kit_space import LineLayer

    rng = np.random.default_rng(seed)
    lines: list[Any] = []
    for k in range(int(rng.integers(0, 40))):
        n = int(rng.integers(1, 6))  # an empty line raises, as it did
        cols = 3 if k % 7 == 2 else 2
        pts = rng.normal(0.0, 50.0, (n, cols))
        lines.append(
            (pts if k % 3 else [tuple(r) for r in pts], float(rng.choice([0.0, 1.5, 3.25])))
        )
    got = LineLayer("t", lines).segments
    want = LineLayer("t", []).index.__class__(old_line_rows(lines), reach=30.0).data
    assert got.shape == want.shape and got.tobytes() == want.tobytes()


# --- kit: fence runs and back-lot fences asked in one go -------------------------------


def old_runs(line: Any, kind: str, look: str, style: Any, space: Any) -> list[Any]:
    tags = dict(line.tags)
    try:
        height = float(tags.get("height", "").removesuffix("m").strip())
    except ValueError:
        height = 0.0
    key = {"panel": "fence_height", "hedge": "hedge_height"}.get(kind, "wall_height")
    default = style.num("fences", key, 1.2)
    if not (0.3 <= height <= 4.0):
        height = default
    if kind == "panel":
        thick = 0.0
    elif kind == "hedge":
        thick = style.num("fences", "hedge_thick", 0.9)
    else:
        thick = style.num("fences", "wall_thick", 0.3)
    pts = old_resample(np.asarray(line.points, dtype=np.float64), 1.0)
    free = kit._free_samples(space, pts, max(thick, 0.1))
    out = []
    n = 0
    start = None
    for i in range(len(pts) + 1):
        ok = i < len(pts) and bool(free[i])
        if ok and start is None:
            start = i
        elif not ok and start is not None:
            run = pts[start:i]
            if len(run) >= 3:
                keep = run[::2] if len(run) % 2 == 1 else np.vstack([run[::2], run[-1:]])
                out.append(
                    kit.FenceRun(
                        f"kit/fences/{line.id}/r{n}", line.id, kind, look, keep, height, thick
                    )
                )
                n += 1
            start = None
    return out


def old_lot_fences(buildings: Any, fronts: Any, style: Any, space: Any, mapped: Any) -> list[Any]:
    classes = style.words("lots", "classes")
    share = style.num("lots", "share", 0.0)
    if share <= 0 or not classes:
        return []
    rear = style.num("lots", "rear", 8.0)
    side = style.num("lots", "side", 2.5)
    clear = style.num("lots", "clear", 1.5)
    height = style.num("lots", "height", style.num("fences", "fence_height", 1.2))
    look = style.text("lots", "look", "wood")
    planned = DiscLayer("lots")
    for r in mapped:
        for q in old_resample(np.asarray(r.points, dtype=np.float64), 1.0):
            planned.add(float(q[0]), float(q[1]), 0.0)
    out = []
    for b in buildings:
        if rule_class(b) not in classes or kit._h("lots", b.id) >= share:
            continue
        f = fronts.get(b.id)
        if f is None:
            continue
        fd = np.asarray(f.direction, dtype=np.float64)
        td = np.array([-fd[1], fd[0]])
        ring = np.asarray(b.outer, dtype=np.float64)
        c = np.asarray(b.centroid, dtype=np.float64)
        a = (ring - c) @ fd
        t = (ring - c) @ td
        back, front = float(a.min()) - rear, float(a.max())
        left, right = float(t.min()) - side, float(t.max()) + side
        corners = {
            "fl": c + fd * front + td * left,
            "fr": c + fd * front + td * right,
            "bl": c + fd * back + td * left,
            "br": c + fd * back + td * right,
        }
        lines = [
            np.array([corners["bl"], corners["br"]]),
            np.array([corners["fl"], corners["bl"]]),
            np.array([corners["fr"], corners["br"]]),
        ]
        n = 0
        for line in lines:
            pts = old_resample(line, 1.0)
            free = kit._free_samples(space, pts, 0.1)
            free &= ~space.buildings.blocked(pts[:, 0], pts[:, 1], 0.5)
            free &= ~old_disc_hits(planned, pts[:, 0], pts[:, 1], clear)
            for run in kit._cut(pts, free):
                out.append(
                    kit.FenceRun(f"kit/lots/{b.id}/{n}", b.id, "panel", look, run, height, 0.0)
                )
                n += 1
                for q in old_resample(run, 1.0):
                    planned.add(float(q[0]), float(q[1]), 0.0)
    return out


class _Style:
    def __init__(self, **nums: float) -> None:
        self.nums = nums

    def num(self, _section: str, key: str, default: float) -> float:
        return self.nums.get(key, default)

    def words(self, _section: str, _key: str) -> frozenset[str]:
        return frozenset({"house"})

    def text(self, _section: str, _key: str, default: str = "") -> str:
        return default


def _town(seed: int) -> tuple[Any, list[Any], KitSpace]:
    rng = np.random.default_rng(seed)
    nodes, edges = [], []
    for k in range(12):
        pts = _wiggle(
            rng, int(rng.integers(2, 12)), *(float(v) for v in rng.integers(-30, 30, 2) * 5.0)
        )
        nodes += [RoadNode(f"n{k}a", *pts[0]), RoadNode(f"n{k}b", *pts[-1])]
        edges.append(_road(f"e{k:02d}", f"n{k}a", f"n{k}b", pts, "residential", False))
    graph = RoadGraph(tuple(nodes), tuple(edges))
    blds = []
    for k in range(70):
        cx, cy = (float(v) for v in rng.integers(-40, 40, 2) * 4.0)
        w, h = (float(v) for v in rng.choice([6.0, 8.0, 12.0], 2))
        ring = np.array([[cx, cy], [cx + w, cy], [cx + w, cy + h], [cx, cy + h]], dtype=np.float64)
        blds.append(
            SimpleNamespace(
                id=f"b{k:02d}",
                outer=ring,
                rings=(ring,),
                centroid=(cx + w / 2, cy + h / 2),
                type_class="house",
                inferred_class=None,
                area_m2=w * h,
            )
        )
    walks = [(np.array(_wiggle(rng, 6, 0.0, 0.0)), 1.0)]
    space = KitSpace.build(
        graph=graph,
        buildings=blds,  # type: ignore[arg-type]
        water=None,
        extent=(-3000.0, 3000.0),
        walk_lines=walks,
    )
    return rng, blds, space


@pytest.mark.parametrize("seed", range(4))
def test_lot_fences_match_the_old(seed: int) -> None:
    rng, blds, space = _town(seed)
    fronts = {}
    for b in blds:
        ang = float(rng.choice([0.0, 90.0, 33.0, 180.0]))
        fronts[b.id] = SimpleNamespace(
            direction=(math.cos(math.radians(ang)), math.sin(math.radians(ang)))
        )
    mapped = [
        kit.FenceRun("m", "m", "panel", "wood", np.array(_wiggle(rng, 8, 0.0, 0.0)), 1.2, 0.0)
    ]
    style = _Style(share=0.7)
    got = kit._lot_fences(blds, fronts, style, space, mapped)  # type: ignore[arg-type]
    want = old_lot_fences(blds, fronts, style, space, mapped)
    assert got and len(got) == len(want)
    for a, b in zip(got, want, strict=True):
        assert (a.id, a.feature, a.kind, a.look, a.height_m, a.thick_m) == (
            b.id,
            b.feature,
            b.kind,
            b.look,
            b.height_m,
            b.thick_m,
        )
        assert a.points.tobytes() == b.points.tobytes()


@pytest.mark.parametrize("seed", range(4))
def test_fence_runs_asked_at_once_match_line_by_line(seed: int) -> None:
    rng, _blds, space = _town(seed)
    lines = []
    for k in range(40):
        pts = np.array(
            _wiggle(
                rng, int(rng.integers(2, 9)), *(float(v) for v in rng.integers(-30, 30, 2) * 5.0)
            )
        )
        tags = (("height", str(rng.choice(["2", "0.1", "x", "3m"]))),) if k % 3 else ()
        lines.append(kit.KitLine(f"w{k}", ("fence", "wall", "hedge")[k % 3], pts, tags))
    style = _Style()
    kinds = [("panel", "wood"), ("wall", "wall"), ("hedge", "hedge")]
    shapes = [kit._run_shape(ln, kinds[k % 3][0], style) for k, ln in enumerate(lines)]  # type: ignore[arg-type]
    frees: dict[int, Any] = {}
    for t in sorted({max(s[1], 0.1) for s in shapes}):
        idx = [k for k, s in enumerate(shapes) if max(s[1], 0.1) == t]
        frees.update(
            zip(idx, kit._free_samples_many(space, [shapes[k][2] for k in idx], t), strict=True)
        )
    n_runs = 0
    for k, ln in enumerate(lines):
        kind, look = kinds[k % 3]
        got = kit._run_pieces(ln, kind, look, *shapes[k], frees[k])
        want = old_runs(ln, kind, look, style, space)
        n_runs += len(got)
        assert len(got) == len(want)
        for a, b in zip(got, want, strict=True):
            assert (a.id, a.height_m, a.thick_m) == (b.id, b.height_m, b.thick_m)
            assert a.points.tobytes() == b.points.tobytes()
    assert n_runs


# --- forecourts: the footprints kept across fuel sites ---------------------------------


def test_fuel_spots_with_kept_footprints_match_fresh_ones(monkeypatch: Any) -> None:
    from saearth.generate import forecourts as fc
    from saearth.model.buildings import Building

    def box(bid: str, x0: float, y0: float, w: float, d: float) -> Building:
        ring = np.array([[x0, y0], [x0 + w, y0], [x0 + w, y0 + d], [x0, y0 + d]], dtype=np.float64)
        return Building(
            bid, "building", ring, (), "retail", "retail", w * d, (x0 + w / 2, y0 + d / 2)
        )

    def on(x: Any, y: Any) -> Any:
        return np.asarray(y, dtype=np.float64) < 0.0

    rules = [fc.ForecourtRule("fuel_station", depth_m=14.0, width_m=16.0, drive_m=7.0)]
    rng = np.random.default_rng(5)
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    blds = [own] + [
        box(f"n{k}", float(rng.integers(-30, 30)), float(rng.integers(2, 30)), 3.0, 3.0)
        for k in range(12)
    ]
    site = fc.ForecourtSite("p1", "fuel_station", 0.0, 20.0, 180.0, building="own")
    courts, _ = fc.plan_forecourts([site], rules, [own], on)
    canopy = box("canopy", -6.0, 8.0, 12.0, 7.0)

    def answers(seq: Any) -> list[Any]:
        out: list[Any] = []
        for f in courts:
            for size in ((12.0, 7.0), (8.0, 5.0)):
                got = fc.canopy_spot(f, size, 2, on, seq, skip="own", keep=None)
                out.append(None if got is None else (got[0].tolist(), got[1].tolist(), got[2]))
            out.append(fc.pump_spots(f, 2, on, seq, skip="own"))
        out.append(fc.pumps_under_canopy(canopy, 2, on, seq))
        return out

    seqs: list[Any] = []
    for k in range(len(blds) + 1):
        seqs.append(blds[:k])
    same_list = list(blds)
    seqs += [same_list, same_list]
    kept = [answers(s) for s in seqs]
    same_list[3] = box("swapped", 1.0, 10.0, 6.0, 6.0)  # one member swapped in place
    kept.append(answers(same_list))
    monkeypatch.setattr(fc, "_footprints_of", fc._Footprints)
    fresh = [answers(s) for s in seqs[:-2]] + [answers(list(blds))] * 2
    fresh.append(answers(same_list))
    assert kept == fresh
    assert any(a is not None and a != [] for row in kept for a in row)
