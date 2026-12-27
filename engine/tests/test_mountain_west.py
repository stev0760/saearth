"""The US Mountain West locale (task BL-15, docs/spikes/116): which states take it, its
preset in every biome, the vegetation belts that fall with latitude, and that no other
state or country changed its locale."""

from __future__ import annotations

import string

import pytest

from saearth.build.glue import farmglue, forest
from saearth.build.options import BuildOptions
from saearth.catalog.looks import load_look_table
from saearth.generate.biome import load_biomes
from saearth.generate.building_preset import REST_KIND, load_building_preset
from saearth.generate.forest_style import ForestStyleError, parse_forest_style
from saearth.generate.locales import default_locales_file, load_locales, parse_locales
from saearth.model.weather import koppen_class

BIOMES = load_biomes()
LOCALES = load_locales()
STATES = ("US-CO", "US-UT", "US-ID", "US-MT", "US-WY")
PRESET = "us-mountain-town"


def _preset(locales, country, region, biome) -> str:  # type: ignore[no-untyped-def]
    loc = locales.choose(country, region)
    return farmglue.preset_for(BuildOptions(), BIOMES.named(biome), loc)[0]


def test_the_five_states_take_the_mountain_preset_in_every_biome() -> None:
    for region in STATES:
        loc = LOCALES.choose("US", region)
        assert loc is not None and loc.name == "us-mountain", region
        assert loc.markings is None, region  # US markings: yellow center lines
        for biome in ("temperate", "boreal", "arid", "mediterranean"):
            name, why = farmglue.preset_for(BuildOptions(), BIOMES.named(biome), loc)
            assert name == PRESET, (region, biome)
            assert why == "the us-mountain locale's preset", (region, biome)
    assert not LOCALES.drives_left("US")


def test_the_mountain_towns_fall_in_three_biomes() -> None:
    """The row's towns are temperate, boreal and arid: why the preset is the same in all
    three (an adobe desert town in Boise or Cody would be wrong). Read from the bundled
    climate raster, offline."""
    towns = {
        "Durango": (37.275, -107.88, "temperate"),
        "Bozeman": (45.68, -111.04, "temperate"),
        "Silverton": (37.81, -107.66, "boreal"),
        "Leadville": (39.25, -106.29, "boreal"),
        "Moab": (38.57, -109.55, "arid"),
        "Cody": (44.53, -109.06, "arid"),
    }
    for town, (lat, lon, biome) in towns.items():
        assert BIOMES.for_climate(koppen_class(lat, lon)).name == biome, town


def test_the_preset_names_looks_the_tool_has_and_reads_as_the_mountain_west() -> None:
    preset = load_building_preset(PRESET)
    assert preset.region == PRESET
    assert preset.looks() <= set(load_look_table())
    house = preset.classes["house"]
    # Steep roofs with deep eaves for the snow; metal on many of them.
    assert house.pitch_deg is not None and house.pitch_deg >= 35
    assert house.overhang_m >= 0.5
    metal = sum(w for look, w in house.roofs if look.startswith("roof_metal"))
    assert metal / sum(w for _, w in house.roofs) >= 0.4
    # Wood-frame houses first, little brick.
    walls = dict(house.facades)
    assert walls["siding"] == max(walls.values())
    # The main street: brick blocks and board false fronts behind a parapet.
    shops = dict(preset.classes["commercial"].facades)
    assert shops["brick_arch"] == max(shops.values()) and "oldwest" in shops
    assert preset.classes["commercial"].parapet_m >= 1.0
    # No adobe: that is the desert town's.
    assert not any("adobe" in look for look in preset.looks())
    # Big untyped buildings outside land use are big houses and metal shops, not
    # main-street blocks (the engine's size rows make 300 to 1,500 m2 commercial).
    assert preset.class_by_area(REST_KIND, 45.0) == "garage"
    assert preset.class_by_area(REST_KIND, 450.0) == "house"
    assert preset.class_by_area(REST_KIND, 900.0) == "industrial"
    # The stock log barn may stand in for a barn.
    farm = next(s for s in preset.standins if s.cls == "farm")
    assert "CE_logbarn02" in farm.models


