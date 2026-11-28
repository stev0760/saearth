from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import pytest

from saearth.writers._text import TextFormatError
from saearth.writers.gtadat import (
    GTA_DAT_NAME,
    GtaDatLine,
    Kind,
    format_gta_dat,
    normalize_game_path,
    parse_gta_dat,
    write_gta_dat,
)
from saearth.writers.water import (
    VISIBLE,
    WaterPlane,
    WaterVertex,
    format_water,
    parse_water,
    write_water,
)


def _normalized(lines: list[GtaDatLine]) -> list[GtaDatLine]:
    return sorted(
        (dataclasses.replace(x, path=normalize_game_path(x.path)) for x in lines),
        key=lambda x: (x.kind.value, x.path),
    )


def test_gtadat_round_trip_and_order(tmp_path: Path) -> None:
    lines = [
        GtaDatLine(Kind.IPL, "data/maps/my/my.ipl"),
        GtaDatLine(Kind.IDE, "DATA\\MAPS\\my\\my.ide"),
        GtaDatLine(Kind.COLFILE, "MODELS\\my.col", 0),
        GtaDatLine(Kind.IMG, "MODELS\\my.img"),
        GtaDatLine(Kind.IDE, "DATA\\MAPS\\my\\my2.ide"),
    ]
    path = tmp_path / GTA_DAT_NAME
    write_gta_dat(lines, path)
    text = path.read_bytes().decode()
    assert text == (
        "IMG MODELS\\my.img\n"
        "COLFILE 0 MODELS\\my.col\n"
        "IDE DATA\\MAPS\\my\\my.ide\n"
        "IDE DATA\\MAPS\\my\\my2.ide\n"
        "IPL data\\maps\\my\\my.ipl\n"
    )
    parsed = parse_gta_dat(path)
    key = lambda x: (x.kind.value, x.path)  # noqa: E731
    assert sorted(parsed, key=key) == _normalized(lines)
    assert format_gta_dat(parsed) == text


def test_gtadat_parse_ignores_other_commands() -> None:
    got = parse_gta_dat("SPLASH loadsc2\n# x\nIDE DATA\\A.IDE\nTEXDICTION MODELS\\X.TXD\nEXIT\n")
    assert got == [GtaDatLine(Kind.IDE, "DATA\\A.IDE")]


@pytest.mark.parametrize(
    "line",
    [
        GtaDatLine(Kind.IDE, "C:\\x\\a.ide"),
        GtaDatLine(Kind.IDE, "\\abs\\a.ide"),
        GtaDatLine(Kind.IDE, "/abs/a.ide"),
        GtaDatLine(Kind.IDE, "..\\a.ide"),
        GtaDatLine(Kind.IDE, "my dir\\a.ide"),
        GtaDatLine(Kind.IDE, "data\\a.ipl"),
        GtaDatLine(Kind.COLFILE, "a.col"),
        GtaDatLine(Kind.IDE, "a.ide", 1),
        GtaDatLine(Kind.IPL, ""),
    ],
)
def test_gtadat_rejects(line: GtaDatLine) -> None:
    with pytest.raises(TextFormatError):
        format_gta_dat([line])


def test_gtadat_duplicate() -> None:
    with pytest.raises(TextFormatError, match="duplicate"):
        format_gta_dat([GtaDatLine(Kind.IDE, "a.ide"), GtaDatLine(Kind.IDE, "A.IDE")])


def _plane(quad: bool = True, flags: int = VISIBLE) -> WaterPlane:
    v = [
        WaterVertex(-10, -10, 0, 0, 0, 0.051, 0.102),
        WaterVertex(10, -10, 0.5),
        WaterVertex(-10, 10, 1.25, 0.1, 0.2, 0.3, 0.4),
        WaterVertex(10, 10, 0),
    ]
    return WaterPlane(tuple(v if quad else v[:3]), flags)


def test_water_round_trip(tmp_path: Path) -> None:
    planes = [_plane(), _plane(False, 0), _plane(True, 3)]
    path = tmp_path / "water.dat"
    write_water(planes, path)
    raw = path.read_bytes().decode()
    assert raw.startswith("processed\n") and "\r" not in raw
    assert parse_water(path) == planes
    assert format_water(planes) == raw
    assert len(raw.splitlines()[1].split()) == 29
    assert len(raw.splitlines()[2].split()) == 22


def test_water_rejects() -> None:
    with pytest.raises(TextFormatError):
        format_water([WaterPlane(_plane().vertices[:2])])
    with pytest.raises(TextFormatError):
        format_water([WaterPlane(_plane().vertices, -1)])
    with pytest.raises(TextFormatError):
        format_water([WaterPlane((WaterVertex(math.nan, 0, 0),) * 3)])
    with pytest.raises(TextFormatError, match="line 2"):
        parse_water("processed\n1 2 3\n")


def test_real_water_round_trip(sa_install: Path, tmp_path: Path) -> None:
    first = parse_water(sa_install / "data" / "water.dat")
    assert len(first) > 100
    out = tmp_path / "water.dat"
    write_water(first, out)
    assert parse_water(out) == first


def test_real_gtadat_round_trip(sa_install: Path, tmp_path: Path) -> None:
    first = parse_gta_dat(sa_install / "data" / "gta.dat")
    assert any(x.kind is Kind.IPL for x in first)
    out = tmp_path / GTA_DAT_NAME
    write_gta_dat(first, out)
    key = lambda x: (x.kind.value, x.path)  # noqa: E731
    assert sorted(parse_gta_dat(out), key=key) == _normalized(first)


def test_ide_goes_before_the_first_ipl_line() -> None:
    """object.dat is read at the first IPL line: an IDE with object.dat rows must come
    before it (docs/spikes/44-knock-over-signs.md)."""
    from saearth.writers.gtadat import before_first_ipl

    stock = ["IMG DATA/A.IMG", "IDE DATA/MAPS/X.IDE", "# zones", "IPL DATA/MAP.ZON", "IPL B.IPL"]
    early = [GtaDatLine(Kind.IDE, "data/maps/saearth/roadsigns.ide")]
    out = before_first_ipl(stock, early)
    assert out[3] == early[0].to_line()
    assert out[:3] == stock[:3] and out[4:] == stock[3:]
    assert before_first_ipl(stock, []) == stock
    assert before_first_ipl(["IDE A.IDE"], early)[-1].endswith("roadsigns.ide")
    with pytest.raises(TextFormatError):
        before_first_ipl(out, early)
