"""Regional building presets: parsing, errors, lookups, and the repo's own preset."""

from __future__ import annotations

from pathlib import Path

import pytest

from saearth.catalog.looks import LookTableError, load_look_table, parse_look_table
from saearth.generate.building_preset import (
    PresetError,
    load_building_preset,
    parse_building_preset,
)

MINIMAL = """
region test-town
defaults foundation=a soffit=a chimney=a porch=a dock=a canopy=a spire=a
facade plain_f wall=a upper=b door=c bay=3 tints=200,190,180/100,90,80
facade composed wall=a window=w shop=s bay=4 sill=1.0
class house facades=plain_f:3,composed:1 roofs=r1:2,r2 flat=f1 porch=0.5 chimney=0.25 overhang=0.4
class church facades=plain_f pitched=yes pitch=45 span=20 area=900 steeple=yes
class default facades=plain_f flat=f1 front=none
landuse residential 30:shed 60:garage 400:house inf:apartments
group residential house,apartments
outbuilding max_area=50 near=10 ratio=2 garage_min=15
neighbours radius=70 min=2 share=0.6
mainstreet roads=primary within=8 min_area=90 near=1 radius=50 class=commercial
name "fire company" civic
name church church
"""


def test_parse_minimal() -> None:
    p = parse_building_preset(MINIMAL)
    assert p.region == "test-town"
    assert p.facades["plain_f"].tints == ((200, 190, 180), (100, 90, 80))
    assert p.facades["composed"].sill_m == 1.0
    house = p.style("house")
    assert house.facades == (("plain_f", 3.0), ("composed", 1.0))
    assert house.roofs == (("r1", 2.0), ("r2", 1.0))
    assert house.porch == 0.5 and house.overhang_m == 0.4
    church = p.style("church")
    assert church.pitched is True and church.pitch_deg == 45 and church.steeple
    assert p.style("barn") is p.classes["default"]
    assert p.style("default").front == "none"
    assert p.outbuilding.max_area_m2 == 50 and p.neighbours.share == 0.6
    assert p.mainstreet.roads == ("primary",) and p.mainstreet.within_m == 8
    assert p.groups == {"house": "residential", "apartments": "residential"}
    assert p.looks() == {"a", "b", "c", "w", "s", "r1", "r2", "f1"}


def test_class_by_area_and_names() -> None:
    p = parse_building_preset(MINIMAL)
    assert p.class_by_area("residential", 10) == "shed"
    assert p.class_by_area("residential", 59.9) == "garage"
    assert p.class_by_area("residential", 1e6) == "apartments"
    assert p.class_by_area("industrial", 100) is None
    assert p.name_class("Lock Haven Fire Company No. 2") == "civic"
    assert p.name_class("St. Paul's CHURCH") == "church"
    # Whole words only: "churchill" is not "church".
    assert p.name_class("Churchill Plaza") is None
    assert p.name_class(None) is None


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("class house facades=nope", "unknown facade"),
        ("facade x wall=a", "needs upper= or window="),
        ("facade x upper=a", "needs wall="),
        ("class house facades=plain_f front=window", "front must be"),
        ("class house facades=plain_f porch=2", "shares"),
        ("landuse residential 60:garage 30:shed", "rising"),
        ("facade x wall=a upper=b tints=1,2", "r,g,b"),
        ("facade x wall=a upper=b bay=0.1", "bay"),
        ("bogus thing", "unknown entry"),
        ("class house facades=plain_f colour=red", "bad field"),
        ("class house facades=plain_f ridge=across", "ridge must be"),
    ],
)
def test_errors(line: str, message: str) -> None:
    base = MINIMAL.replace("class house facades=plain_f:3", "class housex facades=plain_f:3")
    with pytest.raises(PresetError, match=message):
        parse_building_preset(base + "\n" + line + "\n")


