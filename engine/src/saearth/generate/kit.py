"""The lived-in kit, steps 1 and 2 (docs/research/lived-in-kit.md section 7,
docs/spikes/33-lived-in-kit.md): small stock objects and fences placed by general rules
from map data, as a world-model layer (``KitPlan``). This module writes no file: the
caller grounds the placements (``saearth.generate.props.ground_heights``), writes them
as placement files and builds the fence geometry (``saearth.generate.kit_fences``).

Rules (each reads its numbers from the kit style, ``saearth.generate.kit_style``):

- ``mapped``: mapped points the props stage does not place: ``power=pole`` (a pole),
  ``amenity=vending_machine``, ``amenity=recycling``, ``leisure=picnic_table``,
  ``advertising=billboard``, and the ``shelter=yes``, ``bench=yes``, ``bin=yes`` tags on
  a ``highway=bus_stop`` (a shelter, bench or bin beside the stop's sign). A point on a
  carriageway or walk is pushed off it, at most ``mapped snap`` metres.
- ``poles``: roadside poles where the map has none: on one side of the streets of the
  listed classes that at least ``min_fronts`` buildings front (the side with more
  fronts), every ``span`` metres where the street has ``open_fronts`` or more fronts per
  100 m, else every ``open_span``; set back from the carriageway edge, and further out
  past a walk when the first spot is on it; none within ``mapped_clear`` of a mapped pole
  or power line. Filled by value (fronts per 100 m) up to the pole cap.
- ``bins``: a dumpster off the back wall (the wall facing away from the street) of
  commercial buildings, a share of them with bags beside it.
- ``clutter``: pallets, crates and drums beside industrial buildings (not on the street
  side), one pile per ``per_m2`` of footprint up to ``max``; a row of containers per
  ``containers`` m2; a pile behind a share (``back_lot``) of commercial buildings.
- ``farm``: bales beside farm-class buildings.
- ``fields``: fences and hedges along field sides and the field-edge and orchard tree
  points (``saearth.generate.farmland.FieldEdges``, docs/spikes/57): cut at every
  keep-out and ``clear`` metres from carriageways (a gate where a track or driveway
  enters), none where something is planted already (a wood edge), a side two fields
  share built once; capped by ``budget field_m`` metres and ``field_trees`` trees.
- ``power``: mapped ``power=line|minor_line`` ways (``saearth.generate.power``): the
  stock lattice pylon at each mapped tower and the kit's pole at each mapped pole, filled
  along the line where the mapped supports are far apart; tier 0, a pylon moved along its
  line off a keep-out (``power snap``). A mapped ``power=substation`` outline becomes a
  compound: the stock chain-link pieces along it (none where a mapped fence or wall runs
  within ``substation fence_clear`` metres of it), and the stock substation pieces on a
  grid inside it, ``substation spacing`` metres apart and ``edge`` metres in from the
  outline, the middle first, at most ``max`` per compound. Pylons and substation pieces
  have a cap of their own (``budget pylons``).
- ``cemetery``: rows of stock gravestones inside every mapped cemetery
  (``saearth.generate.cemetery``, docs/spikes/103): whole plots of stones in one model on
  level ground, single stones elsewhere, with a cap of their own (``budget graves``).
- ``fences``: mapped ``barrier=fence|wall|city_wall|hedge`` ways. Chain-link (by
  ``fence_type``, or no type inside the ``unknown_in`` land uses) becomes stock
  chain-link pieces laid end to end; other fences, walls and hedges (a solid block of
  the ``hedge`` look, ``hedge_height`` by ``hedge_thick``) become ``FenceRun``s
  (generated geometry). Both are cut where they would cross a keep-out.

Keep-outs: every object is tested by sample points over its turned footprint against
``KitSpace`` (carriageway, walk, stair/landing/door walk/forecourt, building, water,
junction sight for tall objects, placed objects). Candidates are taken in value order
(tier, value, ID), mapped first; the budget then thins in the same order: kit objects
per km2 of built-up ground and per tile, poles, fence pieces and generated fence metres
each with a cap of their own, and models with an ``object.dat`` entry (Dummy pool).

Determinism: inputs are sorted by stable ID; every choice comes from SHA-256 of an ID
(``_h``), never from a random generator. IDs are ``kit/<rule>/<feature>/<n>``; a hand
edit deleting one (layer ``kit``) removes it (rule 7).
"""

from __future__ import annotations

import hashlib
import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.fetch.kit import RawKit
from saearth.generate._propfeatures import PropArea, points_inside
from saearth.generate.building_class import Front
from saearth.generate.buildings import rule_class
from saearth.generate.cemetery import GRAVE_ROLES, plan_cemeteries
from saearth.generate.farmland import FieldEdges
from saearth.generate.kit_space import KitSpace, LineLayer, footprint_points
from saearth.generate.kit_style import KitStyle
from saearth.generate.power import PowerLine, line_supports
from saearth.generate.props import Placement
from saearth.model.buildings import Building
from saearth.model.coords import LocalFrame, in_core_box, tile_index, tile_index_or_none
from saearth.model.roadgraph import RoadGraph

__all__ = [
    "GRAVE_ROLES",
    "KIT_LAYER",
    "FenceRun",
    "KitFeatures",
    "KitLine",
    "KitModelInfo",
    "KitPlan",
    "KitPoint",
    "build_kit_features",
    "decide_kit",
]

F64 = NDArray[np.float64]
GroundFn = Callable[[F64, F64], F64]
KIT_LAYER = "kit"
TILE_KM2 = 0.0625

MAPPED_KINDS = {
    "pole": "pole",
    "vending_machine": "vending",
    "recycling": "recycling",
    "picnic_table": "picnic",
    "billboard": "billboard",
}
"""Point kind -> kit role for mapped points."""
CHAINLINK_LONGEST_FIRST = True
POWER_POINTS = ("tower", "pole", "portal")
POWER_ROLES = ("pylon", "substation")

# --------------------------------------------------------------------------------------
# Features
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class KitPoint:
    id: str
    kind: str
    x: float
    y: float
    tags: tuple[tuple[str, str], ...]


@dataclass(frozen=True, eq=False)
class KitLine:
    id: str
    kind: str
    """``fence``, ``wall``, ``hedge``, ``retaining_wall``, ``guard_rail``, ``power_line``,
    ``substation`` (its outline)."""
    points: F64
    tags: tuple[tuple[str, str], ...]


@dataclass(frozen=True, eq=False)
class KitFeatures:
    points: tuple[KitPoint, ...]
    lines: tuple[KitLine, ...]
    counts: Mapping[str, int]
    """``key=value`` counts of the raw data inside the extent (``n:``/``w:`` prefixes)."""


def _point_kind(tags: Mapping[str, str]) -> str | None:
    power = tags.get("power")
    if power in ("pole", "tower", "portal", "transformer", "substation"):
        return power
    amenity = tags.get("amenity")
    if amenity in ("vending_machine", "recycling", "bicycle_parking", "toilets", "shelter"):
        return amenity
    if tags.get("leisure") == "picnic_table":
        return "picnic_table"
    if tags.get("advertising") == "billboard":
        return "billboard"
    if tags.get("advertising"):
        return "advertising"
    if tags.get("highway") == "bus_stop":
        return "bus_stop"
    if tags.get("man_made"):
        return "man_made"
    if tags.get("tourism") == "picnic_site":
        return "picnic_site"
    return None


def _line_kind(tags: Mapping[str, str]) -> str | None:
    barrier = tags.get("barrier")
    if barrier in ("fence", "hedge", "retaining_wall", "guard_rail"):
        return barrier
    if barrier in ("wall", "city_wall"):
        return "wall"
    if tags.get("power") in ("line", "minor_line"):
        return "power_line"
    if tags.get("power") == "substation":
        return "substation"
    return None


def build_kit_features(raw: RawKit, frame: LocalFrame, extent: tuple[float, float]) -> KitFeatures:
    """The raw kit data in local metres, points and lines inside the extent (a line is
    kept when any of its points is inside), sorted by ID."""
    lo, hi = extent

    def inside(x: float, y: float) -> bool:
        return lo <= x <= hi and lo <= y <= hi

    points: list[KitPoint] = []
    counts: dict[str, int] = {}
    for p in raw.points:
        x, y = frame.to_local(p.lat, p.lon)
        if not inside(x, y):
            continue
        tags = p.tag_map()
        for key in ("power", "amenity", "leisure", "tourism", "man_made", "highway", "advertising"):
            if key in tags:
                name = f"n:{key}={tags[key]}"
                counts[name] = counts.get(name, 0) + 1
        kind = _point_kind(tags)
        if kind is not None:
            points.append(KitPoint(p.feature_id, kind, round(x, 3), round(y, 3), p.tags))
    lines: list[KitLine] = []
    for w in raw.ways:
        xy = [frame.to_local(*raw.coords[r]) for r in w.node_refs if r in raw.coords]
        if len(xy) < 2 or not any(inside(x, y) for x, y in xy):
            continue
        tags = w.tag_map()
        for key in ("barrier", "power", "man_made", "landuse", "industrial", "advertising"):
            if key in tags:
                name = f"w:{key}={tags[key]}"
                counts[name] = counts.get(name, 0) + 1
        kind = _line_kind(tags)
        if kind is not None:
            lines.append(KitLine(w.feature_id, kind, np.round(np.array(xy), 3), w.tags))
    points.sort(key=lambda q: q.id)
    lines.sort(key=lambda q: q.id)
    return KitFeatures(tuple(points), tuple(lines), dict(sorted(counts.items())))


# --------------------------------------------------------------------------------------
# Models and output
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class KitModelInfo:
    """A kit model checked against the user's install (``saearth.build.glue.kitglue``)."""

    role: str
    name: str
    model_id: int
    facing: str
    box: tuple[float, float, float, float]
    """Plan box in model space (x0, y0, x1, y1) from the model's bounds."""
    base_z: float
    height: float
    dynamic: bool
    draw_distance: float = 0.0
    axis: str = ""
    length_m: float = 0.0
    copy: bool = False
    """Defined by a stock IDE file the slim base drops: the map copies the model and
    defines it itself (``kitglue.write_copies``)."""
    weight: float = 1.0
    sink_m: float = 0.0
    distance: float = 0.0
    """The table's ``weight``, ``sink`` and ``distance`` (``kit_style.KitModel``)."""


@dataclass(frozen=True, eq=False)
class FenceRun:
    """A fence or wall to build as geometry: its centre line (n, 2), sampled about every
    2 m, with its look role, height and thickness (0: a single double-sided panel)."""

    id: str
    feature: str
    kind: str
    look: str
    points: F64
    height_m: float
    thick_m: float

    @property
    def length_m(self) -> float:
        return float(np.hypot(*np.diff(self.points, axis=0).T).sum())


