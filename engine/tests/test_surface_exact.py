"""The speed work on the road surface and buildings stages (dense maps) gives exactly what
the code it replaced gave: each changed function against a copy of the old one (or
against itself the long way), on generated cases with the edges a shortcut can get
wrong (stations on profile samples and at the ends, points on box borders, exactly at a
radius, repeated and zero-length edges)."""

from __future__ import annotations

import dataclasses
import itertools
import math
import pickle
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from saearth.build.glue import bizfronts
from saearth.generate import _roadmesh as rm
from saearth.generate import bridges as gb
from saearth.generate import building_clean as bc
from saearth.generate import buildings as gbuildings
from saearth.generate._roadgrade import EdgeProfile
from saearth.generate.roads import (
    build_road_meshes,
    grade_terrain,
    settle_ground_under_roads,
    settled_surface_pieces,
)
from saearth.model import buildings as mb
from saearth.model.buildings import Building

# --- the old versions, as they were ----------------------------------------------------


def old_point_at(prof: Any, s: float) -> tuple[Any, Any]:
    s = min(max(s, 0.0), prof.length)
    x = float(np.interp(s, prof.s, prof.xy[:, 0]))
    y = float(np.interp(s, prof.s, prof.xy[:, 1]))
    i = int(np.clip(np.searchsorted(prof.s, s, side="right") - 1, 0, prof.s.size - 2))
    d = prof.xy[i + 1] - prof.xy[i]
    n = float(np.hypot(*d))
    return np.array([x, y]), d / n if n > 0 else np.array([1.0, 0.0])


def old_mitres(
    prof: Any, stations: Any, pts: Any, h: float, lift: float
) -> tuple[list[Any], list[Any]]:
    lefts, rights = [], []
    for s, p in zip(stations, pts, strict=True):
        t_prev = old_point_at(prof, max(float(s) - 1e-6, 0.0))[1]
        t_next = old_point_at(prof, min(float(s) + 1e-6, prof.length))[1]
        n_prev = np.array([-t_prev[1], t_prev[0]])
        n_next = np.array([-t_next[1], t_next[0]])
        m = n_prev + n_next
        mn = float(np.hypot(*m))
        m = n_next if mn < 1e-9 else m / mn
        k = h / max(float(np.dot(m, n_next)), 0.5)
        zz = float(prof.z_at(float(s))) + lift
        lp = p + m * k
        rp = p - m * k
        lefts.append((float(lp[0]), float(lp[1]), zz))
        rights.append((float(rp[0]), float(rp[1]), zz))
    return lefts, rights


def old_split_shared(a: Any, b: Any) -> Any:
    n = a.shape[0]
    out = np.zeros(n, dtype=bool)
    if n == 0:
        return out
    d = b - a
    length = np.linalg.norm(d, axis=1)
    ok = length > 1e-6
    bin_m = 8.0
    lo = np.minimum(a[:, :2], b[:, :2])
    hi = np.maximum(a[:, :2], b[:, :2])
    c0 = np.floor(lo / bin_m).astype(np.int64)
    c1 = np.floor(hi / bin_m).astype(np.int64)
    bins: dict[tuple[int, int], list[int]] = {}
    for i in np.flatnonzero(ok):
        for cx in range(int(c0[i, 0]), int(c1[i, 0]) + 1):
            for cy in range(int(c0[i, 1]), int(c1[i, 1]) + 1):
                bins.setdefault((cx, cy), []).append(int(i))
    unit = np.zeros_like(d)
    unit[ok] = d[ok] / length[ok, None]
    covered: dict[int, float] = {}
    for i in np.flatnonzero(ok):
        mid = (a[i] + b[i]) / 2
        key = (int(np.floor(mid[0] / bin_m)), int(np.floor(mid[1] / bin_m)))
        for j in bins.get(key, ()):
            if j == i or float(np.dot(unit[i], unit[j])) > -0.9999:
                continue
            ok_ends = True
            for p in (a[i], b[i]):
                t = float(np.dot(p - a[j], unit[j]))
                off = np.linalg.norm(p - (a[j] + unit[j] * t))
                if off > rm.SPLIT_TOL_M or t < -rm.SPLIT_TOL_M or t > length[j] + rm.SPLIT_TOL_M:
                    ok_ends = False
                    break
            if ok_ends:
                out[i] = True
                covered[j] = covered.get(j, 0.0) + float(length[i])
                break
    for j, run in covered.items():
        if run >= float(length[j]) - rm.SPLIT_TOL_M:
            out[j] = True
    return out


