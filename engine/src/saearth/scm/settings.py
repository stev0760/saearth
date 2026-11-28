"""Per-map settings of the map's own script, read from the recipe's ``settings``.

A recipe's ``settings`` object is free-form; the keys below are the ones the script
writer understands. Missing keys take the defaults (settled by the owner on
2026-11-25: a new game starts with $500 and every Ammu-Nation weapon tier unlocked;
a sandbox economy and progression come later).

    "start_money": 500            cash given to the player when a new game starts
    "weapon_tiers": "all"         "all": every Ammu-Nation tier from the start;
                                  "stock": the stock first tier (story-free game)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

__all__ = [
    "DEFAULT_START_MONEY",
    "MAX_START_MONEY",
    "WEAPON_TIERS",
    "ScriptSettings",
    "ScriptSettingsError",
]

DEFAULT_START_MONEY = 500
MAX_START_MONEY = 999_999_999
"""The HUD shows nine digits."""
WEAPON_TIERS = ("all", "stock")


class ScriptSettingsError(ValueError):
    """A recipe setting for the script has a value the writer cannot use."""


@dataclass(frozen=True)
class ScriptSettings:
    start_money: int = DEFAULT_START_MONEY
    weapon_tiers: str = "all"

    @property
    def unlock_weapon_tiers(self) -> bool:
        return self.weapon_tiers == "all"

    @classmethod
    def from_recipe(cls, settings: Mapping[str, Any] | None) -> ScriptSettings:
        s = settings or {}
        money = s.get("start_money", DEFAULT_START_MONEY)
        if isinstance(money, bool) or not isinstance(money, int):
            raise ScriptSettingsError(f"start_money must be a whole number, got {money!r}")
        if not 0 <= money <= MAX_START_MONEY:
            raise ScriptSettingsError(f"start_money must be 0..{MAX_START_MONEY}, got {money}")
        tiers = s.get("weapon_tiers", "all")
        if tiers not in WEAPON_TIERS:
            raise ScriptSettingsError(f"weapon_tiers must be one of {WEAPON_TIERS}, got {tiers!r}")
        return cls(money, str(tiers))
