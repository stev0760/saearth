"""Safe houses, the weather sequence and the save folder settings
(docs/spikes/32-weather-and-safe-houses.md). Synthetic data only (no game files)."""

from __future__ import annotations

import dataclasses
import struct
from collections import Counter
from pathlib import Path

import pytest

from saearth.build.glue import houses as glue
from saearth.generate.safe_houses import (
    HousePlan,
    HouseRulesError,
    house_id,
    load_house_rules,
    parse_house_rules,
    plan_safe_houses,
)
from saearth.model.buildings import Building, point_in_ring
from saearth.model.weather import load_weather_table
from saearth.model.weather_cycle import (
    CYCLE_LENGTH,
    RAIN_TYPES,
    entry_counts,
    hour_kinds,
    weather_cycle,
)
from saearth.scm import houses as sh
from saearth.scm.minimal import (
    OP_RELEASE_WEATHER,
    OP_SET_WEATHER_TO_APPROPRIATE_TYPE_NOW,
    StockTables,
    build_minimal_scm,
)
from saearth.scm.shops import ShopEntry, ShopTable
from saearth.writers import mapsettings
from saearth.writers.ipl import IplEnex, IplGarage, parse_ipl
from test_restarts import flat, make, pick, street

RULES = load_house_rules()
ROOMS = {"SVLASM", "SVSFSM", "SVLAMD", "SVVGMD", "SVSFMD", "SVCUNT", "SVSFBG", "SVHOT1"}

# --------------------------------------------------------------------------------------
# Weather
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("profile", [p.id for p in load_weather_table().profiles])
def test_weather_cycle_follows_the_mix(profile: str) -> None:
    mix = load_weather_table().profile(profile).mix  # type: ignore[union-attr]
    cycle = weather_cycle(mix, "some-map")
    assert len(cycle.types) == CYCLE_LENGTH
    assert all(0 <= t <= 22 for t in cycle.types)
    # What the player sees per hour, read from consecutive pairs, matches the counts.
    seen = Counter(hour_kinds(cycle.types))
    for kind, n in cycle.counts.items():
        assert seen.get(kind, 0) == n, (kind, seen, cycle.counts)
    # Lightning (two rain entries in a row) only where the mix has storms.
    pairs = sum(
        cycle.types[k] in RAIN_TYPES and cycle.types[(k + 1) % CYCLE_LENGTH] in RAIN_TYPES
        for k in range(CYCLE_LENGTH)
    )
    assert (pairs > 0) == (cycle.counts["storm"] > 0)
    if mix["sunny"] > 0:
        assert cycle.types[0] in (13, 14)  # a new game starts sunny


@pytest.mark.parametrize(
    "mix",
    [
        *(p.mix for p in load_weather_table().profiles),
        {"rain": 1},
        {"cloudy": 1, "rain": 1},
        {"fog": 2, "storm": 1, "rain": 1},
        {"sunny": 1, "rain": 3},
    ],
)
def test_weather_counts_are_what_the_player_gets(mix: dict[str, float]) -> None:
    for seed in range(200):
        cycle = weather_cycle(mix, f"map-{seed}")
        assert Counter(hour_kinds(cycle.types)) == Counter(
            {k: n for k, n in cycle.counts.items() if n}
        )
        assert sum(cycle.counts.values()) == CYCLE_LENGTH
        target = entry_counts(mix)
        dry = {"sunny", "cloudy", "fog", "sandstorm"}
        for kind in dry:
            assert cycle.counts[kind] == target[kind]
        assert cycle.counts["rain"] + cycle.counts["storm"] == target["rain"] + target["storm"]


def test_weather_cycle_is_deterministic_and_seeded() -> None:
    mix = {"sunny": 5, "cloudy": 3, "rain": 1, "fog": 1}
    a = weather_cycle(mix, "lock-haven-pa")
    assert a == weather_cycle(dict(mix), "lock-haven-pa")
    assert a.types != weather_cycle(mix, "cochem-de").types
    assert a.counts == weather_cycle(mix, "cochem-de").counts


def test_entry_counts_keep_rare_kinds_and_storm_pairs() -> None:
    counts = entry_counts({"sunny": 99, "storm": 0.1, "fog": 0.1})
    assert sum(counts.values()) == CYCLE_LENGTH
    assert counts["storm"] == 2 and counts["fog"] == 1
    assert entry_counts({"cloudy": 1})["cloudy"] == CYCLE_LENGTH


def test_script_releases_the_weather_only_when_asked() -> None:
    plain = build_minimal_scm((0.0, 0.0, 5.0))
    released = build_minimal_scm((0.0, 0.0, 5.0), weather=True)
    assert struct.pack("<H", OP_RELEASE_WEATHER) not in plain
    assert struct.pack("<H", OP_RELEASE_WEATHER) in released
    assert struct.pack("<H", OP_SET_WEATHER_TO_APPROPRIATE_TYPE_NOW) in released
    assert b"\xb6\x01\x04\x01" in plain and b"\xb6\x01\x04\x01" not in released


