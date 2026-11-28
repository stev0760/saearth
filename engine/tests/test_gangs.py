"""Gang territory: the rule per zone kind, the player's gang at the start, hand edits by
zone and by district through the engine functions, and the strengths in our script as
the stock script sets them (docs/spikes/68)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from saearth.api import REGISTRY, EngineContext
from saearth.api.gangs import write_zones
from saearth.edits import EditLog
from saearth.generate import gangs as gg
from saearth.library import Library, Recipe
from saearth.scm import walk
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.stock import _segments, parse_missions


def box(zid: str, kind: str, x1: int, y1: int, x2: int, y2: int, district: str = "zone:d1") -> Any:
    return SimpleNamespace(
        id=zid, label=zid[-7:].upper(), district=district, name="Elm Flats", kind=kind,
        x1=x1, y1=y1, x2=x2, y2=y2,
    )  # fmt: skip


BOXES = [
    box("zone:d1/res/a", "residential", 0, 0, 100, 100),
    box("zone:d1/res/b", "residential", 100, 0, 200, 100),
    box("zone:d1/res/c", "residential", 400, 0, 500, 100),
    box("zone:d2/ind/a", "industrial", 0, 200, 100, 300, district="zone:d2"),
    box("zone:d2/park/a", "park", 200, 200, 300, 300, district="zone:d2"),
]


def holders(
    start: tuple[float, float] | None = None, edits: Any = ()
) -> tuple[dict[str, tuple[str, int, str]], list[str]]:
    found, notes = gg.holders([gg.ZoneBox.of(b) for b in BOXES], start, edits)
    return {h.box.id: (h.gang, h.strength, h.source) for h in found}, notes


def test_the_gang_table_is_the_stock_slots() -> None:
    table = gg.gangs()
    assert [g.id for g in table] == list(range(10))
    assert [g.key for g in table if g.wars] == ["ballas", "grove", "vagos"]
    assert all(1 <= len(g.ped_models) <= 4 for g in table)


def test_rule_by_kind_and_the_player_gang_at_the_start() -> None:
    plain, _ = holders()
    assert plain["zone:d1/res/a"] == ("ballas", 25, "rule")
    assert plain["zone:d2/ind/a"] == ("vagos", 25, "rule")
    assert plain["zone:d2/park/a"] == ("none", 0, "rule")
    home, _ = holders(start=(50.0, 50.0))
    assert home["zone:d1/res/a"] == ("grove", 30, "start")
    assert home["zone:d1/res/b"] == ("grove", 30, "start")  # touches, same kind
    assert home["zone:d1/res/c"][0] == "ballas"  # not touching
    assert holders(start=(50.0, 50.0)) == holders(start=(50.0, 50.0))


def _edit(seq: int, feature: str, props: dict[str, Any]) -> Any:
    return SimpleNamespace(seq=seq, op="set", layer=gg.LAYER, feature=feature, props=props)


def test_edits_by_district_then_by_zone_and_back_to_the_rule() -> None:
    edits = [
        _edit(0, "zone:d2", {"gang": "ballas", "strength": 40}),
        _edit(1, "zone:d2/park/a", {"gang": "none"}),
        _edit(2, "zone:nowhere", {"gang": "vagos"}),
    ]
    found, notes = holders(edits=edits)
    assert found["zone:d2/ind/a"] == ("ballas", 40, "district")
    assert found["zone:d2/park/a"] == ("none", 0, "hand")
    assert any("zone:nowhere" in n for n in notes)
    cleared, _ = holders(edits=[*edits, _edit(3, "zone:d2", {"gang": None, "strength": None})])
    assert cleared["zone:d2/ind/a"] == ("vagos", 25, "rule")


def test_script_sets_the_strengths_at_a_new_game() -> None:
    found, _ = gg.holders([gg.ZoneBox.of(b) for b in BOXES], (50.0, 50.0))
    zones = gg.script_strengths(found)
    assert ("1/RES/A", 1, 30) in [(lbl, g, s) for lbl, g, s in zones]
    plain = build_minimal_scm((0.0, 0.0, 10.0))
    data = build_minimal_scm((0.0, 0.0, 10.0), gang_zones=zones)
    assert plain == build_minimal_scm((0.0, 0.0, 10.0), gang_zones=None)
    table = parse_missions(data)
    main = walk.walk(data, _segments(data)[-1][2], table.main_size)
    sets = [i for i in main if i.opcode == 0x076C]
    assert len(sets) == len(zones) == 4
    assert {i.operands[1].value for i in sets} == {0, 1, 2}


def test_engine_functions_list_set_and_clear(ctx: EngineContext, library: Library) -> None:
    entry = library.create_map(Recipe.from_dict({"name": "Gang town", "center": [41.0, -77.0]}))
    write_zones(entry.model_dir, SimpleNamespace(zones=BOXES), (50.0, 50.0))

    def call(fn: str, **params: Any) -> Any:
        return REGISTRY.call(ctx, fn, params)

    assert call("list_gangs")["player_gang"] == "grove"
    listed = call("list_gang_zones", map_id=entry.map_id)
    assert listed["source"] == "build" and len(listed["zones"]) == 5
    changed = call("set_zone_gang", map_id=entry.map_id, zone="zone:d2", gang="ballas")
    assert {z["gang"] for z in changed["zones"]} == {"ballas"}
    call("clear_zone_gang", map_id=entry.map_id, zone="zone:d2")
    again = {z["zone"]: z["gang"] for z in call("list_gang_zones", map_id=entry.map_id)["zones"]}
    assert again["zone:d2/ind/a"] == "vagos"
    assert [e.layer for e in EditLog(entry.edits_path).effective()] == [gg.LAYER, gg.LAYER]
