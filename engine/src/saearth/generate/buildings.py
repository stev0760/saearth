"""Buildings stage, first tier: extruded footprints standing on the final terrain.

Pipeline (each step takes the previous step's output):

1. ``decide_heights(buildings)``: height, eave and levels for every building, with the
   source (``tag``, ``levels`` or ``rule``) written into the record. See
   ``CLASS_RULES`` for the default table and its sources.
2. ``decide_roofs(buildings)``: flat by default; gabled or hipped for detached houses
   close to a rectangle (see ``decide_roofs``); a thin slab for canopies.
3. ``build_building_meshes(buildings, heights, spacing, origin)``: stands every building
   on the final height grid (after road grading and water carving) and returns per-tile
   meshes: the detailed model, a simpler collision mesh and a light stand-in mesh.
4. ``find_overlaps(buildings, graph, water)``: buildings on a road carriageway or in
   mapped water, flagged for a "needs a look" list (never deleted).

Sources cited:
- [BNG] docs/research/beamng-earth-notes.md, the "Buildings, in order of value" list,
  item number given.
- [LIM] docs/research/prior-art-and-limits.md (collision vertex range).
Everything else is marked "own estimate" or "own choice"; no figure here was measured.

Standing on the ground: the floor is the highest point of the terrain mesh (as the game
draws it) under the drawn footprint, found exactly (``_buildgeom.ground_extremes``).
Walls start ``FOUNDATION_M`` below the lowest point, so nothing floats on a slope and
the roof is never buried: the eave is at least the building's eave height above the
highest ground. ([BNG] item 3 does the same with a 3 m skirt; the exact extremes here
allow a smaller one.)

UV convention for the detailed mesh (a future facade texture): one texture repeat is
one bay of ``FACADE_BAY_M`` horizontally by one storey vertically. On walls ``u`` is the
distance along the ring from its first point divided by ``FACADE_BAY_M`` (continuous
round the building, so a texture wraps the corners without a jump) and ``v`` is the
height above the floor divided by the building's storey height (``eave / levels``), so
``v`` is 0 at the floor, an integer at every floor line when storeys are equal, and
negative on the foundation. Gable ends continue ``v`` above the eave. Roofs use
``u`` along the eave edge and ``v`` up the slope, both divided by ``ROOF_UV_M`` (flat
roofs: local ``x`` and ``y`` divided by ``ROOF_UV_M``).

Colours are at full brightness with a baked light per face (the terrain's sun, see
``SUN``); the caller scales them like the road colours. Per-building variation comes
from SHA-256 of the stable ID (never Python's salted ``hash`` and never random).

Plain data out: ``BuildingTileMesh.trimesh_fields(origin)`` gives keyword arguments for
``saearth.writers.mesh.TriMesh``; this package does not import the writers.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
from numpy.typing import NDArray

from saearth.generate._buildgeom import (
    ground_extremes,
    oriented_rectangle,
    rectangle_ring,
    simplify_rings,
    triangulate,
)
from saearth.generate._buildgeom import triangulate as _triangulate
from saearth.generate._doorpoint import door_point
from saearth.generate._facademesh import (
    PARTY_GAP_M,
    WALKOUT_M,
    CanopyRun,
    DoorSpot,
    LookBuilder,
    Painter,
    Placed,
    Shade,
    UnitDoor,
    facade_building,
    lod_colours,
    walkout_bottom,
)
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.standin_pad import skirt
from saearth.generate.water import LATTICE_M, Lattice, WaterBuild
from saearth.heartbeat import beat
from saearth.model.buildings import (
    Building,
    HeightSource,
    RoofForm,
    point_in_ring,
    points_in_rings,
)
from saearth.model.coords import CORE_HALF_M, TILE_M
from saearth.model.roadgraph import RoadGraph

if TYPE_CHECKING:
    from saearth.generate.building_style import BuildingStyle
    from saearth.generate.facades import FacadeLooks

F64 = NDArray[np.float64]
I64 = NDArray[np.int64]
U8 = NDArray[np.uint8]
Rgb = tuple[int, int, int]

__all__ = [
    "BIGBOX_EAVE_M",
    "CLASS_RULES",
    "COL_REACH_M",
    "ESTIMATE_POLICY",
    "FACADE_BAY_M",
    "FOUNDATION_M",
    "PLAZA_EAVE_M",
    "RETAIL_PARK_CLASSES",
    "ROOF_UV_M",
    "SHOP_GROUND_FLOOR_M",
    "STOREY_M",
    "BuildingMeshes",
    "BuildingTileMesh",
    "ClassRule",
    "EstimatePolicy",
    "HeightResult",
    "Overlaps",
    "RoadOverlap",
    "RoofResult",
    "RoofRule",
    "Standing",
    "WaterOverlap",
    "build_building_meshes",
    "decide_heights",
    "decide_roofs",
    "find_overlaps",
    "ground_band_m",
    "tile_origin",
]

# --------------------------------------------------------------------------------------
# Defaults
# --------------------------------------------------------------------------------------

STOREY_M = 3.0
"""[BNG] item 1: mapped floors times 3 m."""
SHOP_GROUND_FLOOR_M = 4.2
"""[BNG] item 1: 4.2 m for a shop ground floor."""
STOREY_MIN_M = 2.2
"""[BNG] item 1: per-floor heights under 2.2 m are discarded (there for ML heights; here
a tagged height lower than levels times 2.2 m is not trusted and levels win)."""
HEIGHT_RANGE_M = (2.0, 250.0)
"""Own choice: a tagged height outside this range is ignored."""
LEVELS_RANGE = (1.0, 80.0)
"""Own choice: a tagged level count outside this range is ignored."""
EstimatePolicy = Literal["raise", "use", "ignore"]
ESTIMATE_POLICY: EstimatePolicy = "raise"
"""What a machine-learning height (``Building.estimated_height_m``) does when there is
no mapped height and no floor count. ``raise`` (default): it replaces the class rule's
wall height only when it is taller by more than ``ESTIMATE_MARGIN_M``; ``use``: it is
the wall height whenever it is in ``HEIGHT_RANGE_M``; ``ignore``: the class rule. The
default is conservative because in the Lock Haven box Microsoft's heights are low
against tagged floors (about 2.5 m per floor, houses at a median of 4.5 m; docs/spikes/
15-overture-buildings.md). An open question for the owner."""
ESTIMATE_MARGIN_M = 1.0
"""Own choice: an estimate must clear the rule by a storey-third to count as taller."""
FOUNDATION_M = 1.0
"""Own choice: walls reach this far below the lowest ground under the footprint."""

ROOF_FILL_MIN = 0.80
"""[BNG] item 2: pitched roof only where the footprint fills at least 80 % of its
oriented bounding rectangle."""
ROOF_PITCH_DEG = 30.0
"""Own estimate: a 7:12 pitch, in the middle of the usual US house range (4:12-12:12)."""
MAX_RIDGE_M = 4.5
"""Own choice: the rise of an automatic pitched roof is capped."""
PITCHED_MAX_SPAN_M = 14.0
"""Own choice: wider houses (short side of the rectangle) keep a flat roof."""
PITCHED_MAX_AREA_M2 = 350.0
"""Own choice: larger footprints are not detached houses."""
GABLE_MIN_ASPECT = 1.25
"""Own choice: rectangles at least this elongated get a gable along the long side,
squarer ones a hip (US houses: gable is the common form; near-square plans read
better hipped)."""
ROW_RIDGE_MAX_M = 4.5
"""Own choice: the rise of a roof whose ridge runs along a terrace (``ridge=along_row``)
is capped at the module's ``MAX_RIDGE_M``. Its span is the house's depth (median 10 m
on Cork's terraces, a tenth of them over 14 m), so at a terrace's 40 degrees a deep
house would otherwise rise 6 m or more; with the cap, every house deeper than about
10.7 m rises the same, and the ridges of a row of deep houses line up in height."""
PARTY_SIDE_COS = math.cos(math.radians(45.0))
"""A party-wall edge lies along the long sides of the footprint's oriented rectangle
when it is within 45 degrees of the rectangle's long axis, else across its ends."""
GABLE_SHAPES = frozenset({"gabled", "gambrel", "saltbox", "half-hipped", "side_hipped"})
HIP_SHAPES = frozenset({"hipped", "pyramidal", "mansard"})
"""``roof:shape`` values drawn as a gable or a hip; any other value is drawn flat."""
CANOPY_HEIGHT_M = 4.0
STORE_FLOOR_PROBE_M = 3.0
"""A shopping centre's floor is the ground this far in front of its main door."""
BIGBOX_EAVE_M = 7.5
"""Own estimate: the wall of a one-storey big store (docs/spikes/99)."""
PLAZA_EAVE_M = 5.5
"""Own estimate: the wall of a strip plaza's shop units (docs/spikes/99)."""
"""Own estimate: underside clearance about 3.6 m, enough for a box truck at a pump."""
CANOPY_THICKNESS_M = 0.4
CANOPY_POST_M = 0.3
"""Own choice: canopies (``building=roof``, carports, shelters, fuel station roofs)
stand on square posts this wide. Without them a canopy is a slab floating 3.6 m up,
which is what the owner saw in the university courtyard and near the Jay Street bridge
(docs/spikes/10-drivable-roads.md)."""
CANOPY_POST_SPACING_M = 8.0
"""Own choice: at most this far between posts along a canopy edge."""
CANOPY_POST_INSET_M = 0.4
"""Own choice: post centres sit this far inside the canopy outline."""
CANOPY_POST_ROAD_M = 0.5
"""Own choice: posts keep at least this far outside a carriageway edge."""

SIMPLIFY_M = 0.35
"""[BNG] item 4: footprints simplified at 0.35 m for the detailed mesh."""
COLLISION_SIMPLIFY_M = 1.0
"""Own choice: collision footprints simplified at 1 m."""
LOD_SIMPLIFY_M = 2.0
LOD_MAX_POINTS = 16
"""Own choice: stand-in boxes simplified at 2 m; still over 16 points, the oriented
rectangle is used."""
LOD_MIN_AREA_M2 = 40.0
"""Own choice: smaller buildings (sheds) are left out of the stand-in."""

FACADE_BAY_M = 3.0
ROOF_UV_M = 4.0
COL_REACH_M = 255.0
"""[LIM] collision vertices are int16 in 1/128 m: about +-256 m from the model origin;
a metre of margin is kept."""

SUN = (-0.5, 0.5, 0.7071)
"""Light direction for the baked shade, the same as ``SUN`` in tools/spikes/
realterrain.py so buildings and terrain are lit alike (from the north-west, 45 deg)."""
SHADE_BASE, SHADE_GAIN = 0.45, 0.75
"""The terrain's shade formula: colour times (0.45 + 0.75 * max(0, n . sun))."""

ROAD_TOLERANCE_M = 0.5
"""Own choice: a footprint must reach more than this into a carriageway to be flagged
(mapping offsets of a few decimetres are normal)."""
WATER_MIN_M2 = 8.0
"""Own choice: at least two 2 m water lattice cells under a footprint to be flagged."""


@dataclass(frozen=True)
class ClassRule:
    """Defaults for one type class.

    ``steps``: (footprint area below which the row applies, levels or None, fixed eave
    height or None), first match wins. ``source`` says where the numbers come from.
    """

    storey_m: float
    ground_floor_m: float
    steps: tuple[tuple[float, float | None, float | None], ...]
    walls: tuple[Rgb, ...]
    roofs: tuple[Rgb, ...]
    pitched: bool
    source: str


_INF = math.inf
_HOUSE_WALLS: tuple[Rgb, ...] = (
    (214, 208, 192),  # off-white siding
    (196, 184, 156),  # beige
    (176, 180, 178),  # light grey
    (206, 196, 150),  # pale yellow
    (156, 104, 84),  # brick
)
_HOUSE_ROOFS: tuple[Rgb, ...] = ((84, 78, 74), (96, 82, 70), (70, 74, 80))
_BRICK: tuple[Rgb, ...] = ((158, 98, 78), (146, 92, 76), (170, 112, 88))
_FLAT_ROOF: tuple[Rgb, ...] = ((112, 110, 106), (96, 96, 94))

CLASS_RULES: Mapping[str, ClassRule] = {
    "house": ClassRule(
        STOREY_M,
        STOREY_M,
        ((70.0, 1, None), (_INF, 2, None)),
        _HOUSE_WALLS,
        _HOUSE_ROOFS,
        True,
        "storey [BNG] 1; 1 floor under 70 m2, else 2: own estimate for older US towns",
    ),
    "residential": ClassRule(
        STOREY_M,
        STOREY_M,
        ((70.0, 1, None), (300.0, 2, None), (1000.0, 3, None), (_INF, 4, None)),
        _HOUSE_WALLS,
        _HOUSE_ROOFS,
        True,
        "storey [BNG] 1; levels by area: own estimate",
    ),
    "terrace": ClassRule(
        STOREY_M,
        STOREY_M,
        ((_INF, 2, None),),
        _BRICK,
        _FLAT_ROOF,
        False,
        "storey [BNG] 1; 2 floors: own estimate (row houses)",
    ),
    "apartments": ClassRule(
        STOREY_M,
        STOREY_M,
        ((400.0, 3, None), (1500.0, 4, None), (_INF, 5, None)),
        ((176, 160, 140), (158, 104, 84), (190, 184, 170)),
        _FLAT_ROOF,
        False,
        "storey [BNG] 1; levels by area: own estimate",
    ),
    "garage": ClassRule(
        STOREY_M,
        STOREY_M,
        ((_INF, None, 2.8),),
        ((170, 162, 148), (186, 180, 168)),
        ((86, 82, 78),),
        False,
        "own estimate (one car door plus a low roof)",
    ),
    "shed": ClassRule(
        STOREY_M,
        STOREY_M,
        ((_INF, None, 2.5),),
        ((150, 128, 104), (168, 160, 146)),
        ((90, 86, 80),),
        False,
        "own estimate",
    ),
    "canopy": ClassRule(
        STOREY_M,
        STOREY_M,
        ((_INF, None, CANOPY_HEIGHT_M),),
        ((206, 206, 204),),
        ((190, 190, 188),),
        False,
        "own estimate (fuel station and carport canopies, shelters)",
    ),
    "commercial": ClassRule(
        STOREY_M,
        SHOP_GROUND_FLOOR_M,
        ((800.0, 2, None), (_INF, None, 6.5)),
        ((180, 166, 146), (158, 106, 86), (192, 186, 172)),
        _FLAT_ROOF,
        False,
        "storey and shop floor [BNG] 1; 2 floors under 800 m2 (main street), else a "
        "6.5 m box: own estimate",
    ),
    "retail": ClassRule(
        STOREY_M,
        SHOP_GROUND_FLOOR_M,
        ((800.0, 2, None), (_INF, None, 6.5)),
        ((184, 170, 150), (160, 108, 88), (196, 190, 178)),
        _FLAT_ROOF,
        False,
        "as commercial",
    ),
    "industrial": ClassRule(
        STOREY_M,
        STOREY_M,
        ((2000.0, None, 6.0), (_INF, None, 9.0)),
        ((152, 156, 158), (170, 166, 156)),
        ((124, 126, 128),),
        False,
        "own estimate (single-volume sheds)",
    ),
    "hangar": ClassRule(
        STOREY_M,
        STOREY_M,
        ((_INF, None, 9.0),),
        ((160, 164, 166),),
        ((130, 132, 134),),
        False,
        "own estimate",
    ),
    "church": ClassRule(
        4.0,
        4.0,
        ((_INF, None, 12.0),),
        ((164, 112, 92), (182, 176, 166)),
        ((72, 72, 78),),
        False,
        "own estimate (nave walls; no steeple at this tier)",
    ),
    "school": ClassRule(
        3.6,
        3.6,
        ((_INF, 2, None),),
        _BRICK,
        _FLAT_ROOF,
        False,
        "own estimate: 3.6 m floors (institutional floors are taller than homes)",
    ),
    "university": ClassRule(
        3.6,
        3.6,
        ((1500.0, 3, None), (_INF, 4, None)),
        _BRICK,
        _FLAT_ROOF,
        False,
        "own estimate: 3.6 m floors, 3 or 4 floors by area",
    ),
    "hospital": ClassRule(
        3.6,
        3.6,
        ((_INF, 4, None),),
        ((196, 192, 184),),
        _FLAT_ROOF,
        False,
        "own estimate",
    ),
    "civic": ClassRule(
        3.6,
        3.6,
        ((_INF, 2, None),),
        ((192, 186, 174), (160, 108, 88)),
        _FLAT_ROOF,
        False,
        "own estimate",
    ),
    "farm": ClassRule(
        STOREY_M,
        STOREY_M,
        ((_INF, None, 6.0),),
        ((150, 64, 54), (170, 164, 150)),
        ((92, 92, 94),),
        False,
        "own estimate (barns)",
    ),
    "bigbox": ClassRule(
        BIGBOX_EAVE_M,
        BIGBOX_EAVE_M,
        ((_INF, None, BIGBOX_EAVE_M),),
        ((196, 190, 178), (176, 174, 170), (206, 196, 172)),
        _FLAT_ROOF,
        False,
        "own estimate: one tall sales floor, walls about 24 ft (7.3 m) on US big-box "
        "stores, docs/spikes/99",
    ),
    "plaza": ClassRule(
        PLAZA_EAVE_M,
        PLAZA_EAVE_M,
        ((_INF, None, PLAZA_EAVE_M),),
        ((204, 196, 180), (186, 180, 170), (214, 204, 184)),
        _FLAT_ROOF,
        False,
        "own estimate: one storey of shop units with a raised front, about 18 ft (5.5 m), "
        "docs/spikes/99",
    ),
    "stadium": ClassRule(
        STOREY_M,
        STOREY_M,
        ((_INF, None, 8.0),),
        ((170, 170, 168),),
        ((140, 140, 140),),
        False,
        "own estimate",
    ),
}

RETAIL_PARK_CLASSES = frozenset({"bigbox", "plaza"})
"""Shopping centres (``saearth.generate.retail_parks``): set only by that rule (or a
hand edit), and they win over the mapped retail or commercial class they refine."""

UNKNOWN_BY_AREA: tuple[tuple[float, str], ...] = (
    (30.0, "shed"),
    (60.0, "garage"),
    (300.0, "house"),
    (1500.0, "commercial"),
    (_INF, "industrial"),
)
"""``building=yes`` with no use tag: the class by footprint area (own estimate: small
outbuildings, garages, then houses, then main-street blocks, then sheds)."""


def rule_class(b: Building) -> str:
    """The class whose defaults apply: the mapped class, else the class the typing rules
    inferred (``saearth.generate.building_class``), else by footprint area. A
    shopping-centre class the retail-park rule inferred (``RETAIL_PARK_CLASSES``)
    refines the mapped class and wins over it."""
    if b.inferred_class in RETAIL_PARK_CLASSES:
        return b.inferred_class
    if b.type_class in CLASS_RULES:
        return b.type_class
    if b.inferred_class is not None and b.inferred_class in CLASS_RULES:
        return b.inferred_class
    return next(cls for limit, cls in UNKNOWN_BY_AREA if b.area_m2 < limit)


def roof_only(b: Building) -> bool:
    """A roof on posts with no walls (``building=roof``, canopies, carports, shelters:
    the ``canopy`` class, drawn as a ``slab``): open beneath and drivable, so it never
    carries a shopfront, a name board, wall kit or a business's flat roof
    (docs/spikes/47)."""
    return b.roof == "slab" or rule_class(b) == "canopy"


def ground_band_m(b: Building) -> float:
    """Height of a building's ground-floor band (after ``decide_heights``): the class's
    ground floor, or the whole wall for a one-storey building."""
    if b.eave_m is None or b.levels is None:
        raise ValueError(f"{b.id}: decide_heights must run first")
    if b.levels <= 1.0:
        return float(b.eave_m)
    return float(min(CLASS_RULES[rule_class(b)].ground_floor_m, b.eave_m))


# --------------------------------------------------------------------------------------
# 1. Heights
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class HeightResult:
    buildings: tuple[Building, ...]
    by_source: Mapping[str, int]
    """``tag`` / ``levels`` / ``rule`` -> number of buildings."""
    by_rule: Mapping[str, int]
    """For ``rule``: ``<class> <row>`` -> number of buildings."""
    ignored: tuple[tuple[str, str], ...]
    """(building ID, why a tag value was not used)."""
    estimates_kept_rule: int = 0
    """Buildings with a machine-learning height where the class rule was kept."""

    def shares(self) -> dict[str, float]:
        total = max(sum(self.by_source.values()), 1)
        return {k: v / total for k, v in sorted(self.by_source.items())}


def _eave_from_levels(levels: float, rule: ClassRule) -> float:
    return rule.ground_floor_m + max(levels - 1.0, 0.0) * rule.storey_m


def decide_heights(
    buildings: Sequence[Building],
    *,
    estimates: EstimatePolicy = ESTIMATE_POLICY,
    max_storeys: Mapping[str, int] | None = None,
) -> HeightResult:
    """Height of every building, first match wins:

    1. a plausible mapped ``height`` (source ``tag``);
    2. a floor count (``building:levels``, Overture ``num_floors``) times the class's
       storey height, its ground floor first (``levels``);
    3. the class rule by footprint area (``rule``), which a machine-learning height may
       replace by ``estimates`` (``estimate``; see ``ESTIMATE_POLICY``).

    ``height_m`` here is the wall height; ``decide_roofs`` adds a pitched roof on top
    (or, for a mapped height, fits it under). ``max_storeys``: class -> the most storeys
    the class rule (3.) and a machine-learning estimate give (the regional preset's
    ``storeys=``, a low desert town); mapped heights and levels are not capped."""
    out: list[Building] = []
    by_source: dict[str, int] = {}
    by_rule: dict[str, int] = {}
    ignored: list[tuple[str, str]] = []
    kept_rule = 0
    for b in buildings:
        cls = rule_class(b)
        rule = CLASS_RULES[cls]
        levels = b.tag_levels
        if levels is not None and not LEVELS_RANGE[0] <= levels <= LEVELS_RANGE[1]:
            ignored.append((b.id, f"building:levels {levels:g} outside {LEVELS_RANGE}"))
            levels = None
        height = b.tag_height_m
        if height is not None and not HEIGHT_RANGE_M[0] <= height <= HEIGHT_RANGE_M[1]:
            ignored.append((b.id, f"height {height:g} m outside {HEIGHT_RANGE_M}"))
            height = None
        if height is not None and levels is not None and height < levels * STOREY_MIN_M:
            ignored.append(
                (b.id, f"height {height:g} m is under {STOREY_MIN_M} m per level; levels used")
            )
            height = None
        min_h = b.tag_min_height_m
        if min_h is None and b.tag_min_level is not None:
            min_h = b.tag_min_level * rule.storey_m
        rule_name = None
        source: HeightSource
        lv_source: HeightSource
        if height is not None:
            source = "tag"
            eave = height
            lv = levels if levels is not None else max(1.0, round(height / rule.storey_m))
            lv_source = "tag" if levels is not None else "rule"
        elif levels is not None:
            source = "levels"
            eave = _eave_from_levels(levels, rule)
            lv, lv_source = levels, "tag"
        else:
            source = "rule"
            row = next(k for k, step in enumerate(rule.steps) if b.area_m2 < step[0])
            _, step_levels, fixed = rule.steps[row]
            cap = (max_storeys or {}).get(cls)
            if step_levels is not None and cap is not None:
                step_levels = min(step_levels, float(cap))
            if step_levels is not None:
                eave = _eave_from_levels(step_levels, rule)
                lv = step_levels
            else:
                eave = float(fixed or rule.storey_m)
                lv = max(1.0, round(eave / rule.storey_m))
            lv_source = "rule"
            rule_name = f"{cls} {row}"
            est = b.estimated_height_m
            if est is not None and not HEIGHT_RANGE_M[0] <= est <= HEIGHT_RANGE_M[1]:
                ignored.append((b.id, f"estimated height {est:g} m outside {HEIGHT_RANGE_M}"))
                est = None
            if est is not None and estimates != "ignore" and cls != "canopy":
                if cap is not None:
                    # A low town's cap holds for machine-learning estimates too (they
                    # often count a pitched roof as a storey; docs/spikes/65).
                    est = min(est, _eave_from_levels(float(cap), rule))
                if estimates == "use" or est > eave + ESTIMATE_MARGIN_M:
                    source = "estimate"
                    eave = est
                    lv = max(1.0, float(round(est / rule.storey_m)))
                    rule_name = None
                else:
                    kept_rule += 1
            if rule_name is not None:
                by_rule[rule_name] = by_rule.get(rule_name, 0) + 1
        if cls == "canopy":
            min_h = min_h if min_h is not None else max(eave - CANOPY_THICKNESS_M, 0.0)
        min_h = min_h if min_h is not None and 0.0 <= min_h < eave - 0.1 else 0.0
        by_source[source] = by_source.get(source, 0) + 1
        out.append(
            replace(
                b,
                levels=float(lv),
                levels_source=lv_source,
                height_m=float(eave),
                eave_m=float(eave),
                min_height_m=float(min_h),
                height_source=source,
                height_rule=rule_name,
            )
        )
    return HeightResult(
        tuple(out),
        dict(sorted(by_source.items())),
        dict(sorted(by_rule.items())),
        tuple(ignored),
        kept_rule,
    )


# --------------------------------------------------------------------------------------
# 2. Roofs
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RoofRule:
    """A regional override of a class's roofs (``saearth.generate.building_style.
    roof_rules``): whether the class may have pitched roofs, and its pitch, largest span
    (short side) and largest footprint; None keeps the module default."""

    pitched: bool
    pitch_deg: float | None = None
    span_m: float | None = None
    area_m2: float | None = None
    attached: bool = False
    """Pitched roofs also on attached buildings (a European old town's rows); without
    it an attached building keeps a flat roof."""
    ridge_along_row: bool = False
    """``ridge=along_row`` (a British or Irish terrace): an attached building's roof is
    gabled with its ridge across its party walls, so a row's ridges line up along the
    street (``_along_row``); without it the ridge runs along the long side."""


RIDGE_CAP_OVERRIDE_M = 12.0
"""Own choice: the ridge cap when a regional rule sets its own pitch (church naves)."""


@dataclass(frozen=True, eq=False)
class RoofResult:
    buildings: tuple[Building, ...]
    by_form: Mapping[str, int]
    reasons: Mapping[str, int]
    """Why houses that could have had a pitched roof kept a flat one."""
    rows: Mapping[str, int] = field(default_factory=dict)
    """``ridge=along_row``: what the rule did with the pitched roofs of attached
    buildings in classes that have it (``_along_row``), and how many turned roofs met
    ``ROW_RIDGE_MAX_M``; empty without the key."""


def roof_frame(b: Building) -> tuple[F64, F64, float, float]:
    """The frame of a pitched roof: (centre, unit ridge direction, half the ridge's
    length, half the span). The footprint's oriented rectangle, its axes swapped when
    ``b.ridge_across`` (the turned direction made canonical as ``oriented_rectangle``
    makes its axis: pointing into x > 0, or +y), its ridge ends cut back by
    ``b.row_trim``."""
    centre, axis, half_l, half_w = oriented_rectangle(b.outer)
    if b.ridge_across:
        turned = np.array([-axis[1], axis[0]])
        if turned[0] < -1e-9 or (abs(turned[0]) <= 1e-9 and turned[1] < 0):
            turned = -turned
        axis, half_l, half_w = turned, half_w, half_l
    if b.row_trim is not None and b.row_trim != (0.0, 0.0):
        lo, hi = b.row_trim
        centre = centre + axis * ((lo - hi) / 2.0)
        half_l = half_l - (lo + hi) / 2.0
    return centre, axis, half_l, half_w


ROW_TRIM_MAX_SHARE = 0.25
"""Own choice: a row roof is cut back at one end by at most this share of its half
length; a deeper overlap is two outlines drawn over each other, not neighbours end to
end, and is left as it is."""
ROW_PARALLEL_COS = math.cos(math.radians(5.0))
"""Neighbouring row roofs meet on one line only when their ridges are within 5 degrees
of parallel."""
ROW_SIDE_BY_SIDE_M = 0.5
"""Own choice: two row roofs lie end to end when their spans overlap by more than this."""


def _row_trims(roofs: Sequence[Building]) -> dict[str, tuple[float, float]]:
    """How far each row roof (``row_trim`` set) is cut back at its ridge ends: where
    the drawn rectangles of two neighbouring row roofs with parallel ridges overlap
    along the ridge, each gives up half the overlap, so the two roofs meet on its middle
    line instead of lying over each other in nearly one plane (which flickers). An
    end next to several neighbours takes the largest cut."""
    rows = sorted((b for b in roofs if b.row_trim is not None), key=lambda x: x.id)
    frames = [roof_frame(replace(b, row_trim=None)) for b in rows]
    cell = 20.0
    grid: dict[tuple[int, int], list[int]] = {}
    corners: list[F64] = []
    for i, (c, ax, hl, hw) in enumerate(frames):
        ring = rectangle_ring(c, ax, hl, hw)
        corners.append(ring)
        lo, hi = ring.min(axis=0), ring.max(axis=0)
        for cx in range(math.floor(lo[0] / cell), math.floor(hi[0] / cell) + 1):
            for cy in range(math.floor(lo[1] / cell), math.floor(hi[1] / cell) + 1):
                grid.setdefault((cx, cy), []).append(i)
    pairs: set[tuple[int, int]] = set()
    for key in sorted(grid):
        members = grid[key]
        for p in range(len(members)):
            for q in range(p + 1, len(members)):
                i, j = sorted((members[p], members[q]))
                pairs.add((i, j))
    cut = [[0.0, 0.0] for _ in rows]
    for i, j in sorted(pairs):
        ca, xa, la, wa = frames[i]
        cb, xb, lb, _ = frames[j]
        if abs(float(xa @ xb)) < ROW_PARALLEL_COS:
            continue
        na = np.array([-xa[1], xa[0]])
        s = (corners[j] - ca) @ xa
        t = (corners[j] - ca) @ na
        across = min(wa, float(t.max())) - max(-wa, float(t.min()))
        along = min(la, float(s.max())) - max(-la, float(s.min()))
        if across <= ROW_SIDE_BY_SIDE_M or along <= 0.0:
            continue
        half = along / 2.0
        if half > ROW_TRIM_MAX_SHARE * la or half > ROW_TRIM_MAX_SHARE * lb:
            continue
        end_a = 1 if float((cb - ca) @ xa) > 0 else 0
        end_b = 1 if float((ca - cb) @ xb) > 0 else 0
        cut[i][end_a] = max(cut[i][end_a], half)
        cut[j][end_b] = max(cut[j][end_b], half)
    return {b.id: (cut[i][0], cut[i][1]) for i, b in enumerate(rows)}


ROW_TURNED = "turned across the party walls"
ROW_ALONG = "already along the row"
ROW_HIP_GABLED = "hip made a gable on the party walls"
ROW_NO_PARTY = "no party wall found"
ROW_TIE = "party walls on both axes alike"
ROW_MAPPED_HIP = "mapped hip kept"
ROW_MAPPED_HEIGHT = "turned, mapped height kept"
"""A turned roof on a building with a mapped height keeps the rise it had (so its walls
and top stay where they were), at a lower pitch over its larger span."""
_GABLES_ON_PARTY_WALLS = frozenset({ROW_ALONG, ROW_HIP_GABLED})
"""Branches of ``_along_row`` that leave the ridge as it was but its gables on party
walls (with ``ROW_TURNED``: the roofs ``row_trim`` is set for)."""


def _along_row(
    b: Building, shape: RoofForm, party: Callable[[str, F64, F64], bool]
) -> tuple[bool, RoofForm, str]:
    """(ridge across, form, what was done) for the pitched roof of an attached building
    under ``ridge=along_row``.

    The outline's party walls (``_party_test``) are summed by the side of the oriented
    rectangle they lie along: the long sides or the ends. The roof is gabled with its
    ridge running across the side that has more party wall, so its gables stand on the
    party walls and the ridge continues the neighbours' ridges:

    - more party wall on the long sides (a narrow, deep terraced house): the ridge
      turns to run across them (``ridge_across``);
    - more on the ends (a wide, shallow house in a row): the ridge stays along the long
      side; a near-square house's hip, which would slope down to its party walls,
      becomes a gable;
    - none found, or as much on both (corner houses whose street side cannot be told):
      the roof stays as without the key;
    - a hip mapped as ``roof:shape`` stays a hip along the long side.
    """
    if b.tag_roof_shape is not None and b.tag_roof_shape in HIP_SHAPES:
        return False, shape, ROW_MAPPED_HIP
    _, axis, _, _ = oriented_rectangle(b.outer)
    sides = 0.0
    ends = 0.0
    n = len(b.outer)
    for k in range(n):
        a, c = b.outer[k], b.outer[(k + 1) % n]
        length = float(np.hypot(*(c - a)))
        if length < 1e-6 or not party(b.id, a, c):
            continue
        if abs(float((c - a) @ axis)) / length >= PARTY_SIDE_COS:
            sides += length
        else:
            ends += length
    if sides == 0.0 and ends == 0.0:
        return False, shape, ROW_NO_PARTY
    if abs(sides - ends) <= 1e-6:
        return False, shape, ROW_TIE
    if sides > ends:
        return True, "gabled", ROW_TURNED
    if shape == "hipped":
        return False, "gabled", ROW_HIP_GABLED
    return False, shape, ROW_ALONG


def _pitched_shape(b: Building, rule: RoofRule | None = None) -> tuple[RoofForm | None, str]:
    """(gabled / hipped / None, reason) for one building."""
    tag = b.tag_roof_shape
    max_area = PITCHED_MAX_AREA_M2
    max_span = PITCHED_MAX_SPAN_M
    if rule is not None:
        max_area = rule.area_m2 if rule.area_m2 is not None else max_area
        max_span = rule.span_m if rule.span_m is not None else max_span
    if tag is not None and tag not in GABLE_SHAPES | HIP_SHAPES:
        return None, f"roof:shape={tag} drawn flat"
    if tag is None:
        pitched = rule.pitched if rule is not None else CLASS_RULES[rule_class(b)].pitched
        if not pitched:
            return None, "class has flat roofs"
        if b.attached and not (rule is not None and rule.attached):
            return None, "attached"
        if b.area_m2 > max_area:
            return None, f"over {max_area:.0f} m2"
    if b.holes:
        return None, "has a courtyard"
    _, _, half_l, half_w = oriented_rectangle(b.outer)
    if half_l <= 0 or half_w <= 0:
        return None, "degenerate rectangle"
    fill = b.area_m2 / (4 * half_l * half_w)
    if fill < ROOF_FILL_MIN:
        return None, f"fill under {ROOF_FILL_MIN:.2f}"
    if 2 * half_w > max_span:
        return None, f"span over {max_span:.0f} m"
    if tag is not None:
        return ("gabled" if tag in GABLE_SHAPES else "hipped"), f"roof:shape={tag}"
    if half_l / half_w >= GABLE_MIN_ASPECT:
        return "gabled", "rectangular house"
    return "hipped", "near-square house"


def _ridge_m(
    b: Building, half_w: float, rule: RoofRule | None = None, cap: float | None = None
) -> float:
    """The roof's rise: ``roof:height``, else ``roof:levels`` storeys, else the pitch
    (the rule's or ``ROOF_PITCH_DEG``) over ``half_w``, capped at ``cap`` when given,
    else at ``RIDGE_CAP_OVERRIDE_M`` for a rule's pitch and ``MAX_RIDGE_M`` otherwise."""
    if b.tag_roof_height_m is not None and 0.3 <= b.tag_roof_height_m <= 3 * half_w:
        return float(b.tag_roof_height_m)
    if b.tag_roof_levels is not None and 0 < b.tag_roof_levels <= 3:
        return float(b.tag_roof_levels) * CLASS_RULES[rule_class(b)].storey_m
    if cap is not None:
        pitch = rule.pitch_deg if rule is not None and rule.pitch_deg is not None else None
        rise = half_w * math.tan(math.radians(ROOF_PITCH_DEG if pitch is None else pitch))
        return min(rise, cap)
    if rule is not None and rule.pitch_deg is not None:
        rise = half_w * math.tan(math.radians(rule.pitch_deg))
        return min(rise, RIDGE_CAP_OVERRIDE_M)
    return min(half_w * math.tan(math.radians(ROOF_PITCH_DEG)), MAX_RIDGE_M)


def decide_roofs(
    buildings: Sequence[Building], *, rules: Mapping[str, RoofRule] | None = None
) -> RoofResult:
    """Roof form per building (after ``decide_heights``).

    - Canopies (``building=roof``, carports, shelters, fuel) are a slab
      ``CANOPY_THICKNESS_M`` thick at their height, with no walls.
    - A gabled or hipped roof when ``roof:shape`` asks for one, or, untagged, for
      detached houses (house and residential classes, and untyped buildings of house
      size) that share no wall with another building, have no courtyard, are at most
      ``PITCHED_MAX_AREA_M2`` and fill at least ``ROOF_FILL_MIN`` of their oriented
      bounding rectangle ([BNG] item 2), with a short side of at most
      ``PITCHED_MAX_SPAN_M``. The fill threshold means the footprint is within a fifth
      of its rectangle, so the house is drawn on the rectangle itself (walls and roof
      meet exactly; the area change is reported per building in
      ``BuildingMeshes.squared``). Gable along the long side when the rectangle is at
      least ``GABLE_MIN_ASPECT`` long, else a hip.
    - Everything else is flat.

    The ridge rises ``ROOF_PITCH_DEG`` (or ``roof:height``, or ``roof:levels`` storeys),
    capped at ``MAX_RIDGE_M``. With a tagged ``height`` the roof fits under it; with
    levels or a rule it sits on top of the walls.

    ``rules`` (class -> ``RoofRule``, from a regional preset) replaces, for the classes
    it lists, whether pitched roofs are allowed and the pitch, span and area limits.

    A rule with ``ridge_along_row`` (``ridge=along_row``) turns the pitched roofs of its
    attached buildings so their ridges run across their party walls (``_along_row``;
    whether a roof is pitched at all is decided as without it). A turned roof spans
    the house's depth and its rise is capped at ``ROW_RIDGE_MAX_M``; on a building with
    a mapped height it keeps the rise it had, so its walls and top stay where they were.
    Row roofs that overlap a neighbour are cut back to meet it (``_row_trims``).
    """
    out: list[Building] = []
    by_form: dict[str, int] = {}
    reasons: dict[str, int] = {}
    rows: dict[str, int] = {}
    party = (
        _party_test(buildings) if any(r.ridge_along_row for r in (rules or {}).values()) else None
    )
    for b in buildings:
        if b.eave_m is None or b.height_m is None:
            raise ValueError(f"{b.id}: decide_heights must run before decide_roofs")
        if rule_class(b) == "canopy":
            form: RoofForm = "slab"
            why = "canopy"
            out_b = replace(b, roof=form, roof_reason=why)
        else:
            rule = (rules or {}).get(rule_class(b))
            shape, why = _pitched_shape(b, rule)
            if shape is None:
                form = "flat"
                if rule.pitched if rule is not None else CLASS_RULES[rule_class(b)].pitched:
                    reasons[why] = reasons.get(why, 0) + 1
                out_b = replace(b, roof=form, roof_reason=why)
            elif party is not None and rule is not None and rule.ridge_along_row and b.attached:
                across, form, done = _along_row(b, shape, party)
                rows[done] = rows.get(done, 0) + 1
                on_party = across or done in _GABLES_ON_PARTY_WALLS
                row_b = replace(b, ridge_across=across, row_trim=(0.0, 0.0) if on_party else None)
                _, _, _, half_w = roof_frame(row_b)
                if across and b.height_source == "tag":
                    # A mapped height keeps its walls and its top: the turned roof
                    # keeps the rise it had, over its larger span.
                    _, _, _, long_side_w = oriented_rectangle(b.outer)
                    ridge = _ridge_m(b, long_side_w, rule)
                    rows[ROW_MAPPED_HEIGHT] = rows.get(ROW_MAPPED_HEIGHT, 0) + 1
                elif across:
                    ridge = _ridge_m(b, half_w, rule, cap=ROW_RIDGE_MAX_M)
                    if ridge < _ridge_m(b, half_w, rule, cap=math.inf):
                        rows["turned, rise capped"] = rows.get("turned, rise capped", 0) + 1
                else:
                    ridge = _ridge_m(b, half_w, rule)
                if b.height_source == "tag":
                    eave = max(b.height_m - ridge, 2.0)
                    height = eave + ridge
                else:
                    eave = b.eave_m
                    height = eave + ridge
                if across or form != shape:
                    why = f"{why}; {done}"
                out_b = replace(row_b, roof=form, roof_reason=why, eave_m=eave, height_m=height)
            else:
                form = shape
                _, _, _, half_w = oriented_rectangle(b.outer)
                ridge = _ridge_m(b, half_w, rule)
                if b.height_source == "tag":
                    eave = max(b.height_m - ridge, 2.0)
                    height = eave + ridge
                else:
                    eave = b.eave_m
                    height = eave + ridge
                out_b = replace(b, roof=form, roof_reason=why, eave_m=eave, height_m=height)
        by_form[form] = by_form.get(form, 0) + 1
        out.append(out_b)
    if party is not None:
        trims = _row_trims(out)
        cut = 0
        for k, b in enumerate(out):
            trim = trims.get(b.id)
            if trim is not None and trim != (0.0, 0.0):
                out[k] = replace(b, row_trim=trim)
                cut += 1
        if cut:
            rows["row roofs cut back to meet a neighbour"] = cut
    return RoofResult(
        tuple(out),
        dict(sorted(by_form.items())),
        dict(sorted(reasons.items())),
        dict(sorted(rows.items())),
    )


# --------------------------------------------------------------------------------------
# 3. Meshes
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class BuildingTileMesh:
    """One tile's building mesh. Positions are in local metres with real Z (not
    tile-relative); ``trimesh_fields`` shifts them."""

    tile: int
    positions: F64
    triangles: I64
    colors: U8 | None
    uvs: F64 | None
    face_looks: I64 | None = None
    """Textured buildings: per triangle, an index into ``BuildingMeshes.look_names``."""

    @property
    def vertex_count(self) -> int:
        return int(self.positions.shape[0])

    @property
    def triangle_count(self) -> int:
        return int(self.triangles.shape[0])

    def trimesh_fields(
        self, origin: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ) -> dict[str, Any]:
        """Keyword arguments for ``saearth.writers.mesh.TriMesh`` (positions minus
        ``origin``); ``colors`` and ``uvs`` only when present."""
        pos = self.positions - np.asarray(origin, dtype=np.float64)
        out: dict[str, Any] = {
            "positions": [tuple(map(float, p)) for p in pos],
            "triangles": [tuple(map(int, t)) for t in self.triangles],
        }
        if self.colors is not None:
            out["colors"] = [tuple(map(int, c)) for c in self.colors]
        if self.uvs is not None:
            out["uvs"] = [tuple(map(float, uv)) for uv in self.uvs]
        return out


@dataclass(frozen=True)
class Standing:
    id: str
    tile: int
    floor_z: float
    """Highest terrain under the drawn footprint (a shopping centre: the ground in front
    of its main door, docs/spikes/99)."""
    ground_min_z: float
    base_z: float
    """Bottom of the walls: lowest terrain minus ``FOUNDATION_M``."""
    eave_z: float
    top_z: float
    lod_base_z: float | None
    """Bottom of the stand-in box (None when the building is not in the stand-in)."""


@dataclass(frozen=True, eq=False)
class BuildingMeshes:
    tiles: Mapping[int, BuildingTileMesh]
    """Detailed model per tile (colours and UVs)."""
    collision: Mapping[int, BuildingTileMesh]
    """Walls and roofs (pitched as drawn, flat as a top) per tile (no colours, no UVs)."""
    lod: Mapping[int, BuildingTileMesh]
    """Light boxes for the tile's long-range stand-in (colours, no UVs)."""
    standing: tuple[Standing, ...]
    skipped: tuple[tuple[str, str], ...]
    """(building ID, reason) for buildings not drawn (outlines replaced by parts,
    triangulation failures)."""
    collision_excluded: tuple[tuple[str, str], ...]
    """(building ID, reason): drawn, but left out of collision (out of range)."""
    squared: tuple[tuple[str, float], ...]
    """(building ID, area change in %) for pitched houses drawn on their rectangle."""
    roofs_flattened: tuple[tuple[str, str], ...] = field(default=())
    """(building ID, reason): a courtyard roof that would not triangulate was drawn
    without the courtyard, or a pitched roof was drawn flat."""
    collision_split: tuple[tuple[str, int], ...] = field(default=())
    """(building ID, tiles): buildings too large for one tile's collision range, whose
    collision was cut at the tile lines and shared out to those tiles."""
    look_names: tuple[str, ...] = field(default=())
    """Textured buildings: the look keys (``saearth.generate.facades``) that
    ``BuildingTileMesh.face_looks`` indexes. Empty for vertex-colour buildings."""
    colours: Mapping[str, tuple[Rgb, Rgb]] = field(default_factory=dict)
    """Building ID -> (wall, roof) colour it reads as (full brightness); the stand-in
    boxes and the radar use them."""
    extras: Mapping[str, int] = field(default_factory=dict)
    """Textured buildings: triangles by part (walls, doors, roof, eaves, porch, ...)."""
    doors: tuple[DoorSpot, ...] = ()
    """Textured buildings: every drawn door with its porch or stoop (the door walks of
    ``saearth.generate.streetscape`` start there), by building ID."""
    moved_doors: tuple[tuple[str, float], ...] = ()
    """(building ID, metres moved down): doors drawn down their wall at the ground
    (``build_building_meshes(door_move_rise_m=)``, docs/spikes/30)."""
    canopies: tuple[CanopyRun, ...] = ()
    """Textured buildings: every canopy drawn along a wall, with the top of the wall
    above it (the name boards go above the slab, docs/spikes/102)."""
    unit_doors: tuple[UnitDoor, ...] = ()
    """Textured buildings: every door bay on a shopping centre's front walls (the
    shops' door markers stand at them, docs/spikes/102)."""

    @property
    def textured(self) -> bool:
        """Detailed meshes carry looks and colours at game brightness (vertex colour
        128 shows a texture at its own brightness), not full-brightness colours."""
        return bool(self.look_names)

    def stats(self) -> dict[str, dict[str, int]]:
        """Totals and per-tile maxima of triangles and vertices for the three meshes."""
        out: dict[str, dict[str, int]] = {}
        for name, part in (("model", self.tiles), ("collision", self.collision), ("lod", self.lod)):
            tris = [m.triangle_count for m in part.values()]
            verts = [m.vertex_count for m in part.values()]
            out[name] = {
                "tiles": len(part),
                "triangles": sum(tris),
                "vertices": sum(verts),
                "max_triangles": max(tris, default=0),
                "max_vertices": max(verts, default=0),
                "max_tile": max(part, key=lambda k: (part[k].triangle_count, -k), default=-1),
            }
        return out


def tile_origin(
    index: int,
    heights: NDArray[np.floating],
    spacing: float,
    *,
    tile_m: float = TILE_M,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
) -> tuple[float, float, float]:
    """The origin the real-terrain build gives a tile model: the tile centre and the
    middle of the height range of the grid samples on the tile (rows and columns
    ``row0 .. row0 + steps`` inclusive), in real metres. The grid must start at the
    extent's south-west corner."""
    lo, hi = extent
    per_side = round((hi - lo) / tile_m)
    steps = round(tile_m / spacing)
    row, col = divmod(index, per_side)
    patch = np.asarray(heights)[
        row * steps : row * steps + steps + 1, col * steps : col * steps + steps + 1
    ]
    return (
        lo + (col + 0.5) * tile_m,
        lo + (row + 0.5) * tile_m,
        float((patch.min() + patch.max()) / 2),
    )


class _Builder:
    def __init__(self, with_uv: bool, with_colour: bool) -> None:
        self.pos: list[F64] = []
        self.tri: list[I64] = []
        self.col: list[U8] = []
        self.uv: list[F64] = []
        self.count = 0
        self.with_uv = with_uv
        self.with_colour = with_colour

    def add(self, pos: F64, tri: I64, col: U8 | None = None, uv: F64 | None = None) -> None:
        self.pos.append(pos)
        self.tri.append(tri + self.count)
        if self.with_colour:
            assert col is not None
            self.col.append(col)
        if self.with_uv:
            assert uv is not None
            self.uv.append(uv)
        self.count += pos.shape[0]

    def finish(self, tile: int) -> BuildingTileMesh | None:
        if not self.tri:
            return None
        return BuildingTileMesh(
            tile,
            np.concatenate(self.pos),
            np.concatenate(self.tri).astype(np.int64),
            np.concatenate(self.col) if self.with_colour else None,
            np.concatenate(self.uv) if self.with_uv else None,
        )


def _id_hash(building_id: str) -> int:
    return int.from_bytes(hashlib.sha256(building_id.encode("utf-8")).digest()[:8], "big")


def building_colours(b: Building) -> tuple[Rgb, Rgb]:
    """(wall, roof) colour for a building: a palette entry and a brightness variation
    of up to 6 % either way, both from SHA-256 of the stable ID."""
    rule = CLASS_RULES[rule_class(b)]
    h = _id_hash(b.id)
    wall = rule.walls[h % len(rule.walls)]
    roof = rule.roofs[(h >> 8) % len(rule.roofs)]
    k_wall = 0.94 + 0.12 * ((h >> 16) % 1000) / 999
    k_roof = 0.94 + 0.12 * ((h >> 32) % 1000) / 999

    def scale(c: Rgb, k: float) -> Rgb:
        return (min(round(c[0] * k), 255), min(round(c[1] * k), 255), min(round(c[2] * k), 255))

    return scale(wall, k_wall), scale(roof, k_roof)


def _shade(rgb: Rgb, normal: F64) -> U8:
    n = normal / max(float(np.linalg.norm(normal)), 1e-12)
    light = max(float(n @ np.asarray(SUN)), 0.0)
    k = SHADE_BASE + SHADE_GAIN * light
    c = np.clip(np.round(np.asarray(rgb, dtype=np.float64) * k), 0, 255).astype(np.uint8)
    return np.append(c, np.uint8(255)).astype(np.uint8)


def _walls(
    ring: F64,
    bottom: float,
    tops: F64,
    floor: float,
    storey: float,
    rgb: Rgb | None,
    out: _Builder,
    *,
    apex: Mapping[int, tuple[F64, float]] | None = None,
) -> None:
    """One quad per ring edge from ``bottom`` to ``tops`` (per vertex), facing to the
    right of the edge direction (outward for a counter-clockwise outer ring and for a
    clockwise hole). ``apex[k]``: edge k is a gable end with a ridge point (xy, z)."""
    n = len(ring)
    run = 0.0
    for k in range(n):
        a, b = ring[k], ring[(k + 1) % n]
        length = float(math.hypot(*(b - a)))
        if length < 1e-6:
            continue
        za, zb = float(tops[k]), float(tops[(k + 1) % n])
        corners = [(a, bottom, run), (b, bottom, run + length), (b, zb, run + length), (a, za, run)]
        if apex is not None and k in apex:
            p, z = apex[k]
            corners.insert(3, (p, z, run + float(math.hypot(*(p - a)))))
        pos = np.array([[c[0][0], c[0][1], c[1]] for c in corners], dtype=np.float64)
        tri = np.array([[0, j, j + 1] for j in range(1, len(corners) - 1)], dtype=np.int64)
        col = None
        if rgb is not None:
            normal = np.array([b[1] - a[1], -(b[0] - a[0]), 0.0])
            col = np.tile(_shade(rgb, normal), (len(corners), 1))
        uv = np.array(
            [[c[2] / FACADE_BAY_M, (c[1] - floor) / storey] for c in corners], dtype=np.float64
        )
        out.add(pos, tri, col, uv)
        run += length


def canopy_posts(outer: F64) -> F64:
    """(n, 2) post centres for a canopy: one inside every corner of the counter-clockwise
    ``outer`` ring and more along edges longer than ``CANOPY_POST_SPACING_M``, each
    ``CANOPY_POST_INSET_M`` inside the outline; posts closer than two post widths to an
    earlier one are left out."""
    n = len(outer)
    out: list[F64] = []
    for k in range(n):
        prev, cur, nxt = outer[k - 1], outer[k], outer[(k + 1) % n]
        e0, e1 = cur - prev, nxt - cur
        l0, l1 = float(np.hypot(*e0)), float(np.hypot(*e1))
        if l0 < 1e-6 or l1 < 1e-6:
            continue
        n0 = np.array([-e0[1], e0[0]]) / l0
        n1 = np.array([-e1[1], e1[0]]) / l1
        bis = n0 + n1
        bn = float(np.hypot(*bis))
        bis = n1 if bn < 1e-6 else bis / bn
        cos_half = max(float(np.dot(bis, n1)), 0.3)
        out.append(cur + bis * (CANOPY_POST_INSET_M / cos_half))
        extra = math.ceil(l1 / CANOPY_POST_SPACING_M) - 1
        for j in range(1, extra + 1):
            out.append(cur + e1 * (j / (extra + 1)) + n1 * CANOPY_POST_INSET_M)
    kept: list[F64] = []
    for q in out:
        if not point_in_ring(float(q[0]), float(q[1]), outer):
            continue
        if all(float(np.hypot(*(q - o))) >= 2 * CANOPY_POST_M for o in kept):
            kept.append(q)
    return np.array(kept, dtype=np.float64).reshape(-1, 2)


def _carriageways(roads: RoadGraph | None) -> tuple[F64, F64, F64]:
    """Segment starts, ends and half widths of every vehicle carriageway on the
    ground (bridges and tunnels left out)."""
    a: list[F64] = []
    b: list[F64] = []
    half: list[F64] = []
    for e in roads.edges if roads is not None else ():
        if not e.for_vehicles or e.bridge or e.tunnel:
            continue
        pts = np.asarray(e.points, dtype=np.float64)
        a.append(pts[:-1])
        b.append(pts[1:])
        half.append(np.full(pts.shape[0] - 1, e.width_m / 2.0))
    if not a:
        return np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0)
    return np.concatenate(a), np.concatenate(b), np.concatenate(half)