def test_map_settings_round_trip_weather_and_saves(tmp_path: Path) -> None:
    cycle = weather_cycle({"sunny": 3, "rain": 1}, "m")
    s = mapsettings.MapSettings(
        weather=mapsettings.WeatherSettings(cycle.types),
        saves=mapsettings.SaveSettings("lock-haven-pa", "0123456789abcdef", 42000, 1),
    )
    path = tmp_path / mapsettings.FILE_NAME
    mapsettings.write_settings(path, s)
    assert mapsettings.read_settings(path.read_text(encoding="ascii")) == s
    plain = mapsettings.MapSettings()
    assert "[weather]" not in mapsettings.settings_text(plain)
    assert mapsettings.read_settings(mapsettings.settings_text(plain)) == plain
    with pytest.raises(mapsettings.MapSettingsError):
        mapsettings.settings_text(
            mapsettings.MapSettings(weather=mapsettings.WeatherSettings((1, 2)))
        )
    with pytest.raises(mapsettings.MapSettingsError):
        mapsettings.settings_text(
            mapsettings.MapSettings(saves=mapsettings.SaveSettings("Bad Id", "zz", 0, 0))
        )


def test_fingerprint_follows_the_save_relevant_files(tmp_path: Path) -> None:
    (tmp_path / "data" / "script").mkdir(parents=True)
    (tmp_path / "data" / "script" / "main.scm").write_bytes(b"abc")
    (tmp_path / "data" / "gta.dat").write_text("IPL x\n")
    (tmp_path / "saearth-places.txt").write_text("spawn 0 0 ground\n")
    a = glue.fingerprint(tmp_path, "g2")
    assert a == glue.fingerprint(tmp_path, "g2") and len(a) == 16
    (tmp_path / "saearth-places.txt").write_text("other\n")
    assert glue.fingerprint(tmp_path, "g2") == a  # teleports are not in a save
    (tmp_path / "data" / "script" / "main.scm").write_bytes(b"abd")
    assert glue.fingerprint(tmp_path, "g2") != a
    build = glue.finish_settings(tmp_path, "Lock Haven, PA", weather_cycle({"sunny": 1}, "x"))
    text = (tmp_path / mapsettings.FILE_NAME).read_text(encoding="ascii")
    got = mapsettings.read_settings(text)
    assert got.saves.map_id == "lock-haven--pa" and got.saves.build == build
    assert got.saves.gate_global == sh.G_SAVE_GATE and got.saves.gate_value == sh.SAVE_GATE_VALUE
    assert got.weather.types == (13,) * 64


# --------------------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------------------


def test_shipped_rules_load() -> None:
    assert {m for m, _ in RULES.rooms} >= {"SVLASM", "SVHOT1"}
    assert len(RULES.garage_types) == len(set(RULES.garage_types)) == 16
    assert 5 not in RULES.garage_types  # Pay 'n' Spray
    assert RULES.savespots is not None and RULES.savespots.count == 18


@pytest.mark.parametrize(
    "text",
    [
        "room SVLASM size=huge",
        "room SVLASM size=small",  # no size line for small
        "size small max_area=10 base=x ref_area=1",
        "lorem",
        "door radius_max=3",
    ],
)
def test_rules_reject(text: str) -> None:
    with pytest.raises(HouseRulesError):
        parse_house_rules(text, "bad")


# --------------------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------------------


def _houses(n: int = 3, gap: float = 60.0, depth: float = 20.0) -> list[Building]:
    """Houses north of a street along y = 0, front walls ``depth`` m from its centre."""
    return [make(f"osm:way/{k}", -100 + k * gap, depth, 10, 9) for k in range(n)]


def test_houses_get_doors_prices_rooms_and_a_starter() -> None:
    blds = _houses()
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in blds]
    plan = plan_safe_houses(picks, blds, street(), flat, RULES, ROOMS, [], start=(0.0, 0.0))
    assert len(plan.houses) == 3
    starter = plan.starter
    assert starter is not None and starter.price == 0
    # The house nearest the start (0, 0): the building at x 20..30.
    assert starter.building == "osm:way/2"
    for h in plan.houses:
        assert h.id == house_id(h.pick_id) and h.room in ROOMS
        assert not point_in_ring(h.door[0], h.door[1], make("x", -100, 20, 10, 9).outer)
        assert h.door[1] == pytest.approx(19.0) and h.exit[1] == pytest.approx(16.0)
        assert 1.0 <= h.radius <= 3.0
        if not h.starter:
            assert 5000 <= h.price <= 150000 and h.price % 1000 == 0
    # Same input, same plan (rule 8); another pick set keeps a house's room and id.
    again = plan_safe_houses(picks, blds, street(), flat, RULES, ROOMS, [], start=(0.0, 0.0))
    assert again == plan
    fewer = plan_safe_houses(picks[:2], blds, street(), flat, RULES, ROOMS, [])
    for h in fewer.houses:
        same = next(o for o in plan.houses if o.pick_id == h.pick_id)
        assert h.id == same.id
        if h.starter == same.starter:  # the starter takes a starter room
            assert h.room == same.room


