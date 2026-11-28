"""object.dat writer: rows written, read back the way the game reads them, and the map's
file built from a synthetic stock file (no stock row in the repo)."""

from __future__ import annotations

from pathlib import Path

import pytest

from saearth.writers._text import TextFormatError
from saearth.writers.objectdat import (
    DAMAGE_BREAKABLE,
    MARKER,
    RESPONSE_LAMPPOST,
    ObjectData,
    extend,
    format_row,
    parse_row,
    read_rows,
    row_names,
    slots_used,
    write_object_dat,
)

# A made-up stock file in the stock layout: header comments, rows with and without the
# comma after the name, the end marker, a row after it the game never reads.
STOCK = "\r\n".join(
    [
        "; (A) Object Name",
        ";Name\tMass\tTurnMass",
        "",
        "box_a,\t\t10.0,\t\t10.0\t\t0.99,\t\t0.03,\t\t50.0,\t\t0.0,\t2.5,\t20,\t2,\t1,\t0,\t2,"
        "\t0.0, 0.0, 0.0,\t\texplosion_crate",
        "pole_b\t\t600.0,\t\t4000.0\t\t0.99,\t\t0.05,\t\t50.0,\t\t240.0,\t1.0,\t0,\t1,\t0,\t0,"
        "\t0,\t0.0, 0.0, 0.0,\t\tnone",
        "sign_c,\t\t30.0,\t\t50.0   \t\t0.99,\t\t0.05,\t\t50.0,\t\t100.0,  1.0,\t0,\t1,\t1,"
        "\t0,\t0,\t0.0, 0.0, 0.0,\t\tnone",
        "",
        "* ;end of file",
        "after_end,\t30.0,\t50.0,\t0.99,\t0.05,\t50.0,\t100.0,\t1.0,\t0,\t1,\t1,\t0,\t0",
    ]
)


def sign(name: str) -> ObjectData:
    return ObjectData(
        name,
        30.0,
        50.0,
        0.99,
        0.05,
        50.0,
        100.0,
        1.0,
        special_response=RESPONSE_LAMPPOST,
        camera_avoid=1,
    )


def test_row_round_trip() -> None:
    row = sign("saers_stop")
    line = format_row(row)
    assert line.startswith("saers_stop,\t")
    assert parse_row(line) == row


def test_stock_rows_read_as_the_game_reads_them() -> None:
    rows = read_rows(STOCK)
    assert [r.name for r in rows] == ["box_a", "pole_b", "sign_c"]
    assert rows[1].mass == 600.0 and rows[1].uproot_limit == 240.0
    assert rows[0].fx_type == 2 and rows[0].fx_name == "explosion_crate"
    # A name with no comma after it is still the name (the game turns commas to spaces).
    assert row_names(STOCK) == {"box_a", "pole_b", "sign_c"}


def test_extend_inserts_before_the_end_marker_and_reads_back(tmp_path: Path) -> None:
    ours = [sign("saersp1"), sign("saers_stop")]
    text = extend(STOCK, ours)
    lines = text.split("\r\n")
    end = next(k for k, ln in enumerate(lines) if ln.startswith("*"))
    marker = lines.index(MARKER)
    assert marker < end
    # Sorted by name, all before the end marker, the stock lines untouched around them.
    assert [r.name for r in read_rows(text)] == [
        "box_a",
        "pole_b",
        "sign_c",
        "saers_stop",
        "saersp1",
    ]
    assert all(ln in lines for ln in STOCK.split("\r\n"))
    path = tmp_path / "object.dat"
    write_object_dat(STOCK, ours, path)
    assert path.read_bytes() == text.encode("latin-1")
    assert read_rows(path.read_text(encoding="latin-1"))[-1] == sign("saersp1")


def test_rows_equal_to_a_stock_row_take_no_new_slot() -> None:
    stock_rows = read_rows(STOCK)
    before = slots_used(stock_rows)
    after = slots_used([*stock_rows, sign("saers_stop"), sign("saersp1")])
    assert before == 5 + 3
    assert after == before


def test_without_an_end_marker_rows_are_appended() -> None:
    text = extend("a,\t1.0,\t1.0,\t0.99,\t0.1,\t50.0,\t0.0,\t1.0,\t0,\t0,\t0,\t0,\t0", [sign("x")])
    assert [r.name for r in read_rows(text)] == ["a", "x"]


def test_refusals() -> None:
    with pytest.raises(TextFormatError):
        extend(STOCK, [sign("SIGN_C")])  # the stock file has it
    with pytest.raises(TextFormatError):
        extend(STOCK, [sign("a"), sign("A")])
    with pytest.raises(TextFormatError):
        format_row(ObjectData("b", 30.0, 50.0, 0.99, 0.05, 50.0, 100.0, 1.0, DAMAGE_BREAKABLE))
    with pytest.raises(TextFormatError):
        format_row(ObjectData("b", 0.0, 50.0, 0.99, 0.05, 50.0, 100.0, 1.0))
    with pytest.raises(TextFormatError):
        format_row(ObjectData("bad name", 30.0, 50.0, 0.99, 0.05, 50.0, 100.0, 1.0))


def test_replace_swaps_a_stock_row_in_place() -> None:
    """A copied stock model with other physics (the knock-over field fence, spike 65)."""
    from saearth.writers.objectdat import ObjectData, extend, read_rows

    stock = (
        "; header\r\n"
        "fencea, 150, 150, 0.99, 0.05, 50, 1000, 0.7, 0, 0, 1, 0, 0, 0 0 0, none\r\n"
        "other, 30, 50, 0.99, 0.05, 50, 100, 1, 0, 1, 1, 0, 0, 0 0 0, none\r\n"
        "*\r\n"
    )
    new = ObjectData("FenceA", 150, 300, 0.99, 0.05, 50, 200, 1.0, special_response=4)
    text = extend(stock, [], [new])
    rows = {r.name.lower(): r for r in read_rows(text)}
    assert rows["fencea"].uproot_limit == 200 and rows["fencea"].special_response == 4
    assert rows["other"].uproot_limit == 100
    assert sum(1 for r in read_rows(text) if r.name.lower() == "fencea") == 1
    # A replaced name the stock file lacks is added with the map's rows.
    added = extend(stock, [], [ObjectData("newfence", 150, 300, 0.99, 0.05, 50, 200, 1.0)])
    assert "newfence" in {r.name.lower() for r in read_rows(added)}
