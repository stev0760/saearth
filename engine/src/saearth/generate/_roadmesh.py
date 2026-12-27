"""Road surface triangles per 250 m tile. Public entry point:
``saearth.generate.roads.build_road_meshes``.

Each vehicle edge becomes a ribbon of its width along its graded centreline (the
``EdgeProfile`` from grading), level across, lifted ``ROAD_LIFT_M`` above the bed.

Junctions use the angle-ordered fan (docs/research/beamng-earth-notes.md section 3.3:
branches sorted by the angle of their point ``BRANCH_M`` out, fill between
neighbouring branches):

- every ribbon meeting a junction is set back from the node far enough that its end
  segment covers less than 45 % of the angle to each neighbouring branch (so the
  angular sectors of neighbouring ribbons never overlap) and at least to where its kerb
  meets the neighbour's kerb (so a narrow branch never ends inside a wider road);
  capped at 45 % of the length of the street up to its next real node and
  ``MAX_SETBACK_M``, and, beyond the junction's own extent, at where the street has
  bent ``BEND_SAG_M`` off the straight line from the junction (``_straight_reach``);
  and a branch goes no further for a neighbour's sake than that neighbour can go.
  The street runs on through plain joints (below): a node that only
  splits a street (a mapped crosswalk or sidewalk crossing a few metres from the
  corner) does not shorten what the cap is measured against, and the ribbon end may
  lie beyond it, on a later edge of the street (``_street``, ``_set_back``). The cap
  only bites where the next node at which carriageways branch, end, change width or
  turn sharply is near, so two set-backs on one street still never meet;
- the fill is a fan from the node through the ribbon ends in angle order. Each ribbon
  end segment is one fan edge, with the same vertex values, so ribbons and fill share
  their edges exactly: no hole and no overlap for straight branches with uncapped
  setbacks. A capped setback (short blocks) or a sharply curving branch can overlap a
  neighbour; downward-facing triangles are then dropped and counted.
  Between two branches more than 180 degrees apart the fan walks round the outside
  corner (the kerb lines of both branches carried back to the node and their mitre
  point).
- a node joining two ribbons of equal width that turn by less than
  ``CONTINUATION_MAX_DEG`` is a plain joint: both ribbons end on one shared mitre.

Draped (``drape=True``, the default for maps), with level sections
(``section="level"``, the default): the surface keeps its profile height, level across;
outer edges above the ground get a verge sloping down to it, and only what a verge
cannot reach gets a skirt (a retaining face). With ``section="follow"`` the surface is
clipped at the terrain grid and laid on the ground (``_roaddrape``); only outer edges
that stand more than ``RETAIN_MIN_GAP_M`` above the ground get a skirt.

Skirts (``drape=False``): every outer edge of the surface gets a vertical skirt, facing
outward, from the edge down to ``SKIRT_DEPTH_M`` below the lowest terrain-mesh height
along it, so where the ground was sunk under the road
(``grade_terrain(road_clearance_m=...)``) or falls away beside it no gap shows under the
road edge.

Bridge decks: bridge edges are ribbons on their straight abutment-to-abutment profile,
joined to the approaches like any edge, and come out separately (``RoadMeshes.decks``) as
a plain slab: top, outward fascia and a downward-facing underside ``DECK_DEPTH_M`` lower.

Tiles: every triangle is clipped against the tile lines (columns first, then rows).
Cut points are interpolated between the edge's endpoints in a canonical (sorted) order,
so both sides of a tile line get bit-identical vertices. Triangles are counter-clockwise
seen from above (normals up), as ``saearth.writers.mesh.TriMesh`` expects.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from saearth.generate import _roaddrape, _roadjunction, roadlook
from saearth.generate._roadgrade import (
    BRANCH_M,
    EdgeProfile,
    GradeResult,
    GridSpec,
    outward,
    sample_triangles,
)
from saearth.generate._roadsink import min_along
from saearth.model.coords import CORE_HALF_M, TILE_M
from saearth.model.roadgraph import RoadEdge, RoadGraph

F64 = NDArray[np.float64]
Rgba = tuple[int, int, int, int]
Section = Literal["level", "follow"]
"""How a draped road's surface height is chosen (see ``_roaddrape``)."""

ROAD_LIFT_M = 0.04
"""Road surface above the graded bed (BeamNG ``ROAD_LIFT`` 4 cm)."""
MESH_MAX_STEP_M = 6.0
MESH_HEADING_TOL_DEG = 2.0
MESH_GRADE_TOL = 0.005
"""Level sections: a ribbon station is also kept where the profile's grade has changed
by more than this since the last kept one, so a vertical curve is drawn as kinks of at
most 0.5 % (with ``MESH_MAX_STEP_M`` alone a curve of 1 % per metre became 6 % kinks
every 6 m)."""
CONTINUATION_MAX_DEG = 30.0
MAX_SETBACK_M = 40.0
SETBACK_EDGE_FRACTION = 0.45
SECTOR_SHARE = 0.45
MAX_SECTOR_DEG = 60.0
SKIRT_DEPTH_M = 0.25
"""Skirts reach this far below the lowest terrain along their edge."""
UNDERSIDE_UV_M = 6.0
"""Deck underside texture repeat (world-aligned)."""
DECK_DEPTH_M = 1.0
"""Bridge decks are drawn as a slab this thick (top, fascia, underside)."""
SKIRT_SHADE = 0.8
VERGE_COLOR: Rgba = (96, 128, 72, 255)
"""Verge vertex colour (green: the collision writer reads it as grass, see
``surfaces.road_face_surfaces``)."""
UV_PER_WIDTH = True
"""v runs along the road in units of the road width (a square texture repeats once per
width); u is 0 on the left edge and 1 on the right."""

# Vertex colours by class (RGBA). Own choice: darker for bigger roads, brown when unpaved.
CLASS_COLOR: Mapping[str, Rgba] = {
    "motorway": (62, 62, 66, 255),
    "trunk": (66, 66, 70, 255),
    "primary": (72, 72, 74, 255),
    "secondary": (78, 78, 80, 255),
    "tertiary": (84, 84, 86, 255),
}
DEFAULT_COLOR: Rgba = (92, 92, 94, 255)
UNPAVED_COLOR: Rgba = (128, 108, 84, 255)
UNPAVED_SURFACES = frozenset(
    {
        "unpaved",
        "gravel",
        "fine_gravel",
        "dirt",
        "earth",
        "ground",
        "grass",
        "mud",
        "sand",
        "compacted",
    }
)
_RANK = (
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "unclassified",
    "residential",
    "living_street",
    "busway",
    "road",
    "service",
    "track",
)


@dataclass(frozen=True, eq=False)
class RoadTileMesh:
    """One tile's road surface. Positions are in local metres (the recipe frame), not
    tile-relative; ``trimesh_fields`` shifts them."""

    tile: int
    positions: F64
    triangles: NDArray[np.int64]
    colors: NDArray[np.uint8]
    uvs: F64
    looks: NDArray[np.uint8] | None = None
    """Per vertex: index into ``RoadMeshes.look_names``, ``NO_LOOK`` for none. A
    triangle's look is its first vertex's (all vertices of a piece share one)."""

    def face_looks(self) -> NDArray[np.uint8]:
        """Per triangle look index (``NO_LOOK`` when the mesh carries none)."""
        if self.looks is None:
            return np.full(self.triangles.shape[0], NO_LOOK, dtype=np.uint8)
        out: NDArray[np.uint8] = self.looks[self.triangles[:, 0]]
        return out

    def trimesh_fields(
        self, origin: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ) -> dict[str, Any]:
        """Keyword arguments for ``saearth.writers.mesh.TriMesh`` (positions minus
        ``origin``)."""
        pos = self.positions - np.asarray(origin, dtype=np.float64)
        return {
            "positions": _rows(pos, float),
            "triangles": _rows(self.triangles, int),
            "colors": _rows(self.colors, int),
            "uvs": _rows(self.uvs, float),
        }


def _rows(values: Any, kind: type) -> list[tuple[Any, ...]]:
    """The rows of ``values`` as tuples of ``kind``: ``tolist`` gives exactly those
    numbers for a float array (float) or an integer array (int), at C speed."""
    arr = np.asarray(values)
    kinds = "f" if kind is float else "iu"
    if arr.ndim == 2 and arr.dtype.kind in kinds and arr.dtype.itemsize <= 8:
        return list(map(tuple, arr.tolist()))
    return [tuple(map(kind, row)) for row in arr]


