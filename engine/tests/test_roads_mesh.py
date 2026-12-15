"""Road surface geometry: ribbons, junction fill, tile cuts, conversion to TriMesh."""

from __future__ import annotations

import itertools
import math
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.generate.roads import (
    DECK_DEPTH_M,
    ROAD_LIFT_M,
    RoadMeshes,
    build_road_meshes,
    grade_terrain,
)
from saearth.model.coords import tile_bounds
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.writers.mesh import TriMesh

GROUND = 100.0


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": "residential",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 6.0,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    base.update(kw)
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), **base)


def mesh_for(nodes: dict[str, tuple[float, float]], edges: list[RoadEdge], **kw: Any) -> RoadMeshes:
    g = RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(edges))
    h = np.full((49, 49), GROUND, dtype=np.float32)
    res = grade_terrain(h, 25.0, (-600.0, -600.0), g)
    return build_road_meshes(g, res, **{"skirts": False, **kw})


def star(
    centre: tuple[float, float], arms: list[tuple[float, float]], length: float = 80.0
) -> tuple[dict[str, tuple[float, float]], list[RoadEdge]]:
    """Straight arms (angle in degrees, width) from one node."""
    nodes = {"j": centre}
    edges = []
    for k, (deg, width) in enumerate(arms):
        a = math.radians(deg)
        nodes[f"a{k}"] = (centre[0] + length * math.cos(a), centre[1] + length * math.sin(a))
        edges.append(edge(f"arm{k}", "j", f"a{k}", [centre, nodes[f"a{k}"]], width_m=width))
    return nodes, edges


def all_triangles(m: RoadMeshes) -> NDArray[np.float64]:
    tris = [t.positions[t.triangles] for t in m.tiles.values()]
    return np.concatenate(tris) if tris else np.zeros((0, 3, 3))


