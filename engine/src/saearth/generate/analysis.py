"""The "needs a look" list: places where the tool guessed and may be wrong.

An analysis stage over the layers of a build. Each detector is a plain function over
the layers it needs and returns ``Finding`` objects; ``assemble`` sorts them and
drops duplicates. A finding says what the tool guessed and why it may be wrong, where,
which features are involved, and which hand edits would fix it (``Fix``: edits in the
override log format, ``saearth.edits``). The same list serves a person in the UI and
an AI assistant over MCP; the engine functions in ``saearth.api.findings`` read it.

Stable IDs: ``<kind>:<12 hex>``, the hex being the start of the SHA-256 of the sorted
feature IDs. Nothing measured (heights, positions, counts) goes into the ID, so a
finding keeps its ID across rebuilds as long as the same features are involved, and a
"reviewed" mark in the override log (layer ``findings``) keeps applying.

Statements are plain language from fixed templates. Names from the map are put in
``data`` only, never into a statement: they are third-party text, data and never
instructions (rule 10).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from saearth.generate.crossings import UnderLine, edge_rank, find_crossings
from saearth.generate.road_edits import (
    BUILDINGS_LAYER,
    FINDINGS_LAYER,
    JUNCTIONS_LAYER,
    ROADS_LAYER,
    base_edge_id,
    junction_feature_id,
)
from saearth.generate.roadride import Mouth, MouthReport, RideReport
from saearth.model.roadgraph import RoadEdge, RoadGraph

F64 = NDArray[np.float64]
Severity = Literal["high", "medium", "low", "info"]
SEVERITIES: tuple[Severity, ...] = ("high", "medium", "low", "info")
FINDINGS_VERSION = 1

END_STEP_M = 0.5
"""A road end standing this far above or below the ground just beyond it is listed."""
WALL_M = 2.0
"""Retaining faces at least this tall beside a graded road are listed (3 m and more:
medium)."""
GRADE_BREAK = 0.15
"""Change of slope between two 2 m steps along a road above which it is listed (twice
that and more: medium). Lock Haven: 154 edges over 0.10, 59 over 0.15."""
INVENTED_RAISE_M = 0.3
ROUGH_MIN_M = 8.0
"""A road is listed as rough where its measures are over the limits for at least this
many metres in all (``roadride``: one station per metre; Lock Haven: 64 edges), or
where one is ``ROUGH_SHARP`` times over a limit anywhere."""
ROUGH_SHARP = 4.0
"""A separation that moved a road more than this counts as invented geometry."""

HeightFn = Callable[[F64, F64], F64]


@dataclass(frozen=True)
class EditSpec:
    """One override-log edit (``saearth.edits.EditLog.append`` arguments)."""

    op: Literal["add", "set", "delete"]
    layer: str
    feature: str
    props: Mapping[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"op": self.op, "layer": self.layer, "feature": self.feature}
        if self.op != "delete":
            out["props"] = dict(self.props)
        return out


@dataclass(frozen=True)
class Fix:
    label: str
    edits: tuple[EditSpec, ...]

    def to_json(self) -> dict[str, Any]:
        return {"label": self.label, "edits": [e.to_json() for e in self.edits]}


@dataclass(frozen=True)
class Finding:
    id: str
    kind: str
    severity: Severity
    position: tuple[float, float] | None
    features: tuple[str, ...]
    statement: str
    fixes: tuple[Fix, ...]
    data: Mapping[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "severity": self.severity,
            "position": None
            if self.position is None
            else [round(self.position[0], 1), round(self.position[1], 1)],
            "features": list(self.features),
            "statement": self.statement,
            "fixes": [f.to_json() for f in self.fixes],
            "data": dict(self.data),
        }


def finding_id(kind: str, features: Iterable[str]) -> str:
    text = "\n".join(sorted(set(features)))
    return f"{kind}:{hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]}"


def review_fix(fid: str) -> Fix:
    return Fix(
        "Mark as reviewed: the build is right here, stop listing it",
        (EditSpec("add", FINDINGS_LAYER, fid, {"reviewed": True}),),
    )


def make(
    kind: str,
    severity: Severity,
    position: tuple[float, float] | None,
    features: Sequence[str],
    statement: str,
    fixes: Sequence[Fix] = (),
    data: Mapping[str, Any] | None = None,
) -> Finding:
    feats = tuple(sorted(set(features)))
    fid = finding_id(kind, feats)
    return Finding(
        fid, kind, severity, position, feats, statement, (*fixes, review_fix(fid)), dict(data or {})
    )


def assemble(findings: Iterable[Finding]) -> tuple[Finding, ...]:
    """Sorted by severity, kind and ID; a repeated ID keeps its first finding."""
    rank = {s: i for i, s in enumerate(SEVERITIES)}
    out: dict[str, Finding] = {}
    for f in findings:
        out.setdefault(f.id, f)
    return tuple(sorted(out.values(), key=lambda f: (rank[f.severity], f.kind, f.id)))


def findings_document(
    findings: Sequence[Finding], *, generator: str = "", source: str = ""
) -> dict[str, Any]:
    """The ``findings.json`` content: deterministic, no clock."""
    by_kind: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for f in findings:
        by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
        by_severity[f.severity] = by_severity.get(f.severity, 0) + 1
    return {
        "version": FINDINGS_VERSION,
        "generator": generator,
        "source": source,
        "summary": {
            "total": len(findings),
            "by_kind": dict(sorted(by_kind.items())),
            "by_severity": {s: by_severity.get(s, 0) for s in SEVERITIES},
        },
        "findings": [f.to_json() for f in findings],
    }


# --------------------------------------------------------------------------------------
# Edit helpers
# --------------------------------------------------------------------------------------


def _set_road(edge_id: str, **props: Any) -> EditSpec:
    return EditSpec("set", ROADS_LAYER, base_edge_id(edge_id), props)


def _remove_road(edge_id: str) -> EditSpec:
    return EditSpec("delete", ROADS_LAYER, base_edge_id(edge_id))


def _junction(a: str, b: str) -> EditSpec:
    ba, bb = base_edge_id(a), base_edge_id(b)
    return EditSpec(
        "add", JUNCTIONS_LAYER, junction_feature_id(ba, bb), {"edges": sorted((ba, bb))}
    )


def _mid(e: RoadEdge) -> tuple[float, float]:
    pts = e.points
    return pts[len(pts) // 2]


# --------------------------------------------------------------------------------------
# Detectors
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CrossingLevels:
    """What was built at a crossing: surface heights of both parties there."""

    upper_z: float | None
    lower_z: float | None


def detect_crossings(
    graph: RoadGraph,
    separations: Sequence[Any] = (),
    *,
    surface_z: Callable[[str, float, float], float | None] | None = None,
) -> list[Finding]:
    """Every pair of roads (and road over footpath) crossing in plan without a shared
    node, with what was built there. ``separations`` are
    ``gradesep.SeparationResult``; ``surface_z(edge id, x, y)`` gives a road's drawn
    height (None if it is not drawn)."""
    edges = {e.id: e for e in graph.edges}
    solved = {(r.separation.upper, r.separation.lower): r for r in separations}
    out: list[Finding] = []
    for c in find_crossings(graph):
        a, b = edges[c.a], edges[c.b]
        if not (a.for_vehicles or b.for_vehicles):
            continue
        pos = (c.x, c.y)
        ra, rb = edge_rank(a), edge_rank(b)
        names = {k: v for k, v in ((a.id, a.name), (b.id, b.name)) if v}
        za = surface_z(a.id, c.x, c.y) if surface_z else None
        zb = surface_z(b.id, c.x, c.y) if surface_z else None
        data: dict[str, Any] = {
            "edges": {
                a.id: {
                    "highway": a.highway,
                    "layer": a.layer,
                    "bridge": a.bridge,
                    "tunnel": a.tunnel,
                },
                b.id: {
                    "highway": b.highway,
                    "layer": b.layer,
                    "bridge": b.bridge,
                    "tunnel": b.tunnel,
                },
            },
            "names": names,
            "surface_z": {a.id: _r(za), b.id: _r(zb)},
            "angle_deg": round(c.angle_deg, 1),
        }
        if ra == rb:
            if a.for_vehicles and b.for_vehicles:
                out.append(
                    make(
                        "crossing_at_grade",
                        "high",
                        pos,
                        (a.id, b.id),
                        f"{a.highway} {a.id} and {b.highway} {b.id} cross on the map with no "
                        "shared node and no tag saying which is above, so they were built at "
                        "the same height with no junction: the surfaces overlap and traffic "
                        "cannot turn here. One of them is probably a bridge, or the map lacks "
                        "the junction node.",
                        (
                            Fix("Join them in a junction here", (_junction(a.id, b.id),)),
                            Fix(
                                f"Put {a.id} on a bridge over the other",
                                (_set_road(a.id, bridge=True, layer=a.layer + 1, deck="keep"),),
                            ),
                            Fix(
                                f"Put {b.id} on a bridge over the other",
                                (_set_road(b.id, bridge=True, layer=b.layer + 1, deck="keep"),),
                            ),
                        ),
                        data,
                    )
                )
            else:
                road, path = (a, b) if a.for_vehicles else (b, a)
                out.append(
                    make(
                        "crossing_path_at_grade",
                        "info",
                        pos,
                        (a.id, b.id),
                        f"Footpath {path.id} crosses {road.highway} {road.id} at the same level "
                        "with no shared node; pedestrians cross the road here. If the path "
                        "really goes over or under the road, its layer or bridge tag is missing.",
                        (
                            Fix(
                                "The path goes under the road",
                                (_set_road(path.id, tunnel=True, layer=path.layer - 1),),
                            ),
                        ),
                        data,
                    )
                )
            continue
        up, lo = (a, b) if ra > rb else (b, a)
        res = solved.get((up.id, lo.id))
        if res is None:
            if lo.for_vehicles and up.for_vehicles and not up.tunnel:
                out.append(
                    make(
                        "crossing_unresolved",
                        "high",
                        pos,
                        (a.id, b.id),
                        f"{up.highway} {up.id} should pass over {lo.highway} {lo.id} by its tags, "
                        "but no deck was built for it: check what was drawn here.",
                        (Fix("Join them in a junction here", (_junction(a.id, b.id),)),),
                        data,
                    )
                )
            continue
        sep = res.separation
        data |= {
            "headroom_m": _r(res.clearance_m),
            "required_m": sep.headroom_m,
            "raised_m": _r(res.raised_m),
            "cut_m": _r(res.cut_m),
            "method": sep.method,
        }
        if not res.met:
            out.append(
                make(
                    "crossing_low_headroom",
                    "high",
                    pos,
                    (up.id, lo.id),
                    f"{up.highway} {up.id} passes over {lo.highway} {lo.id} on a deck with only "
                    f"{res.clearance_m:.1f} m of headroom ({sep.headroom_m:.1f} m needed): "
                    "vehicles on the lower road hit the deck. The ramps could not rise far "
                    "enough, probably because a junction or another crossing is too close.",
                    (
                        Fix(
                            "Lower the road beneath into a cutting",
                            (_set_road(lo.id, layer=lo.layer - 1),),
                        ),
                        Fix(
                            "Build them at grade with a junction instead",
                            (_set_road(up.id, deck="ground"), _junction(up.id, lo.id)),
                        ),
                    ),
                    data,
                )
            )
        elif max(res.raised_m, res.cut_m) > INVENTED_RAISE_M:
            moved = (
                f"raised {up.id} by up to {res.raised_m:.1f} m on ramps and an embankment"
                if res.raised_m >= res.cut_m
                else f"lowered {lo.id} by up to {res.cut_m:.1f} m into a cutting"
            )
            out.append(
                make(
                    "grade_separation_built",
                    "medium",
                    pos,
                    (up.id, lo.id),
                    f"{up.highway} {up.id} passes over {lo.highway} {lo.id}. The elevation "
                    "data shows no room for that, so the tool "
                    f"{moved} to give {res.clearance_m:.1f} m of headroom. Check the ramps "
                    "look and drive right.",
                    (
                        Fix(
                            "Build them at grade with a junction instead",
                            (_set_road(up.id, deck="ground"), _junction(up.id, lo.id)),
                        ),
                    ),
                    data,
                )
            )
        else:
            out.append(
                make(
                    "crossing_separated",
                    "info",
                    pos,
                    (up.id, lo.id),
                    f"{up.highway} {up.id} passes over {lo.highway} {lo.id} on a deck with "
                    f"{res.clearance_m:.1f} m of headroom; nothing was invented here.",
                    (),
                    data,
                )
            )
    return out


def detect_rail_separations(
    graph: RoadGraph, separations: Sequence[Any], lines: Sequence[UnderLine]
) -> list[Finding]:
    """Decks over railways (railways are not drawn): what was built for each."""
    edges = {e.id: e for e in graph.edges}
    by_id = {ln.id: ln for ln in lines}
    out: list[Finding] = []
    for res in separations:
        sep = res.separation
        if sep.lower_kind != "rail" or sep.upper not in edges:
            continue
        up = edges[sep.upper]
        line = by_id.get(sep.lower)
        data = {
            "headroom_m": _r(res.clearance_m),
            "required_m": sep.headroom_m,
            "raised_m": _r(res.raised_m),
            "railway": line.subtype if line else "",
            "names": {
                k: v for k, v in ((up.id, up.name), (sep.lower, line.name if line else None)) if v
            },
        }
        kind = "grade_separation_built" if res.raised_m > INVENTED_RAISE_M else "crossing_separated"
        sev: Severity = "medium" if kind == "grade_separation_built" else "info"
        if not res.met:
            kind, sev = "crossing_low_headroom", "high"
        out.append(
            make(
                kind,
                sev,
                (sep.x, sep.y),
                (up.id, sep.lower),
                f"{up.highway} {up.id} crosses railway {sep.lower} (not drawn in the game) on a "
                f"deck with {res.clearance_m:.1f} m of headroom"
                + (
                    f"; the tool raised the road by up to {res.raised_m:.1f} m for it"
                    if res.raised_m > INVENTED_RAISE_M
                    else ""
                )
                + ". If the railway is gone or runs elsewhere, the deck may not be needed.",
                (Fix("Build this bridge as road", (_set_road(up.id, deck="ground"),)),),
                data,
            )
        )
    return out


def detect_flattened_bridges(graph: RoadGraph, reasons: Mapping[str, str]) -> list[Finding]:
    """Every bridge chain the bridge rule built as road (``mapped_bridge``). ``reasons``
    is ``ground_shallow_bridges``'s ``CleanupStep.changed`` as a mapping."""
    groups: dict[str, list[RoadEdge]] = {}
    for e in graph.edges:
        if e.mapped_bridge and not e.bridge:
            groups.setdefault(reasons.get(e.id, e.id), []).append(e)
    out: list[Finding] = []
    for why, es in sorted(groups.items()):
        ids = [e.id for e in es]
        first = min(es, key=lambda e: e.id)
        length = math.fsum(e.length for e in es)
        out.append(
            make(
                "bridge_flattened",
                "medium" if length >= 20.0 else "low",
                _mid(first),
                ids,
                f"The map marks {first.highway} {first.id} ({length:.0f} m) as a bridge, but the "
                "elevation data shows no drop under it and nothing loaded passes beneath, so "
                "it was built as ordinary road. It may cross something the tool does not load.",
                (
                    Fix(
                        "Keep it as a bridge deck",
                        tuple(_set_road(i, deck="keep") for i in sorted(ids)),
                    ),
                ),
                {"length_m": _r(length), "rule": why, "names": _names(es)},
            )
        )
    return out