@dataclass(frozen=True, eq=False)
class KitPlan:
    placements: tuple[Placement, ...]
    """Sorted by ID."""
    runs: tuple[FenceRun, ...]
    footprints: Mapping[str, tuple[float, float, float, float]]
    """Placement ID -> the model's plan box (for the measure)."""
    before: Mapping[str, int]
    after: Mapping[str, int]
    rejected: Mapping[str, int]
    caps: Mapping[str, float]
    notes: tuple[str, ...] = ()
    data: Mapping[str, int] = field(default_factory=dict)
    tall: frozenset[str] = frozenset()
    """IDs of placements taller than the sight height (kept out of junction discs)."""
    field_trees: tuple[tuple[str, str, float, float], ...] = ()
    """(id, kind, x, y) of field-edge and orchard trees that passed the keep-outs, for
    the forest stage to build (``farmland``; kind ``hedgerow`` or ``orchard``)."""
    power_lines: tuple[PowerLine, ...] = ()
    """The mapped power lines through the core, their support IDs in line order."""
    keep: frozenset[str] = frozenset()
    """Placements the pool guard must never thin (supports that carry a wire)."""
    distances: Mapping[str, float] = field(default_factory=dict)
    """Model name -> the draw distance a copied model is defined with, where its table
    line names one (``kitglue.write_copies``)."""

    def counts(self, by: str = "category") -> dict[str, int]:
        out: dict[str, int] = {}
        for p in self.placements:
            key = str(getattr(p, by))
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items()))

    @property
    def fence_m(self) -> float:
        return sum(r.length_m for r in self.runs)


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------


def _h(*parts: object) -> float:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def _deg(x: float, y: float) -> float:
    return math.degrees(math.atan2(y, x)) % 360.0


def _heading(model: KitModelInfo, tx: float, ty: float, key: str) -> float:
    """Heading that runs the model's ``facing`` axis along (tx, ty)."""
    flip = 180.0 if _h("flip", key) < 0.5 else 0.0
    if model.facing == "along_x":
        return (_deg(tx, ty) + flip) % 360.0
    if model.facing == "along_y":
        return (_deg(tx, ty) - 90.0 + flip) % 360.0
    return _h("heading", key) * 360.0


@dataclass
class _Cand:
    id: str
    role: str
    rule: str
    tier: int
    value: float
    options: list[tuple[float, float, float, float]]
    """(x, y, tangent x, tangent y) tried in order."""
    source: str
    pick: str = ""
    """Key for the model choice (defaults to the ID)."""
    toward: bool = False
    """The option's tangent is the way the model's +x must point (no hashed flip): a
    food cart's front, where its buyer stands."""


def _edges(ring: F64) -> list[tuple[F64, F64, F64, float]]:
    """(start, unit tangent, outward normal, length) per edge of a CCW ring."""
    out = []
    n = ring.shape[0]
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        d = b - a
        length = float(np.hypot(*d))
        if length < 1e-6:
            continue
        t = d / length
        out.append((a, t, np.array([t[1], -t[0]]), length))
    return out


