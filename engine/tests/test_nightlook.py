"""Night colours and lights of generated models (saearth.generate.nightlook)."""

from __future__ import annotations

from collections.abc import Sequence
from types import SimpleNamespace

import numpy as np

from saearth.generate import nightlook as nl
from saearth.generate.atlas import Cell
from saearth.writers.mesh import Material, MeshArrays
from saearth.writers.twodfx import LIGHT_AT_NIGHT


def _quads(textures: Sequence[str | None], colour=(120, 120, 120, 255), uvs=None) -> MeshArrays:  # type: ignore[no-untyped-def]
    pos: list[tuple[float, float, float]] = []
    tri: list[tuple[int, int, int]] = []
    fm: list[int] = []
    for i, _ in enumerate(textures):
        x = 10.0 * i
        b = len(pos)
        pos += [(x, 0, 0), (x + 3, 0, 0), (x + 3, 0, 3), (x, 0, 3)]
        tri += [(b, b + 1, b + 2), (b, b + 2, b + 3)]
        fm += [i, i]
    n = len(pos)
    return MeshArrays(
        positions=np.array(pos, dtype=float),
        triangles=np.array(tri, dtype=np.int64),
        face_materials=np.array(fm, dtype=np.int64),
        materials=tuple(Material(texture=t) for t in textures),
        uvs=np.zeros((n, 2)) if uvs is None else uvs,
        colors=np.tile(np.array(colour, dtype=np.uint8), (n, 1)),
    )


def _lum(c: np.ndarray) -> float:
    return float(0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2])


def test_night_factor_by_surface_kind() -> None:
    arr = _quads(["sae_g_grass_field", "sae_r_asphalt", "sae_f_brick_wall", "saesign", None])
    rules = nl.NightRules(texture_kind={"sae_f_brick_wall": "building"})
    night = nl.night_colours(arr, rules, "ground")
    assert night is not None and night.shape == (20, 4)
    day = _lum(np.array([120, 120, 120]))
    got = [_lum(night[4 * i].astype(float)) / day for i in range(5)]
    assert abs(got[0] - 26 / 89) < 0.02  # terrain, bluish
    assert night[0, 2] > night[0, 0]
    assert abs(got[1] - 30 / 80) < 0.02  # road
    assert abs(got[2] - 34 / 67) < 0.02  # building
    assert abs(got[3] - 1.0) < 0.02  # sign keeps its day colour
    assert abs(got[4] - 26 / 89) < 0.02  # untextured ground
    assert (night[:, 3] == 255).all()


def test_walls_and_doors_take_the_building_factor_only_panes_are_lit() -> None:
    # Spike 47 (reports 100-103): shopfront and door bays are walls at night; only the
    # pane quads light up, at a fixed warm colour whatever their dark day colour.
    names = ["sae_f_x_shop_30", "sae_p_pane"] + [f"sae_f_x_door_{i}" for i in range(60)]
    kinds = {"sae_f_x_shop_30": "shop", "sae_p_pane": "pane", **{n: "door" for n in names[2:]}}
    arr = _quads(names, colour=(40, 36, 30, 255))
    night = nl.night_colours(arr, nl.NightRules(texture_kind=kinds), "ground")
    assert night is not None
    day = _lum(np.array([40, 36, 30]))
    for q in [0, *range(2, 62)]:
        assert abs(_lum(night[4 * q].astype(float)) / day - 34 / 67) < 0.03
    pane = night[4].astype(float)
    assert tuple(pane[:3]) == nl.PANE_NIGHT
    assert 140 < _lum(pane) < 200 and pane[0] > pane[2]
    faces = nl.face_kinds(arr, nl.NightRules(texture_kind=kinds), "ground")
    lit = int((faces[4:] == "door_lit").sum()) // 2
    assert 0.15 < lit / 60 < 0.6  # porch coronas still on a seeded share
    # The same doors every time (rule 8).
    again = nl.face_kinds(arr, nl.NightRules(texture_kind=kinds), "ground")
    assert (faces == again).all()