def off_carriageways(points: F64, lanes: tuple[F64, F64, F64]) -> F64:
    """The points that lie at least ``CANOPY_POST_ROAD_M`` outside every carriageway
    (``lanes`` from ``_carriageways``)."""
    a, b, half = lanes
    if points.shape[0] == 0 or a.shape[0] == 0:
        return points
    lo = points.min(axis=0) - half.max() - CANOPY_POST_ROAD_M
    hi = points.max(axis=0) + half.max() + CANOPY_POST_ROAD_M
    near = ((np.maximum(a, b) >= lo) & (np.minimum(a, b) <= hi)).all(axis=1)
    if not near.any():
        return points
    a, b, half = a[near], b[near], half[near]
    d = b - a
    len2 = np.maximum((d * d).sum(axis=1), 1e-12)
    rel = points[:, None, :] - a[None, :, :]
    t = np.clip((rel * d[None]).sum(axis=2) / len2[None], 0.0, 1.0)
    gap = np.hypot(*(rel - t[..., None] * d[None]).transpose(2, 0, 1)) - half[None]
    keep: F64 = points[(gap >= CANOPY_POST_ROAD_M).all(axis=1)]
    return keep


def _posts(centres: F64, bottom: float, top: float, rgb: Rgb | None, out: _Builder) -> None:
    """Square posts from ``bottom`` to ``top`` at ``centres``."""
    h = CANOPY_POST_M / 2.0
    for x, y in centres:
        ring = np.array([[x - h, y - h], [x + h, y - h], [x + h, y + h], [x - h, y + h]])
        _walls(ring, bottom, np.full(4, top), bottom, max(top - bottom, 1.0), rgb, out)