def detect_structure_notes(graph: RoadGraph, notes: Iterable[Any]) -> list[Finding]:
    """What the bridge structures stage could not build well
    (``saearth.generate.bridges.StructureNote``): spans longer than the style's
    longest because no pier fits under them (a road, railway or path beneath, or a
    deck too low over the ground). One finding per deck, at its longest such span; the
    id comes from the deck's edge id only."""
    edges = {e.id: e for e in graph.edges}
    longest: dict[tuple[str, ...], Any] = {}
    for note in notes:
        if note.kind != "long_span":
            continue
        key = tuple(note.features)
        if key not in longest or float(note.data.get("span_m", 0.0)) > float(
            longest[key].data.get("span_m", 0.0)
        ):
            longest[key] = note
    out: list[Finding] = []
    for key in sorted(longest):
        note = longest[key]
        span = float(note.data.get("span_m", 0.0))
        deck = note.features[0] if note.features else ""
        e = edges.get(deck)
        what = f"{e.highway} {deck}" if e is not None else deck
        out.append(
            make(
                "bridge_long_span",
                "low",
                (float(note.x), float(note.y)),
                note.features,
                f"The deck of {what} spans {span:.0f} m here without a pier: every place for "
                "one is taken by a road, railway or path beneath it. It is drawn, but a real "
                "bridge would need a longer span type (a girder or truss) or a pier in a "
                "median.",
                (),
                {"span_m": _r(span), "names": _names([e]) if e is not None else {}},
            )
        )
    return out


