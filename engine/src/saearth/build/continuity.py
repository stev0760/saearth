"""Read-only extraction of story progress from PC 1.0 saves.

Only stable identities cross builds. Never copy handles, instruction pointers or
script blocks. See docs/story-continuity.md for the format and limitations.
"""

from __future__ import annotations

import json
import re
import struct
from dataclasses import replace
from pathlib import Path
from typing import Any

from saearth.build.manifest import text_digest
from saearth.generate.zones import ZonePlan
from saearth.scm import houses as hs
from saearth.scm import missions as ms

SEED = "local_progress.json"
SIZE = 202752
FORMAT = 1
CORE = ("format", "missions", "houses", "zones")
"""The keys of a build index that make its layout (the build fingerprint and a snapshot's
target hash these). Everything else in an index only helps read a save of that build:
``read`` (where its script keeps progress) and ``start_zones`` (the gang strengths its
New Game set). An index without them, written before they were kept, reads as
``LEGACY_READ`` says and carries every matched territory box."""
LEGACY_READ: dict[str, Any] = {
    "layout": 4,
    "magic": [24000, 0x4D45_4153],
    "version_at": 24004,
    "gate": [42000, 0x5341_4553],
    "passed_from": 26176,
    "owned_from": 42040,
    "owned_stride": 12,
}
"""Where a build of layout version 4 (the only one that wrote indexes before they said
where to read) keeps progress. Frozen here: the live offsets in ``scm.missions`` and
``scm.houses`` may move, an old save's never do."""
NO_INDEX = "The source build has no saved index, so only cash can be carried over."
OTHER_LAYOUT = (
    "This save was written by another version of the map's scripts than its build index "
    "describes, so only cash can be carried over."
)
NO_START = (
    "The source build did not record its starting territory, so every matching territory "
    "box is carried over as it was saved, including boxes nobody changed in play; they "
    "replace this build's territory there, hand changes included."
)


def signature(doc: dict[str, Any]) -> str:
    return text_digest(json.dumps(doc, sort_keys=True, separators=(",", ":")))


def layout_signature(index: dict[str, Any]) -> str:
    """The hash of a build index's layout (``CORE``): the same for an index with or
    without the reading help, so keeping that help changes no fingerprint."""
    return signature({k: index[k] for k in CORE if k in index})


def with_reading(
    index: dict[str, Any], gangs: list[tuple[str, int, int]] | None
) -> dict[str, Any]:
    """The index as a build stores it: its layout plus where this build's script keeps
    progress (``read``) and, when it sets territory, the strengths of the three war
    gangs in every indexed box at a New Game (``start_zones``, after any snapshot)."""
    out = dict(index)
    out["read"] = {
        "layout": ms.LAYOUT_VERSION,
        "magic": [ms.G_MAGIC, ms.LAYOUT_MAGIC],
        "version_at": ms.G_VERSION,
        "gate": [hs.G_SAVE_GATE, hs.SAVE_GATE_VALUE],
        "passed": {k: ms.passed_global(v["number"]) for k, v in index["missions"].items()},
        "owned": [hs.house_globals(i)[2] for i in range(len(index["houses"]))],
    }
    if gangs is not None and index["zones"]:
        strength = {(label, slot): n for label, slot, n in gangs}
        out["start_zones"] = {
            k: [strength.get((v[0], slot), 0) for slot in range(3)]
            for k, v in index["zones"].items()
        }
    return out


def _reading(source: dict[str, Any] | None) -> dict[str, Any]:
    """Where to read a save of the source build: its index's own record, else the
    frozen layout of the builds that wrote indexes without one."""
    if source is not None and isinstance(source.get("read"), dict):
        return dict(source["read"])
    legacy = dict(LEGACY_READ)
    if source is not None:
        legacy["passed"] = {
            k: legacy["passed_from"] + 4 * (int(v["number"]) - 64)
            for k, v in source["missions"].items()
        }
        legacy["owned"] = [
            legacy["owned_from"] + legacy["owned_stride"] * i for i in range(len(source["houses"]))
        ]
    return legacy


