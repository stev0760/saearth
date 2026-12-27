"""The drive-in garages' signs: the stock sign of the service and kind, the business's
name board (saearth.generate.garage_signs). Synthetic data only; the one test that reads
the game's textures takes the install from SAEARTH_SA_INSTALL and skips without it."""

from __future__ import annotations

import dataclasses
import math
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from saearth.build.glue import garagesigns
from saearth.catalog.looks import load_look_table
from saearth.edits.log import Edit
from saearth.generate.garage_signs import SignLook, set_front, set_shows, sign_look
from saearth.generate.poi_selection import Pick
from saearth.generate.shop_doors import DoorTableError, load_door_table, parse_door_table
from saearth.generate.signs import parse_sign_rules
from saearth.generate.spray_garages import SetModel, SprayPlacement, StockGarageSet
from test_restarts import pick

RULES = """
sign style navy  board=34,46,92 text=246,238,214
sign style white board=244,244,240 text=30,40,60
sign kind shop styles=navy,white
"""


def _rule(service: str, variant: str | None = None):  # type: ignore[no-untyped-def]
    rule = load_door_table().garage_for(service, variant)
    assert rule is not None
    return rule


def test_each_service_and_kind_names_its_stock_sign_as_data() -> None:
    """The garage lines name the stock signs (looks of the look table, names only): the
    Pay 'n' Spray, TransFender and Wheel Arch Angels signs, each different; the stock
    game has no Loco Low Co sign, so its line names none."""
    looks = load_look_table()
    got = {
        v: sign_look(_rule("mod_garage", v), looks)
        for v in ("transfender", "loco_low", "wheel_arch")
    }
    spray = sign_look(_rule("pay_n_spray"), looks)
    assert spray is not None and spray.texture == "laspryshpsig1"
    tf, waa = got["transfender"], got["wheel_arch"]
    assert tf is not None and tf.texture == "ws_Transfender_dirty"
    assert waa is not None and waa.texture == "ws_archangels_dirty"
    assert got["loco_low"] is None
    # 512 x 128 pictures: four times as wide as high.
    assert (tf.width, tf.height) == (4.8, 1.2) and (waa.width, waa.height) == (4.8, 1.2)
    # Every kind with a sign gets its own picture name in the garage texture file.
    assert len({spray.build_texture, tf.build_texture, waa.build_texture}) == 3


def test_a_garage_line_takes_a_sign_look_name_only() -> None:
    base = "garage mod_garage/x 38 sprite=27"
    assert parse_door_table(base + " sign=sign_x").garages[0].sign == "sign_x"
    assert parse_door_table(base).garages[0].sign is None
    with pytest.raises(DoorTableError, match="sign="):
        parse_door_table(base + " sign=../etc")


def _set(textures: tuple[str, ...] = (), top: float | None = 4.7) -> StockGarageSet:
    # A set 16 m wide, its door in the middle of its front (frame y = 0), 0.4 m of
    # building in front of the door line.
    return StockGarageSet(
        (SetModel("shop", 0.0, 7.5, 0.0, 0.0), SetModel("door", 0.0, 0.0, 0.0, 0.0)),
        ((-5.0, 0.0), (5.0, 0.0), (-5.0, 15.0)),
        5.2,
        (-8.0, 8.0, -0.4, 16.0),
        10.0,
        None,
        top,
        textures,
    )


def _placed(rule, stock: StockGarageSet, heading: float = 180.0) -> SprayPlacement:  # type: ignore[no-untyped-def]
    # Door at (100, 50) facing the street to the south (heading 180).
    return SprayPlacement(
        f"{rule.service}/osm:way/7",
        rule.service,
        "osm:way/7",
        100.0,
        50.0,
        heading,
        20.0,
        0.0,
        ((108.0, 50.0), (92.0, 50.0), (92.0, 66.0), (108.0, 66.0)),
        ((100.0, 40.0), (100.0, 66.0)),
        10.0,
        stock,
        rule,
    )


