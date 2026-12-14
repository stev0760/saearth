"""Bridge and roadside structures from rules: parapets, piers, abutments, rail decks and
guardrails (docs/spikes/21-bridges-and-motorways.md).

Spans, widths, skews and heights are arbitrary, so the structures are generated, not
taken from the stock game; only their textures are stock (looks named in
``data/textures/stock-looks.txt``, read from the user's install at build time). The
rules are general and take their sizes from a regional style (``bridge`` lines of the
preset, ``parse_structure_style``); nothing here knows a place.

What is built, after the road surface (``roads.build_road_meshes`` with level sections,
whose ``deck_outline`` and ``road_outline`` give the outer edges of the decks and of the
ground road):

- **Parapets** on every outer edge of a road deck, outside the drawn carriageway, so
  the lanes keep their width: a solid barrier ``height_m`` tall and ``width_m`` wide
  whose outer face runs down to the deck's underside (the fascia). The kind and size
  follow the road group (motorway, main, minor, service, track).
- **Piers** under every deck where the underside stands at least ``min_height_m`` over
  the ground: bents square to the deck every ``span_m`` or so (a column, or a row of
  columns under a cap beam for a wide deck), each moved along the deck until its
  columns and cap keep ``clear_m`` from every road, path and railway bed beneath
  (anything whose surface is more than 1 m under the underside). Piers stand in water
  down to the carved bed. A span that stays longer than ``max_span_m`` because no
  pier fits is reported.
- **Abutments** at each deck end that stands over the ground: a wall across the deck
  from its underside to the ground.
- **Rail decks** under railway beds on bridges (``rail.BedLine.bridge``): a deck girder
  under the ballast with steel parapets, piers and abutments by the same rules. The
  deck top collides, so a person can walk across.
- **Guardrails** beside the ground road, ``offset_m`` outside the edge: on bridge
  approaches (``approach_m`` from a deck end, so the rail leads into the parapet),
  where the ground ``probe_m`` outside the edge lies ``drop_m`` or more below it
  (embankments), and on both median edges of a divided road whose opposite carriageway
  is within ``median_max_m``. Runs shorter than ``min_run_m`` are dropped, gaps shorter
  than ``gap_fill_m`` filled.

Output per 250 m tile: a render mesh (looks per face, UVs in metres for the glue to
scale by the look's repeat) and a separate collision mesh (one face per surface, no
duplicate back faces, no zero-area faces). Each primitive goes to the tile holding its
centre, so nothing is clipped. Everything is deterministic: inputs are walked in sorted
order and no randomness is used.
"""

from __future__ import annotations

import itertools
import math
import shlex
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np
from numpy.typing import NDArray

from saearth.generate import railclear
from saearth.generate._roadgrade import GradeResult, GridSpec, sample_triangles
from saearth.generate._roadmesh import DECK_DEPTH_M, RoadMeshes
from saearth.generate._vec import cross3
from saearth.generate.roadride import SurfaceSampler
from saearth.generate.surfaces import Surface
from saearth.model.coords import CORE_HALF_M, TILE_M
from saearth.model.roadgraph import RoadEdge, RoadGraph

F64 = NDArray[np.float64]
Point3 = tuple[float, float, float]
Vec = Sequence[float] | NDArray[np.floating]

ParapetKind = Literal["barrier", "steel", "none"]

ROLES = ("concrete", "barrier", "guardrail", "steel")
"""Look roles; the style maps each to a look name of ``stock-looks.txt``."""
PARTS = (
    "other",
    "parapet",
    "guardrail",
    "railing",
    "pier",
    "abutment",
    "walkway",
    "rail_deck",
    "portal",
)
"""What each drawn triangle is part of (``Structures.face_parts``): a road deck's
parapet (its faces of every look), a guardrail, a walkway's railing, a pier, an
abutment, a walkway slab, a rail deck (with its parapets), a portal wall."""

LIFT_M = 0.05
"""Road surface above its profile (``_roaddrape.DRAPE_LIFT_M``)."""
EDGE_KEY = 1e4
"""Outline vertices are matched at 0.1 mm (they are bit-identical where shared)."""


class StyleError(ValueError):
    pass


@dataclass(frozen=True)
class ParapetStyle:
    kind: ParapetKind
    height_m: float
    width_m: float


@dataclass(frozen=True)
class StructureStyle:
    """Sizes of the structures for one region (own choices unless noted)."""

    parapets: Mapping[str, ParapetStyle]
    """Road group (``roadlook.GROUP_OF`` values, plus ``rail``) -> parapet."""
    span_m: Mapping[str, float]
    """Road group -> target pier spacing; ``default`` for the rest."""
    max_span_m: float = 45.0
    min_height_m: float = 2.0
    clear_m: float = 1.5
    column_m: float = 1.1
    column_spacing_m: float = 7.0
    cap_depth_m: float = 0.9
    cap_width_m: float = 1.4
    end_clear_m: float = 4.0
    abutment_m: float = 1.2
    abutment_min_m: float = 0.4
    rail_deck_depth_m: float = 1.4
    rail_deck_margin_m: float = 0.35
    approach_groups: frozenset[str] = frozenset({"motorway", "main", "minor"})
    approach_m: float = 24.0
    drop_groups: frozenset[str] = frozenset({"motorway", "main"})
    drop_m: float = 2.0
    probe_m: float = 3.0
    median_groups: frozenset[str] = frozenset({"motorway"})
    median_max_m: float = 10.0
    median_edge_open_m: float = 90.0
    """No rail on the median side of a divided road this close to the map edge: the
    edge's turn-round crossover (``mapedge.trim_paths``, 70 m inside) crosses the median
    there, and a rail across it stops the turning traffic (spike 36, spike 40)."""
    guardrail_height_m: float = 0.75
    guardrail_below_m: float = 0.35
    offset_m: float = 0.6
    min_run_m: float = 12.0
    gap_fill_m: float = 8.0
    road_clear_m: float = railclear.CLEAR_M
    """No parapet, railing or guardrail within this of a driven surface other than the
    edge it runs along (``railclear``): cut back where it would run into a road. 0
    turns the rule off (they are drawn as before it, for comparison)."""
    lamp_model: str = ""
    """Stock lamp model (a name; empty: no lamps) stood on the parapets of long decks."""
    lamp_groups: frozenset[str] = frozenset({"main", "minor"})
    lamp_spacing_m: float = 36.0
    lamp_min_length_m: float = 50.0
    looks: Mapping[str, str] = field(
        default_factory=lambda: {
            "concrete": "bridge_concrete",
            "barrier": "bridge_barrier",
            "guardrail": "guardrail",
            "steel": "bridge_steel",
        }
    )

    def parapet(self, group: str) -> ParapetStyle:
        return self.parapets.get(group) or self.parapets.get(
            "default", ParapetStyle("barrier", 0.9, 0.4)
        )

    def span(self, group: str) -> float:
        return self.span_m.get(group, self.span_m.get("default", 30.0))


DEFAULT_STYLE = StructureStyle(
    parapets={
        # US practice: a 32 in (0.81 m) safety-shape barrier on most bridges, 42 in
        # (1.07 m) on motorways; railings on rail bridges about 1.1 m.
        "motorway": ParapetStyle("barrier", 1.07, 0.5),
        "main": ParapetStyle("barrier", 0.9, 0.45),
        "minor": ParapetStyle("barrier", 0.85, 0.4),
        "service": ParapetStyle("barrier", 0.8, 0.35),
        "track": ParapetStyle("barrier", 0.8, 0.35),
        "rail": ParapetStyle("steel", 1.1, 0.25),
        "default": ParapetStyle("barrier", 0.85, 0.4),
    },
    span_m={"motorway": 36.0, "main": 32.0, "rail": 28.0, "default": 26.0},
)


# --------------------------------------------------------------------------------------
# Style from the regional preset
# --------------------------------------------------------------------------------------

_STYLE_FLOATS = {
    "max_span": "max_span_m",
    "min_height": "min_height_m",
    "clear": "clear_m",
    "column": "column_m",
    "column_spacing": "column_spacing_m",
    "cap_depth": "cap_depth_m",
    "cap_width": "cap_width_m",
    "end_clear": "end_clear_m",
    "abutment": "abutment_m",
    "rail_deck_depth": "rail_deck_depth_m",
    "approach": "approach_m",
    "drop": "drop_m",
    "probe": "probe_m",
    "median_max": "median_max_m",
    "median_edge_open": "median_edge_open_m",
    "height": "guardrail_height_m",
    "below": "guardrail_below_m",
    "offset": "offset_m",
    "min_run": "min_run_m",
    "gap_fill": "gap_fill_m",
    "road_clear": "road_clear_m",
    "spacing": "lamp_spacing_m",
    "min_length": "lamp_min_length_m",
}
_STYLE_GROUPS = {
    "approach_groups": "approach_groups",
    "drop_groups": "drop_groups",
    "median_groups": "median_groups",
    "groups": "lamp_groups",
}


def _num(value: str, at: str) -> float:
    try:
        out = float(value)
    except ValueError as err:
        raise StyleError(f"{at}: {value!r} is not a number") from err
    if not math.isfinite(out) or out < 0:
        raise StyleError(f"{at}: {value!r} must be a number >= 0")
    return out


def parse_structure_style(
    text: str, where: str = "preset", base: StructureStyle = DEFAULT_STYLE
) -> StructureStyle:
    """The ``bridge`` lines of a regional preset over ``base``. Other lines are left to
    their own parsers. Forms (key=value pairs, all optional):

        bridge parapet <group> kind=barrier|steel|none height=<m> width=<m>
        bridge span <group> <m>
        bridge piers max_span= min_height= clear= column= column_spacing= cap_depth=
                     cap_width= end_clear= abutment= rail_deck_depth=
        bridge guardrail approach= drop= probe= median_max= median_edge_open=
                         height= below= offset=
                         min_run= gap_fill= road_clear= approach_groups=a,b
                         drop_groups= median_groups=
        bridge looks concrete=<look> barrier=<look> guardrail=<look> steel=<look>
        bridge lamps model=<stock model> groups=a,b spacing=<m> min_length=<m>
    """
    parapets = dict(base.parapets)
    spans = dict(base.span_m)
    looks = dict(base.looks)
    values: dict[str, object] = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        at = f"{where}:{number}"
        try:
            words = shlex.split(line)
        except ValueError as err:
            raise StyleError(f"{at}: {err}") from err
        if words[0] != "bridge":
            continue
        if len(words) < 2:
            raise StyleError(f"{at}: bridge needs a kind")
        kind, rest = words[1], words[2:]
        if kind == "span":
            if len(rest) != 2:
                raise StyleError(f"{at}: bridge span takes a group and metres")
            spans[rest[0]] = _num(rest[1], at)
            continue
        if kind == "parapet":
            if not rest:
                raise StyleError(f"{at}: bridge parapet needs a group")
            group, pairs = rest[0], _pairs(rest[1:], at)
            old = parapets.get(group, parapets.get("default", ParapetStyle("barrier", 0.9, 0.4)))
            pk = pairs.pop("kind", old.kind)
            if pk not in ("barrier", "steel", "none"):
                raise StyleError(f"{at}: parapet kind {pk!r} is not barrier, steel or none")
            parapets[group] = ParapetStyle(
                pk,  # type: ignore[arg-type]
                _num(pairs.pop("height"), at) if "height" in pairs else old.height_m,
                _num(pairs.pop("width"), at) if "width" in pairs else old.width_m,
            )
            if pairs:
                raise StyleError(f"{at}: unknown parapet keys {sorted(pairs)}")
            continue
        pairs = _pairs(rest, at)
        if kind == "looks":
            for role, look in pairs.items():
                if role not in ROLES:
                    raise StyleError(f"{at}: unknown look role {role!r}")
                looks[role] = look
        elif kind in ("piers", "guardrail", "lamps"):
            for key, value in pairs.items():
                if kind == "lamps" and key == "model":
                    values["lamp_model"] = value
                    continue
                if key in _STYLE_GROUPS:
                    values[_STYLE_GROUPS[key]] = frozenset(v for v in value.split(",") if v)
                elif key in _STYLE_FLOATS:
                    values[_STYLE_FLOATS[key]] = _num(value, at)
                else:
                    raise StyleError(f"{at}: unknown bridge {kind} key {key!r}")
        else:
            raise StyleError(f"{at}: unknown bridge entry {kind!r}")
    return replace(base, parapets=parapets, span_m=spans, looks=looks, **values)  # type: ignore[arg-type]