def old_place_buildings(places: Any, roofed: Any) -> dict[str, str]:
    from saearth.model.buildings import point_in_ring

    building_of: dict[str, str] = {}
    if not len(roofed):
        return building_of
    cents = np.array([b.centroid for b in roofed])
    y_lo = np.array([float(b.outer[:, 1].min()) for b in roofed])
    y_hi = np.array([float(b.outer[:, 1].max()) for b in roofed])
    for p in places:
        r = p.record
        near = np.nonzero(np.hypot(cents[:, 0] - p.x, cents[:, 1] - p.y) < 150.0)[0]
        hit = None
        for i in near:
            if not y_lo[i] <= p.y < y_hi[i]:
                continue
            if point_in_ring(p.x, p.y, roofed[i].outer):
                hit = roofed[i].id
                break
        if hit is None:
            best = None
            for i in near:
                ring = roofed[i].outer
                q = np.roll(ring, -1, axis=0)
                ab = q - ring
                t = np.clip(
                    ((p.x - ring[:, 0]) * ab[:, 0] + (p.y - ring[:, 1]) * ab[:, 1])
                    / np.maximum((ab * ab).sum(axis=1), 1e-9),
                    0,
                    1,
                )
                dd = np.hypot(ring[:, 0] + ab[:, 0] * t - p.x, ring[:, 1] + ab[:, 1] * t - p.y)
                dm = float(dd.min())
                if dm <= 3.0 and (best is None or dm < best[0]):
                    best = (dm, roofed[i].id)
            if best is not None:
                hit = best[1]
        if hit is not None:
            building_of[r.id] = hit
    return building_of


def old_signed_area(ring: Any) -> float:
    if len(ring) < 3:
        return 0.0
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def old_ring_centroid(ring: Any) -> tuple[float, float]:
    x, y = ring[:, 0], ring[:, 1]
    xn, yn = np.roll(x, -1), np.roll(y, -1)
    cross = x * yn - xn * y
    a = cross.sum() / 2.0
    if abs(a) < 1e-12:
        return float(x.mean()), float(y.mean())
    return float(((x + xn) * cross).sum() / (6 * a)), float(((y + yn) * cross).sum() / (6 * a))


# --- cases ------------------------------------------------------------------------------


def _profile(rng: np.random.Generator) -> EdgeProfile:
    n = int(rng.integers(2, 40))
    xy = np.cumsum(np.vstack([rng.uniform(-500, 500, (1, 2)), rng.normal(0, 1.5, (n - 1, 2))]), 0)
    repeat = np.flatnonzero(rng.random(n - 1) < 0.15) + 1
    xy[repeat] = xy[repeat - 1]  # repeated samples: zero-length steps (the [1, 0] tangent)
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    if rng.random() < 0.3:
        xy = np.round(xy * 4) / 4
        s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    z = rng.uniform(100, 110, n)
    return EdgeProfile("e", xy, s, z, "graded")


def _rings(rng: np.random.Generator, n: int, spread: float = 300.0) -> list[np.ndarray]:
    out = []
    for _ in range(n):
        k = int(rng.integers(3, 10))
        ang = np.sort(rng.uniform(0, 2 * np.pi, k))
        r = rng.uniform(2.0, 30.0, k)
        c = rng.uniform(-spread, spread, 2)
        ring = np.column_stack([c[0] + r * np.cos(ang), c[1] + r * np.sin(ang)])
        if rng.random() < 0.3:
            ring = np.round(ring / 2.5) * 2.5
        out.append(ring)
    return out


def _buildings(rng: np.random.Generator, n: int, spread: float = 300.0) -> list[Building]:
    out = []
    for i, ring in enumerate(_rings(rng, n, spread)):
        ring = mb.oriented(ring, ccw=True)
        out.append(
            Building(
                id=f"b{i:04d}",
                kind="building",
                outer=ring,
                holes=(),
                type_class="residential",
                building_tag="yes",
                area_m2=abs(mb.signed_area(ring)),
                centroid=mb.ring_centroid(ring),
            )
        )
    return out


