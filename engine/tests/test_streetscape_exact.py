"""The faster streetscape helpers give the same bits as the plain forms they replace
(generate.streetscape, _stairs, _propspace)."""

from __future__ import annotations

from typing import Any

import numpy as np

from saearth.generate import _stairs as st
from saearth.generate._propspace import SegmentIndex
from saearth.generate.streetscape import _CentreHash, _near_any


def _envelope_on_arrays(s: Any, z: Any, grade: float) -> Any:
    """``upper_envelope`` as it was: NumPy scalars, one element at a time."""
    out = np.asarray(z, dtype=np.float64).copy()
    ds = np.diff(s)
    for i in range(1, len(out)):
        out[i] = max(out[i], out[i - 1] - grade * ds[i - 1])
    for i in range(len(out) - 2, -1, -1):
        out[i] = max(out[i], out[i + 1] - grade * ds[i])
    return out


def test_upper_envelope_is_bit_identical_to_the_array_loop() -> None:
    rng = np.random.default_rng(7)
    for n in (0, 1, 2, 5, 300):
        s = np.cumsum(rng.uniform(0.0, 0.2, n))
        z = 180.0 + np.cumsum(rng.normal(0.0, 0.3, n))
        for grade in (0.17 / 0.30, 0.5, 1e-3):
            got = st.upper_envelope(s, z, grade)
            want = _envelope_on_arrays(s, z, grade)
            assert got.dtype == want.dtype and got.shape == want.shape
            assert got.tobytes() == want.tobytes()


def test_nearest_many_is_nearest_for_each_point() -> None:
    rng = np.random.default_rng(3)
    segs = []
    for k in range(300):
        ax, ay = rng.uniform(-400.0, 400.0, 2)
        bx, by = ax + rng.normal(0.0, 30.0), ay + rng.normal(0.0, 30.0)
        segs.append((ax, ay, bx, by, float(rng.uniform(0.5, 6.0)), k))
    # Ties: the same segment twice, and a zero-length one.
    segs.append((*segs[0][:5], 300))
    segs.append((10.0, 10.0, 10.0, 10.0, 1.0, 301))
    idx = SegmentIndex(segs, reach=20.0)
    x = np.concatenate([rng.uniform(-450.0, 450.0, 3000), [10.0, segs[0][0]]])
    y = np.concatenate([rng.uniform(-450.0, 450.0, 3000), [10.0, segs[0][1]]])
    got = idx.nearest_many(x, y)
    for i in range(x.size):
        assert got[i] == idx.nearest(float(x[i]), float(y[i]))
        assert got[i] == _nearest_as_it_was(idx, float(x[i]), float(y[i]))
    want = np.array(
        [_clearance_as_it_was(idx, x[i : i + 1], y[i : i + 1])[0] for i in range(x.size)]
    )
    assert idx.clearance(x, y).tobytes() == want.tobytes()


def _nearest_as_it_was(index: Any, x: float, y: float) -> Any:
    import math

    from saearth.generate._propspace import Nearest

    idx = index._candidates(x, y)
    if idx.size == 0:
        return None
    s = index.data[idx]
    ax, ay, bx, by, half = s[:, 0], s[:, 1], s[:, 2], s[:, 3], s[:, 4]
    dx, dy = bx - ax, by - ay
    dd = np.maximum(dx * dx + dy * dy, 1e-12)
    t = np.clip(((x - ax) * dx + (y - ay) * dy) / dd, 0.0, 1.0)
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


def _clearance_as_it_was(index: Any, x: Any, y: Any) -> Any:
    out = np.full(x.shape, index.reach)
    idx = index._candidates(float(x[0]), float(y[0]))
    if idx.size == 0:
        return out
    s = index.data[idx]
    ax, ay, bx, by, half = (s[:, i][None, :] for i in range(5))
    qx, qy = x[:, None], y[:, None]
    dx, dy = bx - ax, by - ay
    dd = np.maximum(dx * dx + dy * dy, 1e-12)
    t = np.clip(((qx - ax) * dx + (qy - ay) * dy) / dd, 0.0, 1.0)
    dist = np.hypot(qx - (ax + t * dx), qy - (ay + t * dy)) - half
    return np.minimum(dist.min(axis=1), index.reach)