def test_a_house_without_a_garage_of_its_own_gets_none() -> None:
    """No garage when none fits (owner, 2026-12-02): a house with no mapped garage and
    no built one has no garage, the starter included; no pad is forced in front."""
    blds = _houses(2, depth=20.0)
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in blds]
    plan = plan_safe_houses(picks, blds, street(), flat, RULES, ROOMS, [], start=(0.0, 0.0))
    assert plan.starter is not None and len(plan.houses) == 2
    for h in plan.houses:
        assert h.garage is None and h.garage_note
        assert h.garage_support is not None and h.garage_support.kind == "none"
        assert h.garage_chosen  # not switched off by the user: there is just no room
    for kind in ("auto", True, "mapped", "built"):
        same = plan_safe_houses(
            picks, blds, street(), flat, RULES, ROOMS, [], garage_choice={picks[0].id: kind}
        )
        assert all(h.garage is None for h in same.houses)


def test_a_pad_only_where_asked_and_where_the_front_yard_takes_one() -> None:
    deep = _houses(1, depth=20.0)
    shallow = [make("osm:way/9", 0, 7.5, 10, 9)]
    picks = [
        pick("safe_house", "osm:way/0", deep[0].centroid[0], deep[0].centroid[1], "osm:way/0"),
        pick("safe_house", "osm:way/9", 5, 12, "osm:way/9"),
    ]
    plan = plan_safe_houses(
        picks,
        deep + shallow,
        street(),
        flat,
        RULES,
        ROOMS,
        [],
        garage_choice={p.id: "pad" for p in picks},
    )
    by = {h.building: h for h in plan.houses}
    g = by["osm:way/0"].garage
    assert g is not None and g.garage_type in RULES.garage_types and len(g.name) == 7
    # The box stands in front of the house, clear of the footprint and the street.
    for x, y in (g.corner[:2], g.front, g.back[:2]):
        assert not point_in_ring(x, y, deep[0].outer)
        assert y > 4.0 + 1.0 - 1e-6
    shallow_house = by.get("osm:way/9")
    if shallow_house is not None:
        assert shallow_house.garage is None and shallow_house.garage_note


def test_door_near_another_marker_is_left_out_or_narrowed() -> None:
    blds = _houses(1)
    p = [pick("safe_house", blds[0].id, blds[0].centroid[0], blds[0].centroid[1], blds[0].id)]
    plan = plan_safe_houses(p, blds, street(), flat, RULES, ROOMS, [])
    (h,) = plan.houses
    near = plan_safe_houses(p, blds, street(), flat, RULES, ROOMS, [(h.door[0] + 4.0, h.door[1])])
    assert near.houses[0].radius == pytest.approx(1.8)
    gone = plan_safe_houses(p, blds, street(), flat, RULES, ROOMS, [(h.door[0] + 1.0, h.door[1])])
    assert gone.houses == () and any("another door marker" in n for n in gone.notes)


def test_hand_choice_and_named_starter() -> None:
    blds = _houses()
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in blds]
    picks[0] = pick(
        "safe_house",
        blds[0].id,
        blds[0].centroid[0],
        blds[0].centroid[1],
        blds[0].id,
        origin="added",
    )
    plan = plan_safe_houses(picks, blds, street(), flat, RULES, ROOMS, [], starter_id=picks[0].id)
    first = next(h for h in plan.houses if h.pick_id == picks[0].id)
    assert first.hand and first.starter and first.price == 0
    assert sum(h.starter for h in plan.houses) == 1


def test_suite_rule_and_district_price() -> None:
    blds = _houses(3)
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in blds]
    # A motel pick: the scan's winning rule names tourism=motel.
    import dataclasses

    motel = dataclasses.replace(
        picks[0],
        candidate=dataclasses.replace(picks[0].candidate, rule="tourism=motel"),  # type: ignore[type-var]
    )
    rich = plan_safe_houses(
        [motel, picks[1], picks[2]],
        blds,
        street(),
        flat,
        RULES,
        ROOMS,
        [],
        starter_id=picks[2].id,
        district=lambda x, y: "RESIDENTIAL_RICH",
    )
    poor = plan_safe_houses(
        [motel, picks[1], picks[2]],
        blds,
        street(),
        flat,
        RULES,
        ROOMS,
        [],
        starter_id=picks[2].id,
        district=lambda x, y: "RESIDENTIAL_POOR",
    )
    by_r = {h.pick_id: h for h in rich.houses}
    by_p = {h.pick_id: h for h in poor.houses}
    assert by_r[motel.id].room == "SVHOT1" and by_r[motel.id].garage is None
    assert by_r[motel.id].size == "suite"
    assert by_r[picks[1].id].price > by_p[picks[1].id].price