def _pairs(words: Sequence[str], at: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for word in words:
        key, sep, value = word.partition("=")
        if not sep or not key or not value:
            raise StyleError(f"{at}: expected key=value, got {word!r}")
        if key in out:
            raise StyleError(f"{at}: {key} given twice")
        out[key] = value
    return out


# --------------------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class StructureTile:
    """Render mesh of one tile, local metres (the recipe frame, not tile-relative)."""

    tile: int
    positions: F64
    triangles: NDArray[np.int64]
    uvs: F64
    """In metres: u along the structure, v down from the top; the glue divides by the
    look's repeat (``metres``, and ``height`` for v when the look has one)."""
    face_looks: NDArray[np.uint8]
    """Per triangle: index into ``Structures.look_names``."""


@dataclass(frozen=True, eq=False)
class CollisionTile:
    tile: int
    positions: F64
    triangles: NDArray[np.int64]
    surfaces: NDArray[np.uint8]
    """Per triangle: a ``Surface`` code."""


@dataclass(frozen=True)
class Pier:
    bridge: str
    """The deck edge (or ``rail:<bed id>``) it carries."""
    x: float
    y: float
    top: float
    """Underside of the cap (metres, the profile's frame)."""
    foot: float
    columns: int


@dataclass(frozen=True)
class Lamp:
    """A stock lamp stood on a parapet: ``z`` is the parapet top (metres, the profile's
    frame); ``heading_deg`` points away from the road (the stock lamps' +x side, with
    their arm on -x over the lanes)."""

    bridge: str
    x: float
    y: float
    z: float
    heading_deg: float


def lamp_origin_z(lamp: Lamp, record: Mapping[str, Any]) -> float:
    """The height of a lamp model's origin so that its foot stands on the parapet top.
    A stock lamp's origin is not at its foot (``lamppost3``'s is near mid-height), so
    the placement is lifted by the model's lowest vertex, as street props are
    (``props``: ``footprint.z_min``). A record with no footprint is placed by its
    origin."""
    fp = record.get("footprint") or {}
    return lamp.z - float(fp.get("z_min", 0.0))


@dataclass(frozen=True)
class StructureNote:
    """Something the rules could not build well (for the "needs a look" list)."""

    kind: Literal["long_span", "rail_deck_low"]
    features: tuple[str, ...]
    x: float
    y: float
    data: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True, eq=False)
class Structures:
    tiles: Mapping[int, StructureTile]
    collision: Mapping[int, CollisionTile]
    look_names: tuple[str, ...]
    """The role of each look index (``ROLES``); ``look_of`` gives the stock look."""
    looks: Mapping[str, str]
    """Role -> look name in ``stock-looks.txt``."""
    piers: tuple[Pier, ...] = ()
    abutments: int = 0
    parapet_m: float = 0.0
    guardrail_m: float = 0.0
    guardrail_by_rule: Mapping[str, float] = field(default_factory=dict)
    """Metres of guardrail by the rule that asked for it (approach, drop, median)."""
    rail_decks: int = 0
    walkways: int = 0
    """Footway bridges drawn (sidewalks along road decks and small footbridges)."""
    deck_crossings: int = 0
    """Footway bridges left out because they cross a road deck on its own surface (a
    mapped crossing or link on the deck; docs/spikes/54, fault 5)."""
    lamps: tuple[Lamp, ...] = ()
    lamp_model: str = ""
    notes: tuple[StructureNote, ...] = ()
    face_parts: Mapping[int, NDArray[np.uint8]] = field(default_factory=dict)
    """Per tile: for the first triangles of its render mesh (the ones built here; tiles
    merged in later append theirs after them), an index into ``PARTS``. For audits
    (``railclear``); nothing is written from it."""

    @property
    def triangles(self) -> int:
        return sum(int(t.triangles.shape[0]) for t in self.tiles.values())

    @property
    def collision_triangles(self) -> int:
        return sum(int(t.triangles.shape[0]) for t in self.collision.values())

    def look_of(self, index: int) -> str:
        return self.looks[self.look_names[index]]