def _flat(
    rings: Sequence[F64],
    z: float,
    rgb: Rgb | None,
    out: _Builder,
    *,
    down: bool = False,
    tri: tuple[F64, I64] | None = None,
) -> bool:
    if tri is None:
        tri = triangulate(rings[0], rings[1:])
    if tri is None:
        return False
    pts, t = tri
    pos = np.column_stack([pts, np.full(len(pts), z)])
    if down:
        t = t[:, ::-1]
    col = None
    if rgb is not None:
        col = np.tile(_shade(rgb, np.array([0.0, 0.0, -1.0 if down else 1.0])), (len(pts), 1))
    uv = pts / ROOF_UV_M
    out.add(pos, t.copy(), col, uv)
    return True


def pitched_roof_collision(
    rect: F64,
    axis: F64,
    half_l: float,
    half_w: float,
    form: RoofForm,
    eave: float,
    top: float,
    overhang: float = 0.0,
    verge: float | None = None,
) -> tuple[F64, I64]:
    """Collision of a pitched roof as drawn (``_facademesh``: the roof planes out over
    the eaves overhang, the gable triangles in the end walls), so a player on the roof
    stands on its slopes, not on a flat lid at the eaves (docs/spikes/30). Gabled: two
    quads and two gables (6 triangles); hipped: two quads and two hips (6 triangles).
    ``verge``: the overhang past the ends of the ridge, when it differs from the eaves'
    (a terrace's roof ends flush on its party walls)."""
    centre = rect.mean(axis=0)
    ridge = top - eave
    o = max(overhang, 0.0)
    slope = ridge / max(half_w, 1e-6)
    e_l, e_w = half_l + (o if verge is None else max(verge, 0.0)), half_w + o
    ez = eave - o * slope
    inset = 0.0 if form == "gabled" else e_w
    width_axis = np.array([-axis[1], axis[0]])
    corners = [
        centre - axis * e_l - width_axis * e_w,
        centre + axis * e_l - width_axis * e_w,
        centre + axis * e_l + width_axis * e_w,
        centre - axis * e_l + width_axis * e_w,
    ]
    # The corner order of ``rectangle_ring`` (counter-clockwise from (-L, -W)).
    pp = [np.array([*c, ez]) for c in corners]
    r0 = centre - max(e_l - inset, 0.0) * axis
    r1 = centre + max(e_l - inset, 0.0) * axis
    q0, q1 = np.array([*r0, top]), np.array([*r1, top])
    # The ridge end nearer each roof corner.
    near = [q0 if float((c[:2] - centre) @ axis) < 0 else q1 for c in pp]
    faces: list[list[F64]] = []
    for k in range(4):
        a, b = pp[k], pp[(k + 1) % 4]
        qa, qb = near[k], near[(k + 1) % 4]
        if qa is qb:
            faces.append([a, b, qa])  # a hip or a gable end
        else:
            faces.append([a, b, qb, qa])
    pos: list[F64] = []
    tris: list[list[int]] = []
    for face in faces:
        pts = np.array(face, dtype=np.float64)
        keep = [0] + [k for k in range(1, len(pts)) if np.linalg.norm(pts[k] - pts[k - 1]) > 1e-9]
        pts = pts[keep]
        if len(pts) > 3 and np.linalg.norm(pts[-1] - pts[0]) <= 1e-9:
            pts = pts[:-1]
        if len(pts) < 3:
            continue
        if form == "gabled" and len(pts) == 3:
            # The gable end: a wall triangle from the eaves line (no overhang) to the
            # ridge, in the end wall's plane.
            a, b = pts[0][:2], pts[1][:2]
            mid = (a + b) / 2.0
            back = centre + axis * float((mid - centre) @ axis) * (half_l / max(e_l, 1e-9))
            shrink = half_w / max(e_w, 1e-9)
            a2 = back + (a - mid) * shrink
            b2 = back + (b - mid) * shrink
            apex = np.array([*back, top])
            pts = np.array([[*a2, eave], [*b2, eave], apex])
        base = sum(len(x) for x in pos)
        n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        for j in range(1, len(pts) - 1):
            t = [base, base + j, base + j + 1]
            tris.append(t if n[2] >= 0 else [t[0], t[2], t[1]])
        pos.append(pts)
    return np.vstack(pos), np.asarray(tris, dtype=np.int64)