def _blocked_one_at_a_time(index: Any, x: Any, y: Any, margin: float) -> Any:
    """``BuildingIndex.blocked`` as it was: points grouped one by one, boxes measured
    on every call."""
    import math

    from saearth.generate._propfeatures import points_inside
    from saearth.generate._propspace import CELL_M, _within

    out = np.zeros(x.shape, dtype=bool)
    margin = min(margin, index.reach)
    groups: dict[tuple[int, int], list[int]] = {}
    for i in range(x.size):
        groups.setdefault(
            (math.floor(float(y[i]) / CELL_M), math.floor(float(x[i]) / CELL_M)), []
        ).append(i)
    for key, members in groups.items():
        ids = index.cells.get(key)
        if not ids:
            continue
        sel = np.array(members, dtype=np.int64)
        qx, qy = x[sel], y[sel]
        hit = np.zeros(sel.size, dtype=bool)
        for b in ids:
            rings = index.buildings[b]
            allp = np.concatenate(rings)
            near = (
                (qx >= allp[:, 0].min() - margin)
                & (qx <= allp[:, 0].max() + margin)
                & (qy >= allp[:, 1].min() - margin)
                & (qy <= allp[:, 1].max() + margin)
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


def test_building_index_blocked_is_unchanged() -> None:
    from saearth.generate._propspace import BuildingIndex

    rng = np.random.default_rng(11)
    rings = []
    for _ in range(200):
        cx, cy = rng.uniform(-300.0, 300.0, 2)
        w, h = rng.uniform(4.0, 30.0, 2)
        ring = np.array([[cx, cy], [cx + w, cy], [cx + w, cy + h], [cx, cy + h]])
        rings.append((ring,))
    index = BuildingIndex(rings)
    x = rng.uniform(-320.0, 320.0, 5000)
    y = rng.uniform(-320.0, 320.0, 5000)
    for margin in (0.0, 0.4, 2.0, 9.0):
        got = index.blocked(x, y, margin)
        assert np.array_equal(got, _blocked_one_at_a_time(index, x, y, margin))


def test_centre_hash_with_skips_is_near_any_of_the_others() -> None:
    rng = np.random.default_rng(5)
    centres = rng.uniform(-100.0, 100.0, (600, 2))
    points = rng.uniform(-110.0, 110.0, (2000, 2))
    points[::97] = np.nan
    radius = 1.1
    hashed = _CentreHash(centres, radius)
    assert np.array_equal(hashed.near(points), _near_any(points, centres, radius))
    for k in range(20):
        skip = rng.uniform(0.0, 1.0, len(centres)) < (k / 19.0)
        got = hashed.near(points, skip)
        want = (
            _near_any(points, centres[~skip], radius)
            if (~skip).any()
            else np.zeros(len(points), dtype=bool)
        )
        assert np.array_equal(got, want)


def _builder_calls(b: Any, rng: Any, n: int, start: int = 0) -> None:
    """Random quads (some degenerate, some facing away) and triangle blocks."""
    from saearth.generate.surfaces import Surface

    for k in range(start, start + n):
        tile = int(rng.integers(0, 9))
        b.part = int(rng.integers(0, 3))
        if k % 7 == 3:
            m = int(rng.integers(0, 4))
            tris = rng.uniform(-50.0, 50.0, (m, 3, 3))
            if m:
                tris[0, 2] = tris[0, 0]  # a degenerate one
            b._add(
                tile,
                tris,
                rng.uniform(0.0, 5.0, (m, 3, 2)),
                int(rng.integers(0, 8)),
                render=bool(k % 2),
                both_sides=False,
                collide=None if k % 3 else Surface.PAVED,
            )
            continue
        q = rng.uniform(-50.0, 50.0, (4, 3))
        if k % 11 == 0:
            q[2] = q[1]
        if k % 13 == 0:
            q[:, 2] = 5.0  # flat, its normal along z
        normal = rng.normal(size=3) if k % 2 else tuple(float(v) for v in rng.normal(size=3))
        if k % 17 == 0:
            q[:, 1] = q[:, 0] * 0.3 + 1.0  # upright: its normal is level, the dot near zero
            normal = (0.0, 0.0, 1.0)
        b.quad(
            tile,
            q,
            rng.uniform(0.0, 5.0, (4, 2)),
            int(rng.integers(0, 8)),
            normal,
            render=k % 5 != 0,
            collide=[None, Surface.PAVED, Surface.STAIRS][k % 3],
        )


def test_batch_builder_is_the_builder_to_the_bit() -> None:
    from saearth.generate.bridges import _BatchBuilder, _Builder

    for seed in (1, 2, 3):
        plain = _Builder((-750.0, 750.0), 500.0)
        batch = _BatchBuilder((-750.0, 750.0), 500.0)
        _builder_calls(plain, np.random.default_rng(seed), 600)
        rng = np.random.default_rng(seed)
        _builder_calls(batch, rng, 300)
        batch.flush()  # a flush midway changes nothing
        _builder_calls(batch, rng, 300, 300)
        assert plain.face_parts().keys() == batch.face_parts().keys()
        for k, v in plain.face_parts().items():
            assert v.tobytes() == batch.face_parts()[k].tobytes()
        (pt, pc), (bt, bc) = plain.finish(), batch.finish()
        assert list(pt) == list(bt) and list(pc) == list(bc)
        for k in pt:
            for name in ("positions", "triangles", "uvs", "face_looks"):
                a, c = getattr(pt[k], name), getattr(bt[k], name)
                assert a.dtype == c.dtype and a.tobytes() == c.tobytes()
        for k in pc:
            for name in ("positions", "triangles", "surfaces"):
                a, c = getattr(pc[k], name), getattr(bc[k], name)
                assert a.dtype == c.dtype and a.tobytes() == c.tobytes()


def test_bare_clip_and_interp_are_numpys() -> None:
    from saearth.generate._stairs import _interp
    from saearth.generate._vec import clip

    rng = np.random.default_rng(5)
    a = np.concatenate([rng.normal(0.5, 1.0, 500), [np.nan, -0.0, 0.0, 1.0, np.inf, -np.inf]])
    for lo, hi in ((0.0, 1.0), (-0.0, 0.0), (-3.5, 2.0)):
        assert clip(a, lo, hi).tobytes() == np.clip(a, lo, hi).tobytes()
        for v in a[-6:]:
            got, want = clip(np.float64(v), lo, hi), np.clip(np.float64(v), lo, hi)
            assert type(got) is type(want)
            assert np.asarray(got).tobytes() == np.asarray(want).tobytes()
    xp = np.cumsum(rng.uniform(0.0, 0.3, 50)) - 1.0
    fp = rng.normal(0.0, 5.0, 50)
    xs = np.concatenate([rng.uniform(-2.0, 15.0, 400), xp[:5], [xp[-1]]])
    assert _interp(xs, xp, fp).tobytes() == np.interp(xs, xp, fp).tobytes()
    for x in xs[:40].tolist() + xs[-6:].tolist():
        assert float(_interp(x, xp, fp)) == float(np.interp(x, xp, fp))


def _thin_as_it_was(run: Any, step: float = 5.0) -> Any:
    if len(run) <= 2:
        return run
    keep = [0]
    acc = 0.0
    for k in range(1, len(run) - 1):
        acc += float(np.hypot(*(run[k] - run[k - 1])))
        d0 = run[k] - run[k - 1]
        d1 = run[k + 1] - run[k]
        cross = abs(d0[0] * d1[1] - d0[1] * d1[0]) / max(
            float(np.hypot(*d0) * np.hypot(*d1)), 1e-12
        )
        if acc >= step or cross > 0.05:
            keep.append(k)
            acc = 0.0
    keep.append(len(run) - 1)
    return run[keep]


def test_thin_keeps_the_points_it_kept() -> None:
    from saearth.generate.streetscape import _thin

    rng = np.random.default_rng(11)
    for n in (2, 3, 10, 400):
        run = np.cumsum(rng.normal(0.0, 0.6, (n, 2)), axis=0)
        run[n // 2 : n // 2 + 2] = run[n // 2]  # a repeated point
        for step in (5.0, 0.5):
            assert _thin(run, step).tobytes() == _thin_as_it_was(run, step).tobytes()


def test_a_pickled_segment_index_answers_as_the_original() -> None:
    import pickle

    rng = np.random.default_rng(13)
    segs = []
    for k in range(200):
        ax, ay = rng.uniform(-300.0, 300.0, 2)
        segs.append((ax, ay, ax + rng.normal(0.0, 20.0), ay + rng.normal(0.0, 20.0), 1.5, k))
    idx = SegmentIndex(segs, reach=8.0)
    x, y = rng.uniform(-320.0, 320.0, 2000), rng.uniform(-320.0, 320.0, 2000)
    idx.nearest_many(x[:50], y[:50])  # fills the columns cache
    raw = pickle.dumps(idx)
    again = pickle.loads(raw)
    assert again._prep == {} and again._cells is None
    assert list(again.cells.items()) == list(idx.cells.items())
    assert again.clearance(x, y).tobytes() == idx.clearance(x, y).tobytes()
    assert again.nearest_many(x, y) == idx.nearest_many(x, y)


def test_an_index_pickled_in_the_old_layout_still_loads() -> None:
    idx = SegmentIndex([(0.0, 0.0, 10.0, 0.0, 1.0, 0), (5.0, -5.0, 5.0, 5.0, 0.5, 1)], reach=4.0)
    old = dict(idx.__dict__)
    old["cells"] = old.pop("_cells")  # the layout earlier code pickled
    again = SegmentIndex.__new__(SegmentIndex)
    again.__setstate__(old)
    assert list(again.cells.items()) == list(idx.cells.items())
    x, y = np.array([1.0, 5.0, 9.0]), np.array([0.5, 2.0, -0.2])
    assert again.clearance(x, y).tobytes() == idx.clearance(x, y).tobytes()