class _Builder:
    """Render and collision triangles per tile; each primitive goes whole to one tile."""

    def __init__(self, extent: tuple[float, float], tile_m: float) -> None:
        self.lo, self.hi = extent
        self.tile_m = tile_m
        self.per_side = round((self.hi - self.lo) / tile_m)
        self.render: dict[int, tuple[list[F64], list[F64], list[int]]] = {}
        self.coll: dict[int, tuple[list[F64], list[int]]] = {}
        self.parts: dict[int, list[int]] = {}
        self.part = 0
        """Index into ``PARTS`` of what is being built (set by the caller)."""

    def tile_of(self, x: float, y: float) -> int:
        c = min(max(math.floor((x - self.lo) / self.tile_m), 0), self.per_side - 1)
        r = min(max(math.floor((y - self.lo) / self.tile_m), 0), self.per_side - 1)
        return r * self.per_side + c

    def quad(
        self,
        tile: int,
        corners: F64,
        uv: F64,
        look: int,
        normal: Vec,
        *,
        render: bool = True,
        both_sides: bool = False,
        collide: Surface | None = Surface.BUILDING,
    ) -> None:
        """A planar quad (4, 3) in order round its edge, facing ``normal`` (flipped to
        face it when needed); ``uv`` (4, 2) in metres."""
        tris = np.array([corners[[0, 1, 2]], corners[[0, 2, 3]]])
        tuv = np.array([uv[[0, 1, 2]], uv[[0, 2, 3]]])
        nrm = cross3(corners[1] - corners[0], corners[2] - corners[0])
        if float(np.dot(nrm, normal)) < 0:
            tris = tris[:, [0, 2, 1]]
            tuv = tuv[:, [0, 2, 1]]
        self._add(tile, tris, tuv, look, render=render, both_sides=both_sides, collide=collide)

    def _add(
        self,
        tile: int,
        tris: F64,
        tuv: F64,
        look: int,
        *,
        render: bool,
        both_sides: bool,
        collide: Surface | None,
    ) -> None:
        area = np.linalg.norm(cross3(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)
        keep = area > 1e-6
        tris, tuv = tris[keep], tuv[keep]
        if tris.shape[0] == 0:
            return
        if render:
            pos, uvs, looks = self.render.setdefault(tile, ([], [], []))
            pos.append(tris.reshape(-1, 3))
            uvs.append(tuv.reshape(-1, 2))
            looks.extend([look] * tris.shape[0])
            parts = self.parts.setdefault(tile, [])
            parts.extend([self.part] * tris.shape[0])
            if both_sides:
                pos.append(tris[:, [0, 2, 1]].reshape(-1, 3))
                uvs.append(tuv[:, [0, 2, 1]].reshape(-1, 2))
                looks.extend([look] * tris.shape[0])
                parts.extend([self.part] * tris.shape[0])
        if collide is not None:
            cpos, surf = self.coll.setdefault(tile, ([], []))
            cpos.append(tris.reshape(-1, 3))
            surf.extend([int(collide)] * tris.shape[0])

    def face_parts(self) -> dict[int, NDArray[np.uint8]]:
        return {k: np.array(self.parts[k], dtype=np.uint8) for k in sorted(self.parts)}

    def finish(self) -> tuple[dict[int, StructureTile], dict[int, CollisionTile]]:
        tiles: dict[int, StructureTile] = {}
        for key in sorted(self.render):
            pos_l, uv_l, looks = self.render[key]
            pos = np.concatenate(pos_l)
            n = pos.shape[0] // 3
            tiles[key] = StructureTile(
                key,
                pos,
                np.arange(n * 3, dtype=np.int64).reshape(-1, 3),
                np.concatenate(uv_l),
                np.array(looks, dtype=np.uint8),
            )
        coll: dict[int, CollisionTile] = {}
        for key in sorted(self.coll):
            cpos_l, surf = self.coll[key]
            cpos = np.concatenate(cpos_l)
            n = cpos.shape[0] // 3
            coll[key] = CollisionTile(
                key,
                cpos,
                np.arange(n * 3, dtype=np.int64).reshape(-1, 3),
                np.array(surf, dtype=np.uint8),
            )
        return tiles, coll


class _BatchBuilder(_Builder):
    """A ``_Builder`` that keeps its ``quad`` and ``_add`` calls and works them out
    together when it is finished (or ``flush``ed): the same triangles in the same order
    in every tile as ``_Builder`` makes them one call at a time, with the per-call array
    work done once over all of them (the streetscape's many small quads). Each
    triangle's values come from the same element-wise arithmetic as in ``_Builder``;
    ``both_sides`` is not taken."""

    def __init__(self, extent: tuple[float, float], tile_m: float) -> None:
        super().__init__(extent, tile_m)
        self._entries: list[tuple[Any, ...]] = []

    def quad(
        self,
        tile: int,
        corners: F64,
        uv: F64,
        look: int,
        normal: Vec,
        *,
        render: bool = True,
        both_sides: bool = False,
        collide: Surface | None = Surface.BUILDING,
    ) -> None:
        if both_sides:
            raise ValueError("a batch builder does not draw both sides")
        self._entries.append((True, tile, corners, uv, look, normal, render, collide, self.part))

    def _add(
        self,
        tile: int,
        tris: F64,
        tuv: F64,
        look: int,
        *,
        render: bool,
        both_sides: bool,
        collide: Surface | None,
    ) -> None:
        if both_sides:
            raise ValueError("a batch builder does not draw both sides")
        self._entries.append((False, tile, tris, tuv, look, None, render, collide, self.part))

    def flush(self) -> None:
        """Work out the kept calls into the tiles, in their order."""
        entries = self._entries
        self._entries = []
        if not entries:
            return
        qi = [k for k, e in enumerate(entries) if e[0]]
        quad_tris: F64 = np.zeros((0, 2, 3, 3))
        quad_uvs: F64 = np.zeros((0, 2, 3, 2))
        if qi:
            corners = np.stack([np.asarray(entries[k][2]) for k in qi])
            uvs = np.stack([np.asarray(entries[k][3]) for k in qi])
            normals = np.array([np.asarray(entries[k][5], dtype=np.float64) for k in qi])
            quad_tris = corners[:, [[0, 1, 2], [0, 2, 3]]]
            quad_uvs = uvs[:, [[0, 1, 2], [0, 2, 3]]]
            nrm = cross3(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
            dot = nrm[:, 0] * normals[:, 0] + nrm[:, 1] * normals[:, 1] + nrm[:, 2] * normals[:, 2]
            # Where the sum is near zero its sign may depend on the order of the sum:
            # those take ``np.dot`` as ``_Builder.quad`` does.
            near = np.abs(dot) <= 1e-9 * (np.abs(nrm).sum(axis=1) * np.abs(normals).sum(axis=1))
            for j in np.flatnonzero(near).tolist():
                dot[j] = float(np.dot(nrm[j], normals[j]))
            flip = dot < 0
            if flip.any():
                quad_tris[flip] = quad_tris[flip][:, :, [0, 2, 1]]
                quad_uvs[flip] = quad_uvs[flip][:, :, [0, 2, 1]]
        # Every call's triangles in call order, with their tile, look, part, render and
        # collision surface (-1: none).
        tri_parts: list[F64] = []
        uv_parts: list[F64] = []
        counts: list[int] = []
        q = 0
        k = 0
        n_entries = len(entries)
        while k < n_entries:
            if entries[k][0]:
                m = k
                while m < n_entries and entries[m][0]:
                    m += 1
                tri_parts.append(quad_tris[q : q + m - k].reshape(-1, 3, 3))
                uv_parts.append(quad_uvs[q : q + m - k].reshape(-1, 3, 2))
                counts.extend([2] * (m - k))
                q += m - k
                k = m
            else:
                tris = np.asarray(entries[k][2])
                tri_parts.append(tris)
                uv_parts.append(np.asarray(entries[k][3]))
                counts.append(int(tris.shape[0]))
                k += 1
        tris_all = np.concatenate(tri_parts)
        uvs_all = np.concatenate(uv_parts)
        reps = np.asarray(counts, dtype=np.int64)
        tile_all = np.repeat(np.array([e[1] for e in entries], dtype=np.int64), reps)
        look_all = np.repeat(np.array([e[4] for e in entries], dtype=np.int64), reps)
        part_all = np.repeat(np.array([e[8] for e in entries], dtype=np.int64), reps)
        render_all = np.repeat(np.array([bool(e[6]) for e in entries]), reps)
        surf_all = np.repeat(
            np.array([-1 if e[7] is None else int(e[7]) for e in entries], dtype=np.int64), reps
        )
        area = np.linalg.norm(
            cross3(tris_all[:, 1] - tris_all[:, 0], tris_all[:, 2] - tris_all[:, 0]), axis=1
        )
        keep = area > 1e-6
        order = np.argsort(tile_all, kind="stable")
        tiles_sorted = tile_all[order]
        starts = np.flatnonzero(np.r_[True, tiles_sorted[1:] != tiles_sorted[:-1]])
        ends = np.r_[starts[1:], len(order)]
        for s0, s1 in zip(starts.tolist(), ends.tolist(), strict=True):
            tile = int(tiles_sorted[s0])
            sel = order[s0:s1]
            sel = sel[keep[sel]]
            if sel.size == 0:
                continue
            rsel = sel[render_all[sel]]
            if rsel.size:
                pos, uvl, looks = self.render.setdefault(tile, ([], [], []))
                pos.append(tris_all[rsel].reshape(-1, 3))
                uvl.append(uvs_all[rsel].reshape(-1, 2))
                looks.extend(look_all[rsel].tolist())
                self.parts.setdefault(tile, []).extend(part_all[rsel].tolist())
            csel = sel[surf_all[sel] >= 0]
            if csel.size:
                cpos, surf = self.coll.setdefault(tile, ([], []))
                cpos.append(tris_all[csel].reshape(-1, 3))
                surf.extend(surf_all[csel].tolist())

    def face_parts(self) -> dict[int, NDArray[np.uint8]]:
        self.flush()
        return super().face_parts()

    def finish(self) -> tuple[dict[int, StructureTile], dict[int, CollisionTile]]:
        self.flush()
        return super().finish()


LOOK_INDEX = {role: i for i, role in enumerate(ROLES)}


# --------------------------------------------------------------------------------------
# Polylines from outline segments
# --------------------------------------------------------------------------------------


def chain_segments(segments: F64) -> list[NDArray[np.int64]]:
    """Directed segments (n, 2, 3) joined end to start into chains of segment indices,
    in a stable order (each chain starts at its first segment without a predecessor,
    or at its lowest index when it is closed)."""
    n = segments.shape[0]
    if n == 0:
        return []
    ka = [tuple(v) for v in np.round(segments[:, 0] * EDGE_KEY).astype(np.int64).tolist()]
    kb = [tuple(v) for v in np.round(segments[:, 1] * EDGE_KEY).astype(np.int64).tolist()]
    by_start: dict[tuple[int, ...], list[int]] = {}
    for i, k in enumerate(ka):
        by_start.setdefault(k, []).append(i)
    has_pred = np.zeros(n, dtype=bool)
    for k in kb:
        for j in by_start.get(k, ()):
            has_pred[j] = True
    used = np.zeros(n, dtype=bool)
    chains: list[NDArray[np.int64]] = []
    starts = [i for i in range(n) if not has_pred[i]] + list(range(n))
    for s in starts:
        if used[s]:
            continue
        chain = [s]
        used[s] = True
        cur = s
        while True:
            nxt = next((j for j in by_start.get(kb[cur], ()) if not used[j]), None)
            if nxt is None:
                break
            chain.append(nxt)
            used[nxt] = True
            cur = nxt
        chains.append(np.array(chain, dtype=np.int64))
    return chains


def _polyline(segments: F64, chain: NDArray[np.int64]) -> tuple[F64, bool]:
    pts = np.concatenate([segments[chain, 0], segments[chain[-1:], 1]])
    closed = bool(np.allclose(pts[0], pts[-1], atol=1e-4)) and len(chain) > 2
    return pts, closed


def offsets(pts: F64, closed: bool) -> F64:
    """Per vertex outward (right of travel) offset vectors, mitred (length >= 1)."""
    d = np.diff(pts[:, :2], axis=0)
    length = np.hypot(d[:, 0], d[:, 1])
    length[length == 0] = 1.0
    n_seg = np.column_stack([d[:, 1], -d[:, 0]]) / length[:, None]
    m = pts.shape[0]
    acc = np.zeros((m, 2))
    acc[:-1] += n_seg
    acc[1:] += n_seg
    if closed:
        acc[0] += n_seg[-1]
        acc[-1] += n_seg[0]
    norm = np.hypot(acc[:, 0], acc[:, 1])
    unit = acc / np.maximum(norm, 1e-9)[:, None]
    # mitre: scale so the offset line keeps its distance from both segments
    first = np.vstack([n_seg[:1], n_seg])[:m]
    cos = np.abs(np.sum(unit * first, axis=1))
    scale = 1.0 / np.maximum(cos, 0.5)
    out: F64 = unit * scale[:, None]
    return out


MAP_EDGE_BAND_M = 5.0
"""Outline segments with both ends this close to the map edge (or beyond it) are where
a road was cut at the edge: no parapet or guardrail across them."""


def _on_map_edge(seg: F64, half: float) -> bool:
    for axis in (0, 1):
        band = half - MAP_EDGE_BAND_M
        if abs(seg[0, axis]) >= band and abs(seg[1, axis]) >= band:
            return True
    return False


def _on_map_edge_all(segs: F64, half: float) -> NDArray[np.bool_]:
    """``_on_map_edge`` of every segment of ``segs`` (n, 2, >=2) at once."""
    band = half - MAP_EDGE_BAND_M
    a = np.abs(segs[:, :, :2]) >= band
    out: NDArray[np.bool_] = (a[:, 0, 0] & a[:, 1, 0]) | (a[:, 0, 1] & a[:, 1, 1])
    return out


# --------------------------------------------------------------------------------------
# Out of the carriageway (PT-1)
# --------------------------------------------------------------------------------------

MARGIN_M = 0.1
"""The rule looks this much further down for a surface at a piece's level than the audit
(``railclear.audit``) does, so that where the two sample a piece differently the audit
never finds what the rule let through."""
CLEAR_STEP_M = 1.0
"""Pieces of a parapet or guardrail are tested and left out this long at most."""
CUT_MIN_M = 2.0
"""Own choice: a piece of guardrail left between two cuts shorter than this is dropped
(a stub, not a rail)."""


@dataclass(frozen=True)
class _Clear:
    """What a parapet or guardrail keeps clear of (``railclear.blocked``)."""

    sampler: SurfaceSampler
    clear_m: float = railclear.CLEAR_M
    ground: railclear.GroundFn | None = None
    """The ground (for drops between a piece and another carriageway)."""


Part = tuple[int, float, float]
"""A part of a polyline: segment index, start and end fraction along it."""


def _clear_parts(
    pts: F64,
    off: F64,
    laterals: Sequence[float],
    rise: float,
    sink: float,
    clear: _Clear,
    step: float = CLEAR_STEP_M,
) -> tuple[list[Part], NDArray[np.bool_]]:
    """The polyline ``pts`` (the road edge, the road on the left; ``off`` its outward
    offsets) cut into parts at most ``step`` long, and which parts break the rule: the
    piece (its faces ``laterals`` outside the edge, its top ``rise`` above it and its
    bottom ``sink`` below) at the start, middle or end of the part is in a driven
    surface at its level or within ``clear.clear_m`` of one away from the road or along
    it (``railclear.blocked``)."""
    parts: list[Part] = []
    for i in range(pts.shape[0] - 1):
        length = float(np.hypot(*(pts[i + 1, :2] - pts[i, :2])))
        k = max(1, math.ceil(length / step - 1e-9))
        parts += [(i, j / k, (j + 1) / k) for j in range(k)]
    if not parts:
        return parts, np.zeros(0, dtype=bool)
    xy: list[F64] = []
    zs: list[float] = []
    inward: list[F64] = []
    for i, t0, t1 in parts:
        # inward: the part's own segment's (at a corner, each side of it is tested with
        # its own segment, the mitred body point shared)
        d = pts[i + 1, :2] - pts[i, :2]
        n = np.array([d[1], -d[0]]) / max(float(np.hypot(*d)), 1e-9)
        for t in (t0, (t0 + t1) / 2, t1):
            p, o = _at_part(pts, off, i, t)
            for lateral in laterals:
                xy.append(p[:2] + o * lateral)
                zs.append(float(p[2]))
                inward.append(-n)
    base = np.array(zs)
    bad = railclear.blocked(
        clear.sampler,
        np.array(xy),
        base + rise,
        base - sink - MARGIN_M,
        np.array(inward),
        clear_m=clear.clear_m,
        ground=clear.ground,
        base=base,
    )
    return parts, bad.reshape(len(parts), -1).any(axis=1)


def _at_part(pts: F64, off: F64, i: int, t: float) -> tuple[F64, F64]:
    """Point and outward offset at fraction ``t`` of segment ``i``: the mitred offsets
    at its ends, the segment's own normal between them."""
    if t <= 0.0:
        return pts[i], off[i]
    if t >= 1.0:
        return pts[i + 1], off[i + 1]
    d = pts[i + 1, :2] - pts[i, :2]
    length = max(float(np.hypot(*d)), 1e-9)
    return pts[i] + (pts[i + 1] - pts[i]) * t, np.array([d[1], -d[0]]) / length


def _clear_runs(parts: Sequence[Part], bad: NDArray[np.bool_], closed: bool) -> list[list[Part]]:
    """Runs of consecutive good parts, in order (a closed line's run across its start
    joined up)."""
    runs: list[list[Part]] = []
    cur: list[Part] = []
    for part, b_ in zip(parts, bad, strict=True):
        if b_:
            if cur:
                runs.append(cur)
            cur = []
        else:
            cur.append(part)
    if cur:
        if closed and runs and not bad[0]:
            runs[0] = cur + runs[0]
        else:
            runs.append(cur)
    return runs


def _end_clear(
    pts: F64,
    off: F64,
    run: Sequence[Part],
    at_end: bool,
    laterals: Sequence[float],
    rise: float,
    sink: float,
    clear: _Clear,
) -> bool:
    """Whether the end of a run (its end, or with ``at_end`` false its start) keeps
    ``clear.clear_m`` free of driven surface on beyond it (``railclear.ahead``), on in
    the direction of every segment its last ``CLEAR_STEP_M`` runs along (a short last
    segment round a corner does not hide the way the run was going)."""
    end = run[-1] if at_end else run[0]
    p, o = _at_part(pts, off, end[0], end[2] if at_end else end[1])
    seen: list[int] = []
    length = 0.0
    for i, t0, t1 in reversed(run) if at_end else run:
        if i not in seen:
            seen.append(i)
        length += float(np.hypot(*(pts[i + 1, :2] - pts[i, :2]))) * (t1 - t0)
        if length >= CLEAR_STEP_M:
            break
    xy = np.array([p[:2] + o * lateral for lateral in laterals])
    k = len(laterals)
    for i in seen:
        d = pts[i + 1, :2] - pts[i, :2]
        d = d / max(float(np.hypot(*d)), 1e-9)
        n = np.array([d[1], -d[0]])
        hit = railclear.ahead(
            clear.sampler,
            xy,
            np.full(k, float(p[2]) + rise),
            np.full(k, float(p[2]) - sink - MARGIN_M - railclear.LEVEL_M),
            np.tile(d * (1.0 if at_end else -1.0), (k, 1)),
            np.tile(n, (k, 1)),
            clear_m=clear.clear_m,
        )
        if hit.any():
            return False
    return True


def _clear_pieces(
    pts: F64,
    off: F64,
    closed: bool,
    laterals: Sequence[float],
    rise: float,
    sink: float,
    clear: _Clear,
) -> list[list[Part]] | None:
    """The runs of a parapet or guardrail along ``pts`` that keep the rule: the parts
    that break it along their length left out (``_clear_parts``), then each run's ends
    shortened, a part at a time, until nothing driven lies within ``clear.clear_m`` on
    beyond them. None when the whole line keeps the rule as it is."""
    parts, bad = _clear_parts(pts, off, laterals, rise, sink, clear)
    if not parts:
        return None
    runs = _clear_runs(parts, bad, closed)
    whole_ring = closed and not bad.any()
    out: list[list[Part]] = []
    for run in runs:
        if not whole_ring:
            while run and not _end_clear(pts, off, run, False, laterals, rise, sink, clear):
                run = run[1:]
            while run and not _end_clear(pts, off, run, True, laterals, rise, sink, clear):
                run = run[:-1]
        if run:
            out.append(run)
    if not bad.any() and len(out) == 1 and len(out[0]) == len(parts):
        return None
    return out


def _run_line(pts: F64, off: F64, run: Sequence[Part]) -> tuple[F64, F64]:
    """Points and outward offsets of a run of parts."""
    p0, o0 = _at_part(pts, off, run[0][0], run[0][1])
    out_p, out_o = [p0], [o0]
    for i, _, t1 in run:
        p, o = _at_part(pts, off, i, t1)
        out_p.append(p)
        out_o.append(o)
    return np.array(out_p), np.array(out_o)


# --------------------------------------------------------------------------------------
# Parapets
# --------------------------------------------------------------------------------------


def _parapet(
    b: _Builder,
    pts: F64,
    off: F64,
    style: ParapetStyle,
    *,
    depth: float,
    closed: bool,
    u0: float = 0.0,
    clear: _Clear | None = None,
) -> float:
    """A solid parapet along ``pts`` (the deck on the left), its outer face running down
    ``depth`` below the edge (the fascia). Returns its length. With ``clear``, the
    parts that would stand in or too near a driven surface (``_clear_parts``) are left
    out and the rest drawn as open runs, each with its end faces."""
    if style.kind == "none":
        return 0.0
    if clear is not None and pts.shape[0] >= 2:
        runs = _clear_pieces(pts, off, closed, (0.0, style.width_m), style.height_m, depth, clear)
        if runs is not None:
            total = 0.0
            for run in runs:
                r_pts, r_off = _run_line(pts, off, run)
                total += _parapet(b, r_pts, r_off, style, depth=depth, closed=False)
            return total
    h, w = style.height_m, style.width_m
    face = LOOK_INDEX["barrier"] if style.kind == "barrier" else LOOK_INDEX["steel"]
    side = LOOK_INDEX["concrete"] if style.kind == "barrier" else LOOK_INDEX["steel"]
    slant = 0.12 if style.kind == "barrier" else 0.0
    z = np.array([0.0, 0.0, 1.0])
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts[:, :2], axis=0).T))]) + u0
    total = 0.0
    for i in range(pts.shape[0] - 1):
        p, q = pts[i], pts[i + 1]
        op = np.array([off[i, 0], off[i, 1], 0.0])
        oq = np.array([off[i + 1, 0], off[i + 1, 1], 0.0])
        seg = q[:2] - p[:2]
        length = float(np.hypot(*seg))
        if length < 1e-4:
            continue
        nrm = np.array([seg[1], -seg[0], 0.0]) / length
        mid = (p + q) / 2
        tile = b.tile_of(float(mid[0]), float(mid[1]))
        ua, ub = float(s[i]), float(s[i + 1])
        ib_p, ib_q = p, q
        it_p, it_q = p + op * slant + z * h, q + oq * slant + z * h
        ot_p, ot_q = p + op * w + z * h, q + oq * w + z * h
        ob_p, ob_q = p + op * w - z * depth, q + oq * w - z * depth
        ub_p, ub_q = p - z * depth, q - z * depth
        # inner face (towards the deck), top, outer face (fascia), underside strip
        b.quad(
            tile,
            np.array([ib_p, ib_q, it_q, it_p]),
            np.array([[ua, h], [ub, h], [ub, 0], [ua, 0]]),
            face,
            -nrm,
        )
        b.quad(
            tile,
            np.array([it_p, it_q, ot_q, ot_p]),
            np.array([[ua, 0.0], [ub, 0.0], [ub, 0.02], [ua, 0.02]]),
            face,
            z,
        )
        b.quad(
            tile,
            np.array([ot_p, ot_q, ob_q, ob_p]),
            np.array([[ua, 0.0], [ub, 0.0], [ub, h + depth], [ua, h + depth]]),
            side,
            nrm,
        )
        b.quad(
            tile,
            np.array([ub_p, ub_q, ob_q, ob_p]),
            np.array([[ua, 0.0], [ub, 0.0], [ub, w], [ua, w]]),
            side,
            -z,
        )
        total += length
    if not closed and pts.shape[0] >= 2:
        for k, sign in ((0, -1.0), (pts.shape[0] - 1, 1.0)):
            p = pts[k]
            o = np.array([off[k, 0], off[k, 1], 0.0])
            t = pts[min(k + 1, pts.shape[0] - 1)] - pts[max(k - 1, 0)]
            t = np.array([t[0], t[1], 0.0])
            t /= max(float(np.linalg.norm(t)), 1e-9)
            tile = b.tile_of(float(p[0]), float(p[1]))
            b.quad(
                tile,
                np.array([p, p + o * slant + z * h, p + o * w + z * h, p + o * w - z * depth]),
                np.array([[0.0, h], [0.0, 0.0], [w, 0.0], [w, h + depth]]),
                side,
                t * sign,
            )
    return total