def signed_areas(tris: NDArray[np.float64]) -> NDArray[np.float64]:
    a, b, c = tris[:, 0, :2], tris[:, 1, :2], tris[:, 2, :2]
    out: NDArray[np.float64] = 0.5 * (
        (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    )
    return out


def coverage(tris: NDArray[np.float64], pts: NDArray[np.float64]) -> NDArray[np.int64]:
    """How many triangles contain each point (2-D)."""
    count = np.zeros(pts.shape[0], dtype=np.int64)
    px, py = pts[:, None, 0], pts[:, None, 1]
    for chunk in range(0, tris.shape[0], 256):
        t = tris[chunk : chunk + 256, :, :2]
        inside = np.ones((pts.shape[0], t.shape[0]), dtype=bool)
        for i, j in ((0, 1), (1, 2), (2, 0)):
            ax, ay = t[None, :, i, 0], t[None, :, i, 1]
            bx, by = t[None, :, j, 0], t[None, :, j, 1]
            inside &= (bx - ax) * (py - ay) - (by - ay) * (px - ax) > 0
        count += inside.sum(axis=1)
    return count


def in_union(
    pts: NDArray[np.float64],
    centre: tuple[float, float],
    arms: list[tuple[float, float]],
    margin: float,
) -> NDArray[np.bool_]:
    """Inside any arm's rectangle, carried all the way to the node."""
    out = np.zeros(pts.shape[0], dtype=bool)
    rel = pts - np.asarray(centre)
    for deg, width in arms:
        a = math.radians(deg)
        u = rel @ np.array([math.cos(a), math.sin(a)])
        v = rel @ np.array([-math.sin(a), math.cos(a)])
        out |= (u > margin) & (u < 80.0 - margin) & (np.abs(v) < width / 2 - margin)
    return out


def sample_points(
    centre: tuple[float, float], half: float = 30.0, step: float = 0.37
) -> NDArray[np.float64]:
    axis = np.arange(-half, half, step) + 0.0123
    gx, gy = np.meshgrid(axis + centre[0], axis + centre[1] + 0.0071)
    return np.column_stack([gx.ravel(), gy.ravel()])


JUNCTIONS = {
    "crossroads": [(0.0, 6.0), (90.0, 6.0), (180.0, 6.0), (270.0, 6.0)],
    "tee_mixed_widths": [(0.0, 8.0), (90.0, 5.0), (180.0, 8.0)],
    "skewed_five_way": [(10.0, 6.0), (80.0, 7.0), (150.0, 6.0), (220.0, 9.0), (300.0, 6.0)],
    "acute_y": [(270.0, 7.0), (75.0, 6.0), (105.0, 6.0)],
    "right_angle_bend": [(0.0, 6.0), (90.0, 6.0)],
    "bend_mixed_widths": [(0.0, 8.0), (160.0, 5.0)],
    "straight_joint": [(0.0, 6.0), (172.0, 6.0)],
}


@pytest.mark.parametrize("name", sorted(JUNCTIONS))
def test_junction_fill_covers_once(name: str) -> None:
    centre = (10.3, 20.7)
    arms = JUNCTIONS[name]
    nodes, edges = star(centre, arms)
    m = mesh_for(nodes, edges)
    tris = all_triangles(m)
    assert (signed_areas(tris) > 0).all()
    pts = sample_points(centre)
    count = coverage(tris, pts)
    assert count.max() == 1, "overlap"
    inside = in_union(pts, centre, arms, margin=0.02)
    assert (count[inside] == 1).all(), "hole"
    if name == "straight_joint":
        assert m.joints == 1 and m.junctions == 0
    else:
        assert m.junctions == 1
    assert m.setbacks_capped == 0
    assert m.triangles_dropped == 0


def tee(
    side_node: float | None = None, main_node: float | None = None, kink_deg: float = 0.0
) -> tuple[dict[str, tuple[float, float]], list[RoadEdge]]:
    """A T of two 8 m streets at (0, 0): the main street along x, the side street to the
    south. ``side_node`` and ``main_node``: a node that only splits the street (a mapped
    crosswalk) that far from the corner, on the side street and on both arms of the
    main street; beyond its node the side street turns by ``kink_deg``."""
    nodes = {"j": (0.0, 0.0), "w": (-80.0, 0.0), "e": (80.0, 0.0)}
    a = math.radians(-90.0 + kink_deg)
    edges = []
    if main_node is None:
        edges += [edge("west", "w", "j", [nodes["w"], nodes["j"]], width_m=8.0)]
        edges += [edge("east", "j", "e", [nodes["j"], nodes["e"]], width_m=8.0)]
    else:
        nodes |= {"mw": (-main_node, 0.0), "me": (main_node, 0.0)}
        edges += [edge("west", "w", "mw", [nodes["w"], nodes["mw"]], width_m=8.0)]
        edges += [edge("west1", "mw", "j", [nodes["mw"], nodes["j"]], width_m=8.0)]
        edges += [edge("east1", "j", "me", [nodes["j"], nodes["me"]], width_m=8.0)]
        edges += [edge("east", "me", "e", [nodes["me"], nodes["e"]], width_m=8.0)]
    if side_node is None:
        nodes["s"] = (0.0, -80.0)
        edges += [edge("side", "j", "s", [nodes["j"], nodes["s"]], width_m=8.0)]
    else:
        nodes["c"] = (0.0, -side_node)
        far = 80.0 - side_node
        nodes["s"] = (far * math.cos(a), -side_node + far * math.sin(a))
        edges += [edge("side1", "j", "c", [nodes["j"], nodes["c"]], width_m=8.0)]
        edges += [edge("side2", "c", "s", [nodes["c"], nodes["s"]], width_m=8.0)]
    return nodes, edges


def test_a_crosswalk_node_near_the_corner_does_not_shorten_the_set_back() -> None:
    # docs/spikes/112: a node 4 m from the corner made the side street's first edge
    # 4 m long, its ribbon was set back 1.8 m where 5.3 m was needed, and the ribbon end
    # lay inside the main carriageway. The street is measured through such nodes: the
    # road surface is the plain T's.
    plain = mesh_for(*tee())
    split = mesh_for(*tee(side_node=4.0, main_node=5.0))
    assert plain.setbacks_capped == 0 and split.setbacks_capped == 0
    assert split.junctions == 1 and split.joints == 3
    assert split.triangles_dropped == 0
    pts = sample_points((0.0, 0.0), half=20.0)
    want = coverage(all_triangles(plain), pts)
    got = coverage(all_triangles(split), pts)
    assert got.max() == 1, "overlap"
    assert np.array_equal(got, want), "not the plain T's carriageway"
    assert (signed_areas(all_triangles(split)) > 1e-4).all()


def test_a_bent_street_split_by_a_node_is_drawn_as_the_unsplit_street() -> None:
    # The side street turns at its crosswalk node, 10 or 25 degrees. The branch is
    # measured along the street, so the junction is the one the same street gets as a
    # single edge with a bend, wherever the node lies; near the end of the set-back
    # (5.3 m) no ribbon piece is left folded over the joint's mitre.
    pts = sample_points((0.0, 0.0), half=20.0)
    for kink in (10.0, 25.0):
        for at in (2.0, 4.0, 5.2, 5.3, 5.4, 7.0):
            nodes, edges = tee(side_node=at, kink_deg=kink)
            m = mesh_for(nodes, edges)
            tris = all_triangles(m)
            assert m.triangles_dropped == 0, (kink, at)
            assert m.setbacks_capped == 0, (kink, at)
            assert (signed_areas(tris) > 1e-4).all(), (kink, at)
            got = coverage(tris, pts)
            assert got.max() == 1, (kink, at)
            whole = [e for e in edges if not e.id.startswith("side")]
            bent = [nodes["j"], nodes["c"], nodes["s"]]
            whole += [edge("side", "j", "s", bent, width_m=8.0)]
            one = mesh_for({k: v for k, v in nodes.items() if k != "c"}, whole)
            # The same but for the ribbon piece at the bend itself (a few samples of
            # 0.14 m2), where the single edge has a mitre and the split street its end.
            differ = int((got != coverage(all_triangles(one), pts)).sum())
            assert differ <= 4, (kink, at, differ)


def test_a_short_block_still_caps_the_set_back() -> None:
    # Two real junctions 6 m apart: carriageways branch at both, so the cap of 45 % of
    # the block still keeps the two set-backs apart.
    nodes, edges = tee()
    nodes |= {"k": (0.0, -6.0), "x": (-80.0, -6.0)}
    edges = [e for e in edges if e.id != "side"]
    edges += [edge("block", "j", "k", [nodes["j"], nodes["k"]], width_m=8.0)]
    edges += [edge("side", "k", "s", [nodes["k"], nodes["s"]], width_m=8.0)]
    edges += [edge("branch", "k", "x", [nodes["k"], nodes["x"]], width_m=8.0)]
    m = mesh_for(nodes, edges)
    assert m.junctions == 2 and m.joints == 0
    assert m.setbacks_capped >= 2
    tris = all_triangles(m)
    assert (signed_areas(tris) > 0).all()
    # The block's ribbon is still there, between the two fills.
    assert coverage(tris, np.array([[0.3, -3.1]]))[0] >= 1


def _missing(m: RoadMeshes, lines: list[list[tuple[float, float]]], half: float) -> int:
    """Sample points well inside the width of a street (``half`` from one of the centre
    lines) that no road triangle covers."""
    pts = sample_points((30.0, 5.0), half=45.0)
    inside = np.zeros(pts.shape[0], dtype=bool)
    for line in lines:
        p = np.asarray(line)
        for a, b in itertools.pairwise(p):
            d = b - a
            t = np.clip(((pts - a) @ d) / float(d @ d), 0.0, 1.0)
            inside |= np.hypot(*(pts - (a + t[:, None] * d)).T) < half
    return int((inside & (coverage(all_triangles(m), pts) == 0)).sum())


def test_a_long_set_back_ends_where_the_street_bends() -> None:
    # A street leaves another at 12 degrees and bends away. Its kerb meets the other's
    # 20 m out, and a set-back that long drew the fill's straight edge inside the bend:
    # a strip of the carriageway was missing on its outside (docs/spikes/112, the dense
    # map). The set-back stops where the street has bent off the straight line.
    fork = [(0.0, 0.0)]
    for r in (6.0, 12.0, 18.0, 24.0, 30.0, 40.0, 80.0):
        a = math.radians(12.0 + 1.2 * r)
        fork.append((r * math.cos(a), r * math.sin(a)))
    nodes = {"j": (0.0, 0.0), "w": (-80.0, 0.0), "e": (80.0, 0.0), "f": fork[-1]}
    edges = [
        edge("west", "w", "j", [nodes["w"], nodes["j"]], width_m=8.0),
        edge("east", "j", "e", [nodes["j"], nodes["e"]], width_m=8.0),
        edge("fork", "j", "f", fork, width_m=8.0),
    ]
    m = mesh_for(nodes, edges)
    assert m.setbacks_capped >= 1
    lines = [[nodes["w"], nodes["e"]], fork]
    assert _missing(m, lines, half=3.4) == 0


def test_ribbon_width_lift_and_uvs() -> None:
    nodes = {"w": (10.0, 30.3), "e": (200.0, 30.3)}
    m = mesh_for(nodes, [edge("road", "w", "e", [nodes["w"], nodes["e"]], width_m=7.0)])
    assert list(m.tiles) == [12 * 24 + 12]
    t = m.tiles[12 * 24 + 12]
    assert np.allclose(np.abs(t.positions[:, 1] - 30.3), 3.5)
    assert np.allclose(t.positions[:, 2], GROUND + ROAD_LIFT_M)
    assert signed_areas(t.positions[t.triangles]).sum() == pytest.approx(190.0 * 7.0)
    left = t.positions[:, 1] > 30.3
    assert np.all(t.uvs[left, 0] == 0.0) and np.all(t.uvs[~left, 0] == 1.0)
    assert t.uvs[:, 1].min() == 0.0
    assert t.uvs[:, 1].max() == pytest.approx(190.0 / 7.0)
    assert (t.colors[:, 3] == 255).all()


def test_ribbon_follows_profile_heights() -> None:
    nodes = {"w": (10.0, 30.3), "e": (200.0, 30.3)}
    g = RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()),
        (edge("road", "w", "e", [nodes["w"], nodes["e"]]),),
    )
    axis = np.arange(-600.0, 601.0, 25.0)
    gx, _ = np.meshgrid(axis, axis)
    h = (100.0 + 0.1 * gx).astype(np.float32)
    res = grade_terrain(h, 25.0, (-600.0, -600.0), g)
    m = build_road_meshes(g, res, skirts=False)
    prof = res.profiles["road"]
    for t in m.tiles.values():
        expected = np.interp(t.positions[:, 0], prof.xy[:, 0], prof.z) + ROAD_LIFT_M
        assert np.abs(t.positions[:, 2] - expected).max() < 0.02