# --------------------------------------------------------------------------------------
# Writers
# --------------------------------------------------------------------------------------


def _plan() -> HousePlan:
    blds = _houses()
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in blds]
    return plan_safe_houses(picks, blds, street(), flat, RULES, ROOMS, [], start=(0.0, 0.0))


def test_ipl_round_trip(tmp_path: Path) -> None:
    plan = _plan()
    path = tmp_path / "safehouses.ipl"
    glue.write_ipl(plan, path)
    entries = parse_ipl(path)
    enex = [e for e in entries if isinstance(e, IplEnex)]
    grge = [e for e in entries if isinstance(e, IplGarage)]
    assert [(e.name, round(e.x, 2), round(e.y, 2)) for e in enex] == [
        (h.room, h.door[0], h.door[1]) for h in plan.houses
    ]
    assert all(e.flags & 4 for e in enex)
    assert sorted(g.name for g in grge) == sorted(h.garage.name for h in plan.houses if h.garage)


def _script(saving: bool = True) -> sh.HouseScript:
    plan = _plan()
    save = sh.SavePoint("SVLASM", 2280.0, -1137.0, 1050.0, 2281.0, -1137.0, 1050.0, 90.0)
    houses = tuple(
        sh.ScriptHouse(
            h.id,
            h.door,
            h.radius,
            h.sale,
            h.price,
            owned=h.starter,
            garage=h.garage.name if h.garage else None,
            room=0,
        )
        for h in plan.houses
    )
    return sh.HouseScript(houses, (save,), saving)


def test_house_script_round_trip() -> None:
    script = _script()
    scm = build_minimal_scm((0.0, 0.0, 5.0), houses=script)
    got = sh.read_house_script(scm)
    for_sale = [h for h in script.houses if not h.owned]
    assert len(got["sale"]) == len(for_sale)
    for (x, y, z, price), h in zip(got["sale"], for_sale, strict=True):
        assert (x, y, z) == pytest.approx(h.sale, abs=1e-3) and price == h.price
    # Doors shut at start-up for houses for sale, opened again in the thread on purchase.
    shut = [d for d in got["door"] if d[3] == 0]
    opened = [d for d in got["door"] if d[3] == 1]
    assert len(shut) == len(for_sale) == len(opened)
    assert b"SAEHOME" in scm and b"PROP_3" in scm and b"BUYPRO" in scm
    # The save gate value appears in the code only as the script's comparison.
    assert struct.pack("<i", sh.SAVE_GATE_VALUE) in scm
    assert build_minimal_scm((0.0, 0.0, 5.0), houses=script) == scm


def test_globals_block_is_inside_the_global_space() -> None:
    from saearth.scm.minimal import GLOBAL_SPACE_SIZE

    assert sh.G_BLOCK_END <= GLOBAL_SPACE_SIZE
    assert sh.house_globals(sh.MAX_HOUSES - 1)[2] < sh.G_ROOMS
    assert sh.room_globals(sh.MAX_ROOMS - 1)[2] < sh.G_BLOCK_END


def test_validate_rejects_bad_houses() -> None:
    ok = _script()
    bad = sh.HouseScript((ok.houses[0], ok.houses[0]), ok.saves)
    with pytest.raises(ValueError, match="unique"):
        bad.validate()
    h = ok.houses[0]
    with pytest.raises(ValueError):
        sh.HouseScript((sh.ScriptHouse(h.id, h.door, 0.1, h.sale, 1),)).validate()


def test_wardrobe_entry_waits_for_its_area() -> None:
    stock = StockTables(("",), tuple((f"S{k}", 10) for k in range(70)))
    entry = ShopEntry(names=("CHANGER",), stream=(63,), start=((63, ()),), area=14, load_shop=False)
    with_area = build_minimal_scm((0, 0, 0), stock=stock, shops=ShopTable((entry,)))
    # IS_INT_VAR_EQUAL_TO_NUMBER G_AREA 14 guards the name match; no LOAD_SHOP for it.
    assert b"\x38\x00\x02" + struct.pack("<H", 5000) + b"\x04\x0e" in with_area
    assert struct.pack("<H", 0x075E) + b"\x0e\x07CHANGER" not in with_area


