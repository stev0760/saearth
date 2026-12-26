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


def signature(doc: dict[str, Any]) -> str:
    return text_digest(json.dumps(doc, sort_keys=True, separators=(",", ":")))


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
    if not 0 <= cash <= 999_999_999 or integer(326 + hs.G_SAVE_GATE) != hs.SAVE_GATE_VALUE:
        raise ValueError("Save is missing the map save marker or has invalid cash.")
    result: dict[str, Any] = {"cash": cash, "missions": [], "houses": [], "zones": {}}
    if source is None:
        return result
    if source.get("format") != FORMAT:
        raise ValueError("Unsupported source build index.")
    if source["missions"] and (
        integer(326 + ms.G_MAGIC) != ms.LAYOUT_MAGIC
        or integer(326 + ms.G_VERSION) != ms.LAYOUT_VERSION
    ):
        raise ValueError("Unsupported mission globals.")

    def flag(offset: int) -> bool:
        value = integer(326 + offset)
        if value not in (0, 1):
            raise ValueError("Unexpected progress flag in this save.")
        return bool(value)

    result["missions"] = sorted(
        k for k, v in source["missions"].items() if flag(ms.passed_global(v["number"]))
    )
    result["houses"] = sorted(
        k for i, k in enumerate(source["houses"]) if flag(hs.house_globals(i)[2])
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
    """Only accept completed missions whose entire dependency chain also transfers."""
    done: set[str] = set()
    pending = set(saved["missions"])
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
    owned = sorted(set(saved["houses"]).intersection(target["houses"]))
    zones = {
        k: v
        for k, v in saved["zones"].items()
        if source and k in target["zones"] and source["zones"][k][1:] == target["zones"][k][1:]
    }
    respect = sum(source["missions"][k]["respect"] for k in done) if source else 0
    seed = {
        "format": FORMAT,
        "target": signature(target),
        "cash": saved["cash"],
        "missions": sorted(done),
        "houses": owned,
        "zones": zones,
        "respect": respect,
    }
    return {
        "seed": seed,
        "unmatched_missions": sorted(pending),
        "unmatched_houses": sorted(set(saved["houses"]) - set(owned)),
        "unmatched_zones": len(source["zones"]) - len(zones) if source else 0,
        "cash_only": source is None,
    }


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
    if seed.get("format") != FORMAT or seed.get("target") != signature(target):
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