def layout(
    missions: ms.MissionScript | None, houses: hs.HouseScript | None, zones: ZonePlan | None
) -> dict[str, Any]:
    """Capture the actual compiled registry, including waits rewired at build time."""
    return {
        "format": FORMAT,
        "missions": {
            e.id: {
                "number": e.number,
                "after": list(e.place_trigger.after),
                "respect": e.respect,
                "war": e.war,
            }
            for e in missions.entries
            if e.place_trigger
        }
        if missions
        else {},
        "houses": [h.id for h in houses.houses] if houses else [],
        "zones": {z.id: [z.label, z.x1, z.y1, z.z1, z.x2, z.y2, z.z2] for z in zones.zones}
        if zones
        else {},
    }


def read_slot(data: bytes, source: dict[str, Any] | None) -> dict[str, Any]:
    """PC save blocks 1 (script globals), 10 (zones), 15 (player info)."""

    def integer(offset: int) -> int:
        return int(struct.unpack_from("<i", data, offset)[0])

    if len(data) != SIZE or sum(data[:-4]) != integer(SIZE - 4):
        raise ValueError("Unsupported or damaged save (size or checksum).")
    blocks = [m.start() for m in re.finditer(b"BLOCK", data)]
    if (
        len(blocks) < 17
        or blocks[:2] != [0, 317]
        or integer(322) != 43808
        or blocks[2] < 326 + 43808
        or blocks[16] - blocks[15] != 49
        or integer(blocks[15] + 5) != 40
    ):
        raise ValueError("Unrecognized save block layout.")
    cash = integer(blocks[15] + 9)
    read = _reading(source)
    gate_at, gate = read["gate"]
    if not 0 <= cash <= 999_999_999 or integer(326 + gate_at) != gate:
        raise ValueError("Save is missing the map save marker or has invalid cash.")
    result: dict[str, Any] = {"cash": cash, "missions": [], "houses": [], "zones": {}}
    if source is None:
        return result
    if source.get("format") != FORMAT:
        raise ValueError("Unsupported source build index.")
    if source["missions"]:
        magic_at, magic = read["magic"]
        if integer(326 + magic_at) != magic:
            raise ValueError("Unsupported mission globals.")
        if integer(326 + read["version_at"]) != read["layout"]:
            return {**result, "limited": OTHER_LAYOUT}
    if set(read["passed"]) != set(source["missions"]) or len(read["owned"]) != len(
        source["houses"]
    ):
        return {**result, "limited": OTHER_LAYOUT}

    def flag(offset: int) -> bool:
        value = integer(326 + offset)
        if value not in (0, 1):
            raise ValueError("Unexpected progress flag in this save.")
        return bool(value)

    result["missions"] = sorted(k for k in source["missions"] if flag(int(read["passed"][k])))
    result["houses"] = sorted(
        k for k, at in zip(source["houses"], read["owned"], strict=True) if flag(int(at))
    )
    if not source["zones"]:
        return result
    base = blocks[10] + 15
    count, infos, maps = struct.unpack_from("<3H", data, base - 6)
    info = base + count * 32
    if info + infos * 17 + maps * 32 + 104 != blocks[11]:
        raise ValueError("Unrecognized zone block.")
    by_label = {v[0]: (k, v[1:]) for k, v in source["zones"].items()}
    for i in range(count):
        label, *coords, idx = struct.unpack_from("<8s8x6hH", data, base + i * 32)
        found = by_label.get(label.split(b"\0")[0].decode("ascii"))
        if found and coords == found[1] and idx < infos:
            start = info + idx * 17
            result["zones"][found[0]] = list(data[start : start + 3])
    return result


