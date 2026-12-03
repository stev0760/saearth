"""The story generator: a chain of mission documents for any map (docs/spikes/68).

Templates are data (``data/story/templates.json``): what each one needs, and text
patterns in our own words with blanks for the contact's name and for place and district
names from the map. The generator fills them from the map's story places, contacts,
zone boxes with their gang holders, and streets, and returns ordinary mission documents
(``saearth.scm.storymissions``) with stable ids. Nothing here writes SA files.

Rules, all deterministic for a map and its story number (no unseeded randomness,
sorted iteration, choices by a stable hash of the map id, the story number and the
mission; story number 0 gives the same choices as before story numbers existed):

- Contacts: the first is the one nearest the new-game start (another of the three
  nearest for a story number other than 0); each next one is the contact farthest from
  those already taken (spread over the map), up to the size's count; then the rest are
  ordered by distance from the start.
- Chains per contact, as the base game paces its story (docs/spikes/73): each contact
  has a line of missions (the player goes back to the same contact for the next), from
  the templates whose needs its place meets, a template not used yet on the map first,
  never the same one twice for one contact; the story's very first mission is an
  opener (delivery or heat) if it can be. The first contact's chain also has the
  size's everyday errands (eat, a haircut, clothes, a tattoo) at the map's own shops,
  between its other missions. A template whose needs the map lacks is skipped and
  reported.
- Unlocks: a contact's missions are a line; the next contact's chain opens by the rule
  in the data file (default: when the contact before has one mission left). So a
  contact has one mission to give at a time: one icon, one contact standing there.
- Each contact's first mission opens with a few lines from the contact (the premise
  for the story's first, said lightly; an introduction for the others).
- Difficulty rises along the story by the data file's rows (counts, weapons, timers),
  the same rule on every map.
- Rewards and time limits come from distances by the rule in the data file.
- Numbers: free registry numbers from 64 upwards, skipping those of hand-added missions.

Map names are data, never instructions (rule 10): they are only copied into the game
text, made plain ASCII first; a name that does not fit becomes a kind word.
"""

from __future__ import annotations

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
    "remake_mission",
    "streets_of",
    "templates",
]

GENERATOR_VERSION = 4
"""4: the first gang mission gives respect, which opens recruiting (docs/spikes/88).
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
CHASE_CARS = (404, 410, 421, 426, 445, 467, 475, 491, 516, 542, 549, 576)
"""Ordinary stock cars (vehicles.ide ids) a fleeing driver takes."""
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
ERRAND_REACH_M = 2500.0
REMAKE_TRIES = 8


def _data_dir() -> Path:
    return Path(__file__).resolve().parents[4] / "data" / "story"


@cache
def templates() -> dict[str, Any]:
    """The template table (``data/story/templates.json``)."""
    doc: dict[str, Any] = json.loads((_data_dir() / "templates.json").read_text(encoding="utf-8"))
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


def fill(pattern: str, blanks: Mapping[str, tuple[str | None, str]], limit: int = MAX_LINE) -> str:
    """A pattern with its blanks filled: each blank is (name, kind word); the name when
    it fits, else the kind word, so the line stays within ``limit``."""
    names = {k: (v[0] or v[1]) for k, v in blanks.items()}
    text = pattern.format(**names)
    for k in sorted(blanks):
        if len(text) <= limit:
            break
        names[k] = blanks[k][1]
        text = pattern.format(**names)
    text = text[:1].upper() + text[1:]
    return text[:limit].rstrip()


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
    of walls, a car or van made at a point 3.5 m), and inside the playable map; a
    reason when one cannot be (the template is then skipped, so the chain stays whole)."""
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
                got = fix(ob["vehicle"]["at"], 2.0, "car")
                if isinstance(got, str):
                    return got
                ob["vehicle"]["at"] = got
            if ob.get("provokers_at"):
                pts = []
                for q in ob["provokers_at"]:
                    got = fix(q, PERSON_CLEAR_M, "gang member")
                    if isinstance(got, str):
                        return got
                    pts.append(got)
                ob["provokers_at"] = pts
    half = ctx.inputs.half
    for ob in built.get("objectives", ()):
        pts = [ob["at"]] if "at" in ob else []
        if isinstance(ob.get("vehicle"), dict) and "at" in ob["vehicle"]:
            pts.append(ob["vehicle"]["at"])
        pts += list(ob.get("provokers_at") or ())
        for q in pts:
            if max(abs(float(q[0])), abs(float(q[1]))) > half:
                return f"a {ob['type']} point at ({q[0]:g}, {q[1]:g}) is outside the playable map"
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


