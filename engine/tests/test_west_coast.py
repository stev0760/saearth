"""The mediterranean biome and its land-cover split (task BL-11), and the US West Coast
locale with its two presets (BL-6; docs/spikes/91): which biome and building preset a
map takes, and that every map outside the dry-summer classes and outside California,
Oregon and Washington takes what it took before."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from saearth.build.glue import farmglue
from saearth.build.options import BuildOptions
from saearth.catalog.looks import load_look_table
from saearth.generate import landcover as lc
from saearth.generate.biome import (
    Biome,
    BiomeError,
    default_biomes_file,
    load_biomes,
    parse_biomes,
)
from saearth.generate.building_preset import load_building_preset
from saearth.generate.locales import default_locales_file, load_locales, parse_locales
from saearth.model.weather import koppen_class

BIOMES = load_biomes()
LOCALES = load_locales()
CS = ("Csa", "Csb", "Csc")
OTHER_CLASSES = (
    "Af", "Am", "Aw", "As", "BWh", "BWk", "BSh", "BSk", "Cfa", "Cfb", "Cfc", "Cwa", "Cwb",
    "Cwc", "Dfa", "Dfb", "Dfc", "Dfd", "Dwa", "Dwb", "Dwc", "Dwd", "Dsa", "Dsb", "Dsc",
    "Dsd", "ET", "EF",
)  # fmt: skip
"""Every Koeppen-Geiger class but the dry-summer ones."""
PLACES = (
    # (label, country, region): the test maps outside the West Coast and others.
    ("valley town, Pennsylvania", "US", "US-PA"),
    ("river town, Rhineland-Palatinate", "DE", "DE-RP"),
    ("harbour city, Cork", "IE", "IE-CO"),
    ("town, Wales", "GB", "GB-WLS"),
    ("mining town, Norrbotten", "SE", "SE-BD"),
    ("port city, Murmansk", "RU", "RU-MUR"),
    ("desert town, New Mexico", "US", "US-NM"),
    ("desert city, Nevada", "US", "US-NV"),
    ("desert city, Arizona", "US", "US-AZ"),
    ("mountain town, Colorado", "US", "US-CO"),
    ("US, no region", "US", None),
    ("no country", None, None),
)


def _without(path: Path | None, drop) -> str:  # type: ignore[no-untyped-def]
    assert path is not None
    lines = path.read_text(encoding="utf-8").splitlines()
    return "\n".join(ln for ln in lines if not drop(ln.split("#", 1)[0].split()))


# The tables as they were before this change: the shipped files without the
# mediterranean biome's lines and without the us-west locale line.
BIOMES_BEFORE = parse_biomes(
    _without(default_biomes_file(), lambda w: len(w) > 1 and w[1] == "mediterranean")
)
LOCALES_BEFORE = parse_locales(
    _without(default_locales_file(), lambda w: w[:2] == ["locale", "us-west"])
)


# --------------------------------------------------------------------------------------
# The biome table
# --------------------------------------------------------------------------------------


def test_dry_summer_classes_take_the_mediterranean_biome() -> None:
    med = BIOMES.named("mediterranean")
    for k in CS:
        assert BIOMES.for_climate(k) is med
    assert med.wooded_share == pytest.approx(0.58) and med.wooded_biome == "temperate"
    assert not med.tested and med.farmland
    assert med.woods_mix == "broadleaved"
    table = med.ground_look_table()
    assert table[lc_surface("FIELD")] == "desert_grass"
    # Lawns, parks, mapped scrub and rock keep the stock looks.
    stock = BIOMES.named("temperate").ground_look_table(fields=False)
    for name in ("URBAN_GRASS", "PARK_GRASS", "SCRUB", "ROCK", "WOOD"):
        assert table[lc_surface(name)] == stock[lc_surface(name)]
    assert len(med.slots()) <= 8
    assert set(med.looks()) <= set(load_look_table())


def lc_surface(name: str):  # type: ignore[no-untyped-def]
    from saearth.generate.surfaces import Surface

    return Surface[name]


def test_the_wooded_rule_splits_wet_and_dry_places() -> None:
    med = BIOMES.named("mediterranean")
    # The measured shares of spike 91 (open land of the 6 km core).
    assert BIOMES.for_cover(med, 0.846).name == "temperate"  # a wet coast
    for dry in (0.316, 0.295, 0.242, 0.039):
        assert BIOMES.for_cover(med, dry) is med
    assert BIOMES.for_cover(med, 0.58).name == "temperate"  # at the limit: wet
    assert BIOMES.for_cover(med, None).name == "temperate"  # no land cover: as before


def test_every_other_class_takes_the_biome_it_took_before() -> None:
    for k in (*OTHER_CLASSES, None):
        before = BIOMES_BEFORE.for_climate(k)
        now = BIOMES.for_climate(k)
        assert now.name == before.name, k
        assert now.wooded_share is None
        for share in (None, 0.0, 0.5, 1.0):
            assert BIOMES.for_cover(now, share) is now
    # Without the new biome the dry-summer classes took the default (temperate).
    for k in CS:
        assert BIOMES_BEFORE.for_climate(k).name == "temperate"


def test_wooded_rule_lines() -> None:
    base = "biome t climates=default preset=p\n"
    table = parse_biomes(base + "biome m climates=Csb preset=p wooded=0.5:t\n")
    assert table.named("m").wooded_share == 0.5 and table.named("m").wooded_biome == "t"
    for bad in (
        "biome m climates=Csb preset=p wooded=0.5\n",  # no biome
        "biome m climates=Csb preset=p wooded=1.5:t\n",  # not a share
        "biome m climates=Csb preset=p wooded=0:t\n",
        "biome m climates=Csb preset=p wooded=half:t\n",
        "biome m climates=Csb preset=p wooded=0.5:nowhere\n",  # unknown biome
        "biome m climates=Csb preset=p wooded=0.5:m\n",  # itself
        "biome m climates=Csb preset=p wooded=0.5:n\nbiome n climates=Csa wooded=0.5:t\n",
    ):
        with pytest.raises(BiomeError):
            parse_biomes(base + bad)


def test_open_share_counts_the_open_land() -> None:
    W, B, G, WA, ND = (int(c) for c in (lc.Cover.WOODED, lc.Cover.BUILT, lc.Cover.GRASSLAND,
                                        lc.Cover.WATER, lc.Cover.NODATA))  # fmt: skip
    classes = np.array([[W, W, G, B], [WA, WA, G, ND]], dtype=np.uint8)
    layer = lc.LandCoverLayer(classes, np.ones_like(classes, bool), (0.0, 0.0), 10.0, "test")
    share, cells = layer.open_share(lc.Cover.WOODED)
    assert cells == 4 and share == pytest.approx(0.5)  # mapped cells count too
    empty = lc.LandCoverLayer(
        np.full((2, 2), WA, np.uint8), np.zeros((2, 2), bool), (0.0, 0.0), 10.0, "test"
    )
    assert empty.open_share(lc.Cover.WOODED) == (None, 0)


# --------------------------------------------------------------------------------------
# The choice in the build
# --------------------------------------------------------------------------------------


class _Recipe:
    settings: dict[str, object] | None = None
    center = (35.283, -120.660)


class _Opts:
    biome = ""


def _choose(
    monkeypatch: pytest.MonkeyPatch,
    koppen: str | None,
    share: tuple[float | None, int],
    named: str = "",
) -> tuple[Biome, str, list[object]]:
    calls: list[object] = []

    def fake_share(library: object, frame: object, extent: object) -> tuple[float | None, int]:
        calls.append(library)
        return share

    monkeypatch.setattr("saearth.model.weather.koppen_class", lambda lat, lon: koppen)
    monkeypatch.setattr(farmglue, "wooded_share", fake_share)
    opts = _Opts()
    opts.biome = named
    biome, note = farmglue.choose_biome(_Recipe, opts, library="lib", frame="f", extent="e")  # type: ignore[no-untyped-call]
    return biome, note, calls


def test_choose_biome_reads_the_land_cover_only_for_a_split_class(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    for k in ("Dfa", "Cfb", "Dfc", "BSk", None):
        biome, note, calls = _choose(monkeypatch, k, (0.9, 100))
        assert not calls, k
        assert biome.name == BIOMES_BEFORE.for_climate(k).name
        why = f"climate class {k}" if k else "no climate class here"
        assert note.startswith(f"biome: {biome.name} ({why}); preset "), note


def test_choose_biome_splits_by_the_measured_share(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    biome, note, calls = _choose(monkeypatch, "Csb", (0.846, 110412))
    assert biome.name == "temperate" and calls == ["lib"]
    assert "open land 84.6% wooded" in note and "a wet place" in note
    biome, note, _ = _choose(monkeypatch, "Csb", (0.316, 234283))
    assert biome.name == "mediterranean"
    assert "open land 31.6% wooded" in note and "under" in note
    biome, note, _ = _choose(monkeypatch, "Csa", (None, 0))
    assert biome.name == "temperate" and "no land cover to tell" in note


def test_a_named_biome_skips_the_split(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    biome, note, calls = _choose(monkeypatch, "Csb", (0.9, 100), named="mediterranean")
    assert biome.name == "mediterranean" and not calls
    assert "named by the recipe" in note


def test_no_library_means_no_land_cover() -> None:
    assert farmglue.wooded_share(None, None, None) == (None, 0)


@pytest.mark.parametrize(
    ("label", "lat", "lon", "koppen"),
    [
        ("valley town, Pennsylvania", 41.134, -77.447, "Dfa"),
        ("river town, Rhineland-Palatinate", 50.148, 7.166, "Cfb"),
        ("harbour city, Cork", 51.899, -8.476, "Cfb"),
        ("mining town, Norrbotten", 67.850, 20.306, "Dfc"),
        ("estuary town, Oregon coast", 46.188, -123.831, "Csb"),
        ("mission town, California", 35.283, -120.660, "Csb"),
    ],
)
def test_test_places_have_their_classes(label: str, lat: float, lon: float, koppen: str) -> None:
    assert koppen_class(lat, lon) == koppen, label


# --------------------------------------------------------------------------------------
# The locale and the presets
# --------------------------------------------------------------------------------------


def _preset(locales, country, region, biome) -> str:  # type: ignore[no-untyped-def]
    loc = locales.choose(country, region)
    return farmglue.preset_for(BuildOptions(), BIOMES.named(biome), loc)[0]


def test_the_west_coast_states_take_the_west_coast_locale() -> None:
    for region in ("US-CA", "US-OR", "US-WA"):
        loc = LOCALES.choose("US", region)
        assert loc is not None and loc.name == "us-west" and loc.markings is None
        assert _preset(LOCALES, "US", region, "temperate") == "us-west-coast-town"
        assert _preset(LOCALES, "US", region, "boreal") == "us-west-coast-town"
        assert _preset(LOCALES, "US", region, "mediterranean") == "us-california-town"
        # Desert California and the dry east of Oregon and Washington keep the desert town.
        assert _preset(LOCALES, "US", region, "arid") == "sw-us-desert-town"


def test_every_other_place_takes_the_preset_it_took_before() -> None:
    for label, country, region in PLACES:
        for biome in ("temperate", "arid", "boreal"):
            now = _preset(LOCALES, country, region, biome)
            before = _preset(LOCALES_BEFORE, country, region, biome)
            assert now == before, (label, biome)
    # The north-eastern test town in particular.
    assert _preset(LOCALES, "US", "US-PA", "temperate") == "ne-us-small-town"
    assert _preset(LOCALES, "US", "US-NM", "arid") == "sw-us-desert-town"


def test_the_west_coast_presets_use_known_looks() -> None:
    table = load_look_table()
    for name in ("us-west-coast-town", "us-california-town"):
        preset = load_building_preset(name)
        assert preset.region == name
        assert preset.looks() <= set(table), name
    # The Californian ranch house is one storey; the Pacific Northwest keeps the rule's.
    from saearth.generate.building_style import storey_caps

    assert storey_caps(load_building_preset("us-california-town")) == {"house": 1}
    assert storey_caps(load_building_preset("us-west-coast-town")) == {}
    # Lit panes need glass rectangles on every new wall sheet.
    for look in ("sheet_vic", "sheet_vic_trim", "sheet_vic_tall", "sheet_presidio",
                 "sheet_presidio_pair"):  # fmt: skip
        assert table[look].glass is not None, look


def test_the_west_coast_woods() -> None:
    from saearth.generate.building_preset import default_presets_dir
    from saearth.generate.forest_style import parse_forest_style

    folder = default_presets_dir()
    assert folder is not None
    pnw = parse_forest_style((folder / "us-west-coast-town.txt").read_text(encoding="utf-8"))
    cal = parse_forest_style((folder / "us-california-town.txt").read_text(encoding="utf-8"))
    # The Pacific Northwest's woods are conifer-led; California's are oak woodland, and
    # the mediterranean biome's mix exists in both presets.
    assert pnw.default == "mixed" and cal.default == "broadleaved"
    med = BIOMES.named("mediterranean")
    assert med.woods_mix in pnw.mixes and med.woods_mix in cal.mixes
    for name in ("oak", "hazel"):  # the biome's field-edge and orchard trees
        assert name in cal.kinds and name in pnw.kinds


def test_the_app_shows_the_biome_the_build_takes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The app's automatic biome (BL-3) reads the same land cover as the build."""
    from saearth.build import mapstyle
    from saearth.library import Library, Recipe

    library = Library(tmp_path)
    recipe = Recipe.from_dict({"name": "Mission town", "center": [35.283, -120.660]})
    seen: list[object] = []

    def share(value: float | None):  # type: ignore[no-untyped-def]
        def fake(library: object, frame: object, extent: object) -> tuple[float | None, int]:
            seen.append(library)
            return value, 100

        return fake

    monkeypatch.setattr(farmglue, "wooded_share", share(0.316))
    biome, why, climate = mapstyle.automatic_biome(recipe, library)
    assert (biome.name, climate) == ("mediterranean", "Csb")
    assert why == "from the climate (Csb) and the land cover" and seen == [tmp_path]
    monkeypatch.setattr(farmglue, "wooded_share", share(0.846))
    assert mapstyle.automatic_biome(recipe, library)[0].name == "temperate"
    monkeypatch.setattr(farmglue, "wooded_share", share(None))
    biome, why, _ = mapstyle.automatic_biome(recipe, library)
    assert biome.name == "temperate" and why == "from the climate (Csb)"