@dataclass(frozen=True, eq=False)
class RoadMeshes:
    tiles: Mapping[int, RoadTileMesh]
    """Tile index -> mesh: row-major from the south-west corner of ``extent``, which is
    ``saearth.model.coords.tile_index`` numbering for the default core extent."""
    excluded: tuple[tuple[str, str], ...]
    """(edge id, reason) for vehicle edges not meshed (tunnels; bridges without decks)."""
    junctions: int
    joints: int
    setbacks_capped: int
    """Junction branches whose setback hit a cap (their ribbons may overlap)."""
    triangles_dropped: int
    """Degenerate or downward-facing triangles left out."""
    decks: Mapping[int, RoadTileMesh] = field(default_factory=dict)
    """Bridge decks per tile, kept apart so the caller can tell them from the ground
    road: a plain slab (top on the straight abutment-to-abutment profile, fascia and
    underside ``DECK_DEPTH_M`` lower). No railings, no supports."""
    skirt_triangles: int = 0
    """Vertical triangles hanging from the outer road edges down into the terrain."""
    method: str = "angle-ordered fan"
    draped: bool = False
    """The surface lies on the terrain mesh (see ``_roaddrape``)."""
    centre_z: Mapping[str, F64] = field(default_factory=dict)
    """Draped only: edge ID -> road height without lift at every profile sample (the
    profile itself for bridge decks). Path nodes take their heights from here."""
    held_vertices: int = 0
    """Draped only: surface vertices held above lower ground (retaining faces; with level
    sections, more than ``VERGE_MIN_GAP_M`` above it)."""
    surface_triangles: int = 0
    """Top-surface triangles of the ground road (decks and skirts excluded)."""
    look_names: tuple[str, ...] = ()
    """Road look names (``generate.roadlook``) that ``RoadTileMesh.looks`` indexes."""
    section: str = ""
    """Draped only: ``"level"`` or ``"follow"`` (see ``_roaddrape``)."""
    verge_triangles: int = 0
    """Level sections: triangles of the verges sloping from raised edges to the ground."""
    verge_held: int = 0
    """Level sections: edge vertices whose verge could not reach the ground (into another
    road or wider than ``VERGE_MAX_M``); a retaining face hangs below their foot."""
    deck_outline: F64 = field(default_factory=lambda: np.zeros((0, 2, 3)))
    """Level sections: the outer edges of the bridge decks, before tiling, as (n, 2, 3)
    segments (start, end; the deck on the left of each), drawn heights. Edges a deck
    shares with an approach or a junction fill are not outer. Bridge structures
    (``saearth.generate.bridges``) stand their parapets on these."""
    deck_outline_looks: NDArray[np.uint8] = field(
        default_factory=lambda: np.zeros(0, dtype=np.uint8)
    )
    """Per ``deck_outline`` segment: index into ``look_names`` of its piece."""
    road_outline: F64 = field(default_factory=lambda: np.zeros((0, 2, 3)))
    """Level sections: the outer edges of the ground road surface (decks excluded), as
    ``deck_outline``: where verges and retaining faces start."""
    road_outline_looks: NDArray[np.uint8] = field(
        default_factory=lambda: np.zeros(0, dtype=np.uint8)
    )


@dataclass
class _Piece:
    positions: F64
    uvs: F64
    color: Rgba
    triangles: NDArray[np.int64]
    deck: bool = False
    owner: str = ""
    """Edge ID of a ribbon, ``node:<id>`` of a junction fill (``_roadjunction``)."""


@dataclass
class _EndGeom:
    setback: float
    left: tuple[float, float, float]
    """Left of the outward direction (looking from the node into the edge)."""
    right: tuple[float, float, float]


@dataclass
class _Stats:
    junctions: int = 0
    joints: int = 0
    capped: int = 0
    dropped: int = 0
    excluded: list[tuple[str, str]] = field(default_factory=list)
    looks: list[str] = field(default_factory=list)
    blend: _roadjunction.JunctionBlend = field(default_factory=_roadjunction.JunctionBlend)

    def look_id(self, name: str) -> int:
        """Index of a road look; inside the tile builders a vertex colour's alpha
        carries it (``_finish`` moves it to ``RoadTileMesh.looks``)."""
        if name not in self.looks:
            if len(self.looks) >= NO_LOOK:
                raise ValueError(f"more than {NO_LOOK} road looks")
            self.looks.append(name)
        return self.looks.index(name)


NO_LOOK = 255
"""``RoadTileMesh.looks`` value of a vertex without a look (pieces made elsewhere,
such as the airfield's)."""


def _with_look(color: Rgba, look: int) -> Rgba:
    return (color[0], color[1], color[2], look)


def edge_color(edge: RoadEdge) -> Rgba:
    if edge.surface in UNPAVED_SURFACES or edge.highway == "track":
        return UNPAVED_COLOR
    base = edge.highway.removesuffix("_link")
    return CLASS_COLOR.get(base, DEFAULT_COLOR)


def _rank(edge: RoadEdge) -> int:
    base = edge.highway.removesuffix("_link")
    return _RANK.index(base) if base in _RANK else len(_RANK)


def _perp(v: F64) -> F64:
    return np.array([-v[1], v[0]])


def _point_at(prof: EdgeProfile, s: float) -> tuple[F64, F64]:
    """Point and unit tangent (edge direction) at arc length ``s``."""
    s = min(max(s, 0.0), prof.length)
    x = float(np.interp(s, prof.s, prof.xy[:, 0]))
    y = float(np.interp(s, prof.s, prof.xy[:, 1]))
    i = int(np.clip(np.searchsorted(prof.s, s, side="right") - 1, 0, prof.s.size - 2))
    d = prof.xy[i + 1] - prof.xy[i]
    n = float(np.hypot(*d))
    return np.array([x, y]), d / n if n > 0 else np.array([1.0, 0.0])


def surface_pieces(
    graph: RoadGraph,
    grade: GradeResult,
    *,
    lift: float,
    decks: bool,
    grade_tol: float | None = None,
    junction_surface: bool = True,
) -> tuple[list[_Piece], _Stats]:
    """Ribbons and junction fills: the road surface top, before tiling. ``grade_tol``
    adds ribbon stations where the profile's grade turns (see ``MESH_GRADE_TOL``).
    ``junction_surface``: pieces near a junction take the through road's surface
    (``_roadjunction``)."""
    stats = _Stats()
    edges: dict[str, RoadEdge] = {}
    for e in graph.edges:
        if not e.for_vehicles:
            continue
        prof = grade.profiles.get(e.id)
        if prof is None:
            stats.excluded.append((e.id, "no profile (not in the graded graph)"))
        elif prof.kind == "bridge" and not decks:
            stats.excluded.append((e.id, "bridge: decks not requested"))
        elif prof.kind == "tunnel":
            stats.excluded.append((e.id, "tunnel: unsupported"))
        else:
            edges[e.id] = e
    profiles = {eid: grade.profiles[eid] for eid in edges}

    ends: dict[tuple[str, bool], _EndGeom] = {}
    pieces: list[_Piece] = []
    fills: set[str] = set()
    at_node: dict[str, list[tuple[str, bool]]] = {}
    for eid in sorted(edges):
        at_node.setdefault(edges[eid].start, []).append((eid, True))
        at_node.setdefault(edges[eid].end, []).append((eid, False))
    joints = frozenset(
        node_id
        for node_id, incident in at_node.items()
        if len(incident) == 2 and _is_joint(incident, edges, profiles)
    )

    def height_of(node_id: str) -> float:
        nz = grade.node_heights.get(node_id)
        if nz is None:
            eid, at_start = at_node[node_id][0]
            nz = float(profiles[eid].z[0 if at_start else -1])
        return float(nz)

    # Dead ends and joints first: a junction's set-back may reach past a joint and then
    # replaces the ribbon ends the joint gave.
    for node_id in sorted(at_node):
        node = graph.node(node_id)
        incident = at_node[node_id]
        if len(incident) == 1:
            eid, at_start = incident[0]
            ends[(eid, at_start)] = _flat_end(profiles[eid], edges[eid], at_start, lift)
        elif node_id in joints:
            stats.joints += 1
            centre = np.array([node.x, node.y])
            _joint(incident, edges, profiles, centre, height_of(node_id) + lift, ends)
    for node_id in sorted(at_node):
        incident = at_node[node_id]
        if len(incident) == 1 or node_id in joints:
            continue
        node = graph.node(node_id)
        centre = np.array([node.x, node.y])
        stats.junctions += 1
        fills.add(node_id)
        streets = {end: _street(end, edges, at_node, joints) for end in incident}
        piece = _junction(
            incident,
            edges,
            profiles,
            centre,
            height_of(node_id) + lift,
            lift,
            ends,
            stats,
            streets,
        )
        if piece is not None:
            piece.owner = f"node:{node_id}"
            pieces.append(piece)

    blend = (
        _roadjunction.build_blend(
            graph,
            edges,
            profiles,
            at_node,
            {k: v.setback for k, v in ends.items()},
            frozenset(fills),
            _RANK,
        )
        if junction_surface
        else _roadjunction.JunctionBlend()
    )
    ribbons: list[_Piece] = []
    for eid in sorted(edges):
        piece = _ribbon(
            edges[eid],
            profiles[eid],
            ends[(eid, True)],
            ends[(eid, False)],
            lift,
            stats,
            grade_tol,
            dense=blend,
        )
        if piece is not None:
            piece.deck = profiles[eid].kind == "bridge"
            piece.owner = eid
            ribbons.append(piece)
    out = ribbons + pieces
    for piece in out:
        if piece.deck:
            continue
        pos = piece.positions
        pos[:, 2] = blend.apply(piece.owner, pos[:, :2], pos[:, 2] - lift) + lift
    stats.blend = blend
    return out, stats


@dataclass(eq=False)
class SurfacePieces:
    """``surface_pieces`` made once for the two calls of a build that ask for the same
    ones (``roads.settle_ground_under_roads``, then ``build``): they read the graph, the
    edge profiles and the node heights, never the ground, so the settled ground gives the
    same pieces. ``fits`` holds when a call's inputs are the very objects and values these
    were made from; ``build`` takes them once (it adds to ``stats``)."""

    graph: RoadGraph
    profiles: Mapping[str, EdgeProfile]
    node_heights: Mapping[str, float]
    lift: float
    decks: bool
    grade_tol: float | None
    junction_surface: bool
    pieces: list[_Piece]
    stats: _Stats
    taken: bool = False

    def fits(
        self,
        graph: RoadGraph,
        grade: GradeResult,
        *,
        lift: float,
        decks: bool,
        grade_tol: float | None,
        junction_surface: bool,
    ) -> bool:
        return (
            not self.taken
            and graph is self.graph
            and grade.profiles is self.profiles
            and grade.node_heights is self.node_heights
            and lift == self.lift
            and decks == self.decks
            and grade_tol == self.grade_tol
            and junction_surface == self.junction_surface
        )


