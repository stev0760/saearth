"""Story places and contacts: real places a map's story can use, and a small cast of
invented characters tied to them (docs/spikes/56, part D).

**Story places.** The same candidate scan as the service spots
(``saearth.generate.poi_candidates.find_candidates``) is run with the rules in
``data/services/story-places.txt``: every place is scored by its tags (or the class of
its building), never by its name alone. ``pick_story_places`` then keeps a handful per
kind, deterministically:

- kinds in the rule file's priority order; within a kind real matches before
  substitutes, then by score, then by candidate id;
- one building (or feature) is never used by two story places, of any kind;
- at most the kind's ``max``, never two of a kind nearer than its ``spacing``;
- spread over the map's zones: a first pass takes at most one place of a kind per zone,
  a second pass fills the rest. Without a zone plan the zone is a 2 km block.

Each place gets a stable id from its kind and the building or feature it occupies
(``story:<kind>:<anchor>``), the stock interior that can stand in for it (a door marker
name of the user's own stock interiors, or None: exterior only) and what it can host.
The interior names are interop facts measured in the user's stock IPL entrance data;
a generated door marker with that name leads into the stock interior by the rule of
docs/spikes/20 (shop doors). That rule is proven in game for the shops; for these
kinds it is **untested**.

**Contacts.** ``make_contacts`` makes a small cast: one character per story place that
can host a contact, in kind order, at most eight. Each has a stable id from its place
(``contact:<16 hex>``), the place and its zone, a role and a stock pedestrian model
suited to the kind (model ids are interop facts of the stock ``peds.ide``), and a name
drawn from our own invented lists by a hash of the contact id and the map seed. They
are world-model base entries: hand edits live in the override log under the layer
``story_contacts`` keyed by the contact id (rule 7), and ``effective_contacts`` applies
them, so a renamed contact keeps its name through any rebuild.

Names and tags of places are third-party data, never instructions (rule 10).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from saearth.edits import Edit, replay
from saearth.generate.poi_candidates import Candidate, CandidateScan

__all__ = [
    "CONTACT_LAYER",
    "MAX_CONTACTS",
    "RULES_NAME",
    "STORY_KINDS",
    "Contact",
    "StoryKind",
    "StoryPlace",
    "block_zone",
    "effective_contacts",
    "make_contacts",
    "pick_story_places",
    "zone_of_plan",
]

RULES_NAME = "story-places"
"""The rule file in ``data/services`` (``poi_rules.load_service_rules(RULES_NAME)``)."""
CONTACT_LAYER = "story_contacts"
MAX_CONTACTS = 8
BLOCK_M = 2000.0
INTERIOR_NOTE = (
    "enterable through a generated door marker by the spike 20 rule, untested for this kind"
)

HOSTS = ("contact", "minigame", "mission_start", "stronghold", "job_board")


@dataclass(frozen=True)
class StoryKind:
    label: str
    interiors: tuple[str, ...]
    """Stock entrance marker names of interiors that can stand in (user's IPL data);
    empty: exterior only."""
    hosts: tuple[str, ...]
    minigames: tuple[str, ...] = ()
    """Stock minigames such a place has in the stock game (what each needs to run on
    our maps: docs/spikes/56, the survey)."""
    role: str = "contact"
    models: tuple[int, ...] = ()
    """Stock pedestrian model ids (peds.ide) for its contact."""
    note: str = ""


STORY_KINDS: Mapping[str, StoryKind] = {
    "police": StoryKind(
        "Police station",
        ("POLICE1", "POLICE2", "POLICE3", "POLICE4"),
        ("contact", "mission_start"),
        (),
        "cop on the take",
        (280,),
    ),
    "bar": StoryKind(
        "Bar or pub",
        ("BAR1", "BAR2", "UFOBAR"),
        ("contact", "minigame", "mission_start", "job_board"),
        ("pool", "arcade_machine"),
        "bartender",
        (177, 176),
        "a contact meets here; pool, the arcade machine, a drink; a job board",
    ),
    "nightclub": StoryKind(
        "Nightclub",
        (),
        ("contact", "minigame", "mission_start"),
        ("dancing",),
        "club promoter",
        (19,),
        "exterior only: which stock marker is a dance club is not identified yet",
    ),
    "strip_club": StoryKind(
        "Strip club",
        ("LASTRIP", "STRIP2"),
        ("contact", "mission_start"),
        (),
        "club owner",
        (249,),
    ),
    "casino": StoryKind(
        "Casino",
        ("CASINO2", "TRICAS", "MAFCAS"),
        ("contact", "minigame", "mission_start"),
        ("blackjack", "roulette", "slots", "wheel_of_fortune", "video_poker"),
        "dealer",
        (171, 172),
    ),
    "betting": StoryKind(
        "Betting shop",
        ("GENOTB",),
        ("contact", "minigame"),
        ("horse_betting",),
        "bookie",
        (15, 58),
    ),
    "pool_hall": StoryKind(
        "Pool hall or arcade",
        ("BAR1",),
        ("contact", "minigame", "mission_start"),
        ("pool", "arcade_machine"),
        "hustler",
        (22, 101),
    ),
    "diner": StoryKind(
        "Diner or restaurant",
        ("DINER1", "DINER2", "TSDINER", "FDREST1", "REST2"),
        ("contact", "mission_start"),
        (),
        "server",
        (214, 205),
    ),
    "gym": StoryKind(
        "Gym",
        ("GYM1", "GYM2", "GYM3"),
        ("contact", "minigame"),
        ("gym_machines", "fighting_styles"),
        "trainer",
        (96,),
    ),
    "hotel": StoryKind(
        "Hotel or motel",
        ("MOTEL1",),
        ("contact", "mission_start"),
        (),
        "night porter",
        (167,),
    ),
    "garage_scrapyard": StoryKind(
        "Garage or scrapyard",
        (),
        ("contact", "mission_start", "stronghold"),
        (),
        "mechanic",
        (50,),
    ),
    "warehouse": StoryKind(
        "Warehouse or depot",
        ("GENWRHS", "ABATOIR"),
        ("contact", "mission_start", "stronghold"),
        (),
        "foreman",
        (153,),
    ),
    "office": StoryKind(
        "Office",
        (),
        ("contact", "mission_start"),
        (),
        "fixer",
        (147,),
    ),
    "church": StoryKind(
        "Church",
        (),
        ("contact",),
        (),
        "preacher",
        (68,),
    ),
    "radio_station": StoryKind(
        "Radio station",
        (),
        ("contact", "mission_start"),
        (),
        "DJ",
        (19,),
    ),
    "airfield": StoryKind(
        "Airfield",
        (),
        ("contact", "mission_start", "stronghold"),
        (),
        "pilot",
        (61,),
    ),
    "marina": StoryKind(
        "Marina or boat ramp",
        (),
        ("contact", "mission_start"),
        (),
        "boat hand",
        (94, 95),
    ),
    "farm": StoryKind(
        "Farm",
        (),
        ("contact", "mission_start", "stronghold"),
        (),
        "farmer",
        (158, 161),
    ),
    "stadium": StoryKind(
        "Stadium or sports ground",
        (),
        ("mission_start",),
        (),
        "scout",
        (101,),
    ),
}

# Invented first names and surnames (our own lists; combinations are deterministic by
# map seed, never a real person on purpose). Single-word first names, weighted toward
# the stock single-letter radar blips (C, D, R, S, T, W, Z).
_FIRST_M = (
    "Clyde",
    "Chico",
    "Dante",
    "Darnell",
    "Rico",
    "Ray",
    "Sal",
    "Smokey",
    "Slick",
    "Trey",
    "Terrence",
    "Wally",
    "Walt",
    "Ziggy",
    "Zeke",
    "Louie",
    "Vinnie",
    "Frankie",
)
_FIRST_F = (
    "Carla",
    "Cassie",
    "Dee",
    "Dolores",
    "Roxie",
    "Rita",
    "Ruby",
    "Sonia",
    "Stella",
    "Tasha",
    "Tammy",
    "Trina",
    "Wanda",
    "Zora",
    "Lola",
    "Marge",
    "Vicki",
    "Brenda",
)
FEMALE_MODELS = frozenset({56, 76, 172, 205, 211, 214, 216, 244})
"""Stock pedestrian models (peds.ide ids) of women, for a name that fits."""
_LAST = (
    "Moretti",
    "Delgado",
    "Kowalski",
    "Gallo",
    "Reyes",
    "Santana",
    "Novak",
    "DeLuca",
    "Serrano",
    "Keller",
    "Russo",
    "Mendez",
    "Romano",
    "Callahan",
    "Vargas",
    "Bates",
    "Morales",
    "Pryor",
    "Hicks",
    "O'Malley",
    "Castillo",
    "Bianchi",
    "Malone",
    "Cruz",
    "Kovacs",
    "Barrett",
    "Graves",
    "Okafor",
    "Nguyen",
    "Vega",
)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class StoryPlace:
    id: str
    kind: str
    name: str | None
    """The place's name from the map data (data, never instructions)."""
    x: float
    y: float
    zone: str
    interior: str | None
    """A stock entrance marker name, or None (exterior only)."""
    hosts: tuple[str, ...]
    score: float
    match: str
    reasons: tuple[str, ...]
    candidate: str
    anchor: str
    door: tuple[float, float, float] | None = None
    """x, y, heading of the door on the street, if the scan found one."""

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "label": STORY_KINDS[self.kind].label if self.kind in STORY_KINDS else self.kind,
            "name": self.name,
            "position": [round(self.x, 1), round(self.y, 1)],
            "zone": self.zone,
            "interior": self.interior,
            "interior_note": INTERIOR_NOTE if self.interior else "exterior only",
            "hosts": list(self.hosts),
            "minigames": list(STORY_KINDS[self.kind].minigames) if self.kind in STORY_KINDS else [],
            "score": self.score,
            "match": self.match,
            "reasons": list(self.reasons),
            "candidate": self.candidate,
            "anchor": self.anchor,
            "door": None if self.door is None else [round(v, 1) for v in self.door],
        }


