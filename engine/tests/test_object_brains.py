"""Stock object brains (street machines, food carts, gym machines) in our main.scm, and
the low globals the stock gym brains write kept free of our own handles."""

from __future__ import annotations

from pathlib import Path

import pytest

from saearth.build.glue import brains as brainsglue
from saearth.scm import brains as sb
from saearth.scm import layout, missions, walk
from saearth.scm.minimal import (
    BLIP_HANDLE,
    CAR_GENERATOR_HANDLE,
    PLAYER_GROUP,
    StockTables,
    build_minimal_scm,
)
from saearth.scm.pickups import PICKUP_HANDLE, PickupScript, ScriptPickup
from saearth.scm.shops import Blip, ShopTable
from saearth.scm.stock import StockHeader, _segments, parse_missions

START = (0.0, 0.0, 10.0)

# A made-up header: the names the table looks for, at positions of our own choosing
# (names are interop facts; no stock table is in the repo).
SCRIPTS = ("NONE0", "FOOD_VENDOR", "VENDING_MACHINE", "GYMBIKE", "GYMBENCH", "GYMTREAD")
MODELS = ("", "VENDMACH", "CJ_EXT_SPRUNK", "CHILLIDOGCART", "GYM_BIKE", "GYM_BENCH1", "OTHER")
HEADER = StockHeader(MODELS, tuple((n, 100) for n in SCRIPTS), 100, 43800)
DEFINED = {"vendmach", "cj_ext_sprunk", "chillidogcart", "gym_bike", "gym_bench1"}


def _main(data: bytes) -> list[walk.Instruction]:
    table = parse_missions(data)
    return walk.walk(data, _segments(data)[-1][2], table.main_size)


def _resolved() -> sb.BrainTable:
    table, _notes = brainsglue.resolve_brains(brainsglue.load_brain_table(), HEADER, DEFINED)
    assert table is not None
    return table


def test_the_table_names_the_stock_scripts() -> None:
    rules = {r.script: r for r in brainsglue.load_brain_table()}
    assert set(rules) == {
        "VENDING_MACHINE",
        "FOOD_VENDOR",
        "GYMBIKE",
        "GYMBENCH",
        "GYMTREAD",
        "GYMDUMB",
    }
    assert "VENDMACH" in rules["VENDING_MACHINE"].models  # the kit's vending machine
    assert set(rules["FOOD_VENDOR"].models) == {"ICESCART_PROP", "CHILLIDOGCART", "NOODLECART_PROP"}
    assert rules["FOOD_VENDOR"].radius == 70.0
    assert all(r.chance == 100 and r.kind == -1 for r in rules.values())


def test_bad_table_lines_are_errors() -> None:
    for text in (
        "brain VENDING_MACHINE radius=6",
        "brain VENDING_MACHINE models=A",
        "brain VENDING_MACHINE models=A radius=6 colour=red",
        "brain X models=A radius=6\nbrain Y models=A radius=6",
        "machine X models=A radius=6",
    ):
        with pytest.raises(brainsglue.BrainTableError):
            brainsglue.parse_brain_table(text)


def test_names_resolve_against_the_users_tables() -> None:
    table, notes = brainsglue.resolve_brains(brainsglue.load_brain_table(), HEADER, DEFINED)
    assert table is not None
    got = {(b.name, b.script, b.model, b.radius) for b in table.brains}
    assert ("VENDING_MACHINE", 2, -1, 6.0) in got
    assert ("VENDING_MACHINE", 2, -2, 6.0) in got
    assert ("FOOD_VENDOR", 1, -3, 70.0) in got
    assert ("GYMBIKE", 3, -4, 20.0) in got
    assert ("GYMBENCH", 4, -5, 20.0) in got
    assert len(table.brains) == 5
    # Missing scripts and models are notes, never guesses.
    assert any("GYMDUMB not in main.scm" in n for n in notes)
    assert any("GYM_TREADMILL not in main.scm's model table" in n for n in notes)


def test_a_model_the_map_does_not_define_gets_no_brain() -> None:
    table, notes = brainsglue.resolve_brains(
        brainsglue.load_brain_table(), HEADER, DEFINED - {"vendmach"}
    )
    assert table is not None
    assert -1 not in {b.model for b in table.brains}
    assert any("VENDMACH is not defined in this map" in n for n in notes)


def test_no_brains_when_the_script_is_not_the_expected_one() -> None:
    table, notes = brainsglue.resolve_brains(
        brainsglue.load_brain_table(), HEADER, DEFINED, ["79 streamed scripts, expected 80"]
    )
    assert table is None and notes


