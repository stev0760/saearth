"""Shop doors: the stock door table, door markers and garage boxes for picks, the IPL
garage section, the stock header reader and the interior watcher in our main.scm.
Synthetic data only (no game files)."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from saearth.generate.shop_doors import (
    MAX_ENEX,
    DoorTableError,
    load_door_table,
    parse_door_table,
    plan_garages,
    plan_shop_doors,
)
from saearth.model.buildings import point_in_ring
from saearth.scm.minimal import (
    OP_ADD_SHORT_RANGE_SPRITE_BLIP_FOR_COORD,
    OP_START_NEW_SCRIPT,
    OP_START_NEW_STREAMED_SCRIPT,
    StockTables,
    build_minimal_scm,
)
from saearth.scm.shops import Blip, ShopEntry, ShopTable
from saearth.scm.stock import StockScmError, parse_header
from saearth.writers.ipl import IplEnex, IplGarage, format_ipl, parse_ipl
from test_restarts import flat, make, pick, street

TABLE = parse_door_table(
    """
door guns          AMMUN1 sprite=6
door clothes/sport CSSPRT
door clothes       CSCHP sprite=45   # any other variant
door food          NOWHERE
garage spray 5 sprite=63
shop AMMUN1,AMMUN2 stream=AMMU start=AMMU
"""
    + "shop FDBURG stream=JUNKFUD,FOODBRAINS start=JUNKFUD,FOODBRAINS(2) anims=FOOD "
    + "models=WFYBURG,TRAY set=5032:0\n"
    + """global 2388 3 note="every tier"