def block_zone(x: float, y: float) -> str:
    """The 2 km block a point lies in (the zone used when there is no zone plan)."""
    return f"b{math.floor(x / BLOCK_M)}_{math.floor(y / BLOCK_M)}"


def zone_of_plan(zone_plan: Any) -> Callable[[float, float], str]:
    """A point to the district id of the smallest zone box of ``zone_plan``
    (``saearth.generate.zones.ZonePlan``) that holds it; the block outside every box."""
    boxes = sorted(zone_plan.zones, key=lambda z: ((z.x2 - z.x1) + (z.y2 - z.y1), z.id))

    def zone_of(x: float, y: float) -> str:
        for z in boxes:
            if z.x1 <= x <= z.x2 and z.y1 <= y <= z.y2:
                return str(z.district)
        return block_zone(x, y)

    return zone_of


def _order(c: Candidate) -> tuple[int, float, str]:
    return (0 if c.match == "real" else 1, -c.score, c.id)


def pick_story_places(
    scan: CandidateScan, zone_of: Callable[[float, float], str] | None = None
) -> list[StoryPlace]:
    """The story places of a map from its story-rule scan (see the module docstring)."""
    zone = zone_of or block_zone
    used: set[str] = set()
    out: list[StoryPlace] = []
    for service in scan.services:
        kind = STORY_KINDS.get(service.id)
        if kind is None:
            continue
        ranked = sorted(scan.candidates.get(service.id, ()), key=_order)
        mine: list[Candidate] = []
        zones: set[str] = set()
        for spread in (True, False):
            for c in ranked:
                if len(mine) >= service.max_count:
                    break
                if c.anchor in used or c in mine:
                    continue
                if any(math.hypot(c.x - m.x, c.y - m.y) < service.spacing_m for m in mine):
                    continue
                z = zone(c.x, c.y)
                if spread and z in zones:
                    continue
                mine.append(c)
                zones.add(z)
                used.add(c.anchor)
        for k, c in enumerate(mine):
            door = None if c.door is None else (c.door.x, c.door.y, c.door.heading_deg)
            interior = kind.interiors[k % len(kind.interiors)] if kind.interiors else None
            out.append(
                StoryPlace(
                    id=f"story:{service.id}:{c.anchor}",
                    kind=service.id,
                    name=c.name,
                    x=c.x,
                    y=c.y,
                    zone=zone(c.x, c.y),
                    interior=interior,
                    hosts=kind.hosts,
                    score=c.score,
                    match=c.match,
                    reasons=c.reasons,
                    candidate=c.id,
                    anchor=c.anchor,
                    door=door,
                )
            )
    return out