def test_the_preset_sets_no_ground() -> None:
    """The ground is the biome's: green in Durango (temperate), dry in Moab (arid)."""
    for biome in ("temperate", "arid", "boreal"):
        b = BIOMES.named(biome)
        same, note = farmglue.with_preset_ground(b, PRESET)
        assert same is b and note == "", biome


def test_the_woods_change_with_height() -> None:
    style = forest.load_style(PRESET, None, None)
    assert style.looks() <= set(load_look_table())
    # The kinds the biome table's field-edge lines name are all there.
    assert {"oak", "elm", "ash", "hazel", "pine", "spruce"} <= set(style.kinds)
    assert [z.above_m for z in style.zones] == [2150.0, 2500.0, 2950.0]
    assert style.zone_latitude == 37.0 and style.zone_lapse_m == 100.0
    # Durango's valley floor (about 2,000 m) is under the first belt, its hills in it.
    durango = style.at_latitude(37.275)
    assert durango.zones[0].above_m == pytest.approx(2122.5)
    # Montana's belts are lower: about 870 m lower at Bozeman.
    bozeman = style.at_latitude(45.68)
    assert [round(z.above_m) for z in bozeman.zones] == [1282, 1632, 2082]
    assert bozeman.zone_latitude is None  # applied once
    assert bozeman.at_latitude(10.0) is bozeman


def test_the_latitude_line_is_checked_and_changes_nothing_without_it() -> None:
    kinds = (
        "forest kind pine type=conifer leaf=a bark=b height=10-20 crown=0.5 spread=0.2 "
        "lift=10 trunk=0.3\nforest mix mixed pine=1\n"
    )
    plain = parse_forest_style(kinds + "forest zone above=1000 kinds=pine:1\n")
    assert plain.zone_latitude is None and plain.at_latitude(60.0) is plain
    shifted = parse_forest_style(
        kinds + "forest zone above=1000 kinds=pine:1\nforest zones latitude=-40 lapse=50\n"
    )
    # South of the equator too: the distance from the equator counts.
    assert shifted.at_latitude(-44.0).zones[0].above_m == 800.0
    assert shifted.at_latitude(30.0).zones[0].above_m == 1500.0
    for bad in (
        "forest zone above=1000 kinds=pine:1\nforest zones latitude=40\n",
        "forest zone above=1000 kinds=pine:1\nforest zones latitude=95 lapse=50\n",
        "forest zone above=1000 kinds=pine:1\nforest zones latitude=40 lapse=-5\n",
        "forest zones latitude=40 lapse=50\n",
    ):
        with pytest.raises(ForestStyleError):
            parse_forest_style(kinds + bad)
    # The other shipped presets have no latitude line: their belts hold as before.
    for name in ("med-europe-town", "ne-us-small-town", "us-west-coast-town"):
        style = forest.load_style(name, None, None)
        assert style.at_latitude(48.0) is style, name


def test_no_other_state_or_country_changed_its_locale() -> None:
    path = default_locales_file()
    assert path is not None
    text = path.read_text(encoding="utf-8")
    before = parse_locales(
        "\n".join(line for line in text.splitlines() if not line.startswith("locale us-mountain "))
    )
    regions = [None, "US-PA", "US-NM", "US-AZ", "US-NV", "US-TX", "US-KS", "US-AK", "US-HI"]
    regions += ["US-CA", "US-OR", "US-WA", "US-NE", "US-SD", "US-ND"]
    for region in regions:
        for biome in ("temperate", "arid", "boreal", "mediterranean"):
            assert _preset(LOCALES, "US", region, biome) == _preset(before, "US", region, biome), (
                region,
                biome,
            )
    # The north-eastern test town and the desert town keep theirs.
    assert _preset(LOCALES, "US", "US-PA", "temperate") == "ne-us-small-town"
    assert _preset(LOCALES, "US", "US-NM", "arid") == "sw-us-desert-town"
    for region in STATES:
        assert _preset(before, "US", region, "temperate") == "ne-us-small-town", region
    checked = 0
    for a in string.ascii_uppercase:
        for b in string.ascii_uppercase:
            cc = a + b
            old, now = before.choose(cc, None), LOCALES.choose(cc, None)
            assert (old and old.name, old and old.preset) == (now and now.name, now and now.preset)
            checked += 1
    assert checked == 26 * 26
