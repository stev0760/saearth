"""Road signs from the map data and from rules (docs/spikes/35-road-signs-and-names.md).

Output is plain data (``RoadSignPlan``): sign posts with a kind, a face, a position in
local metres, a heading and the rule that made them. The writer side
(``saearth.build.glue.roadsignglue``) builds the sign models and placement files; this
module writes no file.

Kinds, each switchable in the rules (``roadsign kinds``) and capped (``roadsign caps``):

- ``control``: stop or give way. Mapped ``highway=stop`` / ``give_way`` nodes are signed
  on the approach they stand on (``stop=all``: every approach); where the data is
  silent, the approach of a minor road (``control minor``) at a junction with a road of
  a major class (``control major``) and no signals gets the region's fallback face.
- ``oneway``: a double-sided one-way board along the one-way street at its entry,
  readable by the crossing traffic; a no-entry board facing wrong-way traffic at its
  exit.
- ``dead_end``: at the entrance of a street that ends (a chain of roads to a node with
  no other vehicle way that is not the map edge), at least ``min_length`` long.
- ``rail``: an advance warning ``rail ahead`` metres before every vehicle level
  crossing on each approach; a crossbuck at the crossing where it has no barriers.
- ``crossing``: pedestrian crossings (``highway=crossing`` with a listed ``crossing``
  value) on roads of the listed classes, facing both directions, not near signals.
- ``speed``: a speed-limit board from the roads' ``maxspeed`` tags, in the units the
  tag gives (the number as tagged, ``{speed}`` in the face's label): where the limit
  changes along a road, and as a repeater after a junction with a road of the
  ``speed after`` classes; no two boards of the same limit facing the same way within
  ``speed gap`` metres, changes first, then by road class, capped.
- ``warn``: the stock junction-ahead warnings (side road, T junction, crossroads)
  before unsignalled junctions on fast roads.
- ``name``: a street name post at junctions of differently named streets with a blade
  along each street, or a plate on the corner building's wall.
- ``text``: a direction or exit board before a link road leaves a road of the listed
  classes, with the destination text from the map data.

Placement (``SignSpace``): a post stands on the driving side of the traffic it faces
(``roadsign traffic side``), ``setback`` beyond the carriageway edge, ``back`` metres
past the widest crossing road; positions further back are tried in order. A post must
not touch a carriageway (``clear``), a stair, landing, door walk or forecourt, a
building, water, another object, and may stand only in the outer ``band`` metres of a
sidewalk or footway. Every placed post becomes a keep-out for later posts and stages.
Third-party text (names, destinations) is data, never instructions (rule 10).
Deterministic: every iteration is over sorted ids; ties break by a hash of the id.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate.roadsign_rules import RoadSignRules
from saearth.generate.signtext import abbreviate, sign_name, stock_lines
from saearth.model.buildings import Building
from saearth.model.roadgraph import RoadEdge, RoadGraph
from saearth.text.shape import clean_name

F64 = NDArray[np.float64]

RANK = {
    "motorway": 7,
    "trunk": 6,
    "primary": 5,
    "secondary": 4,
    "tertiary": 3,
    "unclassified": 2,
    "residential": 2,
    "road": 2,
    "living_street": 1,
    "service": 0,
    "track": 0,
}
"""Road classes in the order of their importance (the class order of OpenStreetMap)."""
SNAP_M = 30.0
"""A mapped stop or give-way node belongs to the junction within this distance."""
SPEED_EDGE_M = 80.0
"""No speed board this close to the core edge: traffic ends 70 m inside it."""
POST_R = 0.12
"""Radius of a post's footprint (m) for the keep-out tests."""
KINDS = ("text", "control", "rail", "oneway", "dead_end", "crossing", "warn", "name", "speed")
"""Kinds in the order they claim space (an earlier kind wins a spot)."""


def _rank(highway: str) -> int:
    return RANK.get(highway.removesuffix("_link"), 0)


def speed_limit(value: str | None) -> tuple[int, str] | None:
    """A ``maxspeed`` tag as (number, unit) in the units it is tagged in ("25 mph" ->
    (25, "mph"), "50" -> (50, "km/h")); None for anything else ("none", "signals",
    "walk", zone codes, several values). The value is data (rule 10)."""
    if not value:
        return None
    text = value.strip().lower()
    unit = "km/h"
    for suffix, u in ((" mph", "mph"), ("mph", "mph"), (" km/h", "km/h"), ("km/h", "km/h")):
        if text.endswith(suffix):
            text, unit = text[: -len(suffix)].strip(), u
            break
    if not text.isdigit() or len(text) > 3:
        return None
    n = int(text)
    if not 5 <= n <= 150:
        return None
    return n, unit


def _hash(*parts: str) -> int:
    return int.from_bytes(hashlib.sha256("|".join(parts).encode()).digest()[:8], "big")


def heading_for(nx: float, ny: float) -> float:
    """Heading (degrees, counter-clockwise about +z) that turns a model's +y onto the
    unit direction (nx, ny): the sign models face +y."""
    return math.degrees(math.atan2(-nx, ny)) % 360.0


# --------------------------------------------------------------------------------------
# Where a post may stand
# --------------------------------------------------------------------------------------