def _pitched_roof(
    rect: F64,
    axis: F64,
    half_l: float,
    half_w: float,
    form: RoofForm,
    eave: float,
    ridge: float,
    rgb: Rgb,
    out: _Builder,
) -> None:
    centre = rect.mean(axis=0)
    inset = 0.0 if form == "gabled" else min(half_w, half_l)
    r0 = centre - (half_l - inset) * axis
    r1 = centre + (half_l - inset) * axis
    p = [np.array([*c, eave]) for c in rect]
    q0, q1 = np.array([*r0, eave + ridge]), np.array([*r1, eave + ridge])
    faces = [[p[0], p[1], q1, q0], [p[2], p[3], q0, q1]]
    if form == "hipped":
        faces += [[p[1], p[2], q1], [p[3], p[0], q0]]
    for face in faces:
        pts = np.array(face, dtype=np.float64)
        # A square plan hips to a point: drop the repeated ridge corner.
        keep = [0] + [k for k in range(1, len(pts)) if np.linalg.norm(pts[k] - pts[k - 1]) > 1e-9]
        pts = pts[keep]
        if len(pts) > 3 and np.linalg.norm(pts[-1] - pts[0]) <= 1e-9:
            pts = pts[:-1]
        e0, e1 = pts[0], pts[1]
        d = (e1 - e0) / max(float(np.linalg.norm(e1 - e0)), 1e-12)
        rel = pts - e0
        u = rel @ d
        v = np.linalg.norm(rel - np.outer(u, d), axis=1)
        normal = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        tri = np.array([[0, j, j + 1] for j in range(1, len(pts) - 1)], dtype=np.int64)
        if normal[2] < 0:
            tri = tri[:, ::-1]
            normal = -normal
        out.add(
            pts,
            tri,
            np.tile(_shade(rgb, normal), (len(pts), 1)),
            np.column_stack([u, v]) / ROOF_UV_M,
        )


