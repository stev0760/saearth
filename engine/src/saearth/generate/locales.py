"""Locales: what a map's country decides (``data/locales/locales.txt``; tasks BL-1 to BL-4,
docs/research/biomes-and-locales.md). For now one rule: the countries where traffic drives
on the left. The locale lines (building preset, signs, speed units) come with BL-2.

Names and codes only; the module holds no country. Pure: same text, same result.
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path

ENV_LOCALES_FILE = "SAEARTH_LOCALES_FILE"


class LocaleError(ValueError):
    pass


@dataclass(frozen=True)
class LocaleTable:
    left_hand: frozenset[str] = frozenset()
    """ISO 3166-1 alpha-2 codes of the countries that drive on the left."""

    def drives_left(self, country: str | None) -> bool:
        return country is not None and country.upper() in self.left_hand


def parse_locales(text: str, where: str = "locales.txt") -> LocaleTable:
    left: set[str] = set()
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        words = shlex.split(line)
        at = f"{where}:{n}"
        if words[:2] == ["traffic", "left"]:
            keys = dict(w.split("=", 1) for w in words[2:] if "=" in w)
            codes = [c.strip().upper() for c in keys.get("countries", "").split(",") if c.strip()]
            if not codes or any(len(c) != 2 or not c.isalpha() for c in codes):
                raise LocaleError(f"{at}: traffic left needs countries=<two-letter codes>")
            left.update(codes)
        else:
            raise LocaleError(f"{at}: unknown line {words[0]!r}")
    return LocaleTable(frozenset(left))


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
