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
    garage_corners,
    pad_picture,
    plan_pads,
)
from saearth.generate.safe_houses import HouseGarage, HousePlan, plan_safe_houses
from saearth.writers.ipl import IplGarage, IplInst, parse_ipl
from test_restarts import flat, pick, street
from test_safe_houses import ROOMS, RULES, _houses


def _plan() -> HousePlan:
    blds = _houses()
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in blds]
    return plan_safe_houses(picks, blds, street(), flat, RULES, ROOMS, [], start=(0.0, 0.0))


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


def test_a_drive_in_garage_has_three_walls_a_roof_and_an_open_front() -> None:
    from saearth.generate.garagepads import SHELL_CLEAR_M, shell_mesh

    mesh, origin, door = shell_mesh(SHELL, flat)
    pos = np.asarray(mesh.positions) + np.asarray(origin)
    # No wall stands on the open side: no vertical face along y = 0 below the roof.
    low = pos[:, 2] < origin[2] + SHELL_CLEAR_M - 0.01
    open_side = np.isclose(pos[:, 1], 0.0) & low
    tris = np.asarray(mesh.triangles)
    on_open = [t for t in tris if open_side[t].all()]
    assert on_open == []
    # Walls reach the roof, the roof covers the whole footprint.
    assert pos[:, 2].max() >= origin[2] + SHELL_CLEAR_M
    assert np.isclose(pos[:, 0].min(), 0.0) and np.isclose(pos[:, 0].max(), 6.0)
    assert np.isclose(pos[:, 1].max(), 8.0)
    # The door spot is the middle of the open side, facing out (south, heading 180).
    assert door[:2] == (3.0, 0.0) and door[3] == pytest.approx(180.0)


def test_glue_writes_drive_in_garages_and_their_doors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    shells = plan_shells([("osm:way/50", SHELL)], flat)
    for doors, want in ((True, 2), (False, 1)):
        _, note = padglue.write((), tmp_path, tmp_path, maps, models, [], shells, doors)
        insts = [e for e in parse_ipl(maps / padglue.IPL_FILE) if isinstance(e, IplInst)]
        assert len(insts) == want and insts[0].model == shells[0].name
        if doors:
            assert insts[1].model == padglue.DOOR_MODEL and insts[1].id == padglue.DOOR_ID
        assert "drive-in garages: 1" in note
    assert (models / f"{shells[0].name}.dff").exists()


def test_a_garage_built_onto_a_house_takes_its_colours_and_a_driveway() -> None:
    from saearth.generate.garagepads import plan_driveways, plan_shells

    shell = ((0.0, 0.0), (6.0, 0.0), (6.0, 7.5), (0.0, 7.5))
    tint = ((200, 100, 50), (40, 40, 40))
    (plain,) = plan_shells([("a", shell)], flat)
    (tinted,) = plan_shells([("a", shell)], flat, {"a": tint})
    assert set(plain.mesh.colors or ()) != set(tinted.mesh.colors or ())
    assert len(set(tinted.mesh.colors or ())) == 2  # walls and roof
    (bay,) = plan_shells([("bay:x", shell)], flat, doorless=frozenset({"bay:x"}))
    assert bay.door is None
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
    """A Pay 'n' Spray bay is not a bare concrete pen: its own colours, and the service's
    name on a board over the opening, facing the street and reading left to right."""
    from saearth.build.glue import roadsignglue
    from saearth.catalog import looks, txdread
    from saearth.generate.garagepads import (
        BAY_TINT,
        SHELL_CLEAR_M,
        SHELL_ROOF_M,
        SIGN_BOARD_RGB,
        SIGN_TEXT_RGB,
        WALL_LOOK,
        bay_sign_for,
        bay_sign_picture,
        plan_shells,
    )
    from saearth.text.fonts import load_font_set

    assert bay_sign_for("bay:pay_n_spray/osm:way/5") == ("Pay 'n' Spray", "sae_gs_spray")
    assert bay_sign_for("built-bay:pay_n_spray/osm:way/5") is not None
    assert bay_sign_for("built-on:safe_house/osm:way/5") is None

    # Open side on y = 0 from x = 0 to 6; the garage runs back to y = 8.
    shell = ((0.0, 0.0), (6.0, 0.0), (6.0, 8.0), (0.0, 8.0))
    fid = "bay:pay_n_spray/osm:way/5"
    (bay,) = plan_shells(
        [(fid, shell)],
        flat,
        {fid: BAY_TINT},
        doorless=frozenset({fid}),
        signs={fid: "sae_gs_spray"},
    )
    assert bay.door is None and bay.sign is not None and bay.sign_name.startswith("saegn_")
    assert len(set(bay.mesh.colors or ())) == 2  # the bay's own walls and roof colours
    pos = np.asarray(bay.sign.positions) + np.asarray(bay.origin)
    # The board stands on the roof's front edge, over the whole opening, above the box.
    roof_top = np.asarray(bay.mesh.positions)[:, 2].max() + bay.origin[2]
    assert pos[:, 2].min() == pytest.approx(roof_top)
    assert roof_top >= bay.origin[2] + SHELL_CLEAR_M + SHELL_ROOF_M
    assert np.isclose(pos[:, 0].min(), 0.0) and np.isclose(pos[:, 0].max(), 6.0)
    front = pos[:4]
    assert (front[:, 1] < 0.0).all()  # a little out in front of the edge
    # Seen from the street (standing at -y, looking +y) west is on the left: the
    # picture's left edge (u = 0) is at the west end, its top row (v = 0) at the top.
    uv = np.asarray(bay.sign.uvs)[:4]
    assert front[np.argmin(uv[:, 0] + uv[:, 1])][0] == pytest.approx(0.0)
    assert front[np.argmin(uv[:, 1])][2] == pytest.approx(pos[:, 2].max())
    # The picture side faces out of the opening (towards -y).
    a, b, c = (front[i] for i in bay.sign.triangles[0])
    assert np.cross(b - a, c - a)[1] < 0.0

    pic = bay_sign_picture("Pay 'n' Spray", load_font_set())
    assert pic.shape == (128, 512, 4)
    colours = {tuple(int(v) for v in px[:3]) for px in pic.reshape(-1, 4)[::7]}
    assert SIGN_BOARD_RGB in colours and SIGN_TEXT_RGB in colours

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
    _, note = padglue.write((), tmp_path, tmp_path, maps, models, [], (bay,), True)
    insts = [e for e in parse_ipl(maps / padglue.IPL_FILE) if isinstance(e, IplInst)]
    assert [i.model for i in insts] == [bay.name, bay.sign_name]  # no door on a bay
    assert (models / f"{bay.sign_name}.dff").exists()
    assert "service bays with a name board: 1" in note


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
    (bay,) = glue.built_buildings(pre)
    assert bay.id == f"built-bay:{p.id}"
    (plan,) = glue.bay_garage_plans(pre, load_door_table(), flat)
    assert plan.pick_id == p.id and plan.garage_type == rule.garage_type
    for x, y in (plan.corner[:2], plan.front, plan.back[:2]):
        assert point_in_ring(x, y, bay.outer)
