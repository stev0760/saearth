"""The Southern Africa locale (task BL-15, docs/spikes/97): which countries take it, its
preset and road markings, and that no other country's locale changed."""

from __future__ import annotations

import string

from saearth.build.glue import farmglue
from saearth.build.options import BuildOptions
from saearth.catalog.looks import load_look_table
from saearth.generate.biome import load_biomes
from saearth.generate.building_preset import load_building_preset
from saearth.generate.locales import default_locales_file, load_locales, parse_locales

BIOMES = load_biomes()
COUNTRIES = ("ZA", "ZW", "ZM", "MZ", "BW", "NA", "LS", "SZ", "MW", "AO")


def test_a_map_there_takes_the_preset_in_every_biome() -> None:
    table = load_locales()
    for cc in COUNTRIES:
        loc = table.choose(cc, None)
        assert loc is not None and loc.name == "southern-africa", cc
        assert loc.markings == "white", cc
        # Makhanda is temperate; Graaff-Reinet arid; the Cape mediterranean.
        for biome in ("temperate", "arid", "mediterranean"):
            name, why = farmglue.preset_for(BuildOptions(), BIOMES.named(biome), loc)
            assert name == "southern-africa-town", (cc, biome)
            assert why == "the southern-africa locale's preset", (cc, biome)
    # Makhanda and Graaff-Reinet: South Africa, the Eastern Cape.
    assert table.choose("ZA", "ZA-EC") == table.choose("ZA", None)
    # All drive on the left but Angola.
    assert {cc for cc in COUNTRIES if cc not in table.left_hand} == {"AO"}


def test_the_preset_names_looks_the_tool_has_and_reads_as_the_region() -> None:
    preset = load_building_preset("southern-africa-town")
    assert preset.looks() <= set(load_look_table())
    house = preset.classes["house"]
    # One storey under corrugated iron, a veranda on half.
    assert house.storeys == 1 and house.porch == 0.5
    iron = sum(w for look, w in house.roofs if look.startswith("roof_metal"))
    assert iron > sum(w for _, w in house.roofs) / 2
    # A low town: unmapped shops and flats get at most two storeys.
    assert all(preset.classes[c].storeys in (1, 2) for c in ("commercial", "apartments", "retail"))
    # The new roof is the corrugated one, painted.
    table = load_look_table()
    assert table["roof_metal_green"].texture == table["roof_metal_grey"].texture
    assert table["roof_metal_green"].tint is not None
    # No stock barn or clapboard church takes a building's place.
    assert not any(s.cls in ("church", "farm") for s in preset.standins)
    # The ground is the biome's: no line of its own (a lawn in Makhanda, dirt in the Karoo).
    assert farmglue.with_preset_ground(BIOMES.named("arid"), "southern-africa-town")[1] == ""


def test_no_other_country_changed_its_locale() -> None:
    path = default_locales_file()
    assert path is not None
    text = path.read_text(encoding="utf-8")
    before = parse_locales(
        "\n".join(
            line for line in text.splitlines() if not line.startswith("locale southern-africa ")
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