def detect_plan_notes(graph: RoadGraph, plan: Any) -> list[Finding]:
    """Decks the separation planner invented or lengthened, decks it could not lengthen
    enough, cuttings it built and tunnels it could not build. ``plan`` is a
    ``gradesep.SeparationPlan``."""
    edges = {e.id: e for e in graph.edges}
    out: list[Finding] = []
    for eid, why in plan.invented:
        e = edges.get(eid)
        if e is None:
            continue
        out.append(
            make(
                "deck_invented",
                "medium",
                _mid(e),
                (eid,),
                f"The tool built {e.highway} {eid} ({e.length:.0f} m) as a bridge deck although "
                f"the map has no bridge there ({why}). If the road really runs on the ground "
                "here, the crossing tags are wrong.",
                (Fix("Build it as road", (_set_road(eid, deck="ground", bridge=False),)),),
                {"why": why},
            )
        )
    for up, lo, missing in plan.short_decks:
        e = edges.get(up)
        out.append(
            make(
                "deck_too_short",
                "high",
                _mid(e) if e else None,
                (up, lo),
                f"The deck of {up} is about {missing:.1f} m too short to span {lo} beneath it, "
                "and could not be lengthened (a junction is at its end): the road beneath "
                "may run into the abutment.",
                (),
                {"missing_m": missing},
            )
        )
    for eid in plan.cuttings:
        e = edges.get(eid)
        out.append(
            make(
                "cutting_built",
                "medium",
                _mid(e) if e else None,
                (eid,),
                f"Tunnel {eid} under a road was built as an open cutting with the road above "
                "on a deck. Check the slopes and the deck.",
                (),
            )
        )
    for eid, why in plan.unsupported:
        e = edges.get(eid)
        out.append(
            make(
                "tunnel_unsupported",
                "high",
                _mid(e) if e else None,
                (eid,),
                f"Road {eid} is a tunnel the tool cannot build ({why}); it is left out, so the "
                "roads at its portals end there.",
                (Fix("Remove the tunnel road", (_remove_road(eid),)),),
            )
        )
    return out