# --------------------------------------------------------------------------------------
# Boxes, columns
# --------------------------------------------------------------------------------------


def _box(
    b: _Builder,
    centre: Vec,
    along: Vec,
    half_l: float,
    half_w: float,
    z0: float,
    z1: float,
    look: int,
    *,
    bottom: bool = False,
    surface: Surface = Surface.BUILDING,
) -> None:
    """An upright box: ``half_l`` along ``along`` (unit 2D), ``half_w`` across."""
    t = np.array([along[0], along[1], 0.0])
    n = np.array([along[1], -along[0], 0.0])
    c = np.array([centre[0], centre[1], 0.0])
    corners = [
        c - t * half_l - n * half_w,
        c + t * half_l - n * half_w,
        c + t * half_l + n * half_w,
        c - t * half_l + n * half_w,
    ]
    tile = b.tile_of(float(centre[0]), float(centre[1]))
    hgt = z1 - z0
    lo = [p + np.array([0.0, 0.0, z0]) for p in corners]
    hi = [p + np.array([0.0, 0.0, z1]) for p in corners]
    perim = 0.0
    for i in range(4):
        j = (i + 1) % 4
        edge = corners[j] - corners[i]
        length = float(np.linalg.norm(edge))
        out = np.cross(edge, np.array([0.0, 0.0, 1.0]))
        b.quad(
            tile,
            np.array([lo[i], lo[j], hi[j], hi[i]]),
            np.array([[perim, hgt], [perim + length, hgt], [perim + length, 0.0], [perim, 0.0]]),
            look,
            -out,
            collide=surface,
        )
        perim += length
    b.quad(
        tile,
        np.array(hi),
        np.array([[0, 0], [2 * half_l, 0], [2 * half_l, 2 * half_w], [0, 2 * half_w]], dtype=float),
        look,
        (0, 0, 1),
        collide=surface,
    )
    if bottom:
        b.quad(
            tile,
            np.array(lo),
            np.array(
                [[0, 0], [2 * half_l, 0], [2 * half_l, 2 * half_w], [0, 2 * half_w]], dtype=float
            ),
            look,
            (0, 0, -1),
            collide=surface,
        )


def _column(
    b: _Builder, x: float, y: float, radius: float, z0: float, z1: float, look: int, sides: int = 8
) -> None:
    tile = b.tile_of(x, y)
    hgt = z1 - z0
    ang = (np.arange(sides) + 0.5) * 2 * math.pi / sides
    ring = np.column_stack([x + radius * np.cos(ang), y + radius * np.sin(ang)])
    step = 2 * math.pi * radius / sides
    for i in range(sides):
        j = (i + 1) % sides
        a, c = ring[i], ring[j]
        out = np.array([(a[0] + c[0]) / 2 - x, (a[1] + c[1]) / 2 - y, 0.0])
        b.quad(
            tile,
            np.array([[a[0], a[1], z0], [c[0], c[1], z0], [c[0], c[1], z1], [a[0], a[1], z1]]),
            np.array(
                [[i * step, hgt], [(i + 1) * step, hgt], [(i + 1) * step, 0.0], [i * step, 0.0]]
            ),
            look,
            out,
        )


# --------------------------------------------------------------------------------------
# Obstacles beneath (piers keep clear)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Obstacles:
    xy: F64
    z: F64
    half: F64
    owner: NDArray[np.int64]
    names: tuple[str, ...]
    bin_m: float = 10.0
    bins: Mapping[tuple[int, int], NDArray[np.int64]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.bins or self.xy.shape[0] == 0:
            return
        keys = np.floor(self.xy / self.bin_m).astype(np.int64)
        order = np.lexsort((keys[:, 1], keys[:, 0]))
        sk = keys[order]
        cut = np.flatnonzero(np.any(np.diff(sk, axis=0) != 0, axis=1)) + 1
        bins: dict[tuple[int, int], NDArray[np.int64]] = {}
        for part in np.split(order, cut):
            k = keys[part[0]]
            bins[(int(k[0]), int(k[1]))] = part
        object.__setattr__(self, "bins", bins)

    @staticmethod
    def build(items: Sequence[tuple[str, F64, F64, float]], step: float = 1.0) -> _Obstacles:
        """``items``: (id, xy (n, 2), z (n,), half width) polylines."""
        xs: list[F64] = []
        zs: list[F64] = []
        hs: list[F64] = []
        os_: list[NDArray[np.int64]] = []
        for k, (_, xy, z, half) in enumerate(items):
            if xy.shape[0] < 2:
                continue
            d = np.hypot(*np.diff(xy, axis=0).T)
            s = np.concatenate([[0.0], np.cumsum(d)])
            st = np.arange(0.0, float(s[-1]) + step * 0.5, step)
            st = np.minimum(st, float(s[-1]))
            xs.append(np.column_stack([np.interp(st, s, xy[:, 0]), np.interp(st, s, xy[:, 1])]))
            zs.append(np.interp(st, s, z))
            hs.append(np.full(st.shape[0], half))
            os_.append(np.full(st.shape[0], k, dtype=np.int64))
        if not xs:
            return _Obstacles(np.zeros((0, 2)), np.zeros(0), np.zeros(0), np.zeros(0, np.int64), ())
        return _Obstacles(
            np.concatenate(xs),
            np.concatenate(zs),
            np.concatenate(hs),
            np.concatenate(os_),
            tuple(i[0] for i in items),
        )

    def blocked(
        self, x: float, y: float, radius: float, below: float, skip: frozenset[str]
    ) -> bool:
        """Whether a disc of ``radius`` at (x, y) comes within an obstacle's half width
        plus nothing more (callers add the clearance to ``radius``) of an obstacle whose
        surface lies under ``below``."""
        if self.xy.shape[0] == 0:
            return False
        reach = radius + float(self.half.max()) + 1.0
        c0, c1 = math.floor((x - reach) / self.bin_m), math.floor((x + reach) / self.bin_m)
        r0, r1 = math.floor((y - reach) / self.bin_m), math.floor((y + reach) / self.bin_m)
        parts = [
            self.bins[(c, r)]
            for c in range(c0, c1 + 1)
            for r in range(r0, r1 + 1)
            if (c, r) in self.bins
        ]
        if not parts:
            return False
        idx = np.concatenate(parts)
        d = np.hypot(self.xy[idx, 0] - x, self.xy[idx, 1] - y)
        hit = (d < radius + self.half[idx]) & (self.z[idx] < below)
        if skip:
            hit &= np.array([self.names[o] not in skip for o in self.owner[idx]], dtype=bool)
        return bool(hit.any())


# --------------------------------------------------------------------------------------
# Spans: a deck centreline with heights and width
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Span:
    """One deck to support: a centreline (top surface heights), its full width (deck
    plus parapets), and which of its ends stand on an abutment."""

    id: str
    xy: F64
    z_top: F64
    width_m: float
    depth_m: float
    group: str
    end_start: bool
    end_end: bool
    skip: frozenset[str] = frozenset()
    """Obstacle ids that are this deck itself (or its approaches)."""


def _stations(xy: F64) -> F64:
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])


def _frame(xy: F64, s_all: F64, s: float) -> tuple[F64, F64]:
    p = np.array([np.interp(s, s_all, xy[:, 0]), np.interp(s, s_all, xy[:, 1])])
    a, c = max(s - 1.0, 0.0), min(s + 1.0, float(s_all[-1]))
    t = np.array(
        [
            np.interp(c, s_all, xy[:, 0]) - np.interp(a, s_all, xy[:, 0]),
            np.interp(c, s_all, xy[:, 1]) - np.interp(a, s_all, xy[:, 1]),
        ]
    )
    norm = float(np.hypot(*t))
    out_t: F64 = t / norm if norm > 1e-9 else np.array([1.0, 0.0])
    return p, out_t


