"""Safe-house garage pads (docs/spikes/46, task 6). Synthetic data only (no game files)."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

from saearth.build.glue import garagepads as padglue
from saearth.build.glue import houses as glue
from saearth.generate.garagepads import (
    LINE_RGB,
    PAD_LIFT_M,
    TEXTURE,
    GarageDoor,
    garage_corners,
    pad_picture,
    plan_pads,
)
from saearth.generate.safe_houses import HouseGarage, HousePlan, plan_safe_houses
from saearth.writers.ipl import IplGarage, IplInst, heading_from_quaternion, parse_ipl
from test_restarts import flat, pick, street
from test_safe_houses import ROOMS, RULES, _houses


def _plan() -> HousePlan:
    blds = _houses()
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in blds]
    # The open pad is only made where the user asks for it.
    pads = {p.id: "pad" for p in picks}
    return plan_safe_houses(
        picks, blds, street(), flat, RULES, ROOMS, [], start=(0.0, 0.0), garage_choice=pads
    )


def _slope(x: float, y: float) -> float:
    return 10.0 + 0.05 * x - 0.02 * y


def _turned_garage(deg: float) -> HouseGarage:
    """A 5.0 x 6.5 m box turned by ``deg``."""
    a = math.radians(deg)
    ux, uy = math.cos(a), math.sin(a)
    vx, vy = -uy, ux
    sx, sy = 100.0, 200.0
    return HouseGarage(
        "s123456",
        16,
        (sx, sy, 9.5),
        (sx + 5.0 * ux, sy + 5.0 * uy),
        (sx + 6.5 * vx, sy + 6.5 * vy, 13.5),
    )


@pytest.mark.parametrize("deg", [0.0, 33.0, 90.0, 211.0])
def test_pad_is_the_garage_box_footprint(deg: float) -> None:
    g = _turned_garage(deg)
    plan = HousePlan((dataclasses.replace(_plan().houses[0], garage=g),))
    (pad,) = plan_pads(plan, _slope)
    want = garage_corners(g)
    assert pad.corners == want
    # The mesh's outer corners are the box corners (within 1 cm), draped on the ground.
    pos = np.asarray(pad.mesh.positions) + np.asarray(pad.origin)
    for cx, cy in want:
        d = np.hypot(pos[:, 0] - cx, pos[:, 1] - cy)
        k = int(np.argmin(d))
        assert d[k] < 0.01
        assert pos[k, 2] == pytest.approx(_slope(cx, cy) + PAD_LIFT_M, abs=1e-3)
    # Nothing outside the box: every vertex is inside the parallelogram.
    (sx, sy), (fx, fy), _, (bx, by) = want
    u = np.array([fx - sx, fy - sy])
    v = np.array([bx - sx, by - sy])
    rel = pos[:, :2] - np.array([sx, sy])
    a = rel @ u / (u @ u)
    b = rel @ v / (v @ v)
    assert a.min() >= -1e-4 and a.max() <= 1 + 1e-4 and b.min() >= -1e-4 and b.max() <= 1 + 1e-4
    # Faces point up.
    p = np.asarray(pad.mesh.positions)
    for t in pad.mesh.triangles[:4]:
        n = np.cross(p[t[1]] - p[t[0]], p[t[2]] - p[t[0]])
        assert n[2] > 0
    assert pad.mesh.material.texture == TEXTURE


def test_every_garage_gets_one_pad_and_garages_are_unchanged(tmp_path: Path) -> None:
    plan = _plan()
    before = plan.to_json()
    pads = plan_pads(plan, flat)
    assert plan.to_json() == before
    with_garage = [h for h in plan.houses if h.garage is not None]
    assert with_garage and len(pads) == len(with_garage)
    assert len({p.name for p in pads}) == len(pads)
    # The garage line of the IPL is what it was.
    path = tmp_path / "safehouses.ipl"
    glue.write_ipl(plan, path)
    grge = [e for e in parse_ipl(path) if isinstance(e, IplGarage)]
    for h in with_garage:
        g = h.garage
        assert g is not None
        e = next(e for e in grge if e.name == g.name)
        assert (round(e.x1, 2), round(e.y1, 2)) == (round(g.corner[0], 2), round(g.corner[1], 2))


def test_pads_are_deterministic() -> None:
    assert plan_pads(_plan(), _slope) == plan_pads(_plan(), _slope)


def test_pad_picture_has_the_edge_line() -> None:
    rng = np.random.default_rng(3)
    tarmac = rng.integers(40, 90, size=(64, 64, 4), dtype=np.uint8)
    img = pad_picture(tarmac, 5.0, 6.5)
    assert img.shape == (256, 256, 4)
    line = np.array(LINE_RGB, dtype=np.uint8)
    for edge in (img[0], img[-1], img[:, 0], img[:, -1]):
        assert (edge[:, :3] == line).all()
    middle = img[100:150, 100:150, :3]
    assert not (middle == line).all(axis=-1).any()
    assert (img[..., 3] == 255).all()
    assert np.array_equal(img, pad_picture(tarmac, 5.0, 6.5))


def test_glue_writes_models_and_placements(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from saearth.build.glue import roadsignglue
    from saearth.catalog import looks, txdread

    class Pool:
        def __init__(self) -> None:
            self.next = 18000

        def take(self, n: int) -> list[int]:
            out = list(range(self.next, self.next + n))
            self.next += n
            return out

    monkeypatch.setattr(roadsignglue, "_pool", lambda *a: Pool())
    monkeypatch.setattr(looks, "gather_textures", lambda *a: ({padglue.TARMAC_LOOK: object()}, []))
    monkeypatch.setattr(txdread, "decode_rgba", lambda *a: np.full((32, 32, 4), 60, dtype=np.uint8))
    maps, models = tmp_path / "maps", tmp_path / "models"
    maps.mkdir()
    models.mkdir()
    pads = plan_pads(_plan(), flat)
    lines, note = padglue.write(pads, tmp_path, tmp_path, maps, models, [])
    assert [k for k, _ in lines] == ["COLFILE", "IDE", "IPL"]
    assert (models / f"{padglue.TXD}.txd").exists()
    for p in pads:
        assert (models / f"{p.name}.dff").exists()
    insts = [e for e in parse_ipl(maps / padglue.IPL_FILE) if isinstance(e, IplInst)]
    assert [i.model for i in insts] == [p.name for p in pads]
    ide = (maps / padglue.IDE_FILE).read_text(encoding="ascii").splitlines()
    assert ide[0] == "objs" and ide[-1] == "end" and len(ide) == len(pads) + 2
    assert "garage pads" in note


SHELL = ((0.0, 0.0), (6.0, 0.0), (6.0, 8.0), (0.0, 8.0))  # open side along y = 0


HOUSE_DOOR = GarageDoor(
    "burbdoor2",
    13188,
    4.82,
    2.6,
    0.1,
    1.3,
    "CE_payspray",
    "burbdoor2.dff",
    "countn2.col",
    80.0,
    2048,
)
SPRAY_DOOR = GarageDoor(
    "CE_safedoor01", 13817, 4.5, 3.05, 0.25, 1.69, "lahills_safe1", "d.dff", "c.col"
)


def _fake_door_files(install: object, doors: object) -> dict[str, tuple[bytes, object]]:
    """The door files of the user's gta3.img, for a test without the game."""
    from saearth.writers.col import build_col_model

    return {
        d.model: (
            b"model of " + d.model.encode(),
            build_col_model(None, model_name=d.model, cover=[(0.0, 0.0, 0.0), (1.0, 1.0, 1.0)]),
        )
        for d in doors  # type: ignore[attr-defined]
    }


