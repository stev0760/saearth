"""The Southern Africa building preset (task BL-15, docs/spikes/97): a first version that
no locale names yet, so maps there keep the look they had."""

from __future__ import annotations

from saearth.catalog.looks import load_look_table
from saearth.generate.building_preset import load_building_preset
from saearth.generate.locales import load_locales

COUNTRIES = ("ZA", "ZW", "ZM", "MZ", "BW", "NA")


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


def test_no_locale_names_it_yet() -> None:
    """Seen on Graaff-Reinet it did not read as its place (spike 97), so the countries
    keep the default locale until the owner says otherwise."""
    table = load_locales()
    for cc in COUNTRIES:
        loc = table.choose(cc, None)
        assert loc is not None and loc.default, cc
        assert "southern-africa-town" not in (loc.preset, *loc.by_biome.values()), cc
