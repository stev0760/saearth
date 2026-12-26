"""Synthetic PC slot, no game assets or real saves."""

from __future__ import annotations

import json
import re
import struct
from collections.abc import Sequence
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


# ---- end to end: two compiled layouts of one story, a faithful synthetic slot ----------

# Block lengths of a PC 1.0 save made by one of our builds (BLOCK marker included);
# the scripts (1), zones (10) and player info (15) blocks are written by ``_slot``.
_SIZES = [317, 0, 561, 6044, 16, 9, 19928, 5, 184, 7005, 0, 165, 15895, 5, 5, 0]
_SIZES += [1945, 6729, 26321, 645, 48, 264, 557, 97, 417, 1219, 3841, 9058]
Z = (-500, 2000)


def _slot(
    cash: int, flags: dict[int, int], zones: Sequence[tuple[str, tuple[int, ...], bytes]]
) -> bytes:
    """A save as the game writes it for one of our builds: script globals at their
    offsets, the zone boxes with their gang strengths, the player's cash."""
    out = bytearray()
    for k, size in enumerate(_SIZES):
        block = bytearray(b"BLOCK")
        if k == 1:
            space = bytearray(43808)
            for g, value in flags.items():
                struct.pack_into("<i", space, g, value)
            block += struct.pack("<i", len(space)) + space + bytes(3096)
        elif k == 10:
            boxes = [("SAN_AND", (-3000, -3000, -2000, 3000, 3000, 2000), bytes(17)), *zones]
            block += struct.pack("<i3H", 1, len(boxes), len(boxes), 1)
            for i, (label, coords, _) in enumerate(boxes):
                block += struct.pack("<8s8s6hHBB", label.encode(), b"SN00001", *coords, i, 0, 1)
            for _, _, info in boxes:
                block += info.ljust(17, b"\0")
            block += struct.pack(
                "<8s8s6hHBB", b"THEMAP", b"", -3000, -3000, -2000, 3000, 3000, 2000, 0, 3, 0
            )
            block += bytes(104)
        elif k == 15:
            block += struct.pack("<ii", 40, cash) + bytes(36)
        else:
            block += bytes(size - 5)
        out += block
    out += bytes(c.SIZE - 4 - len(out))
    out += struct.pack("<i", sum(out))
    assert len(out) == c.SIZE
    return bytes(out)


def _zone(zid: str, label: str, x1: int, y1: int, x2: int, y2: int) -> Any:
    from saearth.generate.zones import Zone

    return Zone(zid, label, zid.split("/")[0], "SN00001", "Place", "core", 5, x1, y1, x2, y2)


def _story(docs: list[dict[str, Any]], zones: list[Any]) -> m.MissionScript:
    """The build's own compile path (override log replayed, waits passed on)."""
    from saearth.build.glue.sidejobs import StoryContext, story_entries
    from saearth.generate.zones import ZonePlan

    plan = ZonePlan("Town", tuple(zones), (), 50.0)
    story = StoryContext(base={d["id"]: d for d in docs}, zone_plan=plan)
    entries, notes, opening = story_entries([], lambda x, y: 0.0, story=story)
    assert len(entries) == len(docs), notes
    script = m.MissionScript(tuple(entries), opening=opening)
    script.validate()
    return script


def _doc(mid: str, number: int, after: Sequence[str] = (), respect: int = 0, money: int = 100,
         takeover: tuple[int, int] | None = None) -> dict[str, Any]:  # fmt: skip
    objective: dict[str, Any] = {"type": "deliver", "at": [300, 300], "text": "Go."}
    if takeover:
        objective = {"type": "take_over_zone", "at": list(takeover), "gang": "ballas",
                     "text": "Take the block."}  # fmt: skip
    doc = {
        "id": mid,
        "number": number,
        "title": f"Job {mid[-1].upper()}",
        "start": {"at": [8 + number, 9]},
        "objectives": [objective],
        "reward": {"money": money, "respect": respect},
    }
    if after:
        doc["unlocks_after"] = list(after)
    return doc


