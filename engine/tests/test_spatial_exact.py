"""The indexed versions of the forest, water-exit and audit geometry give exactly what
the brute-force versions they replaced gave: same values bit for bit, same order."""

from __future__ import annotations

import itertools
import math
from typing import Any

import numpy as np
import pytest

from saearth.generate import _propfeatures as pf
from saearth.generate import kit_space, stands, waterexit


def old_occupied_clear(x: Any, y: Any, occupied: Any, radius: Any) -> Any:
    ok = np.ones(x.shape, dtype=bool)
    if occupied.size == 0 or radius <= 0:
        return ok
    cell = max(radius, 1.0)
    keys: dict[tuple[int, int], list[int]] = {}
    for n, (ox, oy) in enumerate(occupied):
        keys.setdefault((math.floor(ox / cell), math.floor(oy / cell)), []).append(n)
    cx = np.floor(x / cell).astype(np.int64)
    cy = np.floor(y / cell).astype(np.int64)
    for (kx, ky), members in keys.items():
        near = (np.abs(cx - kx) <= 1) & (np.abs(cy - ky) <= 1)
        if not near.any():
            continue
        idx = np.flatnonzero(near)
        pts = occupied[members]
        d2 = (x[idx, None] - pts[None, :, 0]) ** 2 + (y[idx, None] - pts[None, :, 1]) ** 2
        ok[idx[(d2 < radius * radius).any(axis=1)]] = False
    return ok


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


def old_distance_to_rings(rings: Any, x: Any, y: Any) -> Any:
    best = np.full(np.shape(x), np.inf)
    for ring in rings:
        ax, ay = ring[:, 0], ring[:, 1]
        bx, by = np.roll(ax, -1), np.roll(ay, -1)
        for i in range(len(ax)):
            dx, dy = bx[i] - ax[i], by[i] - ay[i]
            dd = dx * dx + dy * dy
            if dd <= 0:
                d = np.hypot(x - ax[i], y - ay[i])
            else:
                t = np.clip(((x - ax[i]) * dx + (y - ay[i]) * dy) / dd, 0.0, 1.0)
                d = np.hypot(x - (ax[i] + t * dx), y - (ay[i] + t * dy))
            np.minimum(best, d, out=best)
    return best


def old_wall_tops(field_: Any, walls: Any) -> Any:
    rows, cols = field_.level.shape
    tops = np.full((rows, cols), -np.inf)
    if walls.shape[0] == 0 or rows == 0:
        return tops
    m = field_.m
    for x0, y0, x1, y1, top in walls:
        length = math.hypot(x1 - x0, y1 - y0)
        n = max(math.ceil(length / (m / 2)), 1)
        t = np.linspace(0.0, 1.0, n + 1)
        nx, ny = ((y1 - y0) / length, -(x1 - x0) / length) if length > 1e-9 else (0.0, 0.0)
        for off in (-0.3 * m, 0.0, 0.3 * m):
            c = np.floor((x0 + (x1 - x0) * t + nx * off - field_.x0) / m).astype(np.int64)
            r = np.floor((y0 + (y1 - y0) * t + ny * off - field_.y0) / m).astype(np.int64)
            ok = (c >= 0) & (c < cols) & (r >= 0) & (r < rows)
            if ok.any():
                np.maximum.at(tops, (r[ok], c[ok]), top)
    return tops


def old_protected_nodes(shape: Any, spacing: Any, origin: Any, lines: Any, base: Any = None) -> Any:
    rows, cols = shape
    out = np.zeros(shape, dtype=bool) if base is None else np.asarray(base, dtype=bool).copy()
    for pts, width in lines:
        p = np.asarray(pts, dtype=np.float64)
        if p.shape[0] < 2:
            continue
        reach = width / 2 + spacing
        lo = p.min(axis=0) - reach
        hi = p.max(axis=0) + reach
        c0 = max(math.floor((lo[0] - origin[0]) / spacing), 0)
        c1 = min(math.ceil((hi[0] - origin[0]) / spacing), cols - 1)
        r0 = max(math.floor((lo[1] - origin[1]) / spacing), 0)
        r1 = min(math.ceil((hi[1] - origin[1]) / spacing), rows - 1)
        if c1 < c0 or r1 < r0:
            continue
        rr, cc = np.mgrid[r0 : r1 + 1, c0 : c1 + 1]
        nx = origin[0] + cc.ravel() * spacing
        ny = origin[1] + rr.ravel() * spacing
        best = np.full(nx.shape, np.inf)
        for a, b in itertools.pairwise(p):
            d = b - a
            L2 = float(d @ d)
            t = (
                np.zeros_like(nx)
                if L2 < 1e-12
                else np.clip(((nx - a[0]) * d[0] + (ny - a[1]) * d[1]) / L2, 0, 1)
            )
            best = np.minimum(best, np.hypot(nx - a[0] - t * d[0], ny - a[1] - t * d[1]))
        out[rr.ravel()[best <= reach], cc.ravel()[best <= reach]] = True
    return out


