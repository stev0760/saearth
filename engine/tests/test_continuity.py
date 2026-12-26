"""Synthetic PC slot, no game assets or real saves."""

from __future__ import annotations

import json
import struct
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from saearth.api import EngineContext, EngineError
from saearth.api import continuity as api
from saearth.build import continuity as c
from saearth.build import rebuildplan
from saearth.library import Library, Recipe
from saearth.scm import houses as h
from saearth.scm import missions as m
from saearth.scm import storymissions as sm
from saearth.scm import walk
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.stock import _segments, parse_missions


def slot() -> bytes:
    data = bytearray(c.SIZE)
    blocks = [0, 317, *range(45000, 53000, 1000), 53000, 53168, 53500, 54000, 54500, 55000, 55049]
    for b in blocks:
        data[b : b + 5] = b"BLOCK"
    struct.pack_into("<i", data, 322, 43808)
    for g, n in [
        (m.G_MAGIC, m.LAYOUT_MAGIC),
        (m.G_VERSION, m.LAYOUT_VERSION),
        (m.passed_global(64), 1),
        (h.G_SAVE_GATE, h.SAVE_GATE_VALUE),
        (h.house_globals(0)[2], 1),
    ]:
        struct.pack_into("<i", data, 326 + g, n)
    struct.pack_into("<3H", data, 53009, 1, 1, 0)
    struct.pack_into("<8s8s6hH", data, 53015, b"SZ00001", b"", 1, 2, 3, 4, 5, 6, 0)
    struct.pack_into("<3B", data, 53047, 0, 31, 0)
    struct.pack_into("<2i", data, 55005, 40, 3750)
    struct.pack_into("<i", data, c.SIZE - 4, sum(data[:-4]))
    return bytes(data)


def campaign() -> m.MissionScript:
    compiled = sm.compile_mission(
        {
            "id": "mission:test",
            "number": 64,
            "title": "One Block",
            "start": {"at": [8, 9]},
            "objectives": [{"type": "deliver", "at": [100, 100], "text": "Go."}],
            "reward": {"money": 400, "respect": 12},
        }
    )
    assert compiled.entry, compiled.problems
    return m.MissionScript((compiled.entry,), opening=(("SAETEST", "A town"),))


def index() -> dict[str, Any]:
    doc = c.layout(campaign(), None, None)
    doc["houses"] = ["a"]
    doc["zones"] = {"old": ["SZ00001", 1, 2, 3, 4, 5, 6]}
    return doc


def test_read_and_remap(tmp_path: Path) -> None:
    source = index()
    saved = c.read_slot(slot(), source)
    assert saved == {
        "missions": ["mission:test"],
        "houses": ["a"],
        "cash": 3750,
        "zones": {"old": [0, 31, 0]},
    }
    script = campaign()
    script = replace(script, entries=(replace(script.entries[0], number=72),))
    house = h.ScriptHouse("b", (0, 0, 0), 1, (1, 2, 3), 500)
    houses = h.HouseScript((house, replace(house, id="a")))
    target = c.layout(script, houses, None)
    target["zones"] = {"old": ["SZ00009", 1, 2, 3, 4, 5, 6]}
    preview = c.match(saved, source, target)
    path = tmp_path / c.SEED
    path.write_text(json.dumps(preview["seed"]))
    ms, hs, gangs, money = c.apply(path, target, script, houses, [("SZ00009", 0, 50)], 0)
    assert hs and [p.owned for p in hs.houses] == [False, True]
    assert gangs == [("SZ00009", 1, 31)] and money == 3750
    assert ms and not ms.opening and ms.restored_respect == 12
    data = build_minimal_scm((0, 0, 1), missions=ms, houses=hs, gang_zones=gangs, start_money=money)
    code = walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)
    assert any(
        i.opcode == 0x0004
        and i.operands[0].value == m.passed_global(72)
        and i.operands[1].value == 1
        for i in code
    )
    assert sum(i.opcode == sm.OP_PLAYER_MADE_PROGRESS for i in code) == 1
    assert sum(i.opcode == m.OP_AWARD_PLAYER_MISSION_RESPECT for i in code) == 1
    with pytest.raises(ValueError, match="no longer"):
        c.apply(path, source, script, houses, gangs, 0)


def test_unmatched_and_legacy() -> None:
    saved = c.read_slot(slot(), None)
    assert saved["cash"] == 3750 and saved["missions"] == [] and saved["houses"] == []
    with pytest.raises(ValueError, match="checksum"):
        c.read_slot(slot()[:-1], None)
    source = index()
    target = index()
    target["missions"]["mission:test"]["after"] = ["missing"]
    target["zones"]["old"][2] += 1
    target["houses"] = []
    preview = c.match(c.read_slot(slot(), source), source, target)
    assert preview["unmatched_missions"] == ["mission:test"]
    assert preview["unmatched_houses"] == ["a"]
    assert preview["unmatched_zones"] == 1 and preview["seed"]["respect"] == 0


def test_preview_required(
    ctx: EngineContext, library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = library.create_map(Recipe.from_dict({"name": "Test", "center": [41, -77]}))
    mid = entry.map_id
    build = "1234567890abcdef"
    monkeypatch.setattr(api, "_copy", lambda ctx: tmp_path)
    monkeypatch.setattr(rebuildplan, "save_id", lambda folder: build)
    path = tmp_path / "saearth-saves" / mid / build / "GTASAsf1.b"
    path.parent.mkdir(parents=True)
    path.write_bytes(slot())
    folder = entry.path / "save-index"
    folder.mkdir()
    (folder / f"{build}.json").write_text(json.dumps(index()))
    key = api.preview_progress(ctx, mid)["slots"][0]
    review = api.preview_progress(ctx, mid, key)["review"]
    with pytest.raises(EngineError):
        api.set_progress_transfer(ctx, mid, key, "stale")
    with pytest.raises(EngineError):
        api.preview_progress(ctx, mid, "../other")
    assert api.set_progress_transfer(ctx, mid, key, review)["active"]
    assert api.preview_progress(ctx, mid)["active"]
    assert not api.set_progress_transfer(ctx, mid, "", "")["active"]
    assert path.read_bytes() == slot()
