"""The Nordic and post-Soviet locales (task BL-8, docs/spikes/89): which countries take
them, their presets and road markings, and that no other country's locale changed."""

from __future__ import annotations

import string

from saearth.build.glue import farmglue
from saearth.build.options import BuildOptions
from saearth.catalog.looks import load_look_table
from saearth.generate.biome import load_biomes
from saearth.generate.building_preset import REST_KIND, default_presets_dir, load_building_preset
from saearth.generate.locales import default_locales_file, load_locales, parse_locales

BIOMES = load_biomes()
NORDIC = ("SE", "NO", "FI", "DK", "IS", "EE", "LV", "LT")
POST_SOVIET = ("RU", "UA", "BY", "GE", "AM", "AZ", "KZ", "KG", "TJ", "TM", "UZ", "MN")


def test_a_nordic_map_takes_the_nordic_preset() -> None:
    table = load_locales()
    for cc in NORDIC:
        loc = table.choose(cc, None)
        assert loc is not None and loc.name == "nordic", cc
        assert loc.markings == "white", cc
        for biome in ("boreal", "temperate"):
            name, why = farmglue.preset_for(BuildOptions(), BIOMES.named(biome), loc)
            assert name == "nordic-town" and why == "the nordic locale's preset", (cc, biome)
    # Kiruna: Sweden, Norrbotten.
    assert table.choose("SE", "SE-BD") == table.choose("SE", None)
    preset = load_building_preset("nordic-town")
    assert preset.looks() <= set(load_look_table())


def test_a_post_soviet_map_takes_the_post_soviet_preset() -> None:
    table = load_locales()
    for cc in POST_SOVIET:
        loc = table.choose(cc, None)
        assert loc is not None and loc.name == "post-soviet", cc
        assert loc.markings == "white", cc
        # The same preset in every biome, the arid one of Central Asia too.
        for biome in ("boreal", "temperate", "arid"):
            name, _ = farmglue.preset_for(BuildOptions(), BIOMES.named(biome), loc)
            assert name == "post-soviet-town", (cc, biome)
    preset = load_building_preset("post-soviet-town")
    assert preset.looks() <= set(load_look_table())


def test_post_soviet_typing_makes_no_garage() -> None:
    """Garages only where the map draws one: no land-use row and no outbuilding rule types
    an untyped footprint as a garage."""
    preset = load_building_preset("post-soviet-town")
    for kind, rows in preset.landuse.items():
        assert all(cls != "garage" for _, cls in rows), kind
    assert preset.outbuilding.garage_min_m2 > preset.outbuilding.max_area_m2
    # The rest rows (opt-in, building_class rule ``rest``) make no garage either, and no
    # other shipped preset has them, so their maps keep the engine's size rows.
    assert REST_KIND in preset.landuse
    folder = default_presets_dir()
    assert folder is not None
    for path in sorted(folder.glob("*.txt")):
        if path.stem in (
            "post-soviet-town",
            "east-africa-town",
            "us-mountain-town",
            "road-signs",
            "README",
        ):
            continue
        assert REST_KIND not in load_building_preset(path.stem).landuse, path.stem
    # Point blocks of 150 to 400 m2 are not wooden houses.
    assert preset.class_by_area("residential", 120.0) == "house"
    assert preset.class_by_area("residential", 300.0) == "residential"
    assert preset.class_by_area("residential", 900.0) == "apartments"


def test_new_northern_looks() -> None:
    table = load_look_table()
    wide, white = table["win_wide"], table["win_white"]
    assert (wide.texture, wide.txd, wide.glass) == (white.texture, white.txd, white.glass)
    assert wide.metres > white.metres
    for look in ("roof_metal_dark", "roof_metal_red"):
        assert table[look].texture == table["roof_metal_grey"].texture
        assert table[look].tint is not None
    assert table["wall_panel"].tint is None


def test_no_other_country_changed_its_locale() -> None:
    """Every two-letter code outside the two new lines keeps the locale (and so the preset
    and markings) the table gave it before them."""
    path = default_locales_file()
    assert path is not None
    text = path.read_text(encoding="utf-8")
    before = parse_locales(
        "\n".join(
            line
            for line in text.splitlines()
            if not line.startswith(("locale nordic ", "locale post-soviet "))
        )
    )
    after = load_locales()
    new = set(NORDIC) | set(POST_SOVIET)
    checked = 0
    for a in string.ascii_uppercase:
        for b in string.ascii_uppercase:
            cc = a + b
            if cc in new:
                continue
            old, now = before.choose(cc, None), after.choose(cc, None)
            assert (old and old.name, old and old.preset, old and old.markings) == (
                now and now.name,
                now and now.preset,
                now and now.markings,
            ), cc
            checked += 1
    assert checked == 26 * 26 - len(new)
    assert before.left_hand == after.left_hand
