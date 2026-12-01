"""One definition per model name in a map (docs/spikes/80): two stages that copy the same
stock model share one id, and a map that defines a model twice is refused."""

from __future__ import annotations

import pytest

from saearth.build import ids as gids
from saearth.writers.ipl import IplInst


def inst(mid: int, model: str, x: float = 0.0) -> IplInst:
    return IplInst(mid, model, 0, x, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)


def test_a_model_two_stages_copy_gets_one_definition() -> None:
    # As on Astoria: the stand-ins and the fuel canopies both copied cw2_garagecanopy.
    lines = [
        "objs",
        "19795, cw2_garagecanopy, cw2_storesnstuff, 299, 0",
        "19796, sw_shed01, sw_shed, 150, 0",
        "19843, cw2_garagecanopy, cw2_storesnstuff, 299, 0",
        "19844, petrolpumpnew, petrolpump, 100, 0",
    ]
    standins = [inst(19795, "cw2_garagecanopy", 1.0), inst(19796, "sw_shed01")]
    fuel = [inst(19843, "cw2_garagecanopy", 2.0), inst(19844, "petrolpumpnew")]
    kept, (s2, f2), merged = gids.merge_definitions(lines, (standins, fuel))
    assert merged == ["cw2_garagecanopy"]
    assert kept == [
        "objs",
        "19795, cw2_garagecanopy, cw2_storesnstuff, 299, 0",
        "19796, sw_shed01, sw_shed, 150, 0",
        "19844, petrolpumpnew, petrolpump, 100, 0",
    ]
    assert s2 == standins
    assert [(p.id, p.model, p.x) for p in f2] == [
        (19795, "cw2_garagecanopy", 2.0),
        (19844, "petrolpumpnew", 0.0),
    ]
    # Every placed id is defined, every name once.
    defs = gids.ide_definitions("\n".join([*kept, "end"]))
    assert len({n for _, n in defs}) == len(defs)
    assert {p.id for p in s2 + f2} <= {i for i, _ in defs}


def test_nothing_to_merge_changes_nothing() -> None:
    lines = ["objs", "100, a, t, 50, 0", "101, b, t, 50, 0"]
    group = [inst(100, "a"), inst(101, "b")]
    kept, (g,), merged = gids.merge_definitions(lines, (group,))
    assert kept == lines and g == group and merged == []


def test_a_model_copied_with_another_definition_is_refused() -> None:
    lines = [
        "objs",
        "100, cw2_garagecanopy, cw2_storesnstuff, 299, 0",
        "200, cw2_garagecanopy, other_txd, 299, 0",
    ]
    with pytest.raises(gids.DefinedTwice):
        gids.merge_definitions(lines, ([],))


def test_defined_twice_finds_the_maps_own_repeats_only() -> None:
    stock = "objs\n384, clothes01, clothes, 20, 0\n385, clothes01, clothes, 20, 0\nend\n"
    own_ok = "objs\n19000, sae_tile, sae_tile, 300, 0\nend\n"
    assert gids.defined_twice([("default.ide", stock, False), ("terrain.ide", own_ok, True)]) == []
    own_bad = "objs\n19795, cw2_garagecanopy, t, 299, 0\n19843, cw2_garagecanopy, t, 299, 0\nend\n"
    found = gids.defined_twice([("default.ide", stock, False), ("terrain.ide", own_bad, True)])
    assert found == ["cw2_garagecanopy: id 19795 in terrain.ide, id 19843 in terrain.ide"]


def test_defined_twice_finds_a_clash_with_a_loaded_stock_file() -> None:
    stock = "objs\n1000, petrolpumpnew, petrolpump, 100, 0\nend\n"
    own_name = "objs\n19844, petrolpumpnew, petrolpump, 100, 0\nend\n"
    own_id = "objs\n1000, sae_thing, sae, 100, 0\nend\n"
    assert gids.defined_twice([("dynamic.ide", stock, False), ("terrain.ide", own_name, True)]) == [
        "petrolpumpnew: id 1000 in dynamic.ide, id 19844 in terrain.ide"
    ]
    assert gids.defined_twice([("dynamic.ide", stock, False), ("terrain.ide", own_id, True)]) == [
        "id 1000: petrolpumpnew in dynamic.ide, sae_thing in terrain.ide"
    ]