def match(
    saved: dict[str, Any], source: dict[str, Any] | None, target: dict[str, Any]
) -> dict[str, Any]:
    """Only accept completed missions whose entire dependency chain also transfers.

    A territory box moves when the destination has the same box (id and bounds) and,
    where the source build recorded its New Game territory (``start_zones``), only when
    play changed it there: a box as the source build started it keeps the destination's
    own holder (the rule's or the user's hand edit). The counts of boxes say what a
    player would notice: carried boxes that hold a gang or that play changed, and left
    boxes of the same kind."""
    reason = saved.get("limited") or (NO_INDEX if source is None else None)
    if reason:
        source = None
    done: set[str] = set()
    pending = set(saved["missions"]) if source else set()
    while True:
        ready = {
            k
            for k in pending
            if k in target["missions"] and set(target["missions"][k]["after"]) <= done
        }
        if not ready:
            break
        done.update(ready)
        pending -= ready
    houses = saved["houses"] if source else []
    owned = sorted(set(houses).intersection(target["houses"]))
    start = source.get("start_zones") if source else None

    def changed(k: str, values: list[int]) -> bool:
        if start is None:
            return any(values)
        return list(start.get(k, [0, 0, 0])) != list(values)

    zones: dict[str, Any] = {}
    left = 0
    for k, values in (saved["zones"] if source else {}).items():
        assert source is not None
        same = k in target["zones"] and source["zones"][k][1:] == target["zones"][k][1:]
        if same and (start is None or changed(k, values)):
            zones[k] = values
        elif not same and changed(k, values):
            left += 1
    respect = sum(source["missions"][k]["respect"] for k in done) if source else 0
    seed = {
        "format": FORMAT,
        "target": layout_signature(target),
        "cash": saved["cash"],
        "missions": sorted(done),
        "houses": owned,
        "zones": zones,
        "respect": respect,
    }
    out: dict[str, Any] = {
        "seed": seed,
        "unmatched_missions": sorted(pending),
        "unmatched_houses": sorted(set(houses) - set(owned)),
        "unmatched_zones": left,
        "zones_carried": sum(1 for k, v in zones.items() if changed(k, v)),
        "cash_only": source is None,
    }
    if reason:
        out["reason"] = reason
    elif zones and start is None:
        out["zones_note"] = NO_START
    return out


def apply(
    path: Path,
    target: dict[str, Any],
    missions: ms.MissionScript | None,
    houses: hs.HouseScript | None,
    gangs: list[tuple[str, int, int]] | None,
    money: int | None,
) -> tuple[
    ms.MissionScript | None, hs.HouseScript | None, list[tuple[str, int, int]] | None, int | None
]:
    """Apply a reviewed snapshot only to the build layout it was previewed against."""
    if not path.is_file():
        return missions, houses, gangs, money
    seed = json.loads(path.read_text(encoding="utf8"))
    if seed.get("format") != FORMAT or seed.get("target") != layout_signature(target):
        raise ValueError(
            "Progress no longer matches this map. Clear the transfer and preview it again."
        )
    done = set(seed["missions"])
    if not done <= target["missions"].keys() or any(
        not set(target["missions"][k]["after"]) <= done for k in done
    ):
        raise ValueError("Invalid transferred mission chain.")
    if missions and done:
        missions = replace(
            missions,
            opening=(),
            completed=tuple(sorted(done)),
            restored_respect=int(seed["respect"]),
        )
    if houses:
        houses = replace(
            houses,
            houses=tuple(
                replace(h, owned=True) if h.id in seed["houses"] else h for h in houses.houses
            ),
        )
    if gangs is not None and seed["zones"]:
        strength = {(label, slot): n for label, slot, n in gangs}
        for k, values in seed["zones"].items():
            if len(values) != 3 or not all(type(v) is int and 0 <= v <= 255 for v in values):
                raise ValueError("Invalid transferred territory.")
            for slot, n in enumerate(values):
                strength[target["zones"][k][0], slot] = n
        gangs = [(label, slot, n) for (label, slot), n in sorted(strength.items()) if n]
    return missions, houses, gangs, int(seed["cash"])