def _in_reach(pos: F64, origin: tuple[float, float, float]) -> bool:
    return bool((np.abs(pos - np.asarray(origin)) <= COL_REACH_M).all())


def _weld(pos: F64, tri: I64) -> tuple[F64, I64]:
    """Merge vertices at the same position (to 1 mm), dropping triangles that collapse.
    Collision needs no per-face vertices."""
    key = np.round(pos * 1000.0).astype(np.int64)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    order = np.argsort(first)
    rank = np.empty_like(order)
    rank[order] = np.arange(order.size)
    new_tri = rank[inverse.reshape(-1)][tri]
    keep = (
        (new_tri[:, 0] != new_tri[:, 1])
        & (new_tri[:, 1] != new_tri[:, 2])
        & (new_tri[:, 0] != new_tri[:, 2])
    )
    out_pos: F64 = pos[np.sort(first)]
    return out_pos, new_tri[keep].astype(np.int64)


def _clip_poly(poly: list[F64], axis: int, value: float, keep_above: bool) -> list[F64]:
    out: list[F64] = []
    n = len(poly)
    for i in range(n):
        cur, nxt = poly[i], poly[(i + 1) % n]
        cin = cur[axis] >= value if keep_above else cur[axis] <= value
        nin = nxt[axis] >= value if keep_above else nxt[axis] <= value
        if cin:
            out.append(cur)
        if cin != nin:
            t = (value - cur[axis]) / (nxt[axis] - cur[axis])
            out.append(cur + t * (nxt - cur))
    return out


def _split_by_tiles(
    pos: F64, tri: I64, lo: float, tile_m: float, per_side: int
) -> dict[int, tuple[F64, I64]]:
    """Cut triangles at the tile lines; (positions, triangles) per tile index."""
    acc: dict[int, tuple[list[F64], list[list[int]], int]] = {}
    for t in tri:
        verts = [pos[i] for i in t]
        xs = [v[0] for v in verts]
        ys = [v[1] for v in verts]
        c0 = max(math.floor((min(xs) - lo) / tile_m), 0)
        c1 = min(math.ceil((max(xs) - lo) / tile_m) - 1, per_side - 1)
        r0 = max(math.floor((min(ys) - lo) / tile_m), 0)
        r1 = min(math.ceil((max(ys) - lo) / tile_m) - 1, per_side - 1)
        for col in range(c0, max(c1, c0) + 1):
            strip = _clip_poly(verts, 0, lo + col * tile_m, True)
            strip = _clip_poly(strip, 0, lo + (col + 1) * tile_m, False)
            if len(strip) < 3:
                continue
            for row in range(r0, max(r1, r0) + 1):
                piece = _clip_poly(strip, 1, lo + row * tile_m, True)
                piece = _clip_poly(piece, 1, lo + (row + 1) * tile_m, False)
                if len(piece) < 3:
                    continue
                key = row * per_side + col
                pts, tris, count = acc.setdefault(key, ([], [], 0))
                pts += piece
                tris += [[count, count + j, count + j + 1] for j in range(1, len(piece) - 1)]
                acc[key] = (pts, tris, count + len(piece))
    out: dict[int, tuple[F64, I64]] = {}
    for key in sorted(acc):
        pts, tris, _ = acc[key]
        p = np.asarray(pts, dtype=np.float64)
        t = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
        a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
        area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
        t = t[area > 1e-9]
        if t.size:
            out[key] = _weld(p, t)
    return out


def _lod_ring(outer: F64) -> F64:
    simple = simplify_rings([outer], LOD_SIMPLIFY_M, max_area_change=0.15)
    if simple is not None and len(simple[0]) <= LOD_MAX_POINTS:
        return simple[0]
    centre, axis, half_l, half_w = oriented_rectangle(outer)
    return rectangle_ring(centre, axis, half_l, half_w)


MOVE_MIN_M = 0.5
"""A door of ``move_doors`` moves down only when it stands this far over the ground."""
DOOR_GROUND_PROBE_M = 1.0
"""The ground in front of a door is read this far out from the wall."""


@dataclass(eq=False)
class _Piece:
    """What one building adds to ``build_building_meshes``' output, in the order the
    building adds it (see ``_building_piece``). Merged in building-ID order, the pieces
    give the same output as one loop over the buildings writing into shared lists."""

    moves: bool
    """Whether the building was in ``move_doors`` when the piece was made."""
    skipped: list[tuple[str, str]] = field(default_factory=list)
    squared: list[tuple[str, float]] = field(default_factory=list)
    flattened: list[tuple[str, str]] = field(default_factory=list)
    excluded: list[tuple[str, str]] = field(default_factory=list)
    split: list[tuple[str, int]] = field(default_factory=list)
    moved_doors: list[tuple[str, float]] = field(default_factory=list)
    door_spots: list[DoorSpot] = field(default_factory=list)
    canopy_runs: list[CanopyRun] = field(default_factory=list)
    unit_doors: list[UnitDoor] = field(default_factory=list)
    colour: tuple[Rgb, Rgb] | None = None
    extras: dict[str, int] = field(default_factory=dict)
    looks: list[tuple[int, LookBuilder]] = field(default_factory=list)
    """Textured detailed faces: (tile, builder with the piece's own look registry)."""
    detail: list[tuple[int, F64, I64, U8 | None, F64 | None]] = field(default_factory=list)
    collision: list[tuple[int, F64, I64]] = field(default_factory=list)
    lod: list[tuple[int, F64, I64, U8 | None]] = field(default_factory=list)
    standing: Standing | None = None


@dataclass(eq=False)
class _Context:
    """The inputs every building of one ``build_building_meshes`` call reads."""

    h: F64
    spec: GridSpec
    spacing: float
    lod_h: F64 | None
    lod_spec: GridSpec | None
    lo: float
    tile_m: float
    per_side: int
    extent: tuple[float, float]
    lanes: tuple[F64, F64, F64]
    textured: bool
    styles: Mapping[str, BuildingStyle] | None
    looks: FacadeLooks | None
    replaced: frozenset[str]
    door_move_rise_m: float
    skirts: Mapping[str, tuple[F64, float]] | None
    min_floors: Mapping[str, float] | None
    party: Callable[[str, F64, F64], bool] | None
    shade: Shade
    origins: dict[int, tuple[float, float, float]]
    """``tile_origin`` per tile, filled as tiles are met (a pure function of the grid)."""

    def __getstate__(self) -> dict[str, Any]:
        # Sent to a worker process (``PieceRunner``): the stand-in grid goes as its
        # stride and is made the same view of the grid there again.
        state = dict(self.__dict__)
        if self.lod_h is not None:
            assert self.lod_spec is not None
            state["lod_h"] = round(self.lod_spec.spacing / self.spacing)
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        stride = state["lod_h"]
        if stride is not None:
            state["lod_h"] = state["h"][::stride, ::stride]
        self.__dict__.update(state)

    def origin(self, tile: int) -> tuple[float, float, float]:
        if tile not in self.origins:
            self.origins[tile] = tile_origin(
                tile, self.h, self.spacing, tile_m=self.tile_m, extent=self.extent
            )
        return self.origins[tile]


