"""Road signs, street names and exit text (docs/spikes/35-road-signs-and-names.md).
Synthetic data only; invented names."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from saearth.generate import roadsigns as grs
from saearth.generate.kit_space import KitSpace
from saearth.generate.roadsign_rules import (
    RoadSignRules,
    RoadSignRulesError,
    load_roadsign_rules,
    parse_roadsign_rules,
)
from saearth.generate.signtext import (
    apply_game_rotation,
    centred,
    sign_rotation,
    stock_line,
    stock_lines,
)
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

BASE = """
roadsign traffic side=right
roadsign place setback=0.45 back=2.0 bottom=2.1 band=0.55 clear=0.25 edge=40 tries=0,2,4,7
roadsign control fallback=give_way major=primary,secondary,tertiary minor=residential all_way=mapped
roadsign kinds control=yes oneway=yes dead_end=yes rail=yes crossing=yes warn=no
roadsign caps total=100 per_tile=40 names=10 text=5
roadsign dead_end min_length=40 classes=residential
roadsign crossing classes=primary values=marked
roadsign rail ahead=40
roadsign face stop shape=octagon size=0.75x0.75
roadsign face give_way shape=triangle_down size=0.9x0.8 border=200,30,30
roadsign face no_entry shape=disc size=0.7x0.7 board=200,30,30 symbol=bar
roadsign face one_way_r shape=rect size=0.9x0.3 symbol=arrow back=one_way_l
roadsign face one_way_l shape=rect size=0.9x0.3 symbol=arrow
roadsign face dead_end shape=rect size=0.6x0.6 symbol=tee
roadsign face crossing shape=rect size=0.6x0.6 symbol=triangle
roadsign face rail_ahead shape=disc size=0.75x0.75
roadsign face crossbuck shape=crossbuck size=1.2x1.2
roadsign names mount=post classes=primary,residential blade=1.0x0.22 height=2.6
roadsign exit classes=motorway,trunk,primary ahead=80 size=4.4x2.2 exit_word=EXIT
"""


def edge(
    eid: str,
    a: str,
    b: str,
    pts: Sequence[tuple[float, float]],
    highway: str = "residential",
    width: float = 7.0,
    oneway: bool = False,
    name: str | None = None,
    speed: float = 40.0,
) -> RoadEdge:
    return RoadEdge(
        id=eid,
        start=a,
        end=b,
        points=tuple(pts),
        highway=highway,
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=0 if oneway else 1,
        width_m=width,
        width_source="default",
        oneway=oneway,
        speed_kmh=speed,
        name=name,
        source_id=eid.split("#")[0],
    )


def tee_graph(minor_oneway: bool = False) -> RoadGraph:
    """A primary road west-east through J; a residential street south from J."""
    nodes = (
        RoadNode("W", -300.0, 0.0),
        RoadNode("J", 0.0, 0.0),
        RoadNode("E", 300.0, 0.0),
        RoadNode("S", 0.0, -200.0),
    )
    edges = (
        edge("osm:way/1#0", "W", "J", [(-300, 0), (0, 0)], "primary", 10.0, name="Fable Road"),
        edge("osm:way/1#1", "J", "E", [(0, 0), (300, 0)], "primary", 10.0, name="Fable Road"),
        edge("osm:way/2#0", "S", "J", [(0, -200), (0, 0)], oneway=minor_oneway, name="Quill Lane"),
    )
    return RoadGraph(nodes, edges)


def space_for(graph: RoadGraph) -> grs.SignSpace:
    ks = KitSpace.build(graph=graph, buildings=(), water=None, extent=(-3000.0, 3000.0))
    return grs.SignSpace(ks, 0.55, 0.25)


def rules(extra: str = "") -> RoadSignRules:
    return parse_roadsign_rules((BASE, "base"), (extra, "preset"))


# --------------------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------------------


def test_preset_line_replaces_only_its_keys() -> None:
    r = rules("roadsign face give_way label=YIELD\nroadsign traffic side=left")
    assert r.faces["give_way"].label == "YIELD"
    assert r.faces["give_way"].shape == "triangle_down"  # kept from the default
    assert r.faces["give_way"].border == (200, 30, 30)
    assert not r.right_hand
    with pytest.raises(RoadSignRulesError):
        rules("roadsign face x shape=star")
    with pytest.raises(RoadSignRulesError):
        rules("roadsign face y back=missing")
    with pytest.raises(RoadSignRulesError):
        rules("roadsign traffic side=middle")


def test_shipped_rules_parse_and_are_names_only() -> None:
    r = load_roadsign_rules("ne-us-small-town")
    assert r.get("control", "fallback", "") == "stop"
    assert r.right_hand
    neutral = load_roadsign_rules(None)
    assert neutral.get("control", "fallback", "") == "give_way"
    from saearth.generate.roadsign_rules import default_rules_path

    text = default_rules_path().read_text(encoding="utf-8")
    assert ".dff" not in text and ".txd" not in text


# --------------------------------------------------------------------------------------
# Stock text
# --------------------------------------------------------------------------------------


def test_stock_line_refuses_what_the_font_lacks() -> None:
    assert stock_line("Brightwater") == ("Brightwater", None)
    assert stock_line("Old Mill Road") == ("Old_Mill_Road", None)
    assert stock_line("Nordstraße")[0] is None  # never stripped to ASCII
    assert stock_line("A, B")[0] is None
    line, why = stock_line("Upper Bramblewood Road")
    assert line is None and why is not None and "16" in why
    assert stock_line("Upper Bramble Road", {"Road": "Rd"})[0] == "Upper_Bramble_Rd"
    assert stock_line("   ")[0] is None
    assert centred("EXIT_9") == "_____EXIT_9"
    lines, why = stock_lines(["EXIT 9", "Brightwater"])
    assert lines is not None and len(lines) == 2 and why is None
    assert stock_lines(["a", "b", "c", "d", "e"])[0] is None


@pytest.mark.parametrize("deg", [0, 37, 90, 145, 180, 233, 270, 321])
def test_sign_rotation_faces_the_direction_upright_not_mirrored(deg: int) -> None:
    ux, uy = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    rot = sign_rotation(ux, uy)
    n = apply_game_rotation(rot, (0.0, 0.0, 1.0))
    up = apply_game_rotation(rot, (0.0, 1.0, 0.0))
    right = apply_game_rotation(rot, (1.0, 0.0, 0.0))
    assert n == pytest.approx((ux, uy, 0.0), abs=1e-9)
    assert up == pytest.approx((0.0, 0.0, 1.0), abs=1e-9)
    # The viewer looks along -u; their right is right(-u) = (-uy, ux).
    assert right == pytest.approx((-uy, ux, 0.0), abs=1e-9)


def test_stock_rotation_example_is_the_same_form() -> None:
    # The stock (0, -90, -90): a face towards -x.
    assert sign_rotation(-1.0, 0.0) == pytest.approx((0.0, -90.0, -90.0))


# --------------------------------------------------------------------------------------
# Placement
# --------------------------------------------------------------------------------------


def plan(graph: RoadGraph, extra: str = "", **kw: Any) -> grs.RoadSignPlan:
    inputs = grs.SignInputs(graph, space_for(graph), **kw)
    return grs.plan_road_signs(inputs, rules(extra), (-3000.0, 3000.0))


def test_fallback_control_on_the_minor_approach_driving_side_facing_traffic() -> None:
    sp = plan(tee_graph())
    ctl = [p for p in sp.posts if p.kind == "control"]
    assert len(ctl) == 1
    p = ctl[0]
    assert p.face == "give_way" and p.source == "rule"
    # Traffic comes up from the south (travel +y); its right side is +x.
    assert p.x > 3.5 and p.y < -5.0
    # The face looks back down the street, towards the arriving traffic (-y).
    assert p.face_normal == pytest.approx((0.0, -1.0), abs=1e-6)
    # Model +y turned by the heading lands on the face normal.
    h = math.radians(p.heading)
    assert (-math.sin(h), math.cos(h)) == pytest.approx(p.face_normal, abs=1e-6)


def test_left_hand_traffic_mirrors_the_side() -> None:
    sp = plan(tee_graph(), "roadsign traffic side=left")
    p = next(q for q in sp.posts if q.kind == "control")
    assert p.x < -3.5


def test_signals_and_mapped_signs() -> None:
    sp = plan(tee_graph(), lit=frozenset({"J"}))
    assert not [p for p in sp.posts if p.kind == "control"]
    stop = grs.PointIn("osm:node/9", 0.5, -12.0, {"highway": "stop"})
    sp = plan(tee_graph(), stops=[stop])
    ctl = [p for p in sp.posts if p.kind == "control"]
    assert len(ctl) == 1 and ctl[0].face == "stop" and ctl[0].source == "mapped"
    allway = grs.PointIn("osm:node/9", 0.5, -12.0, {"highway": "stop", "stop": "all"})
    sp = plan(tee_graph(), stops=[allway])
    assert len([p for p in sp.posts if p.kind == "control"]) == 3


def test_posts_keep_out_of_carriageways_and_measure_zero() -> None:
    g = tee_graph()
    inputs = grs.SignInputs(g, space_for(g))
    sp = grs.plan_road_signs(inputs, rules(), (-3000.0, 3000.0))
    assert sp.posts
    assert grs.measure(sp.posts, inputs.space.space, (), 0.55) == {}
    for p in sp.posts:
        for e in g.edges:
            pts = np.asarray(e.points)
            # Distance to the axis-aligned centre lines of this synthetic graph.
            if pts[0, 1] == pts[1, 1]:
                d = abs(p.y - pts[0, 1]) if min(pts[:, 0]) <= p.x <= max(pts[:, 0]) else 99
            else:
                d = abs(p.x - pts[0, 0]) if min(pts[:, 1]) <= p.y <= max(pts[:, 1]) else 99
            assert d >= e.width_m / 2 + 0.25


def test_oneway_entry_and_no_entry() -> None:
    # The minor street runs one way from J to the south dead end... make it a through
    # street: S is joined to a second road so that both ends are junctions.
    g = tee_graph()
    nodes = (*g.nodes, RoadNode("SW", -300.0, -200.0), RoadNode("SE", 300.0, -200.0))
    edges = (
        g.edges[0],
        g.edges[1],
        edge("osm:way/2#0", "J", "S", [(0, 0), (0, -200)], oneway=True, name="Quill Lane"),
        edge("osm:way/3#0", "SW", "S", [(-300, -200), (0, -200)], "primary", 10.0),
        edge("osm:way/3#1", "S", "SE", [(0, -200), (300, -200)], "primary", 10.0),
    )
    sp = plan(RoadGraph(nodes, edges))
    faces = sorted(p.face for p in sp.posts if p.kind == "oneway")
    assert faces == ["no_entry", "one_way_r"]
    noent = next(p for p in sp.posts if p.face == "no_entry")
    # At S, facing a driver who would turn north into the street (travel +y).
    assert noent.y > -200 and noent.face_normal == pytest.approx((0.0, -1.0), abs=1e-6)


def test_dead_end_at_the_entrance() -> None:
    sp = plan(tee_graph())
    de = [p for p in sp.posts if p.kind == "dead_end"]
    assert len(de) == 1 and de[0].y < 0 and de[0].face_normal == pytest.approx((0.0, 1.0), abs=1e-6)
    noexit = plan(tee_graph(), node_tags={"S": {"noexit": "yes"}})
    assert next(p for p in noexit.posts if p.kind == "dead_end").source == "mapped"


def test_rail_advance_and_crossbuck_without_barriers() -> None:
    g = tee_graph()
    c = grs.RailCrossingIn("lc1", "osm:way/1#1", 150.0, 0.0, 150.0, False)
    sp = plan(g, rail=[c])
    faces = sorted(p.face for p in sp.posts if p.kind == "rail")
    assert faces == ["crossbuck", "crossbuck", "rail_ahead", "rail_ahead"]
    with_barriers = plan(
        g, rail=[grs.RailCrossingIn("lc1", "osm:way/1#1", 150.0, 0.0, 150.0, True)]
    )
    assert sorted(p.face for p in with_barriers.posts if p.kind == "rail") == [
        "rail_ahead",
        "rail_ahead",
    ]


def test_street_names_and_cap() -> None:
    sp = plan(tee_graph())
    names = [p for p in sp.posts if p.kind == "name"]
    assert len(names) == 1
    assert sorted(n for n, _ in names[0].names) == ["Fable Road", "Quill Lane"]
    sp = plan(tee_graph(), "roadsign caps names=0")
    assert not [p for p in sp.posts if p.kind == "name"]
    abbreviated = plan(tee_graph(), "roadsign abbreviate Road=Rd Lane=Ln")
    assert sorted(n for p in abbreviated.posts if p.kind == "name" for n, _ in p.names) == [
        "Fable Rd",
        "Quill Ln",
    ]


def test_exit_text_from_destination_tags() -> None:
    nodes = (
        RoadNode("A", -400.0, 0.0),
        RoadNode("D", 0.0, 0.0),
        RoadNode("B", 400.0, 0.0),
        RoadNode("L", 150.0, -60.0),
    )
    edges = (
        edge(
            "osm:way/5#0", "A", "D", [(-400, 0), (0, 0)], "motorway", 11.0, oneway=True, speed=100
        ),
        edge("osm:way/5#1", "D", "B", [(0, 0), (400, 0)], "motorway", 11.0, oneway=True, speed=100),
        edge("osm:way/6#0", "D", "L", [(0, 0), (150, -60)], "motorway_link", 6.0, oneway=True),
    )
    tags = {"osm:way/6": {"destination": "Brightwater;Harrow Vale", "destination:ref": "QX 7"}}
    ntags = {"D": {"highway": "motorway_junction", "ref": "12"}}
    sp = plan(RoadGraph(nodes, edges), way_tags=tags, node_tags=ntags)
    t = [p for p in sp.posts if p.kind == "text"]
    assert len(t) == 1
    assert t[0].lines == ("EXIT 12", "QX 7", "Brightwater", "Harrow Vale")
    assert t[0].stock_text is not None and t[0].stock_text[2].strip("_") == "Brightwater"
    assert t[0].x < 0 and t[0].face_normal[0] < -0.99  # before the exit, facing traffic
    tags["osm:way/6"]["destination"] = "Zürichsee"
    sp = plan(RoadGraph(nodes, edges), way_tags=tags, node_tags=ntags)
    t = [p for p in sp.posts if p.kind == "text"]
    assert t[0].stock_text is None and sp.text_refused  # baked instead, reason counted


def test_deterministic() -> None:
    a = plan(tee_graph())
    b = plan(tee_graph())
    assert [(p.id, p.x, p.y, p.heading) for p in a.posts] == [
        (p.id, p.x, p.y, p.heading) for p in b.posts
    ]


# --------------------------------------------------------------------------------------
# Writer side: the sign models and their road-sign text (round trip)
# --------------------------------------------------------------------------------------


def test_plate_faces_wind_as_the_name_boards_do() -> None:
    """The plate's front triangles wind as ``signs.board_faces``' front (seen right in
    game, spike 26) for a board facing +y."""
    from saearth.build.glue.roadsignglue import sign_mesh
    from saearth.generate.signs import Board, board_faces

    r = rules()
    mesh, _ = sign_mesh(r.faces["stop"], "t", None, 2.1)
    pos = np.asarray(mesh.positions)
    tri = np.asarray(mesh.triangles)
    fm = np.asarray(mesh.face_materials)
    textured = [i for i, m in enumerate(mesh.materials) if m.texture == "t"]
    front = tri[np.isin(fm, textured)][0]
    n_ours = np.cross(pos[front[1]] - pos[front[0]], pos[front[2]] - pos[front[0]])
    ref = board_faces([Board((0, 0, 2), (0.0, 1.0), 1.0, 1.0, "x", (0, 0, 1, 1), (0, 0))])
    p = ref.positions[0]
    t = ref.triangles[0][0]
    n_ref = np.cross(p[t[1]] - p[t[0]], p[t[2]] - p[t[0]])
    assert np.sign(n_ours[1]) == np.sign(n_ref[1]) != 0


def test_text_model_round_trip(tmp_path: Path) -> None:
    from saearth.build.glue.roadsignglue import text_mesh
    from saearth.catalog.dffread import read_dff
    from saearth.writers.dff import write_dff
    from saearth.writers.twodfx import Light, RoadSign, decode_effects

    mesh, _ = text_mesh("saersf_board", 4.4, 2.2, 2.2)
    lines, _ = stock_lines(["EXIT 12", "Brightwater"])
    assert lines is not None
    sign = RoadSign((1234.5, -987.25, 45.5), (4.1, 2.0), sign_rotation(0.0, -1.0), lines)
    light = Light((0.0, 0.0, 3.0))  # model frame, beside a world-frame sign
    path = tmp_path / "saersx0.dff"
    write_dff(mesh, path, model_name="saersx0", effects=[light, sign])
    dff = read_dff(path.read_bytes())
    got = decode_effects(dff.geometries[0].effects_raw)
    assert got[0] == light
    back = got[1]
    assert isinstance(back, RoadSign)
    assert back.position == pytest.approx(sign.position)
    assert back.rotation == pytest.approx(sign.rotation)
    assert tuple(x.rstrip("_") for x in back.lines) == tuple(x.rstrip("_") for x in lines)


def test_face_pictures_are_power_of_two_and_deterministic() -> None:
    from saearth.build.glue.roadsignglue import draw_face, face_px
    from saearth.text import load_font_set

    fonts = load_font_set()
    r = rules("roadsign face give_way label=YIELD")
    for name, face in r.faces.items():
        a = draw_face(face, fonts, {})
        b = draw_face(face, fonts, {})
        w, h = face_px(face)
        assert a.shape == (h, w, 4), name
        assert w & (w - 1) == 0 and h & (h - 1) == 0
        assert np.array_equal(a, b)


# --------------------------------------------------------------------------------------
# Speed limits
# --------------------------------------------------------------------------------------

SPEED = """
roadsign kinds speed=yes
roadsign speed face=speed classes=primary,residential after=primary ahead=40 gap=300
roadsign face speed shape=rect size=0.6x0.75 border=20,20,20 label="SPEED|LIMIT|{speed}"
"""


def speed_graph() -> RoadGraph:
    """Fable Road west-east: 35 mph west of C, 45 mph east of it; a T junction with a
    residential street (untagged) at J further east."""
    nodes = (
        RoadNode("W", -600.0, 0.0),
        RoadNode("C", 0.0, 0.0),
        RoadNode("J", 600.0, 0.0),
        RoadNode("E", 1200.0, 0.0),
        RoadNode("S", 600.0, -200.0),
    )
    edges = (
        edge("osm:way/1#0", "W", "C", [(-600, 0), (0, 0)], "primary", 10.0, name="Fable Road"),
        edge("osm:way/3#0", "C", "J", [(0, 0), (600, 0)], "primary", 10.0, name="Fable Road"),
        edge("osm:way/3#1", "J", "E", [(600, 0), (1200, 0)], "primary", 10.0, name="Fable Road"),
        edge("osm:way/2#0", "S", "J", [(600, -200), (600, 0)], name="Quill Lane"),
    )
    return RoadGraph(nodes, edges)


def test_speed_limit_parse_keeps_the_tagged_units() -> None:
    assert grs.speed_limit("25 mph") == (25, "mph")
    assert grs.speed_limit("50") == (50, "km/h")
    assert grs.speed_limit("70 km/h") == (70, "km/h")
    for bad in ("none", "signals", "walk", "DE:urban", "50;30", "", None, "999"):
        assert grs.speed_limit(bad) is None


def test_speed_boards_at_the_change_and_after_a_major_junction() -> None:
    tags = {"osm:way/1": {"maxspeed": "35 mph"}, "osm:way/3": {"maxspeed": "45 mph"}}
    sp = plan(speed_graph(), SPEED, way_tags=tags)
    speed = sorted((p for p in sp.posts if p.kind == "speed"), key=lambda p: p.x)
    faces = [(round(p.x), p.face) for p in speed]
    # At C both ways (35 -> 45 eastbound, 45 -> 35 westbound), 40 m past the node (and
    # past half the crossing road's width, 5 m).
    assert faces == [(-45, "speed:35mph"), (45, "speed:45mph")]
    east = next(p for p in speed if p.face == "speed:45mph")
    # Eastbound traffic (+x): board on its right (-y), facing it (-x).
    assert east.y < -5.0 and east.face_normal == pytest.approx((-1.0, 0.0), abs=1e-6)
    # At J the same limit continues along the same road: no change; the residential
    # street is not an "after" class, so no repeater either. Untagged roads get nothing.
    # With a primary crossing at J, Fable Road gets a repeater after it.
    g = speed_graph()
    major = RoadGraph(
        g.nodes,
        tuple(
            replace(e, highway="primary", source_id="osm:way/9") if e.name == "Quill Lane" else e
            for e in g.edges
        ),
    )
    sp = plan(major, SPEED, way_tags=tags)
    at_j = sorted(round(p.x) for p in sp.posts if p.kind == "speed" and 500 < p.x < 700)
    assert at_j == [555, 645]
    r = rules(SPEED)
    face = r.face("speed:45mph")
    assert face.label == "SPEED|LIMIT|45" and face.name == "speed_45mph"


def test_speed_boards_respect_the_gap_and_the_cap() -> None:
    tags = {"osm:way/1": {"maxspeed": "35 mph"}, "osm:way/3": {"maxspeed": "45 mph"}}
    none = plan(speed_graph(), SPEED + "roadsign caps speed=0", way_tags=tags)
    assert not [p for p in none.posts if p.kind == "speed"]
    off = plan(speed_graph(), SPEED + "roadsign kinds speed=no", way_tags=tags)
    assert not [p for p in off.posts if p.kind == "speed"]


def test_speed_face_draws_stacked_lines() -> None:
    from saearth.build.glue.roadsignglue import draw_face, face_px
    from saearth.text import load_font_set

    fonts = load_font_set()
    face = rules(SPEED).face("speed:25mph")
    img = draw_face(face, fonts, {})
    w, h = face_px(face)
    assert img.shape == (h, w, 4)
    dark = img[..., :3].sum(axis=2) < 200
    # Text in the upper (words) and lower (number) parts of the face, inside the border.
    assert dark[h // 4 : h // 2, w // 4 : 3 * w // 4].any()
    assert dark[h // 2 : 3 * h // 4, w // 4 : 3 * w // 4].any()


def _ink_rows(img: np.ndarray, colour: tuple[int, int, int]) -> np.ndarray:
    """Rows holding pixels within 60 of ``colour`` (text ink)."""
    d = np.abs(img[..., :3].astype(int) - np.asarray(colour)).sum(axis=2)
    return np.flatnonzero((d < 60).any(axis=1))


def test_speed_plate_has_a_large_number_small_words_and_a_thin_border() -> None:
    """Report 99 (spike 47): the number about half the plate, SPEED and LIMIT small on
    two lines, a thin border, as a US speed-limit plate."""
    from saearth.build.glue.roadsignglue import BORDER_M, draw_face, label_items
    from saearth.text import load_font_set

    face = rules(SPEED + "roadsign face speed board=250,250,250 text=20,20,20").face("speed:25mph")
    items = label_items(face)
    assert [it[0] for it in items] == ["SPEED", "LIMIT", "25"]
    assert items[2][4] >= 0.35 and items[0][4] <= 0.12 and items[1][4] <= 0.12
    assert items[0][2] > items[1][2] > items[2][2]  # top to bottom
    img = draw_face(face, load_font_set(), {})
    h, w = img.shape[:2]
    inner = img[round(0.08 * h) : round(0.92 * h), round(0.1 * w) : round(0.9 * w)]
    rows = _ink_rows(inner, (20, 20, 20))
    lower = rows[rows > inner.shape[0] * 0.45]
    assert (lower.max() - lower.min() + 1) / h >= 0.33  # the number's ink
    # Thin border: the dark run from the left edge at mid height.
    mid = img[h // 2, :, :3].astype(int).sum(axis=1) < 200
    run = int(np.argmin(mid)) if not mid.all() else w
    assert 1 <= run <= BORDER_M / face.width * w + 1.5


def test_one_way_words_fill_the_arrow_shaft() -> None:
    from saearth.build.glue.roadsignglue import draw_face
    from saearth.text import load_font_set

    face = rules('roadsign face one_way_r board=20,20,20 text=250,250,250 label="ONE WAY"').face(
        "one_way_r"
    )
    img = draw_face(face, load_font_set(), {})
    w = img.shape[1]
    dark = np.abs(img[..., :3].astype(int) - 20).sum(axis=2) < 60
    white = np.abs(img[..., :3].astype(int) - 250).sum(axis=2) < 60
    # The shaft is the white band; the black words inside it, on the shaft's rows only.
    shaft_rows = np.flatnonzero(white[:, w // 10])
    words = dark[shaft_rows.min() : shaft_rows.max() + 1, w // 10 : round(0.72 * w)]
    rows = np.flatnonzero(words.any(axis=1))
    cols = np.flatnonzero(words.any(axis=0))
    assert rows.size >= 0.5 * shaft_rows.size
    assert (cols.max() - cols.min()) / w >= 0.4


def test_two_faced_plate_keeps_the_post_between_its_faces() -> None:
    """Report 95 (spike 47): the back of a one-way plate stood in front of the post, so
    the post hid the O of ONE WAY seen from behind."""
    from saearth.build.glue.roadsignglue import sign_mesh

    r = rules()
    mesh, cs = sign_mesh(r.faces["one_way_r"], "f", "b", 2.25)
    pos = np.asarray(mesh.positions)
    tri = np.asarray(mesh.triangles)
    fm = np.asarray(mesh.face_materials)
    by_tex = {m.texture: i for i, m in enumerate(mesh.materials)}
    front_y = pos[np.unique(tri[fm == by_tex["f"]])][:, 1]
    back_y = pos[np.unique(tri[fm == by_tex["b"]])][:, 1]
    post_y = pos[np.unique(tri[fm == by_tex[None]])][:, 1]
    assert front_y.min() > post_y.max() and back_y.max() < post_y.min()
    plate_box = cs.boxes[1]
    assert plate_box[0][1] <= back_y.min() and plate_box[1][1] >= front_y.max()


def test_plates_hang_with_their_lower_edge_at_the_mounting_height() -> None:
    """Report 99 (spike 47): ``roadsign place bottom`` is the plate's lower edge (7 ft),
    whatever the plate's shape and size."""
    from saearth.build.glue.roadsignglue import plate_centre, sign_mesh

    r = rules()
    for name in ("stop", "give_way", "one_way_r", "no_entry", "crossbuck"):
        face = r.faces[name]
        mesh, _ = sign_mesh(face, "f", None, plate_centre(face, 2.1))
        pos = np.asarray(mesh.positions)
        tri = np.asarray(mesh.triangles)
        fm = np.asarray(mesh.face_materials)
        k = next(i for i, m in enumerate(mesh.materials) if m.texture == "f")
        z = pos[np.unique(tri[fm == k])][:, 2]
        assert z.min() == pytest.approx(2.1, abs=1e-6), name