def _two_layouts() -> tuple[dict[str, Any], dict[str, Any], Any]:
    """Source and destination of one story after hand edits: a mission added in front
    (every number shifts), one removed, two swapped, one edited, one given a new wait;
    a house added, one removed, the rest reordered; a box relabeled, one resized, one
    gone."""
    src_zones = [
        _zone("d1/core/0_0", "SZ00001", 0, 0, 100, 100),
        _zone("d2/core/100_0", "SZ00002", 100, 0, 200, 100),
        _zone("d3/core/200_0", "SZ00003", 200, 0, 300, 100),
    ]
    dst_zones = [
        _zone("d4/core/0_200", "SZ00001", 0, 200, 100, 300),
        _zone("d2/core/100_0", "SZ00002", 100, 0, 250, 100),
        _zone("d1/core/0_0", "SZ00003", 0, 0, 100, 100),
    ]
    src = _story(
        [
            _doc("mission:a", 64),
            _doc("mission:b", 65, ["mission:a"], respect=12),
            _doc("mission:c", 66, ["mission:b"], respect=5, takeover=(50, 50)),
            _doc("mission:d", 67, ["mission:a"], respect=7),
            _doc("mission:e", 68, respect=3),
            _doc("mission:f", 69),
        ],
        src_zones,
    )
    dst = _story(
        [
            _doc("mission:new", 64),
            _doc("mission:a", 65, money=900),
            _doc("mission:b", 66, ["mission:a"], respect=1),
            _doc("mission:f", 67),
            _doc("mission:c", 68, ["mission:b"], respect=5, takeover=(50, 50)),
            _doc("mission:e", 69, ["mission:new"], respect=3),
        ],
        dst_zones,
    )
    house = h.ScriptHouse("h0", (0, 0, 0), 1, (1, 2, 3), 500)
    src_houses = h.HouseScript(tuple(replace(house, id=k) for k in ("h1", "h2", "h3", "h4")))
    dst_houses = h.HouseScript(tuple(replace(house, id=k) for k in ("h4", "h0", "h2")))
    source = json.loads(json.dumps(c.layout(src, src_houses, _plan(src_zones))))
    target = c.layout(dst, dst_houses, _plan(dst_zones))
    # The index a build writes reads back to the same signature the next build checks.
    assert c.signature(json.loads(json.dumps(target))) == c.signature(target)
    return source, target, (dst, dst_houses)


def _plan(zones: list[Any]) -> Any:
    from saearth.generate.zones import ZonePlan

    return ZonePlan("Town", tuple(zones), (), 50.0)


def _source_slot(cash: int = 4321, passed: tuple[int, ...] = (64, 65, 66, 67, 68)) -> bytes:
    flags = {m.G_MAGIC: m.LAYOUT_MAGIC, m.G_VERSION: m.LAYOUT_VERSION}
    flags[h.G_SAVE_GATE] = h.SAVE_GATE_VALUE
    flags.update({m.passed_global(n): 1 for n in passed})
    # Owned: h2 (index 1), h3 (index 2, gone from the destination), h4 (index 3).
    flags.update({h.house_globals(i)[2]: 1 for i in (1, 2, 3)})
    zones = [
        ("SZ00001", (0, 0, Z[0], 100, 100, Z[1]), bytes([0, 30, 0])),
        ("SZ00002", (100, 0, Z[0], 200, 100, Z[1]), bytes([25, 0, 0])),
        ("SZ00003", (200, 0, Z[0], 300, 100, Z[1]), bytes([0, 0, 25])),
    ]
    return _slot(cash, flags, zones)


DEFAULT_GANGS = [("SZ00003", 0, 25), ("SZ00002", 0, 25), ("SZ00001", 2, 25)]