class BuildingMeshReuse:
    """Carries one ``build_building_meshes`` call's per-building results to a later call
    with the same inputs but other ``move_doors`` (the pipeline's second pass for high
    doors with no stair, docs/spikes/30): that call redoes only the buildings whose
    ``move_doors`` membership changed and takes every other building's result as it
    was. The inputs must be the same objects holding the same values (as
    ``streetglue.Prepared.matches`` asks); otherwise every building is done again."""

    def __init__(self) -> None:
        self._key: tuple[Any, ...] | None = None
        self._heights: F64 | None = None
        self._pieces: dict[str, _Piece] = {}
        self._party: Callable[[str, F64, F64], bool] | None = None
        self._origins: dict[int, tuple[float, float, float]] = {}

    @staticmethod
    def _snapshot(mapping: Mapping[str, Any] | None) -> tuple[Any, ...] | None:
        return None if mapping is None else tuple(mapping.items())

    @staticmethod
    def _same(a: Any, b: Any) -> bool:
        """Element by element: the same objects (tuples of items compared in turn)."""
        if isinstance(a, tuple) and isinstance(b, tuple):
            return len(a) == len(b) and all(
                BuildingMeshReuse._same(x, y) for x, y in zip(a, b, strict=True)
            )
        return a is b

    def matches(self, key: tuple[Any, ...], heights: F64) -> bool:
        if self._key is None or self._heights is None:
            return False
        buildings, values, objects = key
        old_b, old_values, old_objects = self._key
        return (
            len(buildings) == len(old_b)
            and all(x is y for x, y in zip(buildings, old_b, strict=True))
            and values == old_values
            and self._same(objects, old_objects)
            and heights.shape == self._heights.shape
            and np.array_equal(heights, self._heights, equal_nan=True)
        )

    def store(
        self,
        key: tuple[Any, ...],
        heights: F64,
        pieces: dict[str, _Piece],
        party: Callable[[str, F64, F64], bool] | None,
        origins: dict[int, tuple[float, float, float]],
    ) -> None:
        if self._heights is None or not (
            heights.shape == self._heights.shape
            and np.array_equal(heights, self._heights, equal_nan=True)
        ):
            self._heights = np.array(heights, dtype=np.float64, copy=True)
        self._key = key
        self._pieces = pieces
        self._party = party
        self._origins = origins


def _reuse_key(
    buildings: Sequence[Building],
    spacing: float,
    origin: tuple[float, float],
    lod_stride: int | None,
    tile_m: float,
    extent: tuple[float, float],
    roads: RoadGraph | None,
    styles: Mapping[str, BuildingStyle] | None,
    looks: FacadeLooks | None,
    replaced: frozenset[str],
    door_move_rise_m: float,
    skirts: Mapping[str, tuple[F64, float]] | None,
    min_floors: Mapping[str, float] | None,
) -> tuple[Any, ...]:
    values = (
        float(spacing),
        (float(origin[0]), float(origin[1])),
        lod_stride,
        float(tile_m),
        (float(extent[0]), float(extent[1])),
        frozenset(replaced),
        float(door_move_rise_m),
        None if min_floors is None else tuple((k, float(v)) for k, v in min_floors.items()),
    )
    snap = BuildingMeshReuse._snapshot
    objects = (
        roads,
        styles,
        snap(styles),
        looks,
        skirts,
        None if skirts is None else tuple((k, v[0], v[1]) for k, v in skirts.items()),
    )
    return (tuple(buildings), values, objects)


PieceRunner = Callable[[Any, Sequence[tuple[Building, bool]]], Iterable[Any]]
"""Makes the pieces of ``build_building_meshes``: called with the call's shared context
and the (building, moves) pairs whose pieces are needed, it yields
``piece_batch(context, [pair])[0]`` for each pair, in the order given."""


def serial_pieces(ctx: Any, items: Sequence[tuple[Building, bool]]) -> Iterator[Any]:
    """The pieces one by one in this process (the default ``PieceRunner``)."""
    for b, moves in items:
        yield _building_piece(b, ctx, moves)


def piece_batch(ctx: Any, items: Sequence[tuple[Building, bool]]) -> list[Any]:
    """The pieces of a run of (building, moves) pairs, in their order: what a worker
    process does with its share of a ``PieceRunner``'s pairs."""
    return [_building_piece(b, ctx, moves) for b, moves in items]


def build_building_meshes(
    buildings: Sequence[Building],
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    *,
    lod_stride: int | None = None,
    tile_m: float = TILE_M,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    roads: RoadGraph | None = None,
    styles: Mapping[str, BuildingStyle] | None = None,
    looks: FacadeLooks | None = None,
    replaced: frozenset[str] = frozenset(),
    door_move_rise_m: float = 0.0,
    move_doors: frozenset[str] = frozenset(),
    skirts: Mapping[str, tuple[F64, float]] | None = None,
    min_floors: Mapping[str, float] | None = None,
    reuse: BuildingMeshReuse | None = None,
    piece_runner: PieceRunner | None = None,
) -> BuildingMeshes:
    """Per-tile detailed, collision and stand-in meshes (after ``decide_roofs``).

    ``door_move_rise_m`` (textured only; 0 never): a door whose floor stands more than
    this over the ground just outside it is drawn down its wall at that ground
    (``facade_building(door_low=)``), so it needs no stair (docs/spikes/30). The doors
    of ``move_doors`` (building IDs: high doors for which no stair fits) move down too
    whenever they stand more than ``MOVE_MIN_M`` over the ground.

    With ``styles`` (``saearth.generate.building_style.choose_styles``) and ``looks``
    (``saearth.generate.facades.build_facade_looks``) the detailed meshes are textured:
    facades in bays and storeys, textured roofs and the extras of the style (see
    ``saearth.generate._facademesh``), each triangle with a look key, vertex colours at
    game brightness; the stand-in boxes and ``BuildingMeshes.colours`` take the colours
    the textures read as. Without them, the vertex-colour buildings of before.

    Buildings in ``replaced`` (stock stand-ins, ``saearth.generate.standins``) get no
    detailed mesh and no collision; they keep their stand-in box and ``standing``.
    ``skirts`` (building ID -> the stock model's footprint ring and floor height) gives
    such a building a foundation strip, drawn and colliding, from the model's floor to
    below the ground wherever the ground under its outline lies lower
    (``standin_pad.skirt``, docs/spikes/54).

    With ``roads`` a canopy gets no post inside a vehicle carriageway (half the drawn
    width either side of the centreline plus ``CANOPY_POST_ROAD_M``): a drive-through
    roof stands on the posts outside its lane, never on one in it.

    ``heights[row, col]`` is the final grid at ``origin + (col, row) * spacing`` (after
    road grading and water carving), real metres. ``lod_stride``: the stand-in terrain
    uses every ``lod_stride``-th sample; the stand-in boxes then also reach below that
    coarser ground. A building goes to the tile holding its footprint centroid, whole.
    Collision vertices are checked against ``tile_origin`` (``COL_REACH_M``). A building
    whose collision would reach beyond that range (in practice a factory several hundred
    metres long) has its collision cut at the tile lines and shared out to the tiles it
    covers (``BuildingMeshes.collision_split``); if a piece is still out of range (only
    possible in height) the building is drawn without collision and listed in
    ``collision_excluded``.

    ``reuse`` (``BuildingMeshReuse``): a call with the same inputs as the one before it
    on the same ``reuse``, other than ``move_doors``, takes the earlier results of the
    buildings whose ``move_doors`` membership is unchanged; the output is the same as
    without it.

    Each building is worked out on its own (``_building_piece``, reading only the
    building, the grid and the shared inputs above) and the pieces are merged in
    building-ID order. ``piece_runner`` (``PieceRunner``; by default ``serial_pieces``,
    in this process) makes the pieces: the build hands one that makes them in worker
    processes (``saearth.build.buildingwork``). The output does not depend on which.
    """
    h = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(float(spacing), float(origin[0]), float(origin[1]), h.shape[0], h.shape[1])
    lod_h = None
    lod_spec = None
    if lod_stride is not None and lod_stride > 1:
        lod_h = h[::lod_stride, ::lod_stride]
        lod_spec = GridSpec(spacing * lod_stride, spec.x0, spec.y0, lod_h.shape[0], lod_h.shape[1])
    lo, hi = extent
    per_side = round((hi - lo) / tile_m)
    textured = styles is not None and looks is not None
    reuse_key = None
    old: dict[str, _Piece] = {}
    party = None
    origins: dict[int, tuple[float, float, float]] = {}
    if reuse is not None:
        reuse_key = _reuse_key(
            buildings,
            spacing,
            origin,
            lod_stride,
            tile_m,
            extent,
            roads,
            styles,
            looks,
            replaced,
            door_move_rise_m,
            skirts,
            min_floors,
        )
        if reuse.matches(reuse_key, h):
            old = reuse._pieces
            party = reuse._party
            origins = reuse._origins
    if party is None and textured:
        party = _party_test(buildings)
    ctx = _Context(
        h,
        spec,
        float(spacing),
        lod_h,
        lod_spec,
        lo,
        tile_m,
        per_side,
        extent,
        _carriageways(roads),
        textured,
        styles,
        looks,
        replaced,
        door_move_rise_m,
        skirts,
        min_floors,
        party,
        Shade(SUN, SHADE_BASE, SHADE_GAIN),
        origins,
    )

    detail: dict[int, _Builder] = {}
    collision: dict[int, _Builder] = {}
    lod: dict[int, _Builder] = {}
    standing: list[Standing] = []
    skipped: list[tuple[str, str]] = []
    excluded: list[tuple[str, str]] = []
    squared: list[tuple[str, float]] = []
    flattened: list[tuple[str, str]] = []
    split: list[tuple[str, int]] = []
    registry: dict[str, int] = {}
    tdetail: dict[int, LookBuilder] = {}
    extras: dict[str, int] = {}
    door_spots: list[DoorSpot] = []
    canopy_runs: list[CanopyRun] = []
    unit_doors: list[UnitDoor] = []
    moved_doors: list[tuple[str, float]] = []
    colours: dict[str, tuple[Rgb, Rgb]] = {}
    pieces: dict[str, _Piece] = {}

    order = sorted(buildings, key=lambda x: x.id)
    todo = []
    for b in order:
        moves = b.id in move_doors
        piece = old.get(b.id)
        if piece is None or piece.moves != moves:
            todo.append((b, moves))
    # The pieces to make, made in this order (by ``piece_runner`` maybe in other
    # processes) and taken one by one as the merge below reaches their building.
    made = iter((piece_runner or serial_pieces)(ctx, todo))
    for b in order:
        moves = b.id in move_doors
        piece = old.get(b.id)
        if piece is None or piece.moves != moves:
            piece = next(made)
        else:
            beat()
        pieces[b.id] = piece
        # Merge, in the order the building added its parts.
        skipped += piece.skipped
        squared += piece.squared
        flattened += piece.flattened
        excluded += piece.excluded
        split += piece.split
        moved_doors += piece.moved_doors
        door_spots += piece.door_spots
        canopy_runs += piece.canopy_runs
        unit_doors += piece.unit_doors
        if piece.colour is not None:
            colours[b.id] = piece.colour
        for name, count in piece.extras.items():
            extras[name] = extras.get(name, 0) + count
        for tile, one in piece.looks:
            # The piece's look keys into the shared registry in the order the building
            # first used them, as one shared registry would have numbered them.
            lut = np.array(
                [registry.setdefault(k, len(registry)) for k in one.registry], dtype=np.int64
            )
            tb = tdetail.setdefault(tile, LookBuilder(registry))
            shift = tb.count
            for pos, tri, col, uv, lk in zip(
                one.pos, one.tri, one.col, one.uv, one.looks, strict=True
            ):
                tb.pos.append(pos)
                tb.tri.append(tri + shift)
                tb.col.append(col)
                tb.uv.append(uv)
                tb.looks.append(lut[lk] if lut.size else lk)
            tb.count += one.count
        for d_tile, d_pos, d_tri, d_col, d_uv in piece.detail:
            detail.setdefault(d_tile, _Builder(True, True)).add(d_pos, d_tri, d_col, d_uv)
        for c_tile, c_pos, c_tri in piece.collision:
            collision.setdefault(c_tile, _Builder(False, False)).add(c_pos, c_tri)
        for l_tile, l_pos, l_tri, l_col in piece.lod:
            lod.setdefault(l_tile, _Builder(False, True)).add(l_pos, l_tri, l_col)
        if piece.standing is not None:
            standing.append(piece.standing)
    if reuse is not None and reuse_key is not None:
        reuse.store(reuse_key, h, pieces, party, origins)

    def done(builders: dict[int, _Builder]) -> dict[int, BuildingTileMesh]:
        out: dict[int, BuildingTileMesh] = {}
        for key in sorted(builders):
            mesh = builders[key].finish(key)
            if mesh is not None:
                out[key] = mesh
        return out

    detail_out = done(detail)
    if textured:
        for key in sorted(tdetail):
            lb = tdetail[key]
            if lb.tri:
                detail_out[key] = BuildingTileMesh(
                    key,
                    np.concatenate(lb.pos),
                    np.concatenate(lb.tri).astype(np.int64),
                    np.concatenate(lb.col),
                    np.concatenate(lb.uv),
                    np.concatenate(lb.looks).astype(np.int64),
                )
    names = sorted(registry, key=lambda k: registry[k])
    return BuildingMeshes(
        detail_out,
        done(collision),
        done(lod),
        tuple(standing),
        tuple(skipped),
        tuple(excluded),
        tuple(squared),
        tuple(flattened),
        tuple(split),
        tuple(names) if textured else (),
        colours,
        dict(sorted(extras.items())),
        tuple(door_spots),
        tuple(moved_doors),
        tuple(canopy_runs),
        tuple(unit_doors),
    )


def _same_rings(a: Sequence[F64], b: Sequence[F64]) -> bool:
    """The same rings to the bit (``ground_extremes`` of one is then that of the other)."""
    return len(a) == len(b) and all(
        x is y or (x.dtype == y.dtype and x.shape == y.shape and x.tobytes() == y.tobytes())
        for x, y in zip(a, b, strict=True)
    )


