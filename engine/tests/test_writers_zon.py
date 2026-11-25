"""Zone files (info.zon, map.zon): write, read back, compare; limits; stock files."""

from __future__ import annotations

from pathlib import Path

import pytest

from saearth.writers._text import TextFormatError
from saearth.writers.zon import (
    MAX_NAVI_ZONES,
    ZONE_MAP,
    ZONE_NAVI,
    ZoneLine,
    format_zon,
    info_lines,
    map_lines,
    parse_zon,
    read_zon,
    write_zon,
)

LINES = [
    ZoneLine("SZ00001", ZONE_NAVI, -3000, -3000, -500, -2850, -2700, 2000, 1, "SN00001"),
    ZoneLine("SZ00002", ZONE_NAVI, -2850, -3000, -500, 3000, 3000, 2000, 1, "SN00002"),
    ZoneLine("SAEMAP", ZONE_MAP, -3000, -3000, -500, 3000, 3000, 2000, 1, "UNUSED"),
]


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "data" / "info.zon"
    write_zon(path, LINES)
    assert read_zon(path) == LINES
    text = path.read_text(encoding="ascii")
    assert text.splitlines()[0] == "zone"
    assert text.splitlines()[-1] == "end"
    assert text.splitlines()[1] == "SZ00001, 0, -3000, -3000, -500, -2850, -2700, 2000, 1, SN00001"
    assert "\r" not in text


def test_output_is_deterministic() -> None:
    assert format_zon(LINES) == format_zon(list(LINES))


@pytest.mark.parametrize(
    "bad",
    [
        ZoneLine("TOOLONG1", ZONE_NAVI, 0, 0, 0, 1, 1, 1, 1, "K"),
        ZoneLine("A B", ZONE_NAVI, 0, 0, 0, 1, 1, 1, 1, "K"),
        ZoneLine("A", 2, 0, 0, 0, 1, 1, 1, 1, "K"),
        ZoneLine("A", ZONE_NAVI, 5, 0, 0, 1, 1, 1, 1, "K"),
        ZoneLine("A", ZONE_NAVI, 0, 0, 0, 40000, 1, 1, 1, "K"),
        ZoneLine("A", ZONE_NAVI, 0, 0, 0, 1, 1, 1, 4, "K"),
        ZoneLine("A", ZONE_NAVI, 0, 0, 0, 1, 1, 1, 1, "~r~"),
    ],
)
def test_rejects_bad_lines(bad: ZoneLine) -> None:
    with pytest.raises(TextFormatError):
        format_zon([bad])


def test_rejects_more_zones_than_the_game_takes() -> None:
    many = [
        ZoneLine(f"Z{i}", ZONE_NAVI, 0, 0, 0, 1, 1, 1, 1, "K") for i in range(MAX_NAVI_ZONES + 1)
    ]
    with pytest.raises(TextFormatError):
        format_zon(many)
    format_zon(many[:-1])


def test_helpers_build_lines_from_zones() -> None:
    class Box:
        label = "SZ00001"
        text_key = "SN00001"
        x1, y1, z1, x2, y2, z2 = -3000, -3000, -500, 0, 0, 2000

    (line,) = info_lines([Box()], level=0)
    assert line == ZoneLine("SZ00001", ZONE_NAVI, -3000, -3000, -500, 0, 0, 2000, 0, "SN00001")
    (m,) = map_lines(level=1)
    assert parse_zon(format_zon([m])) == [m]


def test_parses_fractional_stock_style_lines() -> None:
    text = "zone\nLIND4a, 0, 2541.7, -2059.23, -89.0839, 2703.58, -1941.4, 110.916, 1, LIND\nend\n"
    (z,) = parse_zon(text)
    assert (z.label, z.x1, z.y1, z.z1, z.x2, z.text_key) == (
        "LIND4A",
        2541,
        -2059,
        -89,
        2703,
        "LIND",
    )


@pytest.mark.game_files
def test_stock_zone_files_parse_and_round_trip(sa_install: Path) -> None:
    info = parse_zon(sa_install / "data" / "info.zon")
    maps = parse_zon(sa_install / "data" / "map.zon")
    assert len(info) == 378
    assert {z.zone_type for z in info} == {ZONE_NAVI}
    assert len(maps) == 6
    assert {z.zone_type for z in maps} == {ZONE_MAP}
    # Once truncated to whole metres (as the game stores them) they write and read back.
    assert parse_zon(format_zon(maps)) == maps
    restricted = [z for z in info if z.text_key == "REST"]
    assert [z.label for z in restricted] == ["REST"]
