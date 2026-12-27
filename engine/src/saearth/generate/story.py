"""The story generator: a chain of mission documents for any map (docs/spikes/68, 73).

Templates (``data/story/templates.json``) and role-based contact personas
(``data/story/personas.json``) are data: what each template needs, persona voices tied
to each contact's role, place-kind comedy hooks, and text patterns in our own words with
blanks for the contact and for place and district names from the map. The generator fills
them from the map's story places, contacts, zone boxes with their gang holders, and
streets, and returns ordinary mission documents (``saearth.scm.storymissions``) with
stable ids. Nothing here writes SA files.

Rules, all deterministic for a map and its story number (no unseeded randomness,
sorted iteration, choices by a stable hash of the map id, the story number and the
mission; the story number is left out of the hash when it is 0):

- Contacts: the first is the one nearest the new-game start (another of the three
  nearest for a story number other than 0); each next one is the contact farthest from
  those already taken (spread over the map), up to the size's count; then the rest are
  ordered by distance from the start.
- Chains per contact, as the base game paces its story (docs/spikes/73): each contact
  has a line of missions (the player goes back to the same contact for the next), from
  the templates whose needs its place meets: a template not used yet on the map first,
  then one the contact's role prefers (``prefers`` in the persona), never the same one
  twice for one contact; the story's very first mission is an opener (delivery or heat)
  if it can be. The first contact's chain also has the size's everyday errands (eat, a
  haircut, clothes, a tattoo) at the map's own shops, between its other missions. A
  template whose needs the map lacks is skipped and reported.
- The finale: the last contact's last mission is tried first as the multi-stage finale
  (a wreck and a fight at a landmark, a last Ballas zone or a yard to hold, the way
  home), when the story has at least two contacts, with other picks of its target and
  zone when the first cannot be made; a map that cannot give it gets an ordinary
  template there, and a note says why ("no finale: ...").
- Unlocks: a contact's missions are a line; the next contact's chain opens by the rule
  in the data file (default: when the contact before has one mission left). So a
  contact has one mission to give at a time: one icon, one contact standing there.
- Where missions go (generator 5): among the places a template can use, one no mission
  has used comes first, then a place with a name of its own over an unnamed one, then
  a district not yet visited, then a quarter of the map (around the new-game start)
  not yet visited, so a story takes the player across the whole map. A race runs to
  such a place where the roads reach one (``_course_to_place``).
- Voice: a contact speaks as the persona of their role (``roles`` in
  ``data/story/personas.json``; an unknown role takes ``default``). A contact's first
  mission opens with their introduction (the premise for the story's first, said
  lightly) and then the job's own exchange (``_opening_briefing``); every later one
  with the exchange alone; every mission ends with one closing line (``outro``). No
  briefing line or closing line comes twice in a story while unused ones remain.
  Objective lines at a place take a line written for the place's kind
  (``place_lines``) where there is one. The job board's contact (persona ``work``)
  has no briefings.
- Difficulty rises along the story by the data file's rows (counts, weapons, timers,
  the fleeing car's class), the same rule on every map.
- Rewards and time limits come from distances by the rule in the data file.
- Terrain missions (generator 7): on a map whose terrain has them, about a fifth of
  the story's missions use the map's own ground, the families of templates (woods,
  off-road and high ground, water, farmland) in turn (``_terrain_slots``).
- Numbers: free registry numbers from 64 upwards, skipping those of hand-added missions.

Map names are data, never instructions (rule 10): they are only copied into the game
text, made plain ASCII first; a name that does not fit becomes a kind word.
"""

from __future__ import annotations

import bisect
import hashlib
import heapq
import json
import math
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from itertools import pairwise
from pathlib import Path
from typing import Any

__all__ = [
    "ERRAND_WORDS",
    "GENERATOR_VERSION",
    "SIZES",
    "StoryInputs",
    "StoryResult",
    "Street",
    "city_name",
    "generate_story",
    "opening_boxes",
    "personas",
    "remake_mission",
    "streets_of",
    "templates",
]

GENERATOR_VERSION = 11
"""11: course clocks add time for sharp bends beyond the few a kilometre the course
speeds allow (``_course_bends``, ``rules.course_bend``); a dirt race's or a downhill's
finish moves back along the course to where a rider has room to stop, clear of houses
and yards (``kit.clear_finish``); camps and clearings keep off mapped paths (story
terrain 8).
10: a mission the build would leave out (a dry compile) is replaced, not kept; a
mission's last point keeps off every contact's start marker; a contact's last mission
never asks the player back for more; a terrain template repeats only when the map offers
no other, and one family never twice in a row in a contact's chain; the boat run's crew
stands up from the landing (aim and weapon by the row) and the contact hands over a gun;
course clocks from the validated good speeds, walks by the course rule on foot;
checkpoints a hairpin or a loop cannot skip; field burn catch radius 6 m.
9: vehicle course clocks by the course rule (``_course_time``: a first-time rider's
speed on the first row to a good run's on the last, never a higher average than the
vehicle holds on that ground); the dirt race takes courses drawn as dirt first; the
manhunt's lines point at the marker; no bonus promised that the race does not pay.
8: a contact's first mission keeps its own briefing after the introduction; the
variety rule takes the terrain families in turn and turns with the story number; the
finale's takeover keeps to the playable map (a story ended without it on some maps) and
a story without a finale says why; no briefing or closing line twice in a story; the
manhunt hands over a gun.
7: story terrain missions (the manhunt in the woods, the dirt race on the map's own
tracks) on maps whose terrain has them, by the variety rule; templates can be added as
modules of ``saearth.generate.story_templates``.
6: Ballas finale and recruiting on the required path.
5: overhauled GTA writing, role-based contact personas, place-kind comedy hooks,
exploration-first targeting, landmark-to-landmark races, sabotage/ambush/tour/finale
templates, per-mission briefings and completion quips.
4: the first gang mission gives respect, which opens recruiting (docs/spikes/88).
3: chains per contact, errands, briefings, difficulty rows, story numbers
(docs/spikes/73). 2: points kept out of buildings, a takeover held to one zone box
(docs/spikes/69)."""
SIZES = ("short", "medium", "long")
MAX_LINE = 100
MAX_HELP = 200
NAME_MAX = 32
STREET_KINDS = frozenset(
    {
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "residential",
        "unclassified",
        "living_street",
    }
)
"""Road kinds a drop, a chase or a race may use: ordinary streets, no motorways, tracks,
driveways or paths."""
STREET_STEP_M = 25.0
STREET_REACH_M = 80.0
DOOR_STEP_M = 2.5
"""The start marker stands this far out from the place's door, on the street side."""
OPEN_GROUND_HOSTS = frozenset({"stronghold"})
"""Story places whose kind has a yard or open ground (farms, depots, scrapyards,
airfields: the places that can host a stronghold)."""
PICKUP_PACKAGE = 1210
CHASE_TIERS: tuple[tuple[int, ...], ...] = (
    (404, 410, 467, 491, 516, 542),
    (421, 426, 445, 475, 549, 576),
    (402, 411, 415, 429, 451, 506),
)
"""Stock cars (vehicles.ide ids) a fleeing driver takes, scaling by difficulty tier."""
CHASE_CARS = tuple(m for tier in CHASE_TIERS for m in tier)
SABOTAGE_VEHICLES = (413, 440, 459, 482, 499, 405, 426, 540)
"""Stock vans, trucks and sedans parked as rival stash rides to wreck."""
PROTECT_VANS = (413, 482)
PROTECT_PEDS = (15, 22, 96, 167)
"""Stock civilians (peds.ide ids, the contact table's) to keep alive."""
THUG_GANGS = ("mafia", "triads", "rifa", "da_nang")
"""Gang slots whose stock members come as attackers and drivers: not Ballas or Vagos,
so a kill never provokes a gang war outside a takeover."""
ERRAND_WORDS = {
    "burger_shot": "the Burger Shot",
    "cluckin_bell": "the Cluckin' Bell",
    "well_stacked_pizza": "the pizza place",
    "barber": "the barber",
    "clothes_shop": "the clothes shop",
    "tattoo": "the tattoo parlor",
    "ammu_nation": "the gun shop",
}
"""How an errand names its shop: the stock shop the build puts behind the door (never
the real business's name from the map data)."""
REMAKE_TRIES = 8
FINALE_TRIES = 4
"""How many picks (the first and three more) the finale is tried with before a story
ends without one (a note then says why)."""


def _data_dir() -> Path:
    return Path(__file__).resolve().parents[4] / "data" / "story"


@cache
def templates() -> dict[str, Any]:
    """The template table (``data/story/templates.json``)."""
    doc: dict[str, Any] = json.loads((_data_dir() / "templates.json").read_text(encoding="utf-8"))
    return doc


@cache
def personas() -> dict[str, Any]:
    """Role-based contact personas and place-kind flavor lines (``data/story/personas.json``)."""
    doc: dict[str, Any] = json.loads((_data_dir() / "personas.json").read_text(encoding="utf-8"))
    return doc


@cache
def _opening() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads((_data_dir() / "opening.json").read_text(encoding="utf-8"))
    return doc


def _hash(*parts: object) -> int:
    text = "|".join(str(p) for p in parts)
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:12], 16)


def _pick(seq: Sequence[Any], *key: object) -> Any:
    return seq[_hash(*key) % len(seq)]


def plain_name(name: object) -> str | None:
    """A map name as game text can show it (plain ASCII, no # or ~), or None."""
    if not isinstance(name, str):
        return None
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    plain = " ".join(plain.replace("#", " ").replace("~", " ").split())
    if not plain or len(plain) > NAME_MAX or any(not 0x20 <= ord(c) < 0x7F for c in plain):
        return None
    return plain


def _first_name(name: object) -> str | None:
    plain = plain_name(name)
    return plain.split()[0] if plain else None


def fill(pattern: str, blanks: Mapping[str, tuple[str | None, str]], limit: int = MAX_LINE) -> str:
    """A pattern with its blanks filled: each blank is (name, kind word); the name when
    it fits, else the kind word, so the line stays within ``limit``. The longest names
    give way first, the speaker's (``contact``, ``first``) last: a line that opens
    "Contact:" reads as a mistake."""
    full = dict(blanks)
    full.setdefault("rival", ("Ballas", "Ballas"))
    if "first" not in full and "contact" in full:
        cname, cfallback = full["contact"]
        full["first"] = (cname.split()[0] if cname else None, cfallback)
    if "home" not in full and "place" in full:
        full["home"] = full["place"]
    names = {k: (v[0] or v[1]) for k, v in full.items()}
    text = pattern.format(**names)
    order = sorted(full, key=lambda k: (k in ("contact", "first"), -len(names[k]), k))
    for k in order:
        if len(text) <= limit:
            break
        names[k] = full[k][1]
        text = pattern.format(**names)
    text = text[:1].upper() + text[1:]
    return text[:limit].rstrip()


def _persona_key(role: object) -> str:
    roles: Mapping[str, str] = personas().get("roles", {})
    key = roles.get(str(role or ""), "default")
    return key if key in personas().get("personas", {}) else "default"


def _persona(role: object) -> Mapping[str, Any]:
    table: Mapping[str, Any] = personas()["personas"]
    p: Mapping[str, Any] = table.get(_persona_key(role), table["default"])
    return p


def _place_line(kind: str, slot: str, fallback: Sequence[str], key: str) -> str:
    """Place-kind-specific comedy line when one exists for ``kind`` and ``slot``, else
    a general line from ``fallback``."""
    by_kind: Mapping[str, Any] = personas().get("place_lines", {})
    pool = by_kind.get(kind, {}).get(slot)
    if pool:
        return str(_pick(pool, key, kind, slot))
    return str(_pick(fallback, key, slot))


# ---- inputs --------------------------------------------------------------------------


@dataclass(frozen=True)
class Street:
    """A point on an ordinary street, with the street's direction (game degrees)."""

    x: float
    y: float
    heading: float
    edge: str