def test_save_spots_from_a_script() -> None:
    g = RULES.savespots
    assert g is not None
    body = b""
    for base, value in zip(
        (g.x, g.y, g.z, g.out_x, g.out_y, g.out_z, g.heading),
        (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 90.0),
        strict=True,
    ):
        body += b"\x05\x00\x02" + struct.pack("<H", base + 4) + b"\x06" + struct.pack("<f", value)
    spots = glue.stock_save_spots(body, RULES)
    assert spots == [(1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 90.0)]


def test_places_name_the_starter() -> None:
    lines = glue.places(_plan())
    assert lines[0].startswith("house_") and any(x.startswith("house_starter ") for x in lines)


def test_house_script_takes_each_rooms_own_stock_spot(tmp_path: Path) -> None:
    g = RULES.savespots
    assert g is not None
    rooms = {"SVLASM": (100.0, 0.0, 1000.0), "SVSFSM": (130.0, 0.0, 1000.0)}
    # Spot 0 inside SVLASM's room, spot 1 near SVSFSM (but 20 m from SVLASM too).
    values = [(104.0, 0.0, 1000.0), (122.0, 0.0, 1000.0)]
    body = b""
    for k, (x, y, z) in enumerate(values):
        for base, v in zip(
            (g.x, g.y, g.z, g.out_x, g.out_y, g.out_z, g.heading),
            (x, y, z, x + 1, y, z, 0.0),
            strict=True,
        ):
            body += b"\x05\x00\x02" + struct.pack("<H", base + 4 * k) + b"\x06"
            body += struct.pack("<f", v)
    (tmp_path / "data" / "script").mkdir(parents=True)
    (tmp_path / "data" / "script" / "main.scm").write_bytes(body)
    plan = _plan()
    import dataclasses

    houses = tuple(
        dataclasses.replace(h, room="SVLASM" if k % 2 == 0 else "SVSFSM")
        for k, h in enumerate(plan.houses)
    )
    script, _ = glue.house_script(
        dataclasses.replace(plan, houses=houses), tmp_path, RULES, rooms, True
    )
    by_room = {s.room: s for s in script.saves}
    assert by_room["SVLASM"].x == pytest.approx(104.0)
    assert by_room["SVSFSM"].x == pytest.approx(122.0)
    assert script.saving and all(h.room >= 0 for h in script.houses)
    assert sum(h.owned for h in script.houses) == 1


def test_hand_spot_in_the_front_yard_takes_the_house() -> None:
    blds = _houses(1)
    b = blds[0]
    # Placed by hand 6 m in front of the house (y 14), not on it.
    p = [pick("safe_house", "user:1", b.centroid[0], 14.0, None, origin="added")]
    plan = plan_safe_houses(p, blds, street(), flat, RULES, ROOMS, [])
    (h,) = plan.houses
    assert h.building == b.id and h.hand
    assert any("placed by hand" in n for n in plan.notes)
    far = [pick("safe_house", "user:2", b.centroid[0], -30.0, None, origin="added")]
    assert plan_safe_houses(far, blds, street(), flat, RULES, ROOMS, []).houses == ()


def test_starter_prefers_a_house_to_a_hotel_suite() -> None:
    import dataclasses

    blds = _houses(2, gap=200.0)  # x -100 and x 100
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in blds]
    near_motel = dataclasses.replace(
        picks[0],
        candidate=dataclasses.replace(picks[0].candidate, rule="tourism=motel"),  # type: ignore[type-var]
    )
    plan = plan_safe_houses(
        [near_motel, picks[1]], blds, street(), flat, RULES, ROOMS, [], start=(-95.0, 0.0)
    )
    assert plan.starter is not None and plan.starter.pick_id == picks[1].id


def test_starter_takes_the_cheapest_room_with_a_wardrobe() -> None:
    assert RULES.starter_rooms == ("SVLASM", "SVSFSM")
    town = dataclasses.replace(RULES, places=())  # no place rule holds: a town
    big = [make(f"osm:way/{k}", -100 + k * 60, 20, 18, 16) for k in range(3)]  # 288 m2
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in big]
    plan = plan_safe_houses(picks, big, street(), flat, town, ROOMS, [], start=(0.0, 0.0))
    starter = plan.starter
    assert starter is not None and starter.room in RULES.starter_rooms
    assert all(h.place == "town" for h in plan.houses)
    assert all(h.room not in RULES.starter_rooms for h in plan.houses if not h.starter)


def _city_rooms() -> set[str]:
    return {m for m, kinds in RULES.room_places.items() if "city" in kinds}


