"""A map's biome and locale as the user sees and sets them (task BL-3,
docs/research/biomes-and-locales.md): the names to choose from, read from the data files
when asked (``data/biomes/biomes.txt``, ``data/locales/locales.txt``), so a line added
there shows up without a code change; the automatic choice and why (the biome from the
climate class at the map's center, the locale from its downloaded country and region);
the map's own settings (recipe ``"biome"`` and ``"locale"``; missing or empty means
automatic); and the building preset the next build would take from them.

The build makes the same choices (``farmglue.choose_biome``, ``LocaleTable.for_map``);
this module only reports them and checks a setting's name. Reads the cache only, never
records a read, never downloads (``build_map`` downloads a missing country first).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from saearth.generate import locales as glocales
from saearth.generate.biome import Biome, BiomeError, BiomeTable, load_biomes
from saearth.generate.locales import Locale, LocaleError, load_locales, map_setting
from saearth.library import Library, MapEntry, Recipe
from saearth.model import coords

BIOME_SETTING = "biome"
"""The recipe setting that names the map's biome (read by ``farmglue.choose_biome``)."""
LOCALE_SETTING = glocales.SETTING
"""The recipe setting that names the map's locale (``LocaleTable.for_map``)."""
NEXT_BUILD = "Takes effect at the next build."


def _biomes() -> BiomeTable | None:
    try:
        return load_biomes()
    except (BiomeError, OSError):
        return None


def biome_setting(settings: Mapping[str, Any] | None) -> str:
    """The recipe's ``biome`` setting as text, "" (automatic) when missing or empty."""
    value = (settings or {}).get(BIOME_SETTING)
    return "" if value is None else str(value).strip()


def check_biome(name: str) -> str:
    """A biome name for the recipe, checked against the table: the name, or "" for
    automatic. ValueError in plain words when the table has no such biome."""
    name = name.strip()
    if not name:
        return ""
    table = _biomes()
    if table is None:
        raise ValueError("The biome table cannot be read, so no biome can be chosen.")
    if name not in table.biomes:
        raise ValueError(f'There is no biome "{name}". The biomes are: {", ".join(table.biomes)}.')
    return name


def check_locale(name: str) -> str:
    """A locale name for the recipe, checked against the table: the name, or "" for
    automatic. ValueError in plain words when the table has no such locale."""
    name = name.strip()
    if not name:
        return ""
    names = load_locales().names()
    if name not in names:
        raise ValueError(f'There is no locale "{name}". The locales are: {", ".join(names)}.')
    return name


def setting_problems(settings: Mapping[str, Any] | None) -> dict[str, str]:
    """``{"biome": sentence, "locale": sentence}`` for a setting the build cannot use (a
    name the tables do not have, perhaps from another version); empty when both are
    usable or automatic."""
    out: dict[str, str] = {}
    settings = settings or {}
    raw = settings.get(BIOME_SETTING)
    if raw not in (None, ""):
        table = _biomes()
        if not isinstance(raw, str):
            out["biome"] = f"The map's biome setting must be a biome name, not {raw!r}."
        elif table is not None and raw not in table.biomes:
            out["biome"] = (
                f'The map\'s biome is set to "{raw}", which this version does not have '
                f"(the biomes are: {', '.join(table.biomes)})."
            )
    try:
        named = map_setting(settings)
    except LocaleError:
        out["locale"] = (
            f"The map's locale setting must be a locale name, not {settings[LOCALE_SETTING]!r}."
        )
    else:
        names = load_locales().names() if named else ()
        if named and named not in names:
            out["locale"] = (
                f'The map\'s locale is set to "{named}", which this version does not have '
                f"(the locales are: {', '.join(names) or 'none'})."
            )
    return out


