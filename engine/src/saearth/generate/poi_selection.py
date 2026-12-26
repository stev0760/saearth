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
   A service with ``fill=real`` (hospital and police respawns, the gun shop) takes
   substitutes only when it has no real candidate at all: a town with a police
   station never gets a government office as its second one, a town with a gun shop
   never gets a building supplier as an Ammu-Nation.
4. A service with candidates that got no pick (every one taken by earlier services)
   takes its best candidate anyway, sharing the building; the pick says so.
5. At build time (``replace_unenterable``, called by the build with the shop doors'
   own entrance test): a default pick that cannot get an entrance gives way to the
   next-ranked candidate of its service that can, found as in rule 3; a pick made by
   hand is kept and reported. The stored picks and the override log are not changed.

The scan's candidates are matched against the mapping file as it was at scan time.
``select_spots`` applies the current mapping (``rules``, by default the default
mapping file) to them: a candidate whose winning rule (``Candidate.rule``) is now a
substitute, or no longer exists, is treated as such without a rescan. A candidate of a
service the current mapping does not know is taken as it is.

Everything is deterministic: the order is the candidates' own (seeded) ranking.

Override entries (layer ``SERVICE_LAYER``, feature ``<service>/<feature id>``):

    {"state": "chosen"}                         pick this candidate
    {"state": "rejected"}                       never pick it
    {"state": "chosen", "x": .., "y": .., "heading_deg": ..}   picked and moved
    {"user": true, "service": .., "x": .., "y": .., "heading_deg": .., "note": ..}
                                                a spot the user added (feature
                                                ``<service>/user:<hash>``)

A chosen or added spot may also carry ``"variant": ".."``: the door variant the user
chose for it (a stock shop of the service, ``data/services/stock-doors.txt``), which
wins over the rule's and over the build's spread of variants.

An entry whose candidate is gone after a rescan is reported as an orphan and ignored,
so it can be re-pointed by hand; it is never dropped from the log.
"""

from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from saearth.generate.poi_candidates import Candidate
from saearth.generate.poi_rules import (
    DEFAULT_RULES,
    Scale,
    ServiceDef,
    ServiceRules,
    ServiceRulesError,
    default_services_dir,
    load_service_rules,
)

__all__ = [
    "ENEX_CAP",
    "MIN_SPACING_M",
    "SERVICE_LAYER",
    "Pick",
    "Replacement",
    "Selection",
    "ServiceSelection",
    "replace_unenterable",
    "select_spots",
    "swap_picks",
    "target_count",
]

SERVICE_LAYER = "service_spots"
MIN_SPACING_M = 150.0
"""Own choice: two picks of one service are never closer than this, relaxed or not."""
ENEX_CAP = 400
"""Door markers (IPL ``enex``) the game holds."""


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
    ranked: tuple[Candidate, ...] = ()
    """The candidates the picks were filled from, best first (rejected ones and, under
    ``fill=real``, substitutes left out): where a replacement is looked for."""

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


def _variant(props: Mapping[str, Any], default: str | None) -> str | None:
    """The variant a hand choice set (module docstring), else ``default``."""
    value = props.get("variant")
    return value if isinstance(value, str) and value else default


def _num(value: object) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


_DEFAULT = object()


def _default_rules() -> ServiceRules | None:
    """The default mapping file as it is now (re-read when it changes on disk)."""
    base = default_services_dir()
    if base is None:
        return None
    path = base / f"{DEFAULT_RULES}.txt"
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    return _rules_at(str(path), stamp)


@functools.lru_cache(maxsize=4)
def _rules_at(path: str, stamp: int) -> ServiceRules | None:
    del stamp  # part of the cache key only
    try:
        return load_service_rules(path)
    except (OSError, ServiceRulesError):
        return None


def current_candidates(
    candidates: Mapping[str, Sequence[Candidate]], rules: ServiceRules | None
) -> dict[str, tuple[Candidate, ...]]:
    """The scan's candidates under the current mapping (module docstring): match kind
    and the rule's share of the score from the rule that won at scan time, as that rule
    reads now; candidates of a rule
    that is gone are dropped (a hand choice still finds them); reals first, then by
    score, the scan's order kept between equals."""
    out: dict[str, tuple[Candidate, ...]] = {}
    known = set(rules.service_ids) if rules is not None else set()
    for sid, items in candidates.items():
        if sid not in known or rules is None:
            out[sid] = tuple(items)
            continue
        now = {r.text(): r for r in rules.rules_for(sid)}
        kept: list[Candidate] = []
        for c in items:
            rule = now.get(c.rule)
            if rule is None:
                continue
            score = c.score
            was = _scanned_rule_score(c)
            if was is not None and abs(was - rule.score) > 1e-9:
                # The scan's bonuses stay; the rule's own share follows the mapping.
                score = round(c.score - was + rule.score, 3)
            if rule.kind != c.match or score != c.score:
                c = dataclasses.replace(c, match=rule.kind, score=score)
            kept.append(c)
        out[sid] = tuple(sorted(kept, key=lambda c: (0 if c.match == "real" else 1, -c.score)))
    return out


