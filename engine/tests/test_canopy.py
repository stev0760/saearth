"""Canopy stand-ins: deterministic hashing, crown placement over a forest weight,
crown geometry and colour mottling."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.generate import canopy as gc


def test_hash_is_stable_and_spread() -> None:
    a = gc.hash01("k", np.arange(1000), 3)
    b = gc.hash01("k", np.arange(1000), 3)
    assert np.array_equal(a, b)
    assert ((a >= 0) & (a < 1)).all()
    assert 0.4 < a.mean() < 0.6
    assert not np.array_equal(a, gc.hash01("other", np.arange(1000), 3))
    # Pinned values guard against platform or numpy differences.
    assert float(gc.hash01("canopy", 0, 0)) == 0.9165117791944045
    assert float(gc.hash01("canopy", 12345, -7)) == 0.2809147502417395
    assert float(gc.hash01("canopy", np.array([12345]), np.array([-7]))[0]) == 0.2809147502417395


def test_points_follow_the_weight() -> None:
    weight = np.zeros((41, 41))
    weight[:, :20] = 1.0  # west half wooded, 10 m spacing over 400 m
    pts = gc.canopy_points(weight, (0.0, 0.0), 10.0, cell_m=20.0)
    assert len(pts) > 150
    assert (pts.x <= 200.0).all()
    again = gc.canopy_points(weight, (0.0, 0.0), 10.0, cell_m=20.0)
    assert np.array_equal(pts.x, again.x) and np.array_equal(pts.height, again.height)
    lo, hi = gc.RADIUS_M
    assert ((pts.radius >= lo) & (pts.radius <= hi)).all()


def test_blocked_cells_have_no_crowns() -> None:
    weight = np.ones((21, 21))
    blocked = np.zeros((20, 20), dtype=bool)
    blocked[:, :10] = True
    pts = gc.canopy_points(weight, (0.0, 0.0), 10.0, cell_m=20.0, blocked=blocked)
    assert len(pts) > 0
    assert (pts.x >= 100.0).all()


def test_mesh_is_closed_and_on_the_ground() -> None:
    pts = gc.tree_points(np.array([10.0, 30.0]), np.array([5.0, 5.0]))

    def ground(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return 100.0 + 0.0 * x

    mesh = gc.canopy_mesh(pts, ground, (0.0, 0.0, 90.0), (40, 80, 40))
    assert mesh is not None
    assert mesh.vertex_count == 14 and mesh.triangle_count == 20
    # Closed: every edge is used exactly twice, once each way.
    edges: dict[tuple[int, int], int] = {}
    for a, b, c in mesh.triangles:
        for e in ((a, b), (b, c), (c, a)):
            edges[e] = edges.get(e, 0) + 1
    assert all(edges.get((b, a)) == 1 for a, b in edges)
    zs = [p[2] for p in mesh.positions]
    assert min(zs) >= 10.0  # ground 100 minus origin 90
    # Outward normals: top faces point up.
    pos = np.array(mesh.positions)
    a, b, c = (pos[i] for i in mesh.triangles[0])
    assert np.cross(b - a, c - a)[2] > 0
    assert gc.canopy_mesh(gc.CanopyPoints.join([]), ground, (0, 0, 0), (1, 1, 1)) is None


def test_points_in_box_and_join() -> None:
    pts = gc.tree_points(np.array([0.0, 10.0, 20.0]), np.array([0.0, 0.0, 0.0]))
    assert len(gc.points_in_box(pts, 5.0, -1.0, 25.0, 1.0)) == 2
    assert len(gc.CanopyPoints.join([pts, pts])) == 6


def test_mottle() -> None:
    colours = np.full((4, 4, 3), 100, dtype=np.uint8)
    weight = np.zeros((4, 4))
    weight[2:] = 1.0
    out = gc.mottle(colours, weight, key="m", strength=0.3)
    assert (out[:2] == 100).all()
    assert len(np.unique(out[2:, :, 0])) > 1
    assert np.array_equal(out, gc.mottle(colours, weight, key="m", strength=0.3))


def test_densest_count() -> None:
    x = np.concatenate([np.full(50, 100.0), np.linspace(0, 1000, 20)])
    y = np.concatenate([np.full(50, 100.0), np.zeros(20)])
    count, cx, cy = gc.densest_count(x, y, 60.0)
    assert count >= 50
    assert np.hypot(cx - 100.0, cy - 100.0) < 60.0


def test_round_crowns_closed_and_outward() -> None:
    pts = gc.tree_points(np.array([10.0, 30.0]), np.array([5.0, 5.0]))

    def ground(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return 100.0 + 0.0 * x

    mesh = gc.canopy_mesh(pts, ground, (0.0, 0.0, 90.0), (40, 80, 40), shape="round")
    assert mesh is not None
    assert mesh.vertex_count == 24 and mesh.triangle_count == 40
    edges: dict[tuple[int, int], int] = {}
    for a, b, c in mesh.triangles:
        for e in ((a, b), (b, c), (c, a)):
            edges[e] = edges.get(e, 0) + 1
    assert all(edges.get((b, a)) == 1 for a, b in edges) and all(v == 1 for v in edges.values())
    pos = np.array(mesh.positions)
    centre = np.array([10.0, 5.0, 10.0 + 0.5 * float(pts.height[0])])
    for tri in mesh.triangles[:20]:  # the first crown
        a, b, c = (pos[i] for i in tri)
        n = np.cross(b - a, c - a)
        assert np.dot(n, (a + b + c) / 3 - centre) > 0
    with pytest.raises(ValueError):
        gc.canopy_mesh(pts, ground, (0, 0, 0), (1, 1, 1), shape="square")


def test_lumpy_crowns_irregular_and_deterministic() -> None:
    """docs/spikes/28: lumpy crowns: 14 vertices, 24 triangles each, closed, no two alike,
    the same on every run; per-crown colours replace the shared one."""
    import numpy as np

    from saearth.generate.canopy import CanopyPoints, canopy_mesh

    n = 5
    pts = CanopyPoints(
        np.arange(n, dtype=np.float64) * 20.0,
        np.arange(n, dtype=np.float64) * 7.0,
        np.full(n, 6.0),
        np.full(n, 16.0),
        np.ones(n),
        np.zeros(n),
    )

    def ground(x, y):  # type: ignore[no-untyped-def]
        return np.zeros(np.shape(x))

    a = canopy_mesh(pts, ground, (0.0, 0.0, 0.0), (100, 120, 60), shape="lumpy")
    b = canopy_mesh(pts, ground, (0.0, 0.0, 0.0), (100, 120, 60), shape="lumpy")
    assert a is not None and b is not None
    assert a.positions == b.positions and a.colors == b.colors
    assert len(a.positions) == 14 * n and len(a.triangles) == 24 * n
    # Closed: every edge is used twice, once each way.
    edges: dict[tuple[int, int], int] = {}
    for t in a.triangles:
        for i in range(3):
            e = (t[i], t[(i + 1) % 3])
            edges[e] = edges.get(e, 0) + 1
    assert all(edges.get((q, p), 0) == 1 for (p, q) in edges)
    # Irregular: the ring radii of one crown differ, and two crowns differ in shape.
    pos = np.array(a.positions)
    rel = [pos[14 * k + 2 : 14 * k + 8, :2] - pos[14 * k, :2] for k in range(2)]
    r0, r1 = (np.hypot(r[:, 0], r[:, 1]) for r in rel)
    assert np.ptp(r0) > 0.3
    assert not np.allclose(r0, r1)
    c = canopy_mesh(
        pts,
        ground,
        (0.0, 0.0, 0.0),
        (100, 120, 60),
        shape="lumpy",
        crown_colors=np.array([[10.0, 20.0, 30.0]] * n),
    )
    assert c is not None and c.colors is not None and max(c.colors[0][:3]) < 40
