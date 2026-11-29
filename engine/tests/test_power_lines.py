"""Power lines (docs/spikes/76-power-lines.md): supports along the mapped lines, street
wires between the kit's poles, the skip rules, the drawn ribbons and the kit style."""

from __future__ import annotations

import numpy as np

from saearth.build.glue import kitglue
from saearth.generate import kit as gkit
from saearth.generate import power as gp
from saearth.generate.kit import KitFeatures, KitLine
from saearth.generate.kit_style import load_kit_style

POLE = gp.Attach(((-0.19, 0.04, 11.52),), 1.27, "power_wire")
PYLON = gp.Attach(
    tuple((x, 0.0, z) for z in (29.6, 34.65) for x in (-5.0, -2.58, 2.6, 5.02)),
    0.24,
    "power_wire",
    0.0625,
    0.25,
)
STYLE = gp.WireStyle(attach={"pole": POLE, "pylon": PYLON})


def flat(x, y):  # type: ignore[no-untyped-def]
    return np.zeros(np.shape(x))


def street(n: int = 4, step: float = 30.0, heading: float = 0.0) -> list[gp.Support]:
    return [gp.Support(f"kit/poles/e/{k}", "pole", k * step, 0.0, 0.0, heading) for k in range(n)]


# --- supports ----------------------------------------------------------------------------


def test_fill_spacing_and_bends() -> None:
    pts = np.array([[0.0, 0.0], [600.0, 0.0], [600.0, 600.0]])
    cum = gp._cum(pts)
    out = gp._fill(pts, cum, 0.0, float(cum[-1]), 300.0, 15.0)
    # The bend at 600 m is a support; each leg split evenly at no more than 300 m.
    assert out == [300.0, 600.0, 900.0]


def test_line_supports_towers_and_fill() -> None:
    line = np.array([[-1000.0, 0.0], [0.0, 0.0], [1000.0, 0.0]])
    points = [("n:1", "tower", -1000.0, 0.0), ("n:2", "tower", 0.0, 0.0)]
    cands, lines = gp.line_supports(
        points,
        [("w:1", "line", line)],
        span={"line": 300.0},
        max_span={"line": 450.0},
        bend=15.0,
        snap=10.0,
    )
    ids = [c.id for c in cands]
    assert "kit/power/n:1" in ids and "kit/power/n:2" in ids
    # 1000 m between the towers and on to the line end: filled every 250 m each.
    filled = [c for c in cands if c.id.startswith("kit/power/w:1/")]
    assert len(filled) == 6
    assert all(c.role == "pylon" for c in cands)
    # The line keeps its supports in order along the way.
    xs = [next(c for c in cands if c.id == i).options[0][0] for i in lines[0].supports]
    assert xs == sorted(xs)
    # The first option is the spot; the rest move along the line.
    tower = next(c for c in cands if c.id == "kit/power/n:2")
    assert tower.options[0][:2] == (0.0, 0.0)
    assert all(abs(o[1]) < 1e-9 for o in tower.options)


def test_minor_line_mapped_poles_stay_kit_mapped() -> None:
    line = np.array([[0.0, 0.0], [100.0, 0.0]])
    points = [("n:5", "pole", 0.0, 0.0), ("n:6", "pole", 100.0, 0.0)]
    cands, lines = gp.line_supports(
        points,
        [("w:2", "minor_line", line)],
        span={"minor_line": 45.0},
        max_span={"minor_line": 70.0},
        bend=15.0,
        snap=10.0,
    )
    assert lines[0].supports[0] == "kit/mapped/n:5"
    assert lines[0].supports[-1] == "kit/mapped/n:6"
    assert [c.role for c in cands] == ["pole", "pole"]


# --- street pairs ------------------------------------------------------------------------


def test_street_pairs_mutual_neighbours() -> None:
    plan = gp.plan_wires(street(4), [], STYLE, ground=flat)
    assert plan.counts() == {"street": 3}
    pairs = {(s.a, s.b) for s in plan.spans}
    assert ("kit/poles/e/0", "kit/poles/e/1") in pairs
    assert ("kit/poles/e/0", "kit/poles/e/2") not in pairs
    assert plan.carried == {f"kit/poles/e/{k}" for k in range(4)}