def test_posts_stand_on_the_drawn_walk_not_under_it() -> None:
    """Report 99 (spike 47): a post stands on the road or walk surface where it is above
    the terrain grid; a deck far overhead is not its ground."""
    from types import SimpleNamespace

    from saearth.build.glue.roadsignglue import ride_surface
    from saearth.generate.roadride import surface_sampler

    datum = 100.0

    def square(z: float) -> np.ndarray:
        return np.array(
            [[[-5, -5, z], [5, -5, z], [5, 5, z]], [[-5, -5, z], [5, 5, z], [-5, 5, z]]],
            dtype=np.float64,
        )

    road = (None, surface_sampler([square(datum + 10.4)]))
    surface = ride_surface(road, datum, 0.05)
    assert surface(0.0, 0.0, 10.0) == pytest.approx(10.35)
    assert math.isnan(surface(20.0, 0.0, 10.0))
    deck = (None, surface_sampler([square(datum + 18.0)]))
    assert math.isnan(ride_surface(deck, datum, 0.05)(0.0, 0.0, 10.0))

    def tile(z: float) -> SimpleNamespace:
        return SimpleNamespace(
            positions=square(z).reshape(-1, 3), triangles=np.arange(6).reshape(2, 3)
        )

    # A sidewalk a kerb above the road is the ground; a wall top higher up is not.
    scape = SimpleNamespace(structures=SimpleNamespace(collision={0: tile(datum + 10.5)}))
    assert ride_surface(road, datum, 0.05, scape)(0.0, 0.0, 10.0) == pytest.approx(10.5)
    wall = SimpleNamespace(structures=SimpleNamespace(collision={0: tile(datum + 11.0)}))
    assert ride_surface(road, datum, 0.05, wall)(0.0, 0.0, 10.0) == pytest.approx(10.35)
    assert ride_surface(None, datum, None) is None


