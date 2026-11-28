"""Who stops at an unsignalled junction: the decision behind the ``control`` road signs
and the timed all-way stops in the traffic paths (docs/spikes/45-stop-junctions.md).

Rules (``roadsign control`` in ``data/presets/road-signs.txt``, a region changes them):

- Mapped ``highway=stop`` / ``give_way`` nodes always win. One belongs to the junction
  within ``SNAP_M`` and the approach it stands on (``stop=all``: every approach). A
  junction where every approach has a mapped stop is a mapped all-way stop; any other
  mapped sign keeps the rules below off that junction's all-way test.
- ``all_way``: ``mapped`` (only what the data says), ``equal`` (also every junction of
  four or more road legs that all have the same class rank, classes from ``major`` and
  ``minor``) or ``minor`` (the same, ``minor`` classes only). Three-way junctions are
  never all-way stops by rule.
- Minor road onto a larger one: the approach of a ``minor`` class road at a junction
  whose top road is of a ``major`` class and passes through (two legs or more) gets the
  ``fallback`` face.
- Caps: rule all-way stops take whole junctions from what ``roadsign caps control``
  leaves after the mapped signs and the minor-road signs; the rest stay unsigned and
  untimed.
- Never at signalled junctions, roundabouts, junctions with a motorway or motorway
  link, dual-carriageway junctions (all-way test), the map edge band; service roads and
  tracks (driveways, parking aisles) are not legs and are never signed.
- ``stop_timing``: ``lights`` gives every approach of an all-way stop a traffic-light
  phase in the path files with no light object, the stock two-phase cycle; ``none``
  leaves them signs only. Stops onto a main road are signs only: the path format has no
  give-way field.

Pure and deterministic: every iteration is over sorted ids, ties break by a hash.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from saearth.generate.roadsigns import RANK, SNAP_M, _poly_dist
from saearth.model.roadgraph import RoadEdge, RoadGraph

NOT_LEGS = frozenset({"service", "track"})
"""Classes that are not junction legs (driveways, parking aisles, farm tracks)."""


class Rules(Protocol):
    def get(self, section: str, key: str, default: str) -> str: ...
    def num(self, section: str, key: str, default: float) -> float: ...
    def words(self, section: str, key: str, default: str = "") -> tuple[str, ...]: ...


class MappedPoint(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def x(self) -> float: ...
    @property
    def y(self) -> float: ...
    @property
    def tags(self) -> Mapping[str, str]: ...


@dataclass(frozen=True)
class _Point:
    id: str
    x: float
    y: float
    tags: Mapping[str, str]


@dataclass
class ControlPlan:
    mapped: list[tuple[str, str, str]] = field(default_factory=list)
    """(junction node, approach edge, face) from mapped nodes, in the order read."""
    all_way: dict[str, str] = field(default_factory=dict)
    """All-way stop junction -> ``mapped`` or ``rule``."""
    all_way_approaches: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """All-way stop junction -> its approach edges (traffic can arrive on them)."""
    minor: list[tuple[str, str]] = field(default_factory=list)
    """(junction node, approach edge) given the fallback face, most important first."""
    fallback: str = "give_way"
    timing: bool = True
    rejected: dict[str, int] = field(default_factory=dict)

    def timed(self) -> list[tuple[str, str]]:
        """(junction node, approach edge) that get a light phase in the paths."""
        if not self.timing:
            return []
        return [(n, e) for n in sorted(self.all_way) for e in self.all_way_approaches[n]]


def rank(highway: str) -> int:
    return RANK.get(highway.removesuffix("_link"), 0)


def towards(e: RoadEdge, node: str) -> bool:
    """Traffic on ``e`` may travel towards ``node``."""
    return not e.oneway or e.end == node


def incident(graph: RoadGraph) -> dict[str, list[RoadEdge]]:
    """Vehicle edges (no tunnels) at each node, by edge id."""
    inc: dict[str, list[RoadEdge]] = {}
    for e in sorted(graph.edges, key=lambda q: q.id):
        if not e.for_vehicles or e.tunnel:
            continue
        inc.setdefault(e.start, []).append(e)
        if e.end != e.start:
            inc.setdefault(e.end, []).append(e)
    return inc


def _xy(e: RoadEdge) -> np.ndarray:
    return np.asarray(e.points, dtype=np.float64)[:, :2]


def decide(
    graph: RoadGraph,
    rules: Rules,
    extent: tuple[float, float],
    *,
    stops: Iterable[MappedPoint] = (),
    lit: frozenset[str] = frozenset(),
) -> ControlPlan:
    """The control decision for every junction (see the module docstring)."""
    import hashlib

    def h(s: str) -> int:
        return int.from_bytes(hashlib.sha256(s.encode()).digest()[:8], "big")

    major = set(rules.words("control", "major"))
    minor = set(rules.words("control", "minor"))
    mode = rules.get("control", "all_way", "mapped")
    if mode not in ("mapped", "equal", "minor"):
        raise ValueError(f"roadsign control all_way must be mapped, equal or minor, not {mode}")
    timing = rules.get("control", "stop_timing", "lights")
    if timing not in ("lights", "none"):
        raise ValueError(f"roadsign control stop_timing must be lights or none, not {timing}")
    plan = ControlPlan(fallback=rules.get("control", "fallback", "give_way"))
    plan.timing = timing == "lights"
    edge_m = rules.num("place", "edge", 40.0)
    lo, hi = extent
    inc = incident(graph)
    xy = {n.id: (n.x, n.y) for n in graph.nodes}
    boundary = {n.id for n in graph.nodes if n.boundary}
    junctions = sorted(n for n, es in inc.items() if len(es) >= 3)
    arr = np.array([xy[n] for n in junctions]) if junctions else np.zeros((0, 2))

    def near_edge(node: str) -> bool:
        x, y = xy[node]
        return x < lo + edge_m or x > hi - edge_m or y < lo + edge_m or y > hi - edge_m

    # Mapped signs first; they always win.
    mapped_at: dict[str, set[str]] = {}
    mapped_all: set[str] = set()
    for pt in sorted(stops, key=lambda q: q.id):
        face = "stop" if pt.tags.get("highway") == "stop" else "give_way"
        if not len(arr):
            break
        d = np.hypot(arr[:, 0] - pt.x, arr[:, 1] - pt.y)
        k = int(np.argmin(d))
        if d[k] > SNAP_M:
            plan.rejected["mapped sign not near a junction"] = (
                plan.rejected.get("mapped sign not near a junction", 0) + 1
            )
            continue
        node = junctions[k]
        approaches = [e for e in inc[node] if towards(e, node)]
        if pt.tags.get("stop") == "all":
            chosen = approaches
            if face == "stop":
                mapped_all.add(node)
        else:
            best = min(
                approaches, key=lambda e: (_poly_dist(_xy(e), pt.x, pt.y), e.id), default=None
            )
            chosen = [best] if best is not None else []
        for e in chosen:
            plan.mapped.append((node, e.id, face))
            if face == "stop":
                mapped_at.setdefault(node, set()).add(e.id)
            else:
                mapped_at.setdefault(node, set()).add("give_way:" + e.id)
    done = {(n, e) for n, e, _ in plan.mapped}

    def excluded(node: str) -> bool:
        if node in lit or node in boundary or near_edge(node):
            return True
        for e in inc[node]:
            if e.junction in ("roundabout", "circular"):
                return True
            if e.highway in ("motorway", "motorway_link"):
                return True
        return False

    # All-way stops: mapped ones, then by rule.
    eligible = (major | minor) if mode == "equal" else minor
    order = []
    for node in junctions:
        if excluded(node):
            continue
        legs = [e for e in inc[node] if e.highway not in NOT_LEGS]
        entering = tuple(e.id for e in legs if towards(e, node))
        signed = mapped_at.get(node, set())
        if node in mapped_all or (signed and all(e.id in signed for e in legs if towards(e, node))):
            plan.all_way[node] = "mapped"
            plan.all_way_approaches[node] = entering
            continue
        if mode == "mapped" or signed or len(legs) < 4:
            continue
        if any(e.highway not in eligible or e.divided for e in legs):
            continue
        if len({rank(e.highway) for e in legs}) != 1:
            continue
        order.append((-rank(legs[0].highway), h(node), node, entering))
    candidates = {node for _, _, node, _ in order}

    # Minor roads onto a main road that passes through.
    fallback = []
    for node in junctions:
        if excluded(node) or node in plan.all_way or node in candidates:
            continue
        legs = [e for e in inc[node] if e.highway not in NOT_LEGS]
        if not legs:
            continue
        top = max(legs, key=lambda e: (rank(e.highway), e.id))
        if top.highway not in major:
            continue
        if sum(1 for e in legs if rank(e.highway) == rank(top.highway)) < 2:
            continue
        fallback.append((-rank(top.highway), h(node), node, rank(top.highway)))
    for _, _, node, top_rank in sorted(fallback):
        for e in inc[node]:
            if (node, e.id) in done or not towards(e, node):
                continue
            if e.highway not in minor or rank(e.highway) >= top_rank:
                continue
            plan.minor.append((node, e.id))

    # Rule all-way stops in what the control cap leaves (whole junctions only, so a
    # timed junction is signed on every approach), higher classes first.
    cap = rules.get("caps", "control", "")
    budget = int(cap) - len(plan.mapped) - len(plan.minor) if cap else 10**9
    for _, _, node, entering in sorted(order):
        if len(entering) > budget:
            key = "all-way stop over the control cap"
            plan.rejected[key] = plan.rejected.get(key, 0) + 1
            continue
        budget -= len(entering)
        plan.all_way[node] = "rule"
        plan.all_way_approaches[node] = entering
    return plan


def for_build(
    graph: RoadGraph,
    rules: Rules,
    extent: tuple[float, float],
    prop_features: object | None,
    prop_plan: object | None,
) -> ControlPlan:
    """``decide`` on the build's inputs: the mapped stop and give-way points of the
    props features and the props plan's signalled junctions (the same inputs the road
    sign planner gets). No control kind (road signs off): nothing, so no car stops at a
    junction without a sign."""
    if rules.get("kinds", "control", "yes") != "yes":
        return ControlPlan(timing=False)
    stops = [
        _Point(p.id, p.x, p.y, dict(p.tags))
        for p in getattr(prop_features, "points", ()) or ()
        if p.kind in ("stop", "give_way")
    ]
    lit = frozenset(getattr(prop_plan, "signal_junctions", ()) or ())
    return decide(graph, rules, extent, stops=stops, lit=lit)