def shared_surface_pieces(
    graph: RoadGraph,
    grade: GradeResult,
    *,
    lift: float,
    decks: bool,
    grade_tol: float | None,
    junction_surface: bool,
) -> SurfacePieces:
    """``surface_pieces`` kept with the inputs it was made from (``SurfacePieces``)."""
    pieces, stats = surface_pieces(
        graph,
        grade,
        lift=lift,
        decks=decks,
        grade_tol=grade_tol,
        junction_surface=junction_surface,
    )
    return SurfacePieces(
        graph,
        grade.profiles,
        grade.node_heights,
        lift,
        decks,
        grade_tol,
        junction_surface,
        pieces,
        stats,
    )


def surface_triangles(pieces: list[_Piece]) -> F64:
    """All top-surface triangles (ground road and decks) as an (n, 3, 3) array."""
    blocks = [p.positions[p.triangles] for p in pieces]
    return np.concatenate(blocks) if blocks else np.zeros((0, 3, 3))


def build(
    graph: RoadGraph,
    grade: GradeResult,
    *,
    lift: float = ROAD_LIFT_M,
    tile_m: float = TILE_M,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    skirts: bool = True,
    decks: bool = True,
    drape: bool = False,
    hold: float = _roaddrape.DRAPE_HOLD_M,
    ramp_m: float = _roaddrape.ABUTMENT_RAMP_M,
    section: Section = "level",
    junction_surface: bool = True,
    shared: SurfacePieces | None = None,
) -> RoadMeshes:
    level = drape and section == "level"
    piece_args: dict[str, Any] = dict(
        lift=lift,
        decks=decks,
        grade_tol=MESH_GRADE_TOL if level else None,
        junction_surface=junction_surface and level,
    )
    if shared is not None and shared.fits(graph, grade, **piece_args):
        # The settle's pieces, made from the same inputs (``SurfacePieces``).
        shared.taken = True
        pieces, stats = shared.pieces, shared.stats
    else:
        pieces, stats = surface_pieces(graph, grade, **piece_args)
    road = [p for p in pieces if not p.deck]
    deck = [p for p in pieces if p.deck]
    if drape:
        return _build_draped(
            graph, grade, road, deck, stats, lift, tile_m, extent, hold, ramp_m, section
        )
    road_builders = _tile(road, tile_m, extent, stats)
    deck_builders = _tile(deck, tile_m, extent, stats)
    for builder in deck_builders.values():
        builder.underside(DECK_DEPTH_M, stats.look_id(roadlook.SKIRT_LOOK))
    skirt_count = 0
    if skirts or deck:
        a, b, color, is_deck = _boundary_edges(pieces)
        if skirts and grade.spacing > 0:
            h = np.asarray(grade.heights, dtype=np.float64)
            spec = GridSpec(grade.spacing, grade.origin[0], grade.origin[1], h.shape[0], h.shape[1])

            def ground(p: F64, q: F64) -> F64:
                out: F64 = min_along(h, spec, p, q) - SKIRT_DEPTH_M
                return out

            sel = ~is_deck
            skirt_count = _hang(
                road_builders,
                a[sel],
                b[sel],
                color[sel],
                ground,
                tile_m,
                extent,
                stats.look_id(roadlook.SKIRT_LOOK),
            )
        if deck:

            def slab(p: F64, q: F64) -> F64:
                out: F64 = np.full(p.shape[0], -np.inf)
                return out

            _hang(
                deck_builders,
                a[is_deck],
                b[is_deck],
                color[is_deck],
                slab,
                tile_m,
                extent,
                stats.look_id(roadlook.SKIRT_LOOK),
            )
    return RoadMeshes(
        tiles=_finish(road_builders),
        excluded=tuple(sorted(stats.excluded)),
        junctions=stats.junctions,
        joints=stats.joints,
        setbacks_capped=stats.capped,
        triangles_dropped=stats.dropped,
        decks=_finish(deck_builders),
        skirt_triangles=skirt_count,
        surface_triangles=sum(int(p.triangles.shape[0]) for p in road),
        look_names=tuple(stats.looks),
    )


def _build_draped(
    graph: RoadGraph,
    grade: GradeResult,
    road: list[_Piece],
    deck: list[_Piece],
    stats: _Stats,
    lift: float,
    tile_m: float,
    extent: tuple[float, float],
    hold: float,
    ramp_m: float,
    section: Section = "follow",
) -> RoadMeshes:
    if grade.spacing <= 0:
        raise ValueError("drape needs the GradeResult of grade_terrain (spacing and origin)")
    if section not in ("level", "follow"):
        raise ValueError(f"unknown section rule {section!r}")
    h = np.asarray(grade.heights, dtype=np.float64)
    spec = GridSpec(grade.spacing, grade.origin[0], grade.origin[1], h.shape[0], h.shape[1])
    abut = _roaddrape.abutment_points(graph, grade.profiles)
    if section == "level":
        return _build_level(graph, grade, road, deck, stats, lift, tile_m, extent, h, spec, abut)
    draped: list[_Piece] = []
    held = 0
    for piece in road:
        d = _roaddrape.drape_piece(
            spec,
            h,
            piece.positions,
            piece.uvs,
            piece.triangles,
            abut,
            lift=lift,
            hold=hold,
            ramp_m=ramp_m,
        )
        if d is None:
            continue
        held += int(np.count_nonzero(d.gap > 1e-6))
        draped.append(_Piece(d.positions, d.uvs, piece.color, d.triangles))
    road_builders = _tile(draped, tile_m, extent, stats)
    deck_builders = _tile(deck, tile_m, extent, stats)
    for builder in deck_builders.values():
        builder.underside(DECK_DEPTH_M, stats.look_id(roadlook.SKIRT_LOOK))
    skirt_count = 0
    a, b, color, is_deck = _boundary_edges(draped + deck)
    if a.shape[0]:
        sel = ~is_deck
        ra, rb, rc = a[sel], b[sel], color[sel]
        gap_a = ra[:, 2] - lift - sample_triangles(h, spec, ra[:, 0], ra[:, 1])
        gap_b = rb[:, 2] - lift - sample_triangles(h, spec, rb[:, 0], rb[:, 1])
        retain = np.maximum(gap_a, gap_b) > _roaddrape.RETAIN_MIN_GAP_M
        if retain.any():

            def ground(p: F64, q: F64) -> F64:
                out: F64 = min_along(h, spec, p, q) - SKIRT_DEPTH_M
                return out

            skirt_count = _hang(
                road_builders,
                ra[retain],
                rb[retain],
                rc[retain],
                ground,
                tile_m,
                extent,
                stats.look_id(roadlook.SKIRT_LOOK),
            )
        if deck:

            def slab(p: F64, q: F64) -> F64:
                out: F64 = np.full(p.shape[0], -np.inf)
                return out

            _hang(
                deck_builders,
                a[is_deck],
                b[is_deck],
                color[is_deck],
                slab,
                tile_m,
                extent,
                stats.look_id(roadlook.SKIRT_LOOK),
            )
    ids = sorted(
        e.id
        for e in graph.edges
        if e.for_vehicles and e.id in grade.profiles and grade.profiles[e.id].kind != "tunnel"
    )
    centre = _roaddrape.centre_heights(grade, ids, abut, hold=hold, ramp_m=ramp_m)
    return RoadMeshes(
        tiles=_finish(road_builders),
        excluded=tuple(sorted(stats.excluded)),
        junctions=stats.junctions,
        joints=stats.joints,
        setbacks_capped=stats.capped,
        triangles_dropped=stats.dropped,
        decks=_finish(deck_builders),
        skirt_triangles=skirt_count,
        draped=True,
        centre_z=centre,
        held_vertices=held,
        surface_triangles=sum(int(p.triangles.shape[0]) for p in draped),
        look_names=tuple(stats.looks),
        section="follow",
    )


VERGE_UV_M = 8.0
"""Verge texture repeat in metres (world-aligned, so verges match across pieces)."""


def _hang_decks(
    deck_builders: dict[int, _TileBuilder],
    a: F64,
    b: F64,
    color: NDArray[np.uint8],
    tile_m: float,
    extent: tuple[float, float],
    look: int,
) -> None:
    def slab(p: F64, q: F64) -> F64:
        out: F64 = np.full(p.shape[0], -np.inf)
        return out

    _hang(deck_builders, a, b, color, slab, tile_m, extent, look)


def _follow_in_flush_areas(
    road: list[_Piece], grade: GradeResult, h: F64, spec: GridSpec, abut: F64, lift: float
) -> list[_Piece]:
    """Pieces of the roads that lie flush in a graded car park (``GradeResult.flush``),
    clipped at the terrain and eased from their level profile to the followed surface
    with ``FlushRoads.weight``, so an aisle is part of the car park's ground."""
    flush = grade.flush
    if flush is None:
        return road
    out: list[_Piece] = []
    for piece in road:
        pos = piece.positions
        if pos.shape[0] == 0 or flush.weight(piece.owner, pos[:, 0], pos[:, 1]) is None:
            out.append(piece)
            continue
        d = _roaddrape.drape_piece(
            spec, h, pos, piece.uvs, piece.triangles, abut, lift=lift, hold=_roaddrape.DRAPE_HOLD_M
        )
        if d is None or d.profile is None:
            out.append(piece)
            continue
        w = flush.weight(piece.owner, d.positions[:, 0], d.positions[:, 1])
        if w is None:
            out.append(piece)
            continue
        level = d.profile + lift
        z = level + w * (d.positions[:, 2] - level)
        out.append(
            _Piece(
                np.column_stack([d.positions[:, :2], z]),
                d.uvs,
                piece.color,
                d.triangles,
                owner=piece.owner,
            )
        )
    return out


