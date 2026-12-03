"""Locales: what a map's country decides (``data/locales/locales.txt``; tasks BL-1 to BL-4,
docs/research/biomes-and-locales.md).

- ``traffic left``: the countries where traffic drives on the left (the build check's
  notice, BL-4).
- ``locale``: a group of countries (or of regions, for a large country split by state)
  and the building preset its maps take, with a preset of its own per biome where the
  climate changes the buildings (a desert town). The building preset is chosen in this
  order: the recipe or the user, then the map's locale, then the default (BL-2); the
  biome's own ``preset`` is only a fallback for a table without locales. ``markings=``
  names the road-marking style (``roadlook.MARKINGS``; ``us`` when not given).

A map's locale: the map's own ``locale`` setting when it names one (task BL-3, set in
the app), else the line naming its region (ISO 3166-2), else the line naming its country
(ISO 3166-1 alpha-2), else the ``countries=default`` line. Names and codes only; the
module holds no country. Pure: same text, same result.
"""

from __future__ import annotations

import os
import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from saearth.generate.roadlook import MARKINGS

ENV_LOCALES_FILE = "SAEARTH_LOCALES_FILE"
_NAME = re.compile(r"^[a-z][a-z0-9_-]*$")
_COUNTRY = re.compile(r"^[A-Z]{2}$")
_REGION = re.compile(r"^[A-Z]{2}-[A-Z0-9]{1,3}$")
_KEYS = ("countries", "regions", "preset", "markings")
"""Keys of a locale line; any other key is ``<biome>=<preset>``."""
SETTING = "locale"
"""The recipe setting that names the map's locale (task BL-3); missing or empty: the
locale the map's country and region pick."""


class LocaleError(ValueError):
    pass


class Place(Protocol):
    """Where the map's center lies (``saearth.fetch.country.Country``)."""

    @property
    def country(self) -> str | None: ...

    @property
    def region(self) -> str | None: ...


@dataclass(frozen=True)
class Locale:
    name: str
    countries: frozenset[str] = frozenset()
    regions: frozenset[str] = frozenset()
    default: bool = False
    preset: str | None = None
    """The building preset of the locale's maps (``data/presets/<name>.txt``)."""
    by_biome: Mapping[str, str] = field(default_factory=dict)
    """Biome name -> the preset of the locale's maps in that biome."""
    markings: str | None = None
    """The road-marking style (a name in ``roadlook.MARKINGS``); None: the default."""

    def preset_for(self, biome: str) -> str | None:
        return self.by_biome.get(biome, self.preset)


@dataclass(frozen=True)
class LocaleTable:
    left_hand: frozenset[str] = frozenset()
    """ISO 3166-1 alpha-2 codes of the countries that drive on the left."""
    locales: tuple[Locale, ...] = ()

    def drives_left(self, country: str | None) -> bool:
        return country is not None and country.upper() in self.left_hand

    def choose(self, country: str | None, region: str | None) -> Locale | None:
        """The locale naming the region, else the country, else the default one (None
        when the table has none)."""
        if region:
            for loc in self.locales:
                if region.upper() in loc.regions:
                    return loc
        if country:
            for loc in self.locales:
                if country.upper() in loc.countries:
                    return loc
        return next((loc for loc in self.locales if loc.default), None)

    def names(self) -> tuple[str, ...]:
        """The locale names in file order."""
        return tuple(loc.name for loc in self.locales)

    def named(self, name: str) -> Locale:
        """The locale of that name; LocaleError in plain words when there is none."""
        for loc in self.locales:
            if loc.name == name:
                return loc
        known = ", ".join(self.names()) or "none"
        raise LocaleError(f"there is no locale {name!r} (the locales are: {known})")

    def automatic(self, place: Place | None) -> tuple[Locale | None, str]:
        """(locale, why): the locale the map's country and region pick (``choose``) and
        what picked it, in words. ``place`` None: the country is not downloaded."""
        if place is None:
            return self.choose(None, None), "the country is not downloaded"
        loc = self.choose(place.country, place.region)
        if loc is None:
            return None, "no locale table"
        if place.region and place.region.upper() in loc.regions:
            return loc, f"from the region {place.region}"
        if place.country and place.country.upper() in loc.countries:
            return loc, f"from the country {place.country}"
        if place.country is None:
            return loc, "no country holds the map's center"
        return loc, f"no locale names the country {place.country}"

    def for_map(self, setting: str, place: Place | None) -> tuple[Locale | None, str]:
        """(locale, what chose it) for a build: the map's setting when it names a locale
        (LocaleError when the table has none of that name), else ``automatic``. An empty
        setting takes exactly the path of a map without one."""
        if not setting:
            return self.automatic(place)
        chosen = self.named(setting)
        auto, _why = self.automatic(place)
        if auto is not None and auto.name != chosen.name:
            return chosen, f"the map setting; automatic would be {auto.name}"
        return chosen, "the map setting"