class SignSpace:
    """The keep-outs of the lived-in kit (``kit_space.KitSpace``) read for sign posts:
    the walk layer only keeps the inner part of each walk free (a post may stand in its
    outer ``band`` metres, the kerb side of a sidewalk); posts placed join the object
    layer."""

    def __init__(self, space: Any, band: float, clear: float, object_margin: float = 0.3) -> None:
        self.space = space
        self.band = band
        self.clear = clear
        self.object_margin = object_margin

    @staticmethod
    def footprint(x: float, y: float, r: float = POST_R) -> F64:
        return np.array([[x, y], [x + r, y], [x - r, y], [x, y + r], [x, y - r]], dtype=np.float64)

    def reason(self, x: float, y: float, r: float = POST_R) -> str | None:
        sp = self.space
        pts = self.footprint(x, y, r)
        px, py = pts[:, 0], pts[:, 1]
        lo, hi = sp.extent
        if bool(((px < lo + 1) | (px > hi - 1) | (py < lo + 1) | (py > hi - 1)).any()):
            return "outside"
        if bool(sp.carriageway.hits(px, py, self.clear).any()):
            return "carriageway"
        if bool(sp.walk.hits(px, py, -self.band).any()):
            return "walk"
        if bool(sp.stair.hits(px, py, 0.2).any()):
            return "stair"
        if bool(sp.buildings.blocked(px, py, 0.3).any()):
            return "building"
        if bool(sp.water.wet(px, py).any()):
            return "water"
        for layer in sp.extra:
            # The drawn road surface (wider than its streets at a junction) is kept
            # as clear as the carriageways.
            margin = self.clear if layer.name == "carriageway" else 0.0
            if bool(layer.hits(px, py, margin).any()):
                return str(layer.name)
        if bool(sp.objects.hits(px, py, self.object_margin).any()):
            return "object"
        return None

    def take(self, x: float, y: float, r: float = POST_R) -> None:
        self.space.objects.add(x, y, r)


# --------------------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SignPost:
    id: str
    kind: str
    face: str
    """A face of the rules; for ``warn`` the stock model name; ``name``; ``text``."""
    x: float
    y: float
    heading: float
    """Degrees about +z turning the model's +y (its face) to the traffic it faces."""
    source: str
    """``mapped`` (the map data has the sign or its text) or ``rule``."""
    names: tuple[tuple[str, float], ...] = ()
    """Street name posts: (name, heading of the blade's face) per blade."""
    wall: bool = False
    """A street name plate on a building wall (no post)."""
    lines: tuple[str, ...] = ()
    """Text signs: the text lines as the map data gives them (cleaned)."""
    stock_text: tuple[str, ...] | None = None
    """Text signs: the lines as the stock sign effect stores them, or None (baked)."""
    face_normal: tuple[float, float] = (0.0, 1.0)


@dataclass
class RoadSignPlan:
    posts: list[SignPost] = field(default_factory=list)
    rejected: dict[str, dict[str, int]] = field(default_factory=dict)
    text_refused: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    candidates: dict[str, int] = field(default_factory=dict)
    stand_ins: dict[str, int] = field(default_factory=dict)
    """Names in a script no font draws: what stood in, or left off (by text)."""

    def reject(self, kind: str, why: str) -> None:
        row = self.rejected.setdefault(kind, {})
        row[why] = row.get(why, 0) + 1

    def counts(self) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for p in self.posts:
            row = out.setdefault(p.kind, {})
            row[p.source] = row.get(p.source, 0) + 1
        return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


@dataclass(frozen=True)
class RailCrossingIn:
    id: str
    road_edge: str
    x: float
    y: float
    s_road: float
    has_barriers: bool


@dataclass(frozen=True)
class PointIn:
    """A mapped node with tags (stop, give way, crossing)."""

    id: str
    x: float
    y: float
    tags: Mapping[str, str]


@dataclass
class SignInputs:
    graph: RoadGraph
    space: SignSpace
    stops: Sequence[PointIn] = ()
    """``highway=stop`` and ``give_way`` nodes."""
    crossings: Sequence[PointIn] = ()
    """``highway=crossing`` nodes."""
    node_tags: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    way_tags: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    lit: frozenset[str] = frozenset()
    """Junction nodes with traffic signals."""
    rail: Sequence[RailCrossingIn] = ()
    buildings: Sequence[Building] = ()
    stock_warnings: frozenset[str] = frozenset()
    """Stock warning models that passed the install check."""
    can_draw: Callable[[str], bool] | None = None
    """Whether the sign renderer's fonts draw a text; with it, a street or destination
    name in a script no font draws is replaced by ``signtext.sign_name`` (name:en,
    int_name, a Latin name:<lang>, a romanization) or left off (spike 40)."""


# --------------------------------------------------------------------------------------
# Geometry on the road graph
# --------------------------------------------------------------------------------------


def _away(edge: RoadEdge, node: str) -> F64:
    """The edge's points starting at ``node``."""
    p = np.asarray(edge.points, dtype=np.float64)[:, :2]
    return p if edge.start == node else p[::-1]


def _cum(p: F64) -> F64:
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])


def point_at(p: F64, s: float) -> tuple[F64, F64]:
    """Point and unit tangent (direction of increasing ``s``) at arc length ``s``."""
    c = _cum(p)
    s = min(max(s, 0.0), float(c[-1]))
    k = int(np.searchsorted(c, s, side="right")) - 1
    k = min(max(k, 0), len(p) - 2)
    seg = p[k + 1] - p[k]
    ln = float(np.hypot(*seg)) or 1.0
    t = (s - c[k]) / ln
    return p[k] + seg * t, seg / ln


def _poly_dist(p: F64, x: float, y: float) -> float:
    """Distance from (x, y) to the polyline ``p``."""
    a, b = p[:-1], p[1:]
    d = b - a
    l2 = np.maximum((d * d).sum(axis=1), 1e-12)
    t = np.clip(((np.array([x, y]) - a) * d).sum(axis=1) / l2, 0.0, 1.0)
    q = a + t[:, None] * d
    return float(np.hypot(q[:, 0] - x, q[:, 1] - y).min())


def _right(d: F64) -> F64:
    return np.array([d[1], -d[0]])


@dataclass
class _Junctions:
    edges: dict[str, list[RoadEdge]]
    xy: dict[str, tuple[float, float]]
    boundary: set[str]