def _building_piece(b: Building, ctx: _Context, moves: bool) -> _Piece:
    """One building's part of ``build_building_meshes`` (``moves``: the building is in
    its ``move_doors``). Reads only the building and ``ctx``; ``ctx.origins`` is a cache
    of a pure function."""
    beat()
    piece = _Piece(moves)
    memo: dict[tuple[tuple[str, tuple[int, ...], bytes], ...], tuple[F64, I64] | None] = {}

    def triangulate(outer: F64, holes: Sequence[F64] = ()) -> tuple[F64, I64] | None:
        # The building's rings are triangulated several times over (the textured
        # checks, the roof, collision, the stand-in): once per set of rings, by their
        # exact values. Callers never write to the arrays it returns.
        key = tuple((r.dtype.str, r.shape, r.tobytes()) for r in (outer, *holes))
        if key not in memo:
            memo[key] = _triangulate(outer, holes)
        return memo[key]

    h, spec, lo, tile_m, per_side = ctx.h, ctx.spec, ctx.lo, ctx.tile_m, ctx.per_side
    textured, styles, looks, replaced = ctx.textured, ctx.styles, ctx.looks, ctx.replaced
    skirts, lanes = ctx.skirts, ctx.lanes
    lod_h, lod_spec = ctx.lod_h, ctx.lod_spec
    if b.roof is None or b.eave_m is None or b.height_m is None or b.levels is None:
        raise ValueError(f"{b.id}: decide_heights and decide_roofs must run first")
    if b.has_parts:
        piece.skipped.append((b.id, "outline drawn by its building:part pieces"))
        return piece
    cx, cy = b.centroid
    col = min(max(math.floor((cx - lo) / tile_m), 0), per_side - 1)
    row = min(max(math.floor((cy - lo) / tile_m), 0), per_side - 1)
    tile = row * per_side + col
    wall_rgb, roof_rgb = building_colours(b)
    form = b.roof
    rect_info = None
    if form in ("gabled", "hipped"):
        centre, axis, half_l, half_w = oriented_rectangle(b.outer)
        rect = rectangle_ring(centre, axis, half_l, half_w)
        rect_info = (rect, axis, half_l, half_w)
        if b.ridge_across or b.row_trim is not None:
            # The roof's own frame (``roof_frame``): the same rectangle with its
            # ridge across the long side, its ends cut back to meet the
            # neighbours' roofs. The walls stay on ``rect`` as drawn.
            _, r_axis, r_l, r_w = roof_frame(b)
            rect_info = (rectangle_ring(centre, r_axis, r_l, r_w), r_axis, r_l, r_w)
        drawn: tuple[F64, ...] = (rect,)
        piece.squared.append((b.id, 100.0 * (4 * half_l * half_w - b.area_m2) / b.area_m2))
    else:
        drawn = simplify_rings(b.rings, SIMPLIFY_M) or b.rings
    g_min, g_max = ground_extremes(drawn, h, spec)
    floor = g_max
    if ctx.min_floors is not None and b.id in ctx.min_floors:
        # A building on a pier deck stands on the deck, not on the bed below it
        # (``saearth.generate.piers``, docs/spikes/81).
        floor = max(floor, float(ctx.min_floors[b.id]))
    base = g_min - FOUNDATION_M
    eave_z = floor + b.eave_m
    top_z = floor + b.height_m
    storey = max(b.eave_m / max(b.levels, 1.0), 1.0)

    style = styles.get(b.id) if styles is not None else None
    extra_col: list[tuple[F64, I64]] = []
    # Where a walk-out basement's facade ends and its foundation starts (None: no
    # walk-out); the stand-in model below takes the same split (docs/spikes/100).
    walk_low: float | None = None
    found_rgb: Rgb | None = None
    if textured and style is not None and looks is not None:
        wall_c, roof_c = lod_colours(style, looks)
        wall_rgb = (
            min(round(wall_c[0]), 255),
            min(round(wall_c[1]), 255),
            min(round(wall_c[2]), 255),
        )
        roof_rgb = (
            min(round(roof_c[0]), 255),
            min(round(roof_c[1]), 255),
            min(round(roof_c[2]), 255),
        )
        g_band = ground_band_m(b)
        upper_storey = (b.eave_m - g_band) / max(b.levels - 1.0, 1.0) if b.levels > 1 else storey
        placed = Placed(floor, base, eave_z, top_z, max(upper_storey, 1.0), g_band, g_min)
        posts = off_carriageways(canopy_posts(drawn[0]), lanes) if form == "slab" else None
        if form == "slab" and triangulate(drawn[0], drawn[1:]) is None:
            piece.skipped.append((b.id, "canopy did not triangulate"))
            return piece
        if form == "flat" and triangulate(drawn[0], drawn[1:]) is None:
            if triangulate(drawn[0]) is None:
                piece.skipped.append((b.id, "footprint did not triangulate"))
                return piece
            piece.flattened.append((b.id, "courtyard roof did not triangulate; roofed over"))
        upper_spec = looks.specs.get(f"f/{style.facade}/upper")
        bay = 3.0
        if upper_spec is not None and not upper_spec.metric:
            bay = upper_spec.width_m
        elif upper_spec is not None:
            bay = _facade_bay(style.facade, looks)
        one = LookBuilder({})
        door_at = door_point(b, style.front)
        door_low = None
        ground_at = None
        if style.store and form == "flat":
            # A shopping centre stands on the ground in front of its main door, not
            # on the highest ground under its outline (the elevation data's own
            # bump of its roof); its bays stand on their own ground
            # (docs/spikes/99).
            def ground_at(pts: F64) -> F64:
                return sample_triangles(h, spec, pts[:, 0], pts[:, 1])

            if door_at is not None:
                dx, dy, ux, uy = door_at
                g_door = float(
                    ground_at(
                        np.array([[dx + ux * STORE_FLOOR_PROBE_M, dy + uy * STORE_FLOOR_PROBE_M]])
                    )[0]
                )
                floor = min(max(g_door, g_min), g_max)
                eave_z = floor + b.eave_m
                top_z = floor + b.height_m
                placed = Placed(floor, base, eave_z, top_z, placed.storey, g_band, g_min)
        elif (ctx.door_move_rise_m > 0 or moves) and door_at is not None and form != "slab":
            dx, dy, ux, uy = door_at
            g_out = float(
                sample_triangles(
                    h,
                    spec,
                    np.array([dx + ux * DOOR_GROUND_PROBE_M]),
                    np.array([dy + uy * DOOR_GROUND_PROBE_M]),
                )[0]
            )
            limit = MOVE_MIN_M if moves else ctx.door_move_rise_m
            if floor - g_out > limit:
                door_low = g_out
                piece.moved_doors.append((b.id, round(floor - g_out, 2)))
        if (
            b.id not in replaced
            and not style.store
            and form != "slab"
            and floor - g_min > WALKOUT_M
            and "x/foundation" in looks.specs
        ):
            walk_low = walkout_bottom(floor, base, placed.storey)
            fr = looks["x/foundation"].reading
            found_rgb = (min(round(fr[0]), 255), min(round(fr[1]), 255), min(round(fr[2]), 255))
        if b.id in replaced:
            sk = (skirts or {}).get(b.id)
            skirt_mesh = skirt(sk[0], sk[1], h, spec) if sk is not None else None
            if skirt_mesh is not None and "x/foundation" in looks.specs:
                painter = Painter(
                    one,
                    looks,
                    ctx.shade,
                    wall_paint=(128, 128, 128),
                    roof_paint=(128, 128, 128),
                    counter=piece.extras,
                )
                painter.what = "skirt"
                fspec = looks.specs["x/foundation"]
                for t in skirt_mesh.triangles[::2]:
                    quad = skirt_mesh.positions[[t[0], t[1], t[2], t[0] + 3]]
                    run = skirt_mesh.runs[[t[0], t[1], t[2], t[0] + 3]]
                    uv = np.column_stack([run / fspec.width_m, -quad[:, 2] / fspec.height_m])
                    painter.face(quad, uv, "x/foundation")
                piece.looks.append((tile, one))
        else:
            extra_col = facade_building(
                b,
                style,
                looks,
                drawn,
                rect_info,
                placed,
                ctx.shade,
                one,
                piece.extras,
                party=ctx.party,
                bay_m=bay,
                canopy_posts=posts,
                door_at=door_at,
                door_out=piece.door_spots,
                door_low=door_low,
                ground_at=ground_at,
                canopy_out=piece.canopy_runs,
                unit_door_out=piece.unit_doors,
                tri_fn=triangulate,
            )
            piece.looks.append((tile, one))
    piece.colour = (wall_rgb, roof_rgb)
    # Detailed model.
    dmesh = _Builder(with_uv=True, with_colour=True)
    if textured:
        pass
    elif form == "slab":
        bottom = floor + b.min_height_m
        tri = triangulate(drawn[0], drawn[1:])
        if tri is None:
            piece.skipped.append((b.id, "canopy did not triangulate"))
            return piece
        _flat(drawn, eave_z, roof_rgb, dmesh, tri=tri)
        _flat(drawn, bottom, roof_rgb, dmesh, down=True, tri=tri)
        for ring in drawn:
            _walls(ring, bottom, np.full(len(ring), eave_z), floor, storey, wall_rgb, dmesh)
        posts = off_carriageways(canopy_posts(drawn[0]), lanes)
        _posts(posts, base, bottom, wall_rgb, dmesh)
    elif rect_info is not None:
        rect, axis, half_l, half_w = rect_info
        ridge = b.height_m - b.eave_m
        apex = None
        if form == "gabled":
            centre = rect.mean(axis=0)
            apex = {
                1: (centre + half_l * axis, top_z),
                3: (centre - half_l * axis, top_z),
            }
        bottom = base if b.min_height_m <= 0 else floor + b.min_height_m
        _walls(rect, bottom, np.full(4, eave_z), floor, storey, wall_rgb, dmesh, apex=apex)
        _pitched_roof(rect, axis, half_l, half_w, form, eave_z, ridge, roof_rgb, dmesh)
    else:
        bottom = base if b.min_height_m <= 0 else floor + b.min_height_m
        tri = triangulate(drawn[0], drawn[1:])
        if tri is None and len(drawn) > 1:
            tri = triangulate(drawn[0])
            if tri is not None:
                piece.flattened.append((b.id, "courtyard roof did not triangulate; roofed over"))
        if tri is None:
            piece.skipped.append((b.id, "footprint did not triangulate"))
            return piece
        for ring in drawn:
            _walls(ring, bottom, np.full(len(ring), eave_z), floor, storey, wall_rgb, dmesh)
        _flat(drawn, eave_z, roof_rgb, dmesh, tri=tri)
        if b.min_height_m > 0:
            _flat(drawn, bottom, roof_rgb, dmesh, down=True, tri=tri)
    if not textured and b.id in replaced and (skirts or {}).get(b.id) is not None:
        sk = (skirts or {})[b.id]
        plain_skirt = skirt(sk[0], sk[1], h, spec)
        if plain_skirt is not None:
            n_sk = plain_skirt.positions.shape[0]
            normals = np.zeros((n_sk, 3))
            sk_col = np.empty((n_sk, 4), dtype=np.uint8)
            for k in range(0, n_sk, 4):
                q = plain_skirt.positions[k : k + 4]
                normals[k] = np.cross(q[1] - q[0], q[2] - q[0])
                sk_col[k : k + 4] = _shade(wall_rgb, normals[k])
            sk_uv = np.column_stack(
                [plain_skirt.runs / FACADE_BAY_M, plain_skirt.positions[:, 2] - sk[1]]
            )
            piece.detail.append((tile, plain_skirt.positions, plain_skirt.triangles, sk_col, sk_uv))
    if not textured and b.id not in replaced:
        dfinal = dmesh.finish(tile)
        assert dfinal is not None
        piece.detail.append((tile, dfinal.positions, dfinal.triangles, dfinal.colors, dfinal.uvs))

    # Collision: walls and the roof as drawn (pitched roofs as their slopes and
    # gables, flat roofs as a flat top; canopies: the slab's top and bottom).
    tile_origin_here = ctx.origin(tile)
    cmesh = _Builder(with_uv=False, with_colour=False)
    col_rings = (
        drawn if rect_info is not None else (simplify_rings(drawn, COLLISION_SIMPLIFY_M) or drawn)
    )
    c_tri = triangulate(col_rings[0], col_rings[1:]) or triangulate(col_rings[0])
    if b.id in replaced:
        sk = (skirts or {}).get(b.id)
        skirt_col = skirt(sk[0], sk[1], h, spec) if sk is not None else None
        if skirt_col is not None:
            cmesh.add(skirt_col.positions, skirt_col.triangles)
            sk_final = cmesh.finish(tile)
            if sk_final is not None:
                sk_pos, sk_tri = _weld(sk_final.positions, sk_final.triangles)
                if _in_reach(sk_pos, tile_origin_here):
                    piece.collision.append((tile, sk_pos, sk_tri))
    elif c_tri is not None:
        if form == "slab":
            bottom = floor + b.min_height_m
            _flat(col_rings, eave_z, None, cmesh, tri=c_tri)
            _flat(col_rings, bottom, None, cmesh, down=True, tri=c_tri)
            _posts(off_carriageways(canopy_posts(drawn[0]), lanes), base, bottom, None, cmesh)
        else:
            cg_min = (
                g_min if _same_rings(col_rings, drawn) else ground_extremes(col_rings, h, spec)[0]
            )
            c_bottom = (
                min(base, cg_min - FOUNDATION_M) if b.min_height_m <= 0 else floor + b.min_height_m
            )
            for ring in col_rings:
                _walls(ring, c_bottom, np.full(len(ring), eave_z), floor, storey, None, cmesh)
            if rect_info is not None and b.height_m > b.eave_m + 1e-3:
                # Every roof is walkable (docs/spikes/30): pitched roofs collide as
                # drawn, slopes and gables, not as a flat lid at the eaves.
                rr, ra, rl, rw = rect_info
                cmesh.add(
                    *pitched_roof_collision(
                        rr,
                        ra,
                        rl,
                        rw,
                        form,
                        eave_z,
                        top_z,
                        style.overhang_m if (textured and style is not None) else 0.0,
                        verge=0.0 if b.row_trim is not None else None,
                    )
                )
            else:
                _flat(col_rings, eave_z, None, cmesh, tri=c_tri)
        for e_pos, e_tri in extra_col:
            cmesh.add(e_pos, e_tri)
        cfinal = cmesh.finish(tile)
        if cfinal is not None:
            c_pos, c_tri_idx = _weld(cfinal.positions, cfinal.triangles)
            if _in_reach(c_pos, tile_origin_here):
                piece.collision.append((tile, c_pos, c_tri_idx))
            else:
                # Too big for one tile's collision range: cut it at the tile lines
                # and give every piece to the tile it lies in.
                pieces = _split_by_tiles(c_pos, c_tri_idx, lo, tile_m, per_side)
                if all(_in_reach(pp, ctx.origin(key)) for key, (pp, _) in pieces.items()):
                    for key, (pp, tt) in sorted(pieces.items()):
                        piece.collision.append((key, pp, tt))
                    piece.split.append((b.id, len(pieces)))
                else:
                    piece.excluded.append(
                        (b.id, f"beyond {COL_REACH_M:.0f} m of its tiles' origins in height")
                    )
    else:
        piece.excluded.append((b.id, "collision footprint did not triangulate"))

    # Stand-in: a simplified box to the middle of the roof.
    lod_base = None
    if form != "slab" and b.area_m2 >= LOD_MIN_AREA_M2:
        ring = _lod_ring(drawn[0])
        l_min = g_min if _same_rings((ring,), drawn) else ground_extremes((ring,), h, spec)[0]
        if lod_h is not None and lod_spec is not None:
            l_min = min(l_min, ground_extremes((ring,), lod_h, lod_spec)[0])
        lod_base = l_min - FOUNDATION_M
        lmesh = _Builder(with_uv=False, with_colour=True)
        l_top = eave_z + 0.5 * (b.height_m - b.eave_m)
        l_tri = triangulate(ring)
        if l_tri is not None:
            if walk_low is not None and found_rgb is not None and walk_low > lod_base + 1e-6:
                # A walk-out basement's foundation reads as the foundation from afar.
                low = np.full(len(ring), walk_low)
                _walls(ring, lod_base, low, floor, storey, found_rgb, lmesh)
                _walls(ring, walk_low, np.full(len(ring), l_top), floor, storey, wall_rgb, lmesh)
            else:
                _walls(ring, lod_base, np.full(len(ring), l_top), floor, storey, wall_rgb, lmesh)
            _flat((ring,), l_top, roof_rgb, lmesh, tri=l_tri)
            lfinal = lmesh.finish(tile)
            assert lfinal is not None
            piece.lod.append((tile, lfinal.positions, lfinal.triangles, lfinal.colors))
        else:
            lod_base = None
    piece.standing = Standing(b.id, tile, floor, g_min, base, eave_z, top_z, lod_base)
    return piece