def test_a_stock_set_shows_its_kinds_sign_unless_it_draws_it_itself() -> None:
    """A TransFender or Wheel Arch Angels stock set (the San Fierro TransFender building,
    which draws no sign) gets its kind's stock sign on its roof's front edge, centred
    over its door, facing the street; the stock Pay 'n' Spray shed draws its own sign
    and takes none; Loco Low Co has none, and the notes say each."""
    tf = _placed(_rule("mod_garage", "transfender"), _set(("ws_altz_wall10",)))
    waa = _placed(_rule("mod_garage", "wheel_arch"), _set())
    loco = _placed(_rule("mod_garage", "loco_low"), _set())
    spray = _placed(_rule("pay_n_spray"), _set(("laspryshpsig1", "sw_door11")))
    signs, notes = garagesigns.set_signs([tf, waa, loco, spray], datum=5.0)
    assert [s.look for s in signs] == ["sign_transfender", "sign_wheel_arch"]
    assert any("Loco Low Co" in n and "no stock sign" in n for n in notes)
    assert any("draws sign_pay_n_spray itself" in n for n in notes)
    s = signs[0]
    pos = np.asarray(s.mesh.positions) + np.asarray(s.origin)
    # On the set's top (floor 20 - datum 5 + top 4.7), over the door (x = 100), in
    # front of the frontmost part of the set (y < 50 - 0.4: the street is south).
    assert pos[:, 2].min() == pytest.approx(19.7)
    assert pos[:, 2].max() == pytest.approx(19.7 + 1.2)
    assert pos[:, 0].min() == pytest.approx(97.6) and pos[:, 0].max() == pytest.approx(102.4)
    assert (pos[:4, 1] < 49.6).all()
    a, b, c = (pos[i] for i in s.mesh.triangles[0])
    assert np.cross(b - a, c - a)[1] < 0.0  # the picture faces the street
    assert s.name.startswith("saegn_") and s.key == f"set:{tf.pick_id}"
    # A set whose top is unknown gets none, and says so.
    _, why = garagesigns.set_signs([_placed(tf.rule, _set(top=None))])
    assert "top is unknown" in why[0]


def test_set_front_turns_with_the_set() -> None:
    rule = _rule("mod_garage", "transfender")
    for heading in (0.0, 90.0, 213.0):
        g = _placed(rule, _set(), heading)
        front = set_front(g)
        assert front is not None
        h = math.radians(heading)
        assert front.out == pytest.approx((-math.sin(h), math.cos(h)), abs=1e-6)
        dx, dy = front.centre[0] - 100.0, front.centre[1] - 50.0
        # 0.4 m out of the door, along the way out.
        assert math.hypot(dx, dy) == pytest.approx(0.4, abs=1e-3)
        assert dx * front.out[0] + dy * front.out[1] == pytest.approx(0.4, abs=1e-3)
        assert front.width == pytest.approx(16.0)


def test_set_shows_reads_the_sets_textures() -> None:
    look = SignLook("sign_pay_n_spray", "laspryshpsig1", 3.6, 1.8)
    assert set_shows(("LASPRYSHPSIG1", "x"), look)
    assert not set_shows(("x",), look)


def test_a_stock_set_measures_its_top() -> None:
    st = StockGarageSet.from_placements(
        (0.0, 0.0, 10.0, 10.0, 0.0, 0.0, 15.0, 15.0),
        [("shop", 5.0, 7.5, 12.0, 0.0), ("door", 5.0, 0.0, 11.5, 0.0)],
        {"shop": (-8, -8, -2.0, 8, 8, 2.5), "door": (-0.1, -3, -2, 0.1, 3, 2)},
        "door",
    )
    assert st.top == pytest.approx(12.0 - 10.0 + 2.5)


def _bay_picks() -> list[Pick]:
    out = []
    for k, variant in enumerate(("transfender", "loco_low", "wheel_arch")):
        p = pick("mod_garage", f"osm:way/{k}", 0.0, 0.0, f"osm:way/{k}")
        assert p.candidate is not None
        c = dataclasses.replace(p.candidate, name=f"Made-up Parts {k}")
        out.append(dataclasses.replace(p, variant=variant, candidate=c))
    spray = pick("pay_n_spray", "osm:way/9", 0.0, 0.0, "osm:way/9")
    assert spray.candidate is not None
    out.append(dataclasses.replace(spray, candidate=dataclasses.replace(spray.candidate, name="")))
    return out


def test_each_bay_takes_the_sign_of_its_own_kind() -> None:
    picks = _bay_picks()
    fids = ["built-bay:mod_garage/osm:way/0", "bay:mod_garage/osm:way/1"]
    fids += ["built-bay:mod_garage/osm:way/2", "bay:pay_n_spray/osm:way/9"]
    got = garagesigns.bay_signs(fids, picks)
    assert {k: v.look for k, v in got.items()} == {
        "built-bay:mod_garage/osm:way/0": "sign_transfender",
        "built-bay:mod_garage/osm:way/2": "sign_wheel_arch",
        "bay:pay_n_spray/osm:way/9": "sign_pay_n_spray",
    }