def test_room_follows_the_kind_of_place() -> None:
    """A tall building or a built-up block is a city: a city room, and a city starter
    wakes up in a city room; a farm or open country takes the country room."""
    rooms = ROOMS | {"SVVGHO1", "SVVGHO2"}
    tall = [
        dataclasses.replace(make(f"osm:way/{k}", -100 + k * 60, 20, 18, 16), height_m=30.0)
        for k in range(3)
    ]
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in tall]
    plan = plan_safe_houses(picks, tall, street(), flat, RULES, rooms, [], start=(0.0, 0.0))
    assert {h.place for h in plan.houses} == {"city"}
    assert all("tall" in h.place_reason for h in plan.houses)
    assert all(h.room in _city_rooms() for h in plan.houses)
    starter = plan.starter
    assert starter is not None and starter.room == "SVHOT1"
    # Open country: a lone house with nothing built round it.
    lone = [make("osm:way/1", 0, 20, 12, 10)]
    p1 = [pick("safe_house", "osm:way/1", 6, 25, "osm:way/1")]
    country = plan_safe_houses(p1, lone, street(), flat, RULES, rooms, [], start=(0.0, 0.0))
    (h,) = country.houses
    assert h.place == "country" and h.room == "SVCUNT"  # the starter too
    # A dense block of low buildings is a city as well.
    block = [
        make(f"osm:way/{k}", -180 + (k % 30) * 12, 20 + (k // 30) * 12, 11, 11) for k in range(600)
    ]
    p2 = [pick("safe_house", "osm:way/15", 5.5, 25.5, "osm:way/15")]
    dense = plan_safe_houses(p2, block, street(), flat, RULES, rooms, [], start=(500.0, 0.0))
    (h,) = dense.houses
    assert h.place == "city" and "built on" in h.place_reason


def test_a_hotel_starter_keeps_its_suite() -> None:
    hotel = make("osm:way/1", 0, 20, 30, 20)
    p = pick("safe_house", "osm:way/1", 15, 30, "osm:way/1")
    assert p.candidate is not None
    p = dataclasses.replace(p, candidate=dataclasses.replace(p.candidate, rule="tourism=hotel"))
    plan = plan_safe_houses([p], [hotel], street(), flat, RULES, ROOMS, [], start=(0.0, 0.0))
    (h,) = plan.houses
    assert h.starter and h.size == "suite" and h.room == "SVHOT1"


def test_place_and_room_lines_are_checked() -> None:
    base = "size small max_area=0 base=1 ref_area=0\n"
    rules = parse_house_rules(
        base + "room A size=small places=city\nplace city min_cover=0.3\n"
        "starter rooms=A place=city\n"
    )
    assert rules.room_places == {"A": ("city",)}
    assert rules.places[0].kind == "city" and rules.places[0].min_cover == 0.3
    assert rules.starter_by_place == {"city": ("A",)}
    for bad in (
        "room A size=small places=moon\n",
        "place moon min_cover=0.3\n",
        "place city colour=red\n",
        "starter rooms=A place=moon\n",
    ):
        with pytest.raises(HouseRulesError):
            parse_house_rules(base + bad)


def test_saving_default_is_one_switch() -> None:
    assert glue.house_settings({})["saving"] is glue.SAVING_DEFAULT
    assert glue.house_settings({"safe_houses": {"saving": True}})["saving"] is True


def test_marker_stands_on_the_drawn_doors_step() -> None:
    from saearth.generate.safe_houses import DrawnDoor

    blds = _houses(1)
    b = blds[0]
    p = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id)]
    # A porch door on the street wall (y 20, facing -y), deck 1.2 m over the ground.
    porch = DrawnDoor(b.id, b.centroid[0], 20.0, 0.0, -1.0, flat(b.centroid[0], 18.0) + 1.2, 2.5)
    plan = plan_safe_houses(p, blds, street(), flat, RULES, ROOMS, [], drawn_doors=[porch])
    (h,) = plan.houses
    assert h.door[2] == pytest.approx(porch.step_top, abs=0.01)
    assert h.door[1] < 20.0 and h.exit[1] < h.door[1]
    assert h.heading_deg == pytest.approx(180.0)
    assert any("door markers on open ground: 1 of 1" in n for n in plan.notes)


def test_door_under_another_building_is_rejected() -> None:
    from saearth.generate.safe_houses import DrawnDoor

    house = make("osm:way/1", -10, 20, 20, 15)
    # A lower annex built against the street wall, right in front of the drawn door.
    annex = make("osm:way/2", -3, 15, 6, 5)
    p = [pick("safe_house", house.id, 0.0, 27.0, house.id)]
    blocked = DrawnDoor(house.id, 0.0, 20.0, 0.0, -1.0, 11.0, 0.0)
    free = DrawnDoor(house.id, 8.0, 20.0, 0.0, -1.0, 11.0, 0.0)
    plan = plan_safe_houses(
        p, [house, annex], street(), flat, RULES, ROOMS, [], drawn_doors=[blocked, free]
    )
    (h,) = plan.houses
    assert h.door[0] == pytest.approx(8.0)  # the next door, not the one under the annex
    # Every way in under the annex: no safe house at all, so never the starter.
    wide = make("osm:way/3", -12, 14.5, 24, 5.5)
    gone = plan_safe_houses(
        p, [house, wide], street(), flat, RULES, ROOMS, [], drawn_doors=[blocked, free]
    )
    assert gone.houses == () and gone.starter is None
    assert any("no reachable door" in n for n in gone.notes)


