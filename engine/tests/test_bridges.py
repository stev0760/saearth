"""Bridge and roadside structures on synthetic decks (saearth.generate.bridges)."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.generate import bridges as gb
from saearth.generate.gradesep import plan_grade_separations
from saearth.generate.roads import (
    DECK_DEPTH_M,
    build_road_meshes,
    grade_terrain,
    settle_ground_under_roads,
)
from saearth.generate.surfaces import Surface
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

SPACING = 12.5
LO, HI = -400.0, 400.0
EXTENT = (LO, HI)
TILE = 200.0


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": "primary",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 8.2,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    base.update(kw)
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), **base)


def graph(nodes: dict[str, tuple[float, float]], edges: list[RoadEdge]) -> RoadGraph:
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(edges))


def flat(z: float = 100.0) -> tuple[NDArray[np.float32], tuple[float, float]]:
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    gx, _ = np.meshgrid(axis, axis)
    return np.full(gx.shape, z, dtype=np.float32), (LO, LO)


def overpass(deck_half: float = 40.0) -> RoadGraph:
    """A north-south primary road with a deck over an east-west road at y = 0."""
    n = {
        "s": (0.0, -380.0),
        "ds": (0.0, -deck_half),
        "dn": (0.0, deck_half),
        "n": (0.0, 380.0),
        "w": (-380.0, 0.0),
        "e": (380.0, 0.0),
    }
    return graph(
        n,
        [
            edge("up_s", "s", "ds", [n["s"], n["ds"]]),
            edge("deck", "ds", "dn", [n["ds"], n["dn"]], bridge=True, layer=1),
            edge("up_n", "dn", "n", [n["dn"], n["n"]]),
            edge("low", "w", "e", [n["w"], n["e"]], highway="residential"),
        ],
    )


def built(g0: RoadGraph, **kw: Any) -> tuple[RoadGraph, Any, Any, gb.Structures]:
    h, origin = flat()
    g, plan = plan_grade_separations(g0)
    res = grade_terrain(h, SPACING, origin, g, separations=plan.separations)
    res = settle_ground_under_roads(g, res)
    meshes = build_road_meshes(g, res, drape=True, extent=EXTENT, tile_m=TILE)
    st = gb.build_structures(g, res, meshes, extent=EXTENT, tile_m=TILE, **kw)
    return g, res, meshes, st


def all_collision(st: gb.Structures) -> tuple[NDArray[np.float64], NDArray[np.uint8]]:
    tris = [t.positions[t.triangles] for t in st.collision.values()]
    surf = [t.surfaces for t in st.collision.values()]
    return np.concatenate(tris), np.concatenate(surf)


def all_render(st: gb.Structures) -> tuple[NDArray[np.float64], NDArray[np.uint8]]:
    tris = [t.positions[t.triangles] for t in st.tiles.values()]
    looks = [t.face_looks for t in st.tiles.values()]
    return np.concatenate(tris), np.concatenate(looks)


def test_road_mesh_exports_the_deck_and_road_outlines() -> None:
    _, _, meshes, _ = built(overpass())
    deck = meshes.deck_outline
    assert deck.shape[0] > 0 and deck.shape[1:] == (2, 3)
    # The deck's outer edges are its two long sides, |x| = half its width, 80 m each.
    assert np.allclose(np.abs(deck[:, :, 0]), 4.1, atol=1e-6)
    length = np.hypot(*(deck[:, 1, :2] - deck[:, 0, :2]).T).sum()
    assert length == pytest.approx(160.0, abs=0.5)
    assert meshes.road_outline.shape[0] > 0
    assert len(meshes.deck_outline_looks) == deck.shape[0]


def test_parapets_stand_outside_the_carriageway_and_collide() -> None:
    _, res, _, st = built(overpass())
    assert st.parapet_m == pytest.approx(160.0, abs=0.5)
    tris, looks = all_render(st)
    barrier = tris[looks == gb.LOOK_INDEX["barrier"]]
    # Nothing of the parapet stands inside the drawn carriageway (8.2 m wide).
    assert np.abs(barrier[:, :, 0]).min() >= 4.1 - 1e-6
    deck_top = float(res.profiles["deck"].z.max()) + gb.LIFT_M
    assert barrier[:, :, 2].max() == pytest.approx(deck_top + 0.9, abs=0.05)
    col, surf = all_collision(st)
    # The parapet's inner face is in the collision at the deck edge.
    inner = col[(np.abs(np.abs(col[:, :, 0]) - 4.1) < 1e-6).sum(axis=1) >= 2]
    assert inner.shape[0] > 0
    assert set(surf.tolist()) <= {int(Surface.BUILDING), int(Surface.RAIL)}


def test_piers_keep_clear_of_the_road_beneath_and_reach_the_ground() -> None:
    _, _, _, st = built(overpass(deck_half=45.0))
    assert st.piers, "a 90 m deck needs piers"
    for p in st.piers:
        # The lower road runs along y = 0, 8.2 m wide; the cap is 1.4 m wide.
        assert abs(p.y) >= 4.1 + gb.DEFAULT_STYLE.clear_m + 0.7 - 1e-6
        assert p.foot <= 100.0 - 0.4
        assert p.top - p.foot >= gb.DEFAULT_STYLE.min_height_m


def test_abutments_close_both_deck_ends() -> None:
    _, _, _, st = built(overpass())
    assert st.abutments == 2


def test_no_zero_area_collision_faces() -> None:
    _, _, _, st = built(overpass(deck_half=45.0))
    col, _ = all_collision(st)
    area = np.linalg.norm(np.cross(col[:, 1] - col[:, 0], col[:, 2] - col[:, 0]), axis=1) / 2
    assert area.min() > 1e-6


def test_guardrails_lead_into_the_parapets_on_the_approaches() -> None:
    _, _, _, st = built(overpass())
    assert st.guardrail_by_rule["approach"] > 0
    tris, looks = all_render(st)
    rail = tris[looks == gb.LOOK_INDEX["guardrail"]]
    ys = rail[:, :, 1]
    # On the approaches, beyond the deck ends, within the approach length.
    assert (np.abs(ys) >= 40.0 - 1.5).all()
    assert (np.abs(ys) <= 40.0 + gb.DEFAULT_STYLE.approach_m + 8.0).all()
    # Drawn on both sides, collided once.
    col, _ = all_collision(st)
    col_rail = col[(np.abs(np.abs(col[:, :, 0]) - (4.1 + 0.6)) < 1e-3).all(axis=1)]
    assert rail.shape[0] == 2 * col_rail.shape[0]


def test_structures_are_deterministic() -> None:
    _, _, _, a = built(overpass(deck_half=45.0))
    _, _, _, b = built(overpass(deck_half=45.0))
    assert sorted(a.tiles) == sorted(b.tiles)
    for key in a.tiles:
        assert np.array_equal(a.tiles[key].positions, b.tiles[key].positions)
        assert np.array_equal(a.tiles[key].face_looks, b.tiles[key].face_looks)
    assert a.piers == b.piers


def divided(gap_m: float) -> RoadGraph:
    """Two one-way motorway carriageways, centres 8.2 + gap_m apart, opposite ways."""
    half = (8.2 + gap_m) / 2
    n = {"a0": (-380.0, half), "a1": (380.0, half), "b0": (380.0, -half), "b1": (-380.0, -half)}
    kw: dict[str, Any] = {
        "highway": "motorway",
        "oneway": True,
        "lanes_forward": 2,
        "lanes_backward": 0,
        "divided": True,
    }
    return graph(
        n,
        [
            edge("east", "b1", "b0", [n["b1"], n["b0"]], **kw),
            edge("west", "a1", "a0", [n["a1"], n["a0"]], **kw),
        ],
    )


def test_narrow_median_gets_guardrails_on_both_inner_edges() -> None:
    _, _, _, st = built(divided(5.5))
    assert st.guardrail_by_rule["median"] > 1000.0
    tris, looks = all_render(st)
    rail = tris[looks == gb.LOOK_INDEX["guardrail"]]
    ys = np.abs(rail[:, :, 1])
    # On the inner edges (|y| = gap/2 - offset), never on the outer ones.
    assert ys.max() < (8.2 + 5.5) / 2
    assert ys.min() > 0.0


def test_median_stays_open_near_the_map_edge_for_the_turn_round() -> None:
    # The map edge's turn-round crossover (mapedge.trim_paths) crosses the median within
    # median_edge_open_m of the edge: no rail there, rails further in as before.
    _, _, _, st = built(divided(5.5))
    tris, looks = all_render(st)
    xs = np.abs(tris[looks == gb.LOOK_INDEX["guardrail"]][:, :, 0])
    assert xs.max() <= HI - gb.DEFAULT_STYLE.median_edge_open_m + 2.0
    shut = replace(gb.DEFAULT_STYLE, median_edge_open_m=0.0)
    _, _, _, st0 = built(divided(5.5), style=shut)
    tris0, looks0 = all_render(st0)
    xs0 = np.abs(tris0[looks0 == gb.LOOK_INDEX["guardrail"]][:, :, 0])
    assert xs0.max() > HI - 40.0


def test_wide_median_gets_no_guardrail() -> None:
    _, _, _, st = built(divided(20.0))
    assert st.guardrail_by_rule.get("median", 0.0) == 0.0


def test_rail_bridge_gets_a_walkable_deck_with_piers() -> None:
    h, origin = flat()
    g = graph(
        {"a": (-300.0, 300.0), "b": (300.0, 300.0)},
        [edge("r", "a", "b", [(-300, 300), (300, 300)])],
    )
    res = grade_terrain(h, SPACING, origin, g)
    meshes = build_road_meshes(g, res, drape=True, extent=EXTENT, tile_m=TILE)
    pts = tuple((x, 0.0, 109.0) for x in np.linspace(-60.0, 60.0, 13))
    rb = gb.RailBridge("bed1", pts, 3.6)
    st = gb.build_structures(
        g, res, meshes, rail_bridges=(rb,), extent=EXTENT, tile_m=TILE, guardrails=False
    )
    assert st.rail_decks == 1
    col, surf = all_collision(st)
    top = col[surf == int(Surface.RAIL)]
    assert top.shape[0] > 0
    assert top[:, :, 2].max() == pytest.approx(109.0 - 0.05, abs=1e-6)
    assert [p for p in st.piers if p.bridge == "rail:bed1"]


def test_long_span_with_no_room_for_a_pier_is_noted() -> None:
    # A 90 m deck over a road as wide as the deck is long: no pier fits anywhere.
    n = {
        "s": (0.0, -380.0),
        "ds": (0.0, -45.0),
        "dn": (0.0, 45.0),
        "n": (0.0, 380.0),
        "w": (-380.0, 0.0),
        "e": (380.0, 0.0),
    }
    g0 = graph(
        n,
        [
            edge("up_s", "s", "ds", [n["s"], n["ds"]]),
            edge("deck", "ds", "dn", [n["ds"], n["dn"]], bridge=True, layer=1),
            edge("up_n", "dn", "n", [n["dn"], n["n"]]),
            edge("low", "w", "e", [n["w"], n["e"]], highway="residential", width_m=40.0),
        ],
    )
    _, _, _, st = built(g0)
    assert any(note.kind == "long_span" for note in st.notes)


def test_style_from_preset_lines() -> None:
    text = "\n".join(
        [
            "region x",
            "facade a wall=w",
            "bridge parapet motorway kind=steel height=1.2",
            "bridge span main 20",
            "bridge piers clear=2.5",
            "bridge guardrail median_max=12 median_groups=motorway,main",
            "bridge looks guardrail=my_rail",
        ]
    )
    st = gb.parse_structure_style(text)
    assert st.parapet("motorway") == gb.ParapetStyle("steel", 1.2, 0.5)
    assert st.span("main") == 20.0
    assert st.clear_m == 2.5
    assert st.median_max_m == 12.0
    assert st.median_groups == frozenset({"motorway", "main"})
    assert st.looks["guardrail"] == "my_rail"
    with pytest.raises(gb.StyleError):
        gb.parse_structure_style("bridge piers nonsense=1")
    with pytest.raises(gb.StyleError):
        gb.parse_structure_style("bridge parapet main kind=glass")


def test_the_regional_preset_parses_for_both_stages() -> None:
    from saearth.generate.building_preset import load_building_preset

    preset = load_building_preset()
    assert preset.region
    style = gb.load_structure_style(preset.region)
    assert style.parapet("motorway").height_m > style.parapet("minor").height_m


def test_deck_depth_is_the_fascia_depth() -> None:
    _, res, _, st = built(overpass())
    tris, looks = all_render(st)
    concrete = tris[looks == gb.LOOK_INDEX["concrete"]]
    deck_top = float(res.profiles["deck"].z.min()) + gb.LIFT_M
    # Parapet fascia never hangs below the deck's own underside over the road beneath.
    near = (np.abs(concrete[:, :, 1]) < 10.0).all(axis=1)
    assert concrete[near][:, :, 2].min() >= deck_top - DECK_DEPTH_M - 1e-6


def test_footway_beside_a_deck_becomes_its_sidewalk() -> None:
    g0 = overpass(deck_half=45.0)
    foot = edge(
        "walk",
        "f0",
        "f1",
        [(7.0, -45.0), (7.0, 45.0)],
        highway="footway",
        mode="pedestrian",
        width_m=2.0,
        bridge=True,
        layer=1,
        lanes_forward=0,
        lanes_backward=0,
    )
    nodes = {n.id: (n.x, n.y) for n in g0.nodes} | {"f0": (7.0, -45.0), "f1": (7.0, 45.0)}
    _, res, _, st = built(graph(nodes, [*g0.edges, foot]))
    assert st.walkways == 1
    col, surf = all_collision(st)
    walk = col[surf == int(Surface.PAVED)]
    # From the parapet's outer face (4.1 + 0.45) to the footway's outer edge (8 m), at
    # the deck's height.
    assert walk[:, :, 0].min() == pytest.approx(4.55, abs=0.05)
    assert walk[:, :, 0].max() == pytest.approx(8.0, abs=0.05)
    deck_top = float(res.profiles["deck"].z.max()) + gb.LIFT_M
    assert walk[:, :, 2].max() == pytest.approx(deck_top, abs=0.05)


def test_footway_across_a_deck_is_a_crossing_not_a_footbridge() -> None:
    # docs/spikes/54, fault 5: a short footway tagged bridge=yes across a road deck was
    # drawn as a free footbridge whose railings stood across the lanes.
    g0 = overpass(deck_half=45.0)

    def foot(x0: float, x1: float) -> RoadEdge:
        return edge(
            "walk",
            "f0",
            "f1",
            [(x0, 10.0), (x1, 10.0)],
            highway="footway",
            mode="pedestrian",
            width_m=2.0,
            bridge=True,
            layer=1,
            lanes_forward=0,
            lanes_backward=0,
        )

    for x0, x1, drawn in ((-6.0, 6.0, 0), (-25.0, 25.0, 1)):
        nodes = {n.id: (n.x, n.y) for n in g0.nodes} | {"f0": (x0, 10.0), "f1": (x1, 10.0)}
        _, _, _, st = built(graph(nodes, [*g0.edges, foot(x0, x1)]))
        assert st.walkways == drawn
        assert st.deck_crossings == 1 - drawn
        if not drawn:
            # No railing (steel) anywhere over the deck.
            tris, looks = all_render(st)
            steel = tris[looks == gb.LOOK_INDEX["steel"]]
            assert not ((np.abs(steel[:, :, 0]) < 4.0).all(axis=1)).any()


def test_lamps_stand_on_the_parapets_of_long_decks() -> None:
    style = gb.parse_structure_style("bridge lamps model=lamp spacing=30 min_length=50")
    _, _, _, st = built(overpass(deck_half=45.0), style=style)
    assert st.lamp_model == "lamp"
    assert len(st.lamps) == 3
    sides = {round(lamp.x, 3) for lamp in st.lamps}
    assert sides == {4.325, -4.325}
    for lamp in st.lamps:
        # Facing away from the road: +x of the model points outward.
        assert math.cos(math.radians(lamp.heading_deg)) * lamp.x > 0
    _, _, _, none = built(overpass(deck_half=20.0), style=style)
    assert not none.lamps


def test_a_lamp_stands_with_its_foot_on_the_parapet_not_its_origin() -> None:
    lamp = gb.Lamp("b", 0.0, 0.0, 12.0, 0.0)
    # A stock lamp whose origin is 4.5 m above its lowest vertex.
    assert gb.lamp_origin_z(lamp, {"footprint": {"z_min": -4.5}}) == 16.5
    assert gb.lamp_origin_z(lamp, {"footprint": {"z_min": 0.0}}) == 12.0
    assert gb.lamp_origin_z(lamp, {}) == 12.0


def test_an_edge_split_on_one_side_only_is_still_shared() -> None:
    from saearth.generate._roadmesh import _split_shared

    # One piece's edge from (0,0) to (10,0); the neighbour cut it at x = 4 and runs back.
    a = np.array([[0.0, 0.0, 1.0], [10.0, 0.0, 1.0], [4.0, 0.0, 1.0], [0.0, 5.0, 1.0]])
    b = np.array([[10.0, 0.0, 1.0], [4.0, 0.0, 1.0], [0.0, 0.0, 1.0], [10.0, 5.0, 1.0]])
    assert _split_shared(a, b).tolist() == [True, True, True, False]


def test_guardrail_mouth_probe_finds_a_side_street() -> None:
    """The east edge of a north-south road, segments 2 m long; a street 8.2 m wide leaves
    it to the east at y = 0. Segments within ``MOUTH_CLEAR_M`` of the street's surface
    along the edge are a mouth (no drop or median rail there, the owner's report 73);
    the rest are not (docs/spikes/22-junction-mouths.md)."""
    from saearth.generate.roadride import surface_sampler

    ys = np.arange(-60.0, 60.0 + 1e-9, 2.0)
    a = np.column_stack([np.full(ys.size - 1, 4.1), ys[:-1], np.zeros(ys.size - 1)])
    b = np.column_stack([np.full(ys.size - 1, 4.1), ys[1:], np.zeros(ys.size - 1)])
    segs = np.stack([a, b], axis=1)
    nrm = np.tile(np.array([1.0, 0.0]), (segs.shape[0], 1))
    x0, x1, y0, y1 = 4.1, 60.0, -4.1, 4.1
    street = np.array(
        [
            [[x0, y0, 0.2], [x1, y0, 0.2], [x1, y1, 0.2]],
            [[x0, y0, 0.2], [x1, y1, 0.2], [x0, y1, 0.2]],
        ]
    )
    mouth = gb._at_mouths(segs, nrm, surface_sampler([street]), 0.6 + 1.2)
    mid = (a[:, 1] + b[:, 1]) / 2
    assert mouth[np.abs(mid) < 4.1 + gb.MOUTH_CLEAR_M - 1.0].all()
    assert not mouth[np.abs(mid) > 4.1 + gb.MOUTH_CLEAR_M + 1.0].any()


def test_guardrail_opens_where_a_forecourt_driveway_meets_the_road() -> None:
    """Spike 47, report 106: a driveway paved by the forecourt step (not road surface)
    meets the east edge of a road at y in -3..3; the rail opens there as at a side road
    and stays shut elsewhere."""
    ys = np.arange(-60.0, 60.0 + 1e-9, 2.0)
    a = np.column_stack([np.full(ys.size - 1, 4.1), ys[:-1], np.zeros(ys.size - 1)])
    b = np.column_stack([np.full(ys.size - 1, 4.1), ys[1:], np.zeros(ys.size - 1)])
    segs = np.stack([a, b], axis=1)
    nrm = np.tile(np.array([1.0, 0.0]), (segs.shape[0], 1))
    drive = np.array([[3.8, -3.0], [16.0, -3.0], [16.0, 3.0], [3.8, 3.0]])
    opened = gb._at_openings(segs, nrm, [drive], 0.6 + 1.2)
    mid = (a[:, 1] + b[:, 1]) / 2
    assert opened[np.abs(mid) < 3.0 + gb.MOUTH_CLEAR_M - 1.0].all()
    assert not opened[np.abs(mid) > 3.0 + gb.MOUTH_CLEAR_M + 1.0].any()
    # Far from any ring nothing opens; no rings, nothing.
    assert not gb._at_openings(segs, nrm, [drive + 500.0], 1.8).any()
    assert not gb._at_openings(segs, nrm, [], 1.8).any()