def _scanned_rule_score(c: Candidate) -> float | None:
    """The winning rule's score at scan time, from the scan's own first reason
    (``"<kind> match: <rule> (<score>)"``, engine text, not map data)."""
    if not c.reasons:
        return None
    head = c.reasons[0]
    prefix = f" match: {c.rule} ("
    at = head.find(prefix)
    if at < 0 or not head.endswith(")"):
        return None
    try:
        return float(head[at + len(prefix) : -1])
    except ValueError:
        return None


def _fill(service: ServiceDef, rules: ServiceRules | None) -> str:
    if rules is not None and service.id in rules.service_ids:
        return rules.service(service.id).fill
    return service.fill


def select_spots(
    services: Sequence[ServiceDef],
    candidates: Mapping[str, Sequence[Candidate]],
    scale: Scale,
    area_km2: float,
    building_count: int,
    overrides: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    rules: ServiceRules | object | None = _DEFAULT,
) -> Selection:
    """The picks per service (see the module docstring). ``rules``: the current
    mapping (default: the default mapping file; None: the candidates as scanned)."""
    overrides = overrides or {}
    current: ServiceRules | None = (
        _default_rules() if rules is _DEFAULT else rules  # type: ignore[assignment]
    )
    # Hand choices find their candidate in the scan as written, even one whose rule is
    # gone from the mapping now (rule 7: hand edits survive).
    by_id = {c.id: c for items in candidates.values() for c in items}
    candidates = current_candidates(candidates, current)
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
                    _variant(props, None),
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
                _variant(props, cand.variant),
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
    drive_in: set[str] = set()  # anchors a drive-in garage service took
    for s in sorted(services, key=lambda d: d.order):
        ranked = [c for c in candidates.get(s.id, ()) if c.id not in rejected]
        if _fill(s, current) == "real" and any(c.match == "real" for c in ranked):
            ranked = [c for c in ranked if c.match == "real"]
        target = target_count(s, scale, area_km2, building_count, len(ranked))
        picks = list(hand[s.id])
        chosen_ids = {p.id for p in picks}
        _fill_picks(s, ranked, picks, target, chosen_ids, used)
        if not picks and ranked:
            # The service shares a building an earlier one took rather than have none;
            # but two drive-in garages never share one (owner, 2026-12-26: a mod garage
            # and a Pay 'n' Spray take the same kinds of business, never the same one).
            free = [c for c in ranked if s.entry != "drive_in" or c.anchor not in drive_in]
            if free:
                c = free[0]
                picks.append(_default_pick(c, None, shared=True))
                used.add(c.anchor)
        if s.entry == "drive_in":
            drive_in.update(p.candidate.anchor for p in picks if p.candidate is not None)
        out.append(
            ServiceSelection(
                s,
                target,
                tuple(picks),
                sum(c.match == "real" for c in ranked),
                sum(c.match == "substitute" for c in ranked),
                tuple(ranked),
            )
        )
    return Selection(tuple(out), tuple(orphans))


@dataclass(frozen=True)
class Replacement:
    """A pick that cannot get an entrance, and what the build does about it
    (``replace_unenterable``)."""

    old: Pick
    why: str
    """Why it gets no entrance (engine text)."""
    new: Pick | None
    """The candidate that takes its place, or None: the pick was made by hand and is
    kept, or no candidate of its service that gets an entrance is left."""

    @property
    def by_hand(self) -> bool:
        return self.old.origin != "default"