def _follow_at_crossings(
    road: list[_Piece], crossings: F64, h: F64, spec: GridSpec, abut: F64, lift: float
) -> list[_Piece]:
    """Pieces near a level crossing, clipped at the terrain and eased from their level
    profile to the followed surface (``section="follow"``) with ``crossing_weight``."""
    out: list[_Piece] = []
    for piece in road:
        pos = piece.positions
        lo, hi = pos[:, :2].min(axis=0), pos[:, :2].max(axis=0)
        reach = crossings[:, 2] + _roaddrape.CROSSING_RAMP_M
        near = (
            (crossings[:, 0] + reach >= lo[0])
            & (crossings[:, 0] - reach <= hi[0])
            & (crossings[:, 1] + reach >= lo[1])
            & (crossings[:, 1] - reach <= hi[1])
        )
        if not near.any():
            out.append(piece)
            continue
        d = _roaddrape.drape_piece(
            spec, h, pos, piece.uvs, piece.triangles, abut, lift=lift, hold=_roaddrape.DRAPE_HOLD_M
        )
        if d is None or d.profile is None:
            out.append(piece)
            continue
        w = _roaddrape.crossing_weight(d.positions[:, 0], d.positions[:, 1], crossings[near])
        level = d.profile + lift
        z = level + w * (d.positions[:, 2] - level)
        out.append(
            _Piece(np.column_stack([d.positions[:, :2], z]), d.uvs, piece.color, d.triangles)
        )
    return out


def _build_level(
    graph: RoadGraph,
    grade: GradeResult,
    road: list[_Piece],
    deck: list[_Piece],
    stats: _Stats,
    lift: float,
    tile_m: float,
    extent: tuple[float, float],
    h: F64,
    spec: GridSpec,
    abut: F64,
) -> RoadMeshes:
    """Level sections: every road piece keeps its own heights (the profile plus
    ``lift``, level across); verges slope from raised outer edges to the ground."""
    from saearth.generate.roadride import surface_sampler

    road = _follow_in_flush_areas(road, grade, h, spec, abut, lift)
    if grade.crossings:
        road = _follow_at_crossings(road, np.array(grade.crossings), h, spec, abut, lift)
    held = 0
    for piece in road:
        ground = sample_triangles(h, spec, piece.positions[:, 0], piece.positions[:, 1])
        gap = piece.positions[:, 2] - lift - ground
        held += int(np.count_nonzero(gap > _roaddrape.VERGE_MIN_GAP_M))
    a, b, color, is_deck = _boundary_edges(road + deck)
    sel = ~is_deck
    ra, rb, rc = a[sel], b[sel], color[sel]
    verge_pieces: list[_Piece] = []
    skirt_count = 0
    verge_held = 0
    if ra.shape[0]:
        # One outward normal per boundary vertex: the mean of its outer edges' normals.
        ends = np.concatenate([ra, rb])
        keys = np.round(ends * 1e5).astype(np.int64)
        uniq, inverse = np.unique(keys, axis=0, return_inverse=True)
        inverse = inverse.ravel()
        ia, ib = inverse[: ra.shape[0]], inverse[ra.shape[0] :]
        verts = np.zeros((uniq.shape[0], 3))
        verts[ia] = ra
        verts[ib] = rb
        d = rb[:, :2] - ra[:, :2]
        length = np.hypot(d[:, 0], d[:, 1])
        length[length == 0] = 1.0
        n_edge = np.column_stack([d[:, 1], -d[:, 0]]) / length[:, None]
        acc = np.zeros((uniq.shape[0], 2))
        np.add.at(acc, ia, n_edge)
        np.add.at(acc, ib, n_edge)
        norm = np.hypot(acc[:, 0], acc[:, 1])
        normals = np.where(norm[:, None] > 1e-9, acc / np.maximum(norm, 1e-9)[:, None], 0.0)
        sampler = surface_sampler([p.positions[p.triangles] for p in road + deck])

        def other(x: F64, y: F64) -> F64:
            return sampler.top(x, y) - lift

        feet, landed = _roaddrape.verge_feet(h, spec, verts, normals, other, lift=lift)
        verge_held = int(np.count_nonzero(~landed))
        fa, fb = feet[ia], feet[ib]
        moved = (np.abs(fa - ra).max(axis=1) > 1e-9) | (np.abs(fb - rb).max(axis=1) > 1e-9)
        if moved.any():
            qa, qb, pa, pb = ra[moved], rb[moved], fa[moved], fb[moved]
            m = qa.shape[0]
            pos = np.stack([qa, pa, pb, qa, pb, qb], axis=1).reshape(-1, 3)
            tris = np.arange(2 * m * 3, dtype=np.int64).reshape(-1, 3)
            uvs = pos[:, :2] / VERGE_UV_M
            look = stats.look_id(roadlook.VERGE_LOOK)
            piece = _Piece(pos, uvs, _with_look(VERGE_COLOR, look), tris)
            before = stats.dropped
            kept = _keep_up(piece, stats)
            stats.dropped = before
            if kept is not None:
                verge_pieces.append(kept)
        gap_fa = fa[:, 2] - lift - sample_triangles(h, spec, fa[:, 0], fa[:, 1])
        gap_fb = fb[:, 2] - lift - sample_triangles(h, spec, fb[:, 0], fb[:, 1])
        retain = ~(landed[ia] & landed[ib]) & (
            np.maximum(gap_fa, gap_fb) > _roaddrape.RETAIN_MIN_GAP_M
        )
        road_builders = _tile(road + verge_pieces, tile_m, extent, stats)
        if retain.any():

            def bottom(p: F64, q: F64) -> F64:
                out: F64 = min_along(h, spec, p, q) - SKIRT_DEPTH_M
                return out

            skirt_count = _hang(
                road_builders,
                fa[retain],
                fb[retain],
                rc[retain],
                bottom,
                tile_m,
                extent,
                stats.look_id(roadlook.SKIRT_LOOK),
            )
    else:
        road_builders = _tile(road, tile_m, extent, stats)
    deck_builders = _tile(deck, tile_m, extent, stats)
    for builder in deck_builders.values():
        builder.underside(DECK_DEPTH_M, stats.look_id(roadlook.SKIRT_LOOK))
    if deck and is_deck.any():
        _hang_decks(
            deck_builders,
            a[is_deck],
            b[is_deck],
            color[is_deck],
            tile_m,
            extent,
            stats.look_id(roadlook.SKIRT_LOOK),
        )
    ids = sorted(
        e.id
        for e in graph.edges
        if e.for_vehicles and e.id in grade.profiles and grade.profiles[e.id].kind != "tunnel"
    )
    centre = _roaddrape.centre_heights(grade, ids, abut, level=True)
    for eid in sorted(centre):
        # Path nodes on the drawn surface: the junction surface near junctions too.
        if grade.profiles[eid].kind == "graded":
            centre[eid] = stats.blend.apply(eid, grade.profiles[eid].xy, centre[eid])
    return RoadMeshes(
        tiles=_finish(road_builders),
        excluded=tuple(sorted(stats.excluded)),
        junctions=stats.junctions,
        joints=stats.joints,
        setbacks_capped=stats.capped,
        triangles_dropped=stats.dropped,
        decks=_finish(deck_builders),
        skirt_triangles=skirt_count,
        draped=True,
        centre_z=centre,
        held_vertices=held,
        surface_triangles=sum(int(p.triangles.shape[0]) for p in road),
        look_names=tuple(stats.looks),
        section="level",
        verge_triangles=sum(int(p.triangles.shape[0]) for p in verge_pieces),
        verge_held=verge_held,
        deck_outline=np.stack([a[is_deck], b[is_deck]], axis=1),
        deck_outline_looks=color[is_deck, 3].astype(np.uint8),
        road_outline=np.stack([ra, rb], axis=1),
        road_outline_looks=rc[:, 3].astype(np.uint8),
    )


def _finish(builders: dict[int, _TileBuilder]) -> dict[int, RoadTileMesh]:
    out: dict[int, RoadTileMesh] = {}
    for key in sorted(builders):
        mesh = builders[key].finish(key)
        if mesh is not None:
            out[key] = mesh
    return out


def _boundary_edges(
    pieces: list[_Piece],
) -> tuple[F64, F64, NDArray[np.uint8], NDArray[np.bool_]]:
    """Directed outer edges of the whole surface (interior on the left): start, end,
    colour and whether the edge belongs to a deck. An edge shared by two triangles, in
    one piece or in two (a ribbon end and its junction fill), is not outer."""
    starts, ends, colors, decks = [], [], [], []
    for piece in pieces:
        tri = piece.positions[piece.triangles]
        n = tri.shape[0]
        for i, j in ((0, 1), (1, 2), (2, 0)):
            starts.append(tri[:, i])
            ends.append(tri[:, j])
            colors.append(np.tile(np.array(piece.color, dtype=np.uint8), (n, 1)))
            decks.append(np.full(n, piece.deck))
    if not starts:
        empty = np.zeros((0, 3))
        return empty, empty, np.zeros((0, 4), np.uint8), np.zeros(0, bool)
    a = np.concatenate(starts)
    b = np.concatenate(ends)
    ka = np.round(a * 1e5).astype(np.int64)
    kb = np.round(b * 1e5).astype(np.int64)
    diff = ka - kb
    first = np.where(diff[:, 0] != 0, diff[:, 0], np.where(diff[:, 1] != 0, diff[:, 1], diff[:, 2]))
    swap = first > 0
    key = np.where(swap[:, None], np.hstack([kb, ka]), np.hstack([ka, kb]))
    _, inverse, counts = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    outer = counts[inverse.ravel()] == 1
    idx = np.flatnonzero(outer)
    inner = _split_shared(a[idx], b[idx])
    outer[idx[inner]] = False
    return a[outer], b[outer], np.concatenate(colors)[outer], np.concatenate(decks)[outer]


SPLIT_TOL_M = 2e-3
"""Two pieces meet along an edge that one of them has split (a piece clipped at a grid
line meeting an unclipped one): the edge is shared, not outer, when every part of it
lies within this of a part of the other running the other way."""


