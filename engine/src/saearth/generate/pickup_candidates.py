"""Candidate spots for pickups, collectibles, stunt jumps and hidden vehicles, ranked
per kind.

The sites of a map (``saearth.generate.pickup_sites``) are tried against the rules of
every kind (``saearth.generate.pickup_rules``); the best matching rule (highest score,
then file order) makes the site a candidate of that kind. The score is the rule's score
plus, each recorded as a reason in fixed text:

- the kind's start preference: up to ``START_WEIGHT`` for a ``near`` kind close to the
  player start, a ``far`` kind far from it, a ``mid`` kind half-way (the distance is
  measured against half the map's diagonal);
- the site's quality: up to ``QUALITY_WEIGHT`` for a higher hilltop, a taller drop, deeper
  water or a longer jump.

Each candidate gets a graded difficulty (``pickup_sites.difficulty_of``: how it is
reached plus how hidden it is); a kind only takes sites inside its ``difficulty``
range. Lists are ordered by score, then a hash of the seed and the candidate ID, and cut
at ``CANDIDATE_CAP``, keeping also the best quarter-cap of each difficulty band (easy
1-2, medium 3, hard 4-5), the best ``max(3, cap // 20)`` of each zone district (so the
default layout can spread across zones) and every candidate with a hand choice.

Candidate IDs are ``<kind>/<site id>``; see ``pickup_sites`` for what a site ID is
keyed on. The scan writes no game file (rule 6). Tags and names are data (rule 10).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from saearth.generate.pickup_rules import KindDef, PickupRules, SiteCondition, SiteRule
from saearth.generate.pickup_sites import NamedPoint, Site, difficulty_of
from saearth.generate.poi_candidates import tiebreak

__all__ = [
    "CANDIDATE_CAP",
    "FORMAT_VERSION",
    "QUALITY_WEIGHT",
    "START_WEIGHT",
    "PickupCandidate",
    "PickupScan",
    "candidate_from_json",
    "find_pickup_candidates",
    "pickup_scan_document",
]

FORMAT_VERSION = 1
CANDIDATE_CAP = 200
START_WEIGHT = 0.15
QUALITY_WEIGHT = 0.1
_QUALITY: Mapping[str, tuple[str, float]] = {
    "hilltop": ("height", 40.0),
    "cliff": ("drop", 30.0),
    "underwater": ("depth", 4.0),
    "jump": ("length", 80.0),
    "landmark": ("height", 30.0),
    "roof": ("height", 15.0),
    "bridge_deck": ("length", 150.0),
}
"""Site type -> (measure, value that earns the full quality bonus)."""


@dataclass(frozen=True)
class PickupCandidate:
    id: str
    kind: str
    site: Site
    score: float
    difficulty: int
    reasons: tuple[str, ...]
    rule: str

    @property
    def x(self) -> float:
        return self.site.x

    @property
    def y(self) -> float:
        return self.site.y

    def height(self, kind: KindDef | None = None) -> dict[str, Any]:
        """The height rule as the game writer reads it."""
        float_m = kind.float_m if kind is not None else 0.0
        return {
            "surface": self.site.surface,
            "offset_m": self.site.offset_m,
            "float_m": float_m,
            "ground_m": self.site.ground_m,
        }

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "score": self.score,
            "difficulty": self.difficulty,
            "reasons": list(self.reasons),
            "rule": self.rule,
            "site": self.site.to_json(),
        }


def candidate_from_json(doc: Mapping[str, Any]) -> PickupCandidate:
    return PickupCandidate(
        id=str(doc["id"]),
        kind=str(doc["kind"]),
        site=Site.from_json(doc["site"]),
        score=float(doc["score"]),
        difficulty=int(doc["difficulty"]),
        reasons=tuple(str(r) for r in doc.get("reasons", ())),
        rule=str(doc.get("rule", "")),
    )


@dataclass(frozen=True)
class PickupScan:
    kinds: tuple[KindDef, ...]
    candidates: Mapping[str, tuple[PickupCandidate, ...]]
    area_km2: float
    seed: int
    building_count: int | None = None
    """Buildings in the extent (the density measure of the targets)."""
    site_stats: Mapping[str, Mapping[str, int]] = field(default_factory=dict)
    stats: Mapping[str, Mapping[str, int]] = field(default_factory=dict)


class _Points:
    """Named points (places and service picks) in 100 m buckets."""

    def __init__(self, points: Sequence[NamedPoint]) -> None:
        self.grid: dict[tuple[int, int], list[NamedPoint]] = {}
        for p in sorted(points, key=lambda p: p.id):
            self.grid.setdefault((math.floor(p.x / 100.0), math.floor(p.y / 100.0)), []).append(p)

    def any_near(self, x: float, y: float, key: str, values: Sequence[str], r: float) -> bool:
        n = math.ceil(r / 100.0)
        gx, gy = math.floor(x / 100.0), math.floor(y / 100.0)
        for dx in range(-n, n + 1):
            for dy in range(-n, n + 1):
                for p in self.grid.get((gx + dx, gy + dy), ()):
                    if math.hypot(p.x - x, p.y - y) > r:
                        continue
                    if any(k == key and (v in values or "*" in values) for k, v in p.tags):
                        return True
        return False


def _holds(c: SiteCondition, s: Site, points: _Points) -> bool:
    if c.op in ("ge", "le"):
        v = s.metric(c.key)
        if v is None:
            return False
        return v >= c.number if c.op == "ge" else v <= c.number
    if c.op == "near":
        return points.any_near(s.x, s.y, c.key[5:], c.values, c.number)
    have: set[str]
    if c.key == "landuse":
        have = {s.landuse}
    elif c.key == "zone":
        have = {s.zone_kind}
    elif c.key == "building:class":
        have = {s.building_class} if s.building_class else set()
    elif c.key == "access":
        have = {s.access}
    else:
        tag = c.key[4:]
        have = {v for k, v in s.tags if k == tag}
        if c.values == ("*",):
            return bool(have) if c.op == "eq" else not have
    hit = bool(have & set(c.values))
    return hit if c.op == "eq" else not hit


def _best(rules: Sequence[SiteRule], s: Site, points: _Points) -> SiteRule | None:
    best: SiteRule | None = None
    for r in rules:
        if s.type not in r.sites:
            continue
        if not all(_holds(c, s, points) for c in r.conditions):
            continue
        if best is None or (-r.score, r.line) < (-best.score, best.line):
            best = r
    return best


def _start_bonus(kind: KindDef, s: Site, half_diag: float) -> tuple[float, str | None]:
    d = s.metric("start")
    if kind.start == "any" or d is None or half_diag <= 0:
        return 0.0, None
    f = min(max(d / half_diag, 0.0), 1.0)
    w = {"near": 1.0 - f, "far": f, "mid": 1.0 - abs(2.0 * f - 1.0)}[kind.start]
    bonus = round(START_WEIGHT * w, 3)
    return bonus, f"+{bonus:.3f} {d:.0f} m from the player start ({kind.start} is wanted)"


def _quality(s: Site) -> tuple[float, str | None]:
    q = _QUALITY.get(s.type)
    if q is None:
        return 0.0, None
    v = s.metric(q[0])
    if v is None or v <= 0:
        return 0.0, None
    bonus = round(QUALITY_WEIGHT * min(v / q[1], 1.0), 3)
    return bonus, f"+{bonus:.3f} {q[0]} {v:g}"


def find_pickup_candidates(
    sites: Sequence[Site],
    rules: PickupRules,
    extent: tuple[float, float],
    points: Sequence[NamedPoint] = (),
    *,
    seed: int = 0,
    cap: int = CANDIDATE_CAP,
    keep: frozenset[str] = frozenset(),
    site_stats: Mapping[str, Mapping[str, int]] | None = None,
    building_count: int | None = None,
) -> PickupScan:
    lo, hi = extent
    half_diag = (hi - lo) / math.sqrt(2.0)
    index = _Points(points)
    by_kind = {k.id: rules.rules_for(k.id) for k in rules.kinds}
    out: dict[str, list[PickupCandidate]] = {k.id: [] for k in rules.kinds}
    stats: dict[str, dict[str, int]] = {
        k.id: {"matched": 0, "out_of_difficulty": 0, "before_cap": 0, "kept": 0}
        for k in rules.kinds
    }
    for s in sorted(sites, key=lambda s: s.id):
        grade, grade_why = difficulty_of(s)
        for k in rules.kinds:
            rule = _best(by_kind[k.id], s, index)
            if rule is None:
                continue
            stats[k.id]["matched"] += 1
            if not k.difficulty[0] <= grade <= k.difficulty[1]:
                stats[k.id]["out_of_difficulty"] += 1
                continue
            score = rule.score
            reasons = [f"rule {rule.text()} ({rule.score:.2f})", *s.reasons]
            for bonus, why in (_start_bonus(k, s, half_diag), _quality(s)):
                if why is not None and bonus > 0:
                    score += bonus
                    reasons.append(why)
            reasons.append(f"difficulty {grade}: " + ", ".join(grade_why))
            out[k.id].append(
                PickupCandidate(
                    f"{k.id}/{s.id}",
                    k.id,
                    s,
                    round(min(score, 1.5), 3),
                    grade,
                    tuple(reasons),
                    rule.text(),
                )
            )
    ranked: dict[str, tuple[PickupCandidate, ...]] = {}
    for k in rules.kinds:
        items = sorted(out[k.id], key=lambda c: (-c.score, tiebreak(seed, c.id)))
        stats[k.id]["before_cap"] = len(items)
        # The best overall, plus the best of each difficulty band, so a kind's mix of
        # easy, medium and hard picks can be met; hand choices always stay.
        head = items[: max(cap, 0)]
        chosen = {c.id for c in head}
        for band in (0, 1, 2):
            per = [c for c in items if _band(c.difficulty) == band][: max(cap // 4, 0)]
            chosen |= {c.id for c in per}
        per_district: dict[str, int] = {}
        for c in items:
            d = c.site.district
            if per_district.get(d, 0) < max(3, cap // 20):
                per_district[d] = per_district.get(d, 0) + 1
                chosen.add(c.id)
        chosen |= {c.id for c in items if c.id in keep}
        items = [c for c in items if c.id in chosen]
        stats[k.id]["kept"] = len(items)
        ranked[k.id] = tuple(items)
    side = (hi - lo) / 1000.0
    return PickupScan(
        rules.kinds,
        ranked,
        round(side * side, 3),
        seed,
        building_count,
        dict(site_stats or {}),
        stats,
    )


def _band(difficulty: int) -> int:
    return 0 if difficulty <= 2 else 1 if difficulty == 3 else 2


def kind_json(k: KindDef) -> dict[str, Any]:
    return {
        "id": k.id,
        "label": k.label,
        "family": k.family,
        "stock": k.stock,
        "min": k.min_count,
        "max": k.max_count,
        "spacing_m": k.spacing_m,
        "zone_share": k.zone_share,
        "start": k.start,
        "difficulty": list(k.difficulty),
        "mix": list(k.mix),
        "jitter": k.jitter,
        "float_m": k.float_m,
        "variant": k.variant,
        "note": k.note,
        "order": k.order,
    }


def kind_from_json(d: Mapping[str, Any]) -> KindDef:
    lo, hi = d["difficulty"]
    m = d["mix"]
    return KindDef(
        str(d["id"]),
        str(d["label"]),
        str(d["family"]),
        int(d["stock"]),
        int(d["min"]),
        int(d["max"]),
        float(d["spacing_m"]),
        float(d["zone_share"]),
        str(d["start"]),
        (int(lo), int(hi)),
        (float(m[0]), float(m[1]), float(m[2])),
        float(d["jitter"]),
        float(d["float_m"]),
        d.get("variant"),
        d.get("note"),
        int(d["order"]),
    )


def pickup_scan_document(
    scan: PickupScan, provenance: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """The candidate layer as written to the map's model folder (canonical JSON)."""
    return {
        "format": FORMAT_VERSION,
        "kind": "pickup_candidates",
        "seed": scan.seed,
        "area_km2": scan.area_km2,
        "building_count": scan.building_count,
        "provenance": dict(provenance or {}),
        "kinds": [kind_json(k) for k in scan.kinds],
        "site_stats": {k: dict(v) for k, v in scan.site_stats.items()},
        "stats": {k: dict(v) for k, v in scan.stats.items()},
        "candidates": {kid: [c.to_json() for c in items] for kid, items in scan.candidates.items()},
    }