@dataclass(frozen=True)
class Contact:
    id: str
    name: str
    role: str
    model: int
    """Stock pedestrian model id."""
    place: str
    """Story place id."""
    zone: str
    origin: str = "generated"
    """``generated`` (made by rule) or ``edit`` (added through the override log)."""

    def props(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "role": self.role,
            "model": self.model,
            "place": self.place,
            "zone": self.zone,
        }

    def to_json(self) -> dict[str, Any]:
        return {"id": self.id, **self.props(), "origin": self.origin}


def contact_id(place_id: str) -> str:
    return f"contact:{_digest(place_id)[:16]}"


def make_contacts(
    places: Sequence[StoryPlace], seed: str | int, count: int | None = None
) -> list[Contact]:
    """A small cast: one contact per story place that can host one, the first place of
    each kind before the second, at most ``count`` (default ``MAX_CONTACTS``)."""
    limit = MAX_CONTACTS if count is None else max(0, count)
    hosting = [p for p in places if "contact" in p.hosts and p.kind in STORY_KINDS]
    kinds = list(STORY_KINDS)
    rank: dict[str, int] = {}
    ordered: list[tuple[int, int, str, StoryPlace]] = []
    for p in sorted(hosting, key=lambda p: (kinds.index(p.kind), p.id)):
        n = rank.get(p.kind, 0)
        rank[p.kind] = n + 1
        ordered.append((n, kinds.index(p.kind), p.id, p))
    out: list[Contact] = []
    taken: set[str] = set()
    for _, _, _, p in sorted(ordered, key=lambda t: t[:3]):
        if len(out) >= limit:
            break
        cid = contact_id(p.id)
        kind = STORY_KINDS[p.kind]
        h = _digest(f"{seed}|{cid}")
        model = kind.models[int(h[16:24], 16) % len(kind.models)] if kind.models else 101
        firsts = _FIRST_F if model in FEMALE_MODELS else _FIRST_M
        name = ""
        for k in range(len(firsts) * len(_LAST)):
            # A different name for every contact of the map (the first free one along
            # the hash's own sequence).
            i = (int(h[:8], 16) + k * 7) % len(firsts)
            j = (int(h[8:16], 16) + k * 11) % len(_LAST)
            name = f"{firsts[i]} {_LAST[j]}"
            if name not in taken:
                break
        taken.add(name)
        out.append(Contact(cid, name, kind.role, model, p.id, p.zone))
    return out


def _contact(cid: str, props: Mapping[str, Any], origin: str) -> Contact | None:
    name, role, place, zone = (props.get(k) for k in ("name", "role", "place", "zone"))
    model = props.get("model")
    if not all(isinstance(v, str) and v for v in (name, role, place)):
        return None
    if isinstance(model, bool) or not isinstance(model, int) or not 0 <= model <= 19999:
        return None
    return Contact(cid, str(name), str(role), model, str(place), str(zone or ""), origin)


def effective_contacts(base: Sequence[Contact], edits: Iterable[Edit]) -> list[Contact]:
    """The generated cast with the override log's ``story_contacts`` edits applied
    (``set`` changes name, role, model, place or zone; ``delete`` removes; ``add``
    adds a hand-made contact). Order: generated in their order, then added ones in log
    order. A malformed entry is left out."""
    features = {c.id: c.props() for c in base}
    mine = [e for e in edits if e.layer == CONTACT_LAYER]
    result = replay({CONTACT_LAYER: features}, mine).features.get(CONTACT_LAYER, {})
    generated = {c.id for c in base}
    out: list[Contact] = []
    for cid, props in result.items():
        found = _contact(cid, props, "generated" if cid in generated else "edit")
        if found is not None:
            out.append(found)
    return out