def detect_road_end_steps(
    graph: RoadGraph,
    road_z: Callable[[str], F64 | None],
    profile_xy: Callable[[str], F64 | None],
    terrain: HeightFn,
    *,
    step_m: float = END_STEP_M,
    beyond_m: float = 3.0,
) -> list[Finding]:
    """Vehicle dead ends (not at the map edge) whose road surface stands more than
    ``step_m`` above or below the ground ``beyond_m`` past the end: a car leaving the
    end drops off or hits a face."""
    deg: dict[str, list[RoadEdge]] = {}
    for e in graph.edges:
        if e.for_vehicles and not e.tunnel:
            deg.setdefault(e.start, []).append(e)
            deg.setdefault(e.end, []).append(e)
    out: list[Finding] = []
    for node_id in sorted(deg):
        es = deg[node_id]
        if len(es) != 1:
            continue
        node = graph.node(node_id)
        if node.boundary:
            continue
        e = es[0]
        z = road_z(e.id)
        xy = profile_xy(e.id)
        if z is None or xy is None or len(z) < 2:
            continue
        at_start = e.start == node_id
        zi, p0, p1 = (z[0], xy[0], xy[1]) if at_start else (z[-1], xy[-1], xy[-2])
        d = p0 - p1
        n = float(np.hypot(*d))
        if n <= 0:
            continue
        q = p0 + d / n * beyond_m
        tz = float(terrain(np.array([q[0]]), np.array([q[1]]))[0])
        step = float(zi) - tz
        if abs(step) <= step_m:
            continue
        above = step > 0
        out.append(
            make(
                "road_end_step",
                "medium" if abs(step) >= 1.5 else "low",
                (float(p0[0]), float(p0[1])),
                (e.id, node_id),
                f"{e.highway} {e.id} ends {abs(step):.1f} m "
                + (
                    "above the ground beyond it (a drop)"
                    if above
                    else "below the ground beyond it (a face)"
                )
                + ". A dead end is expected to meet the ground; the road may continue in "
                "something the tool does not build, or the grading left a step.",
                (Fix("Remove this road piece", (_remove_road(e.id),)),),
                {"step_m": _r(step), "names": _names([e])},
            )
        )
    return out