def _main(script: Any, houses: Any, gangs: Any, money: Any) -> tuple[bytes, list[Any]]:
    data = build_minimal_scm(
        (0, 0, 1), missions=script, houses=houses, gang_zones=gangs, start_money=money
    )
    code = walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)
    # The new-game start-up only: up to the first thread it starts.
    return data, code[: next(k for k, i in enumerate(code) if i.opcode == 0x004F)]


def _sets(code: list[Any]) -> dict[int, int]:
    return {
        i.operands[0].value: i.operands[1].value
        for i in code
        if i.opcode == 0x0004 and isinstance(i.operands[1].value, int)
    }


def test_transfer_after_numbers_shift(tmp_path: Path) -> None:
    source, target, (dst, dst_houses) = _two_layouts()
    assert [source["missions"][k]["number"] for k in sorted(source["missions"])] == list(
        range(64, 70)
    )
    saved = c.read_slot(_source_slot(), source)
    assert saved["missions"] == [f"mission:{k}" for k in "abcde"]
    assert saved["houses"] == ["h2", "h3", "h4"] and saved["cash"] == 4321
    assert saved["zones"] == {
        "d1/core/0_0": [0, 30, 0],
        "d2/core/100_0": [25, 0, 0],
        "d3/core/200_0": [0, 0, 25],
    }
    preview = c.match(saved, source, target)
    seed = preview["seed"]
    # a keeps its completion though edited; b and c have every destination wait; d is
    # gone; e now waits for a mission the player never passed.
    assert seed["missions"] == ["mission:a", "mission:b", "mission:c"]
    assert preview["unmatched_missions"] == ["mission:d", "mission:e"]
    # Respect as the source awarded it (b gave 12 there, 1 here; d and e not moved).
    assert seed["respect"] == 12 + 5
    assert seed["houses"] == ["h2", "h4"] and preview["unmatched_houses"] == ["h3"]
    assert seed["zones"] == {"d1/core/0_0": [0, 30, 0]} and preview["unmatched_zones"] == 2
    path = tmp_path / c.SEED
    path.write_text(json.dumps(seed))
    script, houses, gangs, money = c.apply(path, target, dst, dst_houses, DEFAULT_GANGS, 0)
    assert script is not None and script.opening == () and money == 4321
    _, code = _main(script, houses, gangs, money)
    sets = _sets(code)
    number = {e.id: e.number for e in dst.entries}
    for mid in number:
        passed = sets.get(m.passed_global(number[mid]))
        assert passed == (1 if mid in ("mission:a", "mission:b", "mission:c") else None), mid
    assert sum(i.opcode == sm.OP_PLAYER_MADE_PROGRESS for i in code) == 3
    respect = [i for i in code if i.opcode == m.OP_AWARD_PLAYER_MISSION_RESPECT]
    assert [i.operands[0].value for i in respect] == [17]
    wars = [i for i in code if i.opcode == sm.OP_SET_GANG_WARS_ACTIVE]
    assert [i.operands[0].value for i in wars] == [1]
    # Houses by ID: h4 is index 0 and h2 index 2 in the destination; h0 stays for sale.
    assert [sets[h.house_globals(i)[2]] for i in range(3)] == [1, 0, 1]
    strengths = {
        (i.operands[0].value, i.operands[1].value): i.operands[2].value
        for i in code
        if i.opcode == 0x076C
    }
    # SZ00003 is the source's SZ00001 relabeled: Grove's 30 replaces the default Ballas;
    # the resized box and the new one keep the destination's own territory.
    assert strengths == {("SZ00001", 2): 25, ("SZ00002", 0): 25, ("SZ00003", 1): 30}
    adds = [i.operands[1].value for i in code if i.opcode == 0x0109]
    assert adds == [4321]