def old_near(segs: Any, pts: Any, reach: Any) -> Any:
    if segs.shape[0] == 0:
        return segs
    x0, y0 = pts[:, 0].min() - reach, pts[:, 1].min() - reach
    x1, y1 = pts[:, 0].max() + reach, pts[:, 1].max() + reach
    lo_x = np.minimum(segs[:, 0], segs[:, 2]) - segs[:, 4]
    hi_x = np.maximum(segs[:, 0], segs[:, 2]) + segs[:, 4]
    lo_y = np.minimum(segs[:, 1], segs[:, 3]) - segs[:, 4]
    hi_y = np.maximum(segs[:, 1], segs[:, 3]) + segs[:, 4]
    keep = (hi_x >= x0) & (lo_x <= x1) & (hi_y >= y0) & (lo_y <= y1)
    return segs[keep]


def _bits(a: Any) -> Any:
    a = np.ascontiguousarray(a)
    return a.dtype, a.shape, a.view(np.uint8).tobytes()


def _ring(rng: Any, n: Any, cx: Any, cy: Any, r: Any) -> Any:
    a = np.sort(rng.uniform(0, 2 * np.pi, n))
    rr = r * (0.6 + 0.4 * rng.uniform(size=n))
    return np.column_stack([cx + rr * np.cos(a), cy + rr * np.sin(a)])


def _cases(seed: int, count: int) -> Any:
    rng = np.random.default_rng(seed)
    for trial in range(count):
        rings = (
            _ring(rng, int(rng.integers(3, 300)), 100.0, -50.0, 800.0),
            _ring(rng, int(rng.integers(3, 40)), 120.0, -40.0, 100.0),
            # Edge cases: a repeated point (zero-length edge) and flat edges.
            np.array([[5.0, 5.0], [5.0, 5.0], [9.0, 5.0], [9.0, 9.0]]),
        )
        n = int(rng.integers(1, 6000))
        x = rng.uniform(-900, 1000, n)
        y = rng.uniform(-900, 900, n)
        if trial % 2:  # on a lattice, as stand candidates are: ties along rows
            x = np.round(x / 6) * 6 + 0.25
            y = np.round(y / 6) * 6 - 0.5
        yield rng, rings, x, y


def test_points_inside_matches_brute_force() -> None:
    for _, rings, x, y in _cases(1, 12):
        assert np.array_equal(pf.points_inside(rings, x, y), old_points_inside(rings, x, y))
        assert np.array_equal(pf.points_inside_sorted(rings, x, y), old_points_inside(rings, x, y))
        # Points on vertices and edges.
        v = np.concatenate(rings)
        assert np.array_equal(
            pf.points_inside(rings, v[:, 0], v[:, 1]), old_points_inside(rings, v[:, 0], v[:, 1])
        )
        assert np.array_equal(
            pf.points_inside_sorted(rings, v[:, 0], v[:, 1]),
            old_points_inside(rings, v[:, 0], v[:, 1]),
        )


def test_distance_to_rings_matches_brute_force() -> None:
    for _, rings, x, y in _cases(2, 12):
        assert _bits(pf.distance_to_rings(rings, x, y)) == _bits(old_distance_to_rings(rings, x, y))