def test_atlas_pages_are_classified_by_their_cells() -> None:
    plan = SimpleNamespace(
        pages=("sae_a0",),
        page_sizes=((256, 256),),
        cells={
            "sae_f_x_shop_30": Cell(page=0, x=0, y=0, width=96, height=224, k_u=1, k_v=1),
            "svc_bar": Cell(page=0, x=128, y=0, width=96, height=224, k_u=1, k_v=1),
        },
    )
    uvs = np.array([[0.1, 0.5]] * 4 + [[0.8, 0.5]] * 4)
    arr = _quads(["sae_a0", "sae_a0"], uvs=uvs)
    arr = MeshArrays(
        positions=arr.positions,
        triangles=arr.triangles,
        face_materials=np.zeros(4, dtype=np.int64),
        materials=(Material(texture="sae_a0"),),
        uvs=uvs,
        colors=arr.colors,
    )
    rules = nl.NightRules(texture_kind={"sae_f_x_shop_30": "shop", "svc_bar": "sign"}, atlas=plan)
    faces = nl.face_kinds(arr, rules, "ground")
    assert faces.tolist() == ["shop", "shop", "sign", "sign"]


def test_lights_over_signs_and_shops_capped_and_stable() -> None:
    names = ["svc_a", "sae_f_x_shop_30"] + ["svc_b"] * 70
    kinds = {"sae_f_x_shop_30": "shop"}
    arr = _quads(names)
    lights = nl.lights_for(arr, nl.NightRules(texture_kind=kinds), "ground")
    assert len(lights) == 36  # quads 10 m apart: every other one within the 12 m gap
    xy = np.array([light.position[:2] for light in lights])
    d = np.hypot(*(xy[:, None, :] - xy[None, :, :]).transpose(2, 0, 1))
    assert d[np.triu_indices(len(xy), 1)].min() >= nl.MIN_LIGHT_GAP_M
    many = nl.lights_for(_quads(["svc_b"] * 120), nl.NightRules(), "ground")
    assert len(many) == nl.MAX_LIGHTS_PER_MODEL
    assert all(light.point_light_range == 0.0 for light in lights)
    assert all(light.flags1 == LIGHT_AT_NIGHT for light in lights)
    assert lights == nl.lights_for(arr, nl.NightRules(texture_kind=kinds), "ground")
    # Above the piece and a little in front of it (the quads face -y).
    assert lights[0].position[2] > 2.5 and lights[0].position[1] < 0


def test_facade_kinds_from_looks() -> None:
    looks = SimpleNamespace(
        specs={
            "f/brick/shop@3.0": SimpleNamespace(texture="t_shop"),
            "f/brick/shopdoor@3.0": SimpleNamespace(texture="t_shopdoor"),
            "f/brick/door@3.0": SimpleNamespace(texture="t_door"),
            "f/brick/garage@3.0": SimpleNamespace(texture="t_garage"),
            "f/brick/upper": SimpleNamespace(texture="t_upper"),
            "p/pane": SimpleNamespace(texture="sae_p_pane"),
            "r/slate": SimpleNamespace(texture="sae_r_slate"),
        }
    )
    kinds = nl.facade_kinds(looks, [SimpleNamespace(name="svc_awning")])
    assert kinds == {
        "t_shop": "shop",
        "t_shopdoor": "shop",
        "t_door": "door",
        "t_garage": "building",
        "t_upper": "building",
        "sae_p_pane": "pane",
        "sae_r_slate": "building",
        "svc_awning": "sign",
    }


def test_lit_windows_are_warm_dimmer_than_shop_panes_and_seeded() -> None:
    # Spike 47 follow-up: house and upper-storey windows have their own night colour.
    names = ["sae_p_window", "sae_p_pane", "sae_f_x_upper"]
    kinds = {"sae_p_window": "window", "sae_p_pane": "pane", "sae_f_x_upper": "building"}
    arr = _quads(names, colour=(40, 36, 30, 255))
    night = nl.night_colours(arr, nl.NightRules(texture_kind=kinds), "ground")
    assert night is not None
    assert tuple(night[0, :3]) == nl.WINDOW_NIGHT
    assert 120 < _lum(night[0].astype(float)) < _lum(night[4].astype(float))
    assert night[0, 0] > night[0, 2]  # warm
    assert nl.facade_kinds(SimpleNamespace(specs={"p/window": SimpleNamespace(texture="w")})) == {
        "w": "window"
    }
    counts = [nl.window_count(f"b{i}", "house") for i in range(2000)]
    dark = counts.count(0) / len(counts)
    assert abs(dark - nl.WINDOW_DARK_SHARE) < 0.05
    assert set(counts) == {0, 1, 2, 3}
    assert counts == [nl.window_count(f"b{i}", "house") for i in range(2000)]  # rule 8
    assert nl.window_count("b1", "church") == 0 and nl.window_count("b1", "industrial") == 0