def replace_unenterable(
    selection: Selection,
    why_not: Callable[[Pick], str | None],
    services: Iterable[str] | None = None,
) -> tuple[Selection, tuple[Replacement, ...]]:
    """The selection with every default pick that cannot get an entrance replaced by
    the next-ranked candidate of its service that can (owner, 2026-11-29 and
    2026-12-02). ``why_not(pick)`` is None when the pick gets an entrance, else why
    not; ``services`` limits the services checked (None: all).

    A replacement is looked for as the picks were made (rule 3 of the module
    docstring): from the service's ranked candidates, real matches first, the same
    spacing levels from the service's other picks, never a rejected candidate and
    never a building or place another pick (of any service) already has, the failed
    pick's own included, so no other pick moves. A pick made by hand (chosen, moved or
    added) is kept as it is and only reported. Each replacement takes the failed
    pick's place in the order of the picks. A build-time result: the stored picks and
    the override log are not touched."""
    wanted = None if services is None else set(services)
    used = {p.candidate.anchor for sel in selection.services for p in sel.picks if p.candidate}
    out: list[ServiceSelection] = []
    found: list[Replacement] = []
    for sel in selection.services:
        if wanted is not None and sel.service.id not in wanted:
            out.append(sel)
            continue
        failed: dict[str, str] = {}
        for p in sel.picks:
            why = why_not(p)
            if why is not None:
                failed[p.id] = why
        if not failed:
            out.append(sel)
            continue
        keep = [p for p in sel.picks if p.id not in failed or p.origin != "default"]
        gone = [p for p in sel.picks if p.id in failed and p.origin == "default"]
        chosen_ids = {p.id for p in sel.picks}

        def fits(c: Candidate) -> bool:
            return why_not(_default_pick(c, None)) is None

        added = _fill_picks(
            sel.service,
            sel.ranked,
            list(keep),
            len(keep) + len(gone),
            chosen_ids,
            used,
            fits,
        )
        new_of: dict[str, Pick] = {}
        for old, new in zip(gone, added, strict=False):
            new_of[old.id] = dataclasses.replace(new, note=f"replaces {old.id}: {failed[old.id]}")
        picks: list[Pick] = []
        for p in sel.picks:
            if p.id not in failed:
                picks.append(p)
            elif p.origin != "default":
                picks.append(p)
                found.append(Replacement(p, failed[p.id], None))
            else:
                taker = new_of.get(p.id)
                found.append(Replacement(p, failed[p.id], taker))
                if taker is not None:
                    picks.append(taker)
        out.append(dataclasses.replace(sel, picks=tuple(picks)))
    return Selection(tuple(out), selection.orphans), tuple(found)


def swap_picks(selection: Selection, swaps: Mapping[str, Sequence[str]]) -> Selection:
    """The selection with stored replacements applied again: pick ID -> (candidate ID,
    why), as ``replace_unenterable`` found them. The candidate is looked up among its
    service's ranked candidates; a swap whose candidate is not there leaves the pick."""
    out: list[ServiceSelection] = []
    for sel in selection.services:
        if not any(p.id in swaps for p in sel.picks):
            out.append(sel)
            continue
        by_id = {c.id: c for c in sel.ranked}
        picks: list[Pick] = []
        for p in sel.picks:
            swap = swaps.get(p.id)
            c = by_id.get(swap[0]) if swap else None
            if swap is None or c is None:
                picks.append(p)
                continue
            new = _default_pick(c, None)
            picks.append(dataclasses.replace(new, note=f"replaces {p.id}: {swap[1]}"))
        out.append(dataclasses.replace(sel, picks=tuple(picks)))
    return Selection(tuple(out), selection.orphans)


def _passes(s: ServiceDef) -> list[tuple[float, str]]:
    """(spacing, match kind) in the order picks are filled (rule 3 of the docstring)."""
    spacing = s.spacing_m
    levels = [spacing]
    while spacing / 2 >= MIN_SPACING_M:
        spacing /= 2
        levels.append(spacing)
        if len(levels) == 3:
            break
    # Real matches first at every spacing level, then substitutes at the full spacing
    # only, so a substitute never takes the place of a real one (docs/spikes/54).
    return [(level, "real") for level in levels] + [(s.spacing_m, "substitute")]


def _fill_picks(
    s: ServiceDef,
    ranked: Sequence[Candidate],
    picks: list[Pick],
    target: int,
    chosen_ids: set[str],
    used: set[str],
    fits: Callable[[Candidate], bool] | None = None,
) -> list[Pick]:
    """Add default picks from ``ranked`` to ``picks`` until there are ``target``
    (rule 3 of the docstring); ``chosen_ids`` and ``used`` (anchors) grow with them.
    ``fits``: a candidate it refuses is passed over. Returns the picks added."""
    added: list[Pick] = []
    for level, kind in _passes(s):
        if len(picks) >= target:
            break
        for c in ranked:
            if len(picks) >= target:
                break
            if c.id in chosen_ids or c.anchor in used or c.match != kind:
                continue
            cx, cy = _spot(c)
            if any(math.hypot(p.x - cx, p.y - cy) < level for p in picks):
                continue
            if fits is not None and not fits(c):
                continue
            pick = _default_pick(c, level)
            picks.append(pick)
            added.append(pick)
            chosen_ids.add(c.id)
            used.add(c.anchor)
    return added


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