def test_street_pairs_turn_and_reach() -> None:
    # A pole turned across the street does not take a wire; one too far does not either.
    poles = [
        *street(2),
        gp.Support("kit/poles/f/0", "pole", 90.0, 0.0, 0.0, 90.0),
        gp.Support("kit/poles/g/0", "pole", 200.0, 0.0, 0.0, 0.0),
    ]
    plan = gp.plan_wires(poles, [], STYLE, ground=flat)
    assert [(s.a, s.b) for s in plan.spans] == [("kit/poles/e/0", "kit/poles/e/1")]


# --- skip rules --------------------------------------------------------------------------


def test_too_low_over_the_ground() -> None:
    def hill(x, y):  # type: ignore[no-untyped-def]
        return np.where(np.abs(np.asarray(x) - 15.0) < 3.0, 8.0, 0.0)

    plan = gp.plan_wires(street(2), [], STYLE, ground=hill)
    assert plan.spans == ()
    assert plan.skipped == {"too low over the ground": 1}


def test_crosses_a_building() -> None:
    box = np.array([[10.0, -2.0], [20.0, -2.0], [20.0, 2.0], [10.0, 2.0]])
    plan = gp.plan_wires(street(2), [], STYLE, ground=flat, blocked=gp.RingIndex([(box,)]).inside)
    assert plan.skipped == {"crosses a building": 1}


def test_through_a_tree_mass() -> None:
    trees = np.array([[10.0, 0.5], [14.0, -0.5], [18.0, 0.0]])
    plan = gp.plan_wires(street(2), [], STYLE, ground=flat, trees=trees)
    assert plan.skipped == {"through a tree mass": 1}
    # One tree is not a mass.
    plan = gp.plan_wires(street(2), [], STYLE, ground=flat, trees=trees[:1])
    assert plan.counts() == {"street": 1}


def test_through_a_wood() -> None:
    wood = np.array([[5.0, -50.0], [25.0, -50.0], [25.0, 50.0], [5.0, 50.0]])
    plan = gp.plan_wires(street(2), [], STYLE, ground=flat, woods=gp.RingIndex([(wood,)]).inside)
    assert plan.skipped == {"through a tree mass": 1}


def test_too_low_over_a_bridge_deck() -> None:
    deck = (np.array([[15.0, -50.0], [15.0, 50.0]]), 8.0, 8.0)
    plan = gp.plan_wires(street(2), [], STYLE, ground=flat, bridges=[deck])
    assert plan.skipped == {"too low over a bridge deck": 1}
    low = (np.array([[15.0, -50.0], [15.0, 50.0]]), 1.0, 1.0)
    assert gp.plan_wires(street(2), [], STYLE, ground=flat, bridges=[low]).counts() == {"street": 1}


def test_deleted_by_hand() -> None:
    sid = "kit/wires/kit/poles/e/0~kit/poles/e/1"
    plan = gp.plan_wires(street(2), [], STYLE, ground=flat, deleted=frozenset({sid}))
    assert plan.spans == () and plan.skipped == {"deleted by hand": 1}


# --- mapped lines ------------------------------------------------------------------------


def pylons() -> list[gp.Support]:
    return [gp.Support(f"kit/power/w:1/{k}", "pylon", 0.0, k * 300.0, 0.0, 0.0) for k in range(3)]