def _faces_on_front(mesh, origin, below: float) -> list[tuple[float, float]]:  # type: ignore[no-untyped-def]
    """(x from, x to) of every upright face in the plane of the open side (y = 0) that
    reaches below ``below``."""
    pos = np.asarray(mesh.positions) + np.asarray(origin)
    out = []
    for t in np.asarray(mesh.triangles):
        p = pos[t]
        if np.allclose(p[:, 1], 0.0) and np.ptp(p[:, 2]) > 0.01 and p[:, 2].min() < below:
            out.append((round(float(p[:, 0].min()), 2), round(float(p[:, 0].max()), 2)))
    return sorted(set(out))


def test_a_drive_in_garage_has_three_walls_a_roof_and_an_open_front() -> None:
    from saearth.generate.garagepads import SHELL_CLEAR_M, SLAB_UP_M, shell_mesh

    mesh, origin, door = shell_mesh(SHELL, flat)
    pos = np.asarray(mesh.positions) + np.asarray(origin)
    # The floor is level, just over the highest ground under the garage (x = 6).
    slab = flat(6.0, 0.0) + SLAB_UP_M
    # Without a door no wall stands on the open side.
    assert _faces_on_front(mesh, origin, slab + SHELL_CLEAR_M - 0.01) == []
    # Walls reach the roof, the roof covers the whole footprint.
    assert pos[:, 2].max() >= slab + SHELL_CLEAR_M
    assert np.isclose(pos[:, 0].min(), 0.0) and np.isclose(pos[:, 0].max(), 6.0)
    assert np.isclose(pos[:, 1].max(), 8.0)
    # The door spot is the middle of the open side, a little inside it, on the floor,
    # facing out (south, heading 180).
    assert door[:2] == (3.0, 0.1) and door[3] == pytest.approx(180.0)
    assert door[2] == pytest.approx(slab)