def detect_retaining_walls(
    graph: RoadGraph,
    road_z: Callable[[str], F64 | None],
    profile_xy: Callable[[str], F64 | None],
    terrain: HeightFn,
    *,
    min_m: float = WALL_M,
    skip: Callable[[F64, F64], NDArray[np.bool_]] | None = None,
) -> list[Finding]:
    """Graded vehicle roads whose edge stands at least ``min_m`` above the ground just
    beside it (a retaining face). One finding per edge, at its tallest point.
    ``skip(x, y)`` marks samples to leave out (bridge abutments, where a face is
    expected)."""
    out: list[Finding] = []
    for e in graph.edges:
        if not e.for_vehicles or e.bridge or e.tunnel:
            continue
        z = road_z(e.id)
        xy = profile_xy(e.id)
        if z is None or xy is None or len(z) < 2:
            continue
        d = np.gradient(xy, axis=0)
        n = np.hypot(d[:, 0], d[:, 1])
        n[n == 0] = 1.0
        nx, ny = -d[:, 1] / n, d[:, 0] / n
        off = e.width_m / 2.0 + 0.5
        best = 0.0
        where = (0.0, 0.0)
        mask = skip(xy[:, 0], xy[:, 1]) if skip is not None else np.zeros(len(z), dtype=bool)
        for sgn in (1.0, -1.0):
            qx = xy[:, 0] + sgn * nx * off
            qy = xy[:, 1] + sgn * ny * off
            h = z - terrain(qx, qy)
            h[mask] = 0.0
            k = int(np.argmax(h))
            if h[k] > best:
                best = float(h[k])
                where = (float(xy[k, 0]), float(xy[k, 1]))
        if best < min_m:
            continue
        out.append(
            make(
                "retaining_wall",
                "medium" if best >= 3.0 else "low",
                where,
                (e.id,),
                f"{e.highway} {e.id} stands up to {best:.1f} m above the ground beside it, held "
                "by a retaining face: the terrain grid cannot hold this road and the one "
                "next to it at their own heights. A car leaving the road here drops off.",
                (),
                {"height_m": _r(best), "names": _names([e])},
            )
        )
    return out


def detect_grade_breaks(
    graph: RoadGraph,
    road_z: Callable[[str], F64 | None],
    profile_s: Callable[[str], F64 | None],
    profile_xy: Callable[[str], F64 | None],
    *,
    threshold: float = GRADE_BREAK,
) -> list[Finding]:
    """Roads whose slope changes by more than ``threshold`` between two successive
    steps along them (a kink a car can bounce on). One finding per edge."""
    out: list[Finding] = []
    for e in graph.edges:
        if not e.for_vehicles or e.tunnel:
            continue
        z, s, xy = road_z(e.id), profile_s(e.id), profile_xy(e.id)
        if z is None or s is None or xy is None or len(z) < 3:
            continue
        ds = np.diff(s)
        ok = ds > 0.5
        if ok.sum() < 2:
            continue
        slope = np.diff(z)[ok] / ds[ok]
        brk = np.abs(np.diff(slope))
        if brk.size == 0:
            continue
        k = int(np.argmax(brk))
        worst = float(brk[k])
        if worst <= threshold:
            continue
        idx = np.flatnonzero(ok)[k + 1]
        out.append(
            make(
                "grade_break",
                "medium" if worst >= 2 * threshold else "low",
                (float(xy[idx, 0]), float(xy[idx, 1])),
                (e.id,),
                f"{e.highway} {e.id} changes slope by {worst * 100:.0f}% within a few metres: "
                "a kink where the road meets a junction, a held stretch or a ramp. Cars may "
                "bounce or scrape here.",
                (),
                {"break": round(worst, 3), "names": _names([e])},
            )
        )
    return out


def detect_rough_roads(
    graph: RoadGraph,
    report: RideReport,
    *,
    min_m: float = ROUGH_MIN_M,
    sharp: float = ROUGH_SHARP,
) -> list[Finding]:
    """Roads whose built surface tilts, kinks, twists or drops off its edge beyond the
    limits of ``report.limits`` (``saearth.generate.roadride``) over at least ``min_m``,
    or ``sharp`` times a limit anywhere. One finding per edge, at its worst station."""
    edges = {e.id: e for e in graph.edges}
    lim = report.limits
    out: list[Finding] = []
    for eid in sorted(report.edges):
        r = report.edges[eid]
        e = edges.get(eid)
        if e is None:
            continue
        cf = np.abs(r.crossfall)
        dg = np.abs(r.grade_change)
        tw = np.abs(r.twist)
        st = np.nan_to_num(r.edge_step, nan=0.0)
        ratio = np.fmax.reduce(
            [cf / lim.crossfall, dg / lim.grade_change, tw / lim.twist, st / lim.edge_step_m]
        )
        ratio = np.where(r.valid & np.isfinite(ratio), ratio, 0.0)
        over = ratio > 1.0
        step = float(r.s[1] - r.s[0]) if r.s.size > 1 else 1.0
        length = float(np.count_nonzero(over)) * step
        k = int(np.argmax(ratio))
        if length < min_m and float(ratio[k]) < sharp:
            continue
        w = r.worst()
        severity: Severity = "medium" if float(ratio[k]) >= 2.0 else "low"
        out.append(
            make(
                "rough_road",
                severity,
                (float(r.xy[k, 0]), float(r.xy[k, 1])),
                (eid,),
                f"{e.highway} {eid} drives rough over about {length:.0f} m: cross-fall up to "
                f"{w['crossfall'][0] * 100:.0f}%, grade change up to "
                f"{w['grade_change'][0] * 100:.1f}% per metre, twist up to "
                f"{w['twist'][0] * 100:.1f}% per metre, drop off the edge up to "
                f"{w['edge_step'][0]:.1f} m. Usually two carriageways close together at "
                "different heights (a slip road beside its main road, a road at a deck) or a "
                "steep winding profile.",
                (),
                {
                    "length_m": _r(length),
                    "crossfall": round(w["crossfall"][0], 4),
                    "grade_change_per_m": round(w["grade_change"][0], 4),
                    "twist_per_m": round(w["twist"][0], 4),
                    "edge_step_m": _r(w["edge_step"][0]),
                    "names": _names([e]),
                },
            )
        )
    return out