def _rows() -> list[Mapping[str, Any]]:
    rows: list[Mapping[str, Any]] = templates()["difficulty"]["rows"]
    return rows


def difficulty_row(n: int, planned: int) -> int:
    """The difficulty row of the n-th mission that is not an errand (0-based) in a
    story planned to have ``planned`` of them."""
    rows = len(_rows())
    return max(0, min(rows - 1, n * rows // max(1, planned)))


# ---- road courses --------------------------------------------------------------------


def _course(graph: Any, x: float, y: float, key: str) -> list[tuple[float, float]] | None:
    """A point-to-point course on ordinary streets from the node nearest (x, y): the
    shortest path to a node 1.2 to 4 km of road away, the one nearest 2.4 km among a
    few, chosen by hash. One-way streets are driven their way only."""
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
    nodes = {n.id: (float(n.x), float(n.y)) for n in graph.nodes if n.id in adj}
    if not nodes:
        return None
    first = min(sorted(nodes), key=lambda n: _dist(nodes[n], (x, y)))
    if _dist(nodes[first], (x, y)) > 300.0:
        return None
    dist: dict[str, float] = {first: 0.0}
    back: dict[str, tuple[str, tuple[tuple[float, float], ...]]] = {}
    heap: list[tuple[float, str]] = [(0.0, first)]
    while heap:
        d, n = heapq.heappop(heap)
        if d > dist.get(n, math.inf) or d > 4000.0:
            continue
        for length, m, pts in sorted(adj.get(n, ()), key=lambda t: (t[1], t[0])):
            nd = d + length
            if nd < dist.get(m, math.inf):
                dist[m] = nd
                back[m] = (n, pts)
                heapq.heappush(heap, (nd, m))
    ends = sorted(
        (n for n, d in dist.items() if 1200.0 <= d <= 4000.0),
        key=lambda n: (abs(dist[n] - 2400.0), n),
    )[:5]
    if not ends:
        return None
    n = _pick(ends, key, "end")
    legs: list[tuple[tuple[float, float], ...]] = []
    while n != first:
        n, pts = back[n][0], back[n][1]
        legs.append(pts)
    path: list[tuple[float, float]] = []
    for pts in reversed(legs):
        path.extend(pts[1:] if path else pts)
    return path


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


# ---- the templates -------------------------------------------------------------------


@dataclass
class _Ctx:
    inputs: StoryInputs
    grid: _Grid
    spots: dict[str, _Spot]
    used_places: set[str] = field(default_factory=set)
    used_zones: set[str] = field(default_factory=set)
    thugs: tuple[int, ...] = ()
    row: Mapping[str, Any] = field(default_factory=dict)
    """The difficulty row of the mission being made (``difficulty_row``)."""

    def rule(self, name: str) -> Any:
        """A number of the difficulty row (the first row's without one)."""
        return self.row.get(name, _rows()[0][name])

    def clear(self, x: float, y: float, clearance: float | None = None) -> bool:
        """No building at or near (x, y) (always, with no footprints given)."""
        from saearth.generate.story_reach import PERSON_CLEAR_M

        b = self.inputs.blockers
        return b is None or bool(b.clear(x, y, PERSON_CLEAR_M if clearance is None else clearance))

    def district(self, x: float, y: float) -> tuple[str | None, str]:
        for z in sorted(self.inputs.zones, key=lambda z: (_area(z.box), z.id)):
            if z.holds(x, y):
                return plain_name(z.name), "this part of town"
        return None, "this part of town"


def _area(box: tuple[float, float, float, float]) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _lines(t: Mapping[str, Any], what: str, key: str) -> str:
    return str(_pick(t["lines"][what], key, what))


def _others(
    ctx: _Ctx, home: _Spot, lo: float, hi: float, hosts: frozenset[str] | None = None
) -> list[_Spot]:
    """Story places lo to hi metres from ``home`` (with one of ``hosts``), those no
    other mission uses yet first; all of them when every one is used already."""
    out = []
    for pid in sorted(ctx.spots):
        s = ctx.spots[pid]
        if pid == home.id:
            continue
        if hosts is not None and not hosts & set(s.place.get("hosts", ())):
            continue
        if lo <= _dist((s.x, s.y), (home.x, home.y)) <= hi:
            out.append(s)
    fresh = [s for s in out if s.id not in ctx.used_places]
    return fresh or out


def _delivery(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    firsts = _others(ctx, home, 300.0, 3000.0)
    if not firsts:
        return "no other story place 300 m to 3 km away"
    a = _pick(firsts, key, "a")
    seconds = [s for s in _others(ctx, a, 300.0, 3000.0) if s.id != home.id]
    if not seconds:
        return "no second story place 300 m to 3 km from the first"
    b = _pick(seconds, key, "b")
    ctx.used_places |= {a.id, b.id}
    fills = {**blanks, "place": a.blank(), "place2": b.blank()}
    metres = _dist((home.x, home.y), (a.x, a.y)) + _dist((a.x, a.y), (b.x, b.y))
    return {
        "time_limit_s": _time(metres, row=ctx.row or _rows()[0]),
        "reward": {"money": _money(metres, step)},
        "fail": ["time_out"],
        "objectives": [
            {
                "type": "collect",
                "at": [a.x, a.y],
                "pickup_model": PICKUP_PACKAGE,
                "text": fill(_lines(t, "collect", key), fills),
            },
            {
                "type": "deliver",
                "at": [b.x, b.y],
                "radius": 5,
                "in_vehicle": True,
                "text": fill(_lines(t, "deliver", key), fills),
            },
        ],
    }


def _heat(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    firsts = _others(ctx, home, 300.0, 3000.0)
    if not firsts:
        return "no other story place 300 m to 3 km away"
    a = _pick(firsts, key, "a")
    ctx.used_places.add(a.id)
    fills = {**blanks, "place": a.blank()}
    metres = _dist((home.x, home.y), (a.x, a.y))
    return {
        "reward": {"money": _money(metres, step, 200)},
        "objectives": [
            {
                "type": "collect",
                "at": [a.x, a.y],
                "pickup_model": PICKUP_PACKAGE,
                "wanted": int(ctx.rule("wanted")),
                "text": fill(_lines(t, "collect", key), fills),
            },
            {"type": "lose_wanted", "text": fill(_lines(t, "lose_wanted", key), fills)},
        ],
    }


def _chase(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    ring = ctx.grid.ring(home.x, home.y, 150.0, 600.0)
    if not ring:
        return "no street 150 to 600 m from the contact"
    s = _pick(ring, key, "street")
    return {
        "reward": {"money": _money(_dist((home.x, home.y), (s.x, s.y)), step, 300)},
        "objectives": [
            {
                "type": "chase",
                "vehicle": {
                    "model": _pick(CHASE_CARS, key, "car"),
                    "at": [s.x, s.y],
                    "heading": s.heading,
                },
                "driver": _pick(ctx.thugs, key, "driver"),
                "speed": int(ctx.rule("chase_speed")),
                "escape_m": int(ctx.rule("escape_m")),
                "text": fill(_lines(t, "chase", key), blanks),
            },
        ],
    }


def _defend(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    yards = _others(ctx, home, 200.0, 3000.0, OPEN_GROUND_HOSTS)
    if not yards:
        return "no story place with open ground 200 m to 3 km away"
    a = _pick(yards, key, "yard")
    ctx.used_places.add(a.id)
    fills = {**blanks, "place": a.blank()}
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
        "text": fill(_lines(t, "defend", key), fills),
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
    }


def _visible(ctx: _Ctx, z: Zone, x: float, y: float) -> bool:
    """The zone the game shows at (x, y) is ``z``: the smallest box holding the point
    (then by id), as ``storymissions.zone_finder`` and the game pick it."""
    holding = [w for w in ctx.inputs.zones if w.holds(x, y)]
    return bool(holding) and min(holding, key=lambda w: (_area(w.box), w.id)).id == z.id


def _takeover(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    """One zone box: the start of the fight and the gang members who provoke it are
    street points where the map shows that box (not a box nested inside it), so the
    mission, its enemies and the stock war are all about the same box."""
    held = [
        z
        for z in ctx.inputs.zones
        if z.gang in ("ballas", "vagos")
        and z.strength > 0
        and z.id not in ctx.used_zones
        and _dist(z.centre, (home.x, home.y)) <= 1500.0
    ]
    if not held:
        return "no zone held by Ballas or Vagos within 1.5 km"
    held.sort(key=lambda z: (_dist(z.centre, (home.x, home.y)), z.id))
    usable = []
    for z in held:
        x1, y1, x2, y2 = z.box
        cx, cy = z.centre
        reach = math.hypot(x2 - x1, y2 - y1) / 2.0
        pts = [
            s
            for s in ctx.grid.ring(cx, cy, 0.0, reach)
            if z.holds(s.x, s.y) and _visible(ctx, z, s.x, s.y) and ctx.clear(s.x, s.y)
        ]
        if len(pts) < 3 and not ctx.inputs.streets:
            # A map with no streets known (no road data): points across the box.
            pts = [
                Street(round(x1 + i * 25.0, 1), round(y1 + j * 25.0, 1), 0.0, "box")
                for i in range(1, int((x2 - x1) // 25.0))
                for j in range(1, int((y2 - y1) // 25.0))
                if _visible(ctx, z, x1 + i * 25.0, y1 + j * 25.0)
                and ctx.clear(x1 + i * 25.0, y1 + j * 25.0)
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
        return "no zone held by Ballas or Vagos within 1.5 km with three street points inside it"
    z, at, group = _pick(usable, key, "zone")
    ctx.used_zones.add(z.id)
    fills = {**blanks, "district": (plain_name(z.name), "the neighborhood")}
    return {
        "reward": {"money": _money(_dist((home.x, home.y), (at.x, at.y)), step, 500)},
        "objectives": [
            {
                "type": "take_over_zone",
                "at": [at.x, at.y],
                "gang": z.gang,
                "strength": max(5, min(100, z.strength)),
                "provokers": len(group[: max(3, int(ctx.rule("provokers")))]),
                "provokers_at": [[q.x, q.y] for q in group[: max(3, int(ctx.rule("provokers")))]],
                "text": fill(_lines(t, "take_over_zone", key), fills),
            },
        ],
    }


def _race(
    ctx: _Ctx, t: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    s = ctx.grid.near(home.x, home.y, 300.0)
    if s is None:
        return "no street within 300 m of the contact"
    path = _course(ctx.inputs.graph, s.x, s.y, key)
    if not path:
        return "no road course of 1.2 to 4 km from the contact"
    length = _length(path)
    every = max(250.0, length / 13.0)
    points = _along(path, every)
    while len(points) > 14:
        every *= 1.15
        points = _along(path, every)
    head = (round(path[0][0], 1), round(path[0][1], 1))
    obs: list[dict[str, Any]] = [
        {
            "type": "go_to",
            "at": [head[0], head[1]],
            "radius": 8,
            "in_vehicle": True,
            "text": fill(_lines(t, "start", key), blanks),
        },
    ]
    for k, (x, y) in enumerate(points):
        last = k == len(points) - 1
        obs.append(
            {
                "type": "deliver" if last else "go_to",
                "at": [x, y],
                "radius": 8,
                "in_vehicle": True,
                "text": fill(_lines(t, "finish" if last else "checkpoint", f"{key}:{k}"), blanks),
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
        "reward": {"money": _money(length, step, 300)},
        "fail": ["time_out"],
        "objectives": obs,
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
            options.append((did, boxes, drops))
    if not options:
        return "no district within 2 km with three street points 150 m apart"
    did, boxes, drops = _pick(options, key, "district")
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
                "text": fill(_lines(t, "drop", f"{key}:{k}"), fills),
            }
        )
    obs.append({"type": "lose_wanted", "text": fill(_lines(t, "lose_wanted", key), fills)})
    return {"reward": {"money": _money(metres, step)}, "objectives": obs}


_BUILDERS = {
    "delivery": _delivery,
    "heat": _heat,
    "chase": _chase,
    "defend": _defend,
    "takeover": _takeover,
    "race": _race,
    "dealing": _dealing,
}


# ---- errands ---------------------------------------------------------------------------


def _errand_kinds() -> list[Mapping[str, Any]]:
    kinds: list[Mapping[str, Any]] = templates()["errands"]["kinds"]
    return kinds


def _errand(
    ctx: _Ctx, kind: Mapping[str, Any], home: _Spot, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    """An everyday errand: one of the map's shops of the kind near the contact (the
    nearest few, one chosen by hash): go in, buy something, come back out."""
    services = set(kind["services"])
    near = sorted(
        (
            s
            for s in ctx.inputs.shops
            if s.get("service") in services
            and _dist((float(s["x"]), float(s["y"])), (home.x, home.y)) <= ERRAND_REACH_M
        ),
        key=lambda s: (
            _dist((float(s["x"]), float(s["y"])), (home.x, home.y)),
            str(s.get("pick", "")),
        ),
    )[:3]
    if not near:
        return f"no {kind['id']} shop the build makes within 2.5 km of the contact"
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
    return {"reward": {"money": _money(metres, step)}, "objectives": [ob]}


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


def _briefing(kind: str, blanks: Mapping[str, Any], key: str) -> list[str]:
    lines = _pick(templates()["briefings"][kind], key, "briefing")
    return [fill(str(line), blanks) for line in lines]


def _ranked(
    inputs: StoryInputs, contact: str, used: Mapping[str, int], opening: bool
) -> list[Mapping[str, Any]]:
    def tie(t: Mapping[str, Any]) -> int:
        if inputs.number:
            return _hash(inputs.map_id, contact, t["id"], inputs.number)
        return _hash(inputs.map_id, contact, t["id"])

    return sorted(
        templates()["templates"],
        key=lambda t: (not (opening and t.get("opener")), used.get(t["id"], 0), tie(t)),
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
        "place": home.blank(),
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
) -> tuple[dict[str, Any], str, str] | str:
    """One mission's fields by template id or ``errand:<kind>``: (fields, template,
    title), or the reason it cannot be made."""
    if what.startswith("errand:"):
        kind = next((k for k in _errand_kinds() if k["id"] == what[7:]), None)
        if kind is None:
            return f"no errand kind {what[7:]}"
        built = _errand(ctx, kind, home, blanks, key, step)
        titles, template = kind["titles"], "errand"
    else:
        t = next((t for t in templates()["templates"] if t["id"] == what), None)
        if t is None:
            return f"no template {what}"
        built = _BUILDERS[what](ctx, t, home, blanks, key, step)
        titles, template = t["titles"], str(t["template"])
    if not isinstance(built, str):
        built = _reach_objectives(ctx, built)
    if isinstance(built, str):
        return built
    # The title by hash, one the story has not used yet when there is one.
    ranked = sorted(titles, key=lambda t: (_hash(key, "title", t), t))
    first = str(_pick(titles, key, "title"))
    fresh = [t for t in [first, *ranked] if fill(str(t), {}) not in avoid]
    return built, template, fill(str(fresh[0] if fresh else first), {})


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


def generate_story(
    inputs: StoryInputs, size: str = "medium", hand_numbers: Iterable[int] = ()
) -> StoryResult:
    """The generated chain for a map (see the module docstring)."""
    if size not in SIZES:
        raise ValueError(f"size: one of {', '.join(SIZES)}")
    table = templates()
    shape = table["sizes"][size]
    rows = _rows()
    ctx, result, with_spot = _setup(inputs)
    first = _hash(inputs.map_id, "first", inputs.number) % 3 if inputs.number else 0
    chosen = _spread(with_spot, inputs.start, int(shape["contacts"]), first)
    if not chosen:
        result.notes.append("no contact with a usable place: scan the story places first")
        return result
    ctx.used_places |= {s.id for _, s in chosen}  # contacts' own places last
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
    titles_used: set[str] = set()
    regular = 0
    gate: str | None = None
    prev_contact: Mapping[str, Any] | None = None
    full = False
    for ci, (contact, home) in enumerate(chosen):
        cid = str(contact["id"])
        cname = plain_name(contact.get("name"))
        blanks = _blanks(ctx, contact, home, prev_contact)
        slots = _slots(per_contact, errands) if ci == 0 else ["R"] * per_contact
        mine: list[str] = []
        kinds: set[str] = set()
        for slot in slots:
            step = len(result.missions)
            if slot == "R":
                tried = [
                    str(t["id"])
                    for t in _ranked(inputs, cid, used_templates, not result.missions)
                    if t["id"] not in kinds
                ]
                ctx.row = rows[difficulty_row(regular, planned)]
            else:
                tried = [slot]
                ctx.row = rows[0]
            made: tuple[dict[str, Any], str, str] | None = None
            what = ""
            for what in tried:
                key = _mission_key(inputs, cid, what)
                got = _build(ctx, what, home, blanks, key, step, titles_used)
                if isinstance(got, str):
                    result.skipped.append({"template": what, "contact": cid, "reason": got})
                    continue
                made = got
                break
            if made is None:
                continue
            try:
                number = next(numbers)
            except StopIteration:
                result.notes.append("the 64 mission numbers are used up")
                full = True
                break
            built, template, title = made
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
                doc["briefing"] = _briefing(kind_b, blanks, key)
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
                used_templates[what] = used_templates.get(what, 0) + 1
                kinds.add(what)
                regular += 1
            mine.append(mid)
        if mine:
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
    names = {t["id"] for t in order}
    for name in sorted(names - set(used_templates)):
        result.notes.append(f"template {name}: not used on this map")
    # ECONOMY (docs/spikes/72; owned by the economy work, saearth.generate.economy):
    # one factor per story scales every reward to the map's house prices.
    from saearth.generate import economy

    prices = inputs.house_prices or economy.rule_prices()
    scale = economy.fit_rewards(result.missions, [c["id"] for c in result.chain], size, prices)
    result.notes.append(f"rewards times {scale:.2f}, from {len(prices)} house prices")
    gives = first_gang_mission(result.missions, [c["id"] for c in result.chain], table)
    if gives is not None:
        points = int(table["rules"]["respect"]["first_gang_mission"])
        reward = dict(result.missions[gives].get("reward") or {})
        reward["respect"] = points
        result.missions[gives]["reward"] = reward
        result.notes.append(f"respect: {points} for {gives} (opens recruiting)")
    return result


def first_gang_mission(
    missions: Mapping[str, Mapping[str, Any]], order: Sequence[str], table: Mapping[str, Any]
) -> str | None:
    """The mission whose passing opens recruiting (owner, 2026-12-02: "They should give
    10 respect when you clear the first gang mission or something"): the first in play
    order made from a gang template (``rules.respect.gang_templates``), else the first
    that is not an errand; None for a story without missions."""
    gang = set(table["rules"]["respect"]["gang_templates"])
    ids = [m for m in order if m in missions]
    for m in ids:
        if missions[m].get("template") in gang:
            return m
    return next((m for m in ids if missions[m].get("template") != "errand"), None)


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
    and its briefing if it had one; its reward and its place in the chain stay), or
    the reason it cannot be. ``docs`` are the map's missions as they are now, ``order``
    the play order (``storymissions.story_order``); ``variant`` (from 1) makes each
    remake of the same mission another one. The same inputs give the same answer."""
    if what not in REMAKE_WHAT:
        return f"what: one of {', '.join(REMAKE_WHAT)}"
    doc = docs.get(mission_id)
    if doc is None:
        return f"this map has no mission {mission_id}"
    current = _current_kind(doc)
    if current not in _BUILDERS and not current.startswith("errand:"):
        return f"a {current} mission is not one the generator makes: change it by hand"
    ctx, _, with_spot = _setup(inputs)
    by_id = {str(c["id"]): (c, s) for c, s in with_spot}
    ctx.used_places |= {
        str((d.get("start") or {}).get("place")) for d in docs.values() if d.get("start")
    }
    cur_contact = str(doc.get("contact") or "")
    regular = [k for k in order if docs[k].get("template") != "errand"]
    shape = templates()["sizes"].get(size, templates()["sizes"]["medium"])
    planned = max(len(regular), int(shape["per_contact"]))
    if current.startswith("errand:"):
        ctx.row = _rows()[0]
    else:
        pos = regular.index(mission_id) if mission_id in regular else 0
        ctx.row = _rows()[difficulty_row(pos, planned)]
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
        options = [str(t["id"]) for t in templates()["templates"]]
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
    for cid in contacts:
        contact, home = by_id[cid]
        prev = next((known[b] for b in before if b in known and b != cid), None)
        blanks = _blanks(ctx, contact, home, prev)
        for k in kinds:
            for v in range(REMAKE_TRIES):
                key = _mission_key(inputs, cid, k) + f"|v{variant + v}"
                got = _build(ctx, k, home, blanks, key, step, titles)
                if isinstance(got, str):
                    reasons.append(got)
                    break
                built, template, title = got
                if what == "place" and built.get("objectives") == doc.get("objectives"):
                    continue
                fields: dict[str, Any] = {
                    "template": template,
                    "title": title,
                    "contact": cid,
                    "start": {"at": [home.x, home.y], "place": home.id, "heading": home.heading},
                    "objectives": built["objectives"],
                    "time_limit_s": int(built.get("time_limit_s", 0)),
                    "fail": list(built.get("fail", [])),
                }
                if doc.get("briefing"):
                    first = not doc.get("unlocks_after")
                    fields["briefing"] = _briefing("first" if first else "contact", blanks, key)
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