def _boundary_segments(m: RoadMeshes, axis: int, value: float, side: int) -> list[tuple[Any, ...]]:
    segs = []
    for t in m.tiles.values():
        b = tile_bounds(t.tile)
        lo = (b.min_x, b.min_y)[axis]
        hi = (b.max_x, b.max_y)[axis]
        if (side < 0 and hi != value) or (side > 0 and lo != value):
            continue
        for tri in t.triangles:
            p = t.positions[tri]
            for i in range(3):
                a, c = p[i], p[(i + 1) % 3]
                if a[axis] == value and c[axis] == value and not np.array_equal(a, c):
                    segs.append(tuple(sorted((tuple(a), tuple(c)))))
    return sorted(segs)


def test_tile_cuts_are_watertight() -> None:
    # A diagonal road through the tile corner at (0, 0) and a junction right next to it.
    nodes = {"sw": (-120.0, -90.0), "j": (3.0, 2.0), "ne": (130.0, 110.0), "n": (-20.0, 150.0)}
    edges = [
        edge("a", "sw", "j", [nodes["sw"], nodes["j"]]),
        edge("b", "j", "ne", [nodes["j"], nodes["ne"]], width_m=8.0),
        edge("c", "j", "n", [nodes["j"], (-5.0, 60.0), nodes["n"]]),
    ]
    tiled = mesh_for(nodes, edges)
    assert len(tiled.tiles) == 4
    for axis in (0, 1):
        west = _boundary_segments(tiled, axis, 0.0, -1)
        east = _boundary_segments(tiled, axis, 0.0, +1)
        assert west and west == east
    tris = all_triangles(tiled)
    assert (signed_areas(tris) > 0).all()
    whole = mesh_for(nodes, edges, tile_m=6000.0)
    assert len(whole.tiles) == 1
    assert signed_areas(tris).sum() == pytest.approx(signed_areas(all_triangles(whole)).sum())
    for t in tiled.tiles.values():
        b = tile_bounds(t.tile)
        assert t.positions[:, 0].min() >= b.min_x and t.positions[:, 0].max() <= b.max_x
        assert t.positions[:, 1].min() >= b.min_y and t.positions[:, 1].max() <= b.max_y