def detect_junction_steps(graph: RoadGraph, report: MouthReport) -> list[Finding]:
    """Junction mouths whose drivable surface has a lip over the report's limit
    (``saearth.generate.roadride.measure_mouths``): one finding per junction, at its
    worst branch, with a stable ID from the node."""
    edges = {e.id: e for e in graph.edges}
    worst: dict[str, Mouth] = {}
    for m in report.over():
        cur = worst.get(m.node)
        if cur is None or (m.step_m, m.edge_id) > (cur.step_m, cur.edge_id):
            worst[m.node] = m
    out: list[Finding] = []
    for node in sorted(worst):
        m = worst[node]
        e = edges.get(m.edge_id)
        if e is None:
            continue
        severity: Severity = "medium" if m.step_m >= 2.0 * report.limit_m else "low"
        out.append(
            make(
                "junction_step",
                severity,
                (m.x, m.y),
                (node, m.edge_id),
                f"Where {e.highway} {m.edge_id} meets the junction at {node} the road surface "
                f"has a lip of {m.step_m:.2f} m (limit {report.limit_m} m); the steepest "
                f"grade into the junction is {m.ramp * 100:.0f}%. Cars can catch on it. "
                "Usually two roads meeting at very different heights or a road surface "
                "overlapping another.",
                (),
                {
                    "step_m": _r(m.step_m),
                    "ramp": round(m.ramp, 4),
                    "names": _names([e]),
                },
            )
        )
    return out


def detect_water_without_bridge(
    graph: RoadGraph,
    water: Sequence[UnderLine],
    *,
    in_water: Iterable[str] = (),
    visible: Callable[[float, float], bool] | None = None,
) -> list[Finding]:
    """Vehicle roads that cross water with no bridge: built as a causeway. Candidates
    are crossings of waterway lines and water outlines, plus ``in_water``: edges the
    water stage found on mapped water (``water.WaterCarve.roads_in_water``).

    With ``visible`` (``waterdecks.visible_water``: water is drawn at a point), only a
    candidate with drawn water on both sides of it over more than a culvert's length
    (``waterdecks.causeway_stretches``) is listed: a road over water that is not drawn
    (a stream too narrow to draw, water left out for the quad budget), a road along the
    shore and a culvert are what the game should show."""
    edges = {e.id: e for e in graph.edges}
    hits: dict[str, list[tuple[float, float, str]]] = {}
    # The edge pairs are not asked for: only the crossings with water lines are used.
    for c in find_crossings(graph, [w for w in water if w.kind == "water"], edge_pairs=False):
        if c.b_is_edge:
            continue
        e = edges[c.a]
        if not e.for_vehicles or e.bridge or e.tunnel or e.mapped_bridge:
            continue  # grounded mapped bridges are listed as bridge_flattened
        hits.setdefault(e.id, []).append((c.x, c.y, c.b))
    for eid in in_water:
        found = edges.get(eid)
        if found is None or found.mapped_bridge or eid in hits:
            continue
        x, y = _mid(found)
        hits[eid] = [(x, y, "mapped water")]
    if visible is not None:
        from saearth.generate.waterdecks import causeway_stretches

        kept: dict[str, list[tuple[float, float, str]]] = {}
        for eid, hs in hits.items():
            stretches, _ = causeway_stretches(edges[eid], visible)
            if stretches:
                x, y, _m = max(stretches, key=lambda t: t[2])
                kept[eid] = [(x, y, "mapped water"), *hs]
        hits = kept
    out: list[Finding] = []
    for eid, hs in sorted(hits.items()):
        e = edges[eid]
        waters = sorted({h[2] for h in hs if h[2] != "mapped water"})
        out.append(
            make(
                "water_without_bridge",
                "medium",
                (hs[0][0], hs[0][1]),
                (eid, *waters),
                f"{e.highway} {eid} crosses water with no bridge in the map data, so it was "
                "built as a causeway on the ground. A small stream may run in a culvert; "
                "a river needs a bridge.",
                (Fix("Make it a bridge", (_set_road(eid, bridge=True, deck="keep"),)),),
                {"water": waters, "names": _names([e])},
            )
        )
    return out


def detect_water_decks(graph: RoadGraph, plan: Any) -> list[Finding]:
    """Decks the water rule lengthened or invented, and mapped decks it could not
    lengthen to their water (``waterdecks.WaterDeckPlan``)."""
    edges = {e.id: e for e in graph.edges}
    out: list[Finding] = []
    lengthened = {eid for eid, _ in plan.lengthened}
    for eid, why in (*plan.lengthened, *plan.invented):
        e = edges.get(eid)
        if e is None:
            continue
        out.append(
            make(
                "deck_invented",
                "low" if eid in lengthened else "medium",
                _mid(e),
                (eid,),
                f"The tool built {e.highway} {eid} ({e.length:.0f} m) as a bridge deck although "
                f"the map has no bridge there ({why}): the mapped water reaches under it. If "
                "the water is mapped too wide here, the road may really run on the ground.",
                (Fix("Build it as road", (_set_road(eid, deck="ground", bridge=False),)),),
                {"why": why},
            )
        )
    for up, body, missing in plan.short:
        e = edges.get(up)
        out.append(
            make(
                "deck_too_short",
                "low",
                _mid(e) if e else None,
                (up, body),
                f"The deck of {up} ends within the margin of {body} (about {missing:.1f} m of "
                "the margin is missing) and could not be lengthened (a junction is at its "
                "end): the water is drawn right up to the road there.",
                (),
                {"missing_m": missing},
            )
        )
    return out