def automatic_biome(
    recipe: Recipe, library: Library | None = None
) -> tuple[Biome, str, str | None]:
    """(biome, why, climate class): the biome the build picks when the map names none.
    The choice itself is the build's own (``farmglue.choose_biome`` on the recipe
    without its biome setting, with the library's cached land cover for a dry-summer
    class, docs/spikes/91); the climate class is read for the words."""
    from saearth.build.glue import farmglue
    from saearth.build.options import BuildOptions
    from saearth.model.weather import koppen_class

    settings = {k: v for k, v in (recipe.settings or {}).items() if k != BIOME_SETTING}
    biome, note = farmglue.choose_biome(  # type: ignore[no-untyped-call]
        recipe.model_copy(update={"settings": settings}),
        BuildOptions(),
        library=library.root if library is not None else None,
        frame=coords.LocalFrame(*recipe.center),
        extent=(-coords.CORE_HALF_M, coords.CORE_HALF_M),
    )
    try:
        climate = koppen_class(*recipe.center)
    except Exception:  # the climate grid is missing: the build takes the default biome
        climate = None
    why = f"from the climate ({climate})" if climate else "no climate class at the map's center"
    if climate and "% wooded" in note:  # a dry-summer class told wet or dry by its trees
        why += " and the land cover"
    return biome, why, climate


def map_place(library: Library, recipe: Recipe) -> Any:
    """The map's country and region from the cache (``fetch.country.Country``), or None
    when they are not downloaded. Records no read (as the build check)."""
    from saearth.build import cached

    lat, lon = recipe.center
    return cached.known_country(
        library.cache_dir,
        coords.LocalFrame(lat, lon),
        (-coords.CORE_HALF_M, coords.CORE_HALF_M),
        lat,
        lon,
    )


def _biome_choice(b: Biome) -> dict[str, Any]:
    return {"name": b.name, "climates": list(b.climates), "default": b.default, "tested": b.tested}


def _locale_choice(loc: Locale) -> dict[str, Any]:
    return {
        "name": loc.name,
        "countries": sorted(loc.countries),
        "regions": sorted(loc.regions),
        "default": loc.default,
        "preset": loc.preset or "",
    }


def describe(library: Library, entry: MapEntry) -> dict[str, Any]:
    """The map's biome and locale: the choices, the automatic values and why, the
    map's settings, what the next build uses, and the building preset that follows."""
    from saearth.build.glue import farmglue
    from saearth.build.runner import country_needed, options_for

    recipe = entry.recipe
    settings = recipe.settings or {}
    problems = setting_problems(settings)
    # The biome: the map's setting when usable, else the automatic one.
    table = _biomes()
    auto_biome, biome_why, climate = automatic_biome(recipe, library)
    biome_set = biome_setting(settings)
    biome = auto_biome
    if biome_set and "biome" not in problems and table is not None:
        biome = table.named(biome_set)
    # The locale: the same choice as the build's (``LocaleTable.for_map``).
    locales = load_locales()
    place = map_place(library, recipe)
    auto_locale, locale_why = locales.automatic(place)
    locale, chosen_by = auto_locale, locale_why
    locale_set = str(settings.get(LOCALE_SETTING) or "").strip()
    if "locale" not in problems:
        locale, chosen_by = locales.for_map(locale_set, place)
    # The building preset the next build takes from them.
    try:
        preset, preset_why = farmglue.preset_for(options_for(entry), biome, locale)
    except ValueError:  # another setting of the recipe is not usable; the check says so
        preset, preset_why = "", ""
    return {
        "map_id": entry.map_id,
        "biome": {
            "setting": biome_set,
            "automatic": {"name": auto_biome.name, "why": biome_why, "climate": climate},
            "next_build": biome.name,
            "tested": biome.tested,
            "choices": [_biome_choice(b) for b in (table.biomes.values() if table else ())],
            "problem": problems.get("biome", ""),
        },
        "locale": {
            "setting": locale_set,
            "automatic": {
                "name": auto_locale.name if auto_locale is not None else "",
                "why": locale_why,
                "downloaded": place is not None,
                # Not downloaded and needed: build_map downloads it before the build.
                "build_downloads": place is None and country_needed(settings),
                "country": getattr(place, "country", None),
                "region": getattr(place, "region", None),
            },
            "next_build": locale.name if locale is not None else "",
            "chosen_by": chosen_by,
            "choices": [_locale_choice(loc) for loc in locales.locales],
            "problem": problems.get("locale", ""),
        },
        "building_preset": {"name": preset, "why": preset_why},
        "note": NEXT_BUILD,
    }