def _facade_bay(facade: str, looks: FacadeLooks) -> float:
    """Bay width of a facade whose upper storeys are a plain (metric) wall: the width
    of its composed ground-floor bays, else 6 m."""
    for key, spec in sorted(looks.specs.items()):
        if key.startswith(f"f/{facade}/") and not spec.metric:
            return spec.width_m
    return 6.0


def _party_test(buildings: Sequence[Building]) -> Callable[[str, F64, F64], bool]:
    """A test ``(building ID, a, b) -> bool``: is that building's wall from ``a`` to
    ``b`` (2-D) shared with another attached building? Three points 0.15 m outside the
    edge must each lie within ``PARTY_GAP_M`` of an attached outline other than the
    building's own. A ``PartyTest``: plain data, so it can be sent to a worker process."""
    return PartyTest(buildings)


class PartyTest:
    """The test of ``_party_test``: ``(building ID, a, b) -> bool``."""

    CELL_M = 20.0

    def __init__(self, buildings: Sequence[Building]) -> None:
        segs_a: list[F64] = []
        segs_b: list[F64] = []
        owners: list[NDArray[np.int64]] = []
        ids: dict[str, int] = {}
        for b in sorted(buildings, key=lambda x: x.id):
            if not b.attached:
                continue
            ids[b.id] = len(ids)
            segs_a.append(b.outer)
            segs_b.append(np.roll(b.outer, -1, axis=0))
            owners.append(np.full(len(b.outer), ids[b.id], dtype=np.int64))
        self.ids = ids
        self.empty = not segs_a
        self.grid: dict[tuple[int, int], list[int]] = {}
        if self.empty:
            return
        self.sa = np.concatenate(segs_a)
        self.sb = np.concatenate(segs_b)
        self.own = np.concatenate(owners)
        cell = self.CELL_M
        sa, sb, grid = self.sa, self.sb, self.grid
        for i in range(sa.shape[0]):
            lo = np.minimum(sa[i], sb[i]) - PARTY_GAP_M
            hi = np.maximum(sa[i], sb[i]) + PARTY_GAP_M
            for cx in range(math.floor(lo[0] / cell), math.floor(hi[0] / cell) + 1):
                for cy in range(math.floor(lo[1] / cell), math.floor(hi[1] / cell) + 1):
                    grid.setdefault((cx, cy), []).append(i)

    def __call__(self, bid: str, a: F64, b: F64) -> bool:
        if self.empty:
            return False
        cell, grid, own = self.CELL_M, self.grid, self.own
        length = float(np.hypot(*(b - a)))
        if length < 1e-6:
            return False
        d = (b - a) / length
        out = np.array([d[1], -d[0]]) * 0.15
        pts = np.array([a + (b - a) * t + out for t in (0.25, 0.5, 0.75)])
        cand: set[int] = set()
        for q in pts:
            cand.update(grid.get((math.floor(q[0] / cell), math.floor(q[1] / cell)), ()))
        me = self.ids.get(bid, -1)
        idx = np.array(sorted(i for i in cand if own[i] != me), dtype=np.int64)
        if idx.size == 0:
            return False
        ea, eb = self.sa[idx], self.sb[idx]
        dd = eb - ea
        l2 = np.maximum((dd * dd).sum(axis=1), 1e-12)
        rel = pts[:, None, :] - ea[None]
        t = np.clip((rel * dd[None]).sum(axis=2) / l2[None], 0.0, 1.0)
        dist = np.hypot(*(rel - t[..., None] * dd[None]).transpose(2, 0, 1))
        return bool((dist.min(axis=1) <= PARTY_GAP_M).all())


# --------------------------------------------------------------------------------------
# 4. Overlaps with roads and water
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RoadOverlap:
    building_id: str
    edge_id: str
    highway: str
    depth_m: float
    """How far the footprint reaches into the carriageway (half width minus distance)."""

    @property
    def service(self) -> bool:
        """Driveways and parking aisles: often mapped up to a garage door."""
        return self.highway == "service"


@dataclass(frozen=True)
class WaterOverlap:
    building_id: str
    body_id: str
    area_m2: float


@dataclass(frozen=True, eq=False)
class Overlaps:
    roads: tuple[RoadOverlap, ...]
    """Worst carriageway per building, sorted by building ID."""
    water: tuple[WaterOverlap, ...]

    def needs_a_look(self) -> tuple[tuple[str, str], ...]:
        """(building ID, why) for the review list, sorted."""
        out = [
            (r.building_id, f"reaches {r.depth_m:.1f} m into {r.highway} {r.edge_id}")
            for r in self.roads
        ]
        out += [
            (w.building_id, f"stands in water {w.body_id} ({w.area_m2:.0f} m2)") for w in self.water
        ]
        return tuple(sorted(out))


_BUCKET_M = 50.0


def _drawn_rings_of(b: Building) -> tuple[F64, ...]:
    """The footprint as drawn: the oriented rectangle for pitched houses, else the
    mapped rings."""
    if b.roof in ("gabled", "hipped"):
        return (rectangle_ring(*oriented_rectangle(b.outer)),)
    return b.rings


def _seg_seg_distance(p: F64, q: F64, r: F64, s: F64) -> F64:
    """Distance between segments p-q and r-s (broadcast arrays of 2-D points)."""

    def ps(x: F64, a: F64, b: F64) -> F64:
        d = b - a
        dd = np.maximum((d * d).sum(axis=-1), 1e-18)
        t = np.clip(((x - a) * d).sum(axis=-1) / dd, 0.0, 1.0)
        out: F64 = np.linalg.norm(x - a - t[..., None] * d, axis=-1)
        return out

    def orient(a: F64, b: F64, c: F64) -> F64:
        out: F64 = (b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (
            c[..., 0] - a[..., 0]
        )
        return out

    cross = (orient(r, s, p) * orient(r, s, q) < 0) & (orient(p, q, r) * orient(p, q, s) < 0)
    dist = np.minimum(np.minimum(ps(p, r, s), ps(q, r, s)), np.minimum(ps(r, p, q), ps(s, p, q)))
    out: F64 = np.where(cross, 0.0, dist)
    return out


def drawn_rings(buildings: Sequence[Building]) -> dict[str, tuple[F64, ...]]:
    """Every building's footprint as drawn (``_drawn_rings_of``) by ID, as
    ``find_overlaps`` works it out (the first of a repeated ID in ID order), for several
    ``find_overlaps`` calls on the same buildings."""
    out: dict[str, tuple[F64, ...]] = {}
    for b in sorted(buildings, key=lambda x: x.id):
        if b.id not in out:
            out[b.id] = _drawn_rings_of(b)
    return out


def find_overlaps(
    buildings: Sequence[Building],
    graph: RoadGraph | None = None,
    water: WaterBuild | None = None,
    *,
    road_tolerance_m: float = ROAD_TOLERANCE_M,
    water_min_m2: float = WATER_MIN_M2,
    drawn: Mapping[str, tuple[F64, ...]] | None = None,
) -> Overlaps:
    """Buildings whose footprint reaches more than ``road_tolerance_m`` into a vehicle
    carriageway (half the edge width either side of its centreline; bridges and tunnels
    left out), and buildings standing on at least ``water_min_m2`` of a mapped water
    body (the body's own 2 m lattice outline, not the game's water rectangles, which
    spill under the banks on purpose). Pitched houses are tested on the rectangle they
    are drawn on. Nothing is changed; see ``needs_a_look``. ``drawn``: ``drawn_rings``
    of these same buildings, when several calls share it."""
    drawn_of: dict[str, tuple[F64, ...]] = dict(drawn) if drawn is not None else {}

    def _drawn_rings(b: Building) -> tuple[F64, ...]:
        # Once per building for both tests below.
        if b.id not in drawn_of:
            drawn_of[b.id] = _drawn_rings_of(b)
        return drawn_of[b.id]

    roads: list[RoadOverlap] = []
    if graph is not None:
        seg_a: list[F64] = []
        seg_b: list[F64] = []
        seg_edge: list[int] = []
        edges = [e for e in graph.edges if e.for_vehicles and not e.bridge and not e.tunnel]
        for k, e in enumerate(edges):
            pts = np.asarray(e.points, dtype=np.float64)
            seg_a.append(pts[:-1])
            seg_b.append(pts[1:])
            seg_edge += [k] * (len(pts) - 1)
        if seg_edge:
            a = np.concatenate(seg_a)
            bb = np.concatenate(seg_b)
            owner = np.asarray(seg_edge)
            half = np.array([edges[k].width_m / 2.0 for k in owner])
            buckets: dict[tuple[int, int], list[int]] = {}
            for i in range(len(owner)):
                x0 = min(a[i, 0], bb[i, 0]) - half[i]
                x1 = max(a[i, 0], bb[i, 0]) + half[i]
                y0 = min(a[i, 1], bb[i, 1]) - half[i]
                y1 = max(a[i, 1], bb[i, 1]) + half[i]
                for cx in range(math.floor(x0 / _BUCKET_M), math.floor(x1 / _BUCKET_M) + 1):
                    for cy in range(math.floor(y0 / _BUCKET_M), math.floor(y1 / _BUCKET_M) + 1):
                        buckets.setdefault((cx, cy), []).append(i)
            for b in sorted(buildings, key=lambda x: x.id):
                rings = _drawn_rings(b)
                o = rings[0]
                cand: set[int] = set()
                for cx in range(
                    math.floor(o[:, 0].min() / _BUCKET_M), math.floor(o[:, 0].max() / _BUCKET_M) + 1
                ):
                    for cy in range(
                        math.floor(o[:, 1].min() / _BUCKET_M),
                        math.floor(o[:, 1].max() / _BUCKET_M) + 1,
                    ):
                        cand.update(buckets.get((cx, cy), ()))
                if not cand:
                    continue
                idx = np.array(sorted(cand))
                ring_p = np.vstack(rings)
                ring_q = np.vstack([np.roll(r, -1, axis=0) for r in rings])
                d = _seg_seg_distance(
                    a[idx][:, None], bb[idx][:, None], ring_p[None], ring_q[None]
                ).min(axis=1)
                inside = points_in_rings(a[idx][:, 0], a[idx][:, 1], rings)
                d = np.where(inside, 0.0, d)
                depth = half[idx] - d
                k = int(np.argmax(depth))
                if depth[k] > road_tolerance_m:
                    e = edges[int(owner[idx[k]])]
                    roads.append(RoadOverlap(b.id, e.id, e.highway, float(depth[k])))
    wet: list[WaterOverlap] = []
    if water is not None and water.bodies:
        lat: Lattice = water.lattice
        n = lat.n
        label = np.full((n, n), -1, dtype=np.int32)
        for k, body in enumerate(water.bodies):
            h, w = body.patch.mask.shape
            view = label[body.patch.r0 : body.patch.r0 + h, body.patch.c0 : body.patch.c0 + w]
            view[body.patch.mask & (view < 0)] = k
        for b in sorted(buildings, key=lambda x: x.id):
            rings = _drawn_rings(b)
            o = rings[0]
            c0 = max(math.floor((o[:, 0].min() - lat.lo) / lat.m), 0)
            c1 = min(math.floor((o[:, 0].max() - lat.lo) / lat.m), n - 1)
            r0 = max(math.floor((o[:, 1].min() - lat.lo) / lat.m), 0)
            r1 = min(math.floor((o[:, 1].max() - lat.lo) / lat.m), n - 1)
            if c1 < c0 or r1 < r0:
                continue
            sub = label[r0 : r1 + 1, c0 : c1 + 1]
            if not (sub >= 0).any():
                continue
            gx, gy = np.meshgrid(lat.x(np.arange(c0, c1 + 1)), lat.y(np.arange(r0, r1 + 1)))
            inside = points_in_rings(gx.ravel(), gy.ravel(), rings).reshape(gx.shape)
            hit = sub[inside & (sub >= 0)]
            if hit.size == 0:
                continue
            area = float(hit.size) * LATTICE_M * LATTICE_M
            if area >= water_min_m2:
                body_k = int(np.bincount(hit).argmax())
                wet.append(WaterOverlap(b.id, water.bodies[body_k].id, area))
    return Overlaps(tuple(roads), tuple(wet))