def detect_open_pads(house_plan: Any) -> list[Finding]:
    """Safe houses whose garage is a marked pad in the open (no tagged garage or
    outbuilding took the stock box): the stock game removes a car left partly outside
    the box when the player walks away (docs/spikes/37, 46)."""
    out: list[Finding] = []
    for h in house_plan.houses if house_plan is not None else ():
        s = h.garage_support
        if h.garage is None or s is None or s.kind != "pad":
            continue
        (cx, cy), (fx, fy) = h.garage.corner[:2], h.garage.front
        bx, by = h.garage.back[:2]
        pos = ((cx + fx + bx + (bx + fx - cx)) / 4.0, (cy + fy + by + (by + fy - cy)) / 4.0)
        out.append(
            make(
                "garage_open_pad",
                "low",
                pos,
                (h.id, h.pick_id),
                f"Safe house {h.id} has an open pad for its garage (no garage building "
                f"beside it takes a car: {s.reason or 'none found'}). A car not fully "
                "inside the marked space is removed when you walk away. The garage can be "
                f"switched off for this house (safe_houses.garage_choice {h.pick_id}: false).",
                (),
                {"reason": s.reason},
            )
        )
    return out


def detect_door_steps(
    items: Iterable[tuple[str, str | None, float, float, float]],
) -> list[Finding]:
    """Stock garages (a Pay 'n' Spray) whose floor stands above or below the ground in
    front of their door by more than a car drives over: (pick ID, building, x, y,
    step metres) from ``spray_garages.door_steps``."""
    out: list[Finding] = []
    for pick_id, building, x, y, step in items:
        out.append(
            make(
                "garage_door_step",
                "high",
                (x, y),
                (pick_id, *((building,) if building else ())),
                f"The garage {pick_id} stands {step:.2f} m off the ground in front of its "
                "door, so a car cannot drive in. Choose another spot for it "
                "(choose_service_spot) or move it (move_service_spot), then build again.",
                (),
                {"step_m": step, "pick_id": pick_id},
            )
        )
    return out


def detect_buildings_on_roads(
    overlaps: Iterable[Any], centroid: Mapping[str, tuple[float, float]]
) -> list[Finding]:
    """Buildings reaching into a carriageway (``buildings.find_overlaps(...).roads``)."""
    out: list[Finding] = []
    for o in overlaps:
        out.append(
            make(
                "building_on_road",
                "low" if o.highway == "service" else "medium",
                centroid.get(o.building_id),
                (o.building_id, o.edge_id),
                f"Building {o.building_id} reaches {o.depth_m:.1f} m into {o.highway} "
                f"{o.edge_id}. Either the footprint or the road is mapped in the wrong "
                "place, or the road is drawn wider than it is (the game's lanes need "
                "8.2 m).",
                (
                    Fix(
                        "Remove the building", (EditSpec("delete", BUILDINGS_LAYER, o.building_id),)
                    ),
                    Fix("Remove the road piece", (_remove_road(o.edge_id),)),
                ),
                {"depth_m": _r(o.depth_m)},
            )
        )
    return out


def detect_unlit_signals(graph: RoadGraph, unlit: Iterable[tuple[str, str, int]]) -> list[Finding]:
    out: list[Finding] = []
    nodes = {n.id for n in graph.nodes}
    for node_id, edge_id, _phase in unlit:
        pos = None
        if node_id in nodes:
            n = graph.node(node_id)
            pos = (n.x, n.y)
        out.append(
            make(
                "signal_unlit",
                "low",
                pos,
                (node_id, edge_id),
                f"The approach {edge_id} into signalled junction {node_id} has no traffic "
                "light (no legal spot was found for the model), so traffic there does not "
                "stop for the lights.",
                (),
            )
        )
    return out