def _wall_spots(
    b: Building,
    away: F64 | None,
    min_dot: float,
    step: float,
    gap: float,
    depth: float,
) -> list[tuple[float, float, float, float]]:
    """Spots ``gap + depth`` out from the walls whose outward normal points along
    ``away`` (dot at least ``min_dot``; None: every wall), every ``step`` metres along
    each wall, best-facing walls first, the middle of each wall first."""
    rows = []
    for k, (a, t, nrm, length) in enumerate(_edges(np.asarray(b.outer, dtype=np.float64))):
        dot = 1.0 if away is None else float(np.dot(nrm, away))
        if dot < min_dot or length < 1.0:
            continue
        count = max(1, int(length // step))
        offs = sorted(
            ((i + 0.5) * length / count for i in range(count)), key=lambda s: abs(s - length / 2)
        )
        for j, s in enumerate(offs):
            p = a + t * s + nrm * (gap + depth)
            rows.append((-dot, k, j, (float(p[0]), float(p[1]), float(t[0]), float(t[1]))))
    rows.sort(key=lambda r: (r[0], r[2], r[1]))
    return [r[3] for r in rows]


def _box_depth(models: Sequence[KitModelInfo]) -> float:
    """Half depth across the wall of the deepest model (its non-facing axis)."""
    out = 0.3
    for m in models:
        x0, y0, x1, y1 = m.box
        out = max(out, (y1 - y0) / 2 if m.facing == "along_x" else (x1 - x0) / 2)
    return out


# --------------------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------------------


def _push_options(
    space: KitSpace, x: float, y: float, snap: float
) -> list[tuple[float, float, float, float]]:
    """The point, then pushed out from the nearest carriageway or walk edge in 0.5 m
    steps up to ``snap``; the tangent is the nearest carriageway's (or +x)."""
    near = space.carriageway.index.nearest(x, y)
    tx, ty = (near.tx, near.ty) if near is not None else (1.0, 0.0)
    opts = [(x, y, tx, ty)]
    layers = [space.carriageway, space.walk]
    if space.sidewalk is not None:
        layers.append(space.sidewalk)
    for layer in layers:
        nr = layer.index.nearest(x, y)
        if nr is None:
            continue
        nx, ny = x - nr.px, y - nr.py
        norm = math.hypot(nx, ny)
        if norm < 1e-6:
            nx, ny, norm = nr.ty, -nr.tx, 1.0
        nx, ny = nx / norm, ny / norm
        for k in range(1, int(snap / 0.5) + 1):
            opts.append((x + nx * 0.5 * k, y + ny * 0.5 * k, tx, ty))
    return opts


def _mapped(features: KitFeatures, space: KitSpace, snap: float) -> list[_Cand]:
    out = []
    for p in features.points:
        tags = dict(p.tags)
        if p.kind in MAPPED_KINDS:
            role = MAPPED_KINDS[p.kind]
            out.append(
                _Cand(
                    f"kit/mapped/{p.id}",
                    role,
                    "mapped",
                    0,
                    1.0,
                    _push_options(space, p.x, p.y, snap),
                    p.id,
                )
            )
        elif p.kind == "bus_stop":
            near = space.carriageway.index.nearest(p.x, p.y)
            tx, ty = (near.tx, near.ty) if near is not None else (1.0, 0.0)
            nx, ny = (p.x - near.px, p.y - near.py) if near is not None else (0.0, 1.0)
            norm = math.hypot(nx, ny) or 1.0
            nx, ny = nx / norm, ny / norm
            riders = [
                (k, role)
                for k, role in (("shelter", "shelter"), ("bench", "bench"), ("bin", "bin"))
                if tags.get(k) == "yes"
            ]
            if any(k == "shelter" for k, _ in riders):
                riders = [r for r in riders if r[0] != "bench"]  # the shelter has a seat
            for n, (key, role) in enumerate(riders):
                along = (2.5, -2.5, 4.0, -4.0) if key != "shelter" else (0.0, 3.0, -3.0)
                opts = []
                for s in along:
                    for back in (1.0, 1.8, 2.6):
                        opts.append((p.x + tx * s + nx * back, p.y + ty * s + ny * back, tx, ty))
                out.append(_Cand(f"kit/mapped/{p.id}/{n}", role, "mapped", 0, 0.95, opts, p.id))
    return out


def _fronts_by_edge(fronts: Mapping[str, Front]) -> dict[str, dict[int, int]]:
    out: dict[str, dict[int, int]] = {}
    for bid in sorted(fronts):
        f = fronts[bid]
        sides = out.setdefault(f.edge_id, {})
        sides[f.side] = sides.get(f.side, 0) + 1
    return out


def _street_sides(
    graph: RoadGraph, by_edge: Mapping[str, Mapping[int, int]], classes: frozenset[str]
) -> dict[str, int]:
    """The side (+1 left, -1 right of the edge's direction) of every pole street, the
    same for every edge of one street (its name, else its source way), so a line does
    not jump across the street at each junction: the side with more fronts over the
    whole street, with the edges turned to the street's longest edge's direction."""
    groups: dict[str, list[tuple[str, F64]]] = {}
    for e in sorted(graph.edges, key=lambda q: q.id):
        if not e.for_vehicles or e.highway.removesuffix("_link") not in classes:
            continue
        pts = np.asarray(e.points, dtype=np.float64)[:, :2]
        key = f"name:{e.name}" if e.name else f"way:{e.source_id or e.id}"
        groups.setdefault(key, []).append((e.id, pts[-1] - pts[0]))
    out: dict[str, int] = {}
    for key in sorted(groups):
        members = groups[key]
        ref = max(members, key=lambda m: (float(np.hypot(*m[1])), m[0]))[1]
        turn = {eid: (1 if float(np.dot(d, ref)) >= 0 else -1) for eid, d in members}
        score = 0
        for eid, _ in members:
            s = by_edge.get(eid, {})
            score += turn[eid] * (s.get(1, 0) - s.get(-1, 0))
        side = 1 if score > 0 else -1 if score < 0 else (1 if _h("side", key) < 0.5 else -1)
        for eid, _ in members:
            out[eid] = side * turn[eid]
    return out


def _pole_streets_skipped(
    graph: RoadGraph,
    fronts: Mapping[str, Front],
    buildings: Sequence[Building],
    style: KitStyle,
    skip_land: Sequence[F64],
) -> set[str]:
    """Street edges that get no fallback poles: at least ``skip_share`` of the buildings
    fronting the edge are of the ``skip_classes`` (a commercial or civic street), or the
    edge's middle lies in the ``skip_land`` land use (its rings given)."""
    skip_classes = style.words("poles", "skip_classes")
    share = style.num("poles", "skip_share", 0.5)
    cls = {b.id: rule_class(b) for b in buildings}
    total: dict[str, int] = {}
    hit: dict[str, int] = {}
    for bid in sorted(fronts):
        eid = fronts[bid].edge_id
        total[eid] = total.get(eid, 0) + 1
        if cls.get(bid) in skip_classes:
            hit[eid] = hit.get(eid, 0) + 1
    out = {e for e, n in total.items() if skip_classes and hit.get(e, 0) >= share * n}
    if skip_land:
        # Every middle in one even-odd test: each point's answer is its own crossings
        # (the same expression per point and edge), so one call over all of them gives
        # what one call per point gave.
        rings = list(skip_land)
        ids: list[str] = []
        mids: list[F64] = []
        for e in sorted(graph.edges, key=lambda q: q.id):
            if e.id in out or not e.for_vehicles:
                continue
            pts = np.asarray(e.points, dtype=np.float64)[:, :2]
            mids.append(pts[len(pts) // 2] if len(pts) > 2 else pts.mean(axis=0))
            ids.append(e.id)
        if ids:
            mx = np.array([float(m[0]) for m in mids], dtype=np.float64)
            my = np.array([float(m[1]) for m in mids], dtype=np.float64)
            inside = points_inside(rings, mx, my)
            out.update(i for i, hit in zip(ids, inside.tolist(), strict=True) if hit)
    return out


def _poles(
    graph: RoadGraph,
    fronts: Mapping[str, Front],
    features: KitFeatures | None,
    style: KitStyle,
    space: KitSpace,
    skipped: frozenset[str] = frozenset(),
) -> list[_Cand]:
    classes = style.words("poles", "roads")
    min_fronts = style.num("poles", "min_fronts", 2)
    span = style.num("poles", "span", 30.0)
    open_span = style.num("poles", "open_span", 60.0)
    open_fronts = style.num("poles", "open_fronts", 6.0)
    setback = style.num("poles", "setback", 0.6)
    behind = style.num("poles", "behind_walk", 0.5)
    clear = style.num("poles", "mapped_clear", 25.0)
    if span <= 0:
        return []
    mapped = [(p.x, p.y) for p in (features.points if features else ()) if p.kind == "pole"]
    mapped_xy = np.array(mapped, dtype=np.float64).reshape(-1, 2)
    lines = LineLayer(
        "power",
        [
            (ln.points, 0.0)
            for ln in (features.lines if features else ())
            if ln.kind == "power_line"
        ],
    )
    by_edge = _fronts_by_edge(fronts)
    sides_of = _street_sides(graph, by_edge, classes)
    out = []
    for e in sorted(graph.edges, key=lambda q: q.id):
        hw = e.highway.removesuffix("_link")
        if not e.for_vehicles or e.bridge or e.tunnel or hw not in classes:
            continue
        sides = by_edge.get(e.id, {})
        total = sum(sides.values())
        if total < min_fronts:
            continue
        if e.id in skipped:
            space.count("poles:street kind (commercial frontage or land use)")
            continue
        pts = np.asarray(e.points, dtype=np.float64)[:, :2]
        seg = np.diff(pts, axis=0)
        lens = np.hypot(seg[:, 0], seg[:, 1])
        length = float(lens.sum())
        if length < 10.0:
            continue
        per100 = total / max(length / 100.0, 0.5)
        step = span if per100 >= open_fronts else open_span
        side = sides_of.get(e.id, 1)
        half = e.width_m / 2
        cum = np.concatenate([[0.0], np.cumsum(lens)])
        k = 0
        s = step / 2
        while s < length - 2.0:
            i = min(int(np.searchsorted(cum, s, side="right")) - 1, len(lens) - 1)
            if lens[i] < 1e-6:
                s += step
                continue
            t = seg[i] / lens[i]
            p = pts[i] + t * (s - cum[i])
            # The side the fronts are on: +1 is the edge's left (the Front convention is
            # the sign of the cross product of the tangent and the offset).
            nrm = np.array([-t[1], t[0]]) * side
            too_close = False
            if mapped_xy.shape[0]:
                too_close = bool((np.hypot(*(mapped_xy - p).T) < clear).any())
            if not too_close and lines.segments.shape[0]:
                too_close = bool(lines.clearance(np.array([p[0]]), np.array([p[1]]))[0] < clear)
            if too_close:
                space.count("poles:mapped nearby")
            else:
                opts = []
                for back in (setback, setback + 0.6):
                    q = p + nrm * (half + back)
                    opts.append((float(q[0]), float(q[1]), float(t[0]), float(t[1])))
                # Past a walk or a kerbed sidewalk: its outer (back) edge plus
                # behind_walk, so the walk keeps its whole width (docs/spikes/38).
                first = (
                    float(p[0] + nrm[0] * (half + setback)),
                    float(p[1] + nrm[1] * (half + setback)),
                )
                for layer in (space.walk, space.sidewalk):
                    if layer is None:
                        continue
                    wn = layer.index.nearest(*first)
                    if wn is None or wn.clearance >= 0.5:
                        continue
                    for extra in (0.0, 0.6, 1.2):
                        q0 = np.array([wn.px, wn.py]) + nrm * (
                            wn.distance - wn.clearance + behind + extra
                        )
                        opts.append((float(q0[0]), float(q0[1]), float(t[0]), float(t[1])))
                out.append(
                    _Cand(
                        f"kit/poles/{e.id}/{k}",
                        "pole",
                        "poles",
                        2,
                        min(per100 / 100.0, 0.99),
                        opts,
                        e.id,
                    )
                )
            k += 1
            s += step
    return out


def _bins(
    buildings: Sequence[Building],
    fronts: Mapping[str, Front],
    style: KitStyle,
    models: Mapping[str, tuple[KitModelInfo, ...]],
) -> list[_Cand]:
    classes = style.words("bins", "classes")
    min_area = style.num("bins", "min_area", 120.0)
    gap = style.num("bins", "wall_gap", 0.6)
    share = style.num("bins", "share", 1.0)
    bags = style.num("bins", "bags", 0.5)
    back_lot = style.num("clutter", "back_lot", 0.0)
    depth = _box_depth(models.get("dumpster", ()))
    out = []
    for b in buildings:
        if rule_class(b) not in classes or b.area_m2 < min_area:
            continue
        f = fronts.get(b.id)
        if f is None:
            continue
        away = -np.asarray(f.direction, dtype=np.float64)
        if _h("bins", b.id) < share:
            spots = _wall_spots(b, away, 0.3, 3.0, gap, depth)
            if spots:
                out.append(_Cand(f"kit/bins/{b.id}/0", "dumpster", "bins", 3, 0.8, spots, b.id))
                if _h("bags", b.id) < bags:
                    out.append(
                        _Cand(
                            f"kit/bins/{b.id}/1",
                            "bags",
                            "bins",
                            3,
                            0.7,
                            _wall_spots(b, away, 0.3, 2.0, gap, 0.5),
                            b.id,
                        )
                    )
        if back_lot > 0 and _h("backlot", b.id) < back_lot:
            spots = _wall_spots(b, away, 0.0, 2.5, gap + 0.4, 0.9)
            if spots:
                role = "pallets" if _h("lotrole", b.id) < 0.5 else "crates"
                out.append(_Cand(f"kit/clutter/{b.id}/lot", role, "clutter", 4, 0.45, spots, b.id))
    return out


def _clutter(
    buildings: Sequence[Building],
    fronts: Mapping[str, Front],
    style: KitStyle,
    models: Mapping[str, tuple[KitModelInfo, ...]],
) -> list[_Cand]:
    classes = style.words("clutter", "classes")
    gap = style.num("clutter", "wall_gap", 1.0)
    per = style.num("clutter", "per_m2", 400.0)
    most = int(style.num("clutter", "max", 6))
    per_row = style.num("clutter", "containers", 4000.0)
    row_n = int(style.num("clutter", "row", 3))
    roles = ("pallets", "crates", "drums")
    out = []
    for b in buildings:
        if rule_class(b) not in classes or per <= 0:
            continue
        f = fronts.get(b.id)
        street = np.asarray(f.direction, dtype=np.float64) if f is not None else None
        # Spots on every wall that does not face the street, best facing away first.
        away = -street if street is not None else None
        spots = _wall_spots(b, away, -0.3, 5.0, gap, 0.9)
        n = min(most, max(1, math.ceil(b.area_m2 / per)))
        for k in range(n):
            role = roles[int(_h("role", b.id, k) * len(roles)) % len(roles)]
            opts = spots[k:] + spots[:k]
            out.append(
                _Cand(f"kit/clutter/{b.id}/{k}", role, "clutter", 4, 0.5 - 0.01 * k, opts, b.id)
            )
        if per_row > 0 and b.area_m2 >= per_row and models.get("container"):
            depth = _box_depth(models["container"])
            rows = min(2, int(b.area_m2 // per_row))
            wall = _wall_spots(b, away, 0.3, 7.6, gap + 0.5, depth)
            for r in range(rows):
                for c in range(row_n):
                    j = r * row_n + c
                    if j >= len(wall):
                        break
                    out.append(
                        _Cand(
                            f"kit/clutter/{b.id}/c{j}",
                            "container",
                            "clutter",
                            4,
                            0.4 - 0.01 * j,
                            [wall[j]],
                            b.id,
                        )
                    )
    return out


CART_ROLE = "foodcart"
CART_VENDOR_M = 1.0
"""The stock food vendor script stands its vendor this far behind the cart (model -x)
and the buyer this far in front (+x); read from the user's script.img."""
CART_BACK_PAD_M = 1.4
"""The cart's tested box reaches this far behind it, so the vendor's spot is clear."""
CART_HALF_X = 0.8
"""About half the carts' depth along the model's x (their bounds: 0.66 to 0.83 m)."""
CART_MAX_OPTIONS = 80


def _cart_count(area_m2: float, style: KitStyle) -> int:
    per = style.num("carts", "park_per_m2", 60000.0)
    most = int(style.num("carts", "park_max", 2))
    n = int(area_m2 // per) if per > 0 else 1
    return max(1, min(most, n))


def _park_cart_spots(
    park: PropArea, space: KitSpace, back: float, inset: float
) -> list[tuple[float, float, float, float]]:
    """(x, y, front x, front y) spots for a cart in a park: beside the paths inside it
    (front to the path), then just inside its edge (front to the edge), each group in
    hashed order."""
    x0, y0, x1, y1 = park.bbox()
    segs = space.walk.segments
    paths: list[tuple[float, float, float, float]] = []
    if segs.shape[0]:
        ax, ay, bx, by = segs[:, 0], segs[:, 1], segs[:, 2], segs[:, 3]
        near = (
            (np.minimum(ax, bx) <= x1)
            & (np.maximum(ax, bx) >= x0)
            & (np.minimum(ay, by) <= y1)
            & (np.maximum(ay, by) >= y0)
        )
        rows: list[tuple[float, float, float, float, float]] = []
        for i in np.flatnonzero(near):
            sx, sy, ex, ey, half = (float(v) for v in segs[i, :5])
            length = math.hypot(ex - sx, ey - sy)
            if length < 1.0:
                continue
            tx, ty = (ex - sx) / length, (ey - sy) / length
            for k in range(max(1, int(length // 6.0))):
                s = (k + 0.5) * length / max(1, int(length // 6.0))
                rows.append((sx + tx * s, sy + ty * s, tx, ty, half))
        if rows:
            arr = np.array(rows, dtype=np.float64)
            inside = points_inside(park.rings, arr[:, 0], arr[:, 1])
            for px, py, tx, ty, half in arr[inside]:
                off = half + space.margins.walk + back + CART_HALF_X
                for side in (1.0, -1.0):
                    nx, ny = -ty * side, tx * side
                    paths.append((px + nx * off, py + ny * off, -nx, -ny))
    if paths:
        arr = np.array(paths, dtype=np.float64)
        keep = points_inside(park.rings, arr[:, 0], arr[:, 1])
        paths = [p for p, ok in zip(paths, keep, strict=True) if ok]
    edges: list[tuple[float, float, float, float]] = []
    for ring in park.rings:
        for a, t, nrm, length in _edges(np.asarray(ring, dtype=np.float64)):
            for k in range(max(1, int(length // 8.0))):
                p = a + t * ((k + 0.5) * length / max(1, int(length // 8.0)))
                for sign in (1.0, -1.0):
                    q = p + nrm * sign * inset
                    edges.append(
                        (float(q[0]), float(q[1]), float(-nrm[0] * sign), float(-nrm[1] * sign))
                    )
    if edges:
        arr = np.array(edges, dtype=np.float64)
        keep = points_inside(park.rings, arr[:, 0], arr[:, 1])
        edges = [e for e, ok in zip(edges, keep, strict=True) if ok]
    paths.sort(key=lambda o: _h("cartpath", park.id, round(o[0], 2), round(o[1], 2)))
    edges.sort(key=lambda o: _h("cartedge", park.id, round(o[0], 2), round(o[1], 2)))
    return (paths + edges)[:CART_MAX_OPTIONS]


def _carts(
    parks: Sequence[PropArea],
    buildings: Sequence[Building],
    fronts: Mapping[str, Front],
    style: KitStyle,
    space: KitSpace,
) -> list[_Cand]:
    """Food carts: in parks beside their paths (or just inside their edge), and on busy
    downtown streets in front of a shop or civic building with room before the
    sidewalk. Tier 1: after mapped things, before poles and clutter, so the budget keeps
    them (they are few: ``carts max``)."""
    min_m2 = style.num("carts", "park_m2", 4000.0)
    inset = style.num("carts", "inset", 3.0)
    back = style.num("carts", "back", 1.0)
    out: list[_Cand] = []
    for park in sorted(parks, key=lambda a: a.id):
        area = park.area_m2
        if area < min_m2:
            continue
        spots = _park_cart_spots(park, space, back, inset)
        if not spots:
            continue
        n = _cart_count(area, style)
        for k in range(n):
            start = k * len(spots) // n
            out.append(
                _Cand(
                    f"kit/carts/{park.id}/{k}",
                    CART_ROLE,
                    "carts",
                    1,
                    0.9 + min(area, 1e6) * 1e-8 - 0.01 * k,
                    spots[start:] + spots[:start],
                    park.id,
                    toward=True,
                )
            )
    classes = style.words("carts", "classes")
    min_fronts = int(style.num("carts", "min_fronts", 6))
    gap = style.num("carts", "wall_gap", 1.6)
    by_edge: dict[str, list[Building]] = {}
    for b in sorted(buildings, key=lambda q: q.id):
        f = fronts.get(b.id)
        if f is not None and rule_class(b) in classes:
            by_edge.setdefault(f.edge_id, []).append(b)
    busy = sorted(
        ((len(bs), e) for e, bs in by_edge.items() if len(bs) >= max(1, min_fronts)),
        key=lambda r: (-r[0], r[1]),
    )
    for count, edge_id in busy:
        opts: list[tuple[float, float, float, float]] = []
        for b in sorted(by_edge[edge_id], key=lambda q: (_h("cartfront", q.id), q.id)):
            f = fronts[b.id]
            if f.setback_m < gap + 2.0 * CART_HALF_X:
                continue  # the wall meets the sidewalk: no room for a cart
            street = np.asarray(f.direction, dtype=np.float64)
            for x, y, _tx, _ty in _wall_spots(b, street, 0.5, 4.0, gap, CART_HALF_X):
                opts.append((x, y, float(street[0]), float(street[1])))
            if len(opts) >= CART_MAX_OPTIONS:
                break
        if opts:
            out.append(
                _Cand(
                    f"kit/carts/{edge_id}/0",
                    CART_ROLE,
                    "carts",
                    1,
                    0.8 + min(count, 99) * 1e-3,
                    opts[:CART_MAX_OPTIONS],
                    edge_id,
                    toward=True,
                )
            )
    return out


def _front_clear(space: KitSpace, x: float, y: float, heading: float) -> bool:
    """The buyer's spot in front of a cart is on open ground: not on a carriageway, in a
    building or in water (a walk is fine: that is where the buyer comes from)."""
    h = math.radians(heading)
    px = np.array([x + math.cos(h) * CART_VENDOR_M])
    py = np.array([y + math.sin(h) * CART_VENDOR_M])
    return not (
        bool(space.carriageway.hits(px, py, 0.0).any())
        or bool(space.buildings.blocked(px, py, 0.0).any())
        or bool(space.water.wet(px, py).any())
    )


def _weighted(variants: Sequence[KitModelInfo], u: float) -> KitModelInfo:
    """The variant whose share of the summed weights holds ``u`` (0..1), in table order."""
    total = sum(v.weight for v in variants)
    acc = 0.0
    for v in variants:
        acc += v.weight
        if u * total < acc:
            return v
    return variants[-1]


def _farm(
    buildings: Sequence[Building], fronts: Mapping[str, Front], style: KitStyle
) -> list[_Cand]:
    classes = style.words("farm", "classes")
    n = int(style.num("farm", "bales", 0))
    gap = style.num("farm", "wall_gap", 2.0)
    out = []
    for b in buildings:
        if rule_class(b) not in classes or n <= 0:
            continue
        f = fronts.get(b.id)
        away = -np.asarray(f.direction, dtype=np.float64) if f is not None else None
        spots = _wall_spots(b, away, 0.0, 2.2, gap, 0.9)
        for k in range(n):
            out.append(
                _Cand(
                    f"kit/farm/{b.id}/{k}",
                    "bale",
                    "farm",
                    4,
                    0.45 - 0.01 * k,
                    spots[k:] + spots[:k],
                    b.id,
                )
            )
    return out


# --------------------------------------------------------------------------------------
# Fences
# --------------------------------------------------------------------------------------


def _fence_class(line: KitLine, style: KitStyle, land: Sequence[F64]) -> tuple[str, str] | None:
    """(kind, look role) for a mapped barrier line: ("chainlink", "") or ("panel" or
    "wall", look role); None when the kit does not build it."""
    tags = dict(line.tags)
    if line.kind == "fence":
        ftype = tags.get("fence_type", "")
        if ftype in style.words("fences", "chainlink"):
            return ("chainlink", "")
        if not ftype and land:
            mid = line.points[len(line.points) // 2]
            if bool(points_inside(list(land), np.array([mid[0]]), np.array([mid[1]]))[0]):
                return ("chainlink", "")
        return ("panel", "wood")
    if line.kind == "wall":
        material = tags.get("material", "")
        if material in ("stone", "concrete"):
            return ("wall", material)
        return ("wall", "wall")
    if line.kind == "hedge" and style.text("fences", "hedge"):
        # A mapped hedge: a solid block of the hedge look, as the stock hedges are
        # (docs/spikes/54); left out when the style names no hedge look.
        return ("hedge", "hedge")
    return None


def _resample(points: F64, step: float) -> F64:
    """The first point, then each segment's ``n`` points ``a + d * (i / n)``; a segment's
    points are made at once (``i / n`` as float64 is the same correctly rounded quotient
    as Python's)."""
    if not isinstance(points, np.ndarray) or points.dtype != np.float64 or points.ndim != 2:
        return _resample_loop(points, step)
    seg = np.diff(points, axis=0)
    lens = np.hypot(seg[:, 0], seg[:, 1])
    out = [np.asarray(points[0], dtype=np.float64)[None, :]]
    for a, d, length in zip(points[:-1], seg, lens, strict=True):
        n = max(1, math.ceil(length / step))
        f = np.arange(1, n + 1, dtype=np.float64) / n
        out.append(a + d * f[:, None])
    return np.concatenate(out).astype(np.float64, copy=False)


def _resample_loop(points: F64, step: float) -> F64:
    """``_resample`` point by point (the reference)."""
    seg = np.diff(points, axis=0)
    lens = np.hypot(seg[:, 0], seg[:, 1])
    out = [points[0]]
    for a, d, length in zip(points[:-1], seg, lens, strict=True):
        n = max(1, math.ceil(length / step))
        for i in range(1, n + 1):
            out.append(a + d * (i / n))
    return np.array(out, dtype=np.float64)


def _free_samples(space: KitSpace, pts: F64, thick: float) -> NDArray[np.bool_]:
    """Per sample point of a fence line: free of every keep-out (objects excepted)."""
    m = space.margins
    x, y = pts[:, 0], pts[:, 1]
    r = thick / 2
    lo, hi = space.extent
    bad = (x < lo + 1) | (x > hi - 1) | (y < lo + 1) | (y > hi - 1)
    bad |= space.carriageway.hits(x, y, m.road + r) | space.walk.hits(x, y, m.walk + r)
    if space.sidewalk is not None:
        bad |= space.sidewalk.hits(x, y, m.walk + r)
    bad |= space.stair.hits(x, y, m.stair + r) | space.buildings.blocked(x, y, 0.2 + r)
    bad |= space.water.wet(x, y)
    for layer in space.extra:
        bad |= layer.hits(x, y, 0.0)
    return ~bad


def _pieces(
    line: KitLine,
    models: Sequence[KitModelInfo],
    space: KitSpace,
    ground: GroundFn | None,
    step_max: float,
) -> tuple[list[tuple[str, KitModelInfo, float, float, float]], int]:
    """Chain-link pieces laid end to end along the line: (id, model, x, y, heading); the
    longest piece that fits the stretch, is free along its length and whose ends differ
    in ground height by at most ``step_max``. Returns the pieces and the count of 1 m
    steps skipped."""
    ordered = sorted(models, key=lambda m: (-m.length_m, m.name))
    out = []
    skipped = 0
    pts = np.asarray(line.points, dtype=np.float64)
    k = 0
    for a, b in itertools.pairwise(pts):
        d = b - a
        length = float(np.hypot(*d))
        if length < 1.0:
            continue
        t = d / length
        s = 0.0
        while s < length - 1.0:
            placed = False
            for m in ordered:
                if s + m.length_m > length + 0.3:
                    continue
                p0 = a + t * s
                p1 = a + t * min(s + m.length_m, length)
                samples = p0 + np.outer(
                    np.linspace(0, 1, max(2, math.ceil(m.length_m)) + 1), p1 - p0
                )
                if not _free_samples(space, samples, 0.2).all():
                    continue
                if ground is not None:
                    z = ground(np.array([p0[0], p1[0]]), np.array([p0[1], p1[1]]))
                    if abs(float(z[0] - z[1])) > step_max:
                        continue
                c = (p0 + p1) / 2
                heading = _deg(*t) - 90.0 if m.axis == "y" else _deg(*t)
                out.append(
                    (f"kit/fences/{line.id}/{k}", m, float(c[0]), float(c[1]), heading % 360.0)
                )
                k += 1
                s += m.length_m
                placed = True
                break
            if not placed:
                skipped += 1
                s += 1.0
    return out, skipped


def _runs(line: KitLine, kind: str, look: str, style: KitStyle, space: KitSpace) -> list[FenceRun]:
    """The line cut into free stretches (samples every 1 m), each at least 2 m long."""
    height, thick, pts = _run_shape(line, kind, style)
    free = _free_samples(space, pts, max(thick, 0.1))
    return _run_pieces(line, kind, look, height, thick, pts, free)


def _run_shape(line: KitLine, kind: str, style: KitStyle) -> tuple[float, float, F64]:
    """(height, thickness, 1 m samples) of a mapped barrier line built as runs."""
    tags = dict(line.tags)
    try:
        height = float(tags.get("height", "").removesuffix("m").strip())
    except ValueError:
        height = 0.0
    key = {"panel": "fence_height", "hedge": "hedge_height"}.get(kind, "wall_height")
    default = style.num("fences", key, 1.2)
    if not (0.3 <= height <= 4.0):
        height = default
    if kind == "panel":
        thick = 0.0
    elif kind == "hedge":
        thick = style.num("fences", "hedge_thick", 0.9)
    else:
        thick = style.num("fences", "wall_thick", 0.3)
    pts = _resample(np.asarray(line.points, dtype=np.float64), 1.0)
    return height, thick, pts


def _run_pieces(
    line: KitLine,
    kind: str,
    look: str,
    height: float,
    thick: float,
    pts: F64,
    free: NDArray[np.bool_],
) -> list[FenceRun]:
    """``_runs`` from the samples and their free flags."""
    out = []
    n = 0
    start = None
    for i in range(len(pts) + 1):
        ok = i < len(pts) and bool(free[i])
        if ok and start is None:
            start = i
        elif not ok and start is not None:
            run = pts[start:i]
            if len(run) >= 3:
                keep = run[::2] if len(run) % 2 == 1 else np.vstack([run[::2], run[-1:]])
                out.append(
                    FenceRun(f"kit/fences/{line.id}/r{n}", line.id, kind, look, keep, height, thick)
                )
                n += 1
            start = None
    return out


def _free_samples_many(
    space: KitSpace, parts: Sequence[F64], thick: float
) -> list[NDArray[np.bool_]]:
    """``_free_samples`` of each sample array, asked once for all of them: every
    keep-out answers each point on its own (its cell, its rings, its water cell), so
    the flags are those of one call per array."""
    if not parts:
        return []
    allp = np.concatenate(parts)
    free = _free_samples(space, allp, thick)
    ends = np.cumsum([len(q) for q in parts])
    return [free[e - len(q) : e] for q, e in zip(parts, ends.tolist(), strict=True)]


def _cut(pts: F64, free: NDArray[np.bool_], min_len: int = 3) -> list[F64]:
    """The free stretches of 1 m samples, each kept every second sample plus its end."""
    out = []
    start = None
    for i in range(len(pts) + 1):
        ok = i < len(pts) and bool(free[i])
        if ok and start is None:
            start = i
        elif not ok and start is not None:
            run = pts[start:i]
            if len(run) >= min_len:
                out.append(run[::2] if len(run) % 2 == 1 else np.vstack([run[::2], run[-1:]]))
            start = None
    return out


def _lot_fences(
    buildings: Sequence[Building],
    fronts: Mapping[str, Front],
    style: KitStyle,
    space: KitSpace,
    mapped: Sequence[FenceRun],
) -> list[FenceRun]:
    """Silent back lots: for a seeded share of the houses of the ``lots`` classes, a
    fence on the lot's back line (``rear`` metres behind the house, ``side`` metres past
    its sides) and on its side lines from the house's front wall back to the back line,
    so never across the front yard. The lot is the house's box turned to its street. A
    stretch is cut where it meets a keep-out (roads and driveways, walks, stairs, door
    walks, forecourts, buildings, water) or comes within ``clear`` metres of a fence
    already planned (a neighbour's or a mapped one), so touching lots share one."""
    from saearth.generate.kit_space import DiscLayer

    classes = style.words("lots", "classes")
    share = style.num("lots", "share", 0.0)
    if share <= 0 or not classes:
        return []
    rear = style.num("lots", "rear", 8.0)
    side = style.num("lots", "side", 2.5)
    clear = style.num("lots", "clear", 1.5)
    height = style.num("lots", "height", style.num("fences", "fence_height", 1.2))
    look = style.text("lots", "look", "wood")
    planned = DiscLayer("lots")
    for r in mapped:
        for qx, qy in _resample(np.asarray(r.points, dtype=np.float64), 1.0)[:, :2].tolist():
            planned.add(qx, qy, 0.0)
    # Every lot's three lines first, and their samples' keep-out flags asked once for
    # all (each point is answered on its own); the planned fences, which grow lot by
    # lot, are then tested lot by lot in order as before.
    lots: list[tuple[str, list[F64]]] = []
    for b in buildings:
        if rule_class(b) not in classes or _h("lots", b.id) >= share:
            continue
        f = fronts.get(b.id)
        if f is None:
            continue
        fd = np.asarray(f.direction, dtype=np.float64)
        td = np.array([-fd[1], fd[0]])
        ring = np.asarray(b.outer, dtype=np.float64)
        c = np.asarray(b.centroid, dtype=np.float64)
        a = (ring - c) @ fd
        t = (ring - c) @ td
        back, front = float(a.min()) - rear, float(a.max())
        left, right = float(t.min()) - side, float(t.max()) + side
        corners = {
            "fl": c + fd * front + td * left,
            "fr": c + fd * front + td * right,
            "bl": c + fd * back + td * left,
            "br": c + fd * back + td * right,
        }
        lines = [
            np.array([corners["bl"], corners["br"]]),
            np.array([corners["fl"], corners["bl"]]),
            np.array([corners["fr"], corners["br"]]),
        ]
        lots.append((b.id, [_resample(line, 1.0) for line in lines]))
    parts = [pts for _bid, samples in lots for pts in samples]
    frees = _free_samples_many(space, parts, 0.1)
    if parts:
        allp = np.concatenate(parts)
        walls = space.buildings.blocked(allp[:, 0], allp[:, 1], 0.5)
        ends = np.cumsum([len(q) for q in parts]).tolist()
        for k, (q, e) in enumerate(zip(parts, ends, strict=True)):
            frees[k] &= ~walls[e - len(q) : e]
    out: list[FenceRun] = []
    k = 0
    for bid, samples in lots:
        n = 0
        for pts in samples:
            free = frees[k]
            k += 1
            free &= ~planned.hits(pts[:, 0], pts[:, 1], clear)
            for run in _cut(pts, free):
                out.append(FenceRun(f"kit/lots/{bid}/{n}", bid, "panel", look, run, height, 0.0))
                n += 1
                for qx, qy in _resample(run, 1.0)[:, :2].tolist():
                    planned.add(qx, qy, 0.0)
    return out


FIELD_SHARED_M = 2.0
"""A field side within this of a fence already planned is that fence (two fields)."""
FIELD_TREE_CLEAR_M = 1.0
"""Field trees keep this far from field fences and hedges."""


def _field_runs(
    edges: FieldEdges,
    style: KitStyle,
    space: KitSpace,
    planned_runs: Sequence[FenceRun],
    mapped_lines: Sequence[F64] = (),
) -> list[FenceRun]:
    """Fences and hedges along field sides (rule ``fields``), cut into free stretches.
    A stretch within ``FIELD_SHARED_M`` of a fence already planned or of a mapped
    barrier line (fence, wall, hedge, built or not by the ``fences`` rule) is left to
    that line: mapped boundaries win over inferred ones."""
    from saearth.generate.kit_space import DiscLayer

    planned = DiscLayer("fields")
    for line in [*(r.points for r in planned_runs), *mapped_lines]:
        pts = np.asarray(line, dtype=np.float64)
        if len(pts) < 2:
            continue
        for qx, qy in _resample(pts, 1.0)[:, :2].tolist():
            planned.add(qx, qy, 0.0)
    hedge_h = style.num("fences", "hedge_height", 1.6)
    hedge_t = style.num("fences", "hedge_thick", 0.9)
    bounds = edges.bounds or {}
    out: list[FenceRun] = []
    for side in sorted(edges.sides, key=lambda q: q.id):
        if side.kind == "hedge":
            if not style.text("fences", "hedge"):
                continue
            kind, look, height, thick = "hedge", "hedge", hedge_h, hedge_t
        else:
            look, height = bounds.get(side.use, ("rails", 1.2))
            if not style.text("fences", look):
                space.count(f"fields:no look for fence {look}")
                continue
            kind, thick = "panel", 0.0
        pts = _resample(np.asarray(side.points, dtype=np.float64), 1.0)
        x, y = pts[:, 0], pts[:, 1]
        free = _free_samples(space, pts, max(thick, 0.1))
        free &= ~space.carriageway.hits(x, y, edges.clear_m + thick / 2)
        if edges.wooded is not None:
            free &= ~edges.wooded(x, y)
        free &= ~planned.hits(x, y, FIELD_SHARED_M)
        for n, run in enumerate(_cut(pts, free, min_len=5)):
            out.append(
                FenceRun(f"kit/fields/{side.id}/{n}", side.id, kind, look, run, height, thick)
            )
            for qx, qy in _resample(run, 1.0)[:, :2].tolist():
                planned.add(qx, qy, 0.0)
    return out


def _field_trees(
    edges: FieldEdges,
    space: KitSpace,
    runs: Sequence[FenceRun],
    mapped_lines: Sequence[F64] = (),
) -> list[tuple[str, str, float, float]]:
    """The field tree points that are free of the keep-outs, roads (``clear``), field
    fences, mapped barrier lines and, for hedgerow trees, of what is planted already
    (woods and mapped tree rows, ``FieldEdges.wooded``)."""
    if not edges.trees:
        return []
    from saearth.generate.kit_space import LineLayer

    pts = np.array([[t[2], t[3]] for t in edges.trees], dtype=np.float64)
    x, y = pts[:, 0], pts[:, 1]
    free = _free_samples(space, pts, 1.0) & ~space.carriageway.hits(x, y, edges.clear_m)
    lines = [
        (np.asarray(r.points, dtype=np.float64), r.thick_m / 2) for r in runs if len(r.points) >= 2
    ]
    lines += [
        (np.asarray(m, dtype=np.float64), FIELD_SHARED_M) for m in mapped_lines if len(m) >= 2
    ]
    if lines:
        free &= ~LineLayer("field fences", lines).hits(x, y, FIELD_TREE_CLEAR_M)
    if edges.wooded is not None:
        hedgerow = np.array([t[1] == "hedgerow" for t in edges.trees])
        free &= ~(hedgerow & edges.wooded(x, y))
    space.count("fields:tree points not free", int((~free).sum()))
    return [t for t, ok in zip(edges.trees, free.tolist(), strict=True) if ok]


FIELD_PIECE_STEP_M = 0.6
"""A field fence piece is left out where its two ends differ more than this in ground
height (stock pieces stand upright; one end would float or sink)."""
FIELD_PIECE_BOW_M = 0.6
"""A piece is left out where the run bends away from its chord by more than this (a
corner: the piece would stand across the field edge)."""
FIELD_PIECE_CHUNK = 5
"""Pieces are ranked in chunks of this many along a run, so a kept stretch of fence is
at least a few pieces long, not a lone panel."""


def _field_pieces(
    runs: Sequence[FenceRun],
    models: Sequence[KitModelInfo],
    space: KitSpace,
    ground: GroundFn | None,
    farm_points: F64,
) -> list[tuple[str, KitModelInfo, float, float, float, float]]:
    """Field fences as stock knock-over pieces laid end to end along the free runs
    (docs/spikes/63): (id, model, x, y, heading, distance). ``distance`` is the
    chunk's distance to the nearest carriageway (roads, tracks, driveways) or farm
    building, the rank the budget keeps them by (nearest first: where a player drives
    through them)."""
    if not models:
        return []
    length = min(m.length_m for m in models if m.length_m > 0)
    out: list[tuple[str, KitModelInfo, float, float, float, float]] = []
    for run in sorted(runs, key=lambda r: r.id):
        pts = np.asarray(run.points, dtype=np.float64)
        seg = np.diff(pts, axis=0)
        cum = np.concatenate([[0.0], np.cumsum(np.hypot(seg[:, 0], seg[:, 1]))])
        total = float(cum[-1])
        n = int(total // length)
        if n < 1:
            continue
        s0 = np.arange(n) * length + (total - n * length) / 2
        a = np.column_stack([np.interp(s0, cum, pts[:, 0]), np.interp(s0, cum, pts[:, 1])])
        b = np.column_stack(
            [np.interp(s0 + length, cum, pts[:, 0]), np.interp(s0 + length, cum, pts[:, 1])]
        )
        chord = np.hypot(*(b - a).T)
        ok = chord >= 0.97 * length
        # Straightness: the run's points between the two ends keep close to the chord.
        for k in range(n):
            inside = (cum > s0[k]) & (cum < s0[k] + length)
            if inside.any() and ok[k]:
                q = pts[inside] - a[k]
                d = b[k] - a[k]
                dev = np.abs(q[:, 0] * d[1] - q[:, 1] * d[0]) / max(float(chord[k]), 1e-9)
                ok[k] = float(dev.max()) <= FIELD_PIECE_BOW_M
        if ground is not None:
            za = ground(a[:, 0], a[:, 1])
            zb = ground(b[:, 0], b[:, 1])
            ok &= np.abs(za - zb) <= FIELD_PIECE_STEP_M
        c = (a + b) / 2
        road = space.carriageway.clearance(c[:, 0], c[:, 1])
        if len(farm_points):
            d = np.min(
                np.hypot(
                    c[:, 0, None] - farm_points[None, :, 0], c[:, 1, None] - farm_points[None, :, 1]
                ),
                axis=1,
            )
            road = np.minimum(road, d)
        for k0 in range(0, n, FIELD_PIECE_CHUNK):
            sel = range(k0, min(k0 + FIELD_PIECE_CHUNK, n))
            dist = float(min(road[k] for k in sel))
            for k in sel:
                if not ok[k]:
                    space.count("fields:fence piece on a step")
                    continue
                pid = f"{run.id}/p{k}"
                m = models[min(int(_h("model", "fieldfence", pid) * len(models)), len(models) - 1)]
                heading = _deg(*(b[k] - a[k])) - (90.0 if m.axis == "y" else 0.0)
                out.append((pid, m, float(c[k, 0]), float(c[k, 1]), heading % 360.0, dist))
    return out


# --------------------------------------------------------------------------------------
# Decide
# --------------------------------------------------------------------------------------


def _built_tiles(buildings: Sequence[Building], need: int) -> set[int]:
    count: dict[int, int] = {}
    for b in buildings:
        t = tile_index_or_none(*b.centroid)
        if t is None:
            continue
        count[t] = count.get(t, 0) + 1
    return {t for t, c in count.items() if c >= need}


def decide_kit(
    style: KitStyle,
    models: Mapping[str, tuple[KitModelInfo, ...]],
    space: KitSpace,
    *,
    features: KitFeatures | None,
    graph: RoadGraph | None,
    buildings: Sequence[Building],
    fronts: Mapping[str, Front],
    land_rings: Sequence[F64] = (),
    pole_skip_rings: Sequence[F64] = (),
    ground: GroundFn | None = None,
    deleted: frozenset[str] = frozenset(),
    rules: frozenset[str] = frozenset(
        {
            "mapped",
            "poles",
            "bins",
            "clutter",
            "farm",
            "fences",
            "lots",
            "fields",
            "power",
            "cemetery",
            "carts",
        }
    ),
    fields: FieldEdges | None = None,
    cemeteries: Sequence[PropArea] = (),
    parks: Sequence[PropArea] = (),
) -> KitPlan:
    """The kit for a map (see the module docstring). ``models``: role -> usable models
    (checked against the install); ``space``: the keep-outs, objects placed before the
    kit included; ``land_rings``: the land-use rings where a fence with no type is
    chain-link; ``ground``: terrain height (for the chain-link step test and the
    cemetery fill); ``cemeteries``: the mapped cemetery areas (rule ``cemetery``);
    ``parks``: the mapped park areas (rule ``carts``)."""
    graph = graph if graph is not None else RoadGraph((), ())
    buildings = sorted(buildings, key=lambda b: b.id)
    notes: list[str] = []
    cands: list[_Cand] = []
    if "mapped" in rules and features is not None:
        cands += _mapped(features, space, style.num("mapped", "snap", 4.0))
    power_lines: list[PowerLine] = []
    if "power" in rules and features is not None:
        power_cands, power_lines = _power(features, style)
        cands += power_cands
        cands += _substations(features, style)
    if "poles" in rules:
        no_poles = _pole_streets_skipped(graph, fronts, buildings, style, pole_skip_rings)
        cands += _poles(graph, fronts, features, style, space, frozenset(no_poles))
    if "bins" in rules:
        cands += _bins(buildings, fronts, style, models)
    if "clutter" in rules:
        cands += _clutter(buildings, fronts, style, models)
    if "farm" in rules:
        cands += _farm(buildings, fronts, style)
    if "carts" in rules:
        cands += _carts(parks, buildings, fronts, style, space)
    cands = [c for c in cands if c.id not in deleted]
    cands.sort(key=lambda c: (c.tier, -c.value, c.id))

    accepted: list[tuple[Placement, tuple[float, float, float, float]]] = []
    poles = DiscPoles(style.num("poles", "span", 30.0) / 4)
    carts = DiscPoles(style.num("carts", "spacing", 140.0) / 2)
    cart_cap = int(style.num("carts", "max", 20))
    n_carts = 0
    tall_ids: set[str] = set()
    for c in cands:
        variants = models.get(c.role, ())
        if not variants:
            space.count(f"{c.rule}:no model for {c.role}")
            continue
        if c.role == CART_ROLE and n_carts >= cart_cap:
            space.count(f"{c.rule}:cap")
            continue
        if c.role == CART_ROLE:
            # A mix by weight (the stock world's share of each cart).
            model = _weighted(variants, _h("model", c.role, c.pick or c.id))
        else:
            model = variants[
                min(int(_h("model", c.role, c.pick or c.id) * len(variants)), len(variants) - 1)
            ]
        tall = model.height > space.margins.sight_height
        # A cart's box reaches back over its vendor's spot.
        box = model.box
        if c.role == CART_ROLE:
            box = (min(box[0], -CART_BACK_PAD_M), box[1], box[2], box[3])
        placed = None
        first = None
        for x, y, tx, ty in c.options:
            if not in_core_box(x, y):
                first = first or "outside the core box"
                continue
            heading = _deg(tx, ty) if c.toward else _heading(model, tx, ty, c.id)
            pts = footprint_points(x, y, heading, box)
            why = space.check(pts, tall)
            if why is None and c.role == "pole" and not poles.free(x, y):
                why = "pole spacing"
            if why is None and c.role == CART_ROLE:
                if not carts.free(x, y):
                    why = "cart spacing"
                elif not _front_clear(space, x, y, heading):
                    why = "no room in front"
            if why is None:
                placed = (x, y, heading)
                break
            first = first or why
        if placed is None:
            space.count(f"{c.rule}:{first or 'no position'}")
            continue
        x, y, heading = placed
        x0, y0, x1, y1 = model.box
        radius = max(abs(x0), abs(x1), abs(y0), abs(y1))
        space.objects.add(x, y, min(radius, 1.0) if c.role == "pole" else radius * 0.7)
        if c.role == "pole":
            poles.add(x, y)
        if c.role == CART_ROLE:
            carts.add(x, y)
            n_carts += 1
        if tall:
            tall_ids.add(c.id)
        accepted.append(
            (
                Placement(
                    id=c.id,
                    model=model.name,
                    model_id=model.model_id,
                    x=round(x, 3),
                    y=round(y, 3),
                    base_z=model.base_z,
                    heading=round(heading % 360.0, 3),
                    rule=c.rule,
                    category=c.role,
                    tier=c.tier,
                    value=round(c.value, 6),
                    source=c.source,
                    tile=tile_index(x, y),
                    # A pylon stands on its lowest leg (the others go into the slope).
                    foot_m=radius if c.role == "pylon" else max(0.3, min(radius * 0.5, 2.0)),
                    sink_m=0.03,
                    dynamic=model.dynamic,
                ),
                model.box,
            )
        )

    runs: list[FenceRun] = []
    piece_count = 0
    if "fences" in rules and features is not None:
        chain = models.get("chainlink", ())
        step_max = style.num("fences", "step", 0.25)
        # Each line's class first (no side effects), then the free flags of every line
        # built as runs, asked once per thickness (``_free_samples_many``).
        line_cls: list[tuple[str, str] | None] = []
        for line in features.lines:
            if line.id in deleted:
                line_cls.append(None)
                continue
            cls = _fence_class(line, style, land_rings)
            if line.kind == "substation" and "power" in rules:
                cls = ("chainlink", "") if not _fenced(line, features, style) else None
            line_cls.append(cls)
        shapes: dict[int, tuple[float, float, F64]] = {}
        by_thick: dict[float, list[int]] = {}
        for i, (line, cls) in enumerate(zip(features.lines, line_cls, strict=True)):
            if cls is not None and cls[0] != "chainlink":
                shapes[i] = _run_shape(line, cls[0], style)
                by_thick.setdefault(max(shapes[i][1], 0.1), []).append(i)
        run_free: dict[int, NDArray[np.bool_]] = {}
        for t_key, idx in by_thick.items():
            frees = _free_samples_many(space, [shapes[i][2] for i in idx], t_key)
            run_free.update(zip(idx, frees, strict=True))
        for i, line in enumerate(features.lines):
            cls = line_cls[i]
            if cls is None:
                continue
            kind, look = cls
            if kind == "chainlink":
                if not chain:
                    space.count("fences:no chain-link model")
                    continue
                pieces, skipped = _pieces(line, chain, space, ground, step_max)
                if skipped:
                    space.count("fences:chain-link metre skipped", skipped)
                for pid, m, x, y, heading in pieces:
                    if pid in deleted:
                        continue
                    if not in_core_box(x, y):
                        space.count("fences:chain-link piece outside the core box")
                        continue
                    piece_count += 1
                    accepted.append(
                        (
                            Placement(
                                id=pid,
                                model=m.name,
                                model_id=m.model_id,
                                x=round(x, 3),
                                y=round(y, 3),
                                base_z=m.base_z,
                                heading=round(heading, 3),
                                rule="fences",
                                category="chainlink",
                                tier=5,
                                value=0.3,
                                source=line.id,
                                tile=tile_index(x, y),
                                foot_m=0.3,
                                sink_m=0.03,
                                dynamic=m.dynamic,
                            ),
                            m.box,
                        )
                    )
            else:
                height, thick, pts = shapes[i]
                runs += [
                    r
                    for r in _run_pieces(line, kind, look, height, thick, pts, run_free[i])
                    if r.id not in deleted
                ]
    if "lots" in rules:
        runs += [
            r
            for r in _lot_fences(buildings, fronts, style, space, runs)
            if r.id not in deleted and r.feature not in deleted
        ]
    field_runs: list[FenceRun] = []
    field_trees: list[tuple[str, str, float, float]] = []
    if "fields" in rules and fields is not None:
        # Mapped barriers win: inferred field edges keep off them (docs/spikes/57).
        mapped_lines = (
            [
                np.asarray(ln.points, dtype=np.float64)
                for ln in features.lines
                if ln.kind in ("fence", "wall", "hedge", "city_wall")
            ]
            if features is not None
            else []
        )
        field_runs = [
            r
            for r in _field_runs(fields, style, space, runs, mapped_lines)
            if r.id not in deleted and r.feature not in deleted
        ]
        field_trees = [
            t for t in _field_trees(fields, space, field_runs, mapped_lines) if t[0] not in deleted
        ]
        # Field fences are knock-over stock pieces, never static panels (owner,
        # 2026-11-28: "Smashable fences!"; docs/spikes/63). Hedges stay generated.
        panels = [r for r in field_runs if r.kind == "panel"]
        field_runs = [r for r in field_runs if r.kind != "panel"]
        farm_xy = np.array(
            [b.centroid for b in buildings if rule_class(b) == "farm"], dtype=np.float64
        ).reshape(-1, 2)
        piece_models = models.get("fieldfence", ())
        if panels and not piece_models:
            space.count("fields:no field fence model", len(panels))
        for pid, m, x, y, heading, dist in _field_pieces(
            panels, piece_models, space, ground, farm_xy
        ):
            if pid in deleted or not in_core_box(x, y):
                continue
            accepted.append(
                (
                    Placement(
                        id=pid,
                        model=m.name,
                        model_id=m.model_id,
                        x=round(x, 3),
                        y=round(y, 3),
                        base_z=m.base_z,
                        heading=round(heading, 3),
                        rule="fields",
                        category="fieldfence",
                        tier=6,
                        value=round(-dist, 3),
                        source=pid.rsplit("/", 2)[0],
                        tile=tile_index(x, y),
                        foot_m=0.3,
                        sink_m=0.05,
                        dynamic=m.dynamic,
                    ),
                    m.box,
                )
            )

    # Cemeteries last: gravestones keep off everything the kit has placed.
    distances: dict[str, float] = {}
    if "cemetery" in rules and cemeteries:
        graves = plan_cemeteries(cemeteries, style, models, space, ground=ground, deleted=deleted)
        accepted += list(graves.placements)
        distances.update(graves.distances)
        if graves.note():
            notes.append(graves.note())

    before: dict[str, int] = {}
    for p, _ in accepted:
        before[p.category] = before.get(p.category, 0) + 1

    # Budget.
    built = _built_tiles(buildings, int(style.num("budget", "built_buildings", 8)))
    built_km2 = max(len(built) * TILE_KM2, style.num("budget", "min_km2", 1.0))
    cap_total = int(style.num("budget", "per_km2", 600) * built_km2)
    cap_tile = int(style.num("budget", "per_tile", 60))
    cap_poles = int(style.num("budget", "poles", 1500))
    cap_dyn = int(style.num("budget", "dynamic", 150))
    cap_pieces = int(style.num("budget", "fence_pieces", 600))
    cap_fence_m = style.num("budget", "fence_m", 20000.0)
    cap_field_pieces = int(style.num("budget", "field_pieces", 1500))
    cap_pylons = int(style.num("budget", "pylons", 400))
    kept: list[tuple[Placement, tuple[float, float, float, float]]] = []
    n_total = n_poles = n_dyn = n_pieces = n_field = n_pylons = 0
    per_tile: dict[int, int] = {}
    thinned: dict[str, int] = {}
    for p, box in sorted(accepted, key=lambda a: (a[0].tier, -a[0].value, a[0].id)):
        why = None
        if p.category == "fieldfence":
            # Nearest roads, tracks and farm buildings first (value is minus the
            # distance); the rest of the boundary stays open.
            if n_field >= cap_field_pieces:
                thinned["field fence pieces"] = thinned.get("field fence pieces", 0) + 1
                continue
            n_field += 1
            kept.append((p, box))
            continue
        if p.category in POWER_ROLES:
            # Mapped line supports and substation pieces: a cap of their own, never the
            # per-tile caps.
            if n_pylons >= cap_pylons:
                thinned["pylons"] = thinned.get("pylons", 0) + 1
                continue
            n_pylons += 1
            kept.append((p, box))
            continue
        if p.category in GRAVE_ROLES:
            # Capped by the cemetery rule itself (``budget graves``), per area.
            kept.append((p, box))
            continue
        if p.dynamic and n_dyn >= cap_dyn:
            why = "dynamic"
        elif p.category == "pole":
            if n_poles >= cap_poles:
                why = "poles"
        elif p.category == "chainlink":
            if n_pieces >= cap_pieces:
                why = "fence pieces"
        elif n_total >= cap_total:
            why = "per km2"
        elif per_tile.get(p.tile, 0) >= cap_tile:
            why = "per tile"
        if why is not None:
            thinned[why] = thinned.get(why, 0) + 1
            continue
        n_dyn += int(p.dynamic)
        if p.category == "pole":
            n_poles += 1
        elif p.category == "chainlink":
            n_pieces += 1
        else:
            n_total += 1
            per_tile[p.tile] = per_tile.get(p.tile, 0) + 1
        kept.append((p, box))
    for why, n in sorted(thinned.items()):
        space.count(f"budget:{why}", n)
    runs.sort(key=lambda r: r.id)
    cap_lot_m = style.num("budget", "lot_m", 25000.0)
    cap_field_m = style.num("budget", "field_m", 40000.0)
    cap_field_trees = int(style.num("budget", "field_trees", 15000))
    fence_runs: list[FenceRun] = []
    total_m = lot_m = field_m = 0.0
    for r in sorted(field_runs, key=lambda q: q.id):
        if field_m + r.length_m > cap_field_m:
            space.count("budget:field fence metres")
            continue
        field_m += r.length_m
        fence_runs.append(r)
    if len(field_trees) > cap_field_trees:
        # Thinned by hash, not by position, so no corner of the map loses them all.
        ranked = sorted(field_trees, key=lambda t: (_h("field-tree", t[0]), t[0]))
        space.count("budget:field trees", len(field_trees) - cap_field_trees)
        field_trees = sorted(ranked[:cap_field_trees])
    for r in runs:
        if r.id.startswith("kit/lots/"):
            if lot_m + r.length_m > cap_lot_m:
                space.count("budget:lot fence metres")
                continue
            lot_m += r.length_m
        else:
            if total_m + r.length_m > cap_fence_m:
                space.count("budget:fence metres")
                continue
            total_m += r.length_m
        fence_runs.append(r)
    kept.sort(key=lambda a: a[0].id)
    after: dict[str, int] = {}
    for p, _ in kept:
        after[p.category] = after.get(p.category, 0) + 1
    if features is not None:
        skipped_lines: dict[str, int] = {}
        for line in features.lines:
            if line.kind in ("retaining_wall", "guard_rail") or (
                line.kind == "hedge" and not style.text("fences", "hedge")
            ):
                skipped_lines[line.kind] = skipped_lines.get(line.kind, 0) + 1
        if skipped_lines:
            notes.append(
                "mapped lines not built yet: "
                + ", ".join(f"{k} {v}" for k, v in sorted(skipped_lines.items()))
            )
        towers = sum(1 for p in features.points if p.kind == "tower")
        if towers and "power" not in rules:
            notes.append(f"{towers} mapped power towers: power lines are off")
        if power_lines:
            filled = sum(1 for p, _ in kept if p.rule == "power")
            notes.append(
                f"power: {len(power_lines)} mapped lines through the core, {towers} mapped "
                f"towers, {filled} pylons and line poles placed"
            )
    return KitPlan(
        placements=tuple(p for p, _ in kept),
        runs=tuple(sorted(fence_runs, key=lambda r: r.id)),
        footprints={p.id: box for p, box in kept},
        before=dict(sorted(before.items())),
        after=dict(sorted(after.items())),
        rejected=dict(sorted(space.rejected.items())),
        caps={
            "built_tiles": float(len(built)),
            "built_km2": len(built) * TILE_KM2,
            "total": float(cap_total),
            "per_tile": float(cap_tile),
            "poles": float(cap_poles),
            "dynamic": float(cap_dyn),
            "fence_pieces": float(cap_pieces),
            "fence_m": cap_fence_m,
            "lot_m": cap_lot_m,
            "field_m": cap_field_m,
            "field_trees": float(cap_field_trees),
            "field_pieces": float(cap_field_pieces),
            "graves": style.num("budget", "graves", 1500),
        },
        notes=tuple(notes),
        data=dict(features.counts) if features is not None else {},
        tall=frozenset(tall_ids & {p.id for p, _ in kept}),
        field_trees=tuple(field_trees),
        power_lines=tuple(power_lines),
        distances=dict(sorted(distances.items())),
    )


def _fenced(line: KitLine, features: KitFeatures, style: KitStyle) -> bool:
    """A mapped fence or wall runs within ``substation fence_clear`` metres of the
    substation's outline (it is fenced already)."""
    clear = style.num("substation", "fence_clear", 3.0)
    ring = np.asarray(line.points, dtype=np.float64)
    barriers = _barrier_points(features)
    if (
        barriers is None
        or ring.ndim != 2
        or ring.shape[0] < 2
        or ring.shape[1] != 2
        or not bool(np.isfinite(ring).all())
        or not math.isfinite(clear)
    ):
        return _fenced_loop(line, features, clear)
    pts, owner, ids = barriers
    # Only the points within ``clear`` (plus a rounding margin) of the outline's box can
    # be within ``clear`` of the outline; they are measured as below, point by point.
    m = abs(clear) + 1e-6 * (1.0 + float(np.abs(ring).max()) + abs(clear))
    x0, y0 = ring.min(axis=0) - m
    x1, y1 = ring.max(axis=0) + m
    mine = np.array([i for i, v in enumerate(ids) if v == line.id], dtype=np.int64)
    sel = (pts[:, 0] >= x0) & (pts[:, 0] <= x1) & (pts[:, 1] >= y0) & (pts[:, 1] <= y1)
    if mine.size:
        sel &= ~np.isin(owner, mine)
    a, b = ring[:-1], ring[1:]
    d = b - a
    ll = np.maximum((d**2).sum(axis=1), 1e-12)
    for i in np.flatnonzero(sel).tolist():
        q = pts[i]
        t = np.clip(((q - a) * d).sum(axis=1) / ll, 0.0, 1.0)
        dist = np.hypot(*(a + d * t[:, None] - q).T)
        if float(dist.min()) <= clear:
            return True
    return False


_BARRIERS: dict[int, tuple[KitFeatures, tuple[F64, NDArray[np.int64], list[str]] | None]] = {}
"""Per feature set (by identity): ``_barrier_points``."""


def _barrier_points(features: KitFeatures) -> tuple[F64, NDArray[np.int64], list[str]] | None:
    """Every point of the mapped fences and walls as one (n, 2) array, the index of its
    line in ``ids`` per point and the lines' ids; None when a line's points are not an
    (n, 2) array (``_fenced`` then measures line by line)."""
    got = _BARRIERS.get(id(features))
    if got is not None and got[0] is features:
        return got[1]
    parts: list[F64] = []
    owner: list[NDArray[np.int64]] = []
    ids: list[str] = []
    result: tuple[F64, NDArray[np.int64], list[str]] | None = None
    ok = True
    for other in features.lines:
        if other.kind not in ("fence", "wall"):
            continue
        p = np.asarray(other.points, dtype=np.float64)
        if p.size == 0:
            continue
        if p.ndim != 2 or p.shape[1] != 2:
            ok = False
            break
        parts.append(p)
        owner.append(np.full(p.shape[0], len(ids), dtype=np.int64))
        ids.append(other.id)
    if ok:
        result = (
            np.concatenate(parts) if parts else np.zeros((0, 2), dtype=np.float64),
            np.concatenate(owner) if owner else np.zeros(0, dtype=np.int64),
            ids,
        )
    _BARRIERS.clear()  # one feature set at a time: the build's
    _BARRIERS[id(features)] = (features, result)
    return result


def _fenced_loop(line: KitLine, features: KitFeatures, clear: float) -> bool:
    """``_fenced`` line by line, point by point (the reference)."""
    ring = np.asarray(line.points, dtype=np.float64)
    a, b = ring[:-1], ring[1:]
    for other in features.lines:
        if other.kind not in ("fence", "wall") or other.id == line.id:
            continue
        pts = np.asarray(other.points, dtype=np.float64)
        d = b - a
        ll = np.maximum((d**2).sum(axis=1), 1e-12)
        for q in pts:
            t = np.clip(((q - a) * d).sum(axis=1) / ll, 0.0, 1.0)
            dist = np.hypot(*(a + d * t[:, None] - q).T)
            if float(dist.min()) <= clear:
                return True
    return False


def _substations(features: KitFeatures, style: KitStyle) -> list[_Cand]:
    """Stock substation pieces on a grid inside each mapped substation outline."""
    spacing = style.num("substation", "spacing", 12.0)
    edge = style.num("substation", "edge", 4.0)
    most = int(style.num("substation", "max", 6))
    if spacing <= 0 or most <= 0:
        return []
    out = []
    for line in features.lines:
        if line.kind != "substation":
            continue
        ring = np.asarray(line.points, dtype=np.float64)
        if ring.shape[0] < 4:
            continue
        # The grid runs along the outline's longest side.
        seg = np.diff(ring, axis=0)
        lens = np.hypot(seg[:, 0], seg[:, 1])
        k = int(np.argmax(lens))
        tx, ty = seg[k] / max(float(lens[k]), 1e-9)
        nx, ny = -ty, tx
        c = ring[:-1].mean(axis=0)
        along = (ring - c) @ np.array([tx, ty])
        across = (ring - c) @ np.array([nx, ny])
        spots = []
        for i in range(math.floor(along.min() / spacing), math.ceil(along.max() / spacing) + 1):
            for j in range(
                math.floor(across.min() / spacing), math.ceil(across.max() / spacing) + 1
            ):
                x = float(c[0] + tx * i * spacing + nx * j * spacing)
                y = float(c[1] + ty * i * spacing + ny * j * spacing)
                spots.append((math.hypot(x - c[0], y - c[1]), i, j, x, y))
        if not spots:
            continue
        xy = np.array([(q[3], q[4]) for q in spots])
        inside = points_inside([ring], xy[:, 0], xy[:, 1])
        a, b = ring[:-1], ring[1:]
        d = b - a
        ll = np.maximum((d**2).sum(axis=1), 1e-12)
        n = 0
        for (_, i, j, x, y), ok in sorted(zip(spots, inside, strict=True)):
            if not ok or n >= most:
                continue
            q = np.array([x, y])
            t = np.clip(((q - a) * d).sum(axis=1) / ll, 0.0, 1.0)
            if float(np.hypot(*(a + d * t[:, None] - q).T).min()) < edge:
                continue
            out.append(
                _Cand(
                    f"kit/substation/{line.id}/{i}_{j}",
                    "substation",
                    "power",
                    1,
                    0.9,
                    [(x, y, float(tx), float(ty))],
                    line.id,
                )
            )
            n += 1
    return out


def _power(features: KitFeatures, style: KitStyle) -> tuple[list[_Cand], list[PowerLine]]:
    """The ``power`` rule: supports of the mapped lines (``power.line_supports``)."""
    points = [(p.id, p.kind, p.x, p.y) for p in features.points if p.kind in POWER_POINTS]
    lines = []
    for ln in features.lines:
        if ln.kind != "power_line":
            continue
        kind = dict(ln.tags).get("power", "line")
        lines.append((ln.id, "minor_line" if kind == "minor_line" else "line", ln.points))
    if not lines:
        return [], []
    sups, plines = line_supports(
        points,
        lines,
        span={
            "line": style.num("power", "span", 300.0),
            "minor_line": style.num("power", "minor_span", 45.0),
        },
        max_span={
            "line": style.num("power", "max_span", 450.0),
            "minor_line": style.num("power", "minor_max_span", 70.0),
        },
        bend=style.num("power", "bend", 15.0),
        snap=style.num("power", "snap", 30.0),
    )
    cands = [_Cand(c.id, c.role, "power", 0, 1.0, list(c.options), c.source) for c in sups]
    return cands, plines


FENCE_KEEP_M = 0.15
"""Half width kept clear on each side of a placed fence for the stages after the kit."""


def fence_keep_layer(plan: KitPlan) -> LineLayer:
    """The kit's fences as a keep-out for the stages that place after it (road signs,
    docs/spikes/36): each chain-link piece along the long side of its plan box, each
    generated fence or wall run along its centre line. The kit's own point objects are
    already in the space's object layer; its fences were not."""
    lines: list[tuple[F64, float]] = []
    for p in plan.placements:
        if p.category not in ("chainlink", "fieldfence"):
            continue
        x0, y0, x1, y1 = plan.footprints[p.id]
        if y1 - y0 >= x1 - x0:
            ends, half = [((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1)], (x1 - x0) / 2
        else:
            ends, half = [(x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)], (y1 - y0) / 2
        c, s = math.cos(math.radians(p.heading)), math.sin(math.radians(p.heading))
        pts = np.array([(p.x + u * c - v * s, p.y + u * s + v * c) for u, v in ends])
        lines.append((pts, half + FENCE_KEEP_M))
    for r in plan.runs:
        pts = np.asarray(r.points, dtype=np.float64)[:, :2]
        if len(pts) >= 2:
            lines.append((pts, r.thick_m / 2 + FENCE_KEEP_M))
    return LineLayer("fence", lines)


class DiscPoles:
    """Poles keep ``2 * radius`` apart (two streets side by side get one line)."""

    def __init__(self, radius: float) -> None:
        self.radius = radius
        self.cells: dict[tuple[int, int], list[tuple[float, float]]] = {}
        self.cell = max(radius * 2, 1.0)

    def free(self, x: float, y: float) -> bool:
        cx, cy = math.floor(x / self.cell), math.floor(y / self.cell)
        for dc in (-1, 0, 1):
            for dr in (-1, 0, 1):
                for px, py in self.cells.get((cx + dc, cy + dr), ()):
                    if math.hypot(x - px, y - py) < 2 * self.radius:
                        return False
        return True

    def add(self, x: float, y: float) -> None:
        self.cells.setdefault((math.floor(x / self.cell), math.floor(y / self.cell)), []).append(
            (x, y)
        )
