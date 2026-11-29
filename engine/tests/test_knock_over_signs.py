"""Sign posts that knock over like the stock sign poles (docs/spikes/44-knock-over-signs.md):
which posts become dynamic, their object.dat row, collision, origin and colours."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from saearth.build.glue import roadsignglue as rsg
from saearth.generate.roadsign_rules import load_roadsign_rules
from saearth.writers.objectdat import RESPONSE_LAMPPOST, format_row, parse_row


def post(pid: str, kind: str, wall: bool = False):  # type: ignore[no-untyped-def]
    return SimpleNamespace(id=pid, kind=kind, wall=wall)


def test_choose_dynamic_order_cap_and_exclusions() -> None:
    posts = [
        post("b", "name"),
        post("a", "speed"),
        post("c", "control"),
        post("d", "warn"),  # stock warning: its own stock row
        post("e", "text"),  # two-legged board: fixed, as the stock overhead boards
        post("f", "name", wall=True),  # on a wall: stays
        post("g", "rail"),
    ]
    assert rsg.choose_dynamic(posts, None) == {"a", "b", "c", "g"}
    assert rsg.choose_dynamic(posts, 2) == {"c", "b"}  # control first, then names
    assert rsg.choose_dynamic(posts, 0) == set()
    assert rsg.choose_dynamic(list(reversed(posts)), 3) == rsg.choose_dynamic(posts, 3)


def test_knock_over_row_is_the_stock_sign_pole() -> None:
    """The values of the stock ``noparkingsign1`` / ``CE_hairpinL`` rows (written here as
    numbers, read from the user's file once; no stock line is in the repo)."""
    row = rsg.knock_over_row("saers_stop")
    assert (row.mass, row.turn_mass, row.air_resistance, row.elasticity) == (30, 50, 0.99, 0.05)
    assert (row.percent_submerged, row.uproot_limit, row.damage_multiplier) == (50, 100, 1.0)
    assert row.damage_effect == 0 and row.special_response == RESPONSE_LAMPPOST
    assert row.camera_avoid == 1 and row.causes_explosion == 0 and row.fx_type == 0
    assert parse_row(format_row(row)) == row


def test_sign_model_origin_collision_and_colours() -> None:
    rules = load_roadsign_rules(None)
    face = rules.faces["stop"]
    mesh, cs = rsg.sign_mesh(face, "t", None, 2.1, "saersf_pole")
    pos = np.asarray(mesh.positions)
    assert pos[:, 2].min() == pytest.approx(0.0)  # origin at the post foot
    assert abs(pos[:, 0]).max() <= face.width / 2 + 1e-6
    # Collision a moving model needs: spheres (tested against the ground's faces), all
    # on the stock sign poles' surface, clear of the ground at rest.
    assert len(cs.spheres) >= 3 and len(cs.boxes) == 2
    assert {s for *_, s in cs.boxes} | {s for *_, s in cs.spheres} == {rsg.LAMP_POST_SURFACE}
    assert all(c[2] - r > 0.1 for c, r, _ in cs.spheres)
    assert cs.boxes[0][0][2] == 0.0
    # No full-white prelit colour; the post and the plate back take the stock pole metal.
    cols = np.asarray(mesh.colors)
    assert cols[:, :3].max() <= rsg.FACE_DAY[0]
    textures = {m.texture for m in mesh.materials}
    assert {"t", "saersf_pole"} <= textures


def test_night_set_is_dark_not_glowing() -> None:
    day = np.array([rsg.FACE_DAY, rsg.POLE_DAY], dtype=np.uint8)
    night = rsg.night_set(day)
    assert night.shape == day.shape
    ratio = night[:, :3].astype(float) / day[:, :3]
    assert np.all((ratio > 0.3) & (ratio < 0.45))  # stock sign poles: 0.31 to 0.36
    assert np.array_equal(night[:, 3], day[:, 3])


def test_name_post_carries_its_blades() -> None:
    blades = [("saersn_0", 1.0, 0.22, 2.6, 0.0), ("saersn_1", 1.0, 0.22, 2.86, 90.0)]
    mesh, cs = rsg.name_post_mesh(3.05, blades, "saersf_pole")
    pos = np.asarray(mesh.positions)
    fm = np.asarray(mesh.face_materials)
    tri = np.asarray(mesh.triangles)
    tex = [m.texture for m in mesh.materials]
    for name, w, _h, z, turn in blades:
        k = tex.index(name)
        pts = pos[np.unique(tri[fm == k])]
        assert pts[:, 2].mean() == pytest.approx(z)
        # The second blade is turned a quarter: it runs along y, not x.
        spread = np.ptp(pts[:, :2], axis=0)
        assert spread[0 if turn == 0.0 else 1] == pytest.approx(w, abs=1e-6)
    assert pos[:, 2].min() == pytest.approx(0.0)
    assert len(cs.spheres) >= 3


def test_sign_dff_round_trip_with_night_set(tmp_path: Path) -> None:
    from saearth.catalog.dffread import read_dff
    from saearth.writers.dff import write_dff

    rules = load_roadsign_rules(None)
    mesh, _ = rsg.sign_mesh(rules.faces["stop"], "t", None, 2.1, "saersf_pole")
    night = rsg.night_set(mesh.colors)
    path = tmp_path / "saers_stop.dff"
    write_dff(mesh, path, model_name="saers_stop", night_colors=night)
    geo = read_dff(path.read_bytes()).geometries[0]
    assert geo.has_night_colours and geo.prelit is not None and geo.night is not None
    assert np.array_equal(np.sort(geo.night[:, 0]), np.sort(night[:, 0]))
    assert geo.prelit[:, :3].max() <= rsg.FACE_DAY[0]


def test_map_dummies_counts_rows_by_name(tmp_path: Path) -> None:
    install = tmp_path / "game"
    (install / "data").mkdir(parents=True)
    (install / "data" / "object.dat").write_text(
        "; header\r\n"
        "lamp_a\t600.0,\t4000.0\t0.99,\t0.05,\t50.0,\t240.0,\t1.0,\t0,\t1,\t0,\t0,\t0\r\n"
        "* ;end\r\n",
        encoding="latin-1",
    )
    maps = tmp_path / "maps"
    maps.mkdir()
    inst = (
        "inst\n1, lamp_a, 0, 1, 2, 3, 0, 0, 0, 1, -1\n2, house, 0, 1, 2, 3, 0, 0, 0, 1, -1\nend\n"
    )
    (maps / "props00.ipl").write_text(inst, encoding="ascii")
    (maps / "roadsigns00.ipl").write_text(inst, encoding="ascii")  # the signs' own: left out
    assert rsg.map_dummies(install, maps) == 1
    room, used = rsg.dummy_room(install, maps)
    assert used == 1
    assert room == rsg.DUMMY_MAP_SHARE - rsg.DUMMY_OUTSIDE_MAP - rsg.DUMMY_MARGIN - 1


def test_utility_poles_stay_solid_and_signs_are_ours() -> None:
    """The kit's wooden pole has no object.dat row in the user's file (a building: solid,
    as a tree), and no row we add names a stock model (game files: skipped unless
    SAEARTH_SA_INSTALL is set)."""
    install = os.environ.get("SAEARTH_SA_INSTALL")
    if not install:
        pytest.skip("SAEARTH_SA_INSTALL is not set")
    from saearth.writers.objectdat import row_names

    names = row_names((Path(install) / "data" / "object.dat").read_text(encoding="latin-1"))
    kit = (Path(__file__).resolve().parents[2] / "data" / "kit" / "stock-kit.txt").read_text(
        encoding="utf-8"
    )
    poles = [ln.split()[3].lower() for ln in kit.splitlines() if ln.startswith("kit model pole")]
    assert poles and not set(poles) & names
    assert "noparkingsign1" in names and "lamppost1" in names


def test_object_dat_names_reads_rows_without_a_comma(tmp_path: Path) -> None:
    """Stock rows like ``mlamppost<tab>600.0,...`` have no comma after the name; the game
    reads them (commas are spaces), so must we. Rows after the ``*`` line are not read."""
    from saearth.build.glue.stock import object_dat_names

    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "object.dat").write_text(
        "; header, with commas\r\n"
        "mlamppost\t\t600.0,\t\t4000.0\t\t0.99,\t0.05,\t50.0,\t240.0,\t1.0,\t200,\t1,\t0,\t0,\t0\r\n"
        "lamppost1,\t\t600.0,\t\t4000.0\t\t0.99,\t0.05,\t50.0,\t240.0,\t1.0,\t200,\t1,\t0,\t0,\t0\r\n"
        "a51_jetdoor \t99999.0,\t99999.0\t0.99,\t0.1,\t50.0,\t0.0,\t1.0,\t0,\t4,\t1,\t0,\t0\r\n"
        "* ;end of file\r\n"
        "after,\t30.0,\t50.0,\t0.99,\t0.05,\t50.0,\t100.0,\t1.0,\t0,\t1,\t1,\t0,\t0\r\n",
        encoding="latin-1",
    )
    assert object_dat_names(tmp_path) == {"mlamppost", "lamppost1", "a51_jetdoor"}


