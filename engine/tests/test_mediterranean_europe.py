"""The Mediterranean Europe locale (task BL-15, docs/spikes/96): which countries take it,
its preset and road markings, and that no other country's locale changed."""

from __future__ import annotations

import string

from saearth.build.glue import farmglue
from saearth.build.options import BuildOptions
from saearth.catalog.looks import load_look_table
from saearth.generate.biome import load_biomes
from saearth.generate.building_preset import load_building_preset
from saearth.generate.locales import default_locales_file, load_locales, parse_locales

BIOMES = load_biomes()
COUNTRIES = ("ES", "PT", "IT", "GR", "MT", "CY", "AD", "SM", "VA", "GI", "HR", "ME", "AL")


def test_a_map_there_takes_the_preset_in_every_biome() -> None:
    table = load_locales()
    for cc in COUNTRIES:
        loc = table.choose(cc, None)
        assert loc is not None and loc.name == "mediterranean-europe", cc
        assert loc.markings == "white", cc
        # Nafplio is mediterranean; inland Spain arid; northern Italy temperate.
        for biome in ("mediterranean", "arid", "temperate"):
            name, why = farmglue.preset_for(BuildOptions(), BIOMES.named(biome), loc)
            assert name == "med-europe-town", (cc, biome)
            assert why == "the mediterranean-europe locale's preset", (cc, biome)
    # Nafplio: Greece, the Peloponnese.
    assert table.choose("GR", "GR-J") == table.choose("GR", None)
    # Malta and Cyprus drive on the left; the others on the right.
    assert {cc for cc in COUNTRIES if cc in table.left_hand} == {"MT", "CY"}


def test_the_preset_names_looks_the_tool_has_and_reads_as_the_south() -> None:
    preset = load_building_preset("med-europe-town")
    assert preset.looks() <= set(load_look_table())
    house = preset.classes["house"]
    # Low clay-tile roofs with almost no eaves, also on old-town rows; few chimneys.
    assert house.pitch_deg == 25 and house.pitched and house.attached
    assert max(house.roofs, key=lambda r: r[1])[0] == "roof_clay"
    assert house.overhang_m <= 0.15 and house.chimney <= 0.2 and house.porch == 0
    # Apartment blocks: flat roofs behind a parapet.
    flats = preset.classes["apartments"]
    assert not flats.pitched and flats.parapet_m >= 0.6
    # No stock barn or clapboard church takes a building's place.
    assert not any(s.cls in ("church", "farm") for s in preset.standins)


def test_the_town_ground_is_dry_there_and_stays_a_lawn_in_california() -> None:
    """A preset's ``ground`` lines win over the biome's: the yards of a Mediterranean
    town are dry grass, while the same biome keeps its green lawn for California."""
    from saearth.generate.surfaces import Surface

    med = BIOMES.named("mediterranean")
    stock_lawn = med.ground_look_table()[Surface.URBAN_GRASS]
    assert stock_lawn == "grass_lawn" and "lawn" not in med.ground
    europe, note = farmglue.with_preset_ground(med, "med-europe-town")
    assert europe.ground["lawn"] == ("desert_grass", "GRASS_SHORT_DRY")
    assert europe.ground_look_table()[Surface.URBAN_GRASS] == "desert_grass"
    assert europe.surface_names()[Surface.URBAN_GRASS] == "GRASS_SHORT_DRY"
    assert europe.ground["open"] == med.ground["open"] and "desert_grass" in europe.looks()
    assert note == "ground from the building preset med-europe-town: lawn desert_grass"
    for other in ("us-california-town", "ne-us-small-town", "no-such-preset"):
        same, said = farmglue.with_preset_ground(med, other)
        assert same is med and said == "", other


def test_a_preset_ground_line_is_checked() -> None:
    import pytest

    from saearth.generate.biome import BiomeError, preset_ground

    text = "class x\nground rock look=a surface=B # why\n"
    assert preset_ground(text) == {"rock": ("a", "B")}
    for bad in (
        "ground pond look=a surface=B",
        "ground lawn look=a",
        "ground lawn look=a colour=b",
    ):
        with pytest.raises(BiomeError):
            preset_ground(bad)


def test_no_other_country_changed_its_locale() -> None:
    path = default_locales_file()
    assert path is not None
    text = path.read_text(encoding="utf-8")
    before = parse_locales(
        "\n".join(
            line
            for line in text.splitlines()
            if not line.startswith("locale mediterranean-europe ")
        )
    )
    after = load_locales()
    checked = 0
    for a in string.ascii_uppercase:
        for b in string.ascii_uppercase:
            cc = a + b
            if cc in COUNTRIES:
                continue
            old, now = before.choose(cc, None), after.choose(cc, None)
            assert (old and old.name, old and old.preset, old and old.markings) == (
                now and now.name,
                now and now.preset,
                now and now.markings,
            ), cc
            checked += 1
    assert checked == 26 * 26 - len(COUNTRIES)