def test_a_garage_with_a_door_is_closed_round_it_and_has_a_level_floor() -> None:
    """The owner's garage (2026-11-29): the door too wide for the garage, a gap over
    it, the grass of a slope for a floor. The front wall is built round the door, the
    roof follows the door's height, and the floor is a level slab with an apron."""
    from saearth.generate.garagepads import (
        APRON_MIN_M,
        DOOR_LAP_M,
        LINTEL_M,
        SHELL_ROOF_M,
        SLAB_UP_M,
        door_fits,
        plan_shells,
        shell_mesh,
    )

    def slope(x: float, y: float) -> float:
        return 10.0 + 0.05 * x - 0.02 * y  # rises to the east, falls to the back

    door = HOUSE_DOOR
    assert door_fits(SHELL, door)
    mesh, origin, spot = shell_mesh(SHELL, slope, None, door)
    pos = np.asarray(mesh.positions) + np.asarray(origin)
    tris = np.asarray(mesh.triangles)
    slab = slope(6.0, 0.0) + SLAB_UP_M  # the highest ground under the garage
    # The floor: one level face over the whole footprint, at the slab's height.
    level = [
        t
        for t in tris
        if np.allclose(pos[t][:, 2], slab)
        and np.ptp(pos[t][:, 0]) > 5.9
        and np.ptp(pos[t][:, 1]) > 7.9
    ]
    assert level
    # The door stands on the floor, in the middle of the open side, just inside it.
    assert spot[:2] == (3.0, 0.1) and spot[2] == pytest.approx(slab)
    # The front wall: a cheek on each side of an opening a little smaller than the
    # door, so the door laps it; nothing in the opening below the door's top.
    half = door.width / 2 - DOOR_LAP_M
    head = slab + door.height - DOOR_LAP_M
    cheeks = _faces_on_front(mesh, origin, head - 0.01)
    assert cheeks == [(0.0, round(3.0 - half, 2)), (round(3.0 + half, 2), 6.0)]
    # Over the door the wall goes on to the roof: no gap at the top.
    over = [
        t
        for t in tris
        if np.allclose(pos[t][:, 1], 0.0)
        and pos[t][:, 2].min() == pytest.approx(head)
        and np.ptp(pos[t][:, 0]) == pytest.approx(2 * half)
    ]
    under = slab + door.height + LINTEL_M
    assert over and max(pos[t][:, 2].max() for t in over) == pytest.approx(under)
    assert pos[:, 2].max() == pytest.approx(under + SHELL_ROOF_M)
    # The roof slab is closed at its edges (an upright face on the back edge too).
    assert any(
        np.allclose(pos[t][:, 1], 8.0) and pos[t][:, 2].min() == pytest.approx(under) for t in tris
    )
    # The apron: out in front of the opening, from the floor down into the ground.
    front = pos[pos[:, 1] < -0.5]
    assert len(front) and front[:, 1].min() <= -APRON_MIN_M
    far = front[np.isclose(front[:, 1], front[:, 1].min())]
    assert (far[:, 2] < [slope(x, y) for x, y, _ in far]).all()
    # A door wider than the open side is left out and the front stays open.
    narrow = ((0.0, 0.0), (4.5, 0.0), (4.5, 8.0), (0.0, 8.0))
    assert not door_fits(narrow, door)
    (open_front,) = plan_shells([("a", narrow)], slope, door=door)
    assert open_front.door is None and open_front.door_model is None
    # A service bay takes its own, taller door, and is taller for it.
    (tall,) = plan_shells([("bay:x", SHELL)], slope, door=door, doors={"bay:x": SPRAY_DOOR})
    (low,) = plan_shells([("a", SHELL)], slope, door=door)
    assert tall.door_model == SPRAY_DOOR and low.door_model == door
    tops = [float(np.asarray(sh.mesh.positions)[:, 2].max()) for sh in (tall, low)]
    assert tops[0] - tops[1] == pytest.approx(SPRAY_DOOR.height - door.height)
    # A thick door stands further in, its front face still behind the wall.
    assert tall.door is not None and tall.door[1] == pytest.approx(0.25 / 2 + 0.05)