def test_extent_clips_ribbons() -> None:
    nodes = {"w": (-200.0, 10.0), "e": (300.0, 10.0)}
    m = mesh_for(nodes, [edge("road", "w", "e", [nodes["w"], nodes["e"]])], extent=(-250.0, 250.0))
    tris = all_triangles(m)
    assert tris[:, :, 0].max() == pytest.approx(250.0)
    assert signed_areas(tris).sum() == pytest.approx(450.0 * 6.0)


def test_bridges_and_tunnels_are_excluded() -> None:
    nodes = {"w": (-200.0, 10.0), "a": (-50.0, 10.0), "b": (50.0, 10.0), "e": (200.0, 10.0)}
    edges = [
        edge("west", "w", "a", [nodes["w"], nodes["a"]]),
        edge("bridge", "a", "b", [nodes["a"], nodes["b"]], bridge=True),
        edge("east", "b", "e", [nodes["b"], nodes["e"]], tunnel=True),
        edge("foot", "w", "e", [nodes["w"], (0.0, 50.0), nodes["e"]], mode="pedestrian"),
    ]
    m = mesh_for(nodes, edges)
    assert [e for e, _ in m.excluded] == ["east"]
    assert signed_areas(all_triangles(m)).sum() == pytest.approx(150.0 * 6.0)
    # The bridge is a slab in its own meshes: top on the deck profile, underside
    # DECK_DEPTH_M lower facing down, fascia between.
    deck = np.concatenate([d.positions[d.triangles] for d in m.decks.values()])
    areas = signed_areas(deck)
    assert areas[areas > 0].sum() == pytest.approx(100.0 * 6.0)
    assert -areas[areas < 0].sum() == pytest.approx(100.0 * 6.0)
    assert deck[:, :, 2].max() == pytest.approx(GROUND + ROAD_LIFT_M)
    assert deck[:, :, 2].min() == pytest.approx(GROUND + ROAD_LIFT_M - DECK_DEPTH_M)
    no_decks = mesh_for(nodes, edges, decks=False)
    assert [e for e, _ in no_decks.excluded] == ["bridge", "east"]
    assert not no_decks.decks