def test_transfer_without_takeover_or_index(tmp_path: Path) -> None:
    source, target, (dst, dst_houses) = _two_layouts()
    path = tmp_path / c.SEED
    # Only the first mission passed: no wars, no respect, opening suppressed.
    seed = c.match(c.read_slot(_source_slot(passed=(64,)), source), source, target)["seed"]
    path.write_text(json.dumps(seed))
    script, houses, gangs, money = c.apply(path, target, dst, dst_houses, DEFAULT_GANGS, 0)
    _, code = _main(script, houses, gangs, money)
    assert not any(i.opcode == sm.OP_SET_GANG_WARS_ACTIVE for i in code)
    assert not any(i.opcode == m.OP_AWARD_PLAYER_MISSION_RESPECT for i in code)
    assert sum(i.opcode == sm.OP_PLAYER_MADE_PROGRESS for i in code) == 1
    # A source without an index: cash only, the opening stays, nothing else changes.
    preview = c.match(c.read_slot(_source_slot(), None), None, target)
    assert preview["cash_only"] and preview["seed"]["missions"] == []
    path.write_text(json.dumps(preview["seed"]))
    script, houses, gangs, money = c.apply(path, target, dst, dst_houses, DEFAULT_GANGS, 0)
    assert script == dst and houses == dst_houses and gangs == DEFAULT_GANGS
    assert money == 4321


def test_cleared_snapshot_builds_like_none(tmp_path: Path) -> None:
    source, target, (dst, dst_houses) = _two_layouts()
    path = tmp_path / c.SEED
    before, _ = _main(dst, dst_houses, DEFAULT_GANGS, 500)
    path.write_text(
        json.dumps(c.match(c.read_slot(_source_slot(), source), source, target)["seed"])
    )
    seeded, _ = _main(*c.apply(path, target, dst, dst_houses, DEFAULT_GANGS, 500))
    assert seeded != before
    path.unlink()
    after, _ = _main(*c.apply(path, target, dst, dst_houses, DEFAULT_GANGS, 500))
    assert after == before