def _junctions(graph: RoadGraph) -> _Junctions:
    inc: dict[str, list[RoadEdge]] = {}
    for e in sorted(graph.edges, key=lambda q: q.id):
        if not e.for_vehicles or e.tunnel:
            continue
        inc.setdefault(e.start, []).append(e)
        if e.end != e.start:
            inc.setdefault(e.end, []).append(e)
    xy = {n.id: (n.x, n.y) for n in graph.nodes}
    boundary = {n.id for n in graph.nodes if n.boundary}
    return _Junctions(inc, xy, boundary)


def _towards(e: RoadEdge, node: str) -> bool:
    """Traffic on ``e`` may travel towards ``node``."""
    return not e.oneway or e.end == node


class _Planner:
    def __init__(self, inputs: SignInputs, rules: RoadSignRules, extent: tuple[float, float]):
        self.inp = inputs
        self.rules = rules
        self.extent = extent
        self.j = _junctions(inputs.graph)
        self.plan = RoadSignPlan()
        self.right_hand = rules.right_hand
        self.setback = rules.num("place", "setback", 0.45)
        self.back = rules.num("place", "back", 2.0)
        self.bottom = rules.num("place", "bottom", 2.1)
        self.edge_m = rules.num("place", "edge", 40.0)
        self.tries = [float(v) for v in rules.words("place", "tries", "0,2,4,7")]
        self.caps = {k: int(v) for k, v in rules.sections.get("caps", {}).items()}
        self.per_tile: dict[int, int] = {}
        self.taken_ids: set[str] = set()

    # -- helpers -------------------------------------------------------------------
    def shown(self, name: str | None, tags: Mapping[str, str]) -> str | None:
        """The text a sign shows for a mapped name (see ``SignInputs.can_draw``)."""
        if self.inp.can_draw is None:
            return clean_name(name)
        text, source = sign_name(name, tags, self.inp.can_draw)
        if source not in ("name", "no name"):
            key = f"name {source}" if text is not None else "name left off (no font)"
            self.plan.stand_ins[key] = self.plan.stand_ins.get(key, 0) + 1
        return text

    def kind_on(self, kind: str) -> bool:
        return self.rules.get("kinds", kind, "yes") == "yes"

    def near_edge(self, x: float, y: float) -> bool:
        lo, hi = self.extent
        m = self.edge_m
        return x < lo + m or x > hi - m or y < lo + m or y > hi - m

    def side(self, travel: F64) -> F64:
        """Unit vector to the driving side of traffic travelling ``travel``."""
        r = _right(travel)
        return r if self.right_hand else -r

    def degree(self, node: str) -> int:
        return len(self.j.edges.get(node, ()))

    def widest_other(self, node: str, edge: RoadEdge) -> float:
        others = [e.width_m / 2 for e in self.j.edges.get(node, ()) if e.id != edge.id]
        return max(others) if others else 0.0

    def count(self, kind: str) -> int:
        return sum(1 for p in self.plan.posts if p.kind == kind)

    def capped(self, kind: str) -> bool:
        cap = self.caps.get({"name": "names"}.get(kind, kind))
        if cap is not None and self.count(kind) >= cap:
            return True
        return len(self.plan.posts) >= self.caps.get("total", 10**9) and kind != "text"

    def tile_full(self, x: float, y: float) -> bool:
        from saearth.model import coords

        t = coords.tile_index(x, y)
        return self.per_tile.get(t, 0) >= self.caps.get("per_tile", 10**9)

    def place(
        self,
        kind: str,
        pid: str,
        face: str,
        options: Iterable[tuple[float, float]],
        normal: tuple[float, float],
        source: str,
        *,
        heading: float | None = None,
        r: float = POST_R,
        free: bool = False,
        **extra: Any,
    ) -> SignPost | None:
        """The first free option becomes the post; else the reason of the last one."""
        if pid in self.taken_ids:
            return None
        self.plan.candidates[kind] = self.plan.candidates.get(kind, 0) + 1
        if self.capped(kind):
            self.plan.reject(kind, "over the cap")
            return None
        from saearth.model import coords

        why = "no option"
        for x, y in options:
            if not coords.in_core_box(x, y):
                why = "outside the core box"
                continue
            if self.tile_full(x, y):
                why = "over the tile cap"
                continue
            why = "" if free else (self.inp.space.reason(x, y, r) or "")
            if why:
                continue
            self.inp.space.take(x, y, r)
            t = coords.tile_index(x, y)
            self.per_tile[t] = self.per_tile.get(t, 0) + 1
            post = SignPost(
                pid,
                kind,
                face,
                float(x),
                float(y),
                heading if heading is not None else heading_for(*normal),
                source,
                face_normal=(float(normal[0]), float(normal[1])),
                **extra,
            )
            self.plan.posts.append(post)
            self.taken_ids.add(pid)
            return post
        self.plan.reject(kind, why)
        return None

    def approach_options(
        self, node: str, edge: RoadEdge, extra: float = 0.0, offset: float = 0.0
    ) -> tuple[list[tuple[float, float]], F64]:
        """Spots on the driving side of traffic arriving at ``node`` along ``edge``,
        and the unit direction from the node along the edge (the face looks that way)."""
        p = _away(edge, node)
        length = float(_cum(p)[-1])
        base = self.widest_other(node, edge) + self.back + extra
        out = []
        u_first = None
        for t in self.tries:
            s = base + t
            if s > length - 1.0:
                break
            q, u = point_at(p, s)
            if u_first is None:
                u_first = u
            travel = -u
            o = q + self.side(travel) * (edge.width_m / 2 + self.setback + offset)
            out.append((float(o[0]), float(o[1])))
        if u_first is None:
            _, u_first = point_at(p, min(base, length / 2))
        return out, u_first

    # -- kinds ---------------------------------------------------------------------
    def control(self) -> None:
        """Stop and give-way posts from ``junctioncontrol.decide``: mapped, minor roads
        onto a main road, all-way stops; most important junctions first."""
        from saearth.generate.junctioncontrol import decide

        cp = decide(self.inp.graph, self.rules, self.extent, stops=self.inp.stops, lit=self.inp.lit)
        for why, n in sorted(cp.rejected.items()):
            for _ in range(n):
                self.plan.reject("control", why)
        by_id = {e.id: e for es in self.j.edges.values() for e in es}
        jobs = [(node, eid, face, "mapped") for node, eid, face in cp.mapped]
        done = {(node, eid) for node, eid, _, _ in jobs}
        jobs += [(node, eid, cp.fallback, "rule") for node, eid in cp.minor]
        for node, src in cp.all_way.items():
            if src == "rule":
                jobs += [(node, eid, "stop", "rule") for eid in cp.all_way_approaches[node]]
        for node, eid, face, src in jobs:
            if src == "rule" and (node, eid) in done:
                continue
            done.add((node, eid))
            opts, u = self.approach_options(node, by_id[eid])
            self.place("control", f"rsign/{face}/{node}/{eid}", face, opts, (u[0], u[1]), src)

    def oneway(self) -> None:
        skip = {
            "motorway",
            "motorway_link",
            "trunk_link",
            "primary_link",
            "secondary_link",
            "tertiary_link",
            "service",
            "track",
        }
        for e in sorted(self.inp.graph.edges, key=lambda q: q.id):
            if not e.for_vehicles or not e.oneway or e.highway in skip or e.divided:
                continue
            for node, entry in ((e.start, True), (e.end, False)):
                if self.degree(node) < 3 or node in self.j.boundary:
                    continue
                x, y = self.j.xy[node]
                if self.near_edge(x, y):
                    continue
                p = _away(e, node)
                if float(_cum(p)[-1]) < 12.0:
                    continue
                s = self.widest_other(node, e) + self.back
                q, u = point_at(p, s)
                if entry:
                    # Along the street at its entry, both faces readable by the crossing
                    # traffic; the front's arrow points the way the traffic goes.
                    travel = u
                    o = q + self.side(travel) * (e.width_m / 2 + self.setback)
                    n = _right(u)
                    self.place(
                        "oneway",
                        f"rsign/oneway/{node}/{e.id}",
                        "one_way_r",
                        [(o[0], o[1])],
                        (n[0], n[1]),
                        "mapped",
                    )
                else:
                    # Facing a driver who would turn into the street the wrong way.
                    travel = u
                    opts = []
                    for t in self.tries:
                        qq, uu = point_at(p, s + t)
                        oo = qq + self.side(uu) * (e.width_m / 2 + self.setback)
                        opts.append((oo[0], oo[1]))
                    self.place(
                        "oneway",
                        f"rsign/no_entry/{node}/{e.id}",
                        "no_entry",
                        opts,
                        (-u[0], -u[1]),
                        "mapped",
                    )

    def dead_end(self) -> None:
        classes = set(self.rules.words("dead_end", "classes"))
        min_len = self.rules.num("dead_end", "min_length", 60.0)
        leaves = sorted(
            n for n, es in self.j.edges.items() if len(es) == 1 and n not in self.j.boundary
        )
        for leaf in leaves:
            x, y = self.j.xy[leaf]
            if self.near_edge(x, y):
                continue
            node, edge, length = leaf, self.j.edges[leaf][0], 0.0
            ok = True
            for _ in range(50):
                if edge.highway not in classes:
                    ok = False
                    break
                length += edge.length
                nxt = edge.other(node)
                if self.degree(nxt) >= 3:
                    node = nxt
                    break
                if self.degree(nxt) != 2 or nxt in self.j.boundary:
                    ok = False
                    break
                edge = next(e for e in self.j.edges[nxt] if e.id != edge.id)
                node = nxt
            else:
                ok = False
            if not ok or length < min_len or self.degree(node) < 3:
                continue
            p = _away(edge, node)
            s = self.widest_other(node, edge) + self.back
            opts = []
            u0 = None
            for t in self.tries:
                if s + t > float(_cum(p)[-1]) - 1.0:
                    break
                q, u = point_at(p, s + t)
                u0 = u if u0 is None else u0
                o = q + self.side(u) * (edge.width_m / 2 + self.setback)
                opts.append((o[0], o[1]))
            if u0 is None:
                continue
            mapped = self.inp.node_tags.get(leaf, {}).get("noexit") == "yes"
            self.place(
                "dead_end",
                f"rsign/dead_end/{node}/{edge.id}",
                "dead_end",
                opts,
                (-u0[0], -u0[1]),
                "mapped" if mapped else "rule",
            )

    def rail(self) -> None:
        ahead = self.rules.num("rail", "ahead", 60.0)
        edges = {e.id: e for e in self.inp.graph.edges}
        for c in sorted(self.inp.rail, key=lambda q: q.id):
            e = edges.get(c.road_edge)
            if e is None or not e.for_vehicles or e.highway in ("service", "track"):
                continue
            p = np.asarray(e.points, dtype=np.float64)[:, :2]
            length = float(_cum(p)[-1])
            for sign, label in ((-1.0, "a"), (1.0, "b")):
                if e.oneway and sign > 0:
                    continue  # traffic only travels with increasing s
                opts = []
                n0 = None
                for back in (ahead, ahead * 0.75, ahead * 0.5, 25.0):
                    s = c.s_road + sign * back
                    if not 5.0 <= s <= length - 5.0:
                        continue
                    q, tan = point_at(p, s)
                    travel = tan * (-sign)
                    n0 = -travel if n0 is None else n0
                    o = q + self.side(travel) * (e.width_m / 2 + self.setback)
                    opts.append((o[0], o[1]))
                if n0 is not None:
                    self.place(
                        "rail",
                        f"rsign/rail/{c.id}/{label}",
                        "rail_ahead",
                        opts,
                        (n0[0], n0[1]),
                        "mapped",
                    )
                if not c.has_barriers:
                    s = c.s_road + sign * 4.0
                    if 0.0 <= s <= length:
                        q, tan = point_at(p, s)
                        travel = tan * (-sign)
                        o = q + self.side(travel) * (e.width_m / 2 + self.setback)
                        self.place(
                            "rail",
                            f"rsign/crossbuck/{c.id}/{label}",
                            "crossbuck",
                            [(o[0], o[1])],
                            (-travel[0], -travel[1]),
                            "mapped",
                        )

    def crossing(self) -> None:
        classes = set(self.rules.words("crossing", "classes"))
        values = set(self.rules.words("crossing", "values"))
        lit = [self.j.xy[n] for n in sorted(self.inp.lit) if n in self.j.xy]
        lit_arr = np.array(lit) if lit else np.zeros((0, 2))
        roads = [
            e
            for e in sorted(self.inp.graph.edges, key=lambda q: q.id)
            if e.for_vehicles and e.highway in classes
        ]
        # Each road's points and its box grown by 2 m, made once: the same sums as the
        # test below made per crossing, and the roads whose box holds the crossing are
        # then measured in their order as before.
        # (Roads whose points do not make an (n, 2) array keep the old test, road by road.)
        try:
            road_pts = [np.asarray(e.points, dtype=np.float64)[:, :2] for e in roads]
            boxed = all(p.ndim == 2 and p.shape[0] and p.shape[1] == 2 for p in road_pts)
        except (ValueError, TypeError, IndexError):
            boxed = False
        if boxed and roads:
            bx0 = np.array([p[:, 0].min() for p in road_pts], dtype=np.float64) - 2
            bx1 = np.array([p[:, 0].max() for p in road_pts], dtype=np.float64) + 2
            by0 = np.array([p[:, 1].min() for p in road_pts], dtype=np.float64) - 2
            by1 = np.array([p[:, 1].max() for p in road_pts], dtype=np.float64) + 2
        for pt in sorted(self.inp.crossings, key=lambda q: q.id):
            if pt.tags.get("crossing", "yes") not in values:
                continue
            if (
                len(lit_arr)
                and float(np.hypot(lit_arr[:, 0] - pt.x, lit_arr[:, 1] - pt.y).min()) < 40.0
            ):
                continue
            if self.near_edge(pt.x, pt.y):
                continue
            best = None
            if boxed and roads:
                near = np.flatnonzero((bx0 <= pt.x) & (pt.x <= bx1) & (by0 <= pt.y) & (pt.y <= by1))
                pairs: list[tuple[RoadEdge, F64 | None]] = [
                    (roads[i], road_pts[i]) for i in near.tolist()
                ]
            else:
                pairs = [(e, None) for e in roads]
            for e, p in pairs:
                if p is None:
                    p = np.asarray(e.points, dtype=np.float64)[:, :2]
                    if not (
                        p[:, 0].min() - 2 <= pt.x <= p[:, 0].max() + 2
                        and p[:, 1].min() - 2 <= pt.y <= p[:, 1].max() + 2
                    ):
                        continue
                c = _cum(p)
                for k in range(len(p) - 1):
                    a, b = p[k], p[k + 1]
                    d = b - a
                    l2 = float(d @ d) or 1e-12
                    t = min(max(float((np.array([pt.x, pt.y]) - a) @ d) / l2, 0.0), 1.0)
                    dist = float(np.hypot(*(a + t * d - np.array([pt.x, pt.y]))))
                    if dist < 1.5 and (best is None or dist < best[0]):
                        best = (dist, e, float(c[k] + t * math.sqrt(l2)))
            if best is None:
                continue
            _, e, s0 = best
            p = np.asarray(e.points, dtype=np.float64)[:, :2]
            length = float(_cum(p)[-1])
            for sign, label in ((-1.0, "a"), (1.0, "b")):
                if e.oneway and sign > 0:
                    continue
                opts = []
                n0 = None
                for back in (1.5, 3.0, 5.0):
                    s = s0 + sign * back
                    if not 0.0 <= s <= length:
                        continue
                    q, tan = point_at(p, s)
                    travel = tan * (-sign)
                    n0 = -travel if n0 is None else n0
                    o = q + self.side(travel) * (e.width_m / 2 + self.setback)
                    opts.append((o[0], o[1]))
                if n0 is not None:
                    self.place(
                        "crossing",
                        f"rsign/crossing/{pt.id}/{label}",
                        "crossing",
                        opts,
                        (n0[0], n0[1]),
                        "mapped",
                    )

    def speed(self) -> None:
        r = self.rules
        classes = set(r.words("speed", "classes"))
        after = set(r.words("speed", "after"))
        ahead = r.num("speed", "ahead", 40.0)
        gap = r.num("speed", "gap", 300.0)
        face = r.get("speed", "face", "speed")
        if face not in r.faces:
            return

        def limit(e: RoadEdge) -> tuple[int, str] | None:
            return speed_limit(self.inp.way_tags.get(e.source_id, {}).get("maxspeed"))

        def continuing(node: str, e: RoadEdge) -> RoadEdge | None:
            """The road traffic comes from into ``e`` at ``node``: the other edge there of
            the same name, else the straightest; None at a junction of unnamed roads."""
            others = [o for o in self.j.edges.get(node, ()) if o.id != e.id and _towards(o, node)]
            if not others:
                return None
            same = [o for o in others if o.name and o.name == e.name]
            if same:
                return min(same, key=lambda o: o.id)
            if len(others) > 1:
                return None
            return others[0]

        # (priority, hash, id, node, edge, limit, why)
        order = []
        for e in sorted(self.inp.graph.edges, key=lambda q: q.id):
            if not e.for_vehicles or e.tunnel or e.highway not in classes:
                continue
            lim = limit(e)
            if lim is None:
                continue
            for node in (e.start, e.end):
                if e.oneway and node != e.start:
                    continue  # traffic leaves only from the start of a one-way edge
                if node in self.j.boundary:
                    continue
                x, y = self.j.xy[node]
                if self.near_edge(x, y):
                    continue
                prev = continuing(node, e)
                prev_lim = limit(prev) if prev is not None else None
                if prev_lim is not None and prev_lim != lim:
                    why = 0  # the limit changes here
                elif self.degree(node) >= 3 and any(
                    o.id != e.id
                    and o.source_id != e.source_id
                    and not (o.name and o.name == e.name)
                    and o.highway.removesuffix("_link") in after
                    for o in self.j.edges[node]
                ):
                    why = 1  # a repeater after a major junction
                else:
                    continue
                order.append((why, -_rank(e.highway), _hash(node, e.id), node, e, lim))
        placed: list[tuple[float, float, float, float, tuple[int, str]]] = []
        for _why, _, _, node, e, lim in sorted(order, key=lambda q: q[:3]):
            p = _away(e, node)
            length = float(_cum(p)[-1])
            s0 = self.widest_other(node, e) + ahead
            if s0 > length - 5.0:
                s0 = max(self.widest_other(node, e) + self.back, length / 2)
                if s0 > length - 2.0:
                    self.plan.reject("speed", "road too short")
                    continue
            q0, u0 = point_at(p, s0)
            lo, hi = self.extent
            if min(q0[0] - lo, hi - q0[0], q0[1] - lo, hi - q0[1]) < SPEED_EDGE_M:
                continue  # traffic paths end 70 m inside the edge (mapedge)
            if any(
                v == lim
                and float(np.hypot(px - q0[0], py - q0[1])) < gap
                and ux * u0[0] + uy * u0[1] > 0.7
                for px, py, ux, uy, v in placed
            ):
                continue
            opts = []
            for t in self.tries:
                if s0 + t > length - 1.0:
                    break
                q, u = point_at(p, s0 + t)
                o = q + self.side(u) * (e.width_m / 2 + self.setback)
                opts.append((o[0], o[1]))
            post = self.place(
                "speed",
                f"rsign/speed/{node}/{e.id}",
                f"{face}:{lim[0]}{'mph' if lim[1] == 'mph' else ''}",
                opts,
                (-u0[0], -u0[1]),
                "mapped",
            )
            if post is not None:
                placed.append((float(q0[0]), float(q0[1]), float(u0[0]), float(u0[1]), lim))

    def warn(self) -> None:
        r = self.rules
        min_speed = r.num("warn", "min_speed", 70.0)
        ahead = r.num("warn", "ahead", 110.0)
        classes = set(r.words("warn", "classes"))
        models = {k: r.get("warn", k, "") for k in ("side", "tee", "cross")}
        for node in sorted(n for n, es in self.j.edges.items() if len(es) >= 3):
            if node in self.inp.lit or node in self.j.boundary:
                continue
            x, y = self.j.xy[node]
            if self.near_edge(x, y):
                continue
            roads = [
                e
                for e in self.j.edges[node]
                if _rank(e.highway) >= 1 and e.highway not in ("service", "track")
            ]
            if len(roads) < 3:
                continue
            for e in roads:
                if e.highway not in classes or e.speed_kmh < min_speed or not _towards(e, node):
                    continue
                p = _away(e, node)
                if float(_cum(p)[-1]) < ahead + 15.0:
                    continue
                _, u = point_at(p, 8.0)
                others = [o for o in roads if o.id != e.id]
                if len(others) >= 3:
                    shape = "cross"
                else:
                    dirs = [point_at(_away(o, node), 8.0)[1] for o in others]
                    shape = (
                        "tee"
                        if float(dirs[0] @ dirs[1]) < -0.7 and abs(float(dirs[0] @ u)) < 0.5
                        else "side"
                    )
                model = models.get(shape, "")
                if not model or model.lower() not in self.inp.stock_warnings:
                    continue
                opts = []
                n0 = None
                for back in (ahead, ahead + 10.0, ahead - 15.0):
                    q, t = point_at(p, back)
                    travel = -t
                    n0 = t if n0 is None else n0
                    o = q + self.side(travel) * (e.width_m / 2 + self.setback + 0.3)
                    opts.append((o[0], o[1]))
                assert n0 is not None
                # The stock warning faces its model's +x.
                h = math.degrees(math.atan2(n0[1], n0[0])) % 360.0
                self.place(
                    "warn",
                    f"rsign/warn/{node}/{e.id}",
                    model,
                    opts,
                    (n0[0], n0[1]),
                    "rule",
                    heading=h,
                )

    def names(self) -> None:
        r = self.rules
        classes = set(r.words("names", "classes"))
        mount = r.get("names", "mount", "auto")
        reach = r.num("names", "wall_reach", 4.0)
        table = r.abbreviations
        order = []
        for node in sorted(n for n, es in self.j.edges.items() if len(es) >= 3):
            if node in self.j.boundary:
                continue
            x, y = self.j.xy[node]
            if self.near_edge(x, y):
                continue
            named: dict[str, RoadEdge] = {}
            for e in sorted(self.j.edges[node], key=lambda q: (-_rank(q.highway), q.id)):
                if e.highway not in classes:
                    continue
                nm = self.shown(e.name, self.inp.way_tags.get(e.source_id, {}))
                if nm is None:
                    continue
                nm = abbreviate(nm, table)
                named.setdefault(nm, e)
            if len(named) < 2:
                continue
            ranks = sorted((_rank(e.highway) for e in named.values()), reverse=True)
            order.append((-(ranks[0] + ranks[1]), _hash(node), node, named))
        walls = _WallIndex(self.inp.buildings) if mount in ("auto", "wall") else None
        for _, _, node, named in sorted(order):
            (na, ea), (nb, eb) = list(named.items())[:2]
            _, ua = point_at(_away(ea, node), 6.0)
            _, ub = point_at(_away(eb, node), 6.0)
            bis = ua + ub
            if float(np.hypot(*bis)) < 0.2:
                bis = _right(ua)
            bis = bis / float(np.hypot(*bis))
            half = max(ea.width_m, eb.width_m) / 2
            sin_half = max(math.sqrt(max((1.0 - float(ua @ ub)) / 2.0, 0.0)), 0.35)
            base = (half + self.setback + 0.4) / sin_half
            nx, ny = self.j.xy[node]
            if walls is not None:
                hit = walls.nearest(nx + bis[0] * base, ny + bis[1] * base, reach)
                if hit is not None:
                    (wx, wy), (wnx, wny) = hit
                    # The plate names the street that runs along this wall.
                    along = np.array([wny, -wnx])
                    nm = na if abs(float(along @ ua)) >= abs(float(along @ ub)) else nb
                    self.place(
                        "name",
                        f"rsign/name/{node}",
                        "name",
                        [(wx + wnx * 0.25, wy + wny * 0.25)],
                        (wnx, wny),
                        "mapped",
                        names=((nm, heading_for(wnx, wny)),),
                        wall=True,
                        r=0.05,
                        free=True,
                    )
                    if f"rsign/name/{node}" in self.taken_ids:
                        continue
                    if mount == "wall":
                        continue
            opts = [(nx + bis[0] * base * f, ny + bis[1] * base * f) for f in (1.0, 1.25, 1.5)]
            na_n, nb_n = _right(ua), _right(ub)
            self.place(
                "name",
                f"rsign/name/{node}",
                "name",
                opts,
                (float(bis[0]), float(bis[1])),
                "mapped",
                names=((na, heading_for(na_n[0], na_n[1])), (nb, heading_for(nb_n[0], nb_n[1]))),
            )

    def text(self) -> None:
        r = self.rules
        classes = set(r.words("exit", "classes"))
        ahead = r.num("exit", "ahead", 150.0)
        word = r.get("exit", "exit_word", "EXIT")
        bw = r.get("exit", "size", "4.4x2.2").partition("x")[0]
        board_w = float(bw)
        table = r.abbreviations
        seen: set[tuple[str, tuple[str, ...]]] = set()
        for link in sorted(self.inp.graph.edges, key=lambda q: q.id):
            if not link.highway.endswith("_link") or not link.for_vehicles:
                continue
            node = link.start
            if link.oneway is False and self.degree(link.end) >= 3 and self.degree(node) < 3:
                node = link.end
            tags = self.inp.way_tags.get(link.source_id, {})
            ntags = self.inp.node_tags.get(node, {})
            refs = [v.strip() for v in tags.get("destination:ref", "").split(";") if v.strip()]
            dests = [
                v.strip()
                for v in tags.get("destination", ntags.get("exit_to", "")).split(";")
                if v.strip()
            ]
            jref = tags.get("junction:ref") or (
                ntags.get("ref") if ntags.get("highway") == "motorway_junction" else None
            )
            if not refs and not dests:
                continue
            main = [
                e
                for e in self.j.edges.get(node, ())
                if not e.highway.endswith("_link")
                and e.highway in classes
                and _towards(e, node)
                and e.id != link.id
            ]
            if not main:
                continue
            m = max(main, key=lambda e: (_rank(e.highway), e.length, e.id))
            lines: list[str] = []
            if jref:
                lines.append(f"{word} {jref}")
            if refs:
                lines.append(" ".join(refs[:2]))
            lines += dests[: 4 - len(lines)]
            lines = [ln for ln in (self.shown(x, {}) for x in lines) if ln][:4]
            key = (node, tuple(lines))
            if key in seen or not lines:
                continue
            seen.add(key)
            stock, why = stock_lines(lines, table)
            if stock is None:
                self.plan.text_refused[why or "?"] = self.plan.text_refused.get(why or "?", 0) + 1
            p = _away(m, node)
            length = float(_cum(p)[-1])
            opts = []
            n0 = None
            for back in (ahead, ahead * 0.7, ahead * 0.5, 40.0):
                if back > length - 5.0:
                    continue
                q, t = point_at(p, back)
                travel = -t
                n0 = t if n0 is None else n0
                o = q + self.side(travel) * (m.width_m / 2 + self.setback + 1.0 + board_w / 2)
                opts.append((o[0], o[1]))
            if n0 is None:
                self.plan.reject("text", "main road too short before the exit")
                continue
            self.place(
                "text",
                f"rsign/text/{node}/{link.id}",
                "text",
                opts,
                (n0[0], n0[1]),
                "mapped",
                r=0.5,
                lines=tuple(lines),
                stock_text=stock,
            )