def test_glue_writes_drive_in_garages_and_their_doors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from rwfury import Col

    from saearth.build.glue import roadsignglue
    from saearth.catalog import looks, txdread
    from saearth.generate.garagepads import WALL_LOOK, plan_shells

    class Pool:
        def __init__(self) -> None:
            self.next = 18000

        def take(self, n: int) -> list[int]:
            out = list(range(self.next, self.next + n))
            self.next += n
            return out

    monkeypatch.setattr(roadsignglue, "_pool", lambda *a: Pool())
    monkeypatch.setattr(
        looks,
        "gather_textures",
        lambda *a: ({padglue.TARMAC_LOOK: object(), WALL_LOOK: object()}, []),
    )
    monkeypatch.setattr(txdread, "decode_rgba", lambda *a: np.full((32, 32, 4), 60, dtype=np.uint8))
    maps, models = tmp_path / "maps", tmp_path / "models"
    maps.mkdir()
    models.mkdir()
    shells = plan_shells([("osm:way/50", SHELL)], flat, door=HOUSE_DOOR)
    monkeypatch.setattr(padglue, "_door_files", _fake_door_files)
    for doors, want in ((True, 2), (False, 1)):
        lines, note = padglue.write((), tmp_path, tmp_path, maps, models, [], shells, doors)
        # The door model is defined by the map itself, under an id of its own (the
        # stock exterior model lists are not loaded: placed by its stock id the game
        # crashed on launch), in an IDE of its own that goes before the first IPL line.
        assert (("IDE_EARLY", padglue.DOOR_IDE) in lines) == doors
        assert (maps / padglue.DOOR_IDE).exists() == doors
        insts = [e for e in parse_ipl(maps / padglue.IPL_FILE) if isinstance(e, IplInst)]
        assert len(insts) == want and insts[0].model == shells[0].name
        if doors:
            d = insts[1]
            assert d.model == HOUSE_DOOR.model and d.id != HOUSE_DOOR.model_id
            ide = (maps / padglue.DOOR_IDE).read_text(encoding="ascii").splitlines()
            assert ide == ["objs", f"{d.id}, burbdoor2, CE_payspray, 150, 2048", "end"]
            assert (models / "burbdoor2.dff").read_bytes() == b"model of burbdoor2"
            own = (maps / padglue.IDE_FILE).read_text(encoding="ascii")
            assert f"{d.id}," not in own  # defined once
            # The door's collision is in the map's collision file (0.7.5 added it and
            # then emptied the list: the game crashed loading the garages), and the
            # build's own check finds nothing placed without collision.
            solid = {m.name for m in Col.from_bytes((maps / padglue.COL_FILE).read_bytes()).models}
            assert {"burbdoor2", shells[0].name} <= solid
            assert padglue.bare_placements(maps) == []
            # With the door's collision taken out again, the writer's own check
            # names the door.
            whole = (maps / padglue.COL_FILE).read_bytes()
            less = Col.from_bytes(whole)
            less.models = [m for m in less.models if m.name != "burbdoor2"]
            (maps / padglue.COL_FILE).write_bytes(less.to_bytes())
            assert padglue.bare_placements(maps) == [(d.id, "burbdoor2")]
            (maps / padglue.COL_FILE).write_bytes(whole)
            # Standing on the floor (the model's origin is at its middle), turned so
            # that its own +X points into the garage: the slab, which lies across
            # its own Y, then closes the opening and swings up and in as the stock
            # Pay 'n' Spray door does (docs/spikes/77: it stood edge-on, half sunk).
            x, y, z, _ = shells[0].door or (0.0, 0.0, 0.0, 0.0)
            assert (d.x, d.y) == (x, y) and d.z == pytest.approx(z + HOUSE_DOOR.origin_up)
            turn = math.radians(heading_from_quaternion(d.qx, d.qy, d.qz, d.qw))
            own_x = (math.cos(turn), math.sin(turn))
            cx, cy = shells[0].origin[:2]
            into = (cx - x, cy - y)
            n = math.hypot(*into)
            assert own_x[0] * into[0] / n + own_x[1] * into[1] / n == pytest.approx(1.0)
            # The door's travel that keeps the name board clear of it
            # (``shell_sweep``) is measured on the door as written here.
            from saearth.generate.garagepads import shell_sweep

            sweep = shell_sweep(SHELL, flat, HOUSE_DOOR)
            assert sweep is not None and sweep.into == pytest.approx(own_x, abs=1e-6)
            assert sweep.origin == pytest.approx((d.x, d.y, d.z), abs=1e-3)
        assert "drive-in garages: 1" in note
        assert ("1 stock doors (burbdoor2)" in note) == doors
    assert (models / f"{shells[0].name}.dff").exists()
    # A door is read from the catalogue's record of the model: a garage door, a slab
    # across its own Y, its origin at its middle.
    rec = {
        "name": "burbdoor2",
        "id": 13188,
        "flags": 2048,
        "txd": "CE_payspray",
        "draw_distance": 80.0,
        "dff": {"entry": "burbdoor2.dff"},
        "col": {"bbox": [-0.05, -2.41, -1.3, 0.05, 2.41, 1.3], "entry": "countn2.col"},
    }
    assert padglue.door_from_record(rec) == HOUSE_DOOR
    # Its collision box is kept whole: where the door goes as it opens.
    door = padglue.door_from_record(rec)
    assert door is not None and door.box == (-0.05, -2.41, -1.3, 0.05, 2.41, 1.3)
    assert padglue.door_from_record({**rec, "flags": 0}) is None  # the game would not move it
    turned = {**rec, "col": {"bbox": [-2.0, 0.0, -1.5, 2.0, 0.0, 1.5], "entry": "c.col"}}
    assert padglue.door_from_record(turned) is None
    assert padglue.door_from_record(None) is None
    assert padglue.door_from_record({**rec, "dff": None}) is None  # nothing to copy
    # A model the map already defines is not defined a second time.
    (maps / "terrain.ide").write_text("objs\n19825, CE_spraydoor1, ce_payspray, 299, 2176\nend\n")
    assert padglue.defined_names(maps) == {"ce_spraydoor1"}