def test_street_name_in_an_undrawn_script_uses_the_english_name_or_is_left_off() -> None:
    g = tee_graph()
    g = RoadGraph(
        g.nodes,
        tuple(replace(e, name="提灯通り") if e.name == "Quill Lane" else e for e in g.edges),
    )

    def latin_only(text: str) -> bool:
        return text.isascii()

    tags = {"osm:way/2": {"name:en": "Lantern Street"}}
    sp = plan(g, way_tags=tags, can_draw=latin_only)
    names = sorted(n for p in sp.posts if p.kind == "name" for n, _ in p.names)
    assert names == ["Fable Road", "Lantern Street"]
    assert sp.stand_ins == {"name name:en": 1}
    off = plan(g, can_draw=latin_only)
    assert not [p for p in off.posts if p.kind == "name"]  # one drawable name: no post
    assert off.stand_ins == {"name left off (no font)": 1}


def test_a_sign_option_past_the_box_edge_is_skipped_not_raised() -> None:
    # Bellefonte, 2026-11-27: a crossing's side offset landed 1.4 m south of the core
    # box and tile_index raised, failing the whole build. A road along the south edge:
    # the posts on its south side fall outside the box and must be skipped.
    y0 = -2997.0
    nodes = (RoadNode("W", -300.0, y0), RoadNode("E", 300.0, y0))
    g = RoadGraph(
        nodes,
        (edge("osm:way/9#0", "W", "E", [(-300, y0), (300, y0)], "primary", 10.0),),
    )
    sp = plan(g, rail=[grs.RailCrossingIn("lc9", "osm:way/9#0", 0.0, y0, 300.0, False)])
    rail = [p for p in sp.posts if p.kind == "rail"]
    assert rail, "the posts on the side inside the box are still placed"
    assert len(rail) < 4, "the four of an open crossing lose those past the edge"
    assert all(-3000.0 <= p.y <= 3000.0 and -3000.0 <= p.x <= 3000.0 for p in rail)