""",
    "test",
)


def test_table_parses_and_matches_variants() -> None:
    assert TABLE.door_for("guns", None).marker == "AMMUN1"  # type: ignore[union-attr]
    assert TABLE.door_for("clothes", "sport").marker == "CSSPRT"  # type: ignore[union-attr]
    assert TABLE.door_for("clothes", "posh").marker == "CSCHP"  # type: ignore[union-attr]
    assert TABLE.door_for("bar", None) is None
    food = TABLE.shops[1]
    assert food.start == (("JUNKFUD", ()), ("FOODBRAINS", (2,)))
    assert food.sets == ((5032, 0),) and food.models == ("WFYBURG", "TRAY")
    assert TABLE.garage_for("spray").garage_type == 5  # type: ignore[union-attr]
    assert TABLE.globals == ((2388, 3),)


@pytest.mark.parametrize(
    "text",
    [
        "door guns",
        "door guns AMMUNATION1",  # longer than 7
        "shop AMMUN1 stream=AMMU start=CLOTHES",  # started, not streamed
        "shop AMMUN1 stream=AMMU start=AMMU\nshop AMMUN1 stream=AMMU start=AMMU",
        "shop AMMUN1 stream=AMMU start=AMMU colour=red",
        "lorem ipsum",
        "door guns ammun1",  # lower case names are not stock names
    ],
)
def test_table_rejects(text: str) -> None:
    with pytest.raises(DoorTableError):
        parse_door_table(text, "bad")


def test_stock_expectation() -> None:
    table = parse_door_table("expect streamed=3 models=2 globals=100 scripts=1:AMMU", "t")
    assert table.expect.check(["AAA", "AMMU", "X"], 2, 100) == []
    bad = table.expect.check(["AAA", "CLOTHES"], 5, 100)
    assert len(bad) == 3 and "script 1 is CLOTHES, expected AMMU" in bad


def test_shipped_table_loads() -> None:
    table = load_door_table()
    assert table.door_for("ammu_nation", None) is not None
    assert any("FDBURG" in s.markers for s in table.shops)


def test_door_marker_outside_the_building_and_exit_further_out() -> None:
    b = make("osm:way/1", -10, 20, 20, 15)
    doors, notes = plan_shop_doors(
        [pick("guns", "osm:way/1", 0, 27, "osm:way/1")],
        [b],
        street(),
        flat,
        TABLE,
        {"AMMUN1"},
        reserved=157,
    )
    assert notes == ()
    (d,) = doors
    assert d.marker == "AMMUN1" and d.sprite == 6
    assert not point_in_ring(d.x, d.y, b.outer)
    assert d.y == pytest.approx(19.0)
    assert d.exit_y == pytest.approx(16.0)
    assert d.heading_deg == pytest.approx(180.0)
    assert d.z == pytest.approx(flat(d.x, d.y))


def test_doors_need_a_kept_interior_and_room_in_the_pool() -> None:
    b = make("b", -10, 20, 20, 15)
    picks = [pick("food", "b", 0, 27, "b"), pick("guns", "b", 0, 27, "b")]
    doors, notes = plan_shop_doors(picks, [b], street(), flat, TABLE, {"AMMUN1"})
    assert [d.marker for d in doors] == ["AMMUN1"]
    assert any("NOWHERE is not kept" in n for n in notes)
    doors, notes = plan_shop_doors(picks, [b], street(), flat, TABLE, {"AMMUN1"}, reserved=MAX_ENEX)
    assert doors == () and any("pool full" in n for n in notes)
    doors, _ = plan_shop_doors(picks, [b], street(), flat, TABLE, {"AMMUN1"}, services=["food"])
    assert doors == ()


def test_door_without_room_in_front_is_left_out() -> None:
    # Front wall 5.5 m from the centre of an 8 m street: 0.5 m to the kerb line.
    b = make("b", -10, 5.5, 20, 15)
    doors, notes = plan_shop_doors(
        [pick("guns", "b", 0, 12, "b")], [b], street(), flat, TABLE, {"AMMUN1"}
    )
    assert doors == () and any("too little room" in n for n in notes)


def test_door_whose_marker_would_stand_inside_a_building_is_left_out() -> None:
    """A thin footprint against the shop's street front (an overlapping neighbor, a part
    of the building's own outline): there is room further out for the exit point, but the
    marker itself would be inside it, unseen and unreachable. No door, and so no icon."""
    b = make("b", -10, 20, 20, 15)
    sliver = make("n", -10, 19.2, 20, 1.0)
    doors, notes = plan_shop_doors(
        [pick("guns", "b", 0, 27, "b")], [b, sliver], street(), flat, TABLE, {"AMMUN1"}
    )
    assert doors == () and any("inside a building" in n for n in notes)
    # Without the sliver the same shop gets its door.
    doors, notes = plan_shop_doors(
        [pick("guns", "b", 0, 27, "b")], [b], street(), flat, TABLE, {"AMMUN1"}
    )
    assert len(doors) == 1 and notes == ()


def test_garage_box_sits_on_the_forecourt() -> None:
    # Front wall at y = 20, street centre at y = 0: 16 m of forecourt to the kerb.
    b = make("g", -10, 20, 20, 15)
    (g,), notes = plan_garages([pick("spray", "g", 0, 27, "g")], [b], street(), flat, TABLE)
    assert notes == ()
    xs = (g.corner[0], g.front[0], g.back[0])
    ys = (g.corner[1], g.front[1], g.back[1])
    assert max(ys) <= 20.0 and min(ys) >= 4.0 + 1.0 - 1e-6
    assert max(xs) - min(xs) == pytest.approx(5.0)
    assert g.back[2] > g.corner[2]
    # Too little room in front: no garage.
    tight = make("t", -10, 9, 20, 15)
    got, notes = plan_garages([pick("spray", "t", 0, 16, "t")], [tight], street(), flat, TABLE)
    assert got == () and any("too short" in n for n in notes)


def test_garage_line_round_trip(tmp_path: Path) -> None:
    g = IplGarage(100.5, -20.25, 10.0, 108.5, -20.25, 100.5, -6.25, 15.5, 1, 5, "saeg000")
    e = IplEnex(1.0, 2.0, 3.0, 0.0, 1.5, 1.5, 8.0, 4.0, 5.0, 3.0, 180.0, 0, 4, "AMMUN1", 0, 2)
    text = format_ipl([g, e])
    line = "100.5, -20.25, 10, 108.5, -20.25, 100.5, -6.25, 15.5, 1, 5, saeg000"
    assert f"grge\n{line}\nend" in text
    back = parse_ipl(text)
    assert back == [e, g]
    path = tmp_path / "x.ipl"
    path.write_text(text, encoding="ascii")
    assert parse_ipl(path) == back
    with pytest.raises(ValueError):
        format_ipl([IplGarage(0, 0, 5, 1, 0, 0, 1, 4, 1, 5, "x")])  # top below bottom


def test_stock_header_round_trip_through_our_writer() -> None:
    stock = StockTables(("", "INFO", "TRAY"), (("AAA", 8), ("AMMU", 12663), ("JUNKFUD", 13002)))
    data = build_minimal_scm((0.0, 0.0, 5.0), stock=stock)
    header = parse_header(data)
    assert header.model_names == stock.model_names
    assert header.streamed == stock.streamed
    assert header.largest_streamed == 13002
    assert header.global_space == 43800
    with pytest.raises(StockScmError):
        parse_header(b"\x00" * 64)


def _shop_table() -> ShopTable:
    return ShopTable(
        entries=(
            ShopEntry(("AMMUN1", "AMMUN2"), (1,), ((1, ()),)),
            ShopEntry(
                ("FDBURG",), (2, 0), ((2, ()), (0, (2,))), ("FOOD",), (205, -2), ((5032, 0),)
            ),
        ),
        global_ints=((2388, 3),),
        blips=(Blip(10.0, 20.0, 30.0, 6),),
    )


def test_shop_watcher_is_written_and_default_is_unchanged() -> None:
    plain = build_minimal_scm((0.0, 0.0, 5.0))
    stock = StockTables(("", "INFO", "TRAY"), (("AAA", 8), ("AMMU", 12663), ("JUNKFUD", 13002)))
    data = build_minimal_scm((0.0, 0.0, 5.0), stock=stock, shops=_shop_table())
    assert data != plain
    assert build_minimal_scm((0.0, 0.0, 5.0), stock=stock, shops=_shop_table()) == data
    # The thread is started, named, compares the names and starts both scripts.
    assert struct.pack("<H", OP_START_NEW_SCRIPT) in data
    assert b"\x09SAESHOP\x00" in data
    for name in (b"AMMUN1", b"AMMUN2", b"FDBURG", b"FOOD"):
        assert b"\x0e" + bytes([len(name)]) + name in data
    start_ammu = struct.pack("<H", OP_START_NEW_STREAMED_SCRIPT) + b"\x04\x01\x00"
    start_food = struct.pack("<H", OP_START_NEW_STREAMED_SCRIPT) + b"\x04\x00\x04\x02\x00"
    assert start_ammu in data and start_food in data
    assert struct.pack("<H", OP_ADD_SHORT_RANGE_SPRITE_BLIP_FOR_COORD) in data
    # The stock global for the weapon tiers: SET_VAR_INT 2388 3.
    assert b"\x04\x00\x02" + struct.pack("<H", 2388) + b"\x04\x03" in data


def test_shop_watcher_checks() -> None:
    stock = StockTables(("",), (("AAA", 8),))
    with pytest.raises(ValueError):
        build_minimal_scm((0, 0, 5), shops=_shop_table())  # no stock tables
    with pytest.raises(ValueError):
        build_minimal_scm((0, 0, 5), stock=stock, shops=_shop_table())  # script 2 missing
    bad = ShopTable((ShopEntry(("X",), (0,), ((0, ()),), sets=((5033, 1),)),))
    with pytest.raises(ValueError):
        build_minimal_scm((0, 0, 5), stock=stock, shops=bad)  # not a 4-byte slot