def test_converts_to_trimesh() -> None:
    nodes, edges = star((10.3, 20.7), JUNCTIONS["skewed_five_way"])
    m = mesh_for(nodes, edges)
    for t in m.tiles.values():
        b = tile_bounds(t.tile)
        origin = ((b.min_x + b.max_x) / 2, (b.min_y + b.max_y) / 2, GROUND)
        mesh = TriMesh(**t.trimesh_fields(origin))
        assert mesh.vertex_count == t.positions.shape[0]
        assert mesh.triangle_count == t.triangles.shape[0]
        lo, hi = mesh.bounds()
        assert lo[0] >= -125.0 and hi[0] <= 125.0
        assert lo[2] == pytest.approx(ROAD_LIFT_M)


def test_meshes_are_deterministic() -> None:
    nodes, edges = star((10.3, 20.7), JUNCTIONS["skewed_five_way"])
    a = mesh_for(nodes, edges)
    b = mesh_for(dict(reversed(list(nodes.items()))), list(reversed(edges)))
    assert list(a.tiles) == list(b.tiles)
    for k in a.tiles:
        ta, tb = a.tiles[k], b.tiles[k]
        assert np.array_equal(ta.positions, tb.positions)
        assert np.array_equal(ta.triangles, tb.triangles)
        assert np.array_equal(ta.colors, tb.colors)
        assert np.array_equal(ta.uvs, tb.uvs)