# --- tests ------------------------------------------------------------------------------


def test_ribbon_mitres_match_the_station_loop() -> None:
    rng = np.random.default_rng(7)
    for _ in range(300):
        prof = _profile(rng)
        # Stations on profile samples, between them, at 0 and at the length.
        cand = np.concatenate([prof.s, rng.uniform(0, prof.length, 5), [0.0, prof.length]])
        stations = np.sort(cand)
        pts = np.column_stack(
            [np.interp(stations, prof.s, prof.xy[:, 0]), np.interp(stations, prof.s, prof.xy[:, 1])]
        )
        h, lift = float(rng.uniform(2, 8)), float(rng.uniform(0, 0.3))
        old = old_mitres(prof, stations, pts, h, lift)
        new = rm._mitres(prof, stations, pts, h, lift)
        assert pickle.dumps(old) == pickle.dumps(new)


def _split_case(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    # Triangle fans cut at different points along shared edges, both ways round.
    a_list, b_list = [], []
    for _ in range(60):
        p = np.round(rng.uniform(-60, 60, 3) * 8) / 8
        q = p + np.round(rng.normal(0, 6, 3) * 8) / 8
        q[2] = p[2]
        a_list.append(p)
        b_list.append(q)
        cuts = np.sort(rng.uniform(0, 1, int(rng.integers(0, 3))))
        pts = [q] + [q + (p - q) * t for t in cuts] + [p]
        for u, v in itertools.pairwise(pts):
            jitter = rng.normal(0, 1e-3, 3) if rng.random() < 0.3 else 0.0
            a_list.append(u + jitter)
            b_list.append(v + jitter)
    a_list.append(np.zeros(3))
    b_list.append(np.zeros(3))  # a zero-length edge
    return np.array(a_list), np.array(b_list)


def test_split_shared_matches_the_pair_loop() -> None:
    rng = np.random.default_rng(11)
    for _ in range(40):
        a, b = _split_case(rng)
        assert np.array_equal(rm._split_shared(a, b), old_split_shared(a, b))
    empty = np.zeros((0, 3))
    assert rm._split_shared(empty, empty).shape == (0,)


def test_split_shared_in_chunks_matches_the_pair_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rm, "_SPLIT_CHUNK", 7)
    rng = np.random.default_rng(12)
    a, b = _split_case(rng)
    assert np.array_equal(rm._split_shared(a, b), old_split_shared(a, b))


def test_map_edge_of_all_segments_matches_one_by_one() -> None:
    rng = np.random.default_rng(3)
    half = 400.0
    band = half - gb.MAP_EDGE_BAND_M
    vals = np.array([-half, -band, -band + 1e-9, 0.0, band - 1e-9, band, half, np.nan])
    segs = np.zeros((500, 2, 3))
    segs[:, :, :2] = rng.choice(vals, (500, 2, 2))
    one = np.array([gb._on_map_edge(s, half) for s in segs])
    assert np.array_equal(gb._on_map_edge_all(segs, half), one)


def test_ring_successor_matches_roll() -> None:
    rng = np.random.default_rng(5)
    for ring in _rings(rng, 200):
        assert np.array_equal(mb._next(ring), np.roll(ring, -1, axis=0))
        x = ring[:, 0]
        assert np.array_equal(mb._next(x), np.roll(x, -1))
        assert mb.signed_area(ring) == old_signed_area(ring)
        assert mb.ring_centroid(ring) == old_ring_centroid(ring)
    assert mb._next(np.zeros(0)).shape == (0,)


