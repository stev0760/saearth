"""The default layout of pickups, collectibles, stunt jumps and hidden vehicles, with the
user's hand choices on top.

From the ranked candidates of ``saearth.generate.pickup_candidates``:

1. Target per kind: ``stock`` times the map's area over the stock area (clamped to the
   scale's ``min_factor`` .. ``max_factor``) times the density factor (the map's
   buildings per km2 over ``reference_density``, clamped to ``min_density`` .. 1, the
   same measure the service selection uses), rounded; then at least the kind's ``min``
   (the floor that keeps a rural map playable) but never more than the area-scaled stock
   count, at most ``max`` and the number of candidates.
2. Hand choices first (layer ``PICKUP_LAYER`` of the override log): chosen candidates
   and spots the user added are picks, rejected candidates are never picked, a moved
   candidate keeps its new position.
3. Then each kind in file order fills its target. Candidates are taken in the order of
   their score plus a seeded jitter (``kind.jitter`` times a number in [0, 1) made from
   a hash of the seed and the candidate ID), so the same seed always gives the same
   layout and another seed a different one among similarly good sites. A candidate is
   skipped when its site already holds a pick of any kind, when it lies closer than
   ``MIN_APART_M`` to any pick or ``spacing`` to a pick of its own kind, when its zone
   district already has ``ceil(target x zone_share)`` picks of the kind, or when its
   difficulty band (easy 1-2, medium 3, hard 4-5) has its share of the ``mix``.
   Passes relax in turn: the mix, then half the spacing and twice the district share,
   then a quarter of the spacing and no district share.

Override entries (layer ``PICKUP_LAYER``, feature ``<kind>/<site id>``):

    {"state": "chosen"}                  pick this candidate
    {"state": "rejected"}                never pick it
    {"state": "chosen", "x": .., "y": .., "heading_deg": ..}   picked and moved
    {"user": true, "kind": .., "x": .., "y": .., "heading_deg": .., "note": ..}
                                         a spot the user added (``<kind>/user:<hash>``)

An entry whose candidate is gone after a rescan is reported as an orphan and ignored;
it is never dropped from the log.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from saearth.generate.pickup_candidates import PickupCandidate
from saearth.generate.pickup_rules import KindDef, PickupScale
from saearth.generate.poi_candidates import tiebreak

__all__ = [
    "MIN_APART_M",
    "PICKUP_LAYER",
    "PICKUP_SLOTS",
    "TAG_SLOTS",
    "KindSelection",
    "PickupPick",
    "PickupSelection",
    "band_of",
    "density_factor",
    "select_pickups",
    "target_count",
]

PICKUP_LAYER = "pickups"
MIN_APART_M = 8.0
"""Own choice: no two picks of any kinds closer than this."""
PICKUP_SLOTS = 620
"""Pickups the game holds at once (``CPickups``, gta-reversed ``MAX_NUM_PICKUPS``)."""
TAG_SLOTS = 150
"""Tags the game registers (``CTagManager``, gta-reversed ``MAX_TAGS``)."""
JUMP_SLOTS = 256
"""Stunt jumps the game holds (gta-reversed ``STUNT_JUMP_COUNT``)."""
CAR_GENERATOR_SLOTS = 500
"""Car generators the game holds (gta-reversed ``NUM_CAR_GENERATORS``)."""
_PICKUP_FAMILIES = frozenset({"pickup", "collectible"})


def band_of(difficulty: int) -> int:
    """0 easy (1-2), 1 medium (3), 2 hard (4-5)."""
    return 0 if difficulty <= 2 else 1 if difficulty == 3 else 2


@dataclass(frozen=True)
class PickupPick:
    id: str
    kind: str
    origin: str
    """``default``, ``chosen``, ``moved`` or ``added``."""
    x: float
    y: float
    heading_deg: float | None
    score: float | None
    difficulty: int | None
    candidate: PickupCandidate | None
    note: str | None = None

    def to_json(self, kind: KindDef | None = None) -> dict[str, Any]:
        c = self.candidate
        return {
            "id": self.id,
            "kind": self.kind,
            "origin": self.origin,
            "position": [self.x, self.y],
            "heading_deg": self.heading_deg,
            "score": self.score,
            "difficulty": self.difficulty,
            "note": self.note,
            "site_type": c.site.type if c is not None else None,
            "access": c.site.access if c is not None else None,
            "district": c.site.district if c is not None else None,
            "height": c.height(kind)
            if c is not None
            else {"surface": "ground", "offset_m": 0.0, "float_m": 0.0, "ground_m": None},
            "jump": None if c is None or c.site.jump is None else dict(c.site.jump),
        }


@dataclass(frozen=True)
class KindSelection:
    kind: KindDef
    target: int
    picks: tuple[PickupPick, ...]
    candidates: int

    def histogram(self) -> dict[str, int]:
        out = {"easy": 0, "medium": 0, "hard": 0}
        for p in self.picks:
            if p.difficulty is not None:
                out[("easy", "medium", "hard")[band_of(p.difficulty)]] += 1
        return out


@dataclass(frozen=True)
class PickupSelection:
    kinds: tuple[KindSelection, ...]
    orphans: tuple[tuple[str, str], ...]

    def summary(self) -> dict[str, Any]:
        def total(families: frozenset[str], ids: frozenset[str] | None = None) -> int:
            return sum(
                len(k.picks)
                for k in self.kinds
                if k.kind.family in families and (ids is None or k.kind.id in ids)
            )

        tags = sum(len(k.picks) for k in self.kinds if k.kind.id == "spray_tag")
        pickups = total(_PICKUP_FAMILIES) - tags
        return {
            "picks": sum(len(k.picks) for k in self.kinds),
            "pickups": pickups,
            "pickup_slots": PICKUP_SLOTS,
            "tags": tags,
            "tag_slots": TAG_SLOTS,
            "stunt_jumps": total(frozenset({"stunt_jump"})),
            "jump_slots": JUMP_SLOTS,
            "vehicles": total(frozenset({"vehicle"})),
            "car_generator_slots": CAR_GENERATOR_SLOTS,
            "note": (
                "pickups share the game's pickup array with save disks, info icons and "
                "mission pickups; vehicles share the car generators with parked cars"
            ),
            "missing": [k.kind.id for k in self.kinds if k.target > 0 and not k.picks],
        }


def density_factor(scale: PickupScale, area_km2: float, building_count: int | None) -> float:
    """Buildings per km2 over the reference, clamped to ``min_density`` .. 1; 1 when
    the count is unknown or density is off."""
    if building_count is None or scale.reference_density <= 0 or area_km2 <= 0:
        return 1.0
    density = building_count / area_km2
    return min(max(density / scale.reference_density, scale.min_density), 1.0)


def target_count(
    kind: KindDef,
    scale: PickupScale,
    area_km2: float,
    candidates: int,
    building_count: int | None = None,
) -> int:
    if candidates <= 0:
        return 0
    area = min(max(area_km2 / scale.stock_area_km2, scale.min_factor), scale.max_factor)
    ceiling = math.floor(kind.stock * area + 0.5)
    raw = kind.stock * area * density_factor(scale, area_km2, building_count)
    count = min(max(math.floor(raw + 0.5), kind.min_count), ceiling, kind.max_count)
    return max(min(count, candidates), 0)


def _num(value: object) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


def _jitter(seed: int, cid: str) -> float:
    return int(tiebreak(seed, cid)[:8], 16) / 0x100000000


def select_pickups(
    kinds: Sequence[KindDef],
    candidates: Mapping[str, Sequence[PickupCandidate]],
    scale: PickupScale,
    area_km2: float,
    overrides: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    seed: int = 0,
    building_count: int | None = None,
) -> PickupSelection:
    overrides = overrides or {}
    by_id = {c.id: c for items in candidates.values() for c in items}
    known = {k.id for k in kinds}
    orphans: list[tuple[str, str]] = []
    rejected: set[str] = set()
    hand: dict[str, list[PickupPick]] = {k.id: [] for k in kinds}
    for key in sorted(overrides):
        props = overrides[key]
        kid = key.split("/", 1)[0]
        if kid not in known:
            orphans.append((key, "unknown kind"))
            continue
        if props.get("user") is True:
            x, y = _num(props.get("x")), _num(props.get("y"))
            if x is None or y is None:
                orphans.append((key, "added spot without a position"))
                continue
            note = props.get("note")
            hand[kid].append(
                PickupPick(
                    key,
                    kid,
                    "added",
                    x,
                    y,
                    _num(props.get("heading_deg")),
                    None,
                    None,
                    None,
                    note if isinstance(note, str) else None,
                )
            )
            continue
        cand = by_id.get(key)
        if cand is None:
            orphans.append((key, "candidate not found in the current scan"))
            continue
        state = props.get("state")
        if state == "rejected":
            rejected.add(key)
            continue
        if state != "chosen":
            orphans.append((key, f"unknown state {state!r}"))
            continue
        x, y = _num(props.get("x")), _num(props.get("y"))
        moved = x is not None and y is not None
        heading = _num(props.get("heading_deg"))
        if heading is None:
            heading = cand.site.heading_deg
        hand[kid].append(
            PickupPick(
                key,
                kid,
                "moved" if moved else "chosen",
                x if x is not None else cand.x,
                y if y is not None else cand.y,
                heading,
                cand.score,
                cand.difficulty,
                cand,
            )
        )

    used: set[str] = set()
    placed: list[tuple[float, float]] = []
    for picks in hand.values():
        for p in picks:
            if p.candidate is not None:
                used.add(p.candidate.site.id)
            placed.append((p.x, p.y))
    out: list[KindSelection] = []
    for k in sorted(kinds, key=lambda d: d.order):
        ranked = [c for c in candidates.get(k.id, ()) if c.id not in rejected]
        target = target_count(k, scale, area_km2, len(ranked), building_count)
        order = sorted(ranked, key=lambda c: (-(c.score + k.jitter * _jitter(seed, c.id)), c.id))
        picks = list(hand[k.id])
        taken = {p.id for p in picks}
        district: dict[str, int] = {}
        bands = [0, 0, 0]
        for p in picks:
            if p.candidate is not None:
                district[p.candidate.site.district] = district.get(p.candidate.site.district, 0) + 1
                bands[band_of(p.candidate.difficulty)] += 1
        share = max(1, math.ceil(target * k.zone_share))
        mix_on = any(m > 0 for m in k.mix)
        passes = (
            (k.spacing_m, share, mix_on),
            (k.spacing_m, share, False),
            (k.spacing_m / 2.0, 2 * share, False),
            (k.spacing_m / 4.0, None, False),
        )
        for spacing, cap, use_mix in passes:
            if len(picks) >= target:
                break
            for c in order:
                if len(picks) >= target:
                    break
                if c.id in taken or c.site.id in used:
                    continue
                if cap is not None and district.get(c.site.district, 0) >= cap:
                    continue
                b = band_of(c.difficulty)
                if use_mix and bands[b] >= math.ceil(target * k.mix[b]):
                    continue
                if any(math.hypot(px - c.x, py - c.y) < MIN_APART_M for px, py in placed):
                    continue
                if any(math.hypot(p.x - c.x, p.y - c.y) < spacing for p in picks):
                    continue
                picks.append(
                    PickupPick(
                        c.id,
                        k.id,
                        "default",
                        c.x,
                        c.y,
                        c.site.heading_deg,
                        c.score,
                        c.difficulty,
                        c,
                    )
                )
                taken.add(c.id)
                used.add(c.site.id)
                placed.append((c.x, c.y))
                district[c.site.district] = district.get(c.site.district, 0) + 1
                bands[b] += 1
        out.append(KindSelection(k, target, tuple(sorted(picks, key=lambda p: p.id)), len(ranked)))
    return PickupSelection(tuple(out), tuple(orphans))
