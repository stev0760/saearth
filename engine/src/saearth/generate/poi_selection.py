"""The default pick of service spots, with the user's hand choices on top.

From the ranked candidates of ``saearth.generate.poi_candidates``:

1. Target per service: the stock map's rough count (``stock``) scaled by the map's
   share of the stock area and by its building density against the reference density
   (clamped to the scale's ``min_density`` .. ``max_density``), rounded and clamped to
   the service's ``min`` .. ``max``; at least one whenever any candidate exists.
2. Hand choices first (``service_spots`` layer of the override log, replayed by the
   caller): chosen candidates and spots the user added are picks, rejected candidates
   are never picked, a moved candidate keeps its new position and heading.
3. Then each service in file order fills its target from its ranked list, skipping
   candidates whose building or place is already taken by an earlier pick of any
   service, and keeping ``spacing`` metres from its own other picks. When the target is
   not reached the spacing is halved, then halved again, never below ``MIN_SPACING_M``;
   at a relaxed spacing only real matches are taken (substitutes never crowd a town).
4. A service with candidates that got no pick (every one taken by earlier services)
   takes its best candidate anyway, sharing the building; the pick says so.

Everything is deterministic: the order is the candidates' own (seeded) ranking.

Override entries (layer ``SERVICE_LAYER``, feature ``<service>/<feature id>``):

    {"state": "chosen"}                         pick this candidate
    {"state": "rejected"}                       never pick it
    {"state": "chosen", "x": .., "y": .., "heading_deg": ..}   picked and moved
    {"user": true, "service": .., "x": .., "y": .., "heading_deg": .., "note": ..}
                                                a spot the user added (feature
                                                ``<service>/user:<hash>``)

An entry whose candidate is gone after a rescan is reported as an orphan and ignored,
so it can be re-pointed by hand; it is never dropped from the log.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from saearth.generate.poi_candidates import Candidate
from saearth.generate.poi_rules import Scale, ServiceDef

__all__ = [
    "ENEX_CAP",
    "MIN_SPACING_M",
    "SERVICE_LAYER",
    "Pick",
    "Selection",
    "ServiceSelection",
    "select_spots",
    "target_count",
]

SERVICE_LAYER = "service_spots"
MIN_SPACING_M = 150.0
"""Own choice: two picks of one service are never closer than this, relaxed or not."""
ENEX_CAP = 400
"""Door markers (IPL ``enex``) the game holds (docs/HANDOFF.md section 4)."""


@dataclass(frozen=True)
class Pick:
    id: str
    """The candidate ID, or ``<service>/user:<hash>`` for a spot the user added."""
    service: str
    origin: str
    """``default``, ``chosen``, ``moved`` or ``added``."""
    x: float
    y: float
    heading_deg: float | None
    match: str
    """``real``, ``substitute`` or ``user``."""
    variant: str | None
    score: float | None
    candidate: Candidate | None
    spacing_m: float | None
    """The spacing the pick was made at (None for hand picks)."""
    shared: bool = False
    """Shares its building or place with a pick of an earlier service."""
    note: str | None = None

    def to_json(self) -> dict[str, Any]:
        c = self.candidate
        return {
            "id": self.id,
            "service": self.service,
            "origin": self.origin,
            "position": [self.x, self.y],
            "heading_deg": self.heading_deg,
            "match": self.match,
            "variant": self.variant,
            "score": self.score,
            "spacing_m": self.spacing_m,
            "shared": self.shared,
            "note": self.note,
            "name": c.name if c is not None else None,
            "building": c.building if c is not None else None,
            "street": c.door.street if c is not None and c.door is not None else None,
        }


@dataclass(frozen=True)
class ServiceSelection:
    service: ServiceDef
    target: int
    picks: tuple[Pick, ...]
    real_candidates: int
    substitute_candidates: int

    @property
    def status(self) -> str:
        """``real`` (some pick is a real match or the user's), ``substitute`` (picks are
        substitutes only) or ``none``."""
        if not self.picks:
            return "none"
        if any(p.match in ("real", "user") for p in self.picks):
            return "real"
        return "substitute"


@dataclass(frozen=True)
class Selection:
    services: tuple[ServiceSelection, ...]
    orphans: tuple[tuple[str, str], ...]
    """(override feature, why) for hand choices that no longer apply."""

    def doors(self) -> int:
        return sum(len(s.picks) for s in self.services if s.service.entry == "door")

    def garages(self) -> int:
        return sum(len(s.picks) for s in self.services if s.service.entry == "drive_in")

    def summary(self) -> dict[str, Any]:
        doors = self.doors()
        return {
            "picks": sum(len(s.picks) for s in self.services),
            "doors": doors,
            "garages": self.garages(),
            "enex_estimate": 2 * doors,
            "enex_cap": ENEX_CAP,
            "enex_note": ("estimate: one entrance and one exit marker per door; untested in game"),
            "missing": [s.service.id for s in self.services if s.status == "none"],
            "substitute_only": [s.service.id for s in self.services if s.status == "substitute"],
        }


def target_count(
    service: ServiceDef, scale: Scale, area_km2: float, building_count: int, candidates: int
) -> int:
    """How many picks a service gets by default (rule 1 of the module docstring)."""
    if candidates <= 0:
        return 0
    density = building_count / area_km2 if area_km2 > 0 else 0.0
    factor = min(max(density / scale.reference_density, scale.min_density), scale.max_density)
    raw = service.stock * (area_km2 / scale.stock_area_km2) * factor
    count = min(max(math.floor(raw + 0.5), service.min_count), service.max_count)
    return max(min(count, candidates), 1)


def _num(value: object) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


def select_spots(
    services: Sequence[ServiceDef],
    candidates: Mapping[str, Sequence[Candidate]],
    scale: Scale,
    area_km2: float,
    building_count: int,
    overrides: Mapping[str, Mapping[str, Any]] | None = None,
) -> Selection:
    """The picks per service (see the module docstring)."""
    overrides = overrides or {}
    by_id = {c.id: c for items in candidates.values() for c in items}
    known = {s.id for s in services}
    orphans: list[tuple[str, str]] = []
    rejected: set[str] = set()
    hand: dict[str, list[Pick]] = {s.id: [] for s in services}
    for key in sorted(overrides):
        props = overrides[key]
        sid = key.split("/", 1)[0]
        if sid not in known:
            orphans.append((key, "unknown service"))
            continue
        if props.get("user") is True:
            x, y = _num(props.get("x")), _num(props.get("y"))
            if x is None or y is None:
                orphans.append((key, "added spot without a position"))
                continue
            note = props.get("note")
            hand[sid].append(
                Pick(
                    key,
                    sid,
                    "added",
                    x,
                    y,
                    _num(props.get("heading_deg")),
                    "user",
                    None,
                    None,
                    None,
                    None,
                    note=note if isinstance(note, str) else None,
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
        if heading is None and cand.door is not None:
            heading = cand.door.heading_deg
        px, py = (x, y) if x is not None and y is not None else _spot(cand)
        hand[sid].append(
            Pick(
                key,
                sid,
                "moved" if moved else "chosen",
                px,
                py,
                heading,
                cand.match,
                cand.variant,
                cand.score,
                cand,
                None,
            )
        )

    used: set[str] = set()
    for picks in hand.values():
        for p in picks:
            if p.candidate is not None:
                used.add(p.candidate.anchor)
    out: list[ServiceSelection] = []
    for s in sorted(services, key=lambda d: d.order):
        ranked = [c for c in candidates.get(s.id, ()) if c.id not in rejected]
        target = target_count(s, scale, area_km2, building_count, len(ranked))
        picks = list(hand[s.id])
        chosen_ids = {p.id for p in picks}
        spacing = s.spacing_m
        levels = [spacing]
        while spacing / 2 >= MIN_SPACING_M:
            spacing /= 2
            levels.append(spacing)
            if len(levels) == 3:
                break
        for level in levels:
            if len(picks) >= target:
                break
            for c in ranked:
                if len(picks) >= target:
                    break
                if c.id in chosen_ids or c.anchor in used:
                    continue
                if level < s.spacing_m and c.match != "real":
                    continue
                cx, cy = _spot(c)
                if any(math.hypot(p.x - cx, p.y - cy) < level for p in picks):
                    continue
                picks.append(_default_pick(c, level))
                chosen_ids.add(c.id)
                used.add(c.anchor)
        if not picks and ranked:
            c = ranked[0]
            picks.append(_default_pick(c, None, shared=True))
            used.add(c.anchor)
        out.append(
            ServiceSelection(
                s,
                target,
                tuple(picks),
                sum(c.match == "real" for c in ranked),
                sum(c.match == "substitute" for c in ranked),
            )
        )
    return Selection(tuple(out), tuple(orphans))


def _spot(c: Candidate) -> tuple[float, float]:
    return (c.door.x, c.door.y) if c.door is not None else (c.x, c.y)


def _default_pick(c: Candidate, level: float | None, *, shared: bool = False) -> Pick:
    x, y = _spot(c)
    heading = c.door.heading_deg if c.door is not None else None
    return Pick(
        c.id,
        c.service,
        "default",
        x,
        y,
        heading,
        c.match,
        c.variant,
        c.score,
        c,
        level,
        shared,
    )