class _WallIndex:
    """Building walls for street name plates: the nearest wall point and its outward
    normal within a reach."""

    def __init__(self, buildings: Sequence[Building]) -> None:
        segs = []
        for b in sorted(buildings, key=lambda q: q.id):
            ring = np.asarray(b.outer, dtype=np.float64)[:, :2]
            for k in range(len(ring)):
                a, c = ring[k], ring[(k + 1) % len(ring)]
                if float(np.hypot(*(c - a))) >= 2.0:
                    segs.append((a, c))
        self.a = np.array([s[0] for s in segs]).reshape(-1, 2)
        self.b = np.array([s[1] for s in segs]).reshape(-1, 2)
        self._cells: dict[tuple[int, int], list[int]] | None = None
        self._finite = bool(np.isfinite(self.a).all() and np.isfinite(self.b).all())

    CELL = 16.0

    def _grid(self) -> dict[tuple[int, int], list[int]]:
        """Each wall by the cells its box covers (made at the first query), the walls of
        a cell in their order."""
        if self._cells is None:
            cells: dict[tuple[int, int], list[int]] = {}
            lo = np.floor(np.minimum(self.a, self.b) / self.CELL).astype(np.int64).tolist()
            hi = np.floor(np.maximum(self.a, self.b) / self.CELL).astype(np.int64).tolist()
            for i, ((cx0, cy0), (cx1, cy1)) in enumerate(zip(lo, hi, strict=True)):
                for cx in range(cx0, cx1 + 1):
                    for cy in range(cy0, cy1 + 1):
                        cells.setdefault((cx, cy), []).append(i)
            self._cells = cells
        return self._cells

    def nearest(
        self, x: float, y: float, reach: float
    ) -> tuple[tuple[float, float], tuple[float, float]] | None:
        """The wall point nearest (x, y) within ``reach`` and the wall's outward normal.
        Only the walls whose box comes within ``reach`` (plus a rounding margin) of the
        point are measured, in their order: the nearest point of any other wall is
        further than ``reach``, so the answer is the same as measuring every wall."""
        if not len(self.a):
            return None
        if not (self._finite and math.isfinite(x) and math.isfinite(y) and math.isfinite(reach)):
            return self._nearest_all(x, y, reach)
        r = reach + 1e-6 * (1.0 + abs(x) + abs(y) + abs(reach)) + 1e-9
        c = self.CELL
        qx0, qx1 = math.floor((x - r) / c), math.floor((x + r) / c)
        qy0, qy1 = math.floor((y - r) / c), math.floor((y + r) / c)
        if (qx1 - qx0 + 1) * (qy1 - qy0 + 1) > 256:
            return self._nearest_all(x, y, reach)
        grid = self._grid()
        found: set[int] = set()
        for cx in range(qx0, qx1 + 1):
            for cy in range(qy0, qy1 + 1):
                found.update(grid.get((cx, cy), ()))
        if not found:
            return None
        idx = np.array(sorted(found), dtype=np.int64)
        a, b = self.a[idx], self.b[idx]
        d = b - a
        l2 = np.maximum((d * d).sum(axis=1), 1e-12)
        t = np.clip(((np.array([x, y]) - a) * d).sum(axis=1) / l2, 0.1, 0.9)
        q = a + t[:, None] * d
        dist = np.hypot(q[:, 0] - x, q[:, 1] - y)
        k = int(np.argmin(dist))
        if float(dist[k]) > reach:
            return None
        ln = math.sqrt(float(l2[k]))
        n = (float(d[k, 1] / ln), float(-d[k, 0] / ln))
        return (float(q[k, 0]), float(q[k, 1])), n

    def _nearest_all(
        self, x: float, y: float, reach: float
    ) -> tuple[tuple[float, float], tuple[float, float]] | None:
        """``nearest`` measuring every wall (the reference)."""
        if not len(self.a):
            return None
        d = self.b - self.a
        l2 = np.maximum((d * d).sum(axis=1), 1e-12)
        t = np.clip(((np.array([x, y]) - self.a) * d).sum(axis=1) / l2, 0.1, 0.9)
        q = self.a + t[:, None] * d
        dist = np.hypot(q[:, 0] - x, q[:, 1] - y)
        k = int(np.argmin(dist))
        if float(dist[k]) > reach:
            return None
        ln = math.sqrt(float(l2[k]))
        # Outward normal of a counter-clockwise ring: the right of its direction.
        n = (float(d[k, 1] / ln), float(-d[k, 0] / ln))
        return (float(q[k, 0]), float(q[k, 1])), n


