"""Which building preset a build uses (docs/spikes/65): the recipe's or user's choice,
else the biome's, else the default; the desert preset is a valid table of names; the
storey cap of a low town."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from saearth.build.glue import farmglue
from saearth.build.manifest import make_manifest
from saearth.build.options import BuildOptions
from saearth.catalog.looks import load_look_table
from saearth.generate import buildings as gb
from saearth.generate.biome import load_biomes
from saearth.generate.building_preset import DEFAULT_PRESET, load_building_preset
from saearth.generate.building_style import storey_caps
from saearth.model.buildings import Building

BIOMES = load_biomes()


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