def map_setting(settings: Mapping[str, Any] | None) -> str:
    """The recipe's ``locale`` setting: a locale name, or "" (automatic) when it is
    missing or empty. LocaleError when it is not text."""
    value = (settings or {}).get(SETTING)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise LocaleError(f"the map's locale setting must be a locale name, got {value!r}")
    return value.strip()


def _codes(value: str, pattern: re.Pattern[str], at: str, what: str) -> frozenset[str]:
    codes = [c.strip().upper() for c in value.split(",") if c.strip()]
    if not codes or any(not pattern.match(c) for c in codes):
        raise LocaleError(f"{at}: {what} needs comma-separated codes, got {value!r}")
    return frozenset(codes)


def _locale(words: list[str], at: str) -> Locale:
    if len(words) < 2 or "=" in words[1] or not _NAME.match(words[1]):
        raise LocaleError(f"{at}: locale needs a name (lower case)")
    keys: dict[str, str] = {}
    for w in words[2:]:
        if "=" not in w:
            raise LocaleError(f"{at}: {w!r} is not key=value")
        k, v = w.split("=", 1)
        if k in keys:
            raise LocaleError(f"{at}: {k} given twice")
        keys[k] = v
    countries: frozenset[str] = frozenset()
    default = False
    if keys.get("countries") == "default":
        default = True
    elif "countries" in keys:
        countries = _codes(keys["countries"], _COUNTRY, at, "countries")
    regions = _codes(keys["regions"], _REGION, at, "regions") if "regions" in keys else frozenset()
    if not (default or countries or regions):
        raise LocaleError(f"{at}: locale needs countries=, regions= or countries=default")
    preset = keys.get("preset") or None
    markings = keys.get("markings") or None
    if markings is not None and markings not in MARKINGS:
        raise LocaleError(f"{at}: markings={markings} is not one of {', '.join(MARKINGS)}")
    by_biome = {k: v for k, v in keys.items() if k not in _KEYS}
    for k, v in by_biome.items():
        if not _NAME.match(k) or not _NAME.match(v):
            raise LocaleError(f"{at}: {k}={v} is not <biome>=<preset>")
    return Locale(words[1], countries, regions, default, preset, by_biome, markings)


def parse_locales(text: str, where: str = "locales.txt") -> LocaleTable:
    left: set[str] = set()
    locales: list[Locale] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        words = shlex.split(line)
        at = f"{where}:{n}"
        if words[:2] == ["traffic", "left"]:
            keys = dict(w.split("=", 1) for w in words[2:] if "=" in w)
            left.update(_codes(keys.get("countries", ""), _COUNTRY, at, "traffic left countries"))
        elif words[0] == "locale":
            locales.append(_locale(words, at))
        else:
            raise LocaleError(f"{at}: unknown line {words[0]!r}")
    names = [loc.name for loc in locales]
    if len(set(names)) != len(names):
        raise LocaleError(f"{where}: two locales with one name")
    if sum(loc.default for loc in locales) > 1:
        raise LocaleError(f"{where}: more than one locale with countries=default")
    seen: dict[str, str] = {}
    for loc in locales:
        for code in sorted(loc.countries | loc.regions):
            if code in seen:
                raise LocaleError(f"{where}: {code} is in locales {seen[code]} and {loc.name}")
            seen[code] = loc.name
    return LocaleTable(frozenset(left), tuple(locales))


def default_locales_file() -> Path | None:
    """``SAEARTH_LOCALES_FILE`` if set, else ``data/locales/locales.txt`` of the checkout."""
    env = os.environ.get(ENV_LOCALES_FILE)
    if env:
        return Path(env)
    path = Path(__file__).resolve().parents[4] / "data" / "locales" / "locales.txt"
    return path if path.is_file() else None


def load_locales(path: Path | None = None) -> LocaleTable:
    """The table; an empty one when there is no file."""
    path = path or default_locales_file()
    if path is None:
        return LocaleTable()
    return parse_locales(path.read_text(encoding="utf-8"), path.name)