def _sccs(nodes: Sequence[str], arcs: Mapping[str, list[str]]) -> list[list[str]]:
    """Strongly connected components (iterative Tarjan), deterministic order."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on: set[str] = set()
    stack: list[str] = []
    comps: list[list[str]] = []
    counter = 0
    for root in nodes:
        if root in index:
            continue
        work: list[tuple[str, int]] = [(root, 0)]
        while work:
            v, i = work.pop()
            if i == 0:
                index[v] = low[v] = counter
                counter += 1
                stack.append(v)
                on.add(v)
            nbrs = arcs.get(v, [])
            if i < len(nbrs):
                work.append((v, i + 1))
                w = nbrs[i]
                if w not in index:
                    work.append((w, 0))
                elif w in on:
                    low[v] = min(low[v], index[w])
                continue
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                comps.append(sorted(comp))
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[v])
    return comps


def detect_traffic_islands(graph: RoadGraph, classes: Iterable[str]) -> list[Finding]:
    """Road pieces traffic can enter but not leave, or leave but not enter: every
    vehicle edge whose ends are not both in the largest strongly connected part of the
    directed road network (one-way edges one way). Nodes at the map edge connect to
    the world outside both ways (traffic leaves and arrives there). Grouped into
    connected pieces."""
    wanted = set(classes)
    es = [e for e in graph.edges if e.for_vehicles and not e.tunnel and e.highway in wanted]
    outside = "<outside>"
    arcs: dict[str, list[str]] = {}
    for e in es:
        arcs.setdefault(e.start, []).append(e.end)
        if not e.oneway:
            arcs.setdefault(e.end, []).append(e.start)
    for n in sorted({n for e in es for n in (e.start, e.end)}):
        if graph.node(n).boundary:
            arcs.setdefault(n, []).append(outside)
            arcs.setdefault(outside, []).append(n)
    for v in arcs.values():
        v.sort()
    nodes = sorted(
        {n for e in es for n in (e.start, e.end)} | ({outside} if outside in arcs else set())
    )
    comps = _sccs(nodes, arcs)
    if not comps:
        return []
    main = set(sorted(comps, key=lambda c: (-len(c), c[0]))[0])
    stray = [e for e in es if not (e.start in main and e.end in main)]
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.get(x, x) != x:
            x = parent[x]
        return x

    for e in stray:
        ra, rb = find(e.start), find(e.end)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    groups: dict[str, list[RoadEdge]] = {}
    for e in stray:
        groups.setdefault(find(e.start), []).append(e)
    out: list[Finding] = []
    for _, group in sorted(groups.items()):
        ids = sorted(e.id for e in group)
        length = math.fsum(e.length for e in group)
        touches = any(n in main for e in group for n in (e.start, e.end))
        out.append(
            make(
                "traffic_island",
                "medium" if length >= 50.0 else "low",
                _mid(group[0]),
                ids,
                f"{len(ids)} road piece(s), {length:.0f} m in all, starting at {ids[0]}: "
                + (
                    "traffic can get in but not out, or out but not in (one-way streets "
                    "that lead nowhere), so cars there get stuck or never come."
                    if touches
                    else "not connected to the rest of the network; no traffic reaches them."
                ),
                (Fix("Remove these road pieces", tuple(_remove_road(i) for i in ids)),),
                {"length_m": _r(length), "edges": len(ids)},
            )
        )
    return out


def detect_cleanup_dead_ends(before: RoadGraph, after: RoadGraph) -> list[Finding]:
    """Vehicle dead ends that clean-up created: nodes with one vehicle edge after
    clean-up that had more than one before (not at the map edge)."""

    def degree(g: RoadGraph) -> dict[str, int]:
        d: dict[str, int] = {}
        for e in g.edges:
            if e.for_vehicles:
                d[e.start] = d.get(e.start, 0) + 1
                d[e.end] = d.get(e.end, 0) + 1
        return d

    d0, d1 = degree(before), degree(after)
    at: dict[str, RoadEdge] = {}
    for e in after.edges:
        if e.for_vehicles:
            at.setdefault(e.start, e)
            at.setdefault(e.end, e)
    out: list[Finding] = []
    for node_id in sorted(d1):
        if d1[node_id] != 1 or d0.get(node_id, 0) < 2:
            continue
        node = after.node(node_id)
        if node.boundary:
            continue
        e = at[node_id]
        out.append(
            make(
                "dead_end_from_cleanup",
                "low",
                (node.x, node.y),
                (node_id,),
                f"{e.highway} {e.id} now ends at {node_id}: the road it joined there was "
                "dropped by the clean-up (a stub, a plaza or a part not connected to the "
                "network), so traffic turns round here.",
                (),
                {"names": _names([e])},
            )
        )
    return out


def detect_dropped_names(
    dropped: Iterable[tuple[str, str]], positions: Mapping[str, tuple[float, float]]
) -> list[Finding]:
    """Named areas the zone stage dropped because they are too small to show."""
    out: list[Finding] = []
    for fid, why in dropped:
        if not why.startswith("named area under"):
            continue
        out.append(
            make(
                "named_area_dropped",
                "info",
                positions.get(fid),
                (fid,),
                f"Named area {fid} was left out of the zone names: it covers too few zone "
                f"cells ({why}) and its name would only flash by.",
                (),
            )
        )
    return out


def detect_emptied_parking(emptied: Iterable[tuple[str, float, float, int]]) -> list[Finding]:
    out: list[Finding] = []
    for src, x, y, accepted in emptied:
        out.append(
            make(
                "parked_site_emptied",
                "info",
                (x, y),
                (src,),
                f"Parking site {src} had room for {accepted} parked vehicle(s) but lost them "
                "all to the map-wide budget of the game's vehicle generators.",
                (),
                {"accepted": accepted},
            )
        )
    return out


def detect_stage_notes(notes: Iterable[tuple[str, str]]) -> list[Finding]:
    """Notes the stages print, collected as info findings. The ID uses the stage and
    the note with its numbers removed, so it survives a change of counts."""
    out: list[Finding] = []
    for stage, note in notes:
        key = "".join(ch for ch in note if not ch.isdigit() and ch not in ".-")
        out.append(
            make(
                "stage_note",
                "info",
                None,
                (f"stage:{stage}", f"note:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}"),
                f"Stage {stage} reported: {note}",
                (),
                {"stage": stage},
            )
        )
    return out


def detect_edit_orphans(orphans: Iterable[tuple[int, str, str]]) -> list[Finding]:
    out: list[Finding] = []
    for seq, feature, why in orphans:
        out.append(
            make(
                "edit_not_applied",
                "medium",
                None,
                (f"edit:{seq}", feature),
                f"Hand edit {seq} on {feature} was not applied: {why}.",
                (),
                {"seq": seq},
            )
        )
    return out


def _names(es: Iterable[RoadEdge]) -> dict[str, str]:
    return {e.id: e.name for e in es if e.name}


def _r(v: float | None) -> float | None:
    return None if v is None or not math.isfinite(v) else round(float(v), 2)