def test_every_house_says_whether_a_mapped_garage_takes_the_box() -> None:
    blds = _houses(1, depth=20.0)
    house = blds[0]
    garage = dataclasses.replace(
        make("osm:way/50", house.outer[:, 0].max() + 2.0, 16.0, 6.0, 8.0),
        building_tag="garage",
        type_class="garage",
    )
    picks = [pick("safe_house", house.id, house.centroid[0], house.centroid[1], house.id)]
    plan = plan_safe_houses(picks, [house, garage], street(), flat, RULES, ROOMS, [])
    (h,) = plan.houses
    assert h.garage_support is not None and h.garage_support.supported
    assert h.garage_support.footprint == "osm:way/50"
    doc = h.to_json()["garage_support"]
    assert doc["supported"] is True and doc["footprint"] == "osm:way/50" and len(doc["box"]) == 4
    alone = plan_safe_houses(picks, [house], street(), flat, RULES, ROOMS, [])
    assert alone.houses[0].garage_support.reason == "no garage or outbuilding beside the house"  # type: ignore[union-attr]


def test_the_user_switches_a_house_garage_off_by_its_stable_id() -> None:
    blds = _houses(1, depth=20.0)
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in blds]
    on = plan_safe_houses(
        picks, blds, street(), flat, RULES, ROOMS, [], garage_choice={picks[0].id: "pad"}
    )
    assert on.houses[0].garage is not None and on.houses[0].garage_chosen
    for key in (picks[0].id, on.houses[0].id):
        off = plan_safe_houses(
            picks, blds, street(), flat, RULES, ROOMS, [], garage_choice={key: False}
        )
        (h,) = off.houses
        assert h.garage is None and not h.garage_chosen
        assert h.garage_note == "garage switched off by the user"
    assert glue.house_settings(
        {"safe_houses": {"garage_choice": {"safe_house/osm:way/0": False, "x": "no"}}}
    )["garage_choice"] == {"safe_house/osm:way/0": False}


def test_a_mapped_garage_needs_a_driveway_and_gets_one() -> None:
    """A mapped garage is a house's garage only where a car can be driven to it: the
    driveway from its open side to the road's edge is part of the fact, and the build
    draws it (owner, 2026-12-02: "what is missing clearly is the driveway")."""
    from saearth.generate.house_garages import DRIVEWAY_W_M, NO_DRIVEWAY, find_garage
    from saearth.generate.poi_doors import StreetIndex

    blds = _houses(1, depth=20.0)
    house = blds[0]
    gx = float(house.outer[:, 0].max()) + 2.0
    garage = dataclasses.replace(
        make("osm:way/g", gx, 16.0, 6.0, 8.0), type_class="garage", building_tag="garage"
    )
    near = StreetIndex(street()).nearest
    width, depth = RULES.garage_width, RULES.garage_depth
    fact = find_garage(
        house,
        [house, garage],
        width=width,
        depth=depth,
        road_near=near,
        building_at=lambda x, y: None,
    )
    assert fact.supported and fact.kind == "tagged"
    a, b, c, d = fact.driveway
    # From the open side (the south wall, y 16) to the street's edge (y 4), 3.2 m wide,
    # in front of the middle of the garage.
    assert a[1] == pytest.approx(16.0) and b[1] == pytest.approx(16.0)
    assert (a[0] + b[0]) / 2 == pytest.approx(gx + 3.0)
    assert abs(b[0] - a[0]) == pytest.approx(DRIVEWAY_W_M)
    assert c[1] == pytest.approx(4.0, abs=0.5) and d[1] == pytest.approx(4.0, abs=0.5)
    assert fact.to_json()["driveway"] == [list(q) for q in fact.driveway]

    # Nothing is planted or parked on it: a keep-out edge along its middle, as wide as
    # the driveway and a margin, and circles for the parked vehicles.
    (edge,) = glue.driveway_keep_edges({house.id: fact})
    assert edge.points == (((a[0] + b[0]) / 2, a[1]), ((c[0] + d[0]) / 2, c[1]))
    assert edge.width_m == pytest.approx(DRIVEWAY_W_M + 1.0)
    spots = glue.driveway_obstacles({house.id: fact})
    assert len(spots) >= 5 and all(c[1] - 0.01 <= y <= a[1] + 0.01 for _x, y, _r in spots)
    assert glue.driveway_keep_edges({}) == () and glue.driveway_obstacles(None) == []

    # A wall in the strip beside its centre line: no driveway, so no garage here.
    def wall(x: float, y: float) -> str | None:
        return "osm:way/wall" if gx + 4.2 <= x <= gx + 4.9 and 8.0 <= y <= 11.0 else None

    blocked = find_garage(
        house, [house, garage], width=width, depth=depth, road_near=near, building_at=wall
    )
    assert not blocked.supported and blocked.reason == NO_DRIVEWAY
    assert blocked.footprint == garage.id and blocked.driveway == ()


