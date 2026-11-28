"""Per-map script settings: start money and Ammu-Nation weapon tiers."""

from __future__ import annotations

import struct

import pytest

from saearth.scm.minimal import (
    OP_ADD_SCORE,
    OP_CREATE_PLAYER,
    PLAYER_CHAR,
    build_minimal_scm,
)
from saearth.scm.settings import DEFAULT_START_MONEY, ScriptSettings, ScriptSettingsError

START = (0.0, 0.0, 5.0)


def test_defaults_and_recipe_values() -> None:
    d = ScriptSettings.from_recipe({})
    assert d.start_money == DEFAULT_START_MONEY == 500
    assert d.unlock_weapon_tiers
    s = ScriptSettings.from_recipe({"start_money": 0, "weapon_tiers": "stock", "seed": 3})
    assert s.start_money == 0 and not s.unlock_weapon_tiers


@pytest.mark.parametrize(
    "bad",
    [
        {"start_money": "500"},
        {"start_money": True},
        {"start_money": -1},
        {"start_money": 10**10},
        {"weapon_tiers": "some"},
    ],
)
def test_bad_values_are_rejected(bad: dict[str, object]) -> None:
    with pytest.raises(ScriptSettingsError):
        ScriptSettings.from_recipe(bad)


def test_start_money_is_added_after_the_player_exists() -> None:
    plain = build_minimal_scm(START)
    assert build_minimal_scm(START, start_money=0) == plain
    data = build_minimal_scm(START, start_money=500)
    add = struct.pack("<H", OP_ADD_SCORE) + b"\x02" + struct.pack("<H", PLAYER_CHAR)
    add += b"\x05" + struct.pack("<h", 500)
    assert data.count(add) == 1
    assert data.index(add) > data.index(struct.pack("<H", OP_CREATE_PLAYER) + b"\x04\x00")
    assert len(data) == len(plain) + len(add)
    with pytest.raises(ValueError):
        build_minimal_scm(START, start_money=-5)
