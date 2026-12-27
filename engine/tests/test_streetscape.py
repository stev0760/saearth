"""Streetscape ground layer on synthetic streets (saearth.generate.streetscape, _stairs,
street_style, entrances, _doorpoint)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.generate import _stairs as st
from saearth.generate import streetscape as gss
from saearth.generate._doorpoint import door_point
from saearth.generate._facademesh import DoorSpot, _bay_grid, _edge_slots
from saearth.generate.building_preset import load_building_preset
from saearth.generate.entrances import Entrance, entrances_from_overpass, match_entrances
from saearth.generate.roads import build_road_meshes, grade_terrain, settle_ground_under_roads
from saearth.generate.street_style import (
    DEFAULT_STREET_STYLE,
    StreetStyleError,
    load_street_style,
    parse_street_style,
)
from saearth.generate.surfaces import Surface
from saearth.model.buildings import Building
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode, way_attributes

SPACING = 12.5
LO, HI = -200.0, 200.0
EXTENT = (LO, HI)
TILE = 200.0

STYLE = parse_street_style(
    """
street sidewalk residential main,minor width=1.5 kerb=0.15
street sidewalk commercial main,minor width=3.0 kerb=0.15
"""
)


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": "residential",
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


def ground(
    z: float = 100.0, slope_y: float = 0.0
) -> tuple[NDArray[np.float32], tuple[float, float]]:
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    _, gy = np.meshgrid(axis, axis)
    return (z + slope_y * gy).astype(np.float32), (LO, LO)


def street(extra: list[RoadEdge] | None = None, **kw: Any) -> RoadGraph:
    n = {"w": (-190.0, 0.0), "e": (190.0, 0.0), "fs": (20.0, -40.0), "fn": (20.0, 40.0)}
    edges = [edge("st", "w", "e", [n["w"], n["e"]], **kw)]
    return graph(n, edges + (extra or []))


def built(g: RoadGraph, h: NDArray[np.float32], origin: tuple[float, float]) -> tuple[Any, Any]:
    res = grade_terrain(h, SPACING, origin, g)
    res = settle_ground_under_roads(g, res)
    meshes = build_road_meshes(g, res, drape=True, extent=EXTENT, tile_m=TILE)
    return res, meshes


def run(g: RoadGraph, kinds: dict[str, str], **kw: Any) -> tuple[gss.Streetscape, Any, Any]:
    h, origin = ground(kw.pop("z", 100.0), kw.pop("slope_y", 0.0))
    res, meshes = built(g, h, origin)
    scape = gss.build_streetscape(
        g,
        meshes,
        res.heights,
        SPACING,
        origin,
        kw.pop("style", STYLE),
        kinds=kinds,
        extent=EXTENT,
        tile_m=TILE,
        **kw,
    )
    return scape, res, meshes


def faces(scape: gss.Streetscape, role: str) -> NDArray[np.float64]:
    k = scape.structures.look_names.index(role)
    out = [t.positions[t.triangles][t.face_looks == k] for t in scape.structures.tiles.values()]
    return np.concatenate(out) if out else np.zeros((0, 3, 3))


# --------------------------------------------------------------------------------------
# Style
# --------------------------------------------------------------------------------------


def test_style_parses_and_rejects() -> None:
    s = parse_street_style(
        "street sidewalk residential main,minor width=1.5 kerb=0.15\n"
        "street kind downtown groups=commercial\n"
        "street looks walk=paved\n"
        "street bank height=4.5\n"
        "bridge span main 30\n"
    )
    assert s.sidewalk("residential", "minor") is not None
    assert s.sidewalk("residential", "service") is None
    assert s.sidewalk("rural", "minor") is None
    assert [k.name for k in s.kinds] == ["downtown"]
    assert s.looks["walk"] == "paved" and s.bank_height_m == 4.5
    for bad in ("street looks nope=x", "street bank height=-1", "street fly x=1", "street"):
        with pytest.raises(StreetStyleError):
            parse_street_style(bad)


def test_regional_preset_has_street_lines_and_still_loads() -> None:
    style = load_street_style("ne-us-small-town")
    assert style.sidewalk("commercial", "main") is not None
    assert style.sidewalks and style.bank_height_m > 0
    load_building_preset("ne-us-small-town")  # skips the street lines


def test_regional_preset_moves_doors_over_five_metres_down() -> None:
    # The owner's decision of 2026-11-27: doors up to about 5 m over the ground get a
    # switchback stair, higher ones move down their wall (docs/spikes/38).
    style = load_street_style("ne-us-small-town")
    assert style.door_move_rise_m == 5.0
    assert style.door_flight_rise_m < style.door_move_rise_m <= style.door_long_rise_m


def test_surface_tag_picks_the_look() -> None:
    assert DEFAULT_STREET_STYLE.look_role("paving_stones") == "bricks"
    assert DEFAULT_STREET_STYLE.look_role("asphalt") == "asphalt"
    assert DEFAULT_STREET_STYLE.look_role(None) == "walk"
    assert DEFAULT_STREET_STYLE.width_of("footway", "sidewalk") == 1.6


def test_steps_tags_are_read() -> None:
    a = way_attributes({"highway": "steps", "step_count": "12", "handrail:left": "yes"})
    assert a.step_count == 12 and a.handrail == "left"
    b = way_attributes({"highway": "steps", "step_count": "many", "handrail": "no"})
    assert b.step_count is None and b.handrail == "no"
    c = way_attributes({"highway": "footway", "step_count": "3"})
    assert c.step_count is None and c.handrail is None


# --------------------------------------------------------------------------------------
# Stairs
# --------------------------------------------------------------------------------------


def slope_ground(grade: float, z0: float = 10.0) -> st.Ground:
    def g(x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
        return z0 + grade * np.asarray(x, dtype=np.float64)

    return g


def test_envelope_is_above_and_never_too_steep() -> None:
    s = np.linspace(0, 10, 101)
    z = np.where(s > 5, 3.0, 0.0)
    env = st.upper_envelope(s, z, 0.5)
    assert (env >= z - 1e-9).all()
    assert (np.abs(np.diff(env) / np.diff(s)) <= 0.5 + 1e-9).all()


def test_stair_on_a_steep_slope_has_equal_risers_above_the_ground() -> None:
    spec = st.StairSpec()
    g = slope_ground(0.4)
    plan = st.plan_stair(np.array([[0.0, 0.0], [10.0, 0.0]]), g, spec)
    assert plan.risers == 24  # 4 m at most 0.17 m a riser
    zs = [t.z for t in plan.treads]
    rises = np.diff([10.0, *zs])
    assert np.allclose(rises, rises[0]) and rises[0] <= spec.riser_m + 1e-9
    for t in plan.treads:
        mid = np.linspace(t.s0, t.s1, 5)
        assert (t.z >= g(mid, mid * 0) - 1e-6).all()
    # The collision ramp runs up through the nosings, as stock stairs collide.
    cz = plan.collision_z(plan.s)
    assert (np.diff(cz) >= -1e-9).all()
    assert plan.collision[0, 0] < 0.0 < plan.collision[-1, 0] + 1e-9


def test_gentle_ground_is_a_walk_and_a_pin_gives_steps_down() -> None:
    spec = st.StairSpec()
    flat = slope_ground(0.02)
    plan = st.plan_stair(np.array([[0.0, 0.0], [8.0, 0.0]]), flat, spec)
    assert plan.risers == 0 and plan.ramps
    # A stoop 0.6 m above the ground at the start: steps down, then the walk.
    pinned = st.plan_stair(
        np.array([[0.0, 0.0], [8.0, 0.0]]), slope_ground(0.0), spec, pins={0: 10.6}
    )
    assert pinned.risers == 4
    assert pinned.treads[0].z > pinned.treads[-1].z
    assert pinned.ramps and pinned.ramps[-1][1] == pytest.approx(pinned.s[-1])


def test_stair_runs_on_past_its_end_to_reach_the_ground() -> None:
    spec = st.StairSpec(extend_m=4.0)

    def cliff(x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
        x = np.asarray(x, dtype=np.float64)
        return np.where(x < 1.0, 12.0, 10.0)

    plan = st.plan_stair(np.array([[0.0, 0.0], [1.5, 0.0]]), cliff, spec)
    assert plan.extended_m[1] > 0.5
    assert plan.envelope[-1] - cliff(plan.xy[-1:, 0], plan.xy[-1:, 1])[0] < 0.05


# --------------------------------------------------------------------------------------
# Sidewalks, walks, steps on a synthetic street
# --------------------------------------------------------------------------------------


def test_residential_street_gets_kerbed_sidewalks_both_sides() -> None:
    g = street()
    scape, _res, meshes = run(g, {"st": "residential"})
    top = faces(scape, "sidewalk")
    assert top.shape[0] > 0
    ys = top[:, :, 1].ravel()
    assert (ys > 4.0).any() and (ys < -4.0).any()  # both sides of the 8.2 m road
    # The kerb stands 0.15 m over the road edge, in the collision, as pavement.
    tris = np.concatenate([t.positions[t.triangles] for t in scape.structures.collision.values()])
    surf = np.concatenate([t.surfaces for t in scape.structures.collision.values()])
    paved = tris[surf == int(Surface.PAVED)]
    edge_z = float(np.median(meshes.road_outline[:, :, 2]))
    kerb_top = paved[np.abs(paved[:, :, 1]).min(axis=1) < 4.2][:, :, 2].max()
    assert kerb_top - edge_z == pytest.approx(0.15, abs=0.02)
    assert scape.counts["sidewalk_m"] > 600


def test_kerbed_sidewalks_are_handed_on_as_lines() -> None:
    # The kit and the fuel pumps keep off the kerbed sidewalks (docs/spikes/38): the
    # layer carries their centre lines and half widths, over the drawn sidewalk.
    scape, _res, _ = run(street(), {"st": "residential"})
    assert scape.sidewalk_lines
    top = faces(scape, "sidewalk").mean(axis=1)[:, :2]
    from saearth.generate._propspace import SegmentIndex

    segs = [(*line[0], *line[1], half, k) for k, (line, half) in enumerate(scape.sidewalk_lines)]
    idx = SegmentIndex(segs, reach=20.0)
    assert (idx.clearance(top[:, 0], top[:, 1]) < 0.05).all()
    assert all(half == pytest.approx(0.75, abs=0.2) for _, half in scape.sidewalk_lines)


def test_rural_road_and_sidewalk_no_tag_get_none() -> None:
    scape, _, _ = run(street(), {"st": "rural"})
    assert faces(scape, "sidewalk").shape[0] == 0
    scape, _, _ = run(street(sidewalk="no"), {"st": "residential"})
    assert faces(scape, "sidewalk").shape[0] == 0
    assert scape.counts.get("sidewalk_m", 0) == 0


def test_walk_is_drawn_off_the_carriageway_and_ends_at_its_edge() -> None:
    cross = edge(
        "fw",
        "fs",
        "fn",
        [(20.0, -40.0), (20.0, 40.0)],
        highway="footway",
        mode="pedestrian",
        width_m=2.0,
    )
    scape, _, _ = run(street([cross]), {"st": "rural"})
    walk = faces(scape, "walk")
    assert walk.shape[0] > 0
    ys = walk[:, :, 1]
    assert not ((np.abs(ys) < 3.9).all(axis=1)).any()  # nothing on the 8.2 m carriageway
    assert np.abs(ys).min() < 4.3  # reaches the road edge
    assert scape.counts["walks_on_carriageway_m"] == pytest.approx(8.2, abs=1.0)
    # Walks are drawn only (the ground under them collides) and stop grass there.
    assert scape.walk_lines


def test_lone_path_with_no_surface_is_dirt_and_a_park_path_stays_paved() -> None:
    """A path with no surface tag alone in the woods is drawn as dirt (the rule a story
    course counts trail by, ``roadlook.LONE_TRAIL``); the same path with walks all round
    it (a park or a campus) keeps the paved walk look."""
    lone = edge(
        "trail", "ts", "tn", [(20.0, 10.0), (20.0, 60.0)], highway="path", mode="pedestrian"
    )
    nodes = {"w": (-190.0, 0.0), "e": (190.0, 0.0), "ts": (20.0, 10.0), "tn": (20.0, 60.0)}
    road = edge("st", "w", "e", [nodes["w"], nodes["e"]])
    scape, _, _ = run(graph(nodes, [road, lone]), {"st": "rural"})
    assert faces(scape, "dirt").shape[0] > 0
    assert faces(scape, "walk").shape[0] == 0
    assert scape.counts["walks_drawn_unpaved_m"] > 40
    walks = [
        edge(f"w{k}", f"ws{k}", f"wn{k}", [(x, 10.0), (x, 60.0)], highway="footway",
             mode="pedestrian")
        for k, x in enumerate((-40.0, -20.0, 0.0, 40.0, 60.0))
    ]  # fmt: skip
    for k, x in enumerate((-40.0, -20.0, 0.0, 40.0, 60.0)):
        nodes |= {f"ws{k}": (x, 10.0), f"wn{k}": (x, 60.0)}
    scape, _, _ = run(graph(nodes, [road, lone, *walks]), {"st": "rural"})
    assert faces(scape, "dirt").shape[0] == 0
    assert faces(scape, "walk").shape[0] > 0


def test_mapped_sidewalk_at_the_kerb_becomes_the_kerbed_sidewalk() -> None:
    side = edge(
        "sw",
        "a",
        "b",
        [(-150.0, 5.6), (150.0, 5.6)],
        highway="footway",
        mode="pedestrian",
        width_m=2.0,
        subclass="sidewalk",
    )
    n = {"w": (-190.0, 0.0), "e": (190.0, 0.0), "a": (-150.0, 5.6), "b": (150.0, 5.6)}
    g = graph(n, [edge("st", "w", "e", [n["w"], n["e"]]), side])
    scape, _, _ = run(g, {"st": "rural"})
    assert scape.counts["joined_m"] > 200
    top = faces(scape, "sidewalk")
    assert top[:, :, 1].max() == pytest.approx(4.1 + 2.6, abs=0.4)  # out to its outer edge
    assert scape.counts["walks_taken_by_sidewalks_m"] > 200


def test_steps_climb_the_slope_with_rails_and_stairs_collision() -> None:
    n = {"w": (-190.0, -150.0), "e": (190.0, -150.0), "a": (0.0, 20.0), "b": (0.0, 50.0)}
    steps = edge("s1", "a", "b", [n["a"], n["b"]], highway="steps", mode="pedestrian", width_m=2.0)
    g = graph(n, [edge("st", "w", "e", [n["w"], n["e"]]), steps])
    scape, _, _ = run(g, {"st": "rural"}, slope_y=0.2)
    (info,) = scape.stairs
    assert info.rise_m == pytest.approx(6.0, abs=0.3) and info.rails == 2
    assert info.risers >= 6.0 / 0.17
    surf = np.concatenate([t.surfaces for t in scape.structures.collision.values()])
    assert (surf == int(Surface.STAIRS)).sum() >= 2
    _s, z = scape.ped_z["s1"]
    assert z[-1] - z[0] == pytest.approx(6.0, abs=0.4)
    assert faces(scape, "rail").shape[0] > 0


def test_door_walk_reaches_the_sidewalk_with_steps_from_a_stoop() -> None:
    door = DoorSpot("b1", 30.0, 25.0, 0.0, -1.0, 100.5, 100.8, 1.0, 1.6, "stoop")
    scape, _, _ = run(street(), {"st": "residential"}, doors=[door])
    assert scape.counts["door_walks"] == 1 and scape.counts["door_walks_with_steps"] == 1
    walk = faces(scape, "walk")
    assert walk.shape[0] > 0 and walk[:, :, 1].min() < 6.5  # down to the sidewalk
    # A door far above the ground on its side gets nothing.
    high = DoorSpot("b2", -30.0, 25.0, 0.0, -1.0, 104.0, 104.3, 1.0, 1.6, "stoop")
    scape, _, _ = run(street(), {"st": "residential"}, doors=[high])
    assert scape.counts["doors_too_high"] == 1 and scape.counts["door_walks"] == 0


def test_streetscape_is_deterministic() -> None:
    a, _, _ = run(street(), {"st": "residential"})
    b, _, _ = run(street(), {"st": "residential"})
    assert a.counts == b.counts
    for k, t in a.structures.tiles.items():
        assert np.array_equal(t.positions, b.structures.tiles[k].positions)


# --------------------------------------------------------------------------------------
# Kinds, entrances and doors
# --------------------------------------------------------------------------------------


def house(bid: str, x0: float, y0: float, w: float = 10.0, d: float = 8.0, **kw: Any) -> Building:
    ring = np.array([[x0, y0], [x0 + w, y0], [x0 + w, y0 + d], [x0, y0 + d]], dtype=np.float64)
    return Building(
        bid, "building", ring, (), "house", "house", w * d, (x0 + w / 2, y0 + d / 2), **kw
    )


class FrontStub:
    def __init__(self, edge_id: str, direction: tuple[float, float]) -> None:
        self.edge_id = edge_id
        self.direction = direction


def test_street_kind_comes_from_the_buildings_that_front_it() -> None:
    g = street()
    bs = [house(f"h{k}", -100.0 + 20 * k, 10.0) for k in range(4)]
    fronts = {b.id: FrontStub("st", (0.0, -1.0)) for b in bs}
    kinds, bkinds = gss.street_kinds(
        g, bs, fronts, {"house": "residential"}, STYLE, lambda b: b.type_class
    )
    assert kinds["st"] == "residential" and bkinds["h0"] == "residential"
    kinds, _ = gss.street_kinds(g, bs[:1], {}, {"house": "residential"}, STYLE, lambda b: "x")
    assert kinds["st"] == "rural"


def test_entrances_are_matched_by_kind_and_distance() -> None:
    doc = {
        "elements": [
            {"type": "node", "id": 5, "lat": 1.0, "lon": 2.0, "tags": {"entrance": "main"}},
            {"type": "node", "id": 6, "lat": 1.0, "lon": 2.0, "tags": {"highway": "x"}},
        ]
    }
    import json

    assert list(entrances_from_overpass([json.dumps(doc).encode()])) == ["osm:node/5"]
    b = house("h", 0.0, 0.0)
    ents = [
        Entrance("osm:node/1", 5.0, -0.5, "service"),
        Entrance("osm:node/2", 10.4, 4.0, "main"),
        Entrance("osm:node/3", 5.0, 8.2, "emergency"),
        Entrance("osm:node/4", 50.0, 50.0, "yes"),
    ]
    m = match_entrances([b], ents)
    assert m.matched == {"h": "osm:node/2"}
    assert m.unmatched == ("osm:node/4",) and m.skipped == ("osm:node/3",)
    found = door_point(m.buildings[0], (0.0, -1.0))
    assert found is not None
    px, py, ux, uy = found
    assert (px, py) == pytest.approx((10.0, 4.0)) and (ux, uy) == pytest.approx((1.0, 0.0))
    # Without an entrance: the street side, where the ray from the centroid leaves.
    found = door_point(b, (0.0, -1.0))
    assert found is not None
    px, py, ux, uy = found
    assert (px, py) == pytest.approx((5.0, 0.0)) and (ux, uy) == (0.0, -1.0)


def test_door_bay_is_centred_on_the_door() -> None:
    grid, j = _bay_grid(12.0, 4, 7.0)
    assert (grid[j] + grid[j + 1]) / 2 == pytest.approx(7.0)
    assert grid[0] >= 0 and grid[-1] <= 12.0 + 1e-9
    plain, jm = _bay_grid(12.0, 4, None)
    assert plain == [0.0, 3.0, 6.0, 9.0, 12.0] and jm == 2
    assert _edge_slots(4, "door", True, True, 1) == ["upper", "door", "upper", "upper"]
    assert _edge_slots(4, "shop", True, False, 1) == ["shop"] * 4
    assert _edge_slots(3, "door", False, True, 0) == ["door", "upper", "upper"]


def test_door_facing_away_walks_to_the_nearest_sidewalk() -> None:
    """A door with nothing straight out (here it faces away from the street) takes a walk
    to the nearest sidewalk instead."""
    door = DoorSpot("b3", 60.0, 14.0, 0.0, 1.0, 100.0, 100.0, 0.0, 1.2, "none")
    scape, _, _ = run(street(), {"st": "residential"}, doors=[door])
    assert scape.counts["door_walks_to_nearest"] == 1
    assert scape.counts["door_walks"] == 1
    walk = faces(scape, "walk")
    assert walk[:, :, 1].min() < 7.0  # it reaches the sidewalk along the street


def test_high_door_gets_a_long_stair_with_rails() -> None:
    """Spike 26: a door 3.5 m over the ground gets a long stair down by rule."""
    import dataclasses

    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    high = DoorSpot("b2", -30.0, 25.0, 0.0, -1.0, 104.0, 104.3, 1.0, 1.6, "stoop")
    scape, _, _ = run(street(), {"st": "residential"}, doors=[high], style=style)
    assert scape.counts["door_long_stairs"] == 1 and scape.counts["doors_too_high"] == 0
    (h,) = scape.high_doors
    # 4.3 m is more than one storey (flight_rise 3 m): the stair switches back
    # (docs/spikes/30), no straight run climbs more than the limit.
    assert h.how == "switchback" and h.drop_m > 1.5
    (info,) = scape.stairs
    assert info.run_rise_m <= style.door_flight_rise_m + 0.25
    assert info.rails == 2 and info.rise_m >= h.drop_m - 0.3
    assert info.risers >= int(3.0 / 0.17)
    assert faces(scape, "rail").shape[0] > 0
    # Above the long-stair limit: nothing, and the reason is kept.
    style2 = dataclasses.replace(STYLE, door_long_rise_m=2.0)
    scape, _, _ = run(street(), {"st": "residential"}, doors=[high], style=style2)
    assert scape.counts["doors_too_high"] == 1
    assert scape.high_doors[0].how == "higher than doors long_rise"


def test_long_stair_turns_along_the_wall_near_the_kerb() -> None:
    """The straight run would reach the carriageway first: the stair turns."""
    import dataclasses

    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    high = DoorSpot("b2", -30.0, 9.0, 0.0, -1.0, 102.5, 102.8, 1.0, 1.6, "stoop")
    scape, _, _ = run(street(), {"st": "residential"}, doors=[high], style=style)
    (h,) = scape.high_doors
    assert h.how == "turned"
    assert scape.counts["door_long_stairs"] == 1


def test_shopfront_high_door_gets_no_stair_along_its_wall() -> None:
    """Spike 47, report 104: a stair along a shopfront runs across its windows. On a
    shopfront the turned and switchback layouts are not tried: the door is refused (the
    build moves it down its wall instead)."""
    import dataclasses

    from saearth.build.glue.streetglue import refused_high_doors

    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    high = DoorSpot("b2", -30.0, 9.0, 0.0, -1.0, 102.5, 102.8, 1.0, 1.6, "stoop")
    scape, _, _ = run(
        street(), {"st": "residential"}, doors=[high], style=style, shopfronts=frozenset({"b2"})
    )
    (h,) = scape.high_doors
    assert h.how not in ("turned", "switchback") and not scape.stairs
    assert refused_high_doors(scape) == frozenset({"b2"})


def test_long_stair_keeps_clear_of_another_door() -> None:
    """Spike 47: a stair along the wall never passes where another door is entered."""
    import dataclasses

    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    high = DoorSpot("b2", -30.0, 9.0, 0.0, -1.0, 102.5, 102.8, 1.0, 1.6, "stoop")
    # Doors of the neighbours 3 m either side on the same wall line, at the ground.
    left = DoorSpot("b1", -33.0, 9.0, 0.0, -1.0, 100.0, 100.0, 0.0, 1.2, "none")
    right = DoorSpot("b3", -27.0, 9.0, 0.0, -1.0, 100.0, 100.0, 0.0, 1.2, "none")
    scape, _, _ = run(street(), {"st": "residential"}, doors=[high, left, right], style=style)
    h = next(d for d in scape.high_doors if d.building == "b2")
    assert h.how not in ("turned", "switchback")
    assert not any(s.id == "door:b2" for s in scape.stairs)
    # One neighbour only: the stair turns the other way.
    scape, _, _ = run(street(), {"st": "residential"}, doors=[high, left], style=style)
    h = next(d for d in scape.high_doors if d.building == "b2")
    assert h.how == "turned"
    assert sum(1 for s in scape.stairs if s.id == "door:b2") == 1


def test_high_door_outcomes_match_the_full_door_walks() -> None:
    """The buildings stage's high-door pass (``high_door_outcomes``, nothing drawn)
    gives the high doors the full streetscape reports, and leaves the base as it was:
    the streetscape stage finishes the same base."""
    import dataclasses

    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    doors = [
        DoorSpot("b2", -30.0, 25.0, 0.0, -1.0, 104.0, 104.3, 1.0, 1.6, "stoop"),
        DoorSpot("b4", -30.0, 9.0, 0.0, -1.0, 102.5, 102.8, 1.0, 1.6, "stoop"),
        DoorSpot("b1", -33.0, 9.0, 0.0, -1.0, 100.0, 100.0, 0.0, 1.2, "none"),
        DoorSpot("b5", 40.0, 9.0, 0.0, -1.0, 102.5, 102.8, 1.0, 1.6, "stoop"),
        DoorSpot("b6", 70.0, 12.0, 0.0, -1.0, 100.4, 100.6, 0.5, 1.2, "porch"),
        DoorSpot("b3", 60.0, 14.0, 0.0, 1.0, 100.0, 100.0, 0.0, 1.2, "none"),
    ]
    g = street()
    h, origin = ground()
    res, meshes = built(g, h, origin)
    for shop in (frozenset(), frozenset({"b5"})):
        full = gss.build_streetscape(
            g,
            meshes,
            res.heights,
            SPACING,
            origin,
            style,
            kinds={"st": "residential"},
            extent=EXTENT,
            tile_m=TILE,
            doors=doors,
            shopfronts=shop,
        )
        base = gss.prepare_streetscape(
            g,
            meshes,
            res.heights,
            SPACING,
            origin,
            style,
            kinds={"st": "residential"},
            extent=EXTENT,
            tile_m=TILE,
        )
        high = gss.high_door_outcomes(base, doors, shop)
        assert high == full.high_doors and len(high) == 3
        again = gss.finish_streetscape(base, doors, shop)
        assert again.high_doors == full.high_doors and again.counts == full.counts
        assert all(
            np.array_equal(a[0], b[0]) and a[1] == b[1]
            for a, b in zip(again.walk_lines, full.walk_lines, strict=True)
        )
        for key, tile in full.structures.tiles.items():
            other = again.structures.tiles[key]
            assert np.array_equal(tile.positions, other.positions)
            assert np.array_equal(tile.face_looks, other.face_looks)
        with pytest.raises(ValueError):
            gss.finish_streetscape(base, doors, shop)


# --------------------------------------------------------------------------------------
# Triangle budgets (docs/spikes/27-performance-and-distance.md)
# --------------------------------------------------------------------------------------


def _footway(y: float) -> RoadEdge:
    return edge(
        "fw", "a", "b", [(-150.0, y), (150.0, y)], highway="footway", mode="pedestrian", width_m=2.0
    )


def test_straight_walk_on_flat_ground_is_a_few_long_pieces() -> None:
    n = {"w": (-190.0, 0.0), "e": (190.0, 0.0), "a": (-150.0, 60.0), "b": (150.0, 60.0)}
    g = graph(n, [edge("st", "w", "e", [n["w"], n["e"]]), _footway(60.0)])
    scape, _, _ = run(g, {"st": "rural"})
    walk = faces(scape, "walk")
    # 300 m on flat ground: a vertex at most every 25 m, two triangles a piece (the
    # drape on the 12.5 m grid made several times as many).
    assert 0 < walk.shape[0] <= 2 * (2 * 300 / gss.WALK_PIECE_M + 2)
    assert np.allclose(walk[:, :, 2], walk[0, 0, 2], atol=1e-6)


def test_walk_on_a_slope_stays_on_the_ground() -> None:
    n = {"w": (-190.0, -150.0), "e": (190.0, -150.0), "a": (-150.0, 60.0), "b": (150.0, 60.0)}
    g = graph(n, [edge("st", "w", "e", [n["w"], n["e"]]), _footway(60.0)])
    scape, _, _ = run(g, {"st": "rural"}, slope_y=0.1)
    walk = faces(scape, "walk")
    assert walk.shape[0] > 0
    pts = walk.reshape(-1, 3)
    expect = 100.0 + 0.1 * pts[:, 1] + STYLE.walk_lift_m
    assert np.abs(pts[:, 2] - expect).max() < gss.WALK_TOL_M + 0.01


def test_handrail_posts_and_rail_pieces_are_few() -> None:
    n = {"w": (-190.0, -150.0), "e": (190.0, -150.0), "a": (0.0, 20.0), "b": (0.0, 50.0)}
    steps = edge("s1", "a", "b", [n["a"], n["b"]], highway="steps", mode="pedestrian", width_m=2.0)
    g = graph(n, [edge("st", "w", "e", [n["w"], n["e"]]), steps])
    scape, _, _ = run(g, {"st": "rural"}, slope_y=0.2)
    rails = faces(scape, "rail")
    # Two rails along a 30 m flight: posts at most every RAIL_POST_M (8 triangles each),
    # rail pieces only where the ramp bends (6 each).
    posts = 2 * (30 / gss.RAIL_POST_M + 2)
    assert 0 < rails.shape[0] <= posts * 8 + 2 * 6 * 8


def test_kerbed_sidewalk_on_a_straight_street_is_long_pieces() -> None:
    scape, _, _ = run(street(), {"st": "residential"})
    tris = faces(scape, "kerb").shape[0] + faces(scape, "sidewalk").shape[0]
    # Two 380 m kerbs: top, kerb face and outer face per piece of at most 25 m (2
    # triangles each; halving gives pieces of 12.5 to 25 m) and the end faces.
    assert 0 < tris <= 2 * (2 * 380 / 25 + 2) * 6 + 8


# --------------------------------------------------------------------------------------
# Spike 30: walks end at the street, stairs switch back, forecourts, keep-outs
# --------------------------------------------------------------------------------------


def test_nearest_target_takes_its_first_metre_as_a_direction() -> None:
    """The long stairs passed their whole last leg as the direction: the walk jumped
    that far on, across the street (reports 80 to 85, 92)."""
    from saearth.generate._propspace import SegmentIndex

    idx = SegmentIndex([(-50.0, 5.0, 50.0, 5.0, 0.75, 0)], reach=30.0)
    start = np.array([0.0, 10.0])
    line = gss._nearest_target(start, np.array([0.0, -12.0]), 30.0, (idx,))
    assert line is not None
    assert np.hypot(*(line[1] - start)) <= 1.0 + 1e-9
    assert line[:, 1].min() >= 5.0  # never past the strip


def test_door_walks_and_stairs_never_reach_onto_the_carriageway() -> None:
    import dataclasses

    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    doors = [
        DoorSpot("b1", 30.0, 25.0, 0.0, -1.0, 100.5, 100.8, 1.0, 1.6, "stoop"),
        DoorSpot("b2", -30.0, 9.0, 0.0, -1.0, 102.5, 102.8, 1.0, 1.6, "stoop"),
        DoorSpot("b3", -70.0, 30.0, 0.0, -1.0, 106.0, 106.0, 0.0, 1.2, "none"),
    ]
    scape, _, meshes = run(street(), {"st": "residential"}, doors=doors, style=style)
    rep = gss.measure_crossings(scape.structures, meshes, scape.stairs, limit_m=3.0)
    assert rep.crossings == 0, rep.places
    assert rep.flights_over_limit == 0
    assert rep.rails_on_sidewalk == 0
    assert len(scape.keep_lines) >= 3


def test_high_door_stair_switches_back_with_level_landings() -> None:
    import dataclasses

    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    high = DoorSpot("b3", -70.0, 30.0, 0.0, -1.0, 106.0, 106.0, 0.0, 1.2, "none")
    scape, _, _ = run(street(), {"st": "residential"}, doors=[high], style=style)
    (h,) = scape.high_doors
    assert h.how == "switchback"
    (info,) = [s for s in scape.stairs if s.id == "door:b3"]
    assert info.rise_m == pytest.approx(6.0, abs=0.3)
    assert info.run_rise_m <= 3.0 + 0.25
    # With no flight limit the old straight stair comes back: the measure sees it.
    flat = dataclasses.replace(style, door_flight_rise_m=0.0)
    scape2, _, meshes2 = run(street(), {"st": "residential"}, doors=[high], style=flat)
    assert scape2.high_doors[0].how == "straight"
    rep = gss.measure_crossings(scape2.structures, meshes2, scape2.stairs, limit_m=3.0)
    assert rep.flights_over_limit == 1


def test_measure_finds_objects_and_walks_on_the_road() -> None:
    import dataclasses

    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    high = DoorSpot("b3", -70.0, 30.0, 0.0, -1.0, 106.0, 106.0, 0.0, 1.2, "none")
    scape, _, meshes = run(street(), {"st": "residential"}, doors=[high], style=style)
    step = faces(scape, "steps")
    on = step.mean(axis=1)[:1, :2]
    rep = gss.measure_crossings(
        scape.structures, meshes, objects={"trees": np.vstack([on, [[100.0, 100.0]]])}
    )
    assert rep.on_stairs == {"trees": 1}


def test_stair_keep_outs_drop_a_mapped_tree_on_the_stair() -> None:
    import dataclasses

    from saearth.build.glue import streetglue

    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    high = DoorSpot("b3", -70.0, 30.0, 0.0, -1.0, 106.0, 106.0, 0.0, 1.2, "none")
    scape, _, _ = run(street(), {"st": "residential"}, doors=[high], style=style)
    edges = streetglue.keep_edges(scape)
    assert edges and all(e.for_vehicles for e in edges)
    from saearth.generate._propspace import SegmentIndex

    segs = [
        (*a, *b, e.width_m / 2, k)
        for k, e in enumerate(edges)
        for a, b in zip(e.points[:-1], e.points[1:], strict=True)
    ]
    idx = SegmentIndex(segs, reach=20.0)
    on_stair = faces(scape, "steps").mean(axis=1)[:, :2]
    # Every tread is inside a keep-out: a tree there fails the carriageway test.
    clear = idx.clearance(on_stair[:, 0], on_stair[:, 1])
    # Inside, or at a turn a few centimetres past the mitre (props add 0.4 to 1.5 m).
    assert clear.max() < 0.3, (clear.max(), on_stair[np.argmax(clear)])
    obst = streetglue.keep_obstacles(scape)
    assert obst and all(r > 0.6 for _, _, r in obst)


def test_forecourt_cuts_the_sidewalk_and_is_paved() -> None:
    from saearth.generate import forecourts as fc

    g = street()
    h, origin = ground()
    _, meshes = built(g, h, origin)
    on = gss._road_samplers(meshes)[0]
    site = fc.ForecourtSite("p", "pay_n_spray", 0.0, 25.0, 180.0, building=None)
    (court,), _ = fc.plan_forecourts(
        [site],
        [fc.ForecourtRule("pay_n_spray", 10.0, 12.0, 6.0)],
        [],
        lambda x, y: np.isfinite(on.top(x, y)),
    )
    plain, _, _ = run(g, {"st": "residential"})
    scape, _, _ = run(g, {"st": "residential"}, forecourts=[court])
    assert scape.counts["kerb_cut_m"] > 4.0
    assert scape.counts["forecourts"] == 1
    from saearth.generate.roadride import surface_sampler

    xs = np.array([0.0, 30.0])
    ys = np.full(2, 5.0)
    cut = surface_sampler([faces(scape, "sidewalk")]).top(xs, ys)
    whole = surface_sampler([faces(plain, "sidewalk")]).top(xs, ys)
    assert np.isfinite(whole).all()  # a sidewalk both at the drive and away from it
    assert not np.isfinite(cut[0]) and np.isfinite(cut[1])  # cut under the driveway only
    asphalt = faces(scape, "asphalt")
    assert asphalt.shape[0] > 0 and asphalt[:, :, 1].min() < 6.0


def test_mapped_steps_ending_on_the_road_stop_at_the_kerb() -> None:
    """Mapped steps usually end on the road's centre line: the stair stops at the
    sidewalk or kerb, nothing is drawn on the carriageway (docs/spikes/30)."""
    n = {"w": (-190.0, 0.0), "e": (190.0, 0.0), "a": (40.0, 30.0), "b": (40.0, 0.0)}
    steps = edge("s1", "a", "b", [n["a"], n["b"]], highway="steps", mode="pedestrian", width_m=2.0)
    g = graph(n, [edge("st", "w", "e", [n["w"], n["e"]]), steps])
    scape, _, meshes = run(g, {"st": "residential"}, slope_y=0.2)
    rep = gss.measure_crossings(scape.structures, meshes, scape.stairs)
    assert rep.crossings == 0, rep.places
    assert any(s.id == "s1" for s in scape.stairs)


def test_switchback_landings_collide() -> None:
    """Seen in game (docs/spikes/30): the player walked off a switchback's first
    landing, which had no collision (the planner's raised ground hid it, and one quad
    twisted across the turn). Every landing stands on stairs collision."""
    import dataclasses

    from saearth.generate.roadride import surface_sampler

    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    high = DoorSpot("b3", -70.0, 30.0, 0.0, -1.0, 106.0, 106.0, 0.0, 1.2, "none")
    scape, _, _ = run(street(), {"st": "residential"}, doors=[high], style=style)
    assert scape.high_doors[0].how == "switchback"
    col = [
        t.positions[t.triangles][t.surfaces == int(Surface.STAIRS)]
        for t in scape.structures.collision.values()
    ]
    top = surface_sampler(col)
    # The landing between the two flights: where the stair's line turns back.
    (line, _half) = next(k for k in scape.keep_lines if np.hypot(*(k[0][0] - [-70.0, 30.0])) < 1)
    d = np.diff(line, axis=0)
    ang = np.degrees(np.arctan2(d[:, 1], d[:, 0]))
    bends = [i for i in range(1, len(ang)) if abs(ang[i] - ang[i - 1]) > 5]
    a, b = line[bends[1]], line[bends[2]]  # the level landing across the turn
    pts = a[None, :] + (b - a)[None, :] * np.linspace(0.1, 0.9, 9)[:, None]
    z = top.top(pts[:, 0], pts[:, 1])
    assert np.isfinite(z).all(), z
    assert (z > 102.0).all(), z  # half way down a 6 m stair, over 100 m ground


def test_a_zero_length_kerb_segment_is_passed_over() -> None:
    """Two kerb points at the same place: the sidewalk skips that piece (the batched
    lookups must not choke on it) and draws the rest as without it."""
    g = street()
    h, origin = ground()
    res, meshes = built(g, h, origin)
    outline = np.asarray(meshes.road_outline)
    k = outline.shape[0] // 2
    dup = np.repeat(outline[k : k + 1, :1], 2, axis=1)  # (1, 2, 3): start to start

    class Meshes:
        road_outline = np.concatenate([outline[:k], dup, outline[k:]])

        def __getattr__(self, name: str) -> Any:
            return getattr(meshes, name)

    plain = gss.build_streetscape(
        g,
        meshes,
        res.heights,
        SPACING,
        origin,
        STYLE,
        kinds={"st": "residential"},
        extent=EXTENT,
        tile_m=TILE,
    )
    odd = gss.build_streetscape(
        g,
        Meshes(),
        res.heights,
        SPACING,
        origin,
        STYLE,
        kinds={"st": "residential"},
        extent=EXTENT,
        tile_m=TILE,
    )
    assert odd.counts["sidewalk_m"] == pytest.approx(plain.counts["sidewalk_m"], abs=1.0)
    assert odd.counts["sidewalk_m"] > 0


# --------------------------------------------------------------------------------------
# Sidewalks keep off the carriageway (docs/spikes/112)
# --------------------------------------------------------------------------------------


def on_road_m2(
    scape: gss.Streetscape, meshes: Any, centre: tuple[float, float], half: float = 40.0
) -> tuple[float, NDArray[np.bool_], NDArray[np.float64]]:
    """(area of raised sidewalk or kerb lying 0.3 m or more inside the drawn
    carriageway, which sample points carry sidewalk, the sample points): the measure of
    docs/spikes/112, on a 0.1 m grid."""
    from saearth.generate.roadride import surface_sampler

    step = 0.1
    axis = np.arange(-half, half, step) + 0.013
    gx, gy = np.meshgrid(axis + centre[0], axis + centre[1])
    x, y = gx.ravel(), gy.ravel()
    carriage, _ = gss._road_samplers(meshes)
    walk = surface_sampler([np.concatenate([faces(scape, "sidewalk"), faces(scape, "kerb")])])
    on = np.isfinite(walk.top(x, y))
    deep = on & np.isfinite(carriage.top(x, y))
    for k in range(8):
        a = k * np.pi / 4
        deep &= np.isfinite(carriage.top(x + 0.3 * np.cos(a), y + 0.3 * np.sin(a)))
    return float(deep.sum()) * step * step, on, np.column_stack([x, y])


def test_sidewalk_at_a_t_with_crosswalk_nodes_keeps_off_the_carriageway() -> None:
    # A plain T whose three streets are each split by a mapped crosswalk a few metres
    # from the corner (the footways are in the graph): 2.5 m2 of raised sidewalk lay in
    # the side street's mouth before.
    n = {"w": (-150.0, 0.0), "e": (150.0, 0.0), "j": (0.0, 0.0), "s": (0.0, -150.0)}
    n |= {"c": (0.0, -4.0), "mw": (-5.0, 0.0), "me": (5.0, 0.0)}
    n |= {"cw": (-12.0, -4.0), "ce": (12.0, -4.0)}
    edges = [
        edge("west", "w", "mw", [n["w"], n["mw"]]),
        edge("west1", "mw", "j", [n["mw"], n["j"]]),
        edge("east1", "j", "me", [n["j"], n["me"]]),
        edge("east", "me", "e", [n["me"], n["e"]]),
        edge("side1", "j", "c", [n["j"], n["c"]]),
        edge("side2", "c", "s", [n["c"], n["s"]]),
        edge("x1", "cw", "c", [n["cw"], n["c"]], highway="footway", mode="pedestrian"),
        edge("x2", "c", "ce", [n["c"], n["ce"]], highway="footway", mode="pedestrian"),
    ]
    g = graph(n, edges)
    scape, _res, meshes = run(g, {e.id: "residential" for e in edges})
    assert meshes.setbacks_capped == 0
    bad, on, pts = on_road_m2(scape, meshes, (0.0, 0.0))
    assert bad == 0.0
    # Both corners of the mouth carry sidewalk right up to the corner: nothing was cut
    # short to get there.
    for cx in (-4.1, 4.1):
        near = np.hypot(pts[:, 0] - (cx + np.sign(cx) * 0.8), pts[:, 1] + 4.9) < 0.4
        assert on[near].all()
    # And the mouth itself is clear road.
    mouth = (np.abs(pts[:, 0]) < 3.9) & (pts[:, 1] > -30.0) & (pts[:, 1] < 3.9)
    assert not on[mouth].any()


def test_sidewalk_between_two_streets_at_an_acute_angle_keeps_off_both() -> None:
    # A street leaves the main street at 20 degrees and bends back towards it: the
    # sidewalk in the wedge kept its full width to the tip and 1.75 m2 of it lay on the
    # other carriageway (the single width per run, docs/spikes/112). No short edge is
    # involved, so only the guard covers it.
    import math

    pts = [(0.0, 0.0)]
    for r in (15.0, 30.0, 60.0, 150.0):
        a = math.radians(20.0) - 0.3 * r / 150.0
        pts.append((r * math.cos(a), r * math.sin(a)))
    n = {"w": (-150.0, 0.0), "j": (0.0, 0.0), "e": (150.0, 0.0), "f": pts[-1]}
    edges = [
        edge("west", "w", "j", [n["w"], n["j"]]),
        edge("east", "j", "e", [n["j"], n["e"]]),
        edge("fork", "j", "f", pts),
    ]
    g = graph(n, edges)
    scape, _res, meshes = run(g, {e.id: "residential" for e in edges})
    bad, on, grid = on_road_m2(scape, meshes, (30.0, 0.0))
    assert bad == 0.0
    # The wedge still has its sidewalks where there is room for them.
    assert on[(np.hypot(grid[:, 0] - 60.0, grid[:, 1] - 5.0) < 0.4)].all()


class _HalfPlane:
    """A ground whose carriageway is everything below a line (y < y0 + slope * x)."""

    def __init__(self, y0: float, slope: float = 0.0) -> None:
        self.y0, self.slope = y0, slope

    def on_carriage(self, x: Any, y: Any) -> Any:
        return np.asarray(y) < self.y0 + self.slope * np.asarray(x)


def _kerb(length: float, width: float) -> tuple[Any, Any, Any]:
    """A straight kerb along x from 0, the sidewalk on its right (y < 0)."""
    pts = np.array([[0.0, 0.0, 10.0], [length, 0.0, 10.0]])
    return pts, np.array([[0.0, -1.0], [0.0, -1.0]]), np.full(2, width)


def test_guard_leaves_a_clear_run_as_it_is() -> None:
    run_ = _kerb(30.0, 1.5)
    (parts,) = gss._off_the_road(_HalfPlane(-1.6), [run_])  # type: ignore[arg-type]
    assert len(parts) == 1
    for got, want in zip(parts[0], run_, strict=True):
        assert np.array_equal(got, want)


def test_guard_narrows_a_run_and_ends_it_where_no_kerb_fits() -> None:
    # Another carriageway closes in on the kerb: 4 m off at x = 0, on it at x = 20.
    (parts,) = gss._off_the_road(_HalfPlane(-4.0, 0.2), [_kerb(30.0, 1.5)])  # type: ignore[arg-type]
    assert len(parts) == 1
    pts, off, widths = parts[0]
    assert pts[0, 0] == 0.0 and widths[0] == 1.5
    # Never on the other carriageway, at any point of the strip's outer edge.
    outer = pts[:, :2] + off * widths[:, None]
    gap = outer[:, 1] - (-4.0 + 0.2 * outer[:, 0])
    assert (gap > 0.0).all()
    # Narrower and narrower, never under a kerb stone, ended before the carriageway.
    assert (np.diff(widths) <= 1e-9).all()
    assert widths[-1] >= gss.KERB_STONE_M - 1e-9 and widths[-1] < 0.8
    assert 15.0 < pts[-1, 0] < 19.0
    # Full width for as long as it fits (the other road is 1.8 m off at x = 11).
    assert widths[pts[:, 0] < 10.5].min() == 1.5


def test_guard_holds_a_corner_whose_mitre_reaches_a_carriageway() -> None:
    # A kerb that turns sharply towards its sidewalk side: the mitred corner stands
    # twice the width out. With a carriageway 2 m off the corner, the corner is pulled
    # in short of it and the rest of the run keeps its width.
    pts = np.array([[0.0, 0.0, 10.0], [20.0, 0.0, 10.0], [8.0, -20.0, 10.0]])
    from saearth.generate.bridges import offsets

    off = offsets(pts, closed=False)
    reach = float(np.hypot(*off[1])) * 1.5
    corner = pts[1, :2] + off[1] * 1.5
    assert reach > 2.5

    class Disc:
        def on_carriage(self, x: Any, y: Any) -> Any:
            return np.hypot(np.asarray(x) - corner[0], np.asarray(y) - corner[1]) < 0.6

    (parts,) = gss._off_the_road(Disc(), [(pts, off, np.full(3, 1.5))])  # type: ignore[arg-type]
    assert len(parts) == 1
    p, o, w = parts[0]
    at = int(np.flatnonzero((p[:, :2] == pts[1, :2]).all(axis=1))[0])
    assert w[at] < 1.5
    outer = p[:, :2] + o * w[:, None]
    assert (np.hypot(outer[:, 0] - corner[0], outer[:, 1] - corner[1]) >= 0.6).all()
    assert w[0] == 1.5 and w[-1] == 1.5


def test_kerb_faces_are_cut_at_corners_and_each_keeps_its_width() -> None:
    # A wide sidewalk along one street, a cut corner, a narrow one along the next.
    xy = np.array([[0.0, 0.0], [30.0, 0.0], [60.0, 0.0], [61.0, -1.0], [61.0, -40.0]])
    shift, found = gss._faces(xy, ring=False)
    assert shift == 0 and found == [(0, 2), (2, 3), (3, 4)]
    assert gss._face_widths([3.0, 0.3, 1.5], [60.0, 1.4, 39.0]) == [3.0, 1.5, 1.5]
    assert gss._face_widths([3.0, 3.0], [60.0, 39.0]) == [3.0, 3.0]
    # A run of short pieces only has one width.
    assert gss._face_widths([3.0, 0.3, 1.5], [1.0, 1.0, 1.0]) == [1.5, 1.5, 1.5]
    # A block's whole outline starts at one of its corners.
    square = np.array([[5.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0], [0.0, 0.0], [5.0, 0.0]])
    shift, found = gss._faces(square, ring=True)
    assert shift == 1 and found == [(0, 1), (1, 2), (2, 3), (3, 5)]


def test_sidewalk_follows_the_kerb_line_past_a_narrow_street_straight_on() -> None:
    # A wide street turns west at a junction and a lane without sidewalks carries
    # straight on. The junction's fill runs along the wide street's kerb line until the
    # lane's own kerb meets it, 17 m on; that edge is nearest the lane, but it is the
    # wide street's kerb, and its sidewalk goes on along it to the lane's mouth.
    n = {"j": (0.0, 0.0), "s": (0.0, -150.0), "w": (-150.0, 0.0), "n": (26.0, 147.7)}
    edges = [
        edge("south", "s", "j", [n["s"], n["j"]], width_m=9.9),
        edge("west", "w", "j", [n["w"], n["j"]], width_m=9.9),
        edge("lane", "j", "n", [n["j"], n["n"]], width_m=4.0, highway="service"),
    ]
    g = graph(n, edges)
    scape, _res, meshes = run(g, {"south": "residential", "west": "residential", "lane": "rural"})
    bad, on, pts = on_road_m2(scape, meshes, (0.0, 0.0))
    assert bad == 0.0
    carriage, _ = gss._road_samplers(meshes)
    # The fill's east edge is the south street's kerb line carried on (x = 4.95)...
    ys = np.arange(1.0, 12.0, 1.0)
    assert np.isfinite(carriage.top(np.full(ys.size, 4.7), ys)).all()
    # ... and the sidewalk is there beside it, where the lane alone would have none.
    for y in ys:
        assert on[np.hypot(pts[:, 0] - 5.7, pts[:, 1] - y) < 0.3].all(), y
    # The lane beyond its mouth has none.
    assert not on[np.hypot(pts[:, 0] - 8.6, pts[:, 1] - 30.0) < 0.5].any()