def plan_road_signs(
    inputs: SignInputs, rules: RoadSignRules, extent: tuple[float, float]
) -> RoadSignPlan:
    """Every kind the rules switch on, in ``KINDS`` order (see the module docstring)."""
    pl = _Planner(inputs, rules, extent)
    for kind in KINDS:
        section = {"name": "names"}.get(kind, kind)
        if kind == "name":
            if rules.get("kinds", "names", "yes") != "yes":
                continue
        elif kind == "text":
            if rules.get("kinds", "text", "yes") != "yes":
                continue
        elif not pl.kind_on(section):
            continue
        getattr(pl, {"name": "names"}.get(kind, kind))()
    pl.plan.posts.sort(key=lambda p: p.id)
    return pl.plan


def measure(
    posts: Sequence[SignPost], space: Any, buildings: Sequence[Building], band: float
) -> dict[str, dict[str, int]]:
    """Posts in a keep-out at zero margin, by layer and kind, by an independent
    brute-force test (target: none): a carriageway, stair, kit fence or building at zero
    margin, or a walk deeper than its outer ``band``. Wall plates are left out of the building
    test (they hang on the wall)."""
    from saearth.generate._propfeatures import points_inside
    from saearth.generate.kit_space import _near, _seg_clear

    out: dict[str, dict[str, int]] = {}
    seg = {
        "carriageway": (space.carriageway.segments[:, :5], 0.0),
        "walk": (space.walk.segments[:, :5], -band),
        "stair": (space.stair.segments[:, :5], 0.0),
    }
    for layer in getattr(space, "extra", ()):
        if layer.name == "fence" and hasattr(layer, "segments"):
            # The kit's fences, on the fence itself (the layer is grown by its keep).
            from saearth.generate.kit import FENCE_KEEP_M

            seg["fence"] = (layer.segments[:, :5], -FENCE_KEEP_M)
    rings = sorted(buildings, key=lambda b: b.id)
    boxes = np.array([(*b.outer.min(axis=0), *b.outer.max(axis=0)) for b in rings]).reshape(-1, 4)
    for p in posts:
        pts = SignSpace.footprint(p.x, p.y, 0.05)
        hit = []
        for name, (s, limit) in seg.items():
            near = _near(s, pts, 1.0)
            if near.shape[0] and bool((_seg_clear(pts, near) < limit - 1e-6).any()):
                hit.append(name)
        if not p.wall:
            sel = np.flatnonzero(
                (boxes[:, 2] >= p.x)
                & (boxes[:, 0] <= p.x)
                & (boxes[:, 3] >= p.y)
                & (boxes[:, 1] <= p.y)
            )
            for i in sel:
                if bool(points_inside(list(rings[i].rings), pts[:, 0], pts[:, 1]).any()):
                    hit.append("building")
                    break
        for name in hit:
            row = out.setdefault(name, {})
            row[p.kind] = row.get(p.kind, 0) + 1
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}