def test_record_limits_writes_the_pool_the_map_needs(tmp_path: Path) -> None:
    from saearth.writers import mapsettings

    assert rsg.record_limits(tmp_path, rsg.DUMMY_POOL_STOCK) == {}
    assert not (tmp_path / mapsettings.FILE_NAME).exists()
    # An existing file keeps its other sections.
    mapsettings.write_settings(
        tmp_path / mapsettings.FILE_NAME,
        mapsettings.MapSettings(trains=mapsettings.TrainSettings(freight_only=True)),
    )
    need = rsg.record_limits(tmp_path, 2900)
    assert need == {"dummies": 2900, "dummy_stock_pool": 2500, "dummy_raised_pool": rsg.DUMMY_POOL}
    back = mapsettings.read_settings((tmp_path / mapsettings.FILE_NAME).read_text("ascii"))
    assert back.limits == mapsettings.LimitSettings(rsg.DUMMY_POOL, 2900)
    assert back.trains.freight_only
    with pytest.raises(ValueError):
        rsg.record_limits(tmp_path, rsg.DUMMY_MAP_SHARE + 1)


def test_limits_section_round_trip() -> None:
    from saearth.writers import mapsettings

    s = mapsettings.MapSettings(limits=mapsettings.LimitSettings(4000, 2945))
    text = mapsettings.settings_text(s)
    assert "[limits]\ndummy_pool=4000\ndummies=2945\n" in text
    assert mapsettings.read_settings(text) == s
    assert "[limits]" not in mapsettings.settings_text(mapsettings.MapSettings())
    with pytest.raises(mapsettings.MapSettingsError):
        mapsettings.settings_text(
            mapsettings.MapSettings(limits=mapsettings.LimitSettings(2500, 2600))
        )


def test_plugin_raises_the_pool_the_engine_assumes() -> None:
    """The engine's raised Dummys pool is the plugin's ``kDummyPool`` (read from the
    plugin source, which patches the push at 0x5510CE)."""
    src = (Path(__file__).resolve().parents[2] / "plugin" / "src" / "main.cpp").read_text(
        encoding="utf-8"
    )
    assert f"constexpr unsigned kDummyPool = {rsg.DUMMY_POOL};" in src
    assert f"constexpr unsigned kDummyPoolStock = {rsg.DUMMY_POOL_STOCK};" in src
    assert "{0x5510CF, kDummyPoolStock, kDummyPool}" in src