def test_a_bay_carries_its_business_name_as_the_name_boards_do() -> None:
    from saearth.text import load_font_set

    fonts = load_font_set()
    rules = parse_sign_rules(RULES)
    picks = _bay_picks()
    fids = [f"built-bay:mod_garage/osm:way/{k}" for k in range(3)] + ["bay:pay_n_spray/osm:way/9"]
    names, notes = garagesigns.bay_names(fids, picks, None, fonts=fonts, rules=rules)
    assert [names[f].shown for f in fids[:3]] == [f"Made-up Parts {k}" for k in range(3)]
    assert names[fids[0]].picture.shape == (64, 256, 4)
    assert any("no business name" in n for n in notes)  # the pick with no name
    # Deterministic.
    again, _ = garagesigns.bay_names(fids, picks, None, fonts=fonts, rules=rules)
    assert all(np.array_equal(again[f].picture, names[f].picture) for f in names)
    # A board removed or retyped by hand on the business follows to its bay.
    edits = [
        Edit(1, "delete", "name_signs", "sign:osm:way/0|osm:way/0"),
        Edit(2, "set", "name_signs", "sign:osm:way/2|osm:way/2", {"text": "Corner Garage"}),
    ]
    edited, notes = garagesigns.bay_names(fids, picks, None, edits, fonts=fonts, rules=rules)
    assert fids[0] not in edited and any("removed by hand" in n for n in notes)
    assert edited[fids[2]].shown == "Corner Garage"


def test_the_summary_says_what_each_garage_shows_and_what_was_left_out() -> None:
    from saearth.generate.garage_signs import NamePicture
    from saearth.generate.garagepads import plan_shells

    picks = _bay_picks()
    fid = "built-bay:mod_garage/osm:way/2"
    look = garagesigns.bay_signs([fid], picks)[fid]
    shell = ((0.0, 0.0), (6.4, 0.0), (6.4, 8.0), (0.0, 8.0))
    name = NamePicture("osm:way/2", "Made-up Parts 2", np.zeros((64, 256, 4), np.uint8))

    def flat(x: float, y: float) -> float:
        return 10.0

    shells = plan_shells([(fid, shell)], flat, signs={fid: look}, names={fid: name})
    text = garagesigns.summary(shells, [], picks, ["set:x (Loco Low Co): no stock sign"])
    assert "mod_garage/osm:way/2 (Wheel Arch Angels, bay): stock sign sign_wheel_arch" in text
    assert "an open front, no wall over the opening" in text  # no door: no name board
    assert "Loco Low Co): no stock sign" in text


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_SA_INSTALL"), reason="SAEARTH_SA_INSTALL is not set"
)
def test_the_stock_signs_are_in_the_users_install() -> None:
    """Every sign a garage line names is read from the user's own gta3.img (names only
    in the repo)."""
    from saearth.catalog.looks import gather_textures

    looks = load_look_table()
    wanted = {r.sign for r in load_door_table().garages if r.sign}
    assert wanted == {"sign_pay_n_spray", "sign_transfender", "sign_wheel_arch"}
    got, problems = gather_textures(Path(os.environ["SAEARTH_SA_INSTALL"]), looks, wanted)
    assert set(got) == wanted, problems
    for look in wanted:
        assert (got[look].width, got[look].height) == (
            round(128 * looks[look].metres / looks[look].height_m),
            128,
        )


def test_a_line_without_a_sign_takes_none() -> None:
    # A garage line without sign= (Loco Low Co)...
    assert sign_look(SimpleNamespace(sign=None), load_look_table()) is None