def _split_shared(a: F64, b: F64) -> NDArray[np.bool_]:
    """Edges (start ``a``, end ``b``) that lie along another edge running the opposite
    way, in the same plane: halves of an edge shared by two pieces that cut it at
    different points (so their vertices do not match one to one)."""
    n = a.shape[0]
    out = np.zeros(n, dtype=bool)
    if n == 0:
        return out
    d = b - a
    length = np.linalg.norm(d, axis=1)
    ok = length > 1e-6
    bin_m = 8.0
    lo = np.minimum(a[:, :2], b[:, :2])
    hi = np.maximum(a[:, :2], b[:, :2])
    unit = np.zeros_like(d)
    unit[ok] = d[ok] / length[ok, None]
    covered: dict[int, float] = {}
    for i, cands in _split_candidates(a, b, ok, lo, hi, unit, bin_m):
        for j in cands:
            if float(np.dot(unit[i], unit[j])) > -0.9999:
                continue
            # i lies along j: both its ends on j's line, inside j's span (with tolerance)
            ok_ends = True
            for p in (a[i], b[i]):
                t = float(np.dot(p - a[j], unit[j]))
                off = np.linalg.norm(p - (a[j] + unit[j] * t))
                if off > SPLIT_TOL_M or t < -SPLIT_TOL_M or t > length[j] + SPLIT_TOL_M:
                    ok_ends = False
                    break
            if ok_ends:
                out[i] = True
                covered[j] = covered.get(j, 0.0) + float(length[i])
                break
    for j, run in covered.items():
        if run >= float(length[j]) - SPLIT_TOL_M:
            out[j] = True
    return out


_SPLIT_BOX_M = 3 * SPLIT_TOL_M + 1e-6
"""An edge whose two ends both pass ``_split_shared``'s test against another edge lies
within ``2 * SPLIT_TOL_M`` of that edge's box (its ends' offsets and the span's
tolerance); with this margin the box test only leaves out pairs that cannot pass."""

_SPLIT_CHUNK = 20000
"""Edges whose candidate pairs are worked out together (bounds the memory)."""


def _split_candidates(
    a: F64,
    b: F64,
    ok: NDArray[np.bool_],
    lo: F64,
    hi: F64,
    unit: F64,
    bin_m: float,
) -> list[tuple[int, list[int]]]:
    """For each edge ``i`` with ``ok`` (in order) the edges ``j`` ``_split_shared`` tests
    it against, in the order it tests them: the edges whose box overlaps the bin of
    ``i``'s midpoint, in index order, less ``i`` itself and the pairs that cannot pass
    its test (directions not opposite to well within -0.9999, or an end of ``i`` outside
    ``j``'s box grown by ``_SPLIT_BOX_M``). Edges left with none are not listed."""
    idx = np.flatnonzero(ok)
    if idx.size == 0:
        return []
    c0 = np.floor(lo[idx] / bin_m).astype(np.int64)
    c1 = np.floor(hi[idx] / bin_m).astype(np.int64)
    ny = c1[:, 1] - c0[:, 1] + 1
    cnt = (c1[:, 0] - c0[:, 0] + 1) * ny
    starts = np.cumsum(cnt) - cnt
    local = np.arange(int(cnt.sum()), dtype=np.int64) - np.repeat(starts, cnt)
    rep_ny = np.repeat(ny, cnt)
    cx = np.repeat(c0[:, 0], cnt) + local // rep_ny
    cy = np.repeat(c0[:, 1], cnt) + local % rep_ny
    member = np.repeat(idx, cnt)
    x0, y0 = int(cx.min()), int(cy.min())
    span = int(cy.max()) - y0 + 1
    key = (cx - x0) * span + (cy - y0)
    order = np.lexsort((member, key))
    key_s, member_s = key[order], member[order]
    mid = (a[idx] + b[idx]) / 2
    mx = np.floor(mid[:, 0] / bin_m).astype(np.int64)
    my = np.floor(mid[:, 1] / bin_m).astype(np.int64)
    inside = (mx >= x0) & (my >= y0) & (my - y0 < span)
    mkey = np.where(inside, (mx - x0) * span + (my - y0), -1)
    g0 = np.searchsorted(key_s, mkey, side="left")
    g1 = np.searchsorted(key_s, mkey, side="right")
    g1 = np.where(inside, g1, g0)
    out: list[tuple[int, list[int]]] = []
    m = _SPLIT_BOX_M
    for c in range(0, idx.size, _SPLIT_CHUNK):
        ii, s0, s1 = idx[c : c + _SPLIT_CHUNK], g0[c : c + _SPLIT_CHUNK], g1[c : c + _SPLIT_CHUNK]
        n_pairs = s1 - s0
        total = int(n_pairs.sum())
        if total == 0:
            continue
        pi = np.repeat(ii, n_pairs)
        first = np.cumsum(n_pairs) - n_pairs
        pos = np.repeat(s0, n_pairs) + (
            np.arange(total, dtype=np.int64) - np.repeat(first, n_pairs)
        )
        pj = member_s[pos]
        dot = unit[pi, 0] * unit[pj, 0] + unit[pi, 1] * unit[pj, 1] + unit[pi, 2] * unit[pj, 2]
        keep = (pj != pi) & (dot <= -0.9999 + 1e-9)
        for p in (a, b):
            keep &= (
                (p[pi, 0] >= lo[pj, 0] - m)
                & (p[pi, 0] <= hi[pj, 0] + m)
                & (p[pi, 1] >= lo[pj, 1] - m)
                & (p[pi, 1] <= hi[pj, 1] + m)
            )
        pi, pj = pi[keep], pj[keep]
        if pi.size == 0:
            continue
        cut = np.flatnonzero(np.r_[True, pi[1:] != pi[:-1]])
        ends = np.r_[cut[1:], pi.size]
        pj_list = pj.tolist()
        for s, e in zip(cut.tolist(), ends.tolist(), strict=True):
            out.append((int(pi[s]), pj_list[s:e]))
    return out


def _hang(
    builders: dict[int, _TileBuilder],
    a: F64,
    b: F64,
    color: NDArray[np.uint8],
    bottom: Callable[[F64, F64], F64],
    tile_m: float,
    extent: tuple[float, float],
    look: int = NO_LOOK,
) -> int:
    """Vertical quads below outer edges, split at tile lines. ``bottom(p, q)`` gives each
    sub-segment's lowest skirt height; -inf means ``DECK_DEPTH_M`` below the edge."""
    if a.shape[0] == 0:
        return 0
    lo, hi = extent
    per_side = round((hi - lo) / tile_m)
    n_edges = a.shape[0]
    owner_parts = [np.arange(n_edges), np.arange(n_edges)]
    t_parts = [np.zeros(n_edges), np.ones(n_edges)]
    for axis in (0, 1):
        fa = (a[:, axis] - lo) / tile_m
        fb = (b[:, axis] - lo) / tile_m
        k0 = np.floor(np.minimum(fa, fb)).astype(np.int64) + 1
        k1 = np.ceil(np.maximum(fa, fb)).astype(np.int64) - 1
        counts = np.maximum(k1 - k0 + 1, 0)
        owner = np.repeat(np.arange(n_edges), counts)
        starts = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int64)
        k = k0[owner] + np.arange(int(counts.sum())) - np.repeat(starts, counts)
        owner_parts.append(owner)
        t_parts.append((k - fa[owner]) / (fb[owner] - fa[owner]))
    owner = np.concatenate(owner_parts)
    t = np.clip(np.concatenate(t_parts), 0.0, 1.0)
    order = np.lexsort((t, owner))
    owner, t = owner[order], t[order]
    same = owner[1:] == owner[:-1]
    o = owner[:-1][same]
    t0, t1 = t[:-1][same], t[1:][same]
    keep = t1 - t0 > 1e-9
    o, t0, t1 = o[keep], t0[keep], t1[keep]
    p = a[o] + t0[:, None] * (b[o] - a[o])
    q = a[o] + t1[:, None] * (b[o] - a[o])
    mid = (p + q) / 2
    inside = (mid[:, 0] >= lo) & (mid[:, 0] <= hi) & (mid[:, 1] >= lo) & (mid[:, 1] <= hi)
    o, p, q, mid = o[inside], p[inside], q[inside], mid[inside]
    if o.size == 0:
        return 0
    z_bot = bottom(p[:, :2], q[:, :2])
    top_low = np.minimum(p[:, 2], q[:, 2])
    z_bot = np.where(np.isneginf(z_bot), top_low - DECK_DEPTH_M, np.minimum(z_bot, top_low))
    useful = top_low - z_bot > 1e-3
    o, p, q, mid, z_bot = o[useful], p[useful], q[useful], mid[useful], z_bot[useful]
    col = np.clip(np.floor((mid[:, 0] - lo) / tile_m), 0, per_side - 1).astype(np.int64)
    row = np.clip(np.floor((mid[:, 1] - lo) / tile_m), 0, per_side - 1).astype(np.int64)
    tile = row * per_side + col
    factor = np.array([SKIRT_SHADE, SKIRT_SHADE, SKIRT_SHADE, 1.0])
    shade = np.round(color[o].astype(np.float64) * factor).astype(np.uint8)
    shade[:, 3] = look
    count = 0
    for key in np.unique(tile):
        m = tile == key
        n = int(m.sum())
        pa, pb = p[m], q[m]
        za = np.column_stack([pa[:, :2], z_bot[m]])
        zb = np.column_stack([pb[:, :2], z_bot[m]])
        pos = np.stack([pa, pb, zb, za], axis=1).reshape(-1, 3)
        uv = np.tile(np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]), (n, 1))
        cols = np.repeat(shade[m], 4, axis=0)
        base = np.arange(n, dtype=np.int64)[:, None] * 4
        tris = np.concatenate([base + np.array([0, 2, 1]), base + np.array([0, 3, 2])])
        builders.setdefault(int(key), _TileBuilder()).add_arrays(pos, uv, cols, tris)
        count += 2 * n
    return count