def _support(
    b: _Builder,
    span: Span,
    style: StructureStyle,
    ground: _Ground,
    obstacles: _Obstacles,
    road_clear: _Clear | None = None,
) -> tuple[list[Pier], int, list[StructureNote]]:
    """Piers and abutments under one span. With ``road_clear``, no abutment where its wall
    would stand in a driven surface (a road passing under the deck's end, PT-1)."""
    s_all = _stations(span.xy)
    length = float(s_all[-1])
    piers: list[Pier] = []
    notes: list[StructureNote] = []
    abut = 0
    concrete = LOOK_INDEX["concrete"]
    half_w = span.width_m / 2

    def soffit(s: float) -> float:
        return float(np.interp(s, s_all, span.z_top)) - span.depth_m

    def bent_points(s: float) -> tuple[F64, F64, F64, list[float]]:
        p, t = _frame(span.xy, s_all, s)
        n = np.array([t[1], -t[0]])
        count = max(1, int((span.width_m - 1.0) // style.column_spacing_m) + 1)
        if count == 1:
            cols = [0.0]
        else:
            reach = half_w - max(style.column_m, 1.5)
            cols = list(np.linspace(-reach, reach, count))
        return p, t, n, cols

    def clear(s: float) -> bool:
        if s < style.end_clear_m or s > length - style.end_clear_m:
            return False
        p, _, n, _ = bent_points(s)
        top = soffit(s)
        across = np.arange(-half_w, half_w + 0.01, 1.0)
        pts = p[None, :] + across[:, None] * n[None, :]
        g = ground.at(pts[:, 0], pts[:, 1])
        if float(top - g.max()) < style.min_height_m:
            return False
        radius = style.cap_width_m / 2 + style.clear_m
        below = top - 1.0
        return not any(
            obstacles.blocked(float(q[0]), float(q[1]), radius, below, span.skip) for q in pts
        )

    # Ideal stations, then the nearest clear one within a third of a span.
    target = style.span(span.group)
    n_spans = max(1, math.ceil(length / target))
    chosen: list[float] = []
    if n_spans > 1:
        step = length / n_spans
        for k in range(1, n_spans):
            ideal = k * step
            found = None
            for dk in np.arange(0.0, step / 3 + 0.01, 1.0):
                for cand in (ideal - dk, ideal + dk) if dk else (ideal,):
                    if clear(float(cand)) and (not chosen or cand - chosen[-1] >= 8.0):
                        found = float(cand)
                        break
                if found is not None:
                    break
            if found is not None:
                chosen.append(found)
    # Spans left too long: add piers in them where any station is clear.
    edges = [0.0, *chosen, length]
    extra: list[float] = []
    for a, c in itertools.pairwise(edges):
        if c - a <= style.max_span_m:
            continue
        need = math.ceil((c - a) / style.max_span_m) - 1
        for k in range(1, need + 1):
            ideal = a + k * (c - a) / (need + 1)
            for dk in np.arange(0.0, (c - a) / (need + 1) / 2, 1.0):
                pick = next((v for v in (ideal - dk, ideal + dk) if clear(float(v))), None)
                if pick is not None:
                    extra.append(float(pick))
                    break
    chosen = sorted(set(chosen + extra))
    # What stays too long (a long span over a road or a river with no room for a pier)
    # is reported, unless the deck sits low over the ground (no pier is needed there).
    edges = [0.0, *chosen, length]
    for a, c in itertools.pairwise(edges):
        if c - a > style.max_span_m:
            mid = (a + c) / 2
            p, _ = _frame(span.xy, s_all, mid)
            if (
                soffit(mid) - float(ground.at(np.array([p[0]]), np.array([p[1]]))[0])
                >= style.min_height_m
            ):
                notes.append(
                    StructureNote(
                        "long_span",
                        (span.id,),
                        float(p[0]),
                        float(p[1]),
                        {"span_m": round(c - a, 1)},
                    )
                )
    for s in chosen:
        p, t, n, cols = bent_points(s)
        top = soffit(s)
        cap_bottom = top - style.cap_depth_m
        b.part = PARTS.index("pier")
        _box(b, p, t, style.cap_width_m / 2, half_w - 0.2, cap_bottom, top, concrete, bottom=True)
        radius = style.column_m / 2
        if len(cols) == 1:
            radius = max(radius, 0.75)
        feet = []
        for off in cols:
            q = p + n * off
            disc = np.array(
                [[q[0] + dx, q[1] + dy] for dx in (-radius, radius) for dy in (-radius, radius)]
            )
            foot = float(ground.at(disc[:, 0], disc[:, 1]).min()) - 0.5
            feet.append(foot)
            _column(b, float(q[0]), float(q[1]), radius, foot, cap_bottom + 0.05, concrete)
        piers.append(Pier(span.id, float(p[0]), float(p[1]), cap_bottom, min(feet), len(cols)))
    # Abutments: a wall across the deck at each end that stands over the ground.
    for at_end, flag in ((0.0, span.end_start), (length, span.end_end)):
        if not flag:
            continue
        inward = 1.0 if at_end == 0.0 else -1.0
        s_mid = at_end + inward * style.abutment_m / 2
        if not 0.0 <= s_mid <= length:
            continue
        p, t = _frame(span.xy, s_all, s_mid)
        n = np.array([t[1], -t[0]])
        top = soffit(s_mid)
        across = np.linspace(-half_w, half_w, 9)
        pts = p[None, :] + across[:, None] * n[None, :]
        g = ground.at(pts[:, 0], pts[:, 1])
        if top - float(g.min()) < style.abutment_min_m:
            continue
        if road_clear is not None:
            wall_at = np.concatenate(
                [pts + t * d for d in (-style.abutment_m / 2, 0.0, style.abutment_m / 2)]
            )
            k = wall_at.shape[0]
            if railclear.inside(
                road_clear.sampler,
                wall_at[:, 0],
                wall_at[:, 1],
                np.full(k, top - railclear.RISE_M),
                np.full(k, float(g.min()) - 0.5),
            ).any():
                continue
        b.part = PARTS.index("abutment")
        _box(b, p, t, style.abutment_m / 2, half_w, float(g.min()) - 0.5, top + 0.02, concrete)
        abut += 1
    return piers, abut, notes


@dataclass(frozen=True)
class _Ground:
    heights: NDArray[np.floating]
    spec: GridSpec

    def at(self, x: F64, y: F64) -> F64:
        return sample_triangles(
            self.heights,
            self.spec,
            np.asarray(x, dtype=np.float64),
            np.asarray(y, dtype=np.float64),
        )


# --------------------------------------------------------------------------------------
# Road decks: spans and approaches from the graph
# --------------------------------------------------------------------------------------


def _group(edge: RoadEdge) -> str:
    from saearth.generate.roadlook import group_of

    return group_of(edge)


def _deck_spans(
    graph: RoadGraph, grade: GradeResult, style: StructureStyle, lift: float
) -> list[Span]:
    """One span per bridge edge with a profile. An end is an abutment when another
    vehicle edge at that node is not a bridge (the deck meets the approach there)."""
    at_node: dict[str, list[RoadEdge]] = {}
    for e in graph.edges:
        if e.for_vehicles and e.id in grade.profiles:
            at_node.setdefault(e.start, []).append(e)
            at_node.setdefault(e.end, []).append(e)
    spans: list[Span] = []
    for e in graph.edges:
        if not (e.bridge and e.for_vehicles and e.id in grade.profiles):
            continue
        prof = grade.profiles[e.id]
        if prof.kind == "tunnel" or prof.xy.shape[0] < 2:
            continue

        def abut(node: str, eid: str = e.id) -> bool:
            others = [o for o in at_node.get(node, ()) if o.id != eid]
            return any(not o.bridge for o in others) or not others

        group = _group(e)
        par = style.parapet(group)
        width = e.width_m + 2 * (par.width_m if par.kind != "none" else 0.0)
        skip = frozenset(o.id for o in at_node.get(e.start, []) + at_node.get(e.end, [])) | {e.id}
        spans.append(
            Span(
                e.id,
                prof.xy.astype(np.float64),
                prof.z.astype(np.float64) + lift,
                width,
                DECK_DEPTH_M,
                group,
                abut(e.start),
                abut(e.end),
                frozenset(skip),
            )
        )
    return spans


def _road_obstacles(
    graph: RoadGraph, grade: GradeResult, ground: _Ground, near: tuple[float, float, float, float]
) -> list[tuple[str, F64, F64, float]]:
    x0, y0, x1, y1 = near
    out: list[tuple[str, F64, F64, float]] = []
    for e in graph.edges:
        pts = np.asarray(e.points, dtype=np.float64)
        if (
            pts[:, 0].max() < x0
            or pts[:, 0].min() > x1
            or pts[:, 1].max() < y0
            or pts[:, 1].min() > y1
        ):
            continue
        prof = grade.profiles.get(e.id)
        if prof is not None and prof.kind != "tunnel":
            out.append((e.id, prof.xy.astype(np.float64), prof.z.astype(np.float64), e.width_m / 2))
        elif not e.for_vehicles and not e.bridge:
            out.append((e.id, pts, ground.at(pts[:, 0], pts[:, 1]), e.width_m / 2))
    return out


# --------------------------------------------------------------------------------------
# Guardrails beside the ground road
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Carriageways:
    """Divided carriageways sampled every 2 m: position, travel direction, half width."""

    xy: F64
    t: F64
    half: F64

    @staticmethod
    def build(graph: RoadGraph, grade: GradeResult, groups: frozenset[str]) -> _Carriageways:
        xs: list[F64] = []
        ts: list[F64] = []
        hs: list[F64] = []
        for e in graph.edges:
            if not (e.oneway and e.for_vehicles and _group(e) in groups and e.id in grade.profiles):
                continue
            if e.highway.endswith("_link"):
                continue
            p = grade.profiles[e.id]
            if p.xy.shape[0] < 2:
                continue
            d = np.gradient(p.xy, axis=0)
            nd = np.hypot(d[:, 0], d[:, 1])
            nd[nd == 0] = 1.0
            xs.append(p.xy)
            ts.append(d / nd[:, None])
            hs.append(np.full(p.xy.shape[0], e.width_m / 2))
        if not xs:
            return _Carriageways(np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0))
        return _Carriageways(np.concatenate(xs), np.concatenate(ts), np.concatenate(hs))

    def median_side(self, m: F64, n: F64, max_gap: float) -> bool:
        """Whether an opposite carriageway lies outward of the edge point ``m`` (outward
        normal ``n``) with a gap of at most ``max_gap`` between the edges."""
        if self.xy.shape[0] == 0:
            return False
        reach = max_gap + 30.0
        near = np.flatnonzero(
            (np.abs(self.xy[:, 0] - m[0]) < reach) & (np.abs(self.xy[:, 1] - m[1]) < reach)
        )
        if near.size == 0:
            return False
        d = np.hypot(self.xy[near, 0] - m[0], self.xy[near, 1] - m[1])
        own = near[int(d.argmin())]
        if float(d.min()) > self.half[own] + 1.5:
            return False
        t_own = self.t[own]
        rel = self.xy[near] - m
        ahead = rel @ n
        lateral = np.abs(rel @ np.array([n[1], -n[0]]))
        opp = (self.t[near] @ t_own) < -0.7
        gap = ahead - self.half[near]
        hit = opp & (gap > 0.0) & (gap <= max_gap) & (lateral < 6.0)
        return bool(hit.any())


def _guardrails(
    b: _Builder,
    meshes: RoadMeshes,
    graph: RoadGraph,
    grade: GradeResult,
    ground: _Ground,
    style: StructureStyle,
    deck_ends: Sequence[tuple[F64, F64, float, float]],
    extent: tuple[float, float],
    surface: SurfaceSampler,
    ground_road: SurfaceSampler | None = None,
    openings: Sequence[F64] = (),
    clear: _Clear | None = None,
) -> tuple[float, dict[str, float]]:
    """Guardrails along the outer edges of the ground road. ``deck_ends``: (point,
    direction away from the deck, height, half width) per deck end. ``openings``: paved
    rings that meet the road and are not road surface (forecourt pads and driveways):
    mouths like a side road (docs/spikes/47). With ``clear``, a run is cut where the
    rail would stand in or too near a driven surface (``_clear_parts``), approach rails
    too; a piece left shorter than ``CUT_MIN_M`` is dropped."""
    plan = _guardrail_plan(
        meshes, graph, grade, ground, style, deck_ends, extent, surface, ground_road
    )
    return _guardrail_draw(b, plan, style, openings, clear)


@dataclass(eq=False)
class _GuardrailPlan:
    """What ``_guardrails`` works out before the paved openings are known: the outline,
    each segment's rule before the mouths are opened (``rule``), the mouths that open
    it (``mouth``, approach rails kept), the median crossovers, and the chains."""

    segs: F64
    nrm: F64
    length: F64
    near_m: float
    rule: NDArray[np.int8]
    mouth: NDArray[np.bool_]
    crossover: NDArray[np.bool_]
    chains: list[NDArray[np.int64]]


def _guardrail_plan(
    meshes: RoadMeshes,
    graph: RoadGraph,
    grade: GradeResult,
    ground: _Ground,
    style: StructureStyle,
    deck_ends: Sequence[tuple[F64, F64, float, float]],
    extent: tuple[float, float],
    surface: SurfaceSampler,
    ground_road: SurfaceSampler | None = None,
) -> _GuardrailPlan | None:
    """The part of ``_guardrails`` that does not depend on the openings (None: no road
    outline)."""
    segs = meshes.road_outline
    if segs.shape[0] == 0:
        return None
    names = meshes.look_names
    looks = meshes.road_outline_looks
    lanes = _Carriageways.build(graph, grade, style.median_groups)
    half_map = min(abs(extent[0]), abs(extent[1]))
    n = segs.shape[0]
    rule = np.zeros(n, dtype=np.int8)  # 0 none, 1 approach, 2 drop, 3 median
    groups = [names[int(k)].split("_", 1)[0] if int(k) < len(names) else "" for k in looks]
    d = segs[:, 1, :2] - segs[:, 0, :2]
    length = np.hypot(d[:, 0], d[:, 1])
    ok = length > 1e-6
    nrm = np.zeros((n, 2))
    nrm[ok] = np.column_stack([d[ok, 1], -d[ok, 0]]) / length[ok, None]
    mid = (segs[:, 0] + segs[:, 1]) / 2
    probe = mid[:, :2] + nrm * style.probe_m
    g_out = ground.at(probe[:, 0], probe[:, 1])
    garr = np.array(groups)
    valid = ok & ~_on_map_edge_all(segs, half_map)
    # Not where another carriageway lies just outside the edge (a gore at a merge or a
    # split, two roads side by side): a rail there would stand in the traffic.
    near_m = style.offset_m + 1.2
    for k in (0.5, 1.0):
        q = mid[:, :2] + nrm * (near_m * k + 0.3)
        top = surface.top(q[:, 0], q[:, 1])
        valid &= ~(np.isfinite(top) & (np.abs(top - mid[:, 2]) < 1.5))
    mouth = _at_mouths(segs, nrm, ground_road if ground_road is not None else surface, near_m)
    approach = np.zeros(n, dtype=bool)
    in_app = np.isin(garr, sorted(style.approach_groups))
    for p, dirn, z, half in deck_ends:
        rel = mid[:, :2] - p
        along = rel @ dirn
        lat = np.abs(rel @ np.array([dirn[1], -dirn[0]]))
        approach |= (
            (along >= -1.0)
            & (along <= style.approach_m)
            & (lat <= half + 2.5)
            & (np.abs(mid[:, 2] - z) < 3.0)
        )
    rule[valid & in_app & approach] = 1
    in_med = valid & (rule == 0) & np.isin(garr, sorted(style.median_groups))
    for i in np.flatnonzero(in_med):
        if lanes.median_side(mid[i, :2], nrm[i], style.median_max_m):
            rule[i] = 3
    drop = (mid[:, 2] - g_out) >= style.drop_m
    rule[valid & (rule == 0) & np.isin(garr, sorted(style.drop_groups)) & drop] = 2
    # Mouths: no drop or median rail across a junction or driveway mouth. An approach
    # rail keeps leading into the parapet (the mouth probe cannot tell a tight ramp's
    # own surface from a side road's).
    mouth &= rule != 1
    # The median crossover at the map edge (turn-round traffic) stays open: no median or
    # drop rail on the median side there.
    edge_dist = half_map - np.maximum(np.abs(mid[:, 0]), np.abs(mid[:, 1]))
    crossover = np.zeros(n, dtype=bool)
    for i in np.flatnonzero(
        valid & (edge_dist < style.median_edge_open_m) & np.isin(garr, sorted(style.median_groups))
    ):
        crossover[i] = lanes.median_side(mid[i, :2], nrm[i], style.median_max_m)
    return _GuardrailPlan(segs, nrm, length, near_m, rule, mouth, crossover, chain_segments(segs))


def _guardrail_draw(
    b: _Builder,
    plan: _GuardrailPlan | None,
    style: StructureStyle,
    openings: Sequence[F64] = (),
    clear: _Clear | None = None,
) -> tuple[float, dict[str, float]]:
    """The guardrails of ``plan`` with the paved ``openings`` opened (``_guardrails``):
    drawn into ``b``; returns the metres drawn and the metres by rule."""
    if plan is None:
        return 0.0, {}
    segs, length, chains = plan.segs, plan.length, plan.chains
    # A forecourt or driveway is never the ramp's own surface: it opens every rail,
    # an approach rail too (docs/spikes/47, report 106).
    mouth = plan.mouth | _at_openings(segs, plan.nrm, openings, plan.near_m)
    rule = plan.rule.copy()
    rule[mouth] = 0
    crossover = plan.crossover
    rule[crossover] = 0
    total = 0.0
    by_rule = {"approach": 0.0, "drop": 0.0, "median": 0.0}
    label = {1: "approach", 2: "drop", 3: "median"}
    look = LOOK_INDEX["guardrail"]
    for chain in chains:
        marks = rule[chain] > 0
        if not marks.any():
            continue
        seg_len = length[chain]
        # fill short gaps, then drop short runs (approach runs are kept)
        k = 0
        m_len = len(chain)
        while k < m_len:
            if marks[k]:
                k += 1
                continue
            j = k
            while j < m_len and not marks[j]:
                j += 1
            if k > 0 and j < m_len and float(seg_len[k:j].sum()) <= style.gap_fill_m:
                marks[k:j] = True
            k = j
        marks &= ~mouth[chain]  # a filled gap never closes a junction or driveway mouth
        marks &= ~crossover[chain]
        k = 0
        while k < m_len:
            if not marks[k]:
                k += 1
                continue
            j = k
            while j < m_len and marks[j]:
                j += 1
            run = chain[k:j]
            run_len = float(seg_len[k:j].sum())
            kinds = rule[run]
            if run_len >= style.min_run_m or (kinds == 1).any():
                pts = np.concatenate([segs[run, 0], segs[run[-1:], 1]])
                off = offsets(pts, False)
                pieces = None
                if clear is not None:
                    pieces = _clear_pieces(
                        pts,
                        off,
                        False,
                        (style.offset_m,),
                        style.guardrail_height_m,
                        style.guardrail_below_m,
                        clear,
                    )
                if pieces is None:
                    total += _rail(b, pts, off, style, look)
                    for r_, v in label.items():
                        by_rule[v] += float(seg_len[k:j][kinds == r_].sum())
                else:
                    for piece in pieces:
                        p_len = [float(seg_len[k + si]) * (t1 - t0) for si, t0, t1 in piece]
                        if sum(p_len) < CUT_MIN_M:
                            continue
                        r_pts, r_off = _run_line(pts, off, piece)
                        total += _rail(b, r_pts, r_off, style, look)
                        for (si, _, _), part_len in zip(piece, p_len, strict=True):
                            if int(kinds[si]) in label:
                                by_rule[label[int(kinds[si])]] += part_len
            k = j
    return total, {k: round(v, 1) for k, v in by_rule.items()}


MOUTH_CLEAR_M = 4.0
"""Own choice: a guardrail ends at least this far (along the road edge) from where
another road surface (a side street, a driveway, a car park aisle) meets the edge, so
it never stands across or into a junction or driveway mouth."""
MOUTH_DZ_M = 4.0
"""Another road surface within this height of the edge counts as a mouth (a steep
driveway still meets the road at its edge)."""


def _at_mouths(segs: F64, nrm: F64, surface: SurfaceSampler, near_m: float) -> NDArray[np.bool_]:
    """Outer road edge segments within ``MOUTH_CLEAR_M`` along the edge of a place where
    another road surface lies just outside it: the edge points shifted along the edge
    by up to that distance (and the segment ends), then out by ``near_m``."""
    n = segs.shape[0]
    out = np.zeros(n, dtype=bool)
    if n == 0:
        return out
    tang = np.column_stack([-nrm[:, 1], nrm[:, 0]])
    mid = (segs[:, 0] + segs[:, 1]) / 2
    half = np.hypot(*(segs[:, 1, :2] - segs[:, 0, :2]).T) / 2
    for shift in (-1.0, -0.5, 0.0, 0.5, 1.0):
        along = shift * (half + MOUTH_CLEAR_M)
        for k in (0.5, 1.0):
            q = mid[:, :2] + tang * along[:, None] + nrm * (near_m * k + 0.3)
            top = surface.top(q[:, 0], q[:, 1])
            out |= np.isfinite(top) & (np.abs(top - mid[:, 2]) < MOUTH_DZ_M)
    return out


def _at_openings(segs: F64, nrm: F64, rings: Sequence[F64], near_m: float) -> NDArray[np.bool_]:
    """As ``_at_mouths`` for paved rings that are not road surface: an edge segment
    whose probe points (along the edge by up to ``MOUTH_CLEAR_M``, out by ``near_m``)
    fall in a ring."""
    from saearth.model.buildings import points_in_rings

    n = segs.shape[0]
    out = np.zeros(n, dtype=bool)
    rings = [np.asarray(r, dtype=np.float64)[:, :2] for r in rings if len(r) >= 3]
    if n == 0 or not rings:
        return out
    lo = np.min([r.min(axis=0) for r in rings], axis=0) - (near_m + MOUTH_CLEAR_M + 50.0)
    hi = np.max([r.max(axis=0) for r in rings], axis=0) + (near_m + MOUTH_CLEAR_M + 50.0)
    mid = (segs[:, 0] + segs[:, 1]) / 2
    cand = np.flatnonzero(np.all((mid[:, :2] >= lo) & (mid[:, :2] <= hi), axis=1))
    if cand.size == 0:
        return out
    tang = np.column_stack([-nrm[cand, 1], nrm[cand, 0]])
    half = np.hypot(*(segs[cand, 1, :2] - segs[cand, 0, :2]).T) / 2
    # Each ring's box: a point outside it (by more than rounding) crosses an even number
    # of the ring's edges or none, so the ring leaves its parity as it was; the parity of
    # the points in the box is the one ``points_in_rings`` works out ring by ring.
    # A ring with a value that is not finite is tested against every point.
    boxes = [
        (r.min(axis=0) - _RING_BOX_M, r.max(axis=0) + _RING_BOX_M)
        if np.isfinite(r).all()
        else (np.full(2, -np.inf), np.full(2, np.inf))
        for r in rings
    ]
    for shift in (-1.0, -0.5, 0.0, 0.5, 1.0):
        along = shift * (half + MOUTH_CLEAR_M)
        for k in (0.5, 1.0):
            q = mid[cand, :2] + tang * along[:, None] + nrm[cand] * (near_m * k + 0.3)
            inside = np.zeros(q.shape[0], dtype=bool)
            for ring, (lo_r, hi_r) in zip(rings, boxes, strict=True):
                sel = np.flatnonzero(
                    (q[:, 0] >= lo_r[0])
                    & (q[:, 0] <= hi_r[0])
                    & (q[:, 1] >= lo_r[1])
                    & (q[:, 1] <= hi_r[1])
                )
                if sel.size:
                    inside[sel] ^= points_in_rings(q[sel, 0], q[sel, 1], [ring])
            out[cand] |= inside
    return out


_RING_BOX_M = 1e-6
"""Rounding margin of the ring boxes in ``_at_openings``."""


def _road_sampler(meshes: RoadMeshes, *, decks: bool = True) -> SurfaceSampler:
    """The drawn carriageways and (with ``decks``) decks, no verges or retaining faces,
    for "is there a road here" questions. Junction and driveway mouths are found on the
    ground road only: an approach rail leads into the deck's parapet."""
    from saearth.generate.roadlook import SKIRT_LOOK, VERGE_LOOK
    from saearth.generate.roadride import surface_sampler

    names = meshes.look_names
    skip = {i for i, n in enumerate(names) if n in (SKIRT_LOOK, VERGE_LOOK)}
    blocks: list[F64] = []
    for part in (*meshes.tiles.values(), *(meshes.decks.values() if decks else ())):
        tri = part.positions[part.triangles]
        looks = part.face_looks()
        keep = np.array([int(k) not in skip for k in looks], dtype=bool)
        if keep.any():
            blocks.append(tri[keep])
    return surface_sampler(blocks)


def _rail(b: _Builder, pts: F64, off: F64, style: StructureStyle, look: int) -> float:
    """A guardrail strip ``offset_m`` outside the edge: drawn on both sides, one
    collision face."""
    z = np.array([0.0, 0.0, 1.0])
    o = np.column_stack([off * style.offset_m, np.zeros(off.shape[0])])
    base = pts + o
    s = _stations(pts[:, :2])
    total = 0.0
    hgt = style.guardrail_height_m + style.guardrail_below_m
    for i in range(pts.shape[0] - 1):
        p, q = base[i], base[i + 1]
        seg = q[:2] - p[:2]
        length = float(np.hypot(*seg))
        if length < 1e-4:
            continue
        nrm = np.array([seg[1], -seg[0], 0.0]) / length
        mid = (p + q) / 2
        tile = b.tile_of(float(mid[0]), float(mid[1]))
        lo_p, lo_q = p - z * style.guardrail_below_m, q - z * style.guardrail_below_m
        hi_p, hi_q = p + z * style.guardrail_height_m, q + z * style.guardrail_height_m
        b.quad(
            tile,
            np.array([lo_p, lo_q, hi_q, hi_p]),
            np.array(
                [
                    [float(s[i]), hgt],
                    [float(s[i + 1]), hgt],
                    [float(s[i + 1]), 0.0],
                    [float(s[i]), 0.0],
                ]
            ),
            look,
            -nrm,
            both_sides=True,
        )
        total += length
    return total


# --------------------------------------------------------------------------------------
# Rail decks
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RailBridge:
    """A railway bed on a bridge: ballast top centre line (metres) and bed width."""

    id: str
    points: tuple[Point3, ...]
    width_m: float


def _rail_deck(
    b: _Builder, bridge: RailBridge, style: StructureStyle, clear: _Clear | None = None
) -> float:
    pts = np.asarray(bridge.points, dtype=np.float64)
    if pts.shape[0] < 2:
        return 0.0
    par = style.parapet("rail")
    half = bridge.width_m / 2 + style.rail_deck_margin_m
    depth = style.rail_deck_depth_m
    top_off = 0.05
    concrete = LOOK_INDEX["concrete"]
    steel = LOOK_INDEX["steel"]
    off = offsets(pts, False)
    zv = np.array([0.0, 0.0, 1.0])
    s = _stations(pts[:, :2])
    for i in range(pts.shape[0] - 1):
        p, q = pts[i] - zv * top_off, pts[i + 1] - zv * top_off
        op = np.array([off[i, 0], off[i, 1], 0.0]) * half
        oq = np.array([off[i + 1, 0], off[i + 1, 1], 0.0]) * half
        seg = q[:2] - p[:2]
        length = float(np.hypot(*seg))
        if length < 1e-4:
            continue
        nrm = np.array([seg[1], -seg[0], 0.0]) / length
        mid = (p + q) / 2
        tile = b.tile_of(float(mid[0]), float(mid[1]))
        ua, ub = float(s[i]), float(s[i + 1])
        lp, lq, rp, rq = p - op, q - oq, p + op, q + oq
        # deck top (collides, drawn under the ballast), sides (girders), underside
        b.quad(
            tile,
            np.array([rp, rq, lq, lp]),
            np.array([[ua, 0], [ub, 0], [ub, 2 * half], [ua, 2 * half]]),
            concrete,
            zv,
            collide=Surface.RAIL,
        )
        for a_, c_, sign in ((rp, rq, 1.0), (lp, lq, -1.0)):
            b.quad(
                tile,
                np.array([a_, c_, c_ - zv * depth, a_ - zv * depth]),
                np.array([[ua, 0], [ub, 0], [ub, depth], [ua, depth]]),
                steel,
                nrm * sign,
            )
        b.quad(
            tile,
            np.array([rp - zv * depth, rq - zv * depth, lq - zv * depth, lp - zv * depth]),
            np.array([[ua, 0], [ub, 0], [ub, 2 * half], [ua, 2 * half]]),
            concrete,
            -zv,
        )
    # steel parapets on both edges (the deck on their left)
    right = pts + np.column_stack([off * half, np.zeros(pts.shape[0])]) - zv * top_off
    left = pts - np.column_stack([off * half, np.zeros(pts.shape[0])]) - zv * top_off
    _parapet(b, right, offsets(right, False), par, depth=0.0, closed=False, clear=clear)
    _parapet(b, left[::-1], offsets(left[::-1], False), par, depth=0.0, closed=False, clear=clear)
    return float(s[-1])


# --------------------------------------------------------------------------------------
# Walkways: footways on bridges
# --------------------------------------------------------------------------------------

WALK_DEPTH_M = 0.5
"""Own choice: the walkway slab's depth at its outer edge."""
ATTACHED_M = 4.0
"""A footway bridge within this of a road deck's parapet runs along it (a sidewalk)."""
FOOT_MIN_RUN_M = 3.0
"""Own choice: a footway bridge that crosses a road deck's surface is a crossing or a
link on that deck, drawn by the deck itself, unless a run of it off the deck at least
this long remains (docs/spikes/54, fault 5: 5 m footways tagged ``bridge=yes`` across
a deck were drawn as free footbridges, their railings a 1.6 m wall across the lanes)."""


def _slab(
    b: _Builder, inner: F64, outer: F64, depth: float, *, surface: Surface = Surface.PAVED
) -> None:
    """A walkway slab between two edge lines (n, 3) with matching points: top (collides
    as ``surface``) and underside ``depth`` lower."""
    zv = np.array([0.0, 0.0, 1.0])
    concrete = LOOK_INDEX["concrete"]
    for i in range(inner.shape[0] - 1):
        a_in, b_in, a_out, b_out = inner[i], inner[i + 1], outer[i], outer[i + 1]
        width = float(np.hypot(*(a_out[:2] - a_in[:2])))
        if width < 0.1:
            continue
        run = float(np.hypot(*(b_in[:2] - a_in[:2])))
        mid = (a_in + b_out) / 2
        tile = b.tile_of(float(mid[0]), float(mid[1]))
        uv = np.array([[0.0, 0.0], [run, 0.0], [run, width], [0.0, width]])
        b.quad(tile, np.array([a_in, b_in, b_out, a_out]), uv, concrete, zv, collide=surface)
        low = np.array([a_in, b_in, b_out, a_out]) - zv * depth
        b.quad(tile, low, uv, concrete, -zv)


def _walkways(
    b: _Builder,
    graph: RoadGraph,
    spans: Sequence[Span],
    style: StructureStyle,
    ground: _Ground,
    clear: _Clear | None = None,
) -> tuple[int, int]:
    """Footway and cycleway bridges: (drawn, left out as crossings on a deck). A
    footway that touches a road deck's surface with no run off it ``FOOT_MIN_RUN_M``
    long is a crossing on the deck and is not drawn. One that runs along a road deck
    (most of its points within ``ATTACHED_M`` of the parapet) is that deck's sidewalk:
    a slab from the parapet's outer face to the footway's outer edge at the deck's height, with a
    railing outside. Path nodes do not use footway bridges (the path compiler leaves
    them out), so this is for the eye and for a player on foot. Any other footbridge
    is drawn straight between the ground at its ends, at least 0.3 m over the ground,
    with railings on both sides."""
    decks = [sp for sp in spans if not sp.id.startswith("rail:")]
    if decks:
        dxy = np.concatenate([sp.xy for sp in decks])
        dz = np.concatenate([sp.z_top for sp in decks])
        dhalf = np.concatenate([np.full(sp.xy.shape[0], sp.width_m / 2) for sp in decks])
    else:
        dxy, dz, dhalf = np.zeros((0, 2)), np.zeros(0), np.zeros(0)
    railing = ParapetStyle("steel", style.parapet("rail").height_m, 0.15)
    built = 0
    crossings = 0
    for e in graph.edges:
        if not e.bridge or e.for_vehicles or e.length < 3.0:
            continue
        pts = np.asarray(e.points, dtype=np.float64)
        s_e = _stations(pts)
        st = np.unique(np.minimum(np.arange(0.0, float(s_e[-1]) + 1.0, 2.0), float(s_e[-1])))
        xy = np.column_stack([np.interp(st, s_e, pts[:, 0]), np.interp(st, s_e, pts[:, 1])])
        half_w = e.width_m / 2
        attached = np.zeros(xy.shape[0], dtype=bool)
        k = np.zeros(xy.shape[0], dtype=np.int64)
        dist = np.zeros(xy.shape[0])
        if dxy.shape[0]:
            d = np.hypot(xy[:, 0, None] - dxy[None, :, 0], xy[:, 1, None] - dxy[None, :, 1])
            k = d.argmin(axis=1)
            dist = d[np.arange(xy.shape[0]), k]
            attached = dist <= dhalf[k] + ATTACHED_M + half_w
        if dxy.shape[0] and _crosses_deck(st, dist < dhalf[k]):
            crossings += 1
            continue
        if attached.mean() >= 0.7:
            sel = np.flatnonzero(attached)
            if sel.size < 2:
                continue
            xy_a, k_a, d_a = xy[sel], k[sel], dist[sel]
            u = (xy_a - dxy[k_a]) / np.maximum(d_a, 1e-6)[:, None]
            top = dz[k_a]
            p_in = np.column_stack([dxy[k_a] + u * dhalf[k_a][:, None], top])
            p_out = np.column_stack([xy_a + u * half_w, top])
            b.part = PARTS.index("walkway")
            _slab(b, p_in, p_out, WALK_DEPTH_M)
            b.part = PARTS.index("railing")
            # The railing on the outer edge, with the walkway on its left.
            seg = np.append(p_out[-1, :2] - p_out[0, :2], 0.0)
            side = float(np.cross(seg, np.append(u.mean(axis=0), 0.0))[2])
            line = p_out if side < 0 else p_out[::-1]
            _parapet(
                b,
                line,
                offsets(line, False),
                railing,
                depth=WALK_DEPTH_M,
                closed=False,
                clear=clear,
            )
            built += 1
            continue
        g = ground.at(xy[:, 0], xy[:, 1])
        frac = st / max(float(st[-1]), 1e-6)
        top = np.maximum(float(g[0]) + (float(g[-1]) - float(g[0])) * frac + 0.3, g + 0.3)
        line = np.column_stack([xy, top])
        off = np.column_stack([offsets(line, False) * half_w, np.zeros(line.shape[0])])
        right, left = line + off, line - off
        b.part = PARTS.index("walkway")
        _slab(b, left, right, WALK_DEPTH_M)
        b.part = PARTS.index("railing")
        rev = left[::-1]
        for line in (right, rev):
            _parapet(
                b,
                line,
                offsets(line, False),
                railing,
                depth=WALK_DEPTH_M,
                closed=False,
                clear=clear,
            )
        built += 1
    return built, crossings


def _crosses_deck(st: F64, on_deck: NDArray[np.bool_]) -> bool:
    """A footway bridge sampled at stations ``st`` (``on_deck``: the station lies inside
    a road deck's width) is a crossing on that deck when it touches the deck and no run
    of it off the deck is ``FOOT_MIN_RUN_M`` long."""
    if not on_deck.any():
        return False
    longest = 0.0
    start: float | None = None
    for i in range(len(st)):
        if not on_deck[i]:
            if start is None:
                start = float(st[i])
            longest = max(longest, float(st[i]) - start)
        else:
            start = None
    return longest < FOOT_MIN_RUN_M


def _lamps(
    graph: RoadGraph, spans: Sequence[Span], style: StructureStyle, right_hand: bool = True
) -> list[Lamp]:
    """Lamps on the parapets of road decks of ``lamp_groups`` at least
    ``lamp_min_length_m`` long, every ``lamp_spacing_m``, sides alternating (a divided
    carriageway keeps its lamps on its outer side: the right with right-hand traffic)."""
    if not style.lamp_model:
        return []
    edges = {e.id: e for e in graph.edges}
    out: list[Lamp] = []
    for span in sorted(spans, key=lambda sp: sp.id):
        e = edges.get(span.id)
        if e is None or span.group not in style.lamp_groups:
            continue
        s_all = _stations(span.xy)
        length = float(s_all[-1])
        if length < style.lamp_min_length_m:
            continue
        par = style.parapet(span.group)
        count = max(1, round(length / style.lamp_spacing_m))
        step = length / count
        for k in range(count):
            s = (k + 0.5) * step
            p, t = _frame(span.xy, s_all, s)
            outer = 1.0 if right_hand else -1.0
            side = outer if e.divided else (1.0 if k % 2 == 0 else -1.0)
            n = np.array([t[1], -t[0]]) * side
            reach = span.width_m / 2 - par.width_m / 2
            q = p + n * reach
            z = float(np.interp(s, s_all, span.z_top)) + par.height_m
            heading = math.degrees(math.atan2(float(n[1]), float(n[0]))) % 360.0
            out.append(Lamp(span.id, float(q[0]), float(q[1]), z, round(heading, 2)))
    return out


def _clear_lamps(
    lamps: Sequence[Lamp], spans: Sequence[Span], style: StructureStyle, clear: _Clear
) -> list[Lamp]:
    """The lamps whose foot (on the parapet's line) keeps the rule as the parapet does:
    where the parapet was left out for a road, its lamp goes too."""
    group = {sp.id: sp.group for sp in spans}
    xy = np.array([[lp.x, lp.y] for lp in lamps])
    rad = np.radians([lp.heading_deg for lp in lamps])
    inward = -np.column_stack([np.cos(rad), np.sin(rad)])
    h = np.array([style.parapet(group.get(lp.bridge, "default")).height_m for lp in lamps])
    z = np.array([lp.z for lp in lamps])
    bad = railclear.blocked(
        clear.sampler,
        xy,
        z,
        z - h - DECK_DEPTH_M,
        inward,
        clear_m=clear.clear_m,
        ground=clear.ground,
        base=z - h,
    )
    return [lp for lp, b_ in zip(lamps, bad, strict=True) if not b_]


# --------------------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------------------


@dataclass(eq=False)
class StructureReuse:
    """What a ``build_structures`` call keeps for a later call on the same road surface
    that differs only in its ``openings`` (the guardrails opened at forecourts): the
    structures it made, how many of each tile's triangles came before the guardrails,
    and the guardrail plan (``_GuardrailPlan``), which does not depend on the openings.
    The later call draws only the guardrails and portal walls again, after the same
    triangles in the same order, so its structures are those a full call makes.

    ``inputs`` are the call's arguments (all but ``openings``); a call with other
    objects or values makes everything again. The road sampler for keeping clear of the
    carriageways is kept in this process only, not pickled."""

    inputs: tuple[Any, ...] | None = None
    structures: Structures | None = None
    render_before: dict[int, int] = field(default_factory=dict)
    coll_before: dict[int, int] = field(default_factory=dict)
    plan: _GuardrailPlan | None = None
    _clear: _Clear | None = None

    def __getstate__(self) -> dict[str, Any]:
        state = dict(self.__dict__)
        state["_clear"] = None
        return state

    def matches(self, inputs: tuple[Any, ...]) -> bool:
        """The same arguments: the same objects, and equal values."""
        if self.inputs is None or self.structures is None or len(inputs) != len(self.inputs):
            return False
        for a, b in zip(inputs, self.inputs, strict=True):
            if a is b:
                continue
            if isinstance(a, (bool, int, float, str, tuple)) and type(a) is type(b) and a == b:
                continue
            return False
        return True


def _seeded(reuse: StructureReuse, extent: tuple[float, float], tile_m: float) -> _Builder:
    """A builder holding the triangles the kept call made before its guardrails, each
    tile's in its order."""
    st = reuse.structures
    assert st is not None
    b = _Builder(extent, tile_m)
    for key, count in reuse.render_before.items():
        tile = st.tiles[key]
        b.render[key] = (
            [tile.positions[: 3 * count]],
            [tile.uvs[: 3 * count]],
            tile.face_looks[:count].tolist(),
        )
        b.parts[key] = st.face_parts[key][:count].tolist()
    for key, count in reuse.coll_before.items():
        ctile = st.collision[key]
        b.coll[key] = ([ctile.positions[: 3 * count]], ctile.surfaces[:count].tolist())
    return b


def build_structures(
    graph: RoadGraph,
    grade: GradeResult,
    meshes: RoadMeshes,
    *,
    style: StructureStyle = DEFAULT_STYLE,
    rail_bridges: Sequence[RailBridge] = (),
    rail_beds: Sequence[tuple[str, Sequence[Point3], float]] = (),
    lift: float = LIFT_M,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    tile_m: float = TILE_M,
    guardrails: bool = True,
    right_hand: bool = True,
    openings: Sequence[F64] = (),
    rail_portals: Sequence[PortalLike] = (),
    reuse: StructureReuse | None = None,
) -> Structures:
    """Parapets, piers, abutments, rail decks and guardrails (module notes).

    ``grade`` must carry the final ground (``heights``, ``spacing``, ``origin``): the
    one the road surface was built on. ``rail_beds`` are every railway bed (id, ballast
    top points, width) as obstacles beneath decks; ``rail_bridges`` the beds on
    bridges, which get a deck. ``right_hand``: the traffic side (where a divided
    carriageway's lamps stand). ``rail_portals`` get a headwall each
    (``_portal_walls``).

    ``reuse``: an empty ``StructureReuse`` is filled by this call; one filled by an
    earlier call with the same arguments but ``openings`` makes only the guardrails and
    portal walls again (the same structures as a full call).
    """
    inputs = (
        graph,
        grade,
        meshes,
        style,
        rail_bridges,
        rail_beds,
        lift,
        extent,
        tile_m,
        guardrails,
        right_hand,
        rail_portals,
    )
    h = np.asarray(grade.heights, dtype=np.float64)
    spec = GridSpec(grade.spacing, grade.origin[0], grade.origin[1], h.shape[0], h.shape[1])
    ground = _Ground(h, spec)
    if reuse is not None and reuse.matches(inputs):
        return _rebuilt(reuse, ground, style, extent, tile_m, guardrails, openings, rail_portals)
    b = _Builder(extent, tile_m)
    half_map = min(abs(extent[0]), abs(extent[1]))
    # Nothing along a road edge stands in or too near a driven surface (PT-1).
    driven = _road_sampler(meshes)
    clear = _Clear(driven, style.road_clear_m, ground.at) if style.road_clear_m > 0 else None

    # Parapets on the outer deck edges.
    b.part = PARTS.index("parapet")
    parapet_m = 0.0
    segs = meshes.deck_outline
    names = meshes.look_names
    if segs.shape[0]:
        keep = ~_on_map_edge_all(segs, half_map)
        segs = segs[keep]
        seg_looks = meshes.deck_outline_looks[keep]
        for chain in chain_segments(segs):
            pts, closed = _polyline(segs, chain)
            k = int(seg_looks[chain[0]])
            group = names[k].split("_", 1)[0] if k < len(names) else "default"
            par = style.parapet(group)
            parapet_m += _parapet(
                b, pts, offsets(pts, closed), par, depth=DECK_DEPTH_M, closed=closed, clear=clear
            )

    # Piers and abutments under road decks and rail decks.
    spans = _deck_spans(graph, grade, style, lift)
    for rb in rail_bridges:
        pts = np.asarray(rb.points, dtype=np.float64)
        if pts.shape[0] < 2:
            continue
        par = style.parapet("rail")
        spans.append(
            Span(
                f"rail:{rb.id}",
                pts[:, :2],
                pts[:, 2] - 0.05,
                rb.width_m + 2 * style.rail_deck_margin_m + 2 * par.width_m,
                style.rail_deck_depth_m,
                "rail",
                True,
                True,
                frozenset({f"rail:{rb.id}"}),
            )
        )
    piers: list[Pier] = []
    notes: list[StructureNote] = []
    abutments = 0
    if spans:
        allxy = np.concatenate([s.xy for s in spans])
        box = (
            float(allxy[:, 0].min()) - 60.0,
            float(allxy[:, 1].min()) - 60.0,
            float(allxy[:, 0].max()) + 60.0,
            float(allxy[:, 1].max()) + 60.0,
        )
        items = _road_obstacles(graph, grade, ground, box)
        for bed_id, bed_pts, bed_w in rail_beds:
            arr = np.asarray(bed_pts, dtype=np.float64)
            if arr.shape[0] >= 2:
                items.append((f"rail:{bed_id}", arr[:, :2], arr[:, 2], bed_w / 2 + 1.0))
        obstacles = _Obstacles.build(items)
        for span in sorted(spans, key=lambda sp: sp.id):
            p_, a_, n_ = _support(b, span, style, ground, obstacles, clear)
            piers += p_
            abutments += a_
            notes += n_

    lamps = _lamps(graph, spans, style, right_hand)
    if clear is not None and lamps:
        lamps = _clear_lamps(lamps, spans, style, clear)

    # Footway bridges: sidewalks along road decks, small footbridges.
    walkways, deck_crossings = _walkways(b, graph, spans, style, ground, clear)

    # Rail decks.
    rail_decks = 0
    for rb in sorted(rail_bridges, key=lambda r: r.id):
        b.part = PARTS.index("rail_deck")
        if _rail_deck(b, rb, style, clear) > 0:
            rail_decks += 1

    if reuse is not None:
        # What the guardrails are drawn after (``StructureReuse``).
        reuse.render_before = {k: sum(a.shape[0] for a in v[0]) // 3 for k, v in b.render.items()}
        reuse.coll_before = {k: sum(a.shape[0] for a in v[0]) // 3 for k, v in b.coll.items()}
    # Guardrails.
    guard_m = 0.0
    by_rule: dict[str, float] = {}
    plan = None
    if guardrails:
        ends: list[tuple[F64, F64, float, float]] = []
        for span in spans:
            if span.id.startswith("rail:"):
                continue
            for flag, k, k2 in ((span.end_start, 0, 1), (span.end_end, -1, -2)):
                if not flag:
                    continue
                p = span.xy[k]
                dirn = p - span.xy[k2]
                nd = float(np.hypot(*dirn))
                if nd < 1e-9:
                    continue
                ends.append((p, dirn / nd, float(span.z_top[k]), span.width_m / 2))
        b.part = PARTS.index("guardrail")
        plan = _guardrail_plan(
            meshes,
            graph,
            grade,
            ground,
            style,
            ends,
            extent,
            driven,
            _road_sampler(meshes, decks=False),
        )
        guard_m, by_rule = _guardrail_draw(b, plan, style, openings, clear)

    b.part = PARTS.index("portal")
    _portal_walls(b, rail_portals, ground)

    tiles, coll = b.finish()
    out = Structures(
        tiles=tiles,
        collision=coll,
        look_names=ROLES,
        looks=dict(style.looks),
        piers=tuple(piers),
        abutments=abutments,
        parapet_m=round(parapet_m, 1),
        guardrail_m=round(guard_m, 1),
        guardrail_by_rule=by_rule,
        rail_decks=rail_decks,
        walkways=walkways,
        deck_crossings=deck_crossings,
        lamps=tuple(lamps),
        lamp_model=style.lamp_model,
        notes=tuple(notes),
        face_parts=b.face_parts(),
    )
    if reuse is not None:
        reuse.inputs = inputs
        reuse.structures = out
        reuse.plan = plan
        reuse._clear = clear
    return out


def _rebuilt(
    reuse: StructureReuse,
    ground: _Ground,
    style: StructureStyle,
    extent: tuple[float, float],
    tile_m: float,
    guardrails: bool,
    openings: Sequence[F64],
    rail_portals: Sequence[PortalLike],
) -> Structures:
    """``build_structures`` again with other ``openings``, from what ``reuse`` kept: the
    triangles before the guardrails as they were, then the guardrails and portal walls
    drawn again, as a full call draws them."""
    st = reuse.structures
    assert st is not None
    meshes = reuse.inputs[2] if reuse.inputs is not None else None
    clear = reuse._clear
    if clear is None and style.road_clear_m > 0 and meshes is not None:
        clear = _Clear(_road_sampler(meshes), style.road_clear_m, ground.at)
    b = _seeded(reuse, extent, tile_m)
    guard_m = 0.0
    by_rule: dict[str, float] = {}
    if guardrails:
        b.part = PARTS.index("guardrail")
        guard_m, by_rule = _guardrail_draw(b, reuse.plan, style, openings, clear)
    b.part = PARTS.index("portal")
    _portal_walls(b, rail_portals, ground)
    tiles, coll = b.finish()
    return replace(
        st,
        tiles=tiles,
        collision=coll,
        guardrail_m=round(guard_m, 1),
        guardrail_by_rule=by_rule,
        face_parts=b.face_parts(),
    )


# --------------------------------------------------------------------------------------
# Tunnel portals
# --------------------------------------------------------------------------------------

PORTAL_OPENING_H_M = 6.5
"""Opening height above the ballast top (a freight car is about 4.5 m tall; overhead
wires and room above it)."""
PORTAL_OPENING_MARGIN_M = 1.2
"""The opening is this much wider than the bed on each side."""
PORTAL_FRAME_M = 3.0
"""Headwall either side of the opening (own choice)."""
PORTAL_MIN_TOP_M = 8.0
PORTAL_MAX_TOP_M = 20.0
"""The headwall reaches the hill behind it (sampled two grid cells in), at least and at
most this far above the ballast top."""
PORTAL_THICK_M = 1.0
PORTAL_SINK_M = 1.0
"""The headwall reaches this far into the ground."""
PORTAL_CLUSTER_M = 25.0
"""Portals of parallel bores closer than this share one headwall."""
PORTAL_ALIGN = 0.9
"""... when they face the same way (dot product of their directions)."""


class PortalLike(Protocol):
    """What ``_portal_walls`` reads of a ``rail.RailPortal``."""

    @property
    def x(self) -> float: ...
    @property
    def y(self) -> float: ...
    @property
    def z(self) -> float: ...
    @property
    def dx(self) -> float: ...
    @property
    def dy(self) -> float: ...
    @property
    def width_m(self) -> float: ...


def _portal_groups(portals: Sequence[PortalLike]) -> list[list[PortalLike]]:
    """Portals of parallel bores side by side, in a fixed order."""
    order = sorted(portals, key=lambda q: (round(q.x, 3), round(q.y, 3)))
    groups: list[list[PortalLike]] = []
    for q in order:
        for g in groups:
            r = g[0]
            if (
                math.hypot(q.x - r.x, q.y - r.y) < PORTAL_CLUSTER_M
                and q.dx * r.dx + q.dy * r.dy > PORTAL_ALIGN
            ):
                g.append(q)
                break
        else:
            groups.append([q])
    return groups


def _portal_walls(b: _Builder, portals: Sequence[PortalLike], ground: _Ground) -> int:
    """A concrete headwall across each tunnel portal (one for bores side by side): an
    upright slab on the portal line from the ground up to the hill behind it, with an
    opening over each bed, and a dark face set back in the opening. The terrain keeps
    the hill; the beds stop grading the ground just behind the wall
    (``railbed.PORTAL_GRADE_M``), so the train runs through the opening into the hill.
    The opening has no collision (the train passes); the wall has. Returns walls built."""
    look = LOOK_INDEX["concrete"]
    built = 0
    for group in _portal_groups(portals):
        ux = sum(q.dx for q in group)
        uy = sum(q.dy for q in group)
        n = math.hypot(ux, uy) or 1.0
        u = np.array([ux / n, uy / n])  # into the hill
        t = np.array([-u[1], u[0]])  # along the wall
        base = np.array([group[0].x, group[0].y])
        offs = sorted(float(np.dot(np.array([q.x, q.y]) - base, t)) for q in group)
        halfs = [q.width_m / 2.0 + PORTAL_OPENING_MARGIN_M for q in group]
        by_off = sorted(
            zip(
                (float(np.dot(np.array([q.x, q.y]) - base, t)) for q in group),
                halfs,
                strict=True,
            )
        )
        bed_z = max(q.z for q in group)
        a = offs[0] - max(halfs) - PORTAL_FRAME_M
        c = offs[-1] + max(halfs) + PORTAL_FRAME_M
        line = np.linspace(a, c, 9)
        wx = base[0] + t[0] * line
        wy = base[1] + t[1] * line
        g_line = ground.at(wx, wy)
        behind = ground.at(wx + u[0] * 25.0, wy + u[1] * 25.0)
        top = float(np.clip(np.median(behind), bed_z + PORTAL_MIN_TOP_M, bed_z + PORTAL_MAX_TOP_M))
        foot = min(float(g_line.min()), bed_z) - PORTAL_SINK_M
        open_top = bed_z + PORTAL_OPENING_H_M
        # Pieces of the front face along the wall: (from, to, z low, z high).
        pieces: list[tuple[float, float, float, float]] = []
        cur = a
        for off, half in by_off:
            lo, hi = off - half, off + half
            if lo > cur:
                pieces.append((cur, lo, foot, top))
            pieces.append((max(lo, cur), hi, open_top, top))
            cur = max(cur, hi)
        if c > cur:
            pieces.append((cur, c, foot, top))
        tile = b.tile_of(float(base[0]), float(base[1]))
        front = -np.array([u[0], u[1], 0.0])
        for s0, s1, z0, z1 in pieces:
            if s1 - s0 < 1e-3 or z1 - z0 < 1e-3:
                continue
            p0 = base + t * s0
            p1 = base + t * s1
            corners = np.array(
                [[p0[0], p0[1], z0], [p1[0], p1[1], z0], [p1[0], p1[1], z1], [p0[0], p0[1], z1]]
            )
            uv = np.array([[s0, z1 - z0], [s1, z1 - z0], [s1, 0.0], [s0, 0.0]])
            b.quad(tile, corners, uv, look, front)
        # Top and the two ends of the slab.
        back = np.array([u[0], u[1]]) * PORTAL_THICK_M
        pa, pc = base + t * a, base + t * c
        top_q = np.array(
            [
                [pa[0], pa[1], top],
                [pc[0], pc[1], top],
                [pc[0] + back[0], pc[1] + back[1], top],
                [pa[0] + back[0], pa[1] + back[1], top],
            ]
        )
        b.quad(
            tile,
            top_q,
            np.array([[a, 0.0], [c, 0.0], [c, 1.0], [a, 1.0]]),
            look,
            np.array([0.0, 0.0, 1.0]),
        )
        for pe, side in ((pa, -1.0), (pc, 1.0)):
            end_q = np.array(
                [
                    [pe[0], pe[1], foot],
                    [pe[0] + back[0], pe[1] + back[1], foot],
                    [pe[0] + back[0], pe[1] + back[1], top],
                    [pe[0], pe[1], top],
                ]
            )
            b.quad(
                tile,
                end_q,
                np.array([[0.0, top - foot], [1.0, top - foot], [1.0, 0.0], [0.0, 0.0]]),
                look,
                np.array([t[0] * side, t[1] * side, 0.0]),
            )
        # The dark of the bore: a face across each opening, set back into the slab, drawn
        # only (the train passes through it into the hill).
        for off, half in by_off:
            q0 = base + t * (off - half) + u * PORTAL_THICK_M
            q1 = base + t * (off + half) + u * PORTAL_THICK_M
            dark = np.array(
                [
                    [q0[0], q0[1], bed_z - 0.2],
                    [q1[0], q1[1], bed_z - 0.2],
                    [q1[0], q1[1], open_top],
                    [q0[0], q0[1], open_top],
                ]
            )
            b.quad(
                tile,
                dark,
                np.array([[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01]]),
                LOOK_INDEX["steel"],
                front,
                collide=None,
            )
        built += 1
    return built


class BedLike(Protocol):
    """What ``rail_bridges_from_beds`` reads of a ``rail.BedLine``."""

    @property
    def id(self) -> str: ...
    @property
    def points(self) -> Sequence[Point3]: ...
    @property
    def width_m(self) -> float: ...
    @property
    def bridge(self) -> bool: ...


def rail_bridges_from_beds(
    beds: Iterable[BedLike], half: float = CORE_HALF_M
) -> tuple[RailBridge, ...]:
    """``RailBridge`` for every bed on a bridge inside the map."""
    out: list[RailBridge] = []
    for bed in beds:
        if not bed.bridge:
            continue
        pts = tuple((float(p[0]), float(p[1]), float(p[2])) for p in bed.points)
        if len(pts) < 2 or any(abs(p[0]) > half or abs(p[1]) > half for p in pts):
            continue
        out.append(RailBridge(bed.id, pts, float(bed.width_m)))
    return tuple(sorted(out, key=lambda r: r.id))


def load_structure_style(name: str, directory: Path | None = None) -> StructureStyle:
    """The ``bridge`` lines of the regional preset ``<directory>/<name>.txt`` (the
    building preset's file; ``building_preset.default_presets_dir`` by default) over
    ``DEFAULT_STYLE``."""
    from saearth.generate.building_preset import DEFAULT_PRESET, default_presets_dir

    path = Path(name or DEFAULT_PRESET)
    if not path.suffix:
        base = directory or default_presets_dir()
        if base is None:
            raise StyleError("no presets directory found")
        path = base / f"{path.name}.txt"
    return parse_structure_style(path.read_text(encoding="utf-8"), path.name)