def test_a_garage_built_onto_a_house_takes_its_colours_and_a_driveway() -> None:
    from saearth.generate.garagepads import plan_driveways, plan_shells

    shell = ((0.0, 0.0), (6.0, 0.0), (6.0, 7.5), (0.0, 7.5))
    tint = ((200, 100, 50), (40, 40, 40))
    (plain,) = plan_shells([("a", shell)], flat)
    (tinted,) = plan_shells([("a", shell)], flat, {"a": tint})
    assert set(plain.mesh.colors or ()) != set(tinted.mesh.colors or ())
    assert len(set(tinted.mesh.colors or ())) == 3  # walls, roof and floor
    (bay,) = plan_shells([("bay:x", shell)], flat, doorless=frozenset({"bay:x"}), door=HOUSE_DOOR)
    assert bay.door is None and bay.door_model is None
    (drive,) = plan_driveways([("a", ((1.4, 0.0), (4.6, 0.0), (4.6, -9.0), (1.4, -9.0)))], flat)
    assert drive.mesh.material.texture == "sae_gdrv"
    us = [uv[0] for uv in drive.mesh.uvs or ()]
    vs = [uv[1] for uv in drive.mesh.uvs or ()]
    assert max(us) == pytest.approx(3.2 / 4.0) and max(vs) == pytest.approx(9.0 / 4.0)


