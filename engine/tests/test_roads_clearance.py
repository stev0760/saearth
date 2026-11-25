"""The road surface always sits on top of the terrain mesh (12.5 m grid)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.generate.roads import (
    SKIRT_DEPTH_M,
    GradeResult,
    RoadMeshes,
    build_road_meshes,
    grade_terrain,
    surface_clearance,
    terrain_height,
)
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

SPACING = 12.5
LO, HI = -400.0, 400.0
CLEARANCE = 0.05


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


def terrain(kind: str) -> NDArray[np.float32]:
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    noise = 1.2 * np.sin(gx / 17.0 + 0.3) * np.cos(gy / 13.0) + 0.6 * np.sin(gx / 5.3 + gy / 7.1)
    if kind == "slope":
        z = 150.0 + 0.12 * gx
    elif kind == "crossfall":
        z = 150.0 + 0.30 * gy
    else:
        z = 150.0 + 0.10 * gx - 0.15 * gy
    out: NDArray[np.float32] = (z + noise).astype(np.float32)
    return out


def winding(
    y0: float, name: str, n: int = 40, **kw: Any
) -> tuple[dict[str, tuple[float, float]], list[RoadEdge]]:
    pts = [(-300.0 + 600.0 * i / n, y0 + 25.0 * math.sin(i / 4.0)) for i in range(n + 1)]
    nodes = {f"{name}w": pts[0], f"{name}e": pts[-1]}
    return nodes, [edge(name, f"{name}w", f"{name}e", pts, **kw)]


def scene(kind: str) -> RoadGraph:
    if kind == "junction":
        nodes = {
            "j": (6.1, -3.7),
            "e": (300.0, 10.0),
            "w": (-300.0, -20.0),
            "n": (40.0, 300.0),
            "s": (-30.0, -300.0),
        }
        es = [
            edge(
                "east",
                "j",
                "e",
                [nodes["j"], (120.0, 30.0), nodes["e"]],
                highway="primary",
                width_m=8.0,
            ),
            edge(
                "west",
                "w",
                "j",
                [nodes["w"], (-120.0, -40.0), nodes["j"]],
                highway="primary",
                width_m=8.0,
            ),
            edge("north", "j", "n", [nodes["j"], (20.0, 150.0), nodes["n"]]),
            edge("south", "s", "j", [nodes["s"], (-10.0, -150.0), nodes["j"]], width_m=5.0),
        ]
    else:
        nodes, es = winding(3.3, "road", highway="tertiary", width_m=7.0)
        n2, e2 = winding(90.0, "lane", width_m=4.0)
        nodes.update(n2)
        es += e2
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(es))


def run(kind: str, clearance: float | None) -> tuple[GradeResult, RoadMeshes, RoadGraph]:
    g = scene("junction" if kind == "junction" else kind)
    h = terrain(kind)
    res = grade_terrain(h, SPACING, (LO, LO), g, road_clearance_m=clearance)
    return res, build_road_meshes(g, res), g


@pytest.mark.parametrize("kind", ["slope", "crossfall", "junction"])
def test_road_never_below_terrain(kind: str) -> None:
    before, before_mesh, _ = run(kind, None)
    gap_before = surface_clearance(before, before_mesh, density=6)
    assert (gap_before < 0).mean() > 0.01  # the problem exists without the option

    after, mesh, _ = run(kind, CLEARANCE)
    gap = surface_clearance(after, mesh, density=6)
    assert gap.size == gap_before.size
    assert gap.min() >= CLEARANCE - 1e-4
    # And the road does not float far above the ground it sank.
    assert np.percentile(gap, 50) < 0.6
    assert after.max_sink_m > 0 and after.sunk_cells > 0
    # Sinking only lowers.
    assert (after.heights <= before.heights + 1e-4).all()


def test_ground_away_from_roads_is_not_sunk() -> None:
    before, _, _ = run("crossfall", None)
    after, _, _ = run("crossfall", CLEARANCE)
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    far = (axis > 160.0) & (axis < 380.0)  # rows well north of both roads
    assert np.array_equal(after.heights[far], before.heights[far])


@pytest.mark.parametrize("kind", ["slope", "crossfall", "junction"])
def test_skirts_reach_into_the_ground(kind: str) -> None:
    res, mesh, _ = run(kind, CLEARANCE)
    assert mesh.skirt_triangles > 0
    checked = 0
    for tile in mesh.tiles.values():
        tri = tile.positions[tile.triangles]
        a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
        area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
        for t in tri[np.abs(area) < 1e-9]:
            xy = np.unique(np.round(t[:, :2], 9), axis=0)
            if xy.shape[0] != 2:
                continue
            bottom = t[:, 2].min()
            s = np.linspace(0.0, 1.0, 25)
            pts = xy[0] + s[:, None] * (xy[1] - xy[0])
            ground = terrain_height(res.heights, SPACING, (LO, LO), pts[:, 0], pts[:, 1])
            assert (ground >= bottom + SKIRT_DEPTH_M - 1e-3).all()
            checked += 1
    assert checked > 50


def test_surface_faces_up_with_skirts() -> None:
    _, mesh, _ = run("slope", CLEARANCE)
    for tile in mesh.tiles.values():
        tri = tile.positions[tile.triangles]
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        vertical = np.abs(n[:, 2]) < 1e-9 * np.maximum(np.linalg.norm(n, axis=1), 1)
        assert (n[~vertical, 2] > 0).all()  # surface faces up


def test_bridge_deck_counts_and_ground_under_it_stays() -> None:
    def valley() -> NDArray[np.float32]:
        axis = np.arange(LO, HI + SPACING / 2, SPACING)
        gx, _ = np.meshgrid(axis, axis)
        out: NDArray[np.float32] = (150.0 - 30.0 * np.exp(-((gx / 60.0) ** 2))).astype(np.float32)
        return out

    nodes = {"w": (-300.0, 4.0), "a": (-90.0, 4.0), "b": (90.0, 4.0), "e": (300.0, 4.0)}
    es = [
        edge("west", "w", "a", [nodes["w"], nodes["a"]]),
        edge("bridge", "a", "b", [nodes["a"], nodes["b"]], bridge=True, layer=1),
        edge("east", "b", "e", [nodes["b"], nodes["e"]]),
    ]
    g = RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(es))
    h = valley()
    plain = grade_terrain(h, SPACING, (LO, LO), g)
    res = grade_terrain(h, SPACING, (LO, LO), g, road_clearance_m=CLEARANCE)
    mesh = build_road_meshes(g, res)
    assert mesh.decks
    assert surface_clearance(res, mesh, decks=True).min() >= CLEARANCE - 1e-4
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    mid = np.ix_(np.abs(axis - 4.0) < 20.0, np.abs(axis) < 50.0)
    assert np.array_equal(res.heights[mid], plain.heights[mid])


def test_clearance_is_deterministic() -> None:
    a, ma, _ = run("junction", CLEARANCE)
    b, mb, _ = run("junction", CLEARANCE)
    assert np.array_equal(a.heights, b.heights)
    assert list(ma.tiles) == list(mb.tiles)
    for k in ma.tiles:
        assert np.array_equal(ma.tiles[k].positions, mb.tiles[k].positions)
        assert np.array_equal(ma.tiles[k].triangles, mb.tiles[k].triangles)


def test_above_only_sink_is_exact_and_digs_no_ditches() -> None:
    from saearth.generate._roadgrade import GridSpec
    from saearth.generate._roadmesh import surface_pieces, surface_triangles
    from saearth.generate._roadsink import sink

    g = scene("junction")
    h = terrain("mixed")
    res = grade_terrain(h, SPACING, (LO, LO), g)
    hh = np.asarray(res.heights, dtype=np.float64) + 0.5  # ground 0.5 m above the bed
    pieces, _ = surface_pieces(g, res, lift=0.04, decks=True)
    tris = surface_triangles(pieces)
    spec = GridSpec(SPACING, LO, LO, hh.shape[0], hh.shape[1])
    every = sink(hh, spec, tris, CLEARANCE)
    above = sink(hh, spec, tris, CLEARANCE, spread="above")
    assert (above <= hh + 1e-12).all()
    lattice = np.array([(i, j, 4 - i - j) for i in range(5) for j in range(5 - i)]) / 4.0
    pts = np.einsum("kv,tvd->tkd", lattice, tris).reshape(-1, 3)
    t = terrain_height(above, SPACING, (LO, LO), pts[:, 0], pts[:, 1])
    assert (pts[:, 2] - t >= CLEARANCE - 1e-6).all()
    # Ground that already lies below the whole road surface is never dug.
    low = hh < tris[:, :, 2].min() - CLEARANCE - 1e-3
    assert (above[low] == hh[low]).all()
    assert np.count_nonzero(above != hh) < np.count_nonzero(every != hh)


def test_above_only_sink_moves_only_the_high_corner() -> None:
    from saearth.generate._roadgrade import GridSpec
    from saearth.generate._roadsink import sink

    spec = GridSpec(10.0, 0.0, 0.0, 3, 3)
    h = np.zeros((3, 3))
    h[1, 1] = 5.0  # one high corner in the middle
    # A small road triangle near the south-west corner of the first cell, at z 0.5.
    tris = np.array([[[1.0, 0.5, 0.5], [3.0, 0.5, 0.5], [3.0, 2.0, 0.5]]])
    out = sink(h, spec, tris, 0.1, spread="above")
    moved = np.argwhere(out != h)
    assert [tuple(m) for m in moved] == [(1, 1)]
    assert 0.0 < h[1, 1] - out[1, 1] < 5.0