def _shed_set(stock_rule) -> SprayPlacement:  # type: ignore[no-untyped-def]
    """A Pay 'n' Spray shed standing for no mapped building (its business is a point on
    an empty lot): the shed in the set frame has walls at x = -5 and 5, y = 0 and 16, a
    door opening 5 m wide and 4 m high in the front wall; the door is its own model."""
    stock = StockGarageSet(
        (SetModel("shed", 0.0, 0.0, 0.0, 0.0), SetModel("shed_door", 0.0, 0.0, 0.0, 0.0)),
        ((-4.0, 0.0), (4.0, 0.0), (-4.0, 15.0)),
        5.0,
        (-5.0, 5.0, 0.0, 16.0),
        8.0,
        None,
        6.0,
        ("laspryshpsig1",),
    )
    # Door at (38, 10) facing the street to the south (heading 180).
    return SprayPlacement(
        "pay_n_spray/osm:way/9",
        "pay_n_spray",
        None,
        38.0,
        10.0,
        180.0,
        50.0,
        0.0,
        ((43.0, 10.0), (33.0, 10.0), (33.0, 26.0), (43.0, 26.0)),
        ((38.0, 4.0), (38.0, 26.0)),
        10.0,
        stock,
        dataclasses.replace(stock_rule, door="shed_door", swap=()),
    )


def test_a_stock_set_with_no_mapped_building_still_shows_its_business_name() -> None:
    """The sign stage hangs a set's name board by its building; a set that stands for
    none gets it from the garage signs, by the same rule, on the set's own walls: on
    the street wall, beside the door, at least 2.5 m up."""
    from saearth.text import load_font_set
    from test_model_walls import join, wall

    shed = join(
        wall(-5, 0, -2.5, 0, 0, 6),
        wall(2.5, 0, 5, 0, 0, 6),
        wall(-2.5, 0, 2.5, 0, 4, 6),
        wall(5, 0, 5, 16, 0, 6),
        wall(5, 16, -5, 16, 0, 6),
        wall(-5, 16, -5, 0, 0, 6),
    )
    door = wall(-2.5, 0, 2.5, 0, 0, 4)
    g = _shed_set(_rule("pay_n_spray"))
    p = pick("pay_n_spray", "osm:way/9", 38.0, 10.0, None)
    assert p.candidate is not None
    p = dataclasses.replace(p, candidate=dataclasses.replace(p.candidate, name="Made-up Body"))
    boards, notes = garagesigns.set_names(
        [g],
        [p],
        None,
        datum=30.0,
        fonts=load_font_set(),
        rules=parse_sign_rules(RULES),
        meshes={"shed": shed, "shed_door": door},
    )
    assert notes == []
    (b,) = boards
    assert b.what == "name" and b.shown == "Made-up Body" and b.key == f"set:{g.pick_id}"
    pos = np.asarray(b.mesh.positions) + np.asarray(b.origin)
    # On the street wall (y = 10), just out of it, facing south; floor 50 - datum 30.
    assert (pos[:4, 1] < 10.0).all() and (pos[:4, 1] > 9.8).all()
    assert pos[:, 2].min() >= 20.0 + 2.5 - 1e-6 and pos[:, 2].max() <= 26.0
    a, bb, c = (pos[i] for i in b.mesh.triangles[0])
    assert np.cross(bb - a, c - a)[1] < 0.0
    # A set that stands for its business's building gets none here (the sign stage
    # hangs it).
    built = dataclasses.replace(g, building="osm:way/1")
    assert garagesigns.set_names([built], [p], None, rules=parse_sign_rules(RULES)) == ([], [])


