"""Gang territories: which gang holds each zone box, by rule, with hand edits on top.

How the stock game keeps territory (gta-reversed ``CZoneInfo``, ``CGangWars``,
``CTheZones``, ``CPopCycle``; described in our words):

- Every navigation zone points at one zone-info record, which holds a strength 0..255
  for each of the ten gang slots. Nothing else stores territory. The stock main script
  sets these strengths at a new game (``SET_ZONE_GANG_STRENGTH``, 076C, by zone label);
  from then on they live in the save with the zones.
- Population: in a zone whose strengths add up to more than 0 the street mix gets gang
  members, a share of the sum / 100 (at most a half), picked per gang by its share;
  above 20 the zone counts as gang area (fewer cops).
- Turf colours: the radar and the pause map tint each zone by its Ballas, Grove and
  Vagos strengths, but only while gang wars are switched on (``SET_GANG_WARS_ACTIVE``,
  0879, which the stock script calls after its first gang-war mission).
- Wars: only Ballas (slot 0) and Vagos (slot 2) can be attacked or attack; the player's
  gang is Grove (slot 1). The player starts a war by killing Ballas or Vagos members in
  a zone they hold while wars are on; three waves later the zone's enemy strength is
  moved to Grove. A zone is the player's while Grove is above 0 and at least Ballas plus
  Vagos. With wars on, enemy zones of strength 20 or more send attacks on nearby Grove
  zones above 15.

So a map needs, for territory: zone boxes with labels (info.zon, already written), the
strengths set by our script at a new game, and wars switched on at a story point. This
module gives the strengths: a rule per box kind (``data/story/gangs.json``), the player's
gang at the new-game start, and hand edits from the override log layer ``gang_zones``
keyed by the box's stable zone id or by a district id (a box edit wins).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

__all__ = [
    "LAYER",
    "Gang",
    "ZoneBox",
    "ZoneHolder",
    "check_edit",
    "gang_by_key",
    "gangs",
    "holders",
    "rule_defaults",
    "script_strengths",
]

LAYER = "gang_zones"
NONE = "none"
MAX_STRENGTH = 255


@dataclass(frozen=True)
class Gang:
    id: int
    key: str
    name: str
    ped_models: tuple[int, ...]
    colour: tuple[int, int, int]
    wars: bool
    role: str

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "key": self.key,
            "name": self.name,
            "ped_models": list(self.ped_models),
            "colour": list(self.colour),
            "wars": self.wars,
            "role": self.role,
        }


@dataclass(frozen=True)
class ZoneBox:
    """What the rule needs of one zone box (``saearth.generate.zones.Zone``)."""

    id: str
    label: str
    district: str
    name: str
    kind: str
    x1: int
    y1: int
    x2: int
    y2: int

    @classmethod
    def of(cls, z: Any) -> ZoneBox:
        return cls(
            str(z.id), str(z.label), str(z.district), str(z.name), str(z.kind),
            int(z.x1), int(z.y1), int(z.x2), int(z.y2),
        )  # fmt: skip

    def holds(self, x: float, y: float) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2

    def touches(self, other: ZoneBox) -> bool:
        return (
            self.x1 <= other.x2
            and other.x1 <= self.x2
            and self.y1 <= other.y2
            and other.y1 <= self.y2
        )


@dataclass(frozen=True)
class ZoneHolder:
    box: ZoneBox
    gang: str
    """A gang key, or ``none``."""
    strength: int
    source: str
    """``rule``, ``start`` (the player's gang at the new-game start), ``hand``
    (a box edit) or ``district`` (a district edit)."""

    def to_json(self) -> dict[str, Any]:
        b = self.box
        return {
            "zone": b.id,
            "label": b.label,
            "district": b.district,
            "name": b.name,
            "kind": b.kind,
            "box": [b.x1, b.y1, b.x2, b.y2],
            "gang": self.gang,
            "strength": self.strength,
            "source": self.source,
        }


def _data_path() -> Path:
    return Path(__file__).resolve().parents[4] / "data" / "story" / "gangs.json"


@cache
def _table() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(_data_path().read_text(encoding="utf-8"))
    return doc


def gangs() -> tuple[Gang, ...]:
    """The ten stock gang slots, in slot order."""
    out = []
    for g in _table()["gangs"]:
        out.append(
            Gang(
                int(g["id"]),
                str(g["key"]),
                str(g["name"]),
                tuple(int(m) for m in g["ped_models"]),
                (int(g["colour"][0]), int(g["colour"][1]), int(g["colour"][2])),
                bool(g["wars"]),
                str(g["role"]),
            )
        )
    return tuple(sorted(out, key=lambda g: g.id))


def gang_by_key(key: str) -> Gang | None:
    return next((g for g in gangs() if g.key == key), None)


def rule_defaults(
    boxes: Sequence[ZoneBox], start: tuple[float, float] | None
) -> dict[str, tuple[str, int, str]]:
    """Zone id to (gang key, strength, source) by the rule alone, for every box."""
    rule = _table()["rule"]
    kinds: Mapping[str, Mapping[str, Any]] = rule["kinds"]
    out: dict[str, tuple[str, int, str]] = {}
    for b in sorted(boxes, key=lambda b: b.id):
        k = kinds.get(b.kind)
        out[b.id] = (str(k["gang"]), int(k["strength"]), "rule") if k else (NONE, 0, "rule")
    if start is not None:
        holding = sorted(
            (b for b in boxes if b.holds(*start)),
            key=lambda b: ((b.x2 - b.x1) * (b.y2 - b.y1), b.id),
        )
        if holding:
            home = holding[0]
            player = rule["player"]
            for b in boxes:
                if b.id == home.id or (b.kind == home.kind and b.touches(home)):
                    out[b.id] = (str(player["gang"]), int(player["strength"]), "start")
    return out


def holders(
    boxes: Sequence[ZoneBox],
    start: tuple[float, float] | None,
    edits: Iterable[Any] = (),
) -> tuple[list[ZoneHolder], list[str]]:
    """Every box's holder (rule, then district edits, then box edits; the log's order
    within each), and plain-word notes on edits that name no box or district of the map.
    ``edits`` are override-log edits (``saearth.edits``); only layer ``gang_zones``
    counts: ``set`` with ``gang`` (a key or ``none``) and ``strength``; ``gang`` and
    ``strength`` set to null return the zone to the rule."""
    base = rule_defaults(boxes, start)
    by_id = {b.id: b for b in boxes}
    districts = {b.district for b in boxes}
    hand: dict[str, dict[str, Any]] = {}
    notes: list[str] = []
    for e in edits:
        if getattr(e, "layer", None) != LAYER:
            continue
        if e.feature not in by_id and e.feature not in districts:
            notes.append(f"gang edit {e.seq} names {e.feature}, which this map's zones lack")
            continue
        target = hand.setdefault(e.feature, {})
        if e.op == "delete":
            target.clear()
            continue
        for key, value in dict(e.props).items():
            if value is None:
                target.pop(key, None)
            else:
                target[key] = value
    out = []
    for b in sorted(boxes, key=lambda b: b.id):
        gang, strength, source = base[b.id]
        for key, src in ((b.district, "district"), (b.id, "hand")):
            h = hand.get(key) or {}
            if "gang" in h:
                gang = str(h["gang"])
                source = src
                if gang == NONE:
                    strength = 0
                elif "strength" not in h:
                    strength = _default_strength(gang)
            if "strength" in h and gang != NONE:
                strength = int(h["strength"])
                source = src
        out.append(ZoneHolder(b, gang, strength, source))
    return out, notes


def _default_strength(gang: str) -> int:
    rule = _table()["rule"]
    if gang == rule["player"]["gang"]:
        return int(rule["player"]["strength"])
    return int(rule["default_strength"])


def script_strengths(found: Sequence[ZoneHolder]) -> list[tuple[str, int, int]]:
    """(zone label, gang slot, strength) for every box held by a gang, in label order:
    what our script sets at a new game, as the stock script does."""
    ids = {g.key: g.id for g in gangs()}
    out = []
    for h in found:
        if h.gang != NONE and h.strength > 0 and h.gang in ids:
            out.append((h.box.label, ids[h.gang], min(MAX_STRENGTH, h.strength)))
    return sorted(out)


def check_edit(gang: str, strength: int | None) -> list[str]:
    """Problems with a gang edit, in plain words."""
    problems = []
    keys = [g.key for g in gangs()]
    if gang != NONE and gang not in keys:
        problems.append(f"gang: one of {', '.join(keys)} or none.")
    if strength is not None and (
        isinstance(strength, bool)
        or not isinstance(strength, int)
        or not 0 <= strength <= MAX_STRENGTH
    ):
        problems.append(f"strength: a whole number 0 to {MAX_STRENGTH}.")
    return problems