# --------------------------------------------------------------------------------------
# Ends, joints and junctions
# --------------------------------------------------------------------------------------


def _flat_end(prof: EdgeProfile, edge: RoadEdge, at_start: bool, lift: float) -> _EndGeom:
    s = 0.0 if at_start else prof.length
    p, t = _point_at(prof, s)
    o = t if at_start else -t
    h = edge.width_m / 2.0
    z = float(prof.z_at(s)) + lift
    left = p + _perp(o) * h
    right = p - _perp(o) * h
    return _EndGeom(0.0, (left[0], left[1], z), (right[0], right[1], z))


def _first_dir(prof: EdgeProfile, at_start: bool) -> F64:
    d = prof.xy[1] - prof.xy[0] if at_start else prof.xy[-2] - prof.xy[-1]
    n = float(np.hypot(*d))
    return np.asarray(d / n if n > 0 else np.array([1.0, 0.0]), dtype=np.float64)


def _is_joint(
    incident: list[tuple[str, bool]], edges: dict[str, RoadEdge], profiles: dict[str, EdgeProfile]
) -> bool:
    (a, sa), (b, sb) = incident
    if a == b or abs(edges[a].width_m - edges[b].width_m) > 1e-6:
        return False
    oa = _first_dir(profiles[a], sa)
    ob = _first_dir(profiles[b], sb)
    return -float(np.dot(oa, ob)) >= math.cos(math.radians(CONTINUATION_MAX_DEG))


def _joint(
    incident: list[tuple[str, bool]],
    edges: dict[str, RoadEdge],
    profiles: dict[str, EdgeProfile],
    centre: F64,
    z: float,
    ends: dict[tuple[str, bool], _EndGeom],
) -> None:
    (a, sa), (b, sb) = incident
    h = edges[a].width_m / 2.0
    oa = _first_dir(profiles[a], sa)
    ob = _first_dir(profiles[b], sb)
    m = _perp(oa) - _perp(ob)
    m /= float(np.hypot(*m))
    k = h / max(float(np.dot(m, _perp(oa))), 0.5)
    p_left_a = centre + m * k  # left of a's outward = right of b's outward
    p_right_a = centre - m * k
    la = (float(p_left_a[0]), float(p_left_a[1]), z)
    ra = (float(p_right_a[0]), float(p_right_a[1]), z)
    ends[(a, sa)] = _EndGeom(0.0, la, ra)
    ends[(b, sb)] = _EndGeom(0.0, ra, la)


def _junction(
    incident: list[tuple[str, bool]],
    edges: dict[str, RoadEdge],
    profiles: dict[str, EdgeProfile],
    centre: F64,
    z: float,
    lift: float,
    ends: dict[tuple[str, bool], _EndGeom],
    stats: _Stats,
    streets: Mapping[tuple[str, bool], list[tuple[str, bool]]] | None = None,
) -> _Piece | None:
    """The ribbon ends of the branches at a junction and its fill. ``streets``: per
    branch the edges of its street out to the next real node (``_street``); without it
    every branch is its own edge."""
    branches = []
    for eid, at_start in incident:
        prof = profiles[eid]
        street = [(eid, at_start)]
        if streets is not None:
            street = streets.get((eid, at_start), street)
        if len(street) == 1:
            o = outward(prof.xy, prof.s, at_start, min(BRANCH_M, prof.length / 2.0))
        else:
            o = _street_outward(street, profiles)
        theta = math.atan2(o[1], o[0]) % (2 * math.pi)
        branches.append((theta, eid, at_start, o))
    branches.sort(key=lambda b: (b[0], b[1], b[2]))
    n = len(branches)
    tau = 2 * math.pi
    widest = max(edges[b[1]].width_m for b in branches)
    # What each branch needs against each of its two neighbours, and how far it can go.
    needs: list[tuple[tuple[int, float], tuple[int, float]]] = []
    limits: list[float] = []
    plans = []
    for i, (theta, eid, at_start, _o) in enumerate(branches):
        nxt = branches[(i + 1) % n][0]
        prv = branches[(i - 1) % n][0]
        gap_left = (nxt - theta) % tau or tau
        gap_right = (theta - prv) % tau or tau
        h = edges[eid].width_m / 2.0
        pair = []
        for j, phi in (((i + 1) % n, gap_left), ((i - 1) % n, gap_right)):
            # The end segment covers less than its share of the angle to the neighbour.
            sector = min(SECTOR_SHARE * phi, math.radians(MAX_SECTOR_DEG))
            need = h / math.tan(sector) if sector > 1e-6 else math.inf
            # Never end inside a neighbour's carriageway: go at least to where this
            # branch's kerb meets the neighbour's kerb, (h_j + h_i cos phi) / sin phi.
            if phi < math.pi - 1e-6:
                h_j = edges[branches[j][1]].width_m / 2.0
                need = max(need, (h_j + h * math.cos(phi)) / math.sin(phi))
            pair.append((j, need))
        needs.append((pair[0], pair[1]))
        street = [(eid, at_start)]
        if streets is not None:
            street = streets.get((eid, at_start), street)
        reach = sum(profiles[e].length for e, _ in street)
        limit = min(SETBACK_EDGE_FRACTION * reach, MAX_SETBACK_M)
        # The fill's edge to a ribbon end is a straight line: beyond the junction's own
        # extent (where a neighbour square to this branch would meet it) a street that
        # bends within its set-back would lose the outside of its bend to it.
        own = h + widest / 2.0
        looked = min(limit, max(pair[0][1], pair[1][1]))
        if looked > own:
            straight = _straight_reach(street, profiles, looked)
            if straight < looked:
                limit = max(own, straight)
        limits.append(limit)
        plans.append((street, reach, h))
    for i, (street, reach, h) in enumerate(plans):
        full = max(need for _, need in needs[i])
        # No further for a neighbour's sake than that neighbour can go itself: with
        # one of two ribbon ends far out and the other near, the fill between them
        # leaves part of the far one's carriageway undrawn.
        sb = min(limits[i], max(min(need, limits[j]) for j, need in needs[i]))
        if sb < full - 1e-9:
            stats.capped += 1
        _set_back(street, sb, reach, h, profiles, lift, ends)

    ring: list[tuple[float, float, float]] = []
    for i, (theta, eid, at_start, o) in enumerate(branches):
        end = ends[(eid, at_start)]
        ring += [end.right, end.left]
        n_theta, n_eid, _n_start, n_o = branches[(i + 1) % n]
        gap = (n_theta - theta) % tau or tau
        if gap > math.pi + 1e-9:
            h_i = edges[eid].width_m / 2.0
            h_j = edges[n_eid].width_m / 2.0
            p1 = centre + _perp(o) * h_i
            p3 = centre - _perp(n_o) * h_j
            ring.append((float(p1[0]), float(p1[1]), z))
            p2 = _line_hit(p1, o, p3, n_o)
            if p2 is not None and float(np.hypot(*(p2 - centre))) <= 2.0 * max(h_i, h_j):
                ring.append((float(p2[0]), float(p2[1]), z))
            if float(np.hypot(*(p3 - p1))) > 1e-9:
                ring.append((float(p3[0]), float(p3[1]), z))
    positions = np.array([(centre[0], centre[1], z), *ring], dtype=np.float64)
    count = len(ring)
    tris = np.array([(0, 1 + k, 1 + (k + 1) % count) for k in range(count)], dtype=np.int64)
    width = max(edges[eid].width_m for _, eid, _, _ in branches)
    uvs = np.column_stack(
        [(positions[:, 0] - centre[0]) / width + 0.5, (positions[:, 1] - centre[1]) / width]
    )
    top = min((edges[eid] for _, eid, _, _ in branches), key=lambda e: (_rank(e), e.id))
    look = stats.look_id(roadlook.junction_look(top))
    piece = _Piece(positions, uvs, _with_look(edge_color(top), look), tris)
    return _keep_up(piece, stats)


def _street(
    end: tuple[str, bool],
    edges: Mapping[str, RoadEdge],
    at_node: Mapping[str, list[tuple[str, bool]]],
    joints: frozenset[str],
) -> list[tuple[str, bool]]:
    """The edges of one street walked away from a junction: ``end`` (edge, whether it
    leaves the junction at its start), then the edge beyond each plain joint (``joints``:
    nodes where two ribbons of one width continue each other, ``_is_joint``), each with
    whether it is walked from its start. It stops at the first node that is not a joint
    (carriageways branch or end there, or the width or the heading changes), which is
    what a set-back must keep clear of."""
    out = [end]
    seen = {end[0]}
    eid, at_start = end
    while True:
        edge = edges[eid]
        far = edge.end if at_start else edge.start
        if far not in joints:
            return out
        a, b = at_node[far]
        nxt = b if a == (eid, not at_start) else a
        if nxt[0] in seen:
            return out
        seen.add(nxt[0])
        out.append(nxt)
        eid, at_start = nxt


def _street_outward(street: list[tuple[str, bool]], profiles: Mapping[str, EdgeProfile]) -> F64:
    """The branch direction of a street of several edges (``_street``): from the
    junction to the point ``BRANCH_M`` along it, or half way where it is shorter, as for
    a single edge."""
    reach = sum(profiles[eid].length for eid, _ in street)
    rest = min(BRANCH_M, reach / 2.0)
    first, first_start = street[0]
    origin = profiles[first].xy[0 if first_start else -1]
    point = origin
    for eid, at_start in street:
        prof = profiles[eid]
        if rest <= prof.length or (eid, at_start) == street[-1]:
            point, _ = _point_at(prof, rest if at_start else prof.length - rest)
            break
        rest -= prof.length
    v = point - origin
    n = float(np.hypot(*v))
    return np.asarray(v / n if n > 0 else np.array([1.0, 0.0]), dtype=np.float64)