def test_place_buildings_matches_the_scan_of_every_building() -> None:
    rng = np.random.default_rng(9)
    roofed = _buildings(rng, 400)
    places = []
    for k in range(600):
        if k % 3 == 0:  # on a corner, or 3 m out from an edge's end
            ring = roofed[int(rng.integers(len(roofed)))].outer
            x, y = ring[int(rng.integers(len(ring)))]
            x += rng.choice([0.0, 3.0, -3.0, 2.999999])
        elif k % 3 == 1:  # exactly 150 m from a centroid
            cx, cy = roofed[int(rng.integers(len(roofed)))].centroid
            x, y = cx + 150.0, cy
        else:
            x, y = rng.uniform(-350, 350, 2)
        rec = SimpleNamespace(id=f"p{k}")
        places.append(SimpleNamespace(x=float(x), y=float(y), record=rec))
    places.append(SimpleNamespace(x=math.nan, y=0.0, record=SimpleNamespace(id="nan")))
    new = bizfronts.place_buildings(places, roofed)  # type: ignore[no-untyped-call]
    assert new == old_place_buildings(places, roofed)
    assert bizfronts.place_buildings(places, []) == {}  # type: ignore[no-untyped-call]


def test_drawn_rings_shared_by_overlap_calls() -> None:
    rng = np.random.default_rng(13)
    roofed = _buildings(rng, 150)
    roofed = [
        dataclasses.replace(b, roof="gabled") if i % 4 == 0 else b for i, b in enumerate(roofed)
    ]
    from test_bridges import edge, graph

    nodes = {f"n{k}": tuple(rng.uniform(-320, 320, 2)) for k in range(12)}
    keys = sorted(nodes)
    g = graph(
        nodes,
        [
            edge(f"e{k}", keys[k], keys[k + 1], [nodes[keys[k]], nodes[keys[k + 1]]])
            for k in range(len(keys) - 1)
        ],
    )
    plain = gbuildings.find_overlaps(roofed, g)
    shared = gbuildings.find_overlaps(roofed, g, drawn=gbuildings.drawn_rings(roofed))
    assert pickle.dumps(plain) == pickle.dumps(shared)


def test_boxes_meet_on_boxes_matches_the_rings() -> None:
    rng = np.random.default_rng(17)
    bs = _buildings(rng, 80, spread=40.0)
    for a in bs:
        for b in bs:
            for pad in (0.0, bc.ATTACH_GAP_M):
                assert bc._boxes_meet_b(bc._box(a), bc._box(b), pad) == bc._boxes_meet(a, b, pad)
        buckets = bc._buckets(bs, bc.ATTACH_GAP_M)
        assert bc._near_b(bc._box(a), buckets, bc.ATTACH_GAP_M) == bc._near(
            a, buckets, bc.ATTACH_GAP_M
        )


# --- the road surface and the structures, whole ------------------------------------------


def _surface_case() -> tuple[Any, Any]:
    from saearth.generate.gradesep import plan_grade_separations
    from test_bridges import flat, overpass

    h, origin = flat()
    g, plan = plan_grade_separations(overpass())
    res = grade_terrain(h, 12.5, origin, g, separations=plan.separations)
    return g, res


def test_shared_pieces_give_the_same_ground_and_meshes() -> None:
    g, res = _surface_case()
    ext, tile = (-400.0, 400.0), 200.0
    plain_ground = settle_ground_under_roads(g, res)
    plain = build_road_meshes(g, plain_ground, drape=True, extent=ext, tile_m=tile)
    shared = settled_surface_pieces(g, res)
    ground = settle_ground_under_roads(g, res, shared=shared)
    meshes = build_road_meshes(g, ground, drape=True, extent=ext, tile_m=tile, shared=shared)
    assert shared.taken
    assert pickle.dumps(ground) == pickle.dumps(plain_ground)
    assert pickle.dumps(meshes) == pickle.dumps(plain)
    # Taken once: a second call makes its own pieces (the same again).
    again = build_road_meshes(g, ground, drape=True, extent=ext, tile_m=tile, shared=shared)
    assert pickle.dumps(again) == pickle.dumps(plain)


