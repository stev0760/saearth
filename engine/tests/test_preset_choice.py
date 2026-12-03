"""Which building preset a build uses (docs/spikes/65): the recipe's or user's choice,
else the biome's, else the default; the desert preset is a valid table of names; the
storey cap of a low town."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from saearth.build.glue import farmglue
from saearth.build.manifest import make_manifest
from saearth.build.options import BuildOptions
from saearth.catalog.looks import load_look_table
from saearth.generate import buildings as gb
from saearth.generate.biome import load_biomes
from saearth.generate.building_preset import DEFAULT_PRESET, load_building_preset
from saearth.generate.building_style import storey_caps
from saearth.generate.locales import LocaleError, load_locales, parse_locales
from saearth.model.buildings import Building

BIOMES = load_biomes()
NL = chr(10)


def test_option_is_unset_by_default() -> None:
    assert BuildOptions().building_preset == ""
    assert BuildOptions.from_recipe(20.0, {}).building_preset == ""
    chosen = BuildOptions.from_recipe(20.0, {"building_preset": "ne-us-small-town"})
    assert chosen.building_preset == "ne-us-small-town"


def test_choice_then_biome_then_default() -> None:
    arid, temperate = BIOMES.named("arid"), BIOMES.named("temperate")
    assert farmglue.preset_for(BuildOptions(), arid)[0] == "sw-us-desert-town"
    assert farmglue.preset_for(BuildOptions(), temperate)[0] == DEFAULT_PRESET
    picked = BuildOptions(building_preset="ne-us-small-town")
    name, why = farmglue.preset_for(picked, arid)
    assert name == "ne-us-small-town" and "chosen" in why
    missing = replace(arid, preset="no-such-preset")
    name, why = farmglue.preset_for(BuildOptions(), missing)
    assert name == DEFAULT_PRESET and "missing" in why


def test_the_locale_picks_the_preset_before_the_biome() -> None:
    """BL-2: the recipe, then the locale (per biome), then the default; every map keeps the
    preset it had while the table holds only the two US presets."""
    table = load_locales()
    arid, temperate, boreal = (BIOMES.named(n) for n in ("arid", "temperate", "boreal"))
    us, default = table.choose("US", "US-PA"), table.choose("XX", "XX-YY")
    assert us is not None and us.name == "us"
    assert default is not None and default.default and table.choose(None, None) == default
    for loc in (us, default):
        assert farmglue.preset_for(BuildOptions(), arid, loc)[0] == "sw-us-desert-town"
        assert farmglue.preset_for(BuildOptions(), temperate, loc)[0] == DEFAULT_PRESET
        assert farmglue.preset_for(BuildOptions(), boreal, loc)[0] == DEFAULT_PRESET
    name, why = farmglue.preset_for(BuildOptions(), arid, us)
    assert why == "the us locale's preset for the arid biome"
    assert farmglue.preset_for(BuildOptions(), temperate, us)[1] == "the us locale's preset"
    picked = BuildOptions(building_preset="ne-us-small-town")
    assert farmglue.preset_for(picked, arid, us)[0] == "ne-us-small-town"
    # A locale whose preset file is missing falls back, and says so.
    lost = parse_locales("locale x countries=XX preset=no-such-preset").choose("XX", None)
    name, why = farmglue.preset_for(BuildOptions(), arid, lost)
    assert name == "sw-us-desert-town" and "no-such-preset is missing" in why


def test_a_central_european_map_takes_the_european_preset() -> None:
    loc = load_locales().choose("DE", "DE-RP")
    assert loc is not None and loc.name == "central-europe"
    name, why = farmglue.preset_for(BuildOptions(), BIOMES.named("temperate"), loc)
    assert name == "eu-central-town" and why == "the central-europe locale's preset"
    preset = load_building_preset("eu-central-town")
    assert preset.looks() <= set(load_look_table())


def test_an_irish_map_takes_the_british_isles_preset() -> None:
    for cc, region in (("IE", "IE-CO"), ("GB", "GB-WLS")):
        loc = load_locales().choose(cc, region)
        assert loc is not None and loc.name == "british-isles"
        name, _ = farmglue.preset_for(BuildOptions(), BIOMES.named("temperate"), loc)
        assert name == "british-isles-town"
    preset = load_building_preset("british-isles-town")
    assert preset.looks() <= set(load_look_table())


def test_locales_name_the_road_markings() -> None:
    table = load_locales()
    us, default = table.choose("US", "US-PA"), table.choose("XX", None)
    assert us is not None and us.markings is None
    assert default is not None and default.markings is None
    for cc in ("DE", "IE", "GB"):
        loc = table.choose(cc, None)
        assert loc is not None and loc.markings == "white", cc
    loc = parse_locales("locale a countries=XX preset=p markings=white").choose("XX", None)
    assert loc is not None and loc.markings == "white" and loc.by_biome == {}
    with pytest.raises(LocaleError):
        parse_locales("locale a countries=XX preset=p markings=purple")


def test_locale_lines() -> None:
    table = parse_locales(
        "locale west countries=US regions=US-OR,US-WA preset=a desert=b\n"
        "locale east countries=CA preset=c\n"
        "locale rest countries=default preset=d\n"
    )
    west = table.choose("US", "US-OR")
    assert west is not None and west.name == "west" and west.preset_for("desert") == "b"
    east = table.choose("CA", "CA-NS")
    assert east is not None and east.preset_for("desert") == "c"
    rest = table.choose("FR", None)
    assert rest is not None and rest.name == "rest"
    assert parse_locales("locale a countries=US preset=a").choose("FR", None) is None
    for bad in (
        "locale countries=US preset=a",  # no name
        "locale a preset=a",  # no countries
        "locale a countries=USA preset=a",
        "locale a countries=US preset=a" + NL + "locale b countries=US preset=b",  # US twice
        "locale a countries=default preset=a" + NL + "locale b countries=default preset=b",
        "locale a countries=US Preset=a",
    ):
        with pytest.raises(LocaleError):
            parse_locales(bad)


def test_shipped_locales_name_real_presets_and_biomes() -> None:
    from saearth.generate.building_preset import default_presets_dir

    folder = default_presets_dir()
    assert folder is not None
    biomes = set(BIOMES.biomes)
    for loc in load_locales().locales:
        for name in [loc.preset, *loc.by_biome.values()]:
            assert name is not None and (folder / f"{name}.txt").is_file(), name
        assert set(loc.by_biome) <= biomes


def test_manifest_records_the_preset() -> None:
    kw = dict(
        map_id="m",
        recipe_sha256="r",
        edits_sha256="e",
        layers={},
        options={},
        data={},
        game={},
        files={},
    )
    assert "building_preset" not in make_manifest(**kw)  # type: ignore[arg-type]
    m = make_manifest(**kw, building_preset={"name": "x", "chosen_by": "y"})  # type: ignore[arg-type]
    assert m["building_preset"] == {"chosen_by": "y", "name": "x"}


def test_desert_preset_uses_only_known_looks() -> None:
    preset = load_building_preset("sw-us-desert-town")
    table = load_look_table()
    assert preset.looks() <= set(table)
    # Lit panes need glass rectangles on every new window and wall sheet.
    for look in ("win_adobe", "win_adobe_grid", "sheet_stucco"):
        assert table[look].glass is not None
    assert storey_caps(preset)["house"] == 1
    assert storey_caps(load_building_preset(DEFAULT_PRESET)) == {}


def _house(area_side: float) -> Building:
    ring = np.array([(0, 0), (area_side, 0), (area_side, area_side), (0, area_side)], float)
    return Building("h", "building", ring, (), "house", "house", area_side**2, (5.0, 5.0))


def test_storey_cap_only_on_rule_heights() -> None:
    big = _house(12.0)  # 144 m2: two storeys by the house rule
    free = gb.decide_heights([big]).buildings[0]
    low = gb.decide_heights([big], max_storeys={"house": 1}).buildings[0]
    assert free.levels == 2 and low.levels == 1
    assert low.height_m is not None and free.height_m is not None
    assert low.height_m < free.height_m
    mapped = replace(big, tag_levels=2.0)
    assert gb.decide_heights([mapped], max_storeys={"house": 1}).buildings[0].levels == 2


def test_storey_cap_holds_for_estimates() -> None:
    tall = replace(_house(12.0), estimated_height_m=9.0)
    free = gb.decide_heights([tall], estimates="raise").buildings[0]
    low = gb.decide_heights([tall], estimates="raise", max_storeys={"house": 1}).buildings[0]
    assert low.height_m is not None and free.height_m is not None
    assert free.height_m > low.height_m and low.levels == 1