def test_review_guards_and_inputs(
    ctx: EngineContext, library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, target, _ = _two_layouts()
    entry = library.create_map(Recipe.from_dict({"name": "Test", "center": [41, -77]}))
    mid, old, new = entry.map_id, "00000000000000aa", "00000000000000bb"
    built = {"id": new}
    monkeypatch.setattr(api, "_copy", lambda ctx: tmp_path)
    monkeypatch.setattr(rebuildplan, "save_id", lambda folder: built["id"])
    save = tmp_path / "saearth-saves" / mid / old / "GTASAsf3.b"
    save.parent.mkdir(parents=True)
    save.write_bytes(_source_slot())
    folder = entry.path / "save-index"
    folder.mkdir()
    (folder / f"{old}.json").write_text(json.dumps(source))
    (folder / f"{new}.json").write_text(json.dumps(target))
    key = f"{old}/GTASAsf3.b"
    assert api.preview_progress(ctx, mid)["slots"] == [key]
    preview = api.preview_progress(ctx, mid, key)
    assert preview["seed"]["missions"] == ["mission:a", "mission:b", "mission:c"]
    # The player saved again after the review: the reviewed result is refused.
    save.write_bytes(_source_slot(cash=99))
    with pytest.raises(EngineError, match="changed"):
        api.set_progress_transfer(ctx, mid, key, preview["review"])
    preview = api.preview_progress(ctx, mid, key)
    # The map was built again with another layout after the review: refused too.
    changed = json.loads(json.dumps(target))
    changed["houses"].append("h9")
    (folder / "00000000000000cc.json").write_text(json.dumps(changed))
    built["id"] = "00000000000000cc"
    with pytest.raises(EngineError, match="changed"):
        api.set_progress_transfer(ctx, mid, key, preview["review"])
    built["id"] = new
    before = rebuildplan.input_digests(entry)
    recipe, edits = entry.recipe_path.read_bytes(), _edits(entry)
    assert api.set_progress_transfer(ctx, mid, key, preview["review"])["active"]
    seed = json.loads((entry.model_dir / c.SEED).read_text(encoding="utf8"))
    assert seed == preview["seed"] and seed["cash"] == 99
    # The snapshot is a build input: the last build is out of date until rebuilt.
    now = rebuildplan.input_digests(entry)
    assert sorted(set(now) - set(before)) == ["scan:local_progress.json"]
    assert rebuildplan.changed_words(["scan:local_progress.json"]) == ["starting progress"]
    # Nothing of it reaches what users share (rule 3): the recipe and the edit log.
    assert entry.recipe_path.read_bytes() == recipe and _edits(entry) == edits
    assert not api.set_progress_transfer(ctx, mid, "", "")["active"]
    assert rebuildplan.input_digests(entry) == before
    # The source index gone: cash only.
    (folder / f"{old}.json").unlink()
    preview = api.preview_progress(ctx, mid, key)
    assert (
        preview["cash_only"] and preview["seed"]["missions"] == [] and preview["seed"]["cash"] == 99
    )
    assert save.read_bytes() == _source_slot(cash=99)


def _edits(entry: Any) -> bytes:
    return entry.edits_path.read_bytes() if entry.edits_path.is_file() else b""


def _damaged(kind: str) -> bytes:
    data = bytearray(_source_slot())
    zones = [p.start() for p in re.finditer(b"BLOCK", data)][10]
    if kind == "flipped":
        data[326 + h.G_SAVE_GATE] ^= 1  # checksum left as it was
        return bytes(data)
    if kind == "truncated":
        return bytes(data[:-1])
    if kind == "foreign":
        struct.pack_into("<i", data, 326 + h.G_SAVE_GATE, 0)  # no map save marker
    elif kind == "flag":
        struct.pack_into("<i", data, 326 + m.passed_global(64), 2)
    elif kind == "zones":
        count = struct.unpack_from("<H", data, zones + 9)[0]
        struct.pack_into("<H", data, zones + 9, count + 1)
    elif kind == "scripts":
        struct.pack_into("<i", data, 322, 43812)  # another script's globals
    struct.pack_into("<i", data, c.SIZE - 4, sum(data[:-4]))
    return bytes(data)


@pytest.mark.parametrize("kind", ["flipped", "truncated", "foreign", "flag", "zones", "scripts"])
def test_damaged_or_foreign_slot_refused(
    kind: str, ctx: EngineContext, library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, target, _ = _two_layouts()
    with pytest.raises(ValueError):
        c.read_slot(_damaged(kind), source)
    entry = library.create_map(Recipe.from_dict({"name": "Test", "center": [41, -77]}))
    old, new = "00000000000000aa", "00000000000000bb"
    monkeypatch.setattr(api, "_copy", lambda ctx: tmp_path)
    monkeypatch.setattr(rebuildplan, "save_id", lambda folder: new)
    save = tmp_path / "saearth-saves" / entry.map_id / old / "GTASAsf1.b"
    save.parent.mkdir(parents=True)
    save.write_bytes(_damaged(kind))
    (entry.path / "save-index").mkdir()
    (entry.path / "save-index" / f"{old}.json").write_text(json.dumps(source))
    (entry.path / "save-index" / f"{new}.json").write_text(json.dumps(target))
    with pytest.raises(EngineError, match="Cannot preview"):
        api.preview_progress(ctx, entry.map_id, f"{old}/GTASAsf1.b")
    with pytest.raises(EngineError):
        api.set_progress_transfer(ctx, entry.map_id, f"{old}/GTASAsf1.b", "x")
    assert not (entry.model_dir / c.SEED).exists()
    assert save.read_bytes() == _damaged(kind)


# ---- indexes kept across layouts: the reading help is outside the fingerprint ----------


def test_reading_help_changes_no_fingerprint_or_snapshot_target() -> None:
    """The fingerprint and a snapshot's target hash only the layout, with the same
    values as before indexes kept where to read (old save folders and snapshots stay)."""
    source, target, _ = _two_layouts()
    assert c.layout_signature(target) == (
        "81ea41ca95c198c80ca67a28117c9490cc3f00916510143582ac6bc0e9c195cd"
    )
    assert c.layout_signature(source) == (
        "a1a2532444826f3370b59c758bc060310f881b1952d52336cee743baa41b70a8"
    )
    assert c.layout_signature(index()) == (
        "d695887cc1144fe22516d734314393eceeff59662a195958d636a41af307e45a"
    )
    kept = json.loads(json.dumps(c.with_reading(target, DEFAULT_GANGS)))
    assert "read" in kept and "start_zones" in kept
    assert c.layout_signature(kept) == c.layout_signature(target)


def test_an_index_reads_its_own_layout_after_the_globals_move(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A save is read where the index says its build kept progress, whatever the code's
    layout is now; an index without that record reads as layout version 4 did."""
    source, target, _ = _two_layouts()
    data = _source_slot()
    legacy = c.read_slot(data, source)
    kept = json.loads(json.dumps(c.with_reading(source, None)))
    # The next layout moves every global and bumps the version.
    monkeypatch.setattr(m, "LAYOUT_VERSION", m.LAYOUT_VERSION + 1)
    monkeypatch.setattr(m, "G_PASSED", m.G_PASSED + 400)
    monkeypatch.setattr(h, "G_HOUSES", h.G_HOUSES + 64)
    assert c.read_slot(data, source) == legacy
    assert c.read_slot(data, kept) == legacy
    # A build of another layout whose index says so: read by its own offsets.
    moved = json.loads(json.dumps(kept))
    moved["read"]["layout"] = 9
    moved["read"]["passed"] = {k: 30000 + 4 * i for i, k in enumerate(sorted(source["missions"]))}
    moved["read"]["owned"] = [31000 + 4 * i for i in range(len(source["houses"]))]
    flags = {m.G_MAGIC: m.LAYOUT_MAGIC, m.G_VERSION: 9, h.G_SAVE_GATE: h.SAVE_GATE_VALUE}
    flags[30000] = flags[30004] = 1  # mission:a and mission:b
    flags[31004] = 1  # h2
    saved = c.read_slot(_slot(77, flags, []), moved)
    assert saved["missions"] == ["mission:a", "mission:b"] and saved["houses"] == ["h2"]


def test_a_save_of_another_layout_than_its_index_gives_cash_only(
    ctx: EngineContext, library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, target, _ = _two_layouts()
    data = bytearray(_source_slot())
    struct.pack_into("<i", data, 326 + m.G_VERSION, m.LAYOUT_VERSION + 1)
    struct.pack_into("<i", data, c.SIZE - 4, sum(data[:-4]))
    saved = c.read_slot(bytes(data), source)
    assert saved["missions"] == [] and saved["cash"] == 4321 and saved["limited"]
    entry = library.create_map(Recipe.from_dict({"name": "Test", "center": [41, -77]}))
    old, new = "00000000000000aa", "00000000000000bb"
    monkeypatch.setattr(api, "_copy", lambda ctx: tmp_path)
    monkeypatch.setattr(rebuildplan, "save_id", lambda folder: new)
    save = tmp_path / "saearth-saves" / entry.map_id / old / "GTASAsf1.b"
    save.parent.mkdir(parents=True)
    save.write_bytes(bytes(data))
    (entry.path / "save-index").mkdir()
    (entry.path / "save-index" / f"{old}.json").write_text(json.dumps(source))
    (entry.path / "save-index" / f"{new}.json").write_text(json.dumps(target))
    preview = api.preview_progress(ctx, entry.map_id, f"{old}/GTASAsf1.b")
    assert preview["cash_only"] and preview["seed"]["cash"] == 4321
    assert preview["seed"]["missions"] == [] and preview["seed"]["zones"] == {}
    assert "another version of the map's scripts" in preview["reason"]


def test_only_territory_changed_in_play_moves() -> None:
    """With the source build's New Game territory on record, a box moves only where play
    changed it; one as the source started keeps the destination's own holder (the rule's
    or a hand edit after the save). Without that record: every matching box, with a note."""
    source, target, (dst, dst_houses) = _two_layouts()
    # The source started d1 with Vagos 25: play made it Grove 30 (moves). d2 began with
    # Vagos and was saved with Ballas; d3 is saved as it began.
    start = [("SZ00001", 2, 25), ("SZ00002", 2, 25), ("SZ00003", 2, 25)]
    kept = json.loads(json.dumps(c.with_reading(source, start)))
    assert kept["start_zones"]["d1/core/0_0"] == [0, 0, 25]
    preview = c.match(c.read_slot(_source_slot(), kept), kept, target)
    assert preview["seed"]["zones"] == {"d1/core/0_0": [0, 30, 0]}
    assert preview["zones_carried"] == 1 and "zones_note" not in preview
    # d2 (resized) changed in play is left behind; d3 is as the source started it.
    assert preview["unmatched_zones"] == 1
    unchanged = json.loads(json.dumps(kept))
    unchanged["start_zones"]["d1/core/0_0"] = [0, 30, 0]
    preview = c.match(c.read_slot(_source_slot(), unchanged), unchanged, target)
    assert preview["seed"]["zones"] == {} and preview["zones_carried"] == 0
    # An index from before: every matching box, as before, and the preview says so.
    old = c.match(c.read_slot(_source_slot(), source), source, target)
    assert old["seed"]["zones"] == {"d1/core/0_0": [0, 30, 0]}
    assert "did not record its starting territory" in old["zones_note"]


def test_territory_counts_leave_out_empty_boxes() -> None:
    """Hundreds of boxes hold no gang; the counts are of boxes a player would notice."""
    source, target, _ = _two_layouts()
    empty = {f"e{k}": ["SE%05d" % k, k, 0, -500, k + 1, 1, 2000] for k in range(200)}
    source = {**source, "zones": {**source["zones"], **empty}}
    target = {**target, "zones": {**target["zones"], **dict(list(empty.items())[:100])}}
    saved = c.read_slot(_source_slot(), source)
    saved["zones"].update({k: [0, 0, 0] for k in empty})
    preview = c.match(saved, source, target)
    assert preview["zones_carried"] == 1 and preview["unmatched_zones"] == 2


def test_preflight_says_when_the_snapshot_no_longer_fits(
    ctx: EngineContext, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A snapshot matched against another layout fails the build at its script step;
    check_build says so first, in plain words, before anything is built."""
    from saearth.api import build as api_build

    _, target, _ = _two_layouts()
    entry = library.create_map(Recipe.from_dict({"name": "Test", "center": [41, -77]}))
    build = "00000000000000bb"
    monkeypatch.setattr(rebuildplan, "save_id", lambda folder: build)
    (entry.path / "save-index").mkdir()
    (entry.path / "save-index" / f"{build}.json").write_text(
        json.dumps(c.with_reading(target, DEFAULT_GANGS))
    )

    def item() -> Any:
        items = api_build.check_build(ctx, entry.map_id)["items"]
        return next((i for i in items if i["id"] == "starting_progress"), None)

    assert item() is None
    seed = entry.model_dir / c.SEED
    seed.parent.mkdir(parents=True, exist_ok=True)
    seed.write_text(json.dumps({"format": c.FORMAT, "target": c.layout_signature(target)}))
    assert item()["state"] == "ok"
    monkeypatch.setattr(rebuildplan, "changed_inputs", lambda e: ["edits:story_missions"])
    found = item()
    assert found["state"] == "warning" and "script step" in found["summary"]
    seed.write_text(json.dumps({"format": c.FORMAT, "target": "another layout"}))
    found = item()
    assert found["state"] == "problem" and "Clear the starting progress" in found["explanation"]
    assert found["required"]  # the build waits for it