def test_structures_rebuilt_with_openings_match_a_full_call() -> None:
    g, res = _surface_case()
    ext, tile = (-400.0, 400.0), 200.0
    res = settle_ground_under_roads(g, res)
    meshes = build_road_meshes(g, res, drape=True, extent=ext, tile_m=tile)
    kw: dict[str, Any] = dict(extent=ext, tile_m=tile)
    reuse = gb.StructureReuse()
    first = gb.build_structures(g, res, meshes, reuse=reuse, **kw)
    assert pickle.dumps(first) == pickle.dumps(gb.build_structures(g, res, meshes, **kw))
    segs = meshes.road_outline
    mid = (segs[:, 0, :2] + segs[:, 1, :2]) / 2
    rings = [
        np.array([[x - 6, y - 6], [x + 6, y - 6], [x + 6, y + 6], [x - 6, y + 6]])
        for x, y in mid[:: max(1, len(mid) // 5)]
    ]
    for openings in ([], rings[:1], rings, rings[::-1]):
        full = gb.build_structures(g, res, meshes, openings=openings, **kw)
        again = gb.build_structures(g, res, meshes, openings=openings, reuse=reuse, **kw)
        assert pickle.dumps(again) == pickle.dumps(full)
    # The ground changed in place between the calls (pads and forecourts are graded into
    # it in the buildings stage): the later call stands on the changed ground.
    before = gb.build_structures(g, res, meshes, openings=rings, **kw)
    heights = res.heights
    heights[: heights.shape[0] // 2] -= 9.0  # the south half falls away from the roads
    heights[heights.shape[0] // 2 :, : heights.shape[1] // 3] += 4.0
    full = gb.build_structures(g, res, meshes, openings=rings, **kw)
    assert pickle.dumps(full) != pickle.dumps(before)
    again = gb.build_structures(g, res, meshes, openings=rings, reuse=reuse, **kw)
    assert pickle.dumps(again) == pickle.dumps(full)
    # Kept across a pickle (a stored cut): the same again.
    restored = pickle.loads(pickle.dumps((g, res, meshes, reuse)))
    full = gb.build_structures(g, res, meshes, openings=rings, **kw)
    again = gb.build_structures(*restored[:3], openings=rings, reuse=restored[3], **kw)
    assert pickle.dumps(again) == pickle.dumps(full)
    # Other arguments: made again in full.
    other = gb.build_structures(
        g, res, meshes, openings=rings, reuse=reuse, extent=ext, tile_m=100.0
    )
    assert pickle.dumps(other) == pickle.dumps(
        gb.build_structures(g, res, meshes, openings=rings, extent=ext, tile_m=100.0)
    )


def old_at_openings(segs: Any, nrm: Any, rings: Any, near_m: float) -> Any:
    n = segs.shape[0]
    out = np.zeros(n, dtype=bool)
    rings = [np.asarray(r, dtype=np.float64)[:, :2] for r in rings if len(r) >= 3]
    if n == 0 or not rings:
        return out
    lo = np.min([r.min(axis=0) for r in rings], axis=0) - (near_m + gb.MOUTH_CLEAR_M + 50.0)
    hi = np.max([r.max(axis=0) for r in rings], axis=0) + (near_m + gb.MOUTH_CLEAR_M + 50.0)
    mid = (segs[:, 0] + segs[:, 1]) / 2
    cand = np.flatnonzero(np.all((mid[:, :2] >= lo) & (mid[:, :2] <= hi), axis=1))
    if cand.size == 0:
        return out
    tang = np.column_stack([-nrm[cand, 1], nrm[cand, 0]])
    half = np.hypot(*(segs[cand, 1, :2] - segs[cand, 0, :2]).T) / 2
    for shift in (-1.0, -0.5, 0.0, 0.5, 1.0):
        along = shift * (half + gb.MOUTH_CLEAR_M)
        for k in (0.5, 1.0):
            q = mid[cand, :2] + tang * along[:, None] + nrm[cand] * (near_m * k + 0.3)
            out[cand] |= mb.points_in_rings(q[:, 0], q[:, 1], rings)
    return out


def test_openings_by_ring_box_match_every_ring() -> None:
    rng = np.random.default_rng(21)
    for trial in range(20):
        m = 400
        a = np.round(rng.uniform(-200, 200, (m, 3)) * 4) / 4
        d = rng.normal(0, 4, (m, 3))
        d[: m // 10] = 0.0  # zero-length segments
        segs = np.stack([a, a + d], axis=1)
        nrm = rng.normal(0, 1, (m, 2))
        nrm /= np.maximum(np.hypot(nrm[:, 0], nrm[:, 1]), 1e-9)[:, None]
        rings = _rings(rng, int(rng.integers(0, 30)), spread=200.0)
        if trial % 4 == 0 and rings:
            rings.append(rings[0].copy())  # two rings over each other: parity cancels
        if trial % 5 == 0 and rings:
            bad = rings[-1].copy()
            bad[0, 0] = math.nan
            rings.append(bad)
        assert np.array_equal(
            gb._at_openings(segs, nrm, rings, 1.8), old_at_openings(segs, nrm, rings, 1.8)
        )


def old_clear_of(edges: Any, dense: Any, c: Any, half_road: float) -> tuple[bool, float]:
    from saearth.generate.business import KERB_M, _seg_dist

    ok = True
    for pts, half in edges:
        if (np.abs(pts - c).min(axis=0) > 150.0).all():
            continue
        dmin = math.inf
        for k in range(len(pts) - 1):
            dmin = min(dmin, float(_seg_dist(dense[:, 0], dense[:, 1], pts[k], pts[k + 1]).min()))
        if dmin < half + KERB_M:
            ok = False
            break
        half_road = max(half_road, half)
    return ok, half_road


def test_road_table_matches_the_loop_over_every_road() -> None:
    from saearth.generate import business

    rng = np.random.default_rng(23)
    edges = []
    for _ in range(300):
        k = int(rng.integers(2, 6))
        start = rng.uniform(-600, 600, 2)
        pts = np.cumsum(np.vstack([start, rng.normal(0, 40, (k - 1, 2))]), axis=0)
        edges.append((pts, float(rng.choice([2.5, 3.0, 4.1, 7.0]))))
    table = business._RoadTable(edges)
    for _ in range(300):
        c = rng.uniform(-500, 500, 2)
        w, d = rng.uniform(5, 20, 2)
        ring = c + np.array([[-w, -d], [w, -d], [w, d], [-w, d]])
        dense = business._densify(ring, 1.0)
        h0 = float(rng.uniform(0, 5))
        assert table.clear_of(dense, c, h0) == old_clear_of(edges, dense, c, h0)
    assert business._RoadTable([]).clear_of(dense, c, 1.5) == (True, 1.5)


def old_tile(pieces: Any, tile_m: float, extent: Any, stats: Any) -> Any:
    lo, hi = extent
    per_side = round((hi - lo) / tile_m)
    builders: dict[int, Any] = {}

    def builder(col: int, row: int) -> Any:
        return builders.setdefault(row * per_side + col, rm._TileBuilder())

    for piece in pieces:
        p = piece.positions
        t = piece.triangles
        xs, ys = p[t, 0], p[t, 1]
        c0 = np.floor((xs.min(axis=1) - lo) / tile_m).astype(np.int64)
        c1 = np.ceil((xs.max(axis=1) - lo) / tile_m).astype(np.int64) - 1
        r0 = np.floor((ys.min(axis=1) - lo) / tile_m).astype(np.int64)
        r1 = np.ceil((ys.max(axis=1) - lo) / tile_m).astype(np.int64) - 1
        c1 = np.maximum(c1, c0)
        r1 = np.maximum(r1, r0)
        simple = (c0 == c1) & (r0 == r1) & (c0 >= 0) & (r0 >= 0) & (c0 < per_side) & (r0 < per_side)
        if simple.any():
            keys = r0[simple] * per_side + c0[simple]
            for key in np.unique(keys):
                col, row = int(key % per_side), int(key // per_side)
                builder(col, row).add_block(piece, t[simple][keys == key])
        for k in np.nonzero(~simple)[0]:
            tri = [(p[i, 0], p[i, 1], p[i, 2], piece.uvs[i, 0], piece.uvs[i, 1]) for i in t[k]]
            verts = [tuple(float(x) for x in v) for v in tri]
            for col in range(max(int(c0[k]), 0), min(int(c1[k]), per_side - 1) + 1):
                x_lo, x_hi = lo + col * tile_m, lo + (col + 1) * tile_m
                strip = rm._clip(rm._clip(verts, 0, x_lo, True), 0, x_hi, False)  # type: ignore[arg-type]
                if len(strip) < 3:
                    continue
                for row in range(max(int(r0[k]), 0), min(int(r1[k]), per_side - 1) + 1):
                    y_lo, y_hi = lo + row * tile_m, lo + (row + 1) * tile_m
                    poly = rm._clip(rm._clip(strip, 1, y_lo, True), 1, y_hi, False)
                    if len(poly) >= 3 and rm._area2(poly) > 1e-9:
                        builder(col, row).add_loose(poly, piece.color)
    return builders


def test_tiles_of_pieces_match_the_tile_by_tile_selection() -> None:
    rng = np.random.default_rng(29)
    pieces = []
    for k in range(40):
        n = int(rng.integers(3, 400))
        pos = np.column_stack([rng.uniform(-420, 420, (n, 2)), rng.uniform(90, 110, n)])
        if k % 3 == 0:
            pos[:, :2] = np.round(pos[:, :2] / 50.0) * 50.0  # on tile borders
        tris = rng.integers(0, n, (int(rng.integers(1, 600)), 3)).astype(np.int64)
        uvs = rng.uniform(0, 1, (n, 2))
        pieces.append(rm._Piece(pos, uvs, (10, 20, 30, k % 7), tris))
    for tile_m in (100.0, 200.0):
        old = old_tile(pieces, tile_m, (-400.0, 400.0), None)
        new = rm._tile(pieces, tile_m, (-400.0, 400.0), None)  # type: ignore[arg-type]
        assert sorted(old) == sorted(new)
        for key in old:
            assert pickle.dumps(old[key].finish(key)) == pickle.dumps(new[key].finish(key))


def test_ramp_weight_by_cells_matches_every_point() -> None:
    from saearth.generate import _roaddrape as rd

    rng = np.random.default_rng(31)
    n = 60000
    x = np.round(rng.uniform(-1500, 1500, n) * 2) / 2
    y = np.round(rng.uniform(-1500, 1500, n) * 2) / 2
    ab = np.column_stack(
        [rng.uniform(-1500, 1500, 120), rng.uniform(-1500, 1500, 120), rng.uniform(0, 40, 120)]
    )
    ab[:10, :2] = np.round(ab[:10, :2] / rd._RAMP_CELL_M) * rd._RAMP_CELL_M  # on cell lines
    ab[10, 2] = np.inf
    assert len(ab) * n > rd._RAMP_GRID_WORK
    from test_dense_exact import old_ramp_weight

    got = rd.ramp_weight(x, y, ab, 12.0)
    assert got.tobytes() == old_ramp_weight(x, y, ab, 12.0).tobytes()


def test_ride_and_mouths_asked_together_match_edge_by_edge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from saearth.generate import roadride
    from saearth.generate._roadgrade import GridSpec, sample_triangles
    from test_junction_mouths import build, grid, hill, t_junction

    g = t_junction()
    res, m = build(g, grid(hill))
    h = np.asarray(res.heights, dtype=np.float64)
    spec = GridSpec(res.spacing, res.origin[0], res.origin[1], h.shape[0], h.shape[1])
    parts = list(m.tiles.values()) + list(m.decks.values())
    sampler = roadride.surface_sampler([p.positions[p.triangles] for p in parts])
    road, other = roadride.mouth_samplers(m)

    def ground(x: Any, y: Any) -> Any:
        return sample_triangles(h, spec, x, y)

    def both() -> tuple[bytes, bytes]:
        ride = roadride.measure_ride(g, res.profiles, sampler.top, ground)
        mouths = roadride.measure_mouths(g, res.profiles, road.top, other.top, ground)
        return pickle.dumps(ride), pickle.dumps(mouths)

    together = both()
    monkeypatch.setattr(roadride, "_EDGES_AT_ONCE", 1)
    one_by_one = both()
    assert together == one_by_one
    # Point by point: the sampler's answer for a point does not depend on the others.
    rng = np.random.default_rng(37)
    px, py = rng.uniform(-300, 300, 5000), rng.uniform(-300, 300, 5000)
    cap = rng.uniform(150, 300, 5000)
    whole = sampler.top(px, py, cap)
    pieces = [sampler.top(px[i : i + 7], py[i : i + 7], cap[i : i + 7]) for i in range(0, 5000, 7)]
    assert whole.tobytes() == np.concatenate(pieces).tobytes()
    assert roadride._top_py(sampler, px, py, cap).tobytes() == whole.tobytes()