def test_line_spans_and_ribbons() -> None:
    sups = pylons()
    lines = [("w:1", "line", tuple(s.id for s in sups))]
    plan = gp.plan_wires(sups, lines, STYLE, ground=flat)
    assert plan.counts() == {"line": 2}
    built, counts = gp.wire_structures(plan, STYLE)
    # Eight conductors, eight segments, two faces of two triangles each, per span.
    assert counts["triangles line"] == 2 * 8 * 8 * 4
    assert built.collision == {}
    assert built.triangles == counts["triangles line"]
    # The middle of a span sags by line_sag of its length.
    z = np.concatenate([t.positions[:, 2] for t in built.tiles.values()])
    assert abs(float(z.min()) - (29.6 - 0.12 - 0.03 * 300.0)) < 1e-6
    # Every ribbon carries one wire of the texture.
    u = np.concatenate([t.uvs[:, 0] for t in built.tiles.values()])
    assert set(np.round(u, 4)) == {0.0625, 0.25}


def test_street_ribbon_upright_and_kinds() -> None:
    plan = gp.plan_wires(street(2), [], STYLE, ground=flat)
    built, counts = gp.wire_structures(plan, STYLE, frozenset({"street"}))
    assert counts["triangles street"] == 3 * 4
    pos = np.concatenate([t.positions for t in built.tiles.values()])
    # Upright: as tall as the ribbon, about its attach height.
    assert abs(float(pos[:, 2].max()) - (11.52 + 0.635)) < 1e-6
    assert abs(float(pos[:, 1].max()) - 0.04) < 1e-6
    none, _ = gp.wire_structures(plan, STYLE, frozenset({"line"}))
    assert none.tiles == {}


def test_deterministic() -> None:
    sups = pylons() + street(5)
    lines = [("w:1", "line", tuple(s.id for s in pylons()))]
    a = gp.wire_structures(gp.plan_wires(sups, lines, STYLE, ground=flat), STYLE)[0]
    b = gp.wire_structures(gp.plan_wires(list(reversed(sups)), lines, STYLE, ground=flat), STYLE)[0]
    assert sorted(a.tiles) == sorted(b.tiles)
    for k in a.tiles:
        assert np.array_equal(a.tiles[k].positions, b.tiles[k].positions)
        assert np.array_equal(a.tiles[k].uvs, b.tiles[k].uvs)


# --- the kit style -----------------------------------------------------------------------


def test_stock_kit_style_wires() -> None:
    style = load_kit_style()
    ws = kitglue.wire_style(style)
    assert set(ws.attach) == {"pole", "pylon"}
    assert len(ws.attach["pole"].points) == 1
    assert len(ws.attach["pylon"].points) == 8
    assert ws.attach["pylon"].u0 == 0.0625 and ws.attach["pylon"].u1 == 0.25
    assert ws.clear >= 5.0
    assert [m.name for m in style.roles("pylon")] == ["pylon_big1_"]
    assert "pylon" in kitglue.COPY_ROLES
    assert style.num("budget", "pylons") > 0


# --- substations -------------------------------------------------------------------------


def _features(lines: list[KitLine]) -> KitFeatures:
    return KitFeatures((), tuple(lines), {})


def test_substation_grid_capped_and_inside() -> None:
    ring = np.array([[0.0, 0.0], [60.0, 0.0], [60.0, 40.0], [0.0, 40.0], [0.0, 0.0]])
    sub = KitLine("w:9", "substation", ring, (("power", "substation"),))
    cands = gkit._substations(_features([sub]), load_kit_style())
    assert 0 < len(cands) <= 6
    for c in cands:
        x, y, _, _ = c.options[0]
        assert 4.0 <= x <= 56.0 and 4.0 <= y <= 36.0
        assert c.role == "substation"
    # The middle first, the same every time.
    assert [c.id for c in cands] == [
        c.id for c in gkit._substations(_features([sub]), load_kit_style())
    ]


def test_substation_fenced_already() -> None:
    ring = np.array([[0.0, 0.0], [60.0, 0.0], [60.0, 40.0], [0.0, 40.0], [0.0, 0.0]])
    sub = KitLine("w:9", "substation", ring, (("power", "substation"),))
    fence = KitLine("w:10", "fence", ring + 1.0, (("barrier", "fence"),))
    style = load_kit_style()
    assert gkit._fenced(sub, _features([sub, fence]), style)
    assert not gkit._fenced(sub, _features([sub]), style)
