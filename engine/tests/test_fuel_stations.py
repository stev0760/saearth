"""Every mapped fuel station and the stock arrangement of pumps under a canopy
(docs/spikes/75-fuel-stations.md). Synthetic data only: no game files."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import pytest

from saearth.generate.business import CanopyRule, fuel_sites, parse_front_table
from saearth.generate.fuel_stations import (
    PumpLayout,
    group_stations,
    layouts_from_stock,
    place_layout,
    pumps_for_length,
)
from saearth.model.buildings import Building, ring_centroid, signed_area


@dataclass(frozen=True)
class Cand:
    id: str
    x: float
    y: float
    building: str | None = None
    door: object | None = None
    match: str = "real"


def test_one_station_from_two_sources_and_picks_lead() -> None:
    door = object()
    cands = [
        Cand("fuel_station/osm:way/2", 0.0, 0.0, "b1", door=door),
        Cand("fuel_station/gers:aa", 0.0, 36.0, "b2", door=door),  # same station, 36 m
        Cand("fuel_station/gers:bb", 500.0, 0.0, "b3"),
        Cand("fuel_station/gers:cc", 900.0, 0.0, "b4", door=door),
        Cand("fuel_station/gers:dd", 960.0, 0.0, "b4"),  # same building, 60 m
        Cand("fuel_station/gers:ee", 2000.0, 0.0, None, match="substitute"),
    ]
    out = group_stations(cands, ["fuel_station/gers:bb"])
    assert [(s.id, s.pick) for s in out] == [
        ("fuel_station/gers:aa", None),
        ("fuel_station/gers:bb", "fuel_station/gers:bb"),
        ("fuel_station/gers:cc", None),
    ]
    assert out[0].members == ("fuel_station/gers:aa", "fuel_station/osm:way/2")
    assert out[2].members == ("fuel_station/gers:cc", "fuel_station/gers:dd")
    # Two stations at one junction 63 m apart stay two; the order of the input does
    # not matter.
    assert len(group_stations([Cand("a", 0.0, 0.0), Cand("b", 55.0, 31.0)], [])) == 2
    assert group_stations(list(reversed(cands)), ["fuel_station/gers:bb"]) == out


def test_layout_round_trip() -> None:
    # A stock canopy at (100, 200) turned 37 degrees, two pumps 2.8 m either side of it
    # along its long (y) axis, turned across it, 0.2 m up on its islands.
    h = 37.0
    r = math.radians(h)

    def world(lx: float, ly: float) -> tuple[float, float]:
        return (
            100 + lx * math.cos(r) - ly * math.sin(r),
            200 + lx * math.sin(r) + ly * math.cos(r),
        )

    # The canopy's floor is 3 m below its origin, the pump's base at its origin; the
    # second pump stands 0.3 m higher (a stock site on a slope): both take the lower.
    pumps = [
        (*world(0.0, 2.8), 7.2, h - 90.0, "pump"),
        (*world(0.0, -2.8), 7.5, h - 90.0, "pump"),
        (500.0, 500.0, 0.0, 0.0, "pump"),  # a pump elsewhere
    ]
    lays = layouts_from_stock(
        {"canopy": [(100.0, 200.0, 10.0, h)], "bare": [(0.0, 0.0, 0.0, 0.0)]},
        pumps,
        {"canopy": (-4.2, 4.2, -5.6, 5.6, -3.0), "bare": (-1.0, 1.0, -1.0, 1.0, 0.0)},
        {"pump": 0.0},
    )
    assert set(lays) == {"canopy"}
    lay = lays["canopy"]
    assert [p[:2] for p in lay.pumps] == [pytest.approx((0.0, -2.8)), pytest.approx((0.0, 2.8))]
    assert all(p[2] == pytest.approx(0.2) and p[3] == pytest.approx(-90.0) for p in lay.pumps)
    assert lay.models == ("pump", "pump")
    placed = place_layout(lay, 100.0, 200.0, h)
    got = sorted((round(x, 3), round(y, 3)) for x, y, _ in placed)
    want = sorted((round(x, 3), round(y, 3)) for x, y, _z, _h, _m in pumps[:2])
    assert got == want
    assert all(ph == pytest.approx((h - 90.0) % 360.0) for _x, _y, ph in placed)


def test_pumps_for_length() -> None:
    assert pumps_for_length(8.0, 3.1) == 2  # never fewer than the rule's count
    assert pumps_for_length(20.0, 3.1) == 3
    assert pumps_for_length(40.0, 3.1) == 6
    assert pumps_for_length(400.0, 3.1) == 8


def _box(bid: str, x: float, y: float, w: float, h: float, **kw: Any) -> Building:
    ring = np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], dtype=np.float64)
    b = Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class="house",
        building_tag="house",
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
    )
    return replace(b, **kw)


def test_a_stand_in_canopy_carries_its_stock_pumps() -> None:
    # Before spike 75 a station whose mapped canopy became a stock stand-in was dropped
    # ("a stock canopy stands there already") and the canopy stood with no pumps.
    roof = _box("r", -10.0, 12.0, 20.0, 9.0, type_class="canopy", building_tag="roof", roof="slab")
    shop = _box("s", -6.0, 30.0, 12.0, 10.0)
    rule = CanopyRule("fuel_station", "canopy_model", "pump_model", 2)
    lay = PumpLayout(
        "stock_canopy", ((0.0, -2.8, 0.2, -90.0), (0.0, 2.8, 0.2, -90.0)), ("pump", "pump")
    )

    def on(x: Any, y: Any) -> Any:
        return np.asarray(y, dtype=np.float64) < 4.0

    pick = ("f1", 0.0, 29.5, 180.0, 29.5)
    sites, failed = fuel_sites(
        [pick],
        rule,
        (-8.0, 8.0, -6.5, 5.0),
        [roof, shop],
        None,
        on_carriage=on,
        canopies={"f1": roof},
        standins={"r": ("Stock_Canopy", 0.0, 16.5, 90.0)},
        layouts={"stock_canopy": lay},
    )
    assert not failed
    (s,) = sites
    assert s.model is None and s.standin == "r" and s.mapped == "r"
    assert s.pump_dz == (0.2, 0.2) and s.pump_models == ("pump", "pump")
    got = sorted((round(x, 3) + 0.0, round(y, 3) + 0.0) for x, y, _ in s.pumps)
    assert got == [(-2.8, 16.5), (2.8, 16.5)]


def test_a_placed_stock_canopy_takes_the_stock_layout() -> None:
    from saearth.generate import forecourts as fc

    shop = _box("s", -6.0, 30.0, 12.0, 10.0)
    rule = CanopyRule("fuel_station", "canopy_model", "pump_model", 2)

    def on(x: Any, y: Any) -> Any:
        return np.asarray(y, dtype=np.float64) < 4.0

    frule = fc.ForecourtRule("fuel_station", depth_m=16.0, width_m=20.0, drive_m=7.0)
    site = fc.ForecourtSite("f1", "fuel_station", 0.0, 30.0, 180.0, building="s")
    (court,), _ = fc.plan_forecourts([site], [frule], [shop], on)
    corners = tuple((sx * 5.0, sy * 4.0, 0.1, 0.0) for sx in (-1, 1) for sy in (-1, 1))
    lay = PumpLayout("canopy_model", corners, ("pump",) * 4)
    sites, failed = fuel_sites(
        [("f1", 0.0, 29.5, 180.0, 29.5)],
        rule,
        (-8.0, 8.0, -6.5, 5.0),
        [shop],
        None,
        forecourts={"f1": court},
        on_carriage=on,
        layouts={"CANOPY_MODEL": lay},
    )
    assert not failed
    (s,) = sites
    assert s.model == "canopy_model" and len(s.pumps) == 4 and s.pump_dz == (0.1,) * 4
    assert sorted(s.pumps) == sorted(place_layout(lay, s.x, s.y, s.heading_deg))


def test_canopy_line_reads_stock_pumps_and_signs() -> None:
    table = parse_front_table(
        "canopy fuel_station model=a small=b pumps=p pump_count=2 stock_pumps=p,q signs=s1,s2\n"
    )
    c = table.canopy_for("fuel_station")
    assert c is not None and c.stock_pumps == ("p", "q") and c.signs == ("s1", "s2")


def test_invented_prices_are_stable_and_close() -> None:
    from saearth.generate.fuel_signs import SignRule, parse_sign_rule, prices

    rule = parse_sign_rule(
        "fuelsign fuel_station unit=gallon word=Gas regular=3.19 spread=0.30 step=0.20 "
        "grades=REGULAR|PLUS|PREMIUM name_face=A board_face=B prices_face=C\n"
    )
    assert rule.word == "Gas" and rule.faces == {"name": "a", "board": "b", "prices": "c"}
    a = prices(rule, "map", "fuel_station/osm:way/1")
    assert a == prices(rule, "map", "fuel_station/osm:way/1")
    assert [g for g, _p, _t in a] == ["REGULAR", "PLUS", "PREMIUM"]
    values = [float(p) for _g, p, _t in a]
    assert values[1] == pytest.approx(values[0] + 0.2) and values[2] == pytest.approx(
        values[0] + 0.4
    )
    regs = [float(prices(rule, "map", f"s{k}")[0][1]) for k in range(50)]
    assert min(regs) >= 3.19 - 0.15 - 1e-9 and max(regs) <= 3.19 + 0.15 + 1e-9
    assert len(set(regs)) > 10  # stations of one map differ by a few cents
    assert SignRule().word == "Gas"


def test_sign_stands_beside_the_driveway_off_the_road() -> None:
    from saearth.generate.fuel_signs import sign_spot

    def on(x: Any, y: Any) -> Any:
        return np.asarray(y, dtype=np.float64) < 4.0  # the carriageway

    def walk(x: Any, y: Any) -> Any:
        yy = np.asarray(y, dtype=np.float64)
        return (yy >= 4.0) & (yy < 6.0)  # a sidewalk along it

    def blocked(x: Any, y: Any) -> Any:
        xx = np.asarray(x, dtype=np.float64)
        yy = np.asarray(y, dtype=np.float64)
        pad = (np.abs(xx) <= 10.0) & (yy >= 6.0) & (yy <= 30.0)
        return walk(x, y) | pad

    # Forecourt front at (0, 30) facing the street (south), 26 m to the carriageway.
    spot = sign_spot((0.0, 30.0), (0.0, -1.0), 26.0, 10.0, 3.5, (8.0, 3.0), on, blocked)
    assert spot is not None
    x, y, h = spot
    assert abs(x) >= 10.0 + 1.0 + 4.0 - 1e-9  # beside the pad, never in the entrance
    assert 6.0 + 1.5 <= y <= 15.0  # behind the sidewalk, by the road
    assert h == pytest.approx(270.0)  # its faces (model x) to the street (-y)
    # Nowhere free: no sign.
    assert (
        sign_spot(
            (0.0, 30.0), (0.0, -1.0), 26.0, 10.0, 3.5, (8.0, 3.0), on, lambda x, y: np.array([True])
        )
        is None
    )


def _two_atomic_sign(tmp: Any) -> bytes:
    from rwfury import (
        BinMeshPLG,
        BinMeshSplit,
        Dff,
        DffAtomic,
        DffFrame,
        DffGeometry,
        DffMaterial,
        MorphTarget,
    )

    def quad(z0: float, tex: str) -> DffGeometry:
        v = [(-1.0, 0.0, z0), (1.0, 0.0, z0), (1.0, 0.0, z0 + 1.0), (-1.0, 0.0, z0 + 1.0)]
        n = [(0.0, -1.0, 0.0)] * 4
        tris = [(0, 1, 2, 0), (0, 2, 3, 0)]
        return DffGeometry(
            flags=0x76,
            num_uv_sets=1,
            vertices=v,
            normals=n,
            triangles=tris,
            texcoord_sets=[[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]],
            vertex_colors=[(255, 255, 255, 255)] * 4,
            materials=[DffMaterial(color=(255, 255, 255, 255), texture_name=tex)],
            bounding_sphere=(0.0, 0.0, z0 + 0.5, 1.5),
            morph_targets=[MorphTarget((0.0, 0.0, z0 + 0.5, 1.5), v, n)],
            bin_mesh=BinMeshPLG(0, [BinMeshSplit(0, [0, 1, 2, 0, 2, 3])]),
        )

    d = Dff()
    d.rw_version = 0x1803FFFF
    d.frames = [
        DffFrame(name="", parent=-1),
        DffFrame(name="pole", parent=0),
        DffFrame(name="board", position=(0.0, 0.0, 5.0), parent=1),
    ]
    d.geometries = [quad(0.0, "board_tex"), quad(-4.0, "pole_tex")]
    d.atomics = [DffAtomic(2, 0, 5), DffAtomic(1, 1, 5)]
    d.lights = []
    d.uv_animations = []
    d.collision = None
    path = tmp / "two.dff"
    d.to_file(str(path))
    return bytes(path.read_bytes())


def test_the_pole_sign_is_written_as_one_atomic(tmp_path: Any) -> None:
    # The game draws one atomic of an object: the stock sign's two (pole, board above
    # on a child frame) become one (docs/spikes/75). Write, read back, compare.
    from rwfury import Dff

    from saearth.build.glue.fuelglue import one_atomic_sign

    raw = _two_atomic_sign(tmp_path)
    one_atomic_sign(raw, tmp_path / "pole.dff", keep_top=False)
    d = Dff.from_file(str(tmp_path / "pole.dff"))
    assert len(d.atomics) == 1 and len(d.geometries) == 1
    assert [m.texture_name for m in d.geometries[0].materials] == ["pole_tex"]
    one_atomic_sign(raw, tmp_path / "both.dff", keep_top=True)
    d = Dff.from_file(str(tmp_path / "both.dff"))
    (g,) = d.geometries
    assert len(d.atomics) == 1 and [m.texture_name for m in g.materials] == [
        "pole_tex",
        "board_tex",
    ]
    assert len(g.vertices) == 8 and len(g.triangles) == 4
    # The board keeps its place above the pole (its frame's offset), material 1.
    assert max(v[2] for v in g.vertices) == pytest.approx(6.0)
    assert sorted({t[3] for t in g.triangles}) == [0, 1]
    assert g.bin_mesh is not None and sum(len(s.indices) for s in g.bin_mesh.splits) == 12


def test_the_pole_alone_loses_the_boards_collision() -> None:
    # The named sign is the pole alone: the sphere of the logo board above it goes, the
    # bounds shrink to what is left; the stock look keeps it all.
    from rwfury import ColBounds, ColBox, ColModel, ColSphere, ColSurface

    from saearth.build.glue.fuelglue import trim_collision

    surf = ColSurface(material=0, flag=0, brightness=0, light=0)

    def entry() -> Any:
        m = ColModel(name="sign")
        m.bounds = ColBounds(
            center=(0.0, 0.0, 2.0), radius=8.0, min=(-4.0, -1.5, -5.0), max=(4.0, 1.5, 9.0)
        )
        m.boxes = [ColBox(min=(-0.5, -1.4, -5.0), max=(0.5, 1.4, 3.0), surface=surf)]
        m.spheres = [
            ColSphere(center=(0.0, 0.0, 3.4), radius=1.5, surface=surf),
            ColSphere(center=(0.0, 0.0, 6.1), radius=1.5, surface=surf),
        ]
        return m

    pole = trim_collision(entry(), 4.9)
    assert [s.center[2] for s in pole.spheres] == [3.4]
    assert pole.bounds.max[2] == pytest.approx(4.9)
    assert pole.bounds.min[0] == pytest.approx(-1.5) and pole.bounds.max[0] == pytest.approx(1.5)
    whole = trim_collision(entry(), 8.94)
    assert len(whole.spheres) == 2 and whole.bounds.max[2] == pytest.approx(9.0)


def test_every_station_without_its_full_kit_is_a_finding() -> None:
    # Nothing dropped silently (docs/spikes/75): no canopy, no sign, not built at all.
    from types import SimpleNamespace

    from saearth.build.glue.bizfronts import fuel_summary

    def site(pid: str, model: str | None, sign: tuple[str, float, float, float] | None) -> Any:
        return SimpleNamespace(
            pick_id=pid, standin=None, mapped=None, model=model, pumps=[1, 2], sign=sign
        )

    sites = [
        site("fuel_station/a", "canopy", ("pole", 0.0, 0.0, 0.0)),
        site("fuel_station/b", None, ("pole", 9.0, 0.0, 0.0)),
        site("fuel_station/c", "canopy", None),
    ]
    plan = SimpleNamespace(
        resolved=[],
        failed=[],
        fuel_failed=[("fuel_station/d", "no paved forecourt to stand on")],
        fuel_sign_missing={"fuel_station/c": "no free spot by the road"},
    )
    canopy = SimpleNamespace(model="canopy", pumps="pump")
    fuel_summary(plan, sites, [], {}, canopy)  # type: ignore[no-untyped-call]
    found = "\n".join(plan.fuel_findings)
    assert "fuel_station/a" not in found
    assert "fuel_station/b: no room for a canopy" in found
    assert "fuel_station/c: built without a pole sign (no free spot by the road)" in found
    assert "fuel_station/d: not built (no paved forecourt to stand on)" in found