def test_a_garage_service_bay_stands_round_its_box() -> None:
    from saearth.generate.garagepads import bay_shell
    from saearth.generate.shop_doors import GaragePlan

    g = GaragePlan("p", "pay_n_spray", 8, (0.0, 0.0, 1.0), (6.0, 0.0), (0.0, 8.0, 5.0), "saeg000")
    shell = bay_shell(g)
    assert shell[0] == (-0.3, 0.0) and shell[1] == (6.3, 0.0)
    assert shell[2] == (6.3, 8.0) and shell[3] == (-0.3, 8.0)


def test_a_service_bay_says_what_it_is(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A Pay 'n' Spray bay is not a bare concrete pen: the stock garage door closes it,
    the game's own sign of the service stands over the door, facing the street, its
    business's name board is on the wall over the door, and it has its own colours."""
    from saearth.build.glue import roadsignglue
    from saearth.catalog import looks, txdread
    from saearth.catalog.looks import load_look_table
    from saearth.generate.garage_signs import NamePicture, sign_look
    from saearth.generate.garagepads import BAY_TINT, LINTEL_M, SHELL_ROOF_M, plan_shells
    from saearth.generate.shop_doors import load_door_table

    # The sign is the game's own picture, named by the garage line and the look table
    # (names only).
    table = load_look_table()
    spray = sign_look(load_door_table().garage_for("pay_n_spray"), table)
    assert spray is not None and spray.texture == "laspryshpsig1"
    assert (spray.width, spray.height) == (3.6, 1.8)

    # Open side on y = 0 from x = 0 to 6; the garage runs back to y = 8.
    shell = ((0.0, 0.0), (6.0, 0.0), (6.0, 8.0), (0.0, 8.0))
    fid = "bay:pay_n_spray/osm:way/5"
    picture = np.full((64, 256, 4), 200, dtype=np.uint8)
    name = NamePicture("osm:way/5", "Todd's Auto Body", picture)
    (bay,) = plan_shells(
        [(fid, shell)],
        flat,
        {fid: BAY_TINT},
        signs={fid: spray},
        door=HOUSE_DOOR,
        doors={fid: SPRAY_DOOR},
        names={fid: name},
    )
    assert bay.door is not None and bay.door_model == SPRAY_DOOR  # its service's own door
    assert bay.notes == ()
    brand, board = bay.signs
    assert brand.what == "brand" and brand.name.startswith("saegn_")
    assert board.what == "name" and board.name.startswith("saegm_")
    assert brand.look == "sign_pay_n_spray" and brand.texture == spray.build_texture
    assert len(set(bay.mesh.colors or ())) == 3  # the bay's own walls and roof, the floor
    pos = np.asarray(brand.mesh.positions) + np.asarray(brand.origin)
    # The sign stands on the roof's front edge, centred on the opening, twice as wide
    # as high (the stock picture's shape).
    roof_top = np.asarray(bay.mesh.positions)[:, 2].max() + bay.origin[2]
    assert pos[:, 2].min() == pytest.approx(roof_top)
    assert roof_top >= bay.origin[2] + SPRAY_DOOR.height + LINTEL_M + SHELL_ROOF_M
    assert pos[:, 0].min() == pytest.approx(3.0 - 3.6 / 2)
    assert pos[:, 0].max() == pytest.approx(3.0 + 3.6 / 2)
    assert pos[:, 2].max() - pos[:, 2].min() == pytest.approx(1.8)
    front = pos[:4]
    assert (front[:, 1] < 0.0).all()  # a little out in front of the edge
    # Seen from the street (standing at -y, looking +y) west is on the left: the
    # picture's left edge (u = 0) is at the west end, its top row (v = 0) at the top.
    uv = np.asarray(brand.mesh.uvs)[:4]
    assert front[np.argmin(uv[:, 0] + uv[:, 1])][0] == pytest.approx(3.0 - 3.6 / 2)
    assert front[np.argmin(uv[:, 1])][2] == pytest.approx(pos[:, 2].max())
    # The picture side faces out of the opening (towards -y); the back is dark.
    a, b, c = (front[i] for i in brand.mesh.triangles[0])
    assert np.cross(b - a, c - a)[1] < 0.0
    colours = brand.mesh.colors or []
    assert colours[0] == (255, 255, 255, 255) and max(colours[4][:3]) < 100
    # The name board: on the wall over the door, under the roof's top, 4 : 1, facing
    # the street, never lower than the top of the opening.
    npos = np.asarray(board.mesh.positions) + np.asarray(board.origin)
    head = bay.origin[2] + SPRAY_DOOR.height
    assert npos[:, 2].min() >= head - 0.05 and npos[:, 2].max() <= roof_top
    width = npos[:, 0].max() - npos[:, 0].min()
    assert width == pytest.approx(4.0 * (npos[:, 2].max() - npos[:, 2].min()))
    assert width >= 4.0 * 0.55 and (npos[:4, 1] < 0.0).all()
    assert board.picture is picture and board.shown == "Todd's Auto Body"
    # A narrow opening takes a narrower sign, never wider than the opening; one too
    # narrow for the sign takes none and says so.
    (narrow,) = plan_shells(
        [(fid, ((0.0, 0.0), (3.0, 0.0), (3.0, 8.0), (0.0, 8.0)))], flat, signs={fid: spray}
    )
    xs = np.asarray(narrow.signs[0].mesh.positions)[:, 0]
    assert xs.max() - xs.min() == pytest.approx(2.6)
    (tiny,) = plan_shells(
        [(fid, ((0.0, 0.0), (2.0, 0.0), (2.0, 8.0), (0.0, 8.0)))], flat, signs={fid: spray}
    )
    assert tiny.signs == () and "left out" in tiny.notes[0]
    # An open front has no wall over its opening: no name board, and the note says so.
    (open_front,) = plan_shells([(fid, shell)], flat, names={fid: name})
    assert open_front.signs == () and "open front" in open_front.notes[0]

    class Pool:
        def __init__(self) -> None:
            self.next = 18000

        def take(self, n: int) -> list[int]:
            out = list(range(self.next, self.next + n))
            self.next += n
            return out

    wanted: list[set[str]] = []

    def gather(
        install: object, table: object, names: set[str]
    ) -> tuple[dict[str, object], list[str]]:
        wanted.append(set(names))
        return ({name: object() for name in names if name != "missing"}, [])

    monkeypatch.setattr(roadsignglue, "_pool", lambda *a: Pool())
    monkeypatch.setattr(looks, "gather_textures", gather)
    monkeypatch.setattr(txdread, "decode_rgba", lambda *a: np.full((32, 64, 4), 60, dtype=np.uint8))
    maps, models = tmp_path / "maps", tmp_path / "models"
    maps.mkdir()
    models.mkdir()
    monkeypatch.setattr(padglue, "_door_files", _fake_door_files)
    _, note = padglue.write((), tmp_path, tmp_path, maps, models, [], (bay,), True)
    assert "sign_pay_n_spray" in wanted[0]  # read from the user's own install
    insts = [e for e in parse_ipl(maps / padglue.IPL_FILE) if isinstance(e, IplInst)]
    assert [i.model for i in insts] == [bay.name, SPRAY_DOOR.model, brand.name, board.name]
    assert (models / f"{brand.name}.dff").exists() and (models / f"{board.name}.dff").exists()
    written = txdread.read_txd((models / f"{padglue.TXD}.txd").read_bytes())
    assert {brand.texture, board.texture} <= {t.name for t in written}
    assert "service bays with the stock sign: 1" in note
    assert "1 stock signs, 1 name boards" in note
    assert "1 stock doors (CE_safedoor01)" in note


def test_a_pay_n_spray_too_big_for_its_stock_garage_gets_a_bay_on_its_side() -> None:
    """The business stays; a drive-in bay is built onto its side, open to the road,
    with the service's own garage box inside (docs/spikes/74)."""
    from saearth.generate.shop_doors import load_door_table
    from saearth.model.buildings import point_in_ring
    from test_house_garages import make as gmake
    from test_restarts import pick

    shop = gmake("osm:way/5", -20, 6.0, 40, 30, "retail", "retail")  # 2 m forecourt
    rule = next(g for g in load_door_table().garages if g.stock is not None)
    p = pick(rule.service, "osm:way/5", 0.0, 20.0, "osm:way/5")
    pre = glue.garage_bays([p], [(p.id, "too big")], [shop], street(), flat)
    (key,) = pre
    fact = pre[key]
    assert key == "bay:" + p.id and fact.kind == "bay" and fact.driveway
    # The pick takes no second garage in front of its business.
    assert glue.bay_pick_ids(pre) == {p.id}
    assert glue.bay_pick_ids({"osm:way/9": fact}) == frozenset()
    (bay,) = glue.built_buildings(pre)
    assert bay.id == f"built-bay:{p.id}"
    (plan,) = glue.bay_garage_plans(pre, load_door_table(), flat)
    assert plan.pick_id == p.id and plan.garage_type == rule.garage_type
    for x, y in (plan.corner[:2], plan.front, plan.back[:2]):
        assert point_in_ring(x, y, bay.outer)


def test_a_map_that_places_an_undefined_model_does_not_build(tmp_path: Path) -> None:
    """0.7.4 placed its garage doors by their stock ids. A map loads only its own model
    lists and the game's generic ones, so the game crashed on launch at the first
    placement with no definition. The build now refuses such a map."""
    from saearth.build.pipeline import undefined_placements

    install, out = tmp_path / "game", tmp_path / "out"
    maps = out / "data" / "maps" / "saearth"
    maps.mkdir(parents=True)
    (install / "data" / "maps" / "generic").mkdir(parents=True)
    (install / "data" / "default.dat").write_text("IDE DATA\\DEFAULT.IDE\n")
    (install / "data" / "default.ide").write_text("objs\n300, stockthing, generic, 100, 0\nend\n")
    (install / "data" / "maps" / "generic" / "dynamic2.ide").write_text(
        "objs\n1508, DYN_GARAGE_DOOR, dyn_garage, 100, 2176\nend\n"
    )
    (maps / "garagedoors.ide").write_text("objs\n19000, burbdoor2, CE_payspray, 150, 2048\nend\n")
    (maps / "garagepads.ide").write_text("objs\n19001, saegs_x, saegpad, 150, 0\nend\n")
    dat = (
        "IDE DATA\\MAPS\\generic\\dynamic2.IDE\n"
        "IDE data\\maps\\saearth\\garagedoors.ide\n"
        "IPL DATA\\MAP.ZON\n"
        "IDE data\\maps\\saearth\\garagepads.ide\n"
        "IPL data\\maps\\saearth\\garagepads.ipl\n"
    )
    tail = "0, 0, 0, 0, 0, 0, 0, 1, -1"
    rows = [
        f"19001, saegs_x, {tail}",
        f"19000, burbdoor2, {tail}",
        f"1508, DYN_GARAGE_DOOR, {tail}",
        f"300, stockthing, {tail}",
    ]
    good = "\n".join(["inst", *rows, "end"]) + "\n"
    (maps / "garagepads.ipl").write_text(good)
    assert undefined_placements(dat, out, install, maps) == []
    # The stock id of a model the map does not define, twice: reported once.
    bad = "\n".join(["inst", *rows, *[f"13188, burbdoor2, {tail}"] * 2, "end"]) + "\n"
    (maps / "garagepads.ipl").write_text(bad)
    assert undefined_placements(dat, out, install, maps) == [("garagepads.ipl", 13188, "burbdoor2")]