BEND_SAG_M = 0.3
"""A set-back ends where the street has bent this far from the straight line between the
junction and the ribbon end (the fill's edges are straight; with a longer set-back a
bending street's carriageway is not all drawn). Own choice: what the eye passes."""


def _straight_reach(
    street: list[tuple[str, bool]], profiles: Mapping[str, EdgeProfile], limit: float
) -> float:
    """How far along a street (``_street``) from its junction, up to ``limit``, its
    centreline stays within ``BEND_SAG_M`` of the chord from the junction to that
    point."""
    parts = []
    for eid, at_start in street:
        prof = profiles[eid]
        parts.append(prof.xy if at_start else prof.xy[::-1])
        if sum(float(np.hypot(*np.diff(q, axis=0).T).sum()) for q in parts) >= limit:
            break
    xy = np.concatenate([parts[0]] + [q[1:] for q in parts[1:]])
    step = np.hypot(*np.diff(xy, axis=0).T)
    along = np.concatenate([[0.0], np.cumsum(step)])
    if along[-1] > limit:
        k = int(np.searchsorted(along, limit))
        t = (limit - along[k - 1]) / max(along[k] - along[k - 1], 1e-12)
        xy = np.vstack([xy[:k], xy[k - 1] + (xy[k] - xy[k - 1]) * t])
        along = np.concatenate([along[:k], [limit]])
    rel = xy - xy[0]
    for k in range(2, len(xy)):
        chord = rel[k]
        length = float(np.hypot(chord[0], chord[1]))
        if length < 1e-9:
            continue
        sag = np.abs(rel[1:k, 0] * chord[1] - rel[1:k, 1] * chord[0]) / length
        if float(sag.max()) > BEND_SAG_M:
            return float(along[k - 1])
    return min(limit, float(along[-1]))


JOINT_CLEAR_M = 0.05
"""A ribbon end set back to just short of a joint keeps this much, plus the joint's
mitre, between itself and the joint (else it moves onto the joint or back from it)."""


def _set_back(
    street: list[tuple[str, bool]],
    setback: float,
    reach: float,
    h: float,
    profiles: Mapping[str, EdgeProfile],
    lift: float,
    ends: dict[tuple[str, bool], _EndGeom],
) -> None:
    """End the ribbon of a junction branch ``setback`` along its ``street`` (``_street``,
    ``reach`` long), square to the street there. Edges wholly within the set-back get no
    ribbon (the junction fill covers them); the edge the end falls on starts there in
    place of its joint. The branch's own end keeps the whole set-back and the end's
    corners, which the fill is drawn from."""
    rest = setback
    done = 0.0
    k = 0
    while k < len(street) - 1:
        eid, at_start = street[k]
        length = profiles[eid].length
        if rest < length:
            # Short of the joint. A ribbon piece shorter than the joint's mitre would
            # fold over: end on the joint instead, or keep clear of it where that
            # would take more than half the street.
            nxt, nxt_start = street[k + 1]
            here = _first_dir(profiles[eid], not at_start)
            there = _first_dir(profiles[nxt], nxt_start)
            half_turn = math.acos(min(1.0, max(-1.0, -float(np.dot(here, there))))) / 2.0
            clear = h * math.tan(half_turn) + JOINT_CLEAR_M
            if rest <= length - clear:
                break
            if done + length > 0.5 * reach:
                rest = max(length - clear, 0.0)
                break
            rest = length
        ends[(eid, at_start)] = _EndGeom(length, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        rest -= length
        done += length
        k += 1
    eid, at_start = street[k]
    prof = profiles[eid]
    rest = min(max(rest, 0.0), prof.length)
    s = rest if at_start else prof.length - rest
    p, t = _point_at(prof, s)
    od = t if at_start else -t
    zz = float(prof.z_at(s)) + lift
    left = p + _perp(od) * h
    right = p - _perp(od) * h
    lt = (float(left[0]), float(left[1]), zz)
    rt = (float(right[0]), float(right[1]), zz)
    ends[(eid, at_start)] = _EndGeom(rest, lt, rt)
    if k > 0:
        ends[street[0]] = _EndGeom(done + rest, lt, rt)


def _line_hit(p: F64, d: F64, q: F64, e: F64) -> F64 | None:
    """Intersection of p + t d and q + u e with t <= 0 and u <= 0 (behind the node)."""
    det = d[0] * (-e[1]) - d[1] * (-e[0])
    if abs(det) < 1e-9:
        return None
    rhs = q - p
    t = (rhs[0] * (-e[1]) - rhs[1] * (-e[0])) / det
    u = (d[0] * rhs[1] - d[1] * rhs[0]) / det
    if t > 1e-9 or u > 1e-9:
        return None
    return np.asarray(p + t * d, dtype=np.float64)


# --------------------------------------------------------------------------------------
# Ribbons
# --------------------------------------------------------------------------------------


def _ribbon(
    edge: RoadEdge,
    prof: EdgeProfile,
    start: _EndGeom,
    end: _EndGeom,
    lift: float,
    stats: _Stats,
    grade_tol: float | None = None,
    dense: _roadjunction.JunctionBlend | None = None,
) -> _Piece | None:
    s_a = start.setback
    s_b = prof.length - end.setback
    if s_b - s_a <= 1e-6:
        return None
    h = edge.width_m / 2.0
    force = dense.inside(prof.xy) if dense is not None else None
    keep = _decimate(prof, s_a, s_b, grade_tol, force)
    stations = prof.s[keep]
    pts = prof.xy[keep]
    lefts: list[tuple[float, float, float]] = [start.left]
    rights: list[tuple[float, float, float]] = [start.right]
    if pts.shape[0]:
        # Mitre offsets at interior stations, using the dense profile around each.
        lefts_in, rights_in = _mitres(prof, stations, pts, h, lift)
        lefts += lefts_in
        rights += rights_in
    # At the far end the outward direction points backwards: its left is our right.
    lefts.append(end.right)
    rights.append(end.left)
    all_s = np.concatenate([[s_a], stations, [s_b]])
    count = len(lefts)
    positions = np.array(lefts + rights, dtype=np.float64)
    v = all_s / edge.width_m if UV_PER_WIDTH else all_s
    uvs = np.column_stack(
        [np.concatenate([np.zeros(count), np.ones(count)]), np.concatenate([v, v])]
    )
    tris = []
    for i in range(count - 1):
        li, li1, ri, ri1 = i, i + 1, count + i, count + i + 1
        tris += [(ri, ri1, li1), (ri, li1, li)]
    look = stats.look_id(roadlook.road_look(edge))
    piece = _Piece(
        positions, uvs, _with_look(edge_color(edge), look), np.array(tris, dtype=np.int64)
    )
    return _keep_up(piece, stats)


def _tangents_at(prof: EdgeProfile, s: F64) -> F64:
    """``_point_at(prof, s)[1]`` for every value of ``s`` (1-D) at once: the same
    clamping, search, difference, ``hypot`` and division, element by element."""
    s = np.minimum(np.maximum(s, 0.0), prof.length)
    i = np.clip(np.searchsorted(prof.s, s, side="right") - 1, 0, prof.s.size - 2)
    d = prof.xy[i + 1] - prof.xy[i]
    n = np.hypot(d[:, 0], d[:, 1])
    out = np.empty_like(d)
    pos = n > 0
    out[pos] = d[pos] / n[pos, None]
    out[~pos] = (1.0, 0.0)
    return out


def _mitres(
    prof: EdgeProfile, stations: F64, pts: F64, h: float, lift: float
) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]:
    """The left and right ribbon points at interior ``stations`` (on ``pts``): the mitre
    of the tangents just before and just after each, ``h`` either side, at the profile
    height plus ``lift``. Worked out for all stations at once with the operations of the
    per-station loop it replaced (``_point_at``, ``np.hypot``, division), element by
    element; the dot product stays ``np.dot`` per station (its sum order is BLAS's)."""
    s_prev = np.maximum(stations - 1e-6, 0.0)
    s_next = np.minimum(stations + 1e-6, prof.length)
    t_prev = _tangents_at(prof, s_prev)
    t_next = _tangents_at(prof, s_next)
    n_prev = np.column_stack([-t_prev[:, 1], t_prev[:, 0]])
    n_next = np.column_stack([-t_next[:, 1], t_next[:, 0]])
    m = n_prev + n_next
    mn = np.hypot(m[:, 0], m[:, 1])
    small = mn < 1e-9
    m[~small] = m[~small] / mn[~small, None]
    m[small] = n_next[small]
    k = np.array(
        [h / max(float(np.dot(m[j], n_next[j])), 0.5) for j in range(stations.shape[0])],
        dtype=np.float64,
    )
    zz = (np.asarray(np.interp(stations, prof.s, prof.z), dtype=np.float64) + lift).tolist()
    mk = m * k[:, None]
    lp = (pts + mk).tolist()
    rp = (pts - mk).tolist()
    lefts = [(a[0], a[1], z) for a, z in zip(lp, zz, strict=True)]
    rights = [(a[0], a[1], z) for a, z in zip(rp, zz, strict=True)]
    return lefts, rights


