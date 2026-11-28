"""Hand edits to the road graph, read from the override log (rule 7).

The roads stage reads the effective edits of a map (``saearth.edits.EditLog``) and
applies them to the graph straight after ``roadgraph.build_graph``, before clean-up,
so every later rule (junction merging, the bridge rule, grade separation) sees the
edited graph. Edits are keyed by the edge IDs ``build_graph`` gives
(``osm:way/123#0``), which are stable across rebuilds of the same data.

Layers and operations understood here:

- ``roads``, ``set``: change properties of an edge. Keys:
  ``bridge`` (bool), ``tunnel`` (bool), ``layer`` (int, -5..5) and
  ``deck`` (``"auto"``, ``"keep"`` or ``"ground"``: overrides the bridge rule),
  ``lanes_forward`` and ``lanes_backward`` (0..6) and ``width_m`` (3..40; the drawn width
  follows the lanes otherwise).
  A null value restores the generated value.
- ``roads``, ``delete``: remove the edge.
- ``junctions``, ``add``: feature ``junction:<edge a>+<edge b>``, props
  ``{"edges": [a, b]}``: the two edges are cut where they cross in plan and joined at
  a new node with the feature's ID (an at-grade junction the map data lacks).
- ``junctions``, ``delete``: withdraw such a junction.

Anything else in those layers (adding a road, an unknown key, a bad value, an edge
that no longer exists) is not applied and comes back as an orphan with the reason,
for the findings list. Edits in other layers are ignored here. Values are data, never
instructions.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from saearth.edits import Edit, replay
from saearth.generate.crossings import polyline_crossings, split_polyline
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

ROADS_LAYER = "roads"
JUNCTIONS_LAYER = "junctions"
FINDINGS_LAYER = "findings"
BUILDINGS_LAYER = "buildings"
DECK_VALUES = ("auto", "keep", "ground")


@dataclass(frozen=True)
class RoadEditResult:
    graph: RoadGraph
    applied: tuple[tuple[str, str], ...]
    """(feature id, what changed)."""
    orphans: tuple[tuple[int, str, str], ...]
    """(log seq, feature id, why it was not applied)."""


def junction_feature_id(a: str, b: str) -> str:
    """The stable feature ID of a hand-made junction between two edges."""
    lo, hi = sorted((a, b))
    return f"junction:{lo}+{hi}"


def road_base(graph: RoadGraph) -> dict[str, dict[str, dict[str, Any]]]:
    """The generated values the ``roads`` layer edits apply to."""
    return {
        ROADS_LAYER: {
            e.id: {
                "bridge": e.bridge,
                "tunnel": e.tunnel,
                "layer": e.layer,
                "deck": e.deck,
                "lanes_forward": e.lanes_forward,
                "lanes_backward": e.lanes_backward,
                "width_m": e.width_m,
            }
            for e in graph.edges
        }
    }


def _check(key: str, value: Any) -> str | None:
    if key in ("bridge", "tunnel"):
        return None if isinstance(value, bool) else f"{key} must be true or false"
    if key == "layer":
        ok = isinstance(value, int) and not isinstance(value, bool) and -5 <= value <= 5
        return None if ok else "layer must be a whole number from -5 to 5"
    if key == "deck":
        return None if value in DECK_VALUES else f"deck must be one of {list(DECK_VALUES)}"
    if key in ("lanes_forward", "lanes_backward"):
        ok = isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 6
        return None if ok else f"{key} must be a whole number from 0 to 6"
    if key == "width_m":
        ok = isinstance(value, int | float) and not isinstance(value, bool) and 3 <= value <= 40
        return None if ok else "width_m must be a number from 3 to 40"
    return f"unknown road property {key!r}"


def apply_road_edits(graph: RoadGraph, edits: Iterable[Edit]) -> RoadEditResult:
    """The graph with the ``roads`` and ``junctions`` edits applied (module docstring)."""
    road_edits: list[Edit] = []
    junction_edits: list[Edit] = []
    orphans: list[tuple[int, str, str]] = []
    for edit in edits:
        if edit.layer == ROADS_LAYER:
            if edit.op == "add":
                orphans.append((edit.seq, edit.feature, "adding roads is not supported yet"))
                continue
            bad = [why for k, v in edit.props.items() if v is not None and (why := _check(k, v))]
            if bad:
                orphans.append((edit.seq, edit.feature, "; ".join(bad)))
                continue
            road_edits.append(edit)
        elif edit.layer == JUNCTIONS_LAYER:
            junction_edits.append(edit)

    base = road_base(graph)
    replayed = replay(base, road_edits)
    orphans += [(o.edit.seq, o.edit.feature, o.reason) for o in replayed.orphans]
    props = replayed.features.get(ROADS_LAYER, {})
    applied: list[tuple[str, str]] = []
    out: list[RoadEdge] = []
    for e in graph.edges:
        p = props.get(e.id)
        if p is None:
            applied.append((e.id, "removed"))
            continue
        bridge = bool(p.get("bridge", e.bridge))
        tunnel = bool(p.get("tunnel", e.tunnel))
        layer = int(p.get("layer", e.layer))
        deck = str(p.get("deck", e.deck))
        lanes = (
            int(p.get("lanes_forward", e.lanes_forward)),
            int(p.get("lanes_backward", e.lanes_backward)),
        )
        width = float(p.get("width_m", e.width_m))
        if lanes != (e.lanes_forward, e.lanes_backward) or width != e.width_m:
            applied.append((e.id, f"lanes {lanes[0]}+{lanes[1]}, width {width:g} m"))
            e = replace(
                e,
                lanes_forward=lanes[0],
                lanes_backward=lanes[1],
                width_m=width,
                width_source="tag" if width != e.width_m else e.width_source,
            )
        if (bridge, tunnel, layer, deck) != (e.bridge, e.tunnel, e.layer, e.deck):
            changes = [
                f"{k} {old} -> {new}"
                for k, old, new in (
                    ("bridge", e.bridge, bridge),
                    ("tunnel", e.tunnel, tunnel),
                    ("layer", e.layer, layer),
                    ("deck", e.deck, deck),
                )
                if old != new
            ]
            e = replace(e, bridge=bridge, tunnel=tunnel, layer=layer, deck=deck)
            applied.append((e.id, ", ".join(changes)))
        out.append(e)
    result = graph.with_edges(out)

    # Junctions: replayed in their own layer so a later delete withdraws an add.
    jreplay = replay({}, junction_edits)
    orphans += [(o.edit.seq, o.edit.feature, o.reason) for o in jreplay.orphans]
    seq_of = {e.feature: e.seq for e in junction_edits}
    for feature, jprops in sorted(jreplay.features.get(JUNCTIONS_LAYER, {}).items()):
        ids = jprops.get("edges")
        if not (isinstance(ids, list) and len(ids) == 2 and all(isinstance(i, str) for i in ids)):
            orphans.append((seq_of.get(feature, -1), feature, "edges must list two edge ids"))
            continue
        made = _join(result, feature, ids[0], ids[1])
        if isinstance(made, str):
            orphans.append((seq_of.get(feature, -1), feature, made))
            continue
        result = made
        applied.append((feature, f"junction made between {ids[0]} and {ids[1]}"))
    return RoadEditResult(result, tuple(applied), tuple(sorted(orphans)))


def _join(graph: RoadGraph, node_id: str, a_id: str, b_id: str) -> RoadGraph | str:
    edges = {e.id: e for e in graph.edges}
    if a_id not in edges or b_id not in edges:
        missing = [i for i in (a_id, b_id) if i not in edges]
        return f"edge(s) not in the graph: {missing}"
    a, b = edges[a_id], edges[b_id]
    if {a.start, a.end} & {b.start, b.end}:
        return "the two edges already share a node"
    hits = polyline_crossings(a.points, b.points)
    if not hits:
        return "the two edges do not cross"
    x, y, sa, sb, _ = hits[0]
    node = RoadNode(node_id, x, y)
    out = [e for e in graph.edges if e.id not in (a_id, b_id)]
    for e, s in ((a, sa), (b, sb)):
        out.extend(_cut(e, s, node_id))
    return graph.with_edges(out, [node])


def _cut(e: RoadEdge, station: float, node_id: str) -> list[RoadEdge]:
    """``e`` cut at ``station`` into ``<id>~j0`` and ``<id>~j1`` meeting at ``node_id``;
    a cut at an end just moves that end onto the node."""
    length = e.length
    if station <= 1e-6:
        return [replace(e, start=node_id)]
    if station >= length - 1e-6:
        return [replace(e, end=node_id)]
    first, second = split_polyline(e.points, [station])
    return [
        replace(e, id=f"{e.id}~j0", end=node_id, points=first),
        replace(e, id=f"{e.id}~j1", start=node_id, points=second),
    ]


def deleted_features(edits: Iterable[Edit], layer: str) -> frozenset[str]:
    """Feature IDs of ``layer`` deleted by the effective edits (a later add brings
    one back)."""
    gone: set[str] = set()
    for edit in edits:
        if edit.layer != layer:
            continue
        if edit.op == "delete":
            gone.add(edit.feature)
        else:
            gone.discard(edit.feature)
    return frozenset(gone)


def reviewed_findings(edits: Iterable[Edit]) -> dict[str, Mapping[str, Any]]:
    """Finding ID -> review props for every finding marked reviewed in the log."""
    state = replay({}, [e for e in edits if e.layer == FINDINGS_LAYER]).features
    return dict(sorted(state.get(FINDINGS_LAYER, {}).items()))


def base_edge_id(edge_id: str) -> str:
    """The edge ID ``build_graph`` gave, without the suffixes later stages add when they
    split an edge (``~a``, ``~g1``, ``~j0``, ...): the key edits use."""
    return edge_id.split("~", 1)[0]


def edits_for(edits: Sequence[Edit], layers: Iterable[str]) -> list[Edit]:
    wanted = set(layers)
    return [e for e in edits if e.layer in wanted]