def test_a_house_with_a_garage_uses_it_the_rest_get_none_and_a_pad_is_reported() -> None:
    from saearth.generate import analysis
    from saearth.generate.house_garages import find_garage
    from saearth.generate.poi_doors import StreetIndex

    blds = _houses(2, depth=20.0)
    house = blds[0]
    garage = dataclasses.replace(
        make("osm:way/50", house.outer[:, 0].max() + 2.0, 16.0, 6.0, 8.0),
        building_tag="garage",
        type_class="garage",
    )
    fact = find_garage(
        house,
        [*blds, garage],
        width=RULES.garage_width,
        depth=RULES.garage_depth,
        road_near=StreetIndex(street()).nearest,
        building_at=lambda x, y: None,
    )
    assert fact.supported and fact.kind == "tagged"
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in blds]
    plan = plan_safe_houses(
        picks, [*blds, garage], street(), flat, RULES, ROOMS, [], garage_supports={house.id: fact}
    )
    by = {h.building: h for h in plan.houses}
    real, other = by[house.id], by[blds[1].id]
    assert real.garage is not None and real.garage_support.kind == "tagged"  # type: ignore[union-attr]
    assert (real.garage.corner[0], real.garage.corner[1]) == fact.box[0]
    assert other.garage is None and other.garage_support.kind == "none"  # type: ignore[union-attr]
    assert analysis.detect_open_pads(plan) == []
    plan = plan_safe_houses(
        picks,
        [*blds, garage],
        street(),
        flat,
        RULES,
        ROOMS,
        [],
        garage_supports={house.id: fact},
        garage_choice={picks[1].id: "pad"},
    )
    other = {h.building: h for h in plan.houses}[blds[1].id]
    assert other.garage is not None and other.garage_support.kind == "pad"  # type: ignore[union-attr]
    found = analysis.detect_open_pads(plan)
    assert [f.features for f in found] == [tuple(sorted((other.id, other.pick_id)))]
    assert "removed when you walk away" in found[0].statement


def test_a_generated_starter_is_of_the_lowest_tier_near_the_start() -> None:
    """The tool's starter is a small or medium house within reach of the start, not the
    big house next to it; the user's choice still wins."""
    big = make("osm:way/1", -10, 20, 18, 16)  # 288 m2, large, nearest
    small = make("osm:way/2", 200, 20, 10, 9)  # 90 m2, small
    town = dataclasses.replace(RULES, places=())
    picks = [pick("safe_house", b.id, b.centroid[0], b.centroid[1], b.id) for b in (big, small)]
    plan = plan_safe_houses(picks, [big, small], street(), flat, town, ROOMS, [], start=(0.0, 0.0))
    assert plan.starter is not None and plan.starter.building == "osm:way/2"
    big_house = next(h for h in plan.houses if h.building == "osm:way/1")
    assert big_house.size == "large" and big_house.room == "SVSFBG"  # a nicer room
    mine = plan_safe_houses(
        picks, [big, small], street(), flat, town, ROOMS, [], starter_id=picks[0].id
    )
    assert mine.starter is not None and mine.starter.building == "osm:way/1"


def test_a_house_door_is_on_the_build_s_decided_front() -> None:
    """With the build's decided fronts a safe house's door is on the wall its drawn
    front is on (the side street here, not the nearest street), as a shop's door is;
    a decided front that is the house's own street front leaves the plan as it was."""
    from saearth.generate.building_class import Front
    from saearth.generate.restarts import DoorFinder
    from test_restarts import two_streets

    blds = [make("osm:way/1", -5, 20, 10, 9)]
    p = [pick("safe_house", "osm:way/1", 0.0, 24.5, "osm:way/1")]
    roads = two_streets(30.0)
    plain = plan_safe_houses(p, blds, roads, flat, RULES, ROOMS, [])
    (h,) = plain.houses
    assert h.door[1] < 20.0
    own = dict(DoorFinder(blds, roads).fronts)
    assert plan_safe_houses(p, blds, roads, flat, RULES, ROOMS, [], fronts=own) == plain
    side = {"osm:way/1": Front((1.0, 0.0), 21.0, "residential", "e2", 1)}
    (s,) = plan_safe_houses(p, blds, roads, flat, RULES, ROOMS, [], fronts=side).houses
    assert s.door[0] > 5.0 and 20.0 < s.door[1] < 29.0
    assert s.heading_deg == pytest.approx(270.0)