def test_the_garage_writer_writes_stock_set_signs_with_no_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round trip: the signs of stock sets (no shell of their own) are written as the
    bays' are: each placed, its model and collision written, its picture in the garage
    texture file."""
    from saearth.build.glue import garagepads as padglue
    from saearth.build.glue import roadsignglue
    from saearth.catalog import looks, txdread
    from saearth.generate.garage_signs import GarageFront, NamePicture, brand_sign, name_board
    from saearth.writers.ipl import IplInst, parse_ipl

    front = GarageFront("set:x", (10.0, 20.0), (0.0, -1.0), 16.0, 25.0, 24.0)
    look = sign_look(_rule("mod_garage", "transfender"), load_look_table())
    assert look is not None
    brand, _ = brand_sign(front, look)
    board, _ = name_board(front, NamePicture("p", "Made-up", np.zeros((64, 256, 4), np.uint8)))
    assert brand is not None and board is not None

    class Pool:
        def __init__(self) -> None:
            self.next = 18000

        def take(self, n: int) -> list[int]:
            out = list(range(self.next, self.next + n))
            self.next += n
            return out

    monkeypatch.setattr(roadsignglue, "_pool", lambda *a: Pool())
    monkeypatch.setattr(
        looks, "gather_textures", lambda i, t, names: ({n: object() for n in names}, [])
    )
    monkeypatch.setattr(txdread, "decode_rgba", lambda *a: np.full((32, 128, 4), 60, np.uint8))
    maps, models = tmp_path / "maps", tmp_path / "models"
    maps.mkdir()
    models.mkdir()
    lines, note = padglue.write(
        (), tmp_path, tmp_path, maps, models, [], (), True, (), [brand, board]
    )
    assert ("IPL", padglue.IPL_FILE) in lines
    insts = [e for e in parse_ipl(maps / padglue.IPL_FILE) if isinstance(e, IplInst)]
    assert [i.model for i in insts] == [brand.name, board.name]
    assert insts[0].x == pytest.approx(brand.origin[0]) and insts[0].z == pytest.approx(25.0)
    assert all((models / f"{n}.dff").exists() for n in (brand.name, board.name))
    written = txdread.read_txd((models / f"{padglue.TXD}.txd").read_bytes())
    assert {brand.texture, board.texture} <= {t.name for t in written}
    assert padglue.bare_placements(maps) == []
    assert "1 stock signs, 1 name boards" in note


def test_the_sign_stands_on_the_measured_front_edge_of_the_roof() -> None:
    """The roof's front edge over the door is measured on the set's own triangles (the
    San Fierro TransFender's wall stands 0.45 m behind its door line, its roof 4.6 m
    up); the sign stands there, not in front of the frontmost collision box."""
    from saearth.generate.spray_garages import roof_front_edge

    # A wall at y = 0.45 up to 4.6 m with a roof running back, a kerb in front at
    # y = -0.45 (low), and a part beside the door that is higher but off to the side.
    pts = np.array(
        [
            [-5.0, 0.45, 0.0],
            [5.0, 0.45, 4.6],
            [-5.0, 0.45, 4.6],
            [5.0, 12.0, 4.6],
            [-3.4, -0.45, -0.1],
            [3.4, -0.45, 3.9],
            [9.0, 3.0, 8.0],
        ]
    )
    assert roof_front_edge(pts, 5.2) == (0.45, 4.6)
    assert roof_front_edge(pts[6:], 5.2) is None
    st = dataclasses.replace(_set(), roof_front=(0.45, 4.6))
    front = set_front(_placed(_rule("mod_garage", "transfender"), st))
    assert front is not None
    # The street is south: 0.45 m into the garage is north of the door at y = 50.
    assert front.centre == pytest.approx((100.0, 50.45)) and front.top_z == pytest.approx(24.6)


# --------------------------------------------------------------------------------------
# The garage's own door never covers its business's name board
# --------------------------------------------------------------------------------------

# Door sizes as the catalogue measures the stock models (numbers only, no game data):
# the shed door a service bay takes, and the countryside safe house garage door.
BAY_DOOR_BOX = (-0.096, -2.226, -1.685, 0.155, 2.269, 1.364)
HOUSE_DOOR_BOX = (-0.047, -2.411, -1.298, 0.053, 2.411, 1.305)


def _door(model: str, box: tuple[float, ...]):  # type: ignore[no-untyped-def]
    from saearth.generate.garagepads import GarageDoor

    x0, y0, z0, x1, y1, z1 = box
    return GarageDoor(
        model,
        1,
        round(y1 - y0, 3),
        round(z1 - z0, 3),
        round(x1 - x0, 3),
        -z0,
        "t",
        "d.dff",
        "c.col",
        box=box,  # type: ignore[arg-type]
    )


def _game_door_points(sweep, pos: float) -> np.ndarray:  # type: ignore[no-untyped-def]
    """The corners of a door's box at ``pos`` (0 shut, 1 open), built the way the game
    builds the door's matrix (``CGarage::BuildRotatedDoorMatrix``: forward stays, up
    turns, right = forward x up) and lifts it (``ProcessGarageDoorBehaviour``)."""
    ix, iy = sweep.into
    # Shut: right is own +X (into the garage), up is +z, forward is own +Y = up x right.
    right0 = np.array([ix, iy, 0.0])
    up0 = np.array([0.0, 0.0, 1.0])
    fwd = np.cross(up0, right0)
    a = pos * -math.pi / 2.0
    up = np.array([-math.sin(a) * fwd[1], math.sin(a) * fwd[0], math.cos(a)])
    right = np.cross(fwd, up)
    x0, y0, z0, x1, y1, z1 = sweep.box
    origin = np.array(sweep.origin) + np.array([0.0, 0.0, 0.48 * (z1 - z0 - 0.1) * pos])
    return np.array(
        [
            origin + x * right + y * fwd + z * up
            for x in (x0, x1)
            for y in (y0, y1)
            for z in (z0, z1)
        ]
    )


def test_the_door_sweep_follows_the_games_own_door_matrix() -> None:
    from saearth.generate.garage_signs import SWEEP_STEPS, DoorSweep

    sweep = DoorSweep((3.0, 0.2, 12.0), (0.6, 0.8), BAY_DOOR_BOX)
    pts = sweep.points().reshape(SWEEP_STEPS + 1, 8, 3)
    for step in (0, SWEEP_STEPS // 2, SWEEP_STEPS):
        want = _game_door_points(sweep, step / SWEEP_STEPS)
        assert np.allclose(pts[step], want, atol=1e-9)
    # Fully open, the door is a level slab whose bottom half sticks out of the garage
    # (against ``into``) as a canopy, its top half inside.
    open_ = pts[-1]
    along = (open_[:, 0] - 3.0) * 0.6 + (open_[:, 1] - 0.2) * 0.8
    assert along.min() == pytest.approx(BAY_DOOR_BOX[2]) and along.max() == pytest.approx(1.364)
    assert np.ptp(open_[:, 2]) == pytest.approx(BAY_DOOR_BOX[3] - BAY_DOOR_BOX[0])


SHELL_FRONT = ((0.0, 0.0), (5.6, 0.0), (5.6, 8.0), (0.0, 8.0))  # open side on y = 0


def _flat(x: float, y: float) -> float:
    return 10.0


@pytest.mark.parametrize(
    ("fid", "box"),
    [
        ("bay:pay_n_spray/osm:way/5", BAY_DOOR_BOX),  # a bay built onto a business
        ("built-bay:mod_garage/osm:way/6", BAY_DOOR_BOX),  # a forecourt box built as a bay
        ("bay:mod_garage/osm:way/7", HOUSE_DOOR_BOX),  # the house garage door, lower
    ],
)
def test_a_built_garages_name_board_never_meets_its_open_door(
    fid: str, box: tuple[float, ...]
) -> None:
    """The owner's Pay 'n' Spray (val3): the board sat on the wall right over the
    opening, where the open door hangs as a canopy, so only a strip of it showed. Now
    the board is never where the door covers the front at any point of its travel, the
    front is raised for it when it has no room, and the stock sign stands on the roof
    of the raised front."""
    from saearth.generate.garage_signs import (
        EYE_M,
        NamePicture,
        board_box,
        front_cover,
        overlaps,
    )
    from saearth.generate.garagepads import (
        DOOR_LAP_M,
        LINTEL_M,
        RAISE_MAX_M,
        plan_shells,
        shell_front,
        shell_mesh,
        shell_sweep,
    )

    door = _door("d", box)
    look = SignLook("sign_pay_n_spray", "laspryshpsig1", 3.6, 1.8)
    pic = NamePicture("p", "Made-up Body", np.zeros((64, 256, 4), np.uint8))
    (sh,) = plan_shells(
        [(fid, SHELL_FRONT)], _flat, signs={fid: look}, doors={fid: door}, names={fid: pic}
    )
    assert sh.notes == ()
    brand, board = sh.signs
    low = shell_front(fid, SHELL_FRONT, _flat, door)
    assert low.floor_z is not None
    cover = front_cover(low, shell_sweep(SHELL_FRONT, _flat, door), low.floor_z + EYE_M)
    assert cover is not None
    roof = float(np.asarray(sh.mesh.positions)[:, 2].max() + sh.origin[2])
    raised = roof - low.top_z
    assert 0.0 < raised <= RAISE_MAX_M + 1e-9
    front = shell_front(fid, SHELL_FRONT, _flat, door, LINTEL_M + raised)
    assert front.top_z == pytest.approx(roof)
    # Clear of everything the door covers, over the opening, under the roof's top.
    assert not overlaps(board_box(front, board), cover)
    assert board.centre[2] - board.height / 2.0 >= cover[3] - 1e-6
    assert board.centre[2] + board.height / 2.0 <= roof + 1e-6
    assert board.height >= 0.55 and board.width == pytest.approx(4.0 * board.height, abs=0.005)
    # The stock sign stands on the raised roof's front edge, also clear of the door.
    bpos = np.asarray(brand.mesh.positions) + np.asarray(brand.origin)
    assert bpos[:, 2].min() == pytest.approx(roof)
    assert not overlaps(board_box(front, brand), cover)
    # The door, the opening and the floor do not move.
    _, _, spot = shell_mesh(SHELL_FRONT, _flat, None, door)
    assert sh.door == spot
    assert (
        front.head_z
        == pytest.approx(low.head_z)
        == pytest.approx(low.floor_z + door.height - DOOR_LAP_M)
    )
    # Deterministic.
    (again,) = plan_shells(
        [(fid, SHELL_FRONT)], _flat, signs={fid: look}, doors={fid: door}, names={fid: pic}
    )
    assert [b.centre for b in again.signs] == [b.centre for b in sh.signs]


def test_a_board_keeps_its_place_where_the_wall_has_room() -> None:
    """Without a door that covers the front the board is where it always was, centred
    between the top of the opening and the top of the wall; over a door that covers
    part of the wall it is centred between the top of what the door covers and the top
    of the wall; where the door covers the wall up to its top, it goes beside the
    opening."""
    from saearth.generate.garage_signs import (
        NAME_GAP_M,
        NAME_MAX_H_M,
        GarageFront,
        NamePicture,
        board_box,
        name_board,
        overlaps,
    )

    pic = NamePicture("p", "Made-up", np.zeros((64, 256, 4), np.uint8))
    front = GarageFront("k", (10.0, 20.0), (0.0, -1.0), 16.0, 25.0, 24.0, 20.0)
    board, why = name_board(front, pic)
    assert why is None and board is not None
    # The old rule: room 1 - 2 x gap (up to the 0.8 m cap), centred between head and top.
    assert board.height == pytest.approx(min(1.0 - 2 * NAME_GAP_M, NAME_MAX_H_M))
    assert board.centre == pytest.approx((10.0, 19.94, 24.5))
    tall = dataclasses.replace(front, top_z=27.0)
    cover = (-3.0, 3.0, 20.0, 24.6)
    over, _ = name_board(tall, pic, cover=cover)
    assert over is not None and over.centre[2] == pytest.approx((24.6 + 27.0) / 2.0)
    assert over.centre[0] == pytest.approx(10.0)
    assert not overlaps(board_box(tall, over), cover)
    # Covered up to the top: beside the opening, the reader's left first (west, as the
    # front faces south), clear of the cover, at least 2.5 m over the floor.
    high = (-3.0, 3.0, 20.0, 27.5)
    beside, why = name_board(tall, pic, cover=high)
    assert why is None and beside is not None
    box = board_box(tall, beside)
    assert not overlaps(box, high) and box[1] <= -3.0 and box[0] >= -8.0 + 0.2 - 1e-9
    assert box[2] >= 20.0 + 2.5 - 1e-9 and box[3] <= 27.0
    # No floor known, or no room beside: left out with the reason.
    none, why = name_board(dataclasses.replace(tall, floor_z=None), pic, cover=high)
    assert none is None and why is not None and "clear of the open door" in why
    narrow = dataclasses.replace(tall, width=7.0)
    none, why = name_board(narrow, pic, cover=high)
    assert none is None and why is not None and "no room beside" in why


def _door_shed(door_model: str):  # type: ignore[no-untyped-def]
    """A shed in the set frame (walls at x = -5 and 5, y = 0 and 16, 6 m high, an
    opening 5 m wide and 4 m high in the front wall) with a stock-like door: a slab
    across its own Y (5 m wide, 4 m high, 0.1 m thick), its origin at its middle 2 m
    up, 0.1 m in front of the wall, turned so its own +X points into the garage."""
    from test_model_walls import join, wall

    shed = join(
        wall(-5, 0, -2.5, 0, 0, 6),
        wall(2.5, 0, 5, 0, 0, 6),
        wall(-2.5, 0, 2.5, 0, 4, 6),
        wall(5, 0, 5, 16, 0, 6),
        wall(5, 16, -5, 16, 0, 6),
        wall(-5, 16, -5, 0, 0, 6),
    )
    door = join(wall(-0.05, -2.5, -0.05, 2.5, -2, 2), wall(0.05, 2.5, 0.05, -2.5, -2, 2))
    stock = StockGarageSet(
        (SetModel("shed", 0.0, 0.0, 0.0, 0.0), SetModel(door_model, 0.0, -0.1, 2.0, 90.0)),
        ((-4.0, 0.0), (4.0, 0.0), (-4.0, 15.0)),
        5.0,
        (-5.0, 5.0, -0.2, 16.0),
        8.0,
    )
    return shed, door, stock


def _on_face(face, board) -> tuple[float, float, float, float]:  # type: ignore[no-untyped-def]
    """A board on a wall face as (t0, t1, z0, z1), as ``door_cover`` measures."""
    t = (board.centre[0] - face.origin[0]) * face.along[0] + (
        board.centre[1] - face.origin[1]
    ) * face.along[1]
    z = board.centre[2]
    return (t - board.width / 2, t + board.width / 2, z - board.height / 2, z + board.height / 2)


@pytest.mark.parametrize("measured", [True, False])
def test_a_stock_sets_name_board_never_meets_its_open_door(measured: bool) -> None:
    """A stock set (Pay 'n' Spray shed, TransFender): its door swings up and over just
    like a bay's, so the board on its walls is never where the door covers them; the
    door's box from the catalogue, else from its drawn model."""
    from saearth.build.glue import bizfronts
    from saearth.generate.garage_signs import (
        EYE_M,
        NamePicture,
        door_cover,
        model_door_sweep,
        overlaps,
        wall_name_board,
    )

    shed, door, stock = _door_shed("shed_door")
    g = SprayPlacement(
        "pay_n_spray/osm:way/9",
        "pay_n_spray",
        "osm:way/9",
        38.0,
        10.0,
        180.0,
        50.0,
        0.0,
        ((43.0, 10.2), (33.0, 10.2), (33.0, 26.0), (43.0, 26.0)),
        ((38.0, 4.0), (38.0, 26.0)),
        10.0,
    )
    cat = (
        {"shed_door": {"col": {"bbox": [-0.05, -2.5, -2.0, 0.05, 2.5, 2.0]}}} if measured else None
    )
    meshes = {"shed": shed, "shed_door": door}
    rules = parse_sign_rules(RULES)

    def board_on(sweep_on: bool):  # type: ignore[no-untyped-def]
        import saearth.generate.garage_signs as gs

        real = gs.model_door_sweep
        if not sweep_on:
            gs.model_door_sweep = lambda *a: None
        try:
            drawn, _ = bizfronts.drawn_models(  # type: ignore[no-untyped-call]
                None,
                stock,
                cat,
                SimpleNamespace(door="shed_door"),
                (g,),
                None,
                None,
                {},
                {},
                meshes=meshes,
            )
        finally:
            gs.model_door_sweep = real
        m = drawn[g.building]
        pic = NamePicture("p", "Made-up Body", np.zeros((64, 256, 4), np.uint8))
        board, _ = wall_name_board("k", m.faces, m.ring, m.floor_z, m.door_xy, pic, rules.board_w)
        return m, board

    m, board = board_on(True)
    assert board is not None
    # The door in world coordinates: the set frame turned by heading + 180 (here not
    # at all), its origin at the set's door (38, 10), floor 50.
    sweep = model_door_sweep(38.0, 9.9, 52.0, 90.0, [-0.05, -2.5, -2.0, 0.05, 2.5, 2.0])
    face = next(f for f in m.faces if tuple(round(v, 6) + 0.0 for v in f.normal) == (0.0, -1.0))
    cover = door_cover(sweep, face.origin, face.along, face.normal, 50.0 + EYE_M)
    assert cover is not None
    box = _on_face(face, board)
    assert not overlaps(box, cover)
    # Without the door's travel the board took the wall right over the opening, where
    # the open door covers it.
    _, old = board_on(False)
    assert old is not None and old.centre != board.centre
    old_box = _on_face(face, old)
    assert overlaps(old_box, cover)


def test_a_door_model_that_is_no_slab_has_no_sweep() -> None:
    from saearth.generate.garage_signs import model_door_sweep

    assert model_door_sweep(0.0, 0.0, 0.0, 0.0, None) is None
    assert model_door_sweep(0.0, 0.0, 0.0, 0.0, [-2.5, 0.0, 0.0, 2.5, 0.0, 4.0]) is None
    got = model_door_sweep(1.0, 2.0, 3.0, 90.0, [-0.05, -2.5, -2.0, 0.05, 2.5, 2.0])
    assert got is not None and got.into == pytest.approx((0.0, 1.0))