def test_ridge_key_is_off_unless_a_class_says_along_row() -> None:
    """``ridge=along_row`` (docs/spikes/90): off by default and with ``long_side``; only
    the British Isles preset sets it, on its row classes, so every other preset (the
    European town's gable-to-street houses, the US presets) keeps its roofs."""
    p = parse_building_preset(
        MINIMAL
        + "class terrace facades=plain_f pitched=yes attached=yes ridge=along_row\n"
        + "class civic facades=plain_f pitched=yes attached=yes ridge=long_side\n"
    )
    assert p.style("terrace").ridge_along_row
    assert not p.style("civic").ridge_along_row and not p.style("house").ridge_along_row
    british = load_building_preset("british-isles-town")
    rows = {c for c, s in british.classes.items() if s.ridge_along_row}
    assert rows == {"house", "residential", "terrace", "apartments", "commercial"}
    for name in ("eu-central-town", "ne-us-small-town"):
        assert not any(s.ridge_along_row for s in load_building_preset(name).classes.values())


def test_needs_region_default_and_defaults() -> None:
    with pytest.raises(PresetError, match="region"):
        parse_building_preset(MINIMAL.replace("region test-town", ""))
    with pytest.raises(PresetError, match="default"):
        parse_building_preset(MINIMAL.replace("class default", "class other"))
    with pytest.raises(PresetError, match="defaults lack"):
        parse_building_preset(MINIMAL.replace("spire=a", ""))


def test_load_checks_file_name(tmp_path: Path) -> None:
    (tmp_path / "test-town.txt").write_text(MINIMAL, encoding="utf-8")
    assert load_building_preset("test-town", tmp_path).region == "test-town"
    (tmp_path / "other.txt").write_text(MINIMAL, encoding="utf-8")
    with pytest.raises(PresetError, match="does not match"):
        load_building_preset("other", tmp_path)


def test_repo_preset_uses_only_known_looks() -> None:
    """The shipped preset parses and every look it names is in the look table (names
    only; nothing here reads the game)."""
    preset = load_building_preset()
    table = load_look_table()
    assert preset.looks() <= set(table)
    for f in preset.facades.values():
        for look in (f.door, f.shop, f.shopdoor, f.garage, f.dock, f.window):
            if look is not None:
                assert table[look].height is not None, look


def test_look_table_height() -> None:
    t = parse_look_table("w texture=x txd=y metres=2 height=3.5\nv texture=x txd=y metres=2")
    assert t["w"].height_m == 3.5
    assert t["v"].height is None and t["v"].height_m == 2.0
    with pytest.raises(LookTableError, match="height"):
        parse_look_table("w texture=x txd=y metres=2 height=0")


def test_upland_line_and_class_key() -> None:
    """docs/spikes/100: a class's wall sets in the hills and mountains."""
    text = MINIMAL.replace(
        "class house facades=plain_f:3,composed:1",
        "class house facades=plain_f:3,composed:1 upland=composed:2",
    )
    with pytest.raises(PresetError, match="no upland line"):
        parse_building_preset(text)
    p = parse_building_preset(text + "upland above=500 slope=12\n")
    assert p.upland is not None and (p.upland.above_m, p.upland.slope_deg) == (500.0, 12.0)
    assert p.classes["house"].upland == (("composed", 2.0),)
    assert p.classes["church"].upland == ()
    with pytest.raises(PresetError, match="unknown facade"):
        parse_building_preset(
            text.replace("upland=composed:2", "upland=nothing:1") + "upland above=500\n"
        )
    assert parse_building_preset(MINIMAL).upland is None


def test_mediterranean_preset_has_a_mountain_look() -> None:
    preset = load_building_preset("med-europe-town")
    table = load_look_table()
    assert preset.upland is not None
    assert "fieldstone" in preset.facades and preset.looks() <= set(table)
    # No whitewash (the islands' look) on mountain houses.
    assert all(name != "whitewash" for name, _ in preset.classes["house"].upland)