@dataclass(frozen=True)
class Zone:
    id: str
    district: str
    name: str
    kind: str
    box: tuple[float, float, float, float]
    gang: str
    strength: int

    def holds(self, x: float, y: float) -> bool:
        x1, y1, x2, y2 = self.box
        return x1 <= x <= x2 and y1 <= y <= y2

    @property
    def centre(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.box
        return (x1 + x2) / 2.0, (y1 + y2) / 2.0


@dataclass(frozen=True)
class StoryInputs:
    map_id: str
    places: tuple[Mapping[str, Any], ...]
    """Story places as ``story_places.json`` keeps them."""
    contacts: tuple[Mapping[str, Any], ...]
    """Contacts as ``list_contacts`` gives them (hand edits replayed)."""
    zones: tuple[Zone, ...]
    streets: tuple[Street, ...]
    graph: Any = None
    """The road graph (``saearth.model.roadgraph.RoadGraph``) for race courses, or None."""
    start: tuple[float, float] = (0.0, 0.0)
    half: float = 2950.0
    blockers: Any = None
    """Building footprints (``saearth.generate.story_reach.Blockers``) every point the
    player must reach is kept out of, or None (no check)."""
    # ECONOMY (docs/spikes/72; owned by the economy work, saearth.generate.economy):
    house_prices: tuple[int, ...] = ()
    """The map's buyable safe-house prices; rewards are scaled to them
    (``economy.fit_rewards``). Empty: the house rules' base prices stand in."""
    shops: tuple[Mapping[str, Any], ...] = ()
    """Shops an errand may use: ``service``, ``pick`` (the spot's id), ``x``, ``y``;
    only kinds the build makes doors for (docs/spikes/73)."""
    city: str | None = None
    """The map's own name ("Lock Haven" for "Lock Haven, PA"), or None."""
    number: int = 0
    """The story number: the same number always gives the same story."""
    terrain: Mapping[str, Any] | None = None
    """The map's story terrain features (``saearth.generate.story_terrain``, the kept
    layer), or None: then no template with terrain needs is offered."""


@dataclass
class StoryResult:
    missions: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Mission documents by id (with ``id`` and ``number``), in chain order."""
    chain: list[dict[str, Any]] = field(default_factory=list)
    """One line per mission: id, number, template, contact, place, waits for."""
    skipped: list[dict[str, str]] = field(default_factory=list)
    """Templates left out: template, contact, reason."""
    notes: list[str] = field(default_factory=list)


def streets_of(graph: Any) -> tuple[Street, ...]:
    """Points every ``STREET_STEP_M`` along the ordinary streets of a road graph."""
    out: list[Street] = []
    for e in getattr(graph, "edges", ()) if graph is not None else ():
        if not e.for_vehicles or e.highway not in STREET_KINDS or e.bridge or e.tunnel:
            continue
        pts = [(float(x), float(y)) for x, y in e.points]
        for (ax, ay), (bx, by) in pairwise(pts):
            seg = math.hypot(bx - ax, by - ay)
            if seg <= 0.0:
                continue
            heading = math.degrees(math.atan2(-(bx - ax), by - ay)) % 360.0
            n = max(1, int(seg // STREET_STEP_M))
            for k in range(n):
                t = k / n
                out.append(
                    Street(
                        round(ax + t * (bx - ax), 1),
                        round(ay + t * (by - ay), 1),
                        round(heading, 1),
                        str(e.id),
                    )
                )
    out.sort(key=lambda s: (s.x, s.y, s.edge))
    return tuple(out)


class _Grid:
    def __init__(self, streets: Sequence[Street], cell: float = 100.0) -> None:
        self.cell = cell
        self.cells: dict[tuple[int, int], list[Street]] = {}
        for s in streets:
            self.cells.setdefault((int(s.x // cell), int(s.y // cell)), []).append(s)

    def near(self, x: float, y: float, reach: float = STREET_REACH_M) -> Street | None:
        c, r = self.cell, int(reach // self.cell) + 1
        cx, cy = int(x // c), int(y // c)
        best, dist = None, reach * reach
        for i in range(cx - r, cx + r + 1):
            for j in range(cy - r, cy + r + 1):
                for s in self.cells.get((i, j), ()):
                    d = (s.x - x) ** 2 + (s.y - y) ** 2
                    if d < dist or (
                        d == dist and best is not None and (s.x, s.y) < (best.x, best.y)
                    ):
                        best, dist = s, d
        return best

    def ring(self, x: float, y: float, lo: float, hi: float) -> list[Street]:
        c, r = self.cell, int(hi // self.cell) + 1
        cx, cy = int(x // c), int(y // c)
        out = []
        for i in range(cx - r, cx + r + 1):
            for j in range(cy - r, cy + r + 1):
                for s in self.cells.get((i, j), ()):
                    if lo <= math.hypot(s.x - x, s.y - y) <= hi:
                        out.append(s)
        out.sort(key=lambda s: (s.x, s.y, s.edge))
        return out


# ---- places --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Spot:
    """Where a story place is used: its marker on the street side and the way it faces."""

    place: Mapping[str, Any]
    x: float
    y: float
    heading: float

    @property
    def id(self) -> str:
        return str(self.place["id"])

    @property
    def kind(self) -> str:
        return str(self.place.get("kind") or "")

    @property
    def is_named(self) -> bool:
        return plain_name(self.place.get("name")) is not None

    def blank(self) -> tuple[str | None, str]:
        label = str(self.place.get("label") or self.place.get("kind") or "place").lower()
        return plain_name(self.place.get("name")), f"the {label}"


def _spot(place: Mapping[str, Any], grid: _Grid) -> _Spot | None:
    door = place.get("door")
    if door:
        dx, dy, h = float(door[0]), float(door[1]), float(door[2])
        a = math.radians(h)
        return _Spot(
            place,
            round(dx - DOOR_STEP_M * math.sin(a), 1),
            round(dy + DOOR_STEP_M * math.cos(a), 1),
            round(h % 360.0, 1),
        )
    px, py = (float(v) for v in place["position"][:2])
    s = grid.near(px, py)
    if s is None:
        return None
    face = (
        math.degrees(math.atan2(-(px - s.x), py - s.y)) % 360.0 if (px, py) != (s.x, s.y) else 0.0
    )
    return _Spot(place, s.x, s.y, round(face, 1))


def _street_fn(grid: _Grid) -> Any:
    from saearth.generate.story_reach import STREET_SEARCH_M

    def street(x: float, y: float) -> tuple[float, float] | None:
        s = grid.near(x, y, STREET_SEARCH_M)
        return (s.x, s.y) if s is not None else None

    return street


def _reachable_spot(s: _Spot, blockers: Any, grid: _Grid) -> _Spot | None:
    """The spot moved out of any building (towards its nearest street), turned so the
    contact standing beside the marker is clear of walls too; None: no clear spot."""
    if blockers is None:
        return s
    from saearth.generate.story_reach import PERSON_CLEAR_M
    from saearth.scm.storymissions import contact_spot

    def heading_at(x: float, y: float) -> float | None:
        for turn in (0.0, 180.0, 90.0, 270.0):
            h = (s.heading + turn) % 360.0
            px, py = contact_spot(x, y, h)
            if blockers.clear(px, py, 1.0):
                return h
        return None

    pt = blockers.reach(
        s.x, s.y, _street_fn(grid), PERSON_CLEAR_M, also=lambda x, y: heading_at(x, y) is not None
    )
    if pt is None:
        return None
    h = heading_at(pt[0], pt[1])
    if pt == (s.x, s.y) and h == s.heading:
        return s
    return _Spot(s.place, pt[0], pt[1], round(float(h or 0.0), 1))


def _reach_objectives(ctx: _Ctx, built: dict[str, Any]) -> dict[str, Any] | str:
    """Every objective point moved out of buildings (people and markers 1.5 m clear
    of walls; a car or van 2 m, one to be wrecked 3.5 m where there is room, so the
    player can get round it), and inside the playable map;
    a reason when one cannot be (the template is then skipped, so the chain stays whole)."""
    b = ctx.inputs.blockers
    if b is not None:
        from saearth.generate.story_reach import PERSON_CLEAR_M, VEHICLE_CLEAR_M

        street = _street_fn(ctx.grid)

        def fix(at: list[float], clearance: float, what: str) -> list[float] | str:
            pt = b.reach(float(at[0]), float(at[1]), street, clearance)
            if pt is None:
                return f"no spot clear of buildings near the {what} at ({at[0]:g}, {at[1]:g})"
            return [pt[0], pt[1]]

        for ob in built.get("objectives", ()):
            if "at" in ob:
                van = ob.get("type") == "defend" and "vehicle" in (ob.get("protect") or {})
                got = fix(ob["at"], VEHICLE_CLEAR_M if van else PERSON_CLEAR_M, ob["type"])
                if isinstance(got, str):
                    return got
                ob["at"] = got
            if isinstance(ob.get("vehicle"), dict) and "at" in ob["vehicle"]:
                want = VEHICLE_CLEAR_M if ob.get("type") == "destroy" else 2.0
                got = fix(ob["vehicle"]["at"], want, "car")
                if isinstance(got, str) and want > 2.0:
                    got = fix(ob["vehicle"]["at"], 2.0, "car")
                if isinstance(got, str):
                    return got
                ob["vehicle"]["at"] = got
            for field_name, label in (
                ("provokers_at", "gang member"),
                ("enemies_at", "enemy"),
                ("targets_at", "man in hiding"),
                ("points", "checkpoint"),
            ):
                if ob.get(field_name):
                    pts = []
                    for q in ob[field_name]:
                        got = fix(q, PERSON_CLEAR_M, label)
                        if isinstance(got, str):
                            return got
                        pts.append(got)
                    ob[field_name] = pts
        for pr in built.get("props", ()):
            got = fix(pr["at"], PERSON_CLEAR_M, "prop")
            if isinstance(got, str):
                return got
            pr["at"] = got
    half = ctx.inputs.half
    for ob in built.get("objectives", ()):
        pts = [ob["at"]] if "at" in ob else []
        if isinstance(ob.get("vehicle"), dict) and "at" in ob["vehicle"]:
            pts.append(ob["vehicle"]["at"])
        pts += list(ob.get("provokers_at") or ())
        pts += list(ob.get("enemies_at") or ())
        pts += list(ob.get("targets_at") or ())
        pts += list(ob.get("points") or ())
        if isinstance(ob.get("area"), dict):
            pts.append(ob["area"]["at"])
        for q in pts:
            if max(abs(float(q[0])), abs(float(q[1]))) > half:
                return f"a {ob['type']} point at ({q[0]:g}, {q[1]:g}) is outside the playable map"
    return built


MARKER_RADIUS_M = 1.5
"""The start marker's trigger (``scm.missions.MissionPlace.radius``)."""
END_MARGIN_M = 3.0
"""Own choice: a mission's last point stands at least the start marker's radius, its own
radius and this far from every contact's start marker of the story, so the player who
finishes there is not on a marker the moment the mission passes (validation C1: the
camp raid's delivery on its contact's marker started his next mission over the pass
screen)."""
END_POINT_TYPES = frozenset({"go_to", "deliver", "collect"})
"""The last objectives whose point is where the player stands when the mission ends."""


def _end_point(built: Mapping[str, Any]) -> tuple[dict[str, Any], str, float] | None:
    """(the objective, the field, its radius) where the mission ends on land: the last
    objective's point, or a land course's last checkpoint; None when it ends elsewhere."""
    obs = built.get("objectives") or ()
    if not obs:
        return None
    last = obs[-1]
    if last.get("type") in END_POINT_TYPES and "at" in last:
        return last, "at", float(last.get("radius", 4))
    if last.get("type") == "course" and last.get("points") and not last.get("on_water"):
        return last, "points", float(last.get("radius", 6))
    return None


def _clear_of_markers(ctx: _Ctx, built: dict[str, Any]) -> dict[str, Any]:
    """The mission's last point moved off every contact's start marker
    (``END_MARGIN_M``): to the nearest street point far enough from all of them, else
    the nearest clear point on rings round the marker; left where it is when there is
    none (never a reason to drop a mission)."""
    found = _end_point(built)
    if found is None or not ctx.markers:
        return built
    ob, field_name, radius = found
    at = ob["at"] if field_name == "at" else ob["points"][-1]
    px, py = float(at[0]), float(at[1])
    need = MARKER_RADIUS_M + radius + END_MARGIN_M

    def far(x: float, y: float) -> bool:
        return all(_dist((x, y), m) >= need for m in ctx.markers)

    if far(px, py):
        return built
    near = min(ctx.markers, key=lambda m: (_dist((px, py), m), m))
    options = [
        (s.x, s.y)
        for s in ctx.grid.ring(near[0], near[1], need, need + 40.0)
        if far(s.x, s.y) and ctx.clear(s.x, s.y) and ctx.inside(s.x, s.y)
    ]
    if not options:
        for r in (need + 0.1, need + 5.0, need + 10.0):
            for k in range(16):
                a = 2.0 * math.pi * k / 16
                x = round(near[0] + r * math.cos(a), 1)
                y = round(near[1] + r * math.sin(a), 1)
                if far(x, y) and ctx.clear(x, y) and ctx.inside(x, y):
                    options.append((x, y))
            if options:
                break
    if not options:
        return built
    got = min(options, key=lambda q: (_dist(q, (px, py)), q))
    new = [round(got[0], 1), round(got[1], 1)]
    if field_name == "at":
        ob["at"] = new
    else:
        ob["points"][-1] = new
    return built


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ---- the rule for money and time -----------------------------------------------------


def _rules() -> Mapping[str, Any]:
    rules: Mapping[str, Any] = templates()["rules"]
    return rules


def _money(metres: float, step: int, extra: int = 0) -> int:
    r = _rules()
    raw = (
        r["money_base"]
        + r["money_per_km"] * metres / 1000.0
        + r["money_per_mission_in_chain"] * step
    )
    q = int(r["money_step"])
    scale = float(r.get("money_scale", 1))
    return int(math.ceil((raw + extra) * scale / q) * q)


def _time(metres: float, speed: float | None = None, row: Mapping[str, Any] | None = None) -> int:
    """Seconds for a timed leg: road metres at the speed, times the difficulty row's
    factor, plus its margin (the data file's margin without a row)."""
    r = _rules()
    road = metres * float(r["road_factor"])
    factor = float(row["time_factor"]) if row else 1.0
    margin = float(row["margin_s"]) if row else float(r["margin_s"])
    t = road / float(speed or r["drive_speed_mps"]) * factor + margin
    return int(math.ceil(t / 10.0) * 10)


def _course_speed(
    vehicle: str, ground: str, row: Mapping[str, Any] | None = None, scale: float = 1.0
) -> float:
    """The average speed (m/s) a vehicle course's clock allows: between the first-time
    and the good speed of ``rules.course_speed_mps[vehicle][ground]`` by the row's
    ``course_pace`` (0 without a row), times ``scale`` (at most 1: a slower course)."""
    first, good = (float(v) for v in _rules()["course_speed_mps"][vehicle][ground])
    pace = min(1.0, max(0.0, float(row["course_pace"]) if row else 0.0))
    return (first + (good - first) * pace) * min(1.0, max(0.0, scale))


def _course_time(
    metres: float,
    vehicle: str,
    ground: str,
    row: Mapping[str, Any] | None = None,
    scale: float = 1.0,
    bends: int = 0,
) -> int:
    """Seconds on a vehicle course's clock: the metres ridden at ``_course_speed``, plus
    ``rules.course_bend.cost_s`` for each of its ``bends`` sharp bends (``_course_bends``:
    every rider slows for them, a good one too) beyond the ``free_per_km`` the course
    speeds already allow for, plus the row's margin (the data file's
    without a row), rounded up to 5 s. The margin is the row's whole ``margin_s`` on a
    course a good run takes ``course_margin_full_s`` or longer over, and that share of
    it on a shorter one, so a short course is not mostly margin (validation B4: 80 s for
    a 1,205 m boat race a good run takes in 48 s). The clock is never shorter than a good
    run's time (the good speed with the bends), whatever the row."""
    r = _rules()
    margin = float(row["margin_s"]) if row else float(r["margin_s"])
    good = float(r["course_speed_mps"][vehicle][ground][1]) * min(1.0, max(0.0, scale))
    full = float(r["course_margin_full_s"])
    bend = r["course_bend"]
    extra = max(0.0, int(bends) - float(bend["free_per_km"]) * metres / 1000.0)
    turns = extra * float(bend["cost_s"])
    margin *= min(1.0, (metres / max(good, 1e-6) + turns) / full)
    t = metres / _course_speed(vehicle, ground, row, scale) + turns + margin
    return int(math.ceil(t / 5.0 - 1e-9) * 5)


def _course_bends(points: Sequence[Sequence[float]]) -> int:
    """How many sharp bends a course has: places where its heading turns by at least
    ``rules.course_bend.angle_deg`` within ``window_m`` (the way before a point against
    the way after it, ``window_m`` / 2 each, sampled every ``step_m``); a run of such
    samples is one bend."""
    cfg = _rules()["course_bend"]
    angle, window, step = (float(cfg[k]) for k in ("angle_deg", "window_m", "step_m"))
    pts = [(float(p[0]), float(p[1])) for p in points]
    cum = [0.0]
    for a, b in pairwise(pts):
        cum.append(cum[-1] + _dist(a, b))
    if len(pts) < 3 or cum[-1] < window:
        return 0

    def at(d: float) -> tuple[float, float]:
        k = max(0, min(len(cum) - 2, bisect.bisect_right(cum, d) - 1))
        span = cum[k + 1] - cum[k]
        f = 0.0 if span <= 0.0 else (d - cum[k]) / span
        (ax, ay), (bx, by) = pts[k], pts[k + 1]
        return ax + (bx - ax) * f, ay + (by - ay) * f

    half = window / 2.0
    bends = 0
    inside = False
    d = half
    while d <= cum[-1] - half + 1e-9:
        (ax, ay), (bx, by), (cx, cy) = at(d - half), at(d), at(d + half)
        h1 = math.atan2(by - ay, bx - ax)
        h2 = math.atan2(cy - by, cx - bx)
        turn = abs(math.degrees((h2 - h1 + math.pi) % (2.0 * math.pi) - math.pi))
        sharp = turn >= angle
        if sharp and not inside:
            bends += 1
        inside = sharp
        d += step
    return bends


def _rows() -> list[Mapping[str, Any]]:
    rows: list[Mapping[str, Any]] = templates()["difficulty"]["rows"]
    return rows


def difficulty_row(n: int, planned: int) -> int:
    """The difficulty row of the n-th mission that is not an errand (0-based) in a
    story planned to have ``planned`` of them."""
    rows = len(_rows())
    return max(0, min(rows - 1, n * rows // max(1, planned)))


# ---- road courses --------------------------------------------------------------------


def _dijkstra(
    graph: Any, x: float, y: float, max_dist: float = 4500.0
) -> (
    tuple[
        str,
        dict[str, tuple[float, float]],
        dict[str, float],
        dict[str, tuple[str, tuple[tuple[float, float], ...]]],
    ]
    | None
):
    """Shortest road-graph paths on ordinary streets from the node nearest (x, y), out
    to ``max_dist`` metres of road: (that node, every node's place, the distance to each
    node reached, the way back from each). One-way streets are driven their way only, so
    a node can be reached without being a place to start from; every node of the graph
    has a place here for that reason."""
    if graph is None:
        return None
    adj: dict[str, list[tuple[float, str, tuple[tuple[float, float], ...]]]] = {}
    for e in graph.edges:
        if not e.for_vehicles or e.highway not in STREET_KINDS:
            continue
        pts = tuple((float(px), float(py)) for px, py in e.points)
        length = float(e.length)
        adj.setdefault(e.start, []).append((length, e.end, pts))
        if not e.oneway:
            adj.setdefault(e.end, []).append((length, e.start, tuple(reversed(pts))))
    if not adj:
        return None
    nodes = {n.id: (float(n.x), float(n.y)) for n in graph.nodes}
    starts = [nid for nid in sorted(nodes) if nid in adj]
    if not starts:
        return None
    first = min(starts, key=lambda n: _dist(nodes[n], (x, y)))
    if _dist(nodes[first], (x, y)) > 300.0:
        return None
    dist: dict[str, float] = {first: 0.0}
    back: dict[str, tuple[str, tuple[tuple[float, float], ...]]] = {}
    heap: list[tuple[float, str]] = [(0.0, first)]
    while heap:
        d, n = heapq.heappop(heap)
        if d > dist.get(n, math.inf) or d > max_dist:
            continue
        for length, m, pts in sorted(adj.get(n, ()), key=lambda t: (t[1], t[0])):
            nd = d + length
            if nd < dist.get(m, math.inf):
                dist[m] = nd
                back[m] = (n, pts)
                heapq.heappush(heap, (nd, m))
    return first, nodes, dist, back


def _reconstruct(
    first: str,
    end: str,
    back: Mapping[str, tuple[str, tuple[tuple[float, float], ...]]],
) -> list[tuple[float, float]]:
    legs: list[tuple[tuple[float, float], ...]] = []
    n = end
    while n != first:
        n, pts = back[n][0], back[n][1]
        legs.append(pts)
    path: list[tuple[float, float]] = []
    for pts in reversed(legs):
        path.extend(pts[1:] if path else pts)
    return path


def _course(graph: Any, x: float, y: float, key: str) -> list[tuple[float, float]] | None:
    """A point-to-point course on ordinary streets from the node nearest (x, y): the
    shortest path to a node 1.2 to 4 km of road away, the one nearest 2.4 km among a
    few, chosen by hash. One-way streets are driven their way only."""
    solved = _dijkstra(graph, x, y, 4000.0)
    if solved is None:
        return None
    first, _, dist, back = solved
    ends = sorted(
        (n for n, d in dist.items() if 1200.0 <= d <= 4000.0),
        key=lambda n: (abs(dist[n] - 2400.0), n),
    )[:5]
    if not ends:
        return None
    return _reconstruct(first, _pick(ends, key, "end"), back)


def _course_to_place(
    ctx: _Ctx, home: _Spot, x: float, y: float, key: str
) -> tuple[list[tuple[float, float]], _Spot | None] | None:
    """A road course from near ``home`` to a real story place 1.2 to 4.5 km of road
    away (preferring unvisited named landmarks in unvisited districts/quadrants),
    falling back to a plain road course when no story place is road-reachable."""
    solved = _dijkstra(ctx.inputs.graph, x, y, 4500.0)
    if solved is None:
        return None
    first, nodes, dist, back = solved
    reachable_nodes = [n for n, d in dist.items() if 1200.0 <= d <= 4500.0 and n in nodes]
    if not reachable_nodes:
        return None
    candidates: list[tuple[tuple[bool, bool, bool, bool, float, str], _Spot, str]] = []
    for pid in sorted(ctx.spots):
        spot = ctx.spots[pid]
        if pid == home.id:
            continue
        best_node = min(
            reachable_nodes,
            key=lambda n: (_dist(nodes[n], (spot.x, spot.y)), n),
        )
        if _dist(nodes[best_node], (spot.x, spot.y)) > 220.0:
            continue
        did = ctx.district_id(spot.x, spot.y)
        rank = (
            spot.id in ctx.used_places,
            not spot.is_named,
            bool(did and did in ctx.used_districts),
            ctx.quadrant(spot.x, spot.y) in ctx.used_quadrants,
            abs(dist[best_node] - 2600.0),
            spot.id,
        )
        candidates.append((rank, spot, best_node))
    if candidates:
        candidates.sort(key=lambda item: item[0])
        top = candidates[:4]
        _, spot, node = _pick(top, key, "race_dest")
        return _reconstruct(first, node, back), spot
    ends = sorted(
        (n for n, d in dist.items() if 1200.0 <= d <= 4000.0),
        key=lambda n: (abs(dist[n] - 2400.0), n),
    )[:5]
    if not ends:
        return None
    return _reconstruct(first, _pick(ends, key, "end"), back), None


def _along(path: Sequence[tuple[float, float]], every: float) -> list[tuple[float, float]]:
    """Points every ``every`` metres along a path, and its end."""
    out: list[tuple[float, float]] = []
    left = every
    for (ax, ay), (bx, by) in pairwise(path):
        seg = math.hypot(bx - ax, by - ay)
        pos = 0.0
        while seg - pos >= left:
            pos += left
            t = pos / seg
            out.append((round(ax + t * (bx - ax), 1), round(ay + t * (by - ay), 1)))
            left = every
        left -= seg - pos
    end = (round(path[-1][0], 1), round(path[-1][1], 1))
    if not out or _dist(out[-1], end) > every / 3.0:
        out.append(end)
    else:
        out[-1] = end
    return out


def _length(path: Sequence[tuple[float, float]]) -> float:
    return sum(_dist(a, b) for a, b in pairwise(path))


# ---- context & exploration -----------------------------------------------------------


@dataclass
class _Ctx:
    inputs: StoryInputs
    grid: _Grid
    spots: dict[str, _Spot]
    used_places: set[str] = field(default_factory=set)
    used_zones: set[str] = field(default_factory=set)
    used_districts: set[str] = field(default_factory=set)
    used_quadrants: set[tuple[bool, bool]] = field(default_factory=set)
    thugs: tuple[int, ...] = ()
    row: Mapping[str, Any] = field(default_factory=dict)
    """The difficulty row of the mission being made (``difficulty_row``)."""
    row_idx: int = 0
    """0-based index of ``row`` in ``difficulty.rows``."""
    used_terrain: set[str] = field(default_factory=set)
    """Terrain features (``story_terrain`` ids) a mission has used: the next takes
    another where there is one."""
    markers: tuple[tuple[float, float], ...] = ()
    """The start markers of the story's contacts: no mission ends on one
    (``_clear_of_markers``)."""

    def terrain(self, kind: str) -> list[Mapping[str, Any]]:
        """The map's terrain features of a kind (``story_terrain.KINDS``), by id."""
        doc = self.inputs.terrain or {}
        found: list[Mapping[str, Any]] = list(doc.get("features", {}).get(kind, ()))
        return sorted(found, key=lambda f: str(f["id"]))

    def rule(self, name: str) -> Any:
        """A number of the difficulty row (the first row's without one)."""
        return self.row.get(name, _rows()[0][name])

    def clear(self, x: float, y: float, clearance: float | None = None) -> bool:
        """No building at or near (x, y) (always, with no footprints given)."""
        from saearth.generate.story_reach import PERSON_CLEAR_M

        b = self.inputs.blockers
        return b is None or bool(b.clear(x, y, PERSON_CLEAR_M if clearance is None else clearance))

    def inside(self, x: float, y: float) -> bool:
        """(x, y) is inside the playable map."""
        return max(abs(x), abs(y)) <= self.inputs.half

    def snapshot(self) -> tuple[set[str], ...]:
        """What a mission being made marks as used, to put back when it cannot be made."""
        return (
            set(self.used_places),
            set(self.used_zones),
            set(self.used_districts),
            set(self.used_terrain),
        )

    def restore(self, kept: tuple[set[str], ...], quadrants: set[tuple[bool, bool]]) -> None:
        self.used_places, self.used_zones, self.used_districts, self.used_terrain = (
            set(k) for k in kept
        )
        self.used_quadrants = set(quadrants)

    def quadrant(self, x: float, y: float) -> tuple[bool, bool]:
        sx, sy = self.inputs.start
        return (x >= sx, y >= sy)

    def zone_at(self, x: float, y: float) -> Zone | None:
        for z in sorted(self.inputs.zones, key=lambda z: (_area(z.box), z.id)):
            if z.holds(x, y):
                return z
        return None

    def district_id(self, x: float, y: float) -> str | None:
        z = self.zone_at(x, y)
        return z.district if z is not None else None

    def district(self, x: float, y: float) -> tuple[str | None, str]:
        z = self.zone_at(x, y)
        if z is not None:
            return plain_name(z.name), "this side of town"
        return None, "this side of town"

    def mark_visited(self, spot: _Spot) -> None:
        self.used_places.add(spot.id)
        did = self.district_id(spot.x, spot.y)
        if did:
            self.used_districts.add(did)
        self.used_quadrants.add(self.quadrant(spot.x, spot.y))


def _area(box: tuple[float, float, float, float]) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _lines(t: Mapping[str, Any], what: str, key: str) -> str:
    return str(_pick(t["lines"][what], key, what))


def _others(
    ctx: _Ctx,
    home: _Spot,
    lo: float,
    hi: float,
    hosts: frozenset[str] | None = None,
    exclude: frozenset[str] = frozenset(),
) -> list[_Spot]:
    """Story places lo to hi metres from ``home`` (with one of ``hosts``), ranked to
    push map exploration: unvisited places first, real named landmarks over unnamed
    footprints, unvisited districts, then unvisited map quadrants."""
    found: list[_Spot] = []
    for pid in sorted(ctx.spots):
        s = ctx.spots[pid]
        if pid == home.id or pid in exclude:
            continue
        if hosts is not None and not hosts & set(s.place.get("hosts", ())):
            continue
        if lo <= _dist((s.x, s.y), (home.x, home.y)) <= hi:
            found.append(s)
    if not found:
        return []

    def priority(s: _Spot) -> tuple[bool, bool, bool, bool]:
        did = ctx.district_id(s.x, s.y)
        return (
            s.id in ctx.used_places,
            not s.is_named,
            bool(did and did in ctx.used_districts),
            ctx.quadrant(s.x, s.y) in ctx.used_quadrants,
        )

    found.sort(key=lambda s: (priority(s), s.id))
    best = priority(found[0])
    top = [s for s in found if priority(s) == best]
    if len(top) < 3 and len(found) > len(top):
        # Keep up to 4 candidates from the best exploration tiers so story numbers and
        # remakes can vary without jumping to already-used places when fresh ones exist.
        fresh = [s for s in found if s.id not in ctx.used_places]
        pool = fresh or found
        return pool[: max(4, len(top))]
    return top


# ---- the templates -------------------------------------------------------------------


def _delivery(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    firsts = _others(ctx, home, 300.0, 3000.0)
    if not firsts:
        return "no other story place 300 m to 3 km away"
    a = _pick(firsts, key, "a")
    seconds = _others(ctx, a, 300.0, 3500.0, exclude=frozenset({home.id, a.id}))
    if not seconds:
        return "no second story place 300 m to 3.5 km from the first"
    b = _pick(seconds, key, "b")
    ctx.mark_visited(a)
    ctx.mark_visited(b)
    fills = {**blanks, "place": a.blank(), "place2": b.blank()}
    metres = _dist((home.x, home.y), (a.x, a.y)) + _dist((a.x, a.y), (b.x, b.y))
    collect_ob: dict[str, Any] = {
        "type": "collect",
        "at": [a.x, a.y],
        "pickup_model": PICKUP_PACKAGE,
        "text": fill(_place_line(a.kind, "collect", t["lines"]["collect"], key), fills),
    }
    if ctx.row_idx >= 2:
        collect_ob["wanted"] = 1 if ctx.row_idx < 4 else 2
    return {
        "time_limit_s": _time(metres, row=ctx.row or _rows()[0]),
        "reward": {"money": _money(metres, step)},
        "fail": ["time_out"],
        "objectives": [
            collect_ob,
            {
                "type": "deliver",
                "at": [b.x, b.y],
                "radius": 5,
                "in_vehicle": True,
                "text": fill(_place_line(b.kind, "deliver", t["lines"]["deliver"], key), fills),
            },
        ],
        "_blanks": fills,
    }


def _heat(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    firsts = _others(ctx, home, 300.0, 3000.0)
    if not firsts:
        return "no other story place 300 m to 3 km away"
    a = _pick(firsts, key, "a")
    seconds = _others(ctx, a, 300.0, 3500.0, exclude=frozenset({home.id, a.id}))
    b = _pick(seconds, key, "b") if seconds else home
    ctx.mark_visited(a)
    if b.id != home.id:
        ctx.mark_visited(b)
    fills = {**blanks, "place": a.blank(), "place2": b.blank()}
    metres = _dist((home.x, home.y), (a.x, a.y)) + _dist((a.x, a.y), (b.x, b.y))
    return {
        "reward": {"money": _money(metres, step, 250)},
        "objectives": [
            {
                "type": "collect",
                "at": [a.x, a.y],
                "pickup_model": PICKUP_PACKAGE,
                "wanted": int(ctx.rule("wanted")),
                "text": fill(_place_line(a.kind, "collect", t["lines"]["collect"], key), fills),
            },
            {"type": "lose_wanted", "text": fill(_lines(t, "lose_wanted", key), fills)},
            {
                "type": "deliver",
                "at": [b.x, b.y],
                "radius": 5,
                "text": fill(_lines(t, "deliver", key), fills),
            },
        ],
        "_blanks": fills,
    }


def _sabotage(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    """Wreck 2 or 3 rival stash vehicles parked near real landmarks across town."""
    if not ctx.inputs.streets:
        return "no street data for rival vehicles"
    want = int(ctx.rule("destroy_count"))
    targets: list[tuple[Street, _Spot | None]] = []
    chosen_ids: set[str] = {home.id}
    for idx in range(want):
        pool = _others(ctx, home, 250.0, 3500.0, exclude=frozenset(chosen_ids))
        placed: tuple[Street, _Spot | None] | None = None
        if pool:
            spot = _pick(pool, key, f"sab_{idx}")
            st = ctx.grid.near(spot.x, spot.y, 120.0)
            if st is not None and all(_dist((st.x, st.y), (q.x, q.y)) >= 200.0 for q, _ in targets):
                placed = (st, spot)
                chosen_ids.add(spot.id)
        if placed is None:
            ring = [
                s
                for s in ctx.grid.ring(home.x, home.y, 250.0, 2200.0)
                if all(_dist((s.x, s.y), (q.x, q.y)) >= 250.0 for q, _ in targets)
            ]
            if not ring:
                break
            placed = (_pick(ring, key, f"sab_st_{idx}"), None)
        targets.append(placed)
    if len(targets) < 2:
        return "fewer than two spread-out street spots for rival vehicles"
    obs: list[dict[str, Any]] = []
    metres, last = 0.0, (home.x, home.y)
    first_place = home.blank()
    for k, (st, spot) in enumerate(targets, start=1):
        metres += _dist(last, (st.x, st.y))
        last = (st.x, st.y)
        if spot is not None:
            ctx.mark_visited(spot)
            p_blank = spot.blank()
            if k == 1:
                first_place = p_blank
            line = (
                _place_line(spot.kind, "sabotage", t["lines"]["destroy"], f"{key}:{k}")
                if k == 1
                else _lines(t, "destroy_next", f"{key}:{k}")
            )
        else:
            p_blank = ctx.district(st.x, st.y)
            line = _lines(t, "destroy" if k == 1 else "destroy_next", f"{key}:{k}")
        fills_k = {**blanks, "place": p_blank, "district": ctx.district(st.x, st.y)}
        ob: dict[str, Any] = {
            "type": "destroy",
            "vehicle": {
                "model": _pick(SABOTAGE_VEHICLES, key, f"veh_{k}"),
                "at": [st.x, st.y],
                "heading": st.heading,
            },
            "wanted": min(k, int(ctx.rule("wanted"))),
            "pay": 150 * k,
            "text": fill(line, fills_k),
        }
        obs.append(ob)
    fills = {**blanks, "place": first_place}
    if ctx.row_idx >= 2:
        obs.append({"type": "lose_wanted", "text": fill(_lines(t, "lose_wanted", key), fills)})
    return {
        "reward": {"money": _money(metres, step, 350)},
        "objectives": obs,
        "_blanks": fills,
    }


def _ambush(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    """Routine pickup that turns into a double-cross shootout at a real landmark."""
    firsts = _others(ctx, home, 300.0, 3000.0)
    if not firsts:
        return "no other story place 300 m to 3 km away"
    a = _pick(firsts, key, "a")
    ctx.mark_visited(a)
    fills = {**blanks, "place": a.blank(), "district": ctx.district(a.x, a.y)}
    metres = _dist((home.x, home.y), (a.x, a.y))
    count = int(ctx.rule("ambush_count"))
    # Prefer clear street points 25..55 m around the landmark so ambushers charge in
    # cleanly instead of spawning inside nearby buildings.
    ring = [s for s in ctx.grid.ring(a.x, a.y, 20.0, 55.0) if ctx.clear(s.x, s.y)]
    enemies_at: list[list[float]] = []
    for s in sorted(ring, key=lambda s: (_hash(key, "amb", s.x, s.y), s.x, s.y)):
        if all(_dist((s.x, s.y), (q[0], q[1])) >= 6.0 for q in enemies_at):
            enemies_at.append([s.x, s.y])
        if len(enemies_at) == count:
            break
    # These encounters include a place-specific line naming the Ballas.
    from saearth.generate.gangs import gang_by_key

    ballas = gang_by_key("ballas")
    ambush_ob: dict[str, Any] = {
        "type": "ambush",
        "at": [a.x, a.y],
        "radius": 45,
        "enemies": {
            "model": _pick(ballas.ped_models if ballas else ctx.thugs, key, "amb_enemy"),
            "count": count,
            "weapon": str(ctx.rule("weapon")),
        },
        "text": fill(_place_line(a.kind, "ambush", t["lines"]["ambush"], key), fills),
    }
    if len(enemies_at) >= min(3, count):
        ambush_ob["enemies_at"] = enemies_at
    obs: list[dict[str, Any]] = [
        {
            "type": "collect",
            "at": [a.x, a.y],
            "pickup_model": PICKUP_PACKAGE,
            "text": fill(_lines(t, "collect", key), fills),
        },
        ambush_ob,
    ]
    if ctx.row_idx >= 3:
        ambush_ob["wanted"] = 2
        obs.append({"type": "lose_wanted", "text": fill(_lines(t, "lose_wanted", key), fills)})
    return {
        "reward": {"money": _money(metres, step, 350)},
        "objectives": obs,
        "_blanks": fills,
    }


def _tour(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    """Three-stop timed cross-town shakedown hitting distinct landmarks across the map."""
    stops: list[_Spot] = []
    excluded: set[str] = {home.id}
    origin = home
    for idx in range(3):
        pool = _others(ctx, origin, 350.0, 4200.0, exclude=frozenset(excluded))
        if not pool:
            return "fewer than three other story places for a cross-town tour"
        pick = _pick(pool, key, f"stop_{idx}")
        stops.append(pick)
        excluded.add(pick.id)
        ctx.mark_visited(pick)
        origin = pick
    metres, last = 0.0, (home.x, home.y)
    obs: list[dict[str, Any]] = []
    slot_names = ("stop1", "stop2", "stop3")
    for k, spot in enumerate(stops, start=1):
        metres += _dist(last, (spot.x, spot.y))
        last = (spot.x, spot.y)
        fills_k = {**blanks, "place": spot.blank(), "district": ctx.district(spot.x, spot.y)}
        line = (
            _place_line(spot.kind, "tour", t["lines"][slot_names[k - 1]], f"{key}:{k}")
            if k in (1, 3)
            else _lines(t, slot_names[k - 1], f"{key}:{k}")
        )
        ob: dict[str, Any] = {
            "type": "collect",
            "at": [spot.x, spot.y],
            "pickup_model": PICKUP_PACKAGE,
            "pay": 150 * k,
            "text": fill(line, fills_k),
        }
        if k == 3 and ctx.row_idx >= 2:
            ob["wanted"] = 2
        obs.append(ob)
    fills = {**blanks, "place": stops[0].blank(), "place2": stops[-1].blank()}
    return {
        "time_limit_s": _time(metres, row=ctx.row or _rows()[0]) + 30,
        "reward": {"money": _money(metres, step, 300)},
        "fail": ["time_out"],
        "objectives": obs,
        "_blanks": fills,
    }


def _chase(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    ring = ctx.grid.ring(home.x, home.y, 150.0, 800.0)
    if not ring:
        return "no street 150 to 800 m from the contact"
    named_ring = [s for s in ring if ctx.district(s.x, s.y)[0] is not None]
    s = _pick(named_ring or ring, key, "street")
    tier_idx = max(0, min(len(CHASE_TIERS) - 1, int(ctx.rule("chase_tier"))))
    fills = {**blanks, "district": ctx.district(s.x, s.y)}
    return {
        "reward": {"money": _money(_dist((home.x, home.y), (s.x, s.y)), step, 300)},
        "objectives": [
            {
                "type": "chase",
                "vehicle": {
                    "model": _pick(CHASE_TIERS[tier_idx], key, "car"),
                    "at": [s.x, s.y],
                    "heading": s.heading,
                },
                "driver": _pick(ctx.thugs, key, "driver"),
                "speed": int(ctx.rule("chase_speed")),
                "escape_m": int(ctx.rule("escape_m")),
                "text": fill(_lines(t, "chase", key), fills),
            },
        ],
        "_blanks": fills,
    }


def _defend(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    yards = _others(ctx, home, 200.0, 3500.0, OPEN_GROUND_HOSTS)
    if not yards:
        return "no story place with open ground 200 m to 3.5 km away"
    a = _pick(yards, key, "yard")
    ctx.mark_visited(a)
    fills = {**blanks, "place": a.blank(), "district": ctx.district(a.x, a.y)}
    variant = _pick(t.get("variants", ["hold"]), key, "variant")
    ob: dict[str, Any] = {
        "type": "defend",
        "at": [a.x, a.y],
        "seconds": int(ctx.rule("defend_s")),
        "radius": 20,
        "attackers": {
            "model": _pick(ctx.thugs, key, "attacker"),
            "count": int(ctx.rule("attackers")),
            "weapon": str(ctx.rule("weapon")),
        },
        "text": fill(_place_line(a.kind, "defend", t["lines"]["defend"], key), fills),
    }
    if variant == "ped":
        ob["protect"] = {"ped": _pick(PROTECT_PEDS, key, "ped")}
    elif variant == "vehicle":
        ob["protect"] = {
            "vehicle": {"model": _pick(PROTECT_VANS, key, "van"), "heading": a.heading}
        }
    return {
        "reward": {"money": _money(_dist((home.x, home.y), (a.x, a.y)), step, 400)},
        "objectives": [ob],
        "_blanks": fills,
    }


def _visible(ctx: _Ctx, z: Zone, x: float, y: float) -> bool:
    """The zone the game shows at (x, y) is ``z``: the smallest box holding the point
    (then by id), as ``storymissions.zone_finder`` and the game pick it."""
    holding = [w for w in ctx.inputs.zones if w.holds(x, y)]
    return bool(holding) and min(holding, key=lambda w: (_area(w.box), w.id)).id == z.id


def _pick_takeover_zone(
    ctx: _Ctx, home: _Spot, max_dist: float, key: str, *, ballas_only: bool = False
) -> tuple[Zone, Street, list[Street]] | str:
    held = [
        z
        for z in ctx.inputs.zones
        if z.gang in ("ballas", "vagos")
        and (not ballas_only or z.gang == "ballas")
        and z.strength > 0
        and z.id not in ctx.used_zones
        and _dist(z.centre, (home.x, home.y)) <= max_dist
    ]
    if not held:
        return f"no zone held by Ballas or Vagos within {max_dist / 1000.0:g} km"
    held.sort(key=lambda z: (_dist(z.centre, (home.x, home.y)), z.id))
    usable = []
    for z in held:
        x1, y1, x2, y2 = z.box
        cx, cy = z.centre
        reach = math.hypot(x2 - x1, y2 - y1) / 2.0
        # Inside the playable map too: a zone box can reach past it, and a mission with
        # a point outside is refused whole (``_reach_objectives``).
        pts = [
            s
            for s in ctx.grid.ring(cx, cy, 0.0, reach)
            if z.holds(s.x, s.y)
            and _visible(ctx, z, s.x, s.y)
            and ctx.clear(s.x, s.y)
            and ctx.inside(s.x, s.y)
        ]
        if len(pts) < 3 and not ctx.inputs.streets:
            # A map with no streets known (no road data): points across the box.
            pts = [
                Street(round(x1 + i * 25.0, 1), round(y1 + j * 25.0, 1), 0.0, "box")
                for i in range(1, int((x2 - x1) // 25.0))
                for j in range(1, int((y2 - y1) // 25.0))
                if _visible(ctx, z, x1 + i * 25.0, y1 + j * 25.0)
                and ctx.clear(x1 + i * 25.0, y1 + j * 25.0)
                and ctx.inside(x1 + i * 25.0, y1 + j * 25.0)
            ]
        if len(pts) < 3:
            continue
        pts.sort(key=lambda s: (_dist((s.x, s.y), (cx, cy)), s.x, s.y))
        at = pts[0]
        group: list[Street] = []
        for s in sorted(pts[1:], key=lambda s: (_dist((s.x, s.y), (at.x, at.y)), s.x, s.y)):
            if all(_dist((s.x, s.y), (q.x, q.y)) >= 8.0 for q in group):
                group.append(s)
            if len(group) == 6:
                break
        if len(group) >= 3:
            usable.append((z, at, group))
        if len(usable) == 3:
            break
    if not usable:
        return (
            f"no zone held by Ballas or Vagos within {max_dist / 1000.0:g} km "
            "with three street points inside it"
        )
    chosen: tuple[Zone, Street, list[Street]] = _pick(usable, key, "zone")
    return chosen


def _takeover(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    """One zone box: the start of the fight and the gang members who provoke it are
    street points where the map shows that box (not a box nested inside it), so the
    mission, its enemies and the stock war are all about the same box."""
    picked = _pick_takeover_zone(ctx, home, 2000.0, key)
    if isinstance(picked, str):
        return picked
    z, at, group = picked
    ctx.used_zones.add(z.id)
    ctx.used_districts.add(z.district)
    ctx.used_quadrants.add(ctx.quadrant(at.x, at.y))
    rival = "Vagos" if z.gang == "vagos" else "Ballas"
    fills = {
        **blanks,
        "district": (plain_name(z.name), "the neighborhood"),
        "rival": (rival, rival),
    }
    n_prov = max(3, int(ctx.rule("provokers")))
    return {
        "reward": {"money": _money(_dist((home.x, home.y), (at.x, at.y)), step, 500)},
        "objectives": [
            {
                "type": "take_over_zone",
                "at": [at.x, at.y],
                "gang": z.gang,
                "strength": max(5, min(100, z.strength)),
                "provokers": len(group[:n_prov]),
                "provokers_at": [[q.x, q.y] for q in group[:n_prov]],
                "text": fill(_lines(t, "take_over_zone", key), fills),
            },
        ],
        "_blanks": fills,
    }


def _race(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    s = ctx.grid.near(home.x, home.y, 300.0)
    if s is None:
        return "no street within 300 m of the contact"
    found = _course_to_place(ctx, home, s.x, s.y, key)
    if found is None:
        return "no road course of 1.2 to 4.5 km from the contact"
    path, dest = found
    if dest is not None:
        ctx.mark_visited(dest)
    length = _length(path)
    every = max(250.0, length / 13.0)
    points = _along(path, every)
    while len(points) > 14:
        every *= 1.15
        points = _along(path, every)
    head = (round(path[0][0], 1), round(path[0][1], 1))
    end_pt = points[-1]
    dest_blank = dest.blank() if dest is not None else ctx.district(end_pt[0], end_pt[1])
    fills = {**blanks, "place2": dest_blank}
    obs: list[dict[str, Any]] = [
        {
            "type": "go_to",
            "at": [head[0], head[1]],
            "radius": 8,
            "in_vehicle": True,
            "text": fill(_lines(t, "start", key), fills),
        },
    ]
    total = len(points)
    cp_pool = t["lines"]["checkpoint"]
    late_pool = t["lines"]["checkpoint_late"]
    cp_off = _hash(key, "cp") % len(cp_pool)
    late_off = _hash(key, "cpl") % len(late_pool)
    for k, (x, y) in enumerate(points):
        last = k == total - 1
        cp_fills = {**fills, "district": ctx.district(x, y)}
        if last:
            line = (
                _place_line(dest.kind, "race_finish", t["lines"]["finish"], key)
                if dest is not None
                else _lines(t, "finish", key)
            )
        elif k >= max(1, total - 3):
            line = str(late_pool[(late_off + k) % len(late_pool)])
        else:
            line = str(cp_pool[(cp_off + k) % len(cp_pool)])
        obs.append(
            {
                "type": "deliver" if last else "go_to",
                "at": [x, y],
                "radius": 8,
                "in_vehicle": True,
                "text": fill(line, cp_fills),
            }
        )
    to_start = _dist((home.x, home.y), head)
    rules = _rules()
    row = ctx.row or _rows()[0]
    limit = (
        _time(to_start, row=row)
        + _time(length / float(rules["road_factor"]), rules["race_speed_mps"], row)
        + int(rules["car_margin_s"])
    )
    return {
        "time_limit_s": limit,
        "reward": {"money": _money(length, step, 350)},
        "fail": ["time_out"],
        "objectives": obs,
        "_blanks": fills,
    }


def _dealing(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    districts: dict[str, list[Zone]] = {}
    for z in ctx.inputs.zones:
        if z.kind in ("residential", "downtown", "campus", "industrial"):
            districts.setdefault(z.district, []).append(z)
    options = []
    for did in sorted(districts):
        boxes = districts[did]
        near = min(_dist(z.centre, (home.x, home.y)) for z in boxes)
        if near > 2000.0:
            continue
        pts = []
        for z in sorted(boxes, key=lambda z: z.id):
            x1, y1, x2, y2 = z.box
            for s in ctx.grid.ring((x1 + x2) / 2, (y1 + y2) / 2, 0.0, max(x2 - x1, y2 - y1)):
                if z.holds(s.x, s.y):
                    pts.append(s)
        drops: list[Street] = []
        for s in sorted(set(pts), key=lambda s: (_hash(key, did, s.x, s.y), s.x, s.y)):
            if all(_dist((s.x, s.y), (d.x, d.y)) >= 150.0 for d in drops):
                drops.append(s)
            if len(drops) == max(3, int(ctx.rule("drops"))):
                break
        if len(drops) >= 3:
            options.append((did in ctx.used_districts, did, boxes, drops))
    if not options:
        return "no district within 2 km with three street points 150 m apart"
    options.sort(key=lambda o: (o[0], o[1]))
    fresh = [o for o in options if not o[0]]
    _, did, boxes, drops = _pick(fresh or options, key, "district")
    ctx.used_districts.add(did)
    name = next(
        (plain_name(z.name) for z in sorted(boxes, key=lambda z: z.id) if plain_name(z.name)), None
    )
    fills = {**blanks, "place": home.blank(), "district": (name, "the neighborhood")}
    obs: list[dict[str, Any]] = [
        {
            "type": "collect",
            "at": [home.x, home.y],
            "pickup_model": PICKUP_PACKAGE,
            "text": fill(_lines(t, "collect", key), fills),
        },
    ]
    metres, last = 0.0, (home.x, home.y)
    drop_pool = t["lines"]["drop"]
    drop_off = _hash(key, "drop") % len(drop_pool)
    for k, d in enumerate(drops, start=1):
        metres += _dist(last, (d.x, d.y))
        last = (d.x, d.y)
        obs.append(
            {
                "type": "go_to",
                "at": [d.x, d.y],
                "radius": 4,
                "wanted": min(k, 4),
                "pay": 100 * k,
                "text": fill(str(drop_pool[(drop_off + k - 1) % len(drop_pool)]), fills),
            }
        )
    obs.append({"type": "lose_wanted", "text": fill(_lines(t, "lose_wanted", key), fills)})
    return {"reward": {"money": _money(metres, step)}, "objectives": obs, "_blanks": fills}


def _finale(
    ctx: _Ctx, home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    """Multi-stage story climax on the final contact's last mission: hit a rival war
    wagon or crew at a landmark, take a final rival zone (or hold a stronghold), then
    return to the final contact."""
    from saearth.generate.gangs import gang_by_key

    ballas = gang_by_key("ballas")
    if ballas is None or not ballas.ped_models:
        return "no Ballas models for the finale"
    fin = templates()["finale"]
    lines = fin["lines"]
    obs: list[dict[str, Any]] = []
    metres, last = 0.0, (home.x, home.y)
    fills = dict(blanks)
    other = _others(ctx, home, 300.0, 3500.0)
    target = _pick(other, key, "fin_a") if other else None
    if target is not None:
        ctx.mark_visited(target)
        fills["place"] = target.blank()
        st = ctx.grid.near(target.x, target.y, 120.0)
        if st is not None:
            metres += _dist(last, (st.x, st.y))
            last = (st.x, st.y)
            obs.append(
                {
                    "type": "destroy",
                    "vehicle": {
                        "model": _pick(SABOTAGE_VEHICLES, key, "fin_veh"),
                        "at": [st.x, st.y],
                        "heading": st.heading,
                    },
                    "wanted": 2,
                    "pay": 500,
                    "text": fill(str(_pick(lines["destroy"], key, "d")), fills),
                }
            )
        metres += _dist(last, (target.x, target.y))
        last = (target.x, target.y)
        obs.append(
            {
                "type": "ambush",
                "at": [target.x, target.y],
                "radius": 45,
                "enemies": {
                    "model": _pick(ballas.ped_models, key, "fin_thug"),
                    "count": int(ctx.rule("ambush_count")),
                    "weapon": str(ctx.rule("weapon")),
                },
                "pay": 500,
                "text": fill(str(_pick(lines["ambush"], key, "a")), fills),
            }
        )
    zone_pick = _pick_takeover_zone(ctx, home, 3000.0, key, ballas_only=True)
    if not isinstance(zone_pick, str):
        z, at, group = zone_pick
        ctx.used_zones.add(z.id)
        fills["district"] = (plain_name(z.name), "the last rival block")
        metres += _dist(last, (at.x, at.y))
        last = (at.x, at.y)
        n_prov = max(3, int(ctx.rule("provokers")))
        obs.append(
            {
                "type": "take_over_zone",
                "at": [at.x, at.y],
                "gang": z.gang,
                "strength": max(5, min(100, z.strength)),
                "provokers": len(group[:n_prov]),
                "provokers_at": [[q.x, q.y] for q in group[:n_prov]],
                "text": fill(str(_pick(lines["takeover"], key, "tk")), fills),
            }
        )
    else:
        yards = _others(ctx, home, 200.0, 3500.0, OPEN_GROUND_HOSTS)
        if not yards:
            # The last contact can be at one corner of town. Try the whole map.
            yards = _others(ctx, home, 200.0, 3 * ctx.inputs.half, OPEN_GROUND_HOSTS)
        if yards:
            yard = _pick(yards, key, "fin_yard")
            fills_y = {**fills, "place": yard.blank()}
            metres += _dist(last, (yard.x, yard.y))
            last = (yard.x, yard.y)
            obs.append(
                {
                    "type": "defend",
                    "at": [yard.x, yard.y],
                    "seconds": int(ctx.rule("defend_s")),
                    "radius": 20,
                    "attackers": {
                        "model": _pick(ballas.ped_models, key, "fin_def"),
                        "count": int(ctx.rule("attackers")),
                        "weapon": str(ctx.rule("weapon")),
                    },
                    "text": fill(str(_pick(lines["defend"], key, "df")), fills_y),
                }
            )
    if len(obs) < 2:
        missing = []
        if target is None:
            missing.append("no story place 300 m to 3.5 km from the last contact")
        if isinstance(zone_pick, str):
            missing.append(zone_pick.replace("Ballas or Vagos", "Ballas") + ", and no yard to hold")
        return "it needs two of its stages and the map gives fewer (" + "; ".join(missing) + ")"
    if any(ob.get("wanted") for ob in obs):
        obs.append(
            {
                "type": "lose_wanted",
                "text": fill(str(_pick(lines["lose_wanted"], key, "lw")), fills),
            }
        )
    fills["place2"] = home.blank()
    metres += _dist(last, (home.x, home.y))
    obs.append(
        {
            "type": "deliver",
            "at": [home.x, home.y],
            "radius": 6,
            "text": fill(str(_pick(lines["victory"], key, "v")), fills),
        }
    )
    return {
        "reward": {"money": _money(metres, step, 1000)},
        "objectives": obs,
        "_blanks": fills,
    }


_CORE_BUILDERS = {
    "delivery": _delivery,
    "heat": _heat,
    "sabotage": _sabotage,
    "ambush": _ambush,
    "tour": _tour,
    "chase": _chase,
    "defend": _defend,
    "takeover": _takeover,
    "race": _race,
    "dealing": _dealing,
}
"""The builders of the first ten templates; templates added later live in
``saearth.generate.story_templates`` (one module per family) and register there."""


def builders() -> dict[str, Any]:
    """Every template's builder by template id: the core ones and those registered in
    ``saearth.generate.story_templates``."""
    from saearth.generate import story_templates

    return {**_CORE_BUILDERS, **story_templates.registered()}


def offered(inputs: StoryInputs, t: Mapping[str, Any]) -> bool:
    """Whether a template is offered on this map: one with terrain needs only where the
    map's terrain features meet them (``story_terrain.satisfies``)."""
    if str(t["id"]) not in builders():
        return False  # a template whose builder module is missing is never tried
    needs = t.get("terrain")
    if not needs:
        return True
    from saearth.generate import story_terrain

    return story_terrain.satisfies(inputs.terrain, needs)


def is_terrain(t: Mapping[str, Any]) -> bool:
    return bool(t.get("terrain"))


# ---- errands ---------------------------------------------------------------------------


def _errand_kinds() -> list[Mapping[str, Any]]:
    kinds: list[Mapping[str, Any]] = templates()["errands"]["kinds"]
    return kinds


def _errand(
    ctx: _Ctx, kind: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    """An everyday errand: one of the map's shops of the kind (the nearest few to the
    contact, one chosen by hash): go in, buy something, come back out. No limit on the
    distance (the owner, 2026-12-14): a map's shops of a kind can all lie across town
    from the first contact, and the errand is then a longer drive, not a missing one."""
    services = set(kind["services"])
    near = sorted(
        (s for s in ctx.inputs.shops if s.get("service") in services),
        key=lambda s: (
            _dist((float(s["x"]), float(s["y"])), (home.x, home.y)),
            str(s.get("pick", "")),
        ),
    )[:3]
    if not near:
        return f"no {kind['id']} shop the build makes on this map"
    shop = _pick(near, key, "shop")
    service = str(shop["service"])
    fills = {**blanks, "place": (ERRAND_WORDS.get(service), "the shop")}
    metres = _dist((float(shop["x"]), float(shop["y"])), (home.x, home.y))
    ob: dict[str, Any] = {
        "type": "shop",
        "service": service,
        "at": [round(float(shop["x"]), 1), round(float(shop["y"]), 1)],
        "text": fill(str(_pick(kind["lines"], key, "line")), fills),
    }
    if shop.get("pick"):
        ob["pick"] = str(shop["pick"])
    return {"reward": {"money": _money(metres, step)}, "objectives": [ob], "_blanks": fills}


# ---- the chain -----------------------------------------------------------------------


def _spread(
    contacts: list[tuple[Mapping[str, Any], _Spot]],
    start: tuple[float, float],
    count: int,
    first: int = 0,
) -> list[tuple[Mapping[str, Any], _Spot]]:
    """``count`` contacts spread over the map: the ``first``-th nearest the start first
    (0: the nearest), each next one the farthest from those taken; the first stays
    first, the rest by distance from the start."""
    if not contacts:
        return []
    left = sorted(contacts, key=lambda c: (_dist((c[1].x, c[1].y), start), str(c[0]["id"])))
    taken = [left.pop(min(first, len(left) - 1))]
    while left and len(taken) < count:
        best = max(
            left,
            key=lambda c: (
                min(_dist((c[1].x, c[1].y), (t[1].x, t[1].y)) for t in taken),
                str(c[0]["id"]),
            ),
        )
        left.remove(best)
        taken.append(best)
    rest = sorted(taken[1:], key=lambda c: (_dist((c[1].x, c[1].y), start), str(c[0]["id"])))
    return [taken[0], *rest]


def _free_numbers(taken: Iterable[int]) -> Iterable[int]:
    used = set(taken)
    for n in range(64, 128):
        if n not in used:
            yield n


def city_name(name: object) -> str | None:
    """A map's own name for the game text: the recipe name up to its first comma
    ("Lock Haven" for "Lock Haven, PA"), plain ASCII, or None."""
    if not isinstance(name, str):
        return None
    return plain_name(name.split(",")[0])


def _mission_key(inputs: StoryInputs, contact: str, what: str) -> str:
    """The hash key of a mission: the map, the contact, the template (or errand kind)
    and, for a story number other than 0, the number."""
    key = f"{inputs.map_id}|{contact}|{what}"
    return f"{key}|s{inputs.number}" if inputs.number else key


def _briefing(
    kind: str,
    role: object,
    what: str,
    blanks: Mapping[str, Any],
    key: str,
    avoid: frozenset[str] | set[str] = frozenset(),
) -> list[str]:
    """Briefing lines in the contact's role persona: story opener (``first``), contact
    intro (``contact``), or crisp per-mission banter (``mission``). One the story has
    not used yet where the pool has one: ``avoid`` holds the unfilled lines used so far
    (another contact of the same persona would otherwise say the same line), and the
    lines picked are added to it."""
    pkey = _persona_key(role)
    if pkey == "work":
        return []
    p = _persona(role)
    default = personas()["personas"]["default"]
    salt: tuple[str, ...]
    if kind in ("first", "contact"):
        pool = p.get(kind) or default.get(kind) or templates()["briefings"][kind]
        salt = ("briefing", kind)
    elif what.startswith("errand:") and next(
        (k.get("briefings") for k in _errand_kinds() if k["id"] == what[7:]), None
    ):
        pool = next(k["briefings"] for k in _errand_kinds() if k["id"] == what[7:])
        salt = ("ebrief",)
    else:
        template_id = "errand" if what.startswith("errand:") else what
        pool = p.get("mission", {}).get(template_id) or default.get("mission", {}).get(template_id)
        if not pool:
            return []
        salt = ("mbrief", template_id)
    first = _pick(pool, key, *salt)
    ranked = sorted(pool, key=lambda b: (_hash(key, *salt, *b), b))
    # Two contacts of one persona use up its lines: then the default persona's.
    if kind in ("first", "contact"):
        spare = default.get(kind) or []
    else:
        spare = default.get("mission", {}).get(salt[-1], []) if salt[0] == "mbrief" else []
    spare = sorted(spare, key=lambda b: (_hash(key, *salt, *b), b))
    chosen = next((b for b in [first, *ranked, *spare] if not {str(x) for x in b} & avoid), first)
    if isinstance(avoid, set):
        avoid.update(str(x) for x in chosen if not str(x).startswith("CJ:"))
    return [fill(str(line), blanks) for line in chosen]


def _opening_briefing(
    kind: str,
    role: object,
    what: str,
    blanks: Mapping[str, Any],
    fills: Mapping[str, Any],
    key: str,
    avoid: frozenset[str] | set[str] = frozenset(),
) -> list[str]:
    """The briefing of a contact's first mission: the introduction (``kind`` ``first``
    for the story's opening, ``contact`` for a contact met later) and then the job's own
    setup, so a manhunt or a boat race still says what it is and a mission that hands
    over a gun still says so. Within ``storymissions.MAX_BRIEFING`` lines: a later
    contact's introduction gives up its last line (the hand-over to the job, "Listen.")
    when both do not fit; the story's opening keeps its three (they carry the premise)
    and the job then gives only its first line, the contact's."""
    from saearth.scm.storymissions import MAX_BRIEFING

    intro = _briefing(kind, role, what, blanks, key, avoid)
    job = _briefing("mission", role, what, fills, key, avoid)
    if not intro or not job:
        return intro or job
    if len(intro) + len(job) <= MAX_BRIEFING:
        return intro + job
    if kind == "contact" and len(job) + 2 <= MAX_BRIEFING:
        return intro[:2] + job
    return intro + job[:1]


def _outro_pools(role: object, template_id: str) -> tuple[list[str], list[str], list[str]]:
    """(quips that close a job, quips that ask the player back for more, spare quips
    of the default persona) for a template and a contact's role."""
    default = personas()["personas"]["default"]
    if template_id == "finale":
        return list(templates()["finale"]["outros"]), [], []
    if template_id == "errand":
        e = templates()["errands"]
        return list(e.get("outros") or default["outros"]), list(e.get("outros_more") or []), []
    p = _persona(role)
    pool = list(p.get("outros") or default["outros"])
    own = p.get("outros_more") or ([] if p.get("outros") else default.get("outros_more", []))
    more = list(own)
    spare = list(default["outros"]) + list(default.get("outros_more", []))
    return pool, more, spare


def _outros_more(role: object, template_id: str) -> set[str]:
    """Every quip that asks the player back for more work, for this role and template
    (the default persona's too: a contact can fall back on them)."""
    _, more, _ = _outro_pools(role, template_id)
    default = personas()["personas"]["default"]
    return (
        set(more)
        | set(default.get("outros_more", []))
        | set(templates()["errands"].get("outros_more") or [])
    )


def _outro(
    role: object,
    template_id: str,
    blanks: Mapping[str, Any],
    key: str,
    avoid: frozenset[str] | set[str] = frozenset(),
    last: bool = False,
) -> tuple[str, str]:
    """(the line, the line unfilled): a one-line completion quip printed alongside
    MISSION PASSED, avoiding repeats when unused lines remain in the pool: ``avoid``
    holds the unfilled quips used so far, and the one picked is added to it. ``last``:
    the contact's last mission, which never asks the player back for more
    (``outros_more`` of the persona)."""
    pool, more, spare = _outro_pools(role, template_id)
    if not last:
        pool = pool + more
    else:
        no_more = _outros_more(role, template_id)
        spare = [s for s in spare if s not in no_more]
    first = str(_pick(pool, key, "outro"))
    ranked = sorted(pool, key=lambda line: (_hash(key, "outro", line), line))
    # Two contacts of one persona use up its quips: then the default persona's.
    spare = sorted(spare, key=lambda line: (_hash(key, "outro", line), line))
    chosen = next((str(r) for r in [first, *ranked, *spare] if str(r) not in avoid), first)
    if isinstance(avoid, set):
        avoid.add(chosen)
    return fill(chosen, blanks), chosen


def _ranked(
    inputs: StoryInputs,
    contact: str,
    used: Mapping[str, int],
    opening: bool,
    prefers: Sequence[str] = (),
) -> list[Mapping[str, Any]]:
    pref = set(prefers)

    def tie(t: Mapping[str, Any]) -> int:
        if inputs.number:
            return _hash(inputs.map_id, contact, t["id"], inputs.number)
        return _hash(inputs.map_id, contact, t["id"])

    return sorted(
        (t for t in templates()["templates"] if not is_terrain(t)),
        key=lambda t: (
            not (opening and t.get("opener")),
            used.get(t["id"], 0),
            t["id"] not in pref,
            tie(t),
        ),
    )


def _setup(
    inputs: StoryInputs,
) -> tuple[_Ctx, StoryResult, list[tuple[Mapping[str, Any], _Spot]]]:
    """The context every mission is made in, and the contacts with a usable spot."""
    result = StoryResult()
    grid = _Grid(inputs.streets)
    spots: dict[str, _Spot] = {}
    for p in sorted(inputs.places, key=lambda p: str(p["id"])):
        s = _spot(p, grid)
        if s is not None:
            s = _reachable_spot(s, inputs.blockers, grid)
        if s is not None and max(abs(s.x), abs(s.y)) <= inputs.half:
            spots[s.id] = s
    from saearth.generate import gangs as gg

    thugs = tuple(
        m
        for key in THUG_GANGS
        for g in [gg.gang_by_key(key)]
        if g is not None
        for m in g.ped_models
    )
    ctx = _Ctx(inputs, grid, spots, thugs=thugs or (7,))
    with_spot = [
        (c, spots[str(c["place"])]) for c in inputs.contacts if str(c.get("place")) in spots
    ]
    for c in inputs.contacts:
        if str(c.get("place")) not in spots:
            result.notes.append(f"contact {c['id']}: its place has no usable marker spot")
    return ctx, result, with_spot


def _blanks(
    ctx: _Ctx, contact: Mapping[str, Any], home: _Spot, prev: Mapping[str, Any] | None
) -> dict[str, Any]:
    return {
        "contact": (plain_name(contact.get("name")), "your contact"),
        "first": (_first_name(contact.get("name")), "Contact"),
        "home": home.blank(),
        "place": home.blank(),
        "place2": home.blank(),
        "district": ctx.district(home.x, home.y),
        "city": (city_name(ctx.inputs.city), "this town"),
        "prev": (plain_name(prev.get("name")) if prev else None, "a friend"),
    }


def _build(
    ctx: _Ctx,
    what: str,
    home: _Spot,
    blanks: dict[str, Any],
    key: str,
    step: int,
    avoid: frozenset[str] | set[str] = frozenset(),
) -> tuple[dict[str, Any], str, str, dict[str, Any]] | str:
    """One mission's fields by template id, ``finale``, or ``errand:<kind>``:
    (fields, template, title, fills), or the reason it cannot be made. A mission that
    cannot be made leaves nothing marked as used (places, zones, terrain)."""
    kept, quadrants = ctx.snapshot(), set(ctx.used_quadrants)
    got = _build_one(ctx, what, home, blanks, key, step, avoid)
    if isinstance(got, str):
        ctx.restore(kept, quadrants)
    return got


def _build_one(
    ctx: _Ctx,
    what: str,
    home: _Spot,
    blanks: dict[str, Any],
    key: str,
    step: int,
    avoid: frozenset[str] | set[str],
) -> tuple[dict[str, Any], str, str, dict[str, Any]] | str:
    if what.startswith("errand:"):
        kind = next((k for k in _errand_kinds() if k["id"] == what[7:]), None)
        if kind is None:
            return f"no errand kind {what[7:]}"
        built = _errand(ctx, kind, home, blanks, key, step)
        titles, template = kind["titles"], "errand"
    elif what == "finale":
        built = _finale(ctx, home, blanks, key, step)
        titles, template = templates()["finale"]["titles"], "finale"
    else:
        t = next((t for t in templates()["templates"] if t["id"] == what), None)
        if t is None:
            return f"no template {what}"
        built = builders()[what](ctx, t, home, blanks, key, step)
        titles, template = t["titles"], str(t["template"])
    if not isinstance(built, str):
        built = _reach_objectives(ctx, built)
    if not isinstance(built, str):
        built = _clear_of_markers(ctx, built)
    if isinstance(built, str):
        return built
    fills = dict(built.pop("_blanks", blanks))
    # The title by hash, one the story has not used yet when there is one.
    ranked = sorted(titles, key=lambda t: (_hash(key, "title", t), t))
    first = str(_pick(titles, key, "title"))
    fresh = [t for t in [first, *ranked] if fill(str(t), fills) not in avoid]
    return built, template, fill(str(fresh[0] if fresh else first), fills), fills


def _dry_problems(
    ctx: _Ctx,
    made: tuple[dict[str, Any], str, str, dict[str, Any]],
    contact: str,
    home: _Spot,
) -> list[str]:
    """Why the build would leave this mission out, from what can be known before a
    build: the mission document checked and compiled as a dry run
    (``storymissions.compile_mission`` without the build's water, doors or zones; a
    boat's water is the terrain finder's to plan, ``boatwater.PlannedWater``). Empty
    when it compiles."""
    from saearth.scm import storymissions as sm

    built, template, title, _ = made
    doc: dict[str, Any] = {
        "id": "mission:g_dry_run",
        "number": 64,
        "title": title,
        "template": template,
        # The job board's own contact is no contact of the map (its jobs carry none).
        "contact": contact if contact.startswith("contact:") else None,
        "start": {"at": [home.x, home.y], "place": home.id, "heading": home.heading},
        "unlocks_after": [],
        "time_limit_s": 0,
        "reward": {"money": 0},
        "fail": [],
        **built,
    }
    return list(sm.compile_mission(doc, half=ctx.inputs.half).problems)


def _terrain_ok(
    template_id: str,
    used: Mapping[str, int],
    offered_terrain: Iterable[str],
    cap: int,
) -> bool:
    """Whether a terrain template may be made again in this story: a template the story
    has not used yet always; one it has used only when every terrain template the map
    offers has been used already (the map offers nothing else), and then at most
    ``cap`` times (``variety.per_template``)."""
    n = used.get(template_id, 0)
    if not n:
        return True
    return n < cap and all(used.get(t, 0) for t in offered_terrain)


def _available_errands(ctx: _Ctx) -> list[str]:
    services = {str(s.get("service")) for s in ctx.inputs.shops}
    return [str(k["id"]) for k in _errand_kinds() if services & set(k["services"])]


def _slots(per_contact: int, errands: Sequence[str]) -> list[str]:
    """The first contact's chain: its missions with the errands between them."""
    out: list[str] = []
    left = list(errands)
    for k in range(per_contact):
        out.append("R")
        if left and k < per_contact - 1:
            out.append("errand:" + left.pop(0))
    return out + ["errand:" + e for e in left]


def _chain(
    inputs: StoryInputs,
    size: str,
    hand_numbers: Iterable[int],
    force: Mapping[int, Sequence[str]],
) -> tuple[StoryResult, bool]:
    """The chain of missions (see the module docstring) and whether its only contact is
    the job board's. ``force`` maps the index of a mission that is not an errand (in
    the order they are made) to the terrain templates tried first there, in turn (the
    variety rule, ``_terrain_slots``); terrain templates are tried nowhere else."""
    from saearth.generate import story_terrain

    per_template_cap = int(story_terrain.rules()["variety"]["per_template"])
    table = templates()
    shape = table["sizes"][size]
    rows = _rows()
    ctx, result, with_spot = _setup(inputs)
    first = _hash(inputs.map_id, "first", inputs.number) % 3 if inputs.number else 0
    chosen = _spread(with_spot, inputs.start, int(shape["contacts"]), first)
    if not chosen:
        result.notes.append("no contact with a usable place: scan the story places first")
        return result, False
    ctx.used_places |= {s.id for _, s in chosen}  # contacts' own places last
    ctx.markers = tuple((s.x, s.y) for _, s in chosen)
    numbers = iter(_free_numbers(hand_numbers))
    order = list(table["templates"])
    per_contact = int(shape["per_contact"])
    planned = per_contact * len(chosen)
    opens = str(table["chain"]["next_contact_opens"])
    errands = _available_errands(ctx)
    for k in _errand_kinds():
        if str(k["id"]) not in errands:
            result.skipped.append(
                {
                    "template": "errand",
                    "contact": "",
                    "reason": (
                        f"{k['id']}: the next build has no shop for it "
                        f"(it needs {k.get('needs', 'a shop of its kind')})"
                    ),
                }
            )
    errands = errands[: int(shape.get("errands", 0))]
    used_templates: dict[str, int] = {}
    offered_terrain = frozenset(
        str(t["id"]) for t in table["templates"] if is_terrain(t) and offered(inputs, t)
    )
    fam_of = {t: f for f, ts in terrain_families(offered_terrain).items() for t in ts}
    titles_used: set[str] = set()
    outros_used: set[str] = set()
    outro_raw: dict[str, tuple[str, Mapping[str, Any]]] = {}
    briefs_used: set[str] = set()
    regular = 0
    gate: str | None = None
    prev_contact: Mapping[str, Any] | None = None
    full = False
    is_work_only = len(chosen) == 1 and _persona_key(chosen[0][0].get("role")) == "work"
    finale_why = ""
    for ci, (contact, home) in enumerate(chosen):
        cid = str(contact["id"])
        role = contact.get("role")
        prefers: Sequence[str] = _persona(role).get("prefers", ())
        cname = plain_name(contact.get("name"))
        blanks = _blanks(ctx, contact, home, prev_contact)
        slots = _slots(per_contact, errands) if ci == 0 else ["R"] * per_contact
        last_contact = ci == len(chosen) - 1
        mine: list[str] = []
        mine_templates: list[str] = []
        kinds: set[str] = set()
        for si, slot in enumerate(slots):
            step = len(result.missions)
            is_climax = (
                not is_work_only
                and last_contact
                and si == len(slots) - 1
                and slot == "R"
                and len(chosen) >= 2
            )
            if slot == "R":
                ridx = difficulty_row(regular, planned)
                ctx.row_idx = ridx
                ctx.row = rows[ridx]
                tried = [
                    str(t["id"])
                    for t in _ranked(inputs, cid, used_templates, not result.missions, prefers)
                    if t["id"] not in kinds
                ]
                if is_climax:
                    tried = ["finale", *tried]
                elif force.get(regular):
                    prev_family = fam_of.get(mine_templates[-1]) if mine_templates else None
                    tried = [
                        *(
                            f
                            for f in force[regular]
                            if f not in kinds
                            and _terrain_ok(f, used_templates, offered_terrain, per_template_cap)
                            # Two missions of one terrain family never follow each other
                            # in a contact's chain.
                            and fam_of.get(f) != prev_family
                        ),
                        *tried,
                    ]
            else:
                ctx.row_idx = 0
                ctx.row = rows[0]
                tried = [slot]
            made: tuple[dict[str, Any], str, str, dict[str, Any]] | None = None
            what = ""
            for what in tried:
                key = _mission_key(inputs, cid, what)
                kept_used, kept_quadrants = ctx.snapshot(), set(ctx.used_quadrants)
                got = _build(ctx, what, home, blanks, key, step, titles_used)
                # The finale is tried with other picks (its target, its zone) before
                # the story gives it up.
                for v in range(1, FINALE_TRIES if what == "finale" else 1):
                    if not isinstance(got, str):
                        break
                    got = _build(ctx, what, home, blanks, f"{key}|f{v}", step, titles_used)
                if not isinstance(got, str):
                    # A mission the build would leave out is not kept: the slot goes to
                    # the next template (the build's own checks, as a dry run).
                    problems = _dry_problems(ctx, got, cid, home)
                    if problems:
                        ctx.restore(kept_used, kept_quadrants)
                        got = "the mission would not compile: " + " ".join(problems)
                if isinstance(got, str):
                    if what == "finale":
                        finale_why = got
                    else:
                        result.skipped.append({"template": what, "contact": cid, "reason": got})
                    continue
                made = got
                break
            if made is None:
                continue
            if is_climax and what != "finale":
                result.notes.append(
                    f"no finale: {finale_why}; the story ends with a {what} mission instead"
                )
            try:
                number = next(numbers)
            except StopIteration:
                result.notes.append("the 64 mission numbers are used up")
                full = True
                break
            built, template, title, fills = made
            titles_used.add(title)
            key = _mission_key(inputs, cid, what)
            mid = f"mission:g_{what.replace('errand:', 'errand_')}_{_hash(key):012x}"
            after = [mine[-1]] if mine else ([gate] if gate else [])
            doc: dict[str, Any] = {
                "id": mid,
                "number": number,
                "title": title,
                "template": template,
                "contact": cid,
                "start": {"at": [home.x, home.y], "place": home.id, "heading": home.heading},
                "unlocks_after": after,
                "time_limit_s": 0,
                "reward": {"money": 0},
                "fail": [],
                **built,
            }
            if not mine:
                kind_b = "first" if not result.missions else "contact"
                brief_lines = _opening_briefing(kind_b, role, what, blanks, fills, key, briefs_used)
            else:
                brief_lines = _briefing("mission", role, what, fills, key, briefs_used)
            if brief_lines:
                doc["briefing"] = brief_lines
            doc["outro"], raw = _outro(role, template, fills, key, outros_used)
            outro_raw[mid] = (raw, fills)
            result.missions[mid] = doc
            result.chain.append(
                {
                    "id": mid,
                    "number": number,
                    "template": template,
                    "contact": cid,
                    "contact_name": cname or "",
                    "place": home.id,
                    "place_name": home.blank()[0] or home.blank()[1],
                    "unlocks_after": after,
                }
            )
            if slot == "R":
                if what != "finale":
                    used_templates[what] = used_templates.get(what, 0) + 1
                kinds.add(what)
                regular += 1
            mine.append(mid)
            mine_templates.append(what)
        if mine:
            # The contact's last mission closes his chain: no "come back for more".
            last_doc = result.missions[mine[-1]]
            raw, last_fills = outro_raw[mine[-1]]
            if last_doc.get("template") != "finale" and raw in _outros_more(
                role, str(last_doc["template"])
            ):
                outros_used.discard(raw)
                last_doc["outro"], raw = _outro(
                    role,
                    str(last_doc["template"]),
                    last_fills,
                    _mission_key(inputs, cid, mine_templates[-1]),
                    outros_used,
                    last=True,
                )
                outro_raw[mine[-1]] = (raw, last_fills)
            if opens == "after_first":
                gate = mine[0]
            elif opens == "after_last" or len(mine) < 2:
                gate = mine[-1]
            else:
                gate = mine[-2]
            prev_contact = contact
        if full:
            break
    # A template tried and then made for the same contact anyway is not a skip.
    made_for = {(c["contact"], c["template"]) for c in result.chain}
    seen: set[tuple[str, str, str]] = set()
    skipped = []
    for s in result.skipped:
        mark = (s["template"], s["contact"], s["reason"])
        if (s["contact"], s["template"]) in made_for or mark in seen:
            continue
        seen.add(mark)
        skipped.append(s)
    result.skipped = skipped
    for t in sorted(order, key=lambda t: str(t["id"])):
        name = str(t["id"])
        if name in used_templates:
            continue
        if not offered(inputs, t):
            need = ", ".join(f"{n} {k}" for k, n in sorted(dict(t["terrain"]).items()))
            result.notes.append(f"template {name}: not offered (the map lacks {need})")
        else:
            result.notes.append(f"template {name}: not used on this map")
    return result, is_work_only


def terrain_families(usable: Iterable[str]) -> dict[str, list[str]]:
    """The families of the terrain templates in ``usable`` (``variety.families`` of
    ``data/story/terrain.json``), each with its usable templates; a template in no
    family is a family of its own."""
    from saearth.generate import story_terrain

    named: Mapping[str, Sequence[str]] = story_terrain.rules()["variety"].get("families", {})
    have = set(usable)
    out: dict[str, list[str]] = {}
    for fam in sorted(named):
        got = [str(t) for t in named[fam] if t in have]
        if got:
            out[fam] = got
    placed = {t for ts in out.values() for t in ts}
    for t in sorted(have - placed):
        out[t] = [t]
    return out


def terrain_plan(
    families: Mapping[str, Sequence[str]], want: int, map_id: str, number: int
) -> list[tuple[str, ...]]:
    """The terrain missions a story asks for, in order: for each, the templates to try
    at its slot, first choice first (``variety`` of ``data/story/terrain.json``). The
    families take turns, each family one mission before any gets a second, at most
    ``per_family`` from one; the order of the families and the template each gives
    turn with the story ``number``. A slot tries its family's other templates after its
    own (by the same turn), then those of the families the plan leaves out."""
    from saearth.generate import story_terrain

    rule = story_terrain.rules()["variety"]
    per_family = int(rule.get("per_family", 2))
    per_template = int(rule["per_template"])
    if not families:
        return []
    # The families in turn: each one first once in every run of as many story numbers
    # as there are families, in an order shuffled again for the next run.
    cycle, turn = divmod(number, len(families))
    fams = sorted(families, key=lambda f: (_hash(map_id, "family", f, cycle), f))
    fams = fams[turn:] + fams[:turn]
    order = {f: sorted(families[f], key=lambda t: (_hash(map_id, "terrain", t), t)) for f in fams}
    picks: list[tuple[str, str]] = []
    count: dict[str, int] = {}
    repeats: list[tuple[str, str]] = []
    for rnd in range(per_family):
        for f in fams:
            ts = order[f]
            tid = ts[(number + rnd) % len(ts)]
            if count.get(tid, 0):
                # A family with no template left unused gives a repeat only when the
                # other families cannot fill the story's share.
                repeats.append((f, tid))
                continue
            count[tid] = 1
            picks.append((f, tid))
    for f, tid in repeats:
        if count[tid] < per_template:
            count[tid] += 1
            picks.append((f, tid))
    picks = picks[:want]
    planned = {f for f, _ in picks}
    left_out = [t for f in fams if f not in planned for t in order[f]]
    plan: list[tuple[str, ...]] = []
    for f, tid in picks:
        ts = order[f]
        k = ts.index(tid)
        plan.append(tuple(dict.fromkeys([*ts[k:], *ts[:k], *left_out])))
    return plan


def _terrain_slots(
    inputs: StoryInputs, first: StoryResult, size: str
) -> dict[int, tuple[str, ...]]:
    """The variety rule (``variety`` in ``data/story/terrain.json``): which missions of
    the story are made from a terrain template, by the index of the mission among
    those that are not errands, with the templates to try there (``terrain_plan``).
    From the story made without them (``first``): never before ``from_share`` of the
    story, the finale, a gang mission or a mission whose contact has a gang mission
    after it (it would be pushed out); missions that repeat a template come first, then
    contacts whose persona prefers the terrain template, one terrain mission a contact
    where it can be."""
    from saearth.generate import story_terrain

    rule = story_terrain.rules()["variety"]
    usable = [
        str(t["id"]) for t in templates()["templates"] if is_terrain(t) and offered(inputs, t)
    ]
    if not usable:
        return {}
    gang = set(templates()["rules"]["respect"]["gang_templates"])
    roles = {str(c["id"]): c.get("role") for c in inputs.contacts}
    regular = [c for c in first.chain if c["template"] != "errand"]
    shape = templates()["sizes"][size]
    planned = int(shape["per_contact"]) * max(1, len({c["contact"] for c in first.chain}))
    want = max(int(rule["min"]), min(int(rule["max"]), round(float(rule["share"]) * planned)))
    plan = terrain_plan(terrain_families(usable), want, inputs.map_id, inputs.number)
    seen: set[str] = set()
    slots: list[tuple[int, str, str, bool]] = []
    for ri, c in enumerate(regular):
        repeat = c["template"] in seen
        seen.add(str(c["template"]))
        if ri < max(1, math.ceil(float(rule["from_share"]) * len(regular))):
            continue
        if c["template"] == "finale" or c["template"] in gang:
            continue
        # A terrain mission pushes the contact's later missions one place on, and the
        # last falls off: never where a gang mission would be the one to go.
        later = [d["template"] for d in regular[ri:] if d["contact"] == c["contact"]]
        if not repeat and gang & set(later):
            continue
        slots.append((ri, str(c["contact"]), str(c["template"]), repeat))
    force: dict[int, tuple[str, ...]] = {}
    plan_at: dict[int, int] = {}
    given: set[str] = set()
    for pk, tried in enumerate(plan):
        tid = tried[0]
        prefers = {
            ri: tid in _persona(roles.get(contact)).get("prefers", ())
            for ri, contact, _, _ in slots
        }
        best = min(
            (s for s in slots if s[0] not in force),
            key=lambda s: (
                s[1] in given,
                not s[3],
                not prefers[s[0]],
                _hash(inputs.map_id, tid, s[0], inputs.number),
            ),
            default=None,
        )
        if best is None:
            break
        force[best[0]] = tried
        plan_at[best[0]] = pk
        given.add(best[1])
    # Within a family the plan's first choice comes first in the story: where a map's
    # one road into the woods serves one mission, it is the story number's own pick.
    fam_of = {t: f for f, ts in terrain_families(usable).items() for t in ts}
    by_family: dict[str, list[int]] = {}
    for ri in force:
        by_family.setdefault(fam_of[force[ri][0]], []).append(ri)
    out: dict[int, tuple[str, ...]] = {}
    for ris in by_family.values():
        lists = [force[ri] for ri in sorted(ris, key=lambda ri: plan_at[ri])]
        for ri, tried in zip(sorted(ris), lists, strict=True):
            out[ri] = tried
    return out


def generate_story(
    inputs: StoryInputs, size: str = "medium", hand_numbers: Iterable[int] = ()
) -> StoryResult:
    """The generated chain for a map (see the module docstring). A map with terrain
    features gets terrain missions by the variety rule (``_terrain_slots``): the story
    is made once without them, the slots are chosen from it, and it is made again with
    a terrain template tried first at each slot."""
    if size not in SIZES:
        raise ValueError(f"size: one of {', '.join(SIZES)}")
    hand = tuple(hand_numbers)
    table = templates()
    result, is_work_only = _chain(inputs, size, hand, {})
    force = _terrain_slots(inputs, result, size) if not is_work_only else {}
    planned = len(force)
    gang = set(table["rules"]["respect"]["gang_templates"])
    keep = {c["template"] for c in result.chain} & (gang | {"finale"})
    while force:
        second, second_work = _chain(inputs, size, hand, force)
        if keep <= {c["template"] for c in second.chain}:
            result, is_work_only = second, second_work
            break
        # A gang mission or the finale fell out: one terrain mission fewer.
        force.pop(max(force))
    offered_terrain = [
        str(t["id"]) for t in table["templates"] if is_terrain(t) and offered(inputs, t)
    ]
    if offered_terrain and not force and not is_work_only:
        why = (
            "every slot for one would have pushed out a gang mission or the finale"
            if planned
            else "no mission after the story's opening share can give way to one (the "
            "gang missions, the finale and the missions before a contact's gang mission "
            "stay)"
        )
        result.notes.append(
            f"terrain missions: none, though the map offers {', '.join(offered_terrain)}: {why}"
        )
    if force:
        terrain = {str(t["id"]) for t in table["templates"] if is_terrain(t)}
        made = [c["template"] for c in result.chain if c["template"] in terrain]
        result.notes.append(
            f"terrain missions: {len(made)} of {len(force)} planned "
            f"({', '.join(f'{v[0]} at {k}' for k, v in sorted(force.items()))}); "
            f"made: {', '.join(made) or 'none'}"
        )
    if (
        not is_work_only
        and result.chain
        and all(c["template"] != "finale" for c in result.chain)
        and not any(n.startswith("no finale") for n in result.notes)
    ):
        result.notes.append(
            "no finale: the last contact's chain did not reach its last mission "
            "(fewer than two contacts, or its missions could not be made)"
        )
    if (
        not is_work_only
        and result.chain
        and all(c["template"] != "finale" for c in result.chain)
        and not any(n.startswith("no finale") for n in result.notes)
    ):
        result.notes.append(
            "no finale: the last contact's chain did not reach its last mission "
            "(fewer than two contacts, or its missions could not be made)"
        )
    # ECONOMY (docs/spikes/72; owned by the economy work, saearth.generate.economy):
    # one factor per story scales every reward to the map's house prices.
    from saearth.generate import economy

    prices = inputs.house_prices or economy.rule_prices()
    scale = economy.fit_rewards(result.missions, [c["id"] for c in result.chain], size, prices)
    result.notes.append(f"rewards times {scale:.2f}, from {len(prices)} house prices")
    gives = first_gang_mission(result.missions, [c["id"] for c in result.chain], table)
    if gives is not None and not is_work_only:
        points = int(table["rules"]["respect"]["first_gang_mission"])
        reward = dict(result.missions[gives].get("reward") or {})
        reward["respect"] = points
        result.missions[gives]["reward"] = reward
        result.notes.append(f"respect: {points} for {gives} (opens recruiting)")
    return result


def first_gang_mission(
    missions: Mapping[str, Mapping[str, Any]], order: Sequence[str], table: Mapping[str, Any]
) -> str | None:
    """Prefer the first gang mission that the ending actually requires."""
    _, required = required_route(missions, order)
    return recruiting_recipient(missions, required, table)


RECRUITING_OPENS_AT = 10
"""Total respect from which the stock game lets the player recruit gang members
(``CStats::FindMaxNumberOfGroupMembers``; ``scm.missions.MISSION_RESPECT_TOTAL`` makes
one point of a mission's ``respect`` one point of total respect; docs/spikes/88 PT-8)."""


def required_route(
    missions: Mapping[str, Mapping[str, Any]], order: Sequence[str]
) -> tuple[str | None, list[str]]:
    """(end, required): the story's end (the last finale in ``order``, else the last
    mission) and, in ``order``, every mission a player must pass to reach it (what it
    waits for, and what those wait for). A finale is never in ``required``; a story
    without one counts its last mission as required."""
    ids = [m for m in order if m in missions]
    if not ids:
        return None, []
    end = next((m for m in reversed(ids) if missions[m].get("template") == "finale"), ids[-1])
    needed: set[str] = set()
    pending = [end]
    while pending:
        mid = pending.pop()
        if mid in missions and mid not in needed:
            needed.add(mid)
            pending.extend(str(a) for a in missions[mid].get("unlocks_after", ()))
    return end, [m for m in ids if m in needed and missions[m].get("template") != "finale"]


def recruiting_recipient(
    missions: Mapping[str, Mapping[str, Any]],
    required: Sequence[str],
    table: Mapping[str, Any],
) -> str | None:
    """The mission of ``required`` that carries the recruiting respect: the first made
    from a gang template (``rules.respect.gang_templates``), else the first that is not
    an errand; None when there is none."""
    gang = set(table["rules"]["respect"]["gang_templates"])
    for m in required:
        if missions[m].get("template") in gang:
            return m
    return next((m for m in required if missions[m].get("template") != "errand"), None)


# ---- one mission made again ------------------------------------------------------------

REMAKE_WHAT = ("place", "kind", "contact")


def _current_kind(doc: Mapping[str, Any]) -> str:
    """The template id the generator would make the mission from (``errand:<kind>``
    for an errand), or its template field."""
    template = str(doc.get("template", "custom"))
    if template != "errand":
        return template
    services = [
        str(ob.get("service")) for ob in doc.get("objectives", ()) if ob.get("type") == "shop"
    ]
    for k in _errand_kinds():
        if services and services[0] in k["services"]:
            return f"errand:{k['id']}"
    return "errand"


def remake_mission(
    inputs: StoryInputs,
    docs: Mapping[str, Mapping[str, Any]],
    order: Sequence[str],
    mission_id: str,
    what: str,
    variant: int,
    size: str = "medium",
) -> dict[str, Any] | str:
    """Make one mission again with another ``place``, ``kind`` or ``contact``: the
    fields to set on it (template, title, contact, start, objectives, time limit, fail,
    briefing, and outro; its reward and its place in the chain stay), or the reason it
    cannot be. ``docs`` are the map's missions as they are now, ``order`` the play order
    (``storymissions.story_order``); ``variant`` (from 1) makes each remake of the same
    mission another one. The same inputs give the same answer."""
    if what not in REMAKE_WHAT:
        return f"what: one of {', '.join(REMAKE_WHAT)}"
    doc = docs.get(mission_id)
    if doc is None:
        return f"this map has no mission {mission_id}"
    current = _current_kind(doc)
    if current not in builders() and current != "finale" and not current.startswith("errand:"):
        return f"a {current} mission is not one the generator makes: change it by hand"
    ctx, _, with_spot = _setup(inputs)
    by_id = {str(c["id"]): (c, s) for c, s in with_spot}
    ctx.used_places |= {
        str((d.get("start") or {}).get("place")) for d in docs.values() if d.get("start")
    }
    ctx.markers = tuple(
        sorted(
            {(float(s.x), float(s.y)) for _, s in with_spot}
            | {
                (float(d["start"]["at"][0]), float(d["start"]["at"][1]))
                for d in docs.values()
                if (d.get("start") or {}).get("at")
            }
        )
    )
    cur_contact = str(doc.get("contact") or "")
    regular = [k for k in order if docs[k].get("template") != "errand"]
    shape = templates()["sizes"].get(size, templates()["sizes"]["medium"])
    planned = max(len(regular), int(shape["per_contact"]))
    if current.startswith("errand:"):
        ctx.row_idx = 0
        ctx.row = _rows()[0]
    else:
        pos = regular.index(mission_id) if mission_id in regular else 0
        ctx.row_idx = difficulty_row(pos, planned)
        ctx.row = _rows()[ctx.row_idx]
    step = list(order).index(mission_id) if mission_id in order else len(order)
    salt = f"remake{variant}"
    if what == "contact":
        in_story = {str(d.get("contact")) for d in docs.values()}
        contacts = sorted(
            (c for c in by_id if c != cur_contact),
            key=lambda c: (c in in_story, _hash(inputs.map_id, mission_id, c, salt)),
        )
        if not contacts:
            return "no other contact with a usable place"
    else:
        if cur_contact not in by_id:
            return "the mission's contact has no usable place on this map"
        contacts = [cur_contact]
    if what == "kind":
        has = {
            _current_kind(d)
            for k, d in docs.items()
            if k != mission_id and str(d.get("contact") or "") == cur_contact
        }
        options = [str(t["id"]) for t in templates()["templates"] if offered(inputs, t)]
        options += [f"errand:{e}" for e in _available_errands(ctx)]
        kinds = sorted(
            (k for k in options if k != current and k not in has),
            key=lambda k: _hash(inputs.map_id, mission_id, k, salt),
        )
    else:
        kinds = [current]
    reasons: list[str] = []
    titles = {str(d.get("title")) for k, d in docs.items() if k != mission_id}
    # The contact before, for an introduction: the one whose mission this one waits for.
    before = [
        str(docs[str(a)].get("contact") or "")
        for a in doc.get("unlocks_after", ())
        if str(a) in docs
    ]
    known = {str(c["id"]): c for c in inputs.contacts}
    # Is this mission the contact's first in the chain (carries an intro briefing)?
    first_for_contact = not any(
        str(docs[str(a)].get("contact") or "") == cur_contact
        for a in doc.get("unlocks_after", ())
        if str(a) in docs
    )
    for cid in contacts:
        contact, home = by_id[cid]
        prev = next((known[b] for b in before if b in known and b != cid), None)
        blanks = _blanks(ctx, contact, home, prev)
        role = contact.get("role")
        for k in kinds:
            for v in range(REMAKE_TRIES):
                key = _mission_key(inputs, cid, k) + f"|v{variant + v}"
                kept_used, kept_quadrants = ctx.snapshot(), set(ctx.used_quadrants)
                got = _build(ctx, k, home, blanks, key, step, titles)
                if isinstance(got, str):
                    reasons.append(got)
                    break
                problems = _dry_problems(ctx, got, cid, home)
                if problems:
                    ctx.restore(kept_used, kept_quadrants)
                    reasons.append("the mission would not compile: " + " ".join(problems))
                    continue
                built, template, title, fills = got
                if what == "place" and built.get("objectives") == doc.get("objectives"):
                    continue
                is_last = not any(
                    mission_id in (d.get("unlocks_after") or ()) and str(d.get("contact")) == cid
                    for d in docs.values()
                )
                fields: dict[str, Any] = {
                    "template": template,
                    "title": title,
                    "contact": cid,
                    "start": {"at": [home.x, home.y], "place": home.id, "heading": home.heading},
                    "objectives": built["objectives"],
                    "time_limit_s": int(built.get("time_limit_s", 0)),
                    "fail": list(built.get("fail", [])),
                    "outro": _outro(role, template, fills, key, last=is_last)[0],
                }
                # A terrain mission's props and its own time-out line come with it; a
                # remake into a mission without them takes them off.
                if built.get("props") or doc.get("props"):
                    fields["props"] = list(built.get("props", []))
                if built.get("time_out_text") or doc.get("time_out_text"):
                    fields["time_out_text"] = built.get("time_out_text")
                if first_for_contact:
                    is_first = not doc.get("unlocks_after")
                    brief_lines = _opening_briefing(
                        "first" if is_first else "contact", role, k, blanks, fills, key
                    )
                else:
                    brief_lines = _briefing("mission", role, k, fills, key)
                if brief_lines:
                    fields["briefing"] = brief_lines
                return fields
    why = reasons[0] if reasons else "every other choice gives the same mission"
    return f"no other {what} could be found for this mission ({why})"


def opening_boxes(
    district: str | None,
    contact: str | None,
    place: str | None,
    city: str | None = None,
) -> tuple[tuple[str, str], ...]:
    """The opening's help boxes (key, text), blanks filled; a blank the map cannot fill
    takes the data file's fallback word, and a box whose blank has none is left out
    (``data/story/opening.json``)."""
    fallback = _opening().get("fallbacks", {})
    fills = {
        "district": (plain_name(district), str(fallback.get("district", ""))),
        "contact": (plain_name(contact), str(fallback.get("contact", ""))),
        "place": (plain_name(place), str(fallback.get("place", ""))),
        "city": (city_name(city), str(fallback.get("city", ""))),
    }
    out = []
    for box in _opening()["boxes"]:
        text = str(box["text"])
        needs = [k for k in fills if "{" + k + "}" in text]
        if any(not fills[k][0] and not fills[k][1] for k in needs):
            continue
        out.append((str(box["key"]), fill(text, fills, MAX_HELP)))
    return tuple(out)