def _decimate(
    prof: EdgeProfile,
    s_a: float,
    s_b: float,
    grade_tol: float | None = None,
    force: NDArray[np.bool_] | None = None,
) -> NDArray[np.int64]:
    """Profile samples strictly inside (s_a, s_b): one where the heading has turned
    more than the tolerance since the last kept sample, or every MESH_MAX_STEP_M, or
    (with ``grade_tol``) where the grade has changed by more than ``grade_tol`` since
    the last kept sample, and every sample where ``force`` is set (junction blend
    zones, where the heights change across the ribbon)."""
    inside = np.nonzero((prof.s > s_a + 1e-3) & (prof.s < s_b - 1e-3))[0]
    if inside.size == 0:
        return inside.astype(np.int64)
    d = np.diff(prof.xy, axis=0)
    heading = np.arctan2(d[:, 1], d[:, 0])
    ds = np.diff(prof.s)
    grade = np.diff(prof.z) / np.where(ds > 1e-9, ds, 1.0)
    tol = math.radians(MESH_HEADING_TOL_DEG)
    kept: list[int] = []
    last_s = s_a
    first = max(int(inside[0]) - 1, 0)
    last_h = float(heading[first])
    last_g = float(grade[first])
    for i in inside:
        seg = min(int(i), heading.size - 1)
        hd = float(heading[seg])
        turn = abs((hd - last_h + math.pi) % (2 * math.pi) - math.pi)
        nxt_s = float(prof.s[i + 1]) if i + 1 < prof.s.size else math.inf
        bend = grade_tol is not None and abs(float(grade[seg]) - last_g) > grade_tol
        forced = force is not None and bool(force[i])
        if turn > tol or nxt_s - last_s > MESH_MAX_STEP_M or bend or forced:
            kept.append(int(i))
            last_s = float(prof.s[i])
            last_h = hd
            last_g = float(grade[seg])
    return np.array(kept, dtype=np.int64)


def _keep_up(piece: _Piece, stats: _Stats) -> _Piece | None:
    """Drop triangles that are degenerate or face down (seen from above, clockwise)."""
    if piece.triangles.size == 0:
        return None
    p = piece.positions
    a, b, c = p[piece.triangles[:, 0]], p[piece.triangles[:, 1]], p[piece.triangles[:, 2]]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    good = area > 1e-9
    stats.dropped += int(np.count_nonzero(~good))
    if not good.any():
        return None
    piece.triangles = piece.triangles[good]
    return piece


# --------------------------------------------------------------------------------------
# Tiles
# --------------------------------------------------------------------------------------

_Vert = tuple[float, float, float, float, float]


def _cut(a: _Vert, b: _Vert, axis: int, value: float) -> _Vert:
    p, q = (a, b) if a <= b else (b, a)
    t = (value - p[axis]) / (q[axis] - p[axis])
    out = [p[k] + t * (q[k] - p[k]) for k in range(5)]
    out[axis] = value
    return (out[0], out[1], out[2], out[3], out[4])


def _clip(poly: list[_Vert], axis: int, value: float, keep_above: bool) -> list[_Vert]:
    out: list[_Vert] = []
    n = len(poly)
    for i in range(n):
        cur, nxt = poly[i], poly[(i + 1) % n]
        cin = cur[axis] >= value if keep_above else cur[axis] <= value
        nin = nxt[axis] >= value if keep_above else nxt[axis] <= value
        if cin:
            out.append(cur)
        if cin != nin:
            out.append(_cut(cur, nxt, axis, value))
    return out


class _TileBuilder:
    def __init__(self) -> None:
        self.pos: list[F64] = []
        self.uv: list[F64] = []
        self.col: list[NDArray[np.uint8]] = []
        self.tri: list[NDArray[np.int64]] = []
        self.count = 0
        self.loose: dict[tuple[_Vert, Rgba], int] = {}
        self.loose_pos: list[_Vert] = []
        self.loose_col: list[Rgba] = []
        self.loose_tri: list[tuple[int, int, int]] = []

    def add_block(self, piece: _Piece, tris: NDArray[np.int64]) -> None:
        used, inverse = np.unique(tris.ravel(), return_inverse=True)
        self.pos.append(piece.positions[used])
        self.uv.append(piece.uvs[used])
        self.col.append(np.tile(np.array(piece.color, dtype=np.uint8), (used.size, 1)))
        self.tri.append(inverse.reshape(-1, 3).astype(np.int64) + self.count)
        self.count += used.size

    def add_arrays(
        self, pos: F64, uv: F64, col: NDArray[np.uint8], tris: NDArray[np.int64]
    ) -> None:
        self.pos.append(pos)
        self.uv.append(uv)
        self.col.append(col)
        self.tri.append(tris.astype(np.int64) + self.count)
        self.count += pos.shape[0]

    def underside(self, depth: float, look: int | None = None) -> None:
        """Add a copy of everything so far, ``depth`` lower and facing down. With
        ``look`` the copy takes that look (the deck's concrete, not its road markings)
        with UVs in world metres over ``UNDERSIDE_UV_M``."""
        self._flush_loose()
        if not self.pos:
            return
        pos = np.concatenate(self.pos) - np.array([0.0, 0.0, depth])
        uv = np.concatenate(self.uv)
        col = np.concatenate(self.col).copy()
        if look is not None:
            uv = pos[:, :2] / UNDERSIDE_UV_M
            col[:, 3] = look
        tris = np.concatenate(self.tri)[:, ::-1]
        self.add_arrays(pos, uv, col, tris)

    def _flush_loose(self) -> None:
        if not self.loose_pos:
            return
        arr = np.array(self.loose_pos, dtype=np.float64)
        tris = np.array(self.loose_tri, dtype=np.int64).reshape(-1, 3)
        cols = np.array(self.loose_col, dtype=np.uint8)
        self.loose = {}
        self.loose_pos = []
        self.loose_col = []
        self.loose_tri = []
        self.add_arrays(arr[:, :3], arr[:, 3:5], cols, tris)

    def add_loose(self, poly: list[_Vert], color: Rgba) -> None:
        ids = []
        for v in poly:
            key = (v, color)
            if key not in self.loose:
                self.loose[key] = len(self.loose_pos)
                self.loose_pos.append(v)
                self.loose_col.append(color)
            ids.append(self.loose[key])
        for k in range(1, len(ids) - 1):
            tri = (ids[0], ids[k], ids[k + 1])
            if len(set(tri)) == 3:
                self.loose_tri.append(tri)

    def finish(self, tile: int) -> RoadTileMesh | None:
        pos = list(self.pos)
        uv = list(self.uv)
        col = list(self.col)
        tri = list(self.tri)
        if self.loose_pos:
            arr = np.array(self.loose_pos, dtype=np.float64)
            pos.append(arr[:, :3])
            uv.append(arr[:, 3:5])
            col.append(np.array(self.loose_col, dtype=np.uint8))
            tri.append(np.array(self.loose_tri, dtype=np.int64).reshape(-1, 3) + self.count)
        if not tri or sum(t.shape[0] for t in tri) == 0:
            return None
        colors = np.concatenate(col)
        looks = colors[:, 3].copy()
        colors[:, 3] = 255
        return RoadTileMesh(
            tile, np.concatenate(pos), np.concatenate(tri), colors, np.concatenate(uv), looks
        )


def _tile(
    pieces: list[_Piece], tile_m: float, extent: tuple[float, float], stats: _Stats
) -> dict[int, _TileBuilder]:
    lo, hi = extent
    per_side = round((hi - lo) / tile_m)
    if abs(per_side * tile_m - (hi - lo)) > 1e-6:
        raise ValueError(f"tile size {tile_m} does not divide extent {extent}")
    builders: dict[int, _TileBuilder] = {}

    def builder(col: int, row: int) -> _TileBuilder:
        return builders.setdefault(row * per_side + col, _TileBuilder())

    for piece in pieces:
        p = piece.positions
        t = piece.triangles
        xs, ys = p[t, 0], p[t, 1]
        c0 = np.floor((xs.min(axis=1) - lo) / tile_m).astype(np.int64)
        c1 = np.ceil((xs.max(axis=1) - lo) / tile_m).astype(np.int64) - 1
        r0 = np.floor((ys.min(axis=1) - lo) / tile_m).astype(np.int64)
        r1 = np.ceil((ys.max(axis=1) - lo) / tile_m).astype(np.int64) - 1
        c1 = np.maximum(c1, c0)
        r1 = np.maximum(r1, r0)
        simple = (c0 == c1) & (r0 == r1) & (c0 >= 0) & (r0 >= 0) & (c0 < per_side) & (r0 < per_side)
        if simple.any():
            keys = r0[simple] * per_side + c0[simple]
            ts = t[simple]
            # Each tile's triangles in their order (a stable sort by tile), the tiles in
            # increasing order: what ``ts[keys == key]`` gives key by key.
            order = np.argsort(keys, kind="stable")
            sorted_keys = keys[order]
            cut = np.flatnonzero(np.r_[True, sorted_keys[1:] != sorted_keys[:-1]])
            ends = np.r_[cut[1:], sorted_keys.size]
            for s0, s1 in zip(cut.tolist(), ends.tolist(), strict=True):
                key = int(sorted_keys[s0])
                col, row = key % per_side, key // per_side
                builder(col, row).add_block(piece, ts[order[s0:s1]])
        for k in np.nonzero(~simple)[0]:
            tri = [(p[i, 0], p[i, 1], p[i, 2], piece.uvs[i, 0], piece.uvs[i, 1]) for i in t[k]]
            verts: list[_Vert] = [tuple(float(x) for x in v) for v in tri]  # type: ignore[misc]
            for col in range(max(int(c0[k]), 0), min(int(c1[k]), per_side - 1) + 1):
                x_lo, x_hi = lo + col * tile_m, lo + (col + 1) * tile_m
                strip = _clip(_clip(verts, 0, x_lo, True), 0, x_hi, False)
                if len(strip) < 3:
                    continue
                for row in range(max(int(r0[k]), 0), min(int(r1[k]), per_side - 1) + 1):
                    y_lo, y_hi = lo + row * tile_m, lo + (row + 1) * tile_m
                    poly = _clip(_clip(strip, 1, y_lo, True), 1, y_hi, False)
                    if len(poly) >= 3 and _area2(poly) > 1e-9:
                        builder(col, row).add_loose(poly, piece.color)
    return builders


def _area2(poly: list[_Vert]) -> float:
    total = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i][0], poly[i][1]
        x1, y1 = poly[(i + 1) % len(poly)][0], poly[(i + 1) % len(poly)][1]
        total += x0 * y1 - x1 * y0
    return total