def test_registrations_land_in_the_compiled_script() -> None:
    table = _resolved()
    stock = StockTables(HEADER.model_names, HEADER.streamed)
    data = build_minimal_scm(START, stock=stock, brains=table)
    calls = [
        [o.value for o in i.operands]
        for i in _main(data)
        if i.opcode == sb.OP_ALLOCATE_STREAMED_SCRIPT_TO_OBJECT
    ]
    assert calls == [[b.script, b.model, 100, pytest.approx(b.radius), -1] for b in table.brains]
    assert len(calls) == 5
    # Without brains the script is what it was.
    assert build_minimal_scm(START, stock=stock) == build_minimal_scm(
        START, stock=stock, brains=None
    )


def test_brains_need_the_stock_tables() -> None:
    with pytest.raises(ValueError, match="stock tables"):
        build_minimal_scm(START, brains=_resolved())


def test_brain_reservations_do_not_overlap_ours() -> None:
    table = sb.BrainTable(
        tuple(
            sb.ObjectBrain(name, 1, -(k + 1), 100, 6.0)
            for k, name in enumerate(sorted(sb.STOCK_BRAIN_GLOBALS))
        )
    )
    ms = missions.MissionScript((missions.MissionEntry(id="m", number=64, block=b"\x4e\x00"),))
    reserved = list(layout.BASE_RESERVATIONS) + ms.reservations() + table.reservations()
    layout.check(reserved)
    # And the compiled script with missions takes them (the check runs there).
    stock = StockTables(("", *(f"M{k}" for k in range(1, 8))), (("S", 10), ("T", 10)))
    build_minimal_scm(START, stock=stock, missions=ms, brains=table)


def test_the_gym_brains_globals_are_reserved_for_good() -> None:
    for offset in sb.GYM_SCRATCH:
        assert layout.owner_of(offset, layout.BASE_RESERVATIONS) == layout.GYM_BRAINS
        with pytest.raises(ValueError, match="overlap"):
            layout.check(
                [*layout.BASE_RESERVATIONS, layout.Reservation(offset, offset + 4, "new block")]
            )


def test_our_handles_are_off_the_gym_brains_globals() -> None:
    handles = {PLAYER_GROUP, BLIP_HANDLE, PICKUP_HANDLE, CAR_GENERATOR_HANDLE}
    assert not handles & set(sb.GYM_SCRATCH)
    assert PLAYER_GROUP == 44  # where stock keeps it and its streamed scripts read it
    for offset in handles:
        owner = layout.owner_of(offset, layout.BASE_RESERVATIONS)
        assert owner is not None and owner != layout.GYM_BRAINS


def test_no_part_of_a_full_script_touches_the_gym_brains_globals() -> None:
    """Every global our main part names, with shops, blips, pickups, car generators,
    missions and brains on: none is one the stock gym brains write. Catches a future
    emitter that puts a handle back on 16, 24, 28 or 36."""
    from saearth.scm.minimal import CarGenerator
    from saearth.scm.shops import ShopEntry

    stock = StockTables(HEADER.model_names, HEADER.streamed)
    shops = ShopTable((ShopEntry(("FDBURG",), (1,), ((1, ()),)),), (), (Blip(1.0, 2.0, 3.0, 10),))
    pickups = PickupScript((ScriptPickup(1242, 5.0, 6.0, 7.0),))
    ms = missions.MissionScript((missions.MissionEntry(id="m", number=64, block=b"\x4e\x00"),))
    data = build_minimal_scm(
        START,
        car_generators=[CarGenerator(1.0, 2.0, 3.0, 90.0, 400)],
        stock=stock,
        shops=shops,
        pickups=pickups,
        missions=ms,
        brains=_resolved(),
    )
    seen = {off for _pos, off, _n in walk.global_refs(_main(data))}
    for start in sb.GYM_SCRATCH:
        assert not any(start <= o < start + 4 for o in seen), start
    assert {PLAYER_GROUP, BLIP_HANDLE, PICKUP_HANDLE, CAR_GENERATOR_HANDLE} <= seen


def test_the_users_install_resolves_every_brain(sa_install: Path) -> None:
    stock, table, notes = brainsglue.brain_script(sa_install)
    assert stock is not None and table is not None, notes
    by_script: dict[str, list[sb.ObjectBrain]] = {}
    for b in table.brains:
        by_script.setdefault(b.name, []).append(b)
    assert len(by_script["VENDING_MACHINE"]) == 7
    assert len(by_script["FOOD_VENDOR"]) == 3
    assert {n for n in by_script if n.startswith("GYM")} == {
        "GYMBIKE",
        "GYMBENCH",
        "GYMTREAD",
        "GYMDUMB",
    }
    names = {n.upper(): i for i, (n, _) in enumerate(stock.streamed)}
    for b in table.brains:
        assert names[b.name] == b.script
    vendmach = stock.model_names.index("VENDMACH")
    assert any(b.model == -vendmach for b in by_script["VENDING_MACHINE"])
    build_minimal_scm(START, stock=stock, brains=table)