def test_occupied_clear_matches_brute_force() -> None:
    for rng, _, x, y in _cases(3, 12):
        occ = np.column_stack([rng.uniform(-900, 900, 2000), rng.uniform(-900, 900, 2000)])
        if rng.uniform() < 0.5:  # trees next to the candidates, some on cell borders
            k = max(x.size // 2, 1)
            occ = np.column_stack([x[:k], y[:k]]) + rng.normal(0, 1.5, (k, 2))
            occ[::7] = np.round(occ[::7])
        for r in (0.5, 1.0, 2.5, 4.0):
            assert np.array_equal(
                stands._occupied_clear(x, y, occ, r), old_occupied_clear(x, y, occ, r)
            )


def test_wall_tops_match_brute_force() -> None:
    rng = np.random.default_rng(4)
    level = np.zeros((300, 260))
    field_ = waterexit.WaterField(-310.0, -205.0, 2.0, level)
    a = rng.uniform(-330, 240, (900, 2))
    b = a + rng.normal(0, 15, (900, 2))
    b[::50] = a[::50]  # zero-length walls
    walls = np.column_stack([a, b, rng.uniform(-5, 40, 900)])
    assert _bits(waterexit._wall_tops(field_, walls)) == _bits(old_wall_tops(field_, walls))


def test_protected_nodes_match_brute_force() -> None:
    rng = np.random.default_rng(5)
    lines = []
    for _ in range(6):
        steps = rng.normal(0, 30, (40, 2)).cumsum(axis=0) + rng.uniform(-2000, 2000, 2)
        lines.append((steps, float(rng.uniform(3, 12))))
    lines.append((np.array([[0.0, 0.0], [0.0, 0.0], [10.0, 0.0]]), 4.0))
    base = rng.uniform(size=(320, 320)) < 0.01
    for b in (None, base):
        got = waterexit.protected_nodes((320, 320), 12.5, (-2000.0, -2000.0), lines, base=b)
        want = old_protected_nodes((320, 320), 12.5, (-2000.0, -2000.0), lines, base=b)
        assert np.array_equal(got, want)


def test_segment_grid_keeps_near_rows_in_order() -> None:
    rng = np.random.default_rng(6)
    a = rng.uniform(-1500, 1500, (3000, 2))
    b = a + rng.normal(0, 20, (3000, 2))
    b[::300] = a[::300] + rng.normal(0, 900, (10, 2))  # a few very long segments
    segs = np.column_stack([a, b, rng.uniform(0.5, 6, 3000)])
    grid = kit_space.SegmentGrid(segs)
    for _ in range(300):
        c = rng.uniform(-1600, 1600, 2)
        pts = c + rng.normal(0, rng.choice([1.0, 5.0, 200.0]), (int(rng.integers(1, 30)), 2))
        assert np.array_equal(grid.near(pts, 1.0), old_near(segs, pts, 1.0))
    assert kit_space.SegmentGrid(segs[:0]).near(pts, 1.0).shape == (0, 5)


@pytest.mark.parametrize("seed", [7, 8])
def test_trap_report_matches_loops(seed: int) -> None:
    """The per-body and per-group tallies equal the loops over every label."""
    rng = np.random.default_rng(seed)
    rows, cols = 80, 90
    level = np.where(rng.uniform(size=(rows, cols)) < 0.6, 10.0, np.nan)
    field_ = waterexit.WaterField(-90.0, -80.0, 2.0, level)
    bumps = rng.uniform(-3, 13, (rows + 4, cols + 4))

    def ground(x, y):  # type: ignore[no-untyped-def]
        c = np.clip(((x + 92.0) / 2.0).astype(np.int64), 0, cols + 3)
        r = np.clip(((y + 82.0) / 2.0).astype(np.int64), 0, rows + 3)
        return bumps[r, c]

    rep = waterexit.trap_report(field_, ground, reach_m=6.0)
    dist = rep.distance
    bodies, n_bodies = waterexit._label(rep.swim)
    no_exit = sum(1 for b in range(n_bodies) if not np.isfinite(dist[bodies == b]).any())
    assert rep.bodies == n_bodies and rep.bodies_without_exit == no_exit
    shore_cell = np.zeros((rows, cols), dtype=np.int64)
    for dr, dc in waterexit._STEPS:
        shore_cell += (rep.swim & ~waterexit._shift(rep.swim, dr, dc, True)).astype(np.int64)
    trapped = (shore_cell > 0) & ~(dist <= 6.0)
    lab, n_groups = waterexit._label(trapped, diagonal=True)
    assert len(rep.groups) == n_groups and n_groups > 0
    for k, g in enumerate(rep.groups):
        sel = lab == k
        cells = np.nonzero(sel)
        dvals = np.where(sel, np.nan_to_num(dist, nan=-1.0, posinf=1e12), -1.0)
        flat = int(np.argmax(dvals))
        rr, cc = divmod(flat, cols)
        gx, gy = field_.centres(np.array([rr]), np.array([cc]))
        want = waterexit.TrapGroup(
            body=int(bodies[cells[0][0], cells[1][0]]),
            cells=int(sel.sum()),
            shore_m=float(shore_cell[sel].sum() * 2.0),
            x=float(gx[0]),
            y=float(gy[0]),
            distance_m=float(dist[rr, cc]),
        )
        assert g == want


def test_ring_index_matches_every_area() -> None:
    from saearth.generate.power import RingIndex

    rng = np.random.default_rng(9)
    areas: list[tuple[Any, ...]] = []
    for _ in range(40):
        cx, cy = rng.uniform(-500, 500, 2)
        areas.append((_ring(rng, int(rng.integers(3, 80)), cx, cy, 60.0),))
    areas.append((_ring(rng, 50, 0.0, 0.0, 300.0), _ring(rng, 20, 10.0, 0.0, 80.0)))
    index = RingIndex(areas)
    x = rng.uniform(-600, 600, 4000)
    y = rng.uniform(-600, 600, 4000)
    v = np.concatenate([r for a in areas for r in a])
    for px, py in ((x, y), (v[:, 0], v[:, 1])):
        want = np.zeros(px.shape, dtype=bool)
        for rings in areas:
            want |= old_points_inside(rings, px, py)
        assert np.array_equal(index.inside(px, py), want)


def test_carried_by_matches_triangle_weights() -> None:
    from saearth.generate._roadgrade import GridSpec
    from saearth.generate._roadsink import triangle_weights
    from saearth.generate.water import _carried_by

    rng = np.random.default_rng(10)
    spec = GridSpec(12.5, -300.0, -250.0, 40, 50)
    region = rng.integers(-1, 4, (40, 50))
    x = np.concatenate([rng.uniform(-320, 340, 20000), -300.0 + 12.5 * rng.integers(0, 50, 500)])
    y = np.concatenate([rng.uniform(-270, 260, 20000), -250.0 + 12.5 * rng.integers(0, 40, 500)])
    for ks in ([1], [0, 2], [], [7]):
        idx, w = triangle_weights(spec, x, y)
        want = (np.isin(region.ravel()[idx], np.asarray(ks)) & (w > 1e-9)).any(axis=1)
        got = _carried_by(spec, np.isin(region.ravel(), np.asarray(ks)), x, y)
        assert np.array_equal(got, want)


def test_nearest_profile_matches_every_segment() -> None:
    from saearth.generate.water import (
        Lattice,
        _nearest_profile_all,
        _nearest_profile_z,
        rasterise_line,
    )

    rng = np.random.default_rng(11)
    lat = Lattice(-400.0, 400.0)
    for trial in range(12):
        n = int(rng.integers(2, 120))
        xy = rng.normal(0, 4, (n, 2)).cumsum(axis=0) + rng.uniform(-300, 300, 2)
        if trial % 3 == 0:
            xy[n // 2] = xy[n // 2 - 1]  # a zero-length segment
            xy = np.round(xy)  # on cell borders: ties between segments
        z = rng.uniform(0, 30, n)
        half = float(rng.uniform(2, 9))
        r_idx, c_idx = np.nonzero(rasterise_line(xy, 2.0 * half, lat))
        px, py = lat.x(c_idx), lat.y(r_idx)
        want = _nearest_profile_all(xy, z, px, py)
        assert _bits(_nearest_profile_z(xy, z, px, py, half)) == _bits(want)


def test_cross3_matches_numpy_cross() -> None:
    from saearth.generate.mapedge import _cross3

    rng = np.random.default_rng(12)
    a = rng.normal(0, 1e3, (500, 3))
    b = rng.normal(0, 1e-2, (500, 3))
    d = rng.normal(0, 30, 3)
    for got, want in (
        (_cross3(a, b), np.cross(a, b)),
        (_cross3(d, b), np.cross(np.broadcast_to(d, b.shape), b)),
        (_cross3(a[:0], b[:0]), np.cross(a[:0], b[:0])),
    ):
        assert _bits(got) == _bits(want) and got.flags.c_contiguous
