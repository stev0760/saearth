"""The East Africa locale and the tropical-savanna biome (tasks BL-10 and BL-11,
docs/spikes/98): which countries and climates take them, the preset's rules for a town
of small houses, and that no other country's locale changed."""

from __future__ import annotations

import string

from saearth.build.glue import farmglue
from saearth.build.options import BuildOptions
from saearth.catalog.looks import load_look_table
from saearth.generate import props
from saearth.generate.biome import load_biomes
from saearth.generate.building_preset import REST_KIND, load_building_preset
from saearth.generate.locales import default_locales_file, load_locales, parse_locales
from saearth.generate.surfaces import Surface

BIOMES = load_biomes()
COUNTRIES = ("ET", "KE", "TZ", "UG", "RW", "BI")


def test_a_map_there_takes_the_preset_in_every_biome() -> None:
    table = load_locales()
    for cc in COUNTRIES:
        loc = table.choose(cc, None)
        assert loc is not None and loc.name == "east-africa", cc
        assert loc.markings == "white", cc
        for biome in ("tropical-savanna", "temperate", "arid"):
            name, why = farmglue.preset_for(BuildOptions(), BIOMES.named(biome), loc)
            assert name == "east-africa-town" and why == "the east-africa locale's preset"
    # Kenya, Tanzania and Uganda drive on the left.
    assert {cc for cc in COUNTRIES if cc in table.left_hand} == {"KE", "TZ", "UG"}


def test_the_savanna_biome_takes_the_dry_season_tropics() -> None:
    savanna = BIOMES.named("tropical-savanna")
    assert savanna.climates == ("Aw", "As")
    for cls in ("Aw", "As"):
        assert BIOMES.for_climate(cls).name == "tropical-savanna", cls
    # The rainforest classes are not built: they keep the default.
    assert BIOMES.for_climate("Af").name == "temperate"
    looks = savanna.ground_look_table()
    # Tall grass on open ground, red earth round the buildings: no lawn.
    assert looks[Surface.FIELD] == "savanna_grass" and looks[Surface.URBAN_GRASS] == "savanna_earth"
    assert savanna.farmland and savanna.looks() <= set(load_look_table())
    table = load_look_table()
    assert table["savanna_grass"].tint is not None and table["savanna_earth"].tint is not None
    # Palms and bushy trees in the streets, no cacti.
    region = props.REGIONS["tropical-savanna"]
    assert region.climate_tag == "arid" and "cactus" in region.exclude_subtypes
    assert "palm" not in region.exclude_subtypes


def test_the_preset_is_a_town_of_small_iron_roofed_houses() -> None:
    preset = load_building_preset("east-africa-town")
    table = load_look_table()
    assert preset.looks() <= set(table)
    house = preset.classes["house"]
    assert house.storeys == 1 and house.chimney == 0
    iron = sum(w for look, w in house.roofs if look.startswith(("roof_metal", "roof_tin")))
    assert iron == sum(w for _, w in house.roofs)
    assert table["roof_metal_rust"].texture == table["roof_metal_grey"].texture
    # A small footprint is a dwelling, and no garage is ever guessed: not in a land use,
    # not beside a house, not among the untyped rest.
    assert preset.class_by_area("residential", 20.0) == "house"
    assert preset.class_by_area("residential", 55.0) == "house"
    assert preset.class_by_area("residential", 10.0) == "shed"
    for kind, rows in preset.landuse.items():
        assert all(cls != "garage" for _, cls in rows), kind
    assert REST_KIND in preset.landuse
    assert preset.outbuilding.garage_min_m2 > preset.outbuilding.max_area_m2
    assert not any(s.cls in ("church", "farm") for s in preset.standins)


def test_no_other_country_changed_its_locale() -> None:
    path = default_locales_file()
    assert path is not None
    text = path.read_text(encoding="utf-8")
    before = parse_locales(
        "\n".join(line for line in text.splitlines() if not line.startswith("locale east-africa "))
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
