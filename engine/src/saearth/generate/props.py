"""Props stage: trees and street furniture as placements of stock models.

Output is plain data (``PropPlan``): a sorted list of ``Placement`` (stock model name
and id, position in local metres, the model-space height that meets the ground,
heading, a stable ID, the rule that made it and a category). The caller applies the
terrain height (``ground_heights``) and writes the placement files; this module does
not depend on the writers.

Order of work (``decide_props``)
--------------------------------
1. Mapped features: every mapped tree (``natural=tree``), tree row, street lamp,
   bench, bin, post box, telephone, hydrant, bollard and bus stop becomes a
   placement of a suitable model. A mapped point on a carriageway is pushed to the
   nearest kerb (up to ``MAPPED_PUSH_M``) or dropped.
2. Rules, each switchable in ``PropRules`` and recorded in ``Placement.rule``:
   - ``signals``: traffic lights at junctions the map marks as signalised
     (``highway=traffic_signals`` within ``SIGNAL_SNAP_M`` of a junction of the
     cleaned graph): one per approach, on the right-hand kerb of the approach (for
     right-hand traffic) behind the crossing road, its arm over the approach lanes
     and its heads facing the oncoming traffic. Each approach gets a phase
     (``signals.assign_phases``: crossing roads alternate) recorded in
     ``PropPlan.signal_phases`` for the path compiler. The game picks the colour a
     light shows from the heading of its +y axis (``signals.phase_of_angle``), so a
     light whose approach direction lies in the other phase's window is turned just
     inside the right one (``signals.heading_for_phase``).
   - ``stop_signs``: where a minor road meets a road of tertiary class or above at an
     unsignalised junction, one per minor approach; mapped ``highway=stop`` and
     ``give_way`` nodes are snapped to the right-hand kerb of their approach.
   - ``lamps``: along vehicle roads of residential class and above, at a spacing by
     class (``LAMP_SPACING_M``), alternating sides (the outer side only on one half
     of a dual carriageway), set back ``LAMP_SETBACK_M`` beyond the carriageway
     edge, only where the street is built up (``BUILT_UP_*``).
   - ``street_trees``: along residential streets, both sides staggered, at
     ``STREET_TREE_SPACING_M`` with jitter along and across the street.
   - ``commercial``: hydrants and litter bins along streets lined by commercial or
     retail buildings (or in a commercial area).
   - ``parks``: a few trees and bushes in parks and cemeteries.
   - ``forest``: trees filling mapped woods on a jittered global grid. A grid point
     is kept with probability ``FOREST_P_MIN + (1 - FOREST_P_MIN) * v`` where
     ``v = max(exp(-d_edge / FOREST_EDGE_FALLOFF_M), exp(-d_road / FOREST_ROAD_FALLOFF_M))``
     (``d_road`` from roads and paths): dense near roads, paths and the wood's edge,
     sparse inside. The grid spacing is chosen so the expected count fills what the
     budget leaves after everything else (``FOREST_BUDGET_SHARE``), within
     ``FOREST_SPACING_M``. Interior points on gentle ground may get a group model
     (several trees in one object).
3. Keep-out, for every candidate: not on a carriageway (any vehicle edge, service
   roads included, plus a margin), not within a clearance of a pedestrian path edge,
   not inside or too close to a building, not in water (dilated), not within the
   clearance disc of an earlier placement, and inside the extent. Candidates are
   accepted in value order (``tier`` then ``value`` then ID), so mapped features
   claim space before rules.
4. Budget: a total cap, a cap per 250 m tile and a cap on placements of models with
   an ``object.dat`` entry (those are created in the game's Dummys pool, which holds
   2500). Thinning walks the accepted placements in the same value order and drops
   what does not fit. Tiers: 0 mapped features, 1 signals and stop signs, 2 lamps,
   hydrants and bins, 3 park planting (value 0.65), street trees (0.6) and edge
   forest (value ``v`` at least ``FOREST_EDGE_V``), 5 interior forest. So interior
   forest goes first, then edge forest, street trees and park planting by value, then
   street furniture and mapped features. Signals and stop signs (``BUDGET_FIRST``)
   are kept before everything: they are traffic controls (an approach whose light is
   dropped is left unlit in the path files), and a dense city's mapped trees and
   lamps alone can fill the budget (Cork: 59,392 mapped trees, every light dropped).

Determinism: features, edges and buildings are taken in ID order; jitter, keep
choices and model choice come from SHA-256 of a quantised position or a stable ID
(``_h``), never from a random generator or the process-salted ``hash``. Shuffling the
inputs does not change the output.

Models come from the catalogue (``choose_models``): by kind, subtype and a curated
role tag (``data/tags``), restricted to models the build keeps, vegetation further to
the region's climate tag and never palm, desert or dead trees. Several variants per
role; a placement picks one by the hash of its ID.

Grounding: a placement's ``base_z`` is the model's lowest vertex (``footprint.z_min``).
For poles, signals, hydrants and post boxes the catalogue's ``ground_z`` is a base
plate ("floor") 0.3 to 0.6 m above the lowest vertex, while the stock map sits those
models with their lowest vertex 0.1 to 0.2 m above the stock road surface, i.e. on
the kerb; so ``z_min`` is used throughout and ``ground_z`` only reported. Vegetation
whose lowest vertex is far below its origin (a sunk trunk extension) is skipped
unless curated (``DEEP_BASE_M``). Trees stay upright; on a slope ``ground_heights``
takes the lowest terrain under the trunk so the uphill side is buried, not the
downhill side floating.
"""

from __future__ import annotations

import hashlib
import itertools
import math
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.catalog.index import Catalog
from saearth.catalog.query import find_models
from saearth.generate import signals as gsignals
from saearth.generate._propfeatures import (
    PropArea,
    PropFeatures,
    PropPoint,
    build_prop_features,
    distance_to_rings,
    fill_even_odd,
    points_inside,
)
from saearth.generate._propspace import (
    BuildingIndex,
    Nearest,
    Occupancy,
    SegmentIndex,
    WaterMask,
)
from saearth.generate.water import WaterBuild
from saearth.model.buildings import Building
from saearth.model.coords import CORE_HALF_M, in_core_box, tile_index
from saearth.model.roadgraph import RoadEdge, RoadGraph

__all__ = [
    "ROLES",
    "TEMPERATE",
    "KeepOut",
    "Placement",
    "PropArea",
    "PropBudget",
    "PropFeatures",
    "PropModel",
    "PropModels",
    "PropPlan",
    "PropPoint",
    "PropRules",
    "RegionStyle",
    "build_prop_features",
    "choose_models",
    "decide_props",
    "forest_weight",
    "ground_heights",
    "keep_out_test",
    "light_phase",
]

F64 = NDArray[np.float64]
GroundFn = Callable[[F64, F64], F64]

# --------------------------------------------------------------------------------------
# Constants (each the rule's own estimate unless a source is named)
# --------------------------------------------------------------------------------------

ROAD_RANK: Mapping[str, int] = {
    "motorway": 7,
    "trunk": 6,
    "primary": 5,
    "secondary": 4,
    "tertiary": 3,
    "unclassified": 2,
    "residential": 2,
    "living_street": 1,
    "road": 2,
    "busway": 2,
    "service": 0,
    "track": 0,
}
"""Road class rank; ``*_link`` takes its parent's rank."""

LAMP_SPACING_M: Mapping[str, float] = {
    "trunk": 35.0,
    "primary": 35.0,
    "secondary": 40.0,
    "tertiary": 45.0,
    "unclassified": 60.0,
    "residential": 60.0,
    "living_street": 40.0,
}
"""Lamp spacing by class (US practice is 30 to 60 m). Motorways are left unlit."""
LAMP_SETBACK_M = 0.8
"""Pole centre beyond the carriageway edge (the stock map: lamppost1 at a median
4.8 m from a stock two-lane centreline)."""
LAMP_JUNCTION_CLEAR_M = 6.0
BUILT_UP_RADIUS_M = 60.0
BUILT_UP_MIN_BUILDINGS = 3
BUILT_UP_AREAS = ("residential", "commercial", "industrial")

SIGNAL_SNAP_M = 30.0
SIGNAL_KERB_M = 1.0
SIGNAL_BACK_M = 2.5
"""Behind the crossing road's edge, toward the approaching traffic."""
SIGNAL_WIDE_M = 9.0
"""Approaches at least this wide (or with two lanes) get the long-arm model."""
SIGNAL_OTHER_CLEAR_M = 2.0
"""Own choice: a light keeps this far beyond the edge of every carriageway that runs
along its approach (within ``SIGNAL_ALIGNED_DEG``) other than the approach itself and
the road it continues into, so it never stands in a narrow strip between two queues,
such as between the carriageways of a close one-way pair. Crossing roads only need the
ordinary margin."""
SIGNAL_EXTRA_BACK_M = (10.0, 14.0)
"""Further stop-line distances tried after the usual ones, before the other kerb."""
SIGNAL_ALIGNED_DEG = 30.0
"""Incident edges within this of the approach axis count as the same road."""
STOP_MAJOR_RANK = 3
STOP_KERB_M = 0.8

STREET_TREE_SPACING_M = 22.0
STREET_TREE_VALUE = 0.6
STREET_TREE_SETBACK_M = 2.5
STREET_TREE_JITTER_M = (3.0, 0.7)
"""Along and across the street, each +- half of this."""
STREET_TREE_GAP = 0.3
"""Share of street-tree stations left empty, chosen by hash."""
STREET_TREE_END_CLEAR_M = 10.0

HYDRANT_SPACING_M = 90.0
BIN_SPACING_M = 60.0
COMMERCIAL_RADIUS_M = 35.0
COMMERCIAL_MIN_BUILDINGS = 2
COMMERCIAL_CLASSES = frozenset({"commercial", "retail", "civic", "bigbox", "plaza"})

PARK_SPACING_M = {"park": 20.0, "cemetery": 24.0}
PARK_KEEP = {"park": 0.4, "cemetery": 0.3}
PARK_BUSH_SHARE = 0.25
PARK_VALUE = 0.65

FOREST_SPACING_M = (8.0, 60.0)
FOREST_PROBE_M = 10.0
FOREST_P_MIN = 0.15
FOREST_EDGE_FALLOFF_M = 35.0
FOREST_ROAD_FALLOFF_M = 30.0
FOREST_BUDGET_SHARE = 0.85
FOREST_MIN_SHARE = 0.4
"""The forest grid aims at what the other rules leave of the total cap (times
``FOREST_BUDGET_SHARE``), but at least this share of the cap: edge forest then
competes with street trees by value when the budget thins."""
FOREST_EDGE_V = 0.5
"""Forest points at least this valuable rank with the street trees (tier 3), the
rest are interior forest (tier 5)."""
FOREST_JITTER = 0.8
FOREST_GROUP_SHARE = 0.35
FOREST_GROUP_MAX_V = 0.35
FOREST_GROUP_MAX_SLOPE_DEG = 12.0
FOREST_CONIFER_SHARE = 0.3
"""In a wood with no ``leaf_type``: Pennsylvania ridge woods are mostly broadleaf with
some hemlock and pine (an estimate)."""
CONIFER_GENERA = frozenset(
    {"pinus", "picea", "tsuga", "abies", "juniperus", "thuja", "larix", "pseudotsuga"}
)

MAPPED_PUSH_M = 4.0
TREE_ROW_SPACING_M = 9.0
DEEP_BASE_M = 0.6

CLEARANCE_M: Mapping[str, float] = {
    "tree": 1.8,
    "bush": 1.2,
    "lamp": 0.6,
    "traffic_light": 0.8,
    "stop_sign": 0.5,
    "bench": 1.4,
    "bin": 0.6,
    "hydrant": 0.6,
    "mailbox": 0.6,
    "phone": 1.0,
    "bollard": 0.4,
    "bus_stop": 0.6,
}
"""Clearance disc per category: two placements may not be closer than the sum."""

MARGINS_M: Mapping[str, tuple[float, float, float]] = {
    "tree": (1.5, 1.5, 2.5),
    "bush": (1.0, 1.0, 1.0),
    "furniture": (0.4, 0.8, 0.5),
}
"""(beyond the carriageway edge, beyond a footpath edge, from a building) per class."""
FOREST_MARGINS_M = (2.0, 1.5, 3.0)
BRIDGE_EXTRA_M = 4.0
WATER_MARGIN_M = 2.0


TREE_FOOT_M = 0.5
FURNITURE_FOOT_M = 0.3
TREE_SINK_M = 0.2
FURNITURE_SINK_M = 0.03

# --------------------------------------------------------------------------------------
# Models
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RoleSpec:
    kind: str
    subtype: str | None
    tag: str | None
    category: str
    vegetation: bool = False
    min_confidence: float = 1.0
    """1.0: curated lines only (the automatic subtypes mix in cones, dumpsters and
    signs)."""


ROLES: Mapping[str, RoleSpec] = {
    "tree_deciduous": RoleSpec("tree", "deciduous", None, "tree", True),
    "tree_conifer": RoleSpec("tree", "conifer", None, "tree", True),
    "street_tree": RoleSpec("tree", None, "street_tree", "tree", True),
    "park_tree": RoleSpec("tree", None, "park_tree", "tree", True),
    "forest_deciduous": RoleSpec("tree", "deciduous", "forest_tree", "tree", True),
    "forest_conifer": RoleSpec("tree", "conifer", "forest_tree", "tree", True),
    "forest_group": RoleSpec("tree", None, "forest_group", "tree", True),
    "bush": RoleSpec("bush", None, "park_bush", "bush", True),
    "lamp_residential": RoleSpec("street_furniture", "lamp", "residential_lamp", "lamp"),
    "lamp_main": RoleSpec("street_furniture", "lamp", "main_road_lamp", "lamp"),
    "lamp_downtown": RoleSpec("street_furniture", "lamp", "downtown_lamp", "lamp"),
    "traffic_light": RoleSpec(
        "street_furniture", "traffic_light", "signal_short_arm", "traffic_light"
    ),
    "traffic_light_wide": RoleSpec(
        "street_furniture", "traffic_light", "signal_long_arm", "traffic_light"
    ),
    "stop_sign": RoleSpec("street_furniture", "stop_sign", None, "stop_sign"),
    "bench": RoleSpec("street_furniture", "bench", None, "bench"),
    "bin": RoleSpec("street_furniture", "bin", "litter_bin", "bin"),
    "hydrant": RoleSpec("street_furniture", "hydrant", None, "hydrant"),
    "mailbox": RoleSpec("street_furniture", "mailbox", None, "mailbox"),
    "phone": RoleSpec("street_furniture", "phone", None, "phone"),
    "bollard": RoleSpec("street_furniture", "bollard", None, "bollard"),
    "bus_stop": RoleSpec("street_furniture", "bus_stop", "sign_post", "bus_stop"),
}
"""What each role asks of the catalogue: kind, subtype, curated role tag."""

FALLBACK: Mapping[str, str] = {
    "street_tree": "tree_deciduous",
    "park_tree": "tree_deciduous",
    "forest_deciduous": "tree_deciduous",
    "forest_conifer": "tree_conifer",
    "forest_group": "forest_conifer",
    "tree_conifer": "forest_conifer",
    "tree_deciduous": "forest_deciduous",
    "lamp_main": "lamp_residential",
    "lamp_downtown": "lamp_residential",
    "traffic_light_wide": "traffic_light",
    "traffic_light": "traffic_light_wide",
}

FACING_TAGS = {
    "road_side_neg_x": "road_neg_x",
    "road_side_neg_y": "road_neg_y",
    "along_road_x": "along_x",
    "along_road_y": "along_y",
}
"""Curated tags that say how a model stands to the road (measured on the stock map):
``road_side_neg_x``: its -x side faces the road (lamp and signal arms) and +y runs
with the right-hand traffic beside it; ``road_side_neg_y``: its -y side faces the
road; ``along_road_x`` / ``along_road_y``: that axis runs along the road."""


@dataclass(frozen=True)
class RegionStyle:
    """What a region wants of stock models."""

    name: str
    climate_tag: str
    exclude_subtypes: tuple[str, ...] = ("palm", "desert", "dead", "cactus")
    styles: tuple[str, ...] = ("country", "la", "sf", "vegas")
    """Preference order of the stock city look (``attrs.style``) among candidates."""


TEMPERATE = RegionStyle("temperate", "temperate")
ARID = RegionStyle(
    "arid", "arid", exclude_subtypes=("dead",), styles=("country", "vegas", "la", "sf")
)
"""A desert town: palms and small desert trees in streets and parks, desert bushes and
cacti in parks (the ``arid`` tags of ``data/tags/seed.tags``; docs/spikes/65)."""
TROPICAL = RegionStyle(
    "tropical", "arid", exclude_subtypes=("dead", "cactus"), styles=("country", "la", "vegas", "sf")
)
"""A town of the tropics: the palms, small bushy trees and bushes of the ``arid`` tags
in streets and parks, without the cacti (the tropical-savanna biome; docs/spikes/98)."""
REGIONS: Mapping[str, RegionStyle] = {
    "temperate": TEMPERATE,
    "arid": ARID,
    "tropical-savanna": TROPICAL,
}
"""Prop regions by biome name (``saearth.generate.biome``); others take ``TEMPERATE``."""


@dataclass(frozen=True)
class PropModel:
    name: str
    model_id: int
    role: str
    category: str
    base_z: float
    """Model-space height that meets the ground: placement z = ground - base_z."""
    ground_z: float
    ground_from: str
    base_reason: str
    radius: float
    """Largest plan distance of the model's box from its origin (canopy for trees)."""
    height: float
    draw_distance: float
    facing: str
    dynamic: bool
    """Has an ``object.dat`` entry: the game places it in the Dummys pool."""
    source: str


@dataclass(frozen=True)
class PropModels:
    roles: Mapping[str, tuple[PropModel, ...]]
    missing: tuple[str, ...] = ()
    """Roles with no usable model (after fallbacks)."""
    not_kept: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Per role: models that match but the build does not keep."""
    notes: tuple[str, ...] = ()

    def variants(self, role: str) -> tuple[PropModel, ...]:
        seen: set[str] = set()
        while role and role not in seen:
            found = self.roles.get(role)
            if found:
                return found
            seen.add(role)
            role = FALLBACK.get(role, "")
        return ()

    def pick(self, role: str, key: str) -> PropModel | None:
        options = self.variants(role)
        if not options:
            return None
        return options[min(int(_h("model", role, key) * len(options)), len(options) - 1)]


def _final(record: Mapping[str, Any]) -> Mapping[str, Any]:
    final = record.get("final")
    return final if isinstance(final, Mapping) else {}


def model_from_record(
    record: Mapping[str, Any], role: str, dynamic: bool = False
) -> PropModel | None:
    """A ``PropModel`` from a catalogue record, or None when it has no geometry."""
    fp = record.get("footprint")
    dff = record.get("dff")
    if not fp or not dff or not dff.get("bbox"):
        return None
    final = _final(record)
    spec = ROLES[role]
    x0, y0, z0, x1, y1, z1 = (float(v) for v in dff["bbox"])
    z_min = float(fp["z_min"])
    ground_z = float(fp["ground_z"])
    ground_from = str(fp.get("ground_from", "z_min"))
    if ground_from == "floor" and ground_z - z_min > 0.05:
        reason = (
            f"lowest vertex; the floor found {ground_z - z_min:.2f} m above it is a base "
            "plate (the stock map sits such models by their lowest vertex on the kerb)"
        )
    else:
        reason = "lowest vertex (equals the catalogue's ground_z)"
    tags = final.get("tags") or []
    facing = next((FACING_TAGS[t] for t in tags if t in FACING_TAGS), "free")
    return PropModel(
        name=str(record["name"]),
        model_id=int(record["id"]),
        role=role,
        category=spec.category,
        base_z=z_min,
        ground_z=ground_z,
        ground_from=ground_from,
        base_reason=reason,
        radius=max(abs(x0), abs(x1), abs(y0), abs(y1)),
        height=z1 - z0,
        draw_distance=float(record.get("draw_distance") or 0.0),
        facing=facing,
        dynamic=dynamic,
        source=str(final.get("source", "auto")),
    )


def choose_models(
    catalog: Catalog,
    *,
    keep: Collection[str] | None = None,
    dynamic: Collection[str] = (),
    region: RegionStyle = TEMPERATE,
    max_variants: int = 4,
) -> PropModels:
    """Usable models per role (``ROLES``), most fitting first.

    ``keep``: lower-case model names the build keeps (None: all). ``dynamic``:
    lower-case names with an ``object.dat`` entry. Each role takes models matching its
    kind, subtype and role tag through ``find_models`` at the role's minimum confidence
    (1.0, i.e. curated lines, for street furniture), with a collision entry and a
    footprint. Vegetation must also carry the region's climate tag, not be an excluded
    subtype, not have a deep base unless curated, and a model tagged ``forest_group``
    serves only the group role. Ranked by the region's style order, then confidence,
    then name; at most ``max_variants`` per role, listed by name.
    """
    kept = None if keep is None else {k.lower() for k in keep}
    dyn = {d.lower() for d in dynamic}
    roles: dict[str, tuple[PropModel, ...]] = {}
    not_kept: dict[str, tuple[str, ...]] = {}
    notes: list[str] = []
    for role, spec in ROLES.items():
        records = find_models(
            catalog,
            kind=spec.kind,
            subtype=spec.subtype,
            tag=spec.tag,
            min_confidence=spec.min_confidence,
        )
        usable = []
        excluded = []
        for record in records:
            final = _final(record)
            tags = final.get("tags") or []
            if not record.get("col") or not record.get("footprint"):
                continue
            if spec.vegetation:
                if region.climate_tag not in tags:
                    continue
                if ("forest_group" in tags) != (spec.tag == "forest_group"):
                    continue
                if final.get("subtype") in region.exclude_subtypes:
                    continue
                if (
                    float(record["footprint"]["z_min"]) < -DEEP_BASE_M
                    and final.get("source") == "auto"
                ):
                    continue
            name = str(record["name"])
            if kept is not None and name.lower() not in kept:
                excluded.append(name)
                continue
            usable.append(record)

        def rank(record: Mapping[str, Any]) -> tuple[int, float, str]:
            style = (_final(record).get("attrs") or {}).get("style")
            order = region.styles.index(style) if style in region.styles else len(region.styles)
            return (order, -float(_final(record).get("confidence", 0.0)), str(record["name"]))

        usable.sort(key=rank)
        models = []
        for record in usable[:max_variants]:
            model = model_from_record(record, role, str(record["name"]).lower() in dyn)
            if model is not None:
                models.append(model)
        roles[role] = tuple(sorted(models, key=lambda m: m.name.lower()))
        if excluded:
            not_kept[role] = tuple(sorted(excluded, key=str.lower))
    result = PropModels(roles, (), not_kept, ())
    missing = tuple(r for r in ROLES if not result.variants(r))
    for role in missing:
        notes.append(f"no usable stock model for {role}")
    return PropModels(roles, missing, not_kept, tuple(notes))


# --------------------------------------------------------------------------------------
# Output types
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Placement:
    id: str
    """Stable: ``<rule>/<source>/<n>`` or ``forest/<row>_<col>``."""
    model: str
    model_id: int
    x: float
    y: float
    base_z: float
    """Place the model's origin at ground(x, y) - base_z (``ground_heights``)."""
    heading: float
    """Degrees counter-clockwise about +Z, in [0, 360). Always upright."""
    rule: str
    category: str
    tier: int
    value: float
    source: str
    tile: int
    foot_m: float
    """Radius over which ``ground_heights`` takes the lowest terrain."""
    sink_m: float
    dynamic: bool


@dataclass(frozen=True)
class PropRules:
    mapped: bool = True
    signals: bool = True
    stop_signs: bool = True
    lamps: bool = True
    street_trees: bool = True
    commercial: bool = True
    parks: bool = True
    forest: bool = True
    forest_reach_m: float | None = None
    """With forest stands (``generate.stands``) only the edge of a wood along roads and
    walks is planted with stock trees: forest points within this distance of one.
    None: the whole wood (no stands)."""
    right_hand: bool = True


@dataclass(frozen=True)
class PropBudget:
    """Caps (see the module docstring). Defaults from docs/research/
    prior-art-and-limits.md: the Buildings pool holds 13000 (terrain tiles, their
    stand-ins use about 1150 and the kept stock text placement files 317 on Lock
    Haven), Dummys 4000 as the runtime plugin raises it (stock 2500; 53 used by the kept
    stock files and the game), the visible list 1000 per frame. ``dynamic`` leaves about
    1500 dummies for the kit, the edge, the railway and the knock-over sign posts, which
    take what is left (docs/spikes/44-knock-over-signs.md). Until spike 44 the names
    with an object.dat entry were read wrongly (rows without a comma after the name were
    missed), so the old cap of 1500 counted only some of the dynamic models and was
    reached on Lock Haven (1435 of 1571 lamp candidates kept); with the names read right
    the cap is 2400 and no longer cuts lamps there."""

    total: int = 7000
    per_tile: int = 150
    dynamic: int = 2400


@dataclass(frozen=True)
class PropPlan:
    placements: tuple[Placement, ...]
    """Sorted by ID."""
    before: Mapping[str, int]
    """By category: accepted by the keep-out tests, before the budget."""
    after: Mapping[str, int]
    by_rule: Mapping[str, int]
    """After the budget, by rule."""
    rejected: Mapping[str, int]
    """Candidates not placed, by reason."""
    models_used: Mapping[str, int]
    densest_tile: tuple[int, int]
    """(tile index, placements in it)."""
    peak_within: tuple[int, float, float, float]
    """(placements, x, y, radius): the most placements within the radius of a point."""
    forest_spacing_m: float | None
    signal_junctions: tuple[str, ...]
    """Graph node IDs that got traffic lights."""
    notes: tuple[str, ...] = ()
    signal_phases: tuple[tuple[str, str, int], ...] = ()
    """(junction node ID, approach edge ID, phase) for every approach into a lit
    junction, sorted; the light on that approach (``signals/<node>/<edge>``) shows it,
    and the path compiler should give the approach's traffic the same phase."""
    signal_unlit: tuple[tuple[str, str, int], ...] = ()
    """(junction node ID, approach edge ID, phase) for signalled approaches whose light
    could not be placed; they are left unlit in the path files too."""
    nudged: Mapping[str, int] = field(default_factory=dict)
    """Trees and bushes moved off a walk, stair, driveway or pump instead of being
    dropped, by rule (docs/spikes/38)."""

    def counts(self, by: str = "category") -> dict[str, int]:
        out: dict[str, int] = {}
        for p in self.placements:
            key = str(getattr(p, by))
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items()))


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------


def _h(*parts: object) -> float:
    """A deterministic number in [0, 1) from the parts (SHA-256)."""
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)


def _q(v: float) -> str:
    return f"{v:.1f}"


def _deg(x: float, y: float) -> float:
    return math.degrees(math.atan2(y, x)) % 360.0


def _rank(highway: str) -> int:
    return ROAD_RANK.get(highway.removesuffix("_link"), 0)


def _is_road(edge: RoadEdge) -> bool:
    return edge.for_vehicles and edge.highway not in ("service", "track") and not edge.tunnel


def _stations(
    points: F64, step: float, first: float
) -> list[tuple[float, float, float, float, float]]:
    """(x, y, tx, ty, s) every ``step`` metres from ``first`` along the polyline."""
    seg = np.diff(points, axis=0)
    lengths = np.hypot(seg[:, 0], seg[:, 1])
    total = float(lengths.sum())
    out = []
    cum = np.concatenate([[0.0], np.cumsum(lengths)])
    s = first
    while s <= total + 1e-9 and step > 0:
        i = int(np.searchsorted(cum, s, side="right") - 1)
        i = min(max(i, 0), len(lengths) - 1)
        if lengths[i] <= 0:
            s += step
            continue
        t = (s - cum[i]) / lengths[i]
        x, y = points[i] + t * seg[i]
        out.append(
            (float(x), float(y), float(seg[i, 0] / lengths[i]), float(seg[i, 1] / lengths[i]), s)
        )
        s += step
    return out


def _length(points: F64) -> float:
    seg = np.diff(points, axis=0)
    return float(np.hypot(seg[:, 0], seg[:, 1]).sum())


def _toward(edge: RoadEdge, node: str) -> F64:
    """The edge's points ordered toward ``node``."""
    pts = np.asarray(edge.points, dtype=np.float64)
    return pts if edge.end == node else pts[::-1]


def _back_point(pts: F64, dist: float) -> tuple[float, float]:
    """The point ``dist`` metres back from the polyline's last point."""
    rev = pts[::-1]
    left = dist
    for a, b in itertools.pairwise(rev):
        d = float(np.hypot(*(b - a)))
        if d >= left and d > 0:
            p = a + (b - a) * (left / d)
            return float(p[0]), float(p[1])
        left -= d
    return float(rev[-1][0]), float(rev[-1][1])


@dataclass
class _Cand:
    id: str
    role: str
    rule: str
    category: str
    tier: int
    value: float
    options: list[tuple[float, float, float | None]]
    """(x, y, heading or None for a hashed heading) tried in order."""
    source: str
    margins: tuple[float, float, float] | None = None
    radius: float | None = None


@dataclass
class _Ctx:
    extent: tuple[float, float]
    roads: SegmentIndex
    paths: SegmentIndex
    buildings: BuildingIndex
    water: WaterMask
    rejected: dict[str, int]
    walk_keeps: SegmentIndex | None = None
    """The keep-out edges of ``NUDGE_KINDS`` (stairs, door walks, forecourts, pumps)
    alone: a tree that hits one is nudged aside rather than dropped."""
    nudged: dict[str, int] = field(default_factory=dict)
    """Trees and bushes moved off a walk, stair, driveway or pump, by rule."""
    on_road: Callable[[F64, F64], NDArray[np.bool_]] | None = None
    """The test of points on the drawn road surface: at a junction it reaches further
    than the widths of its streets (docs/spikes/112)."""

    def count(self, reason: str, n: int = 1) -> None:
        self.rejected[reason] = self.rejected.get(reason, 0) + n


def _margins(category: str) -> tuple[float, float, float]:
    if category == "tree":
        return MARGINS_M["tree"]
    if category == "bush":
        return MARGINS_M["bush"]
    return MARGINS_M["furniture"]


def _check(ctx: _Ctx, x: F64, y: F64, margins: F64) -> NDArray[np.int8]:
    """0 for a free spot, else the first failing reason's code (``_REASONS``)."""
    lo, hi = ctx.extent
    code = np.zeros(x.shape, dtype=np.int8)
    outside = (x < lo + 1) | (x > hi - 1) | (y < lo + 1) | (y > hi - 1)
    code[outside] = 1
    todo = code == 0
    if todo.any():
        clear = ctx.roads.clearance(x[todo], y[todo])
        bad = clear < margins[todo, 0]
        code[np.flatnonzero(todo)[bad]] = 2
    todo = code == 0
    if ctx.on_road is not None and todo.any():
        bad = ctx.on_road(x[todo], y[todo])
        code[np.flatnonzero(todo)[bad]] = 2
    todo = code == 0
    if todo.any():
        clear = ctx.paths.clearance(x[todo], y[todo])
        bad = clear < margins[todo, 1]
        code[np.flatnonzero(todo)[bad]] = 3
    todo = code == 0
    if todo.any():
        idx = np.flatnonzero(todo)
        for m in np.unique(margins[idx, 2]):
            sel = idx[margins[idx, 2] == m]
            bad = ctx.buildings.blocked(x[sel], y[sel], float(m))
            code[sel[bad]] = 4
    todo = code == 0
    if todo.any():
        bad = ctx.water.wet(x[todo], y[todo])
        code[np.flatnonzero(todo)[bad]] = 5
    return code


_REASONS = {1: "outside", 2: "carriageway", 3: "footpath", 4: "building", 5: "water"}


def _resolve(ctx: _Ctx, cands: list[_Cand]) -> list[tuple[_Cand, float, float, float | None]]:
    """The first free option of every candidate; the rest are counted as rejected."""
    out: list[tuple[_Cand, float, float, float | None] | None] = [None] * len(cands)
    first_reason = [0] * len(cands)
    todo = list(range(len(cands)))
    depth = 0
    while todo:
        live = [i for i in todo if depth < len(cands[i].options)]
        if not live:
            break
        x = np.array([cands[i].options[depth][0] for i in live])
        y = np.array([cands[i].options[depth][1] for i in live])
        m = np.array([cands[i].margins or _margins(cands[i].category) for i in live])
        codes = _check(ctx, x, y, m)
        nxt = []
        for k, i in enumerate(live):
            if codes[k] == 0:
                ox, oy, oh = cands[i].options[depth]
                out[i] = (cands[i], ox, oy, oh)
            else:
                if depth == 0:
                    first_reason[i] = int(codes[k])
                nxt.append(i)
        todo = nxt
        depth += 1
    todo = _nudge(ctx, cands, todo, first_reason, out)
    for i in todo:
        ctx.count(f"{cands[i].rule}:{_REASONS.get(first_reason[i], 'no position')}")
    return [r for r in out if r is not None]


NUDGE_KINDS = frozenset({"stairs", "forecourt"})
"""Keep-out edge kinds (``RoadEdge.highway`` of the keep edges other stages hand in) a
tree is nudged off: stairs, landings and door walks (``streetglue.keep_edges``), pads,
driveways, canopies and pumps (``forecourtglue.keep_edges``)."""
NUDGE_RADII_M = (1.0, 2.0, 3.0, 4.0)
"""Own choice: a tree on a walk, stair, driveway or pump moves to the nearest free spot
this far away at most (docs/spikes/38; the owner's decision of 2026-11-27)."""
NUDGE_DIRECTIONS = 12


def _nudge(
    ctx: _Ctx,
    cands: list[_Cand],
    todo: list[int],
    first_reason: list[int],
    out: list[tuple[_Cand, float, float, float | None] | None],
) -> list[int]:
    """Trees and bushes whose first spot is on a footpath or on a walk, stair, driveway
    or pump keep-out (``NUDGE_KINDS``) move to the nearest free spot within
    ``NUDGE_RADII_M`` (rings outward, directions in a fixed order), instead of being
    dropped. Fills ``out``; returns the candidates still without a spot."""
    left = []
    for i in todo:
        c = cands[i]
        if c.category not in ("tree", "bush") or not c.options:
            left.append(i)
            continue
        x0, y0, h0 = c.options[0]
        m = np.array(c.margins or _margins(c.category), dtype=np.float64)
        reason = first_reason[i]
        on_keep = (
            reason == 2
            and ctx.walk_keeps is not None
            and bool(ctx.walk_keeps.clearance(np.array([x0]), np.array([y0]))[0] < m[0])
        )
        if reason != 3 and not on_keep:
            left.append(i)
            continue
        ang = np.arange(NUDGE_DIRECTIONS) * (2.0 * math.pi / NUDGE_DIRECTIONS)
        rr = np.repeat(np.asarray(NUDGE_RADII_M, dtype=np.float64), NUDGE_DIRECTIONS)
        aa = np.tile(ang, len(NUDGE_RADII_M))
        x = x0 + rr * np.cos(aa)
        y = y0 + rr * np.sin(aa)
        codes = _check(ctx, x, y, np.tile(m, (x.size, 1)))
        free = np.flatnonzero(codes == 0)
        if free.size == 0:
            left.append(i)
            continue
        k = int(free[0])
        out[i] = (c, float(x[k]), float(y[k]), h0)
        ctx.nudged[c.rule] = ctx.nudged.get(c.rule, 0) + 1
    return left


def _heading(facing: str, near: Nearest | None, x: float, y: float, key: str) -> float:
    if near is None or facing == "free":
        return _h("heading", key) * 360.0
    nx, ny = x - near.px, y - near.py
    norm = math.hypot(nx, ny)
    if norm < 1e-6:
        nx, ny = near.ty, -near.tx
    else:
        nx, ny = nx / norm, ny / norm
    flip = 180.0 if _h("flip", key) < 0.5 else 0.0
    if facing == "road_neg_x":
        return _deg(nx, ny)
    if facing == "road_neg_y":
        return (_deg(nx, ny) - 90.0) % 360.0
    if facing == "along_x":
        return (_deg(near.tx, near.ty) + flip) % 360.0
    return (_deg(near.tx, near.ty) - 90.0 + flip) % 360.0


def _adapt(heading: float, facing: str, key: str) -> float:
    """A heading computed for a ``road_neg_x`` model (its +x along the outward normal)
    turned for a model that stands differently."""
    if facing == "road_neg_x":
        return heading
    if facing == "road_neg_y":
        return (heading - 90.0) % 360.0
    flip = 180.0 if _h("flip", key) < 0.5 else 0.0
    if facing == "along_x":
        return (heading + 90.0 + flip) % 360.0
    if facing == "along_y":
        return (heading + flip) % 360.0
    return _h("heading", key) * 360.0


# --------------------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------------------


MAPPED_ROLES = {
    "street_lamp": "lamp_residential",
    "bench": "bench",
    "waste_basket": "bin",
    "post_box": "mailbox",
    "telephone": "phone",
    "fire_hydrant": "hydrant",
    "bollard": "bollard",
    "bus_stop": "bus_stop",
}


def _tree_role(tags: Mapping[str, str], fallback_key: str, conifer_share: float) -> str:
    leaf = tags.get("leaf_type")
    genus = (tags.get("genus") or "").lower()
    if leaf == "needleleaved" or genus in CONIFER_GENERA:
        return "tree_conifer"
    if leaf == "broadleaved" or genus:
        return "tree_deciduous"
    return "tree_conifer" if _h("leaf", fallback_key) < conifer_share else "tree_deciduous"


def _kerb_options(
    ctx: _Ctx, x: float, y: float, kerb: float, push: float
) -> list[tuple[float, float, float | None]]:
    """The point itself, then pushed out to ``kerb`` beyond the nearest carriageway
    edge (on the side it is on) when that is within ``push`` metres."""
    options: list[tuple[float, float, float | None]] = [(x, y, None)]
    near = ctx.roads.nearest(x, y)
    if near is not None and near.clearance < kerb:
        nx, ny = x - near.px, y - near.py
        norm = math.hypot(nx, ny)
        if norm < 1e-6:
            nx, ny, norm = near.ty, -near.tx, 1.0
        target = near.distance - near.clearance + kerb
        if target - near.distance <= push:
            options.append((near.px + nx / norm * target, near.py + ny / norm * target, None))
    return options


def _mapped(features: PropFeatures, ctx: _Ctx) -> list[_Cand]:
    cands = []
    for p in sorted(features.points, key=lambda q: q.id):
        tags = dict(p.tags)
        if p.kind == "tree":
            role = _tree_role(tags, p.id, FOREST_CONIFER_SHARE)
            cands.append(
                _Cand(f"mapped/{p.id}", role, "mapped", "tree", 0, 1.0, [(p.x, p.y, None)], p.id)
            )
        elif p.kind in MAPPED_ROLES:
            role = MAPPED_ROLES[p.kind]
            kerb = LAMP_SETBACK_M if p.kind == "street_lamp" else STOP_KERB_M
            options = _kerb_options(ctx, p.x, p.y, kerb, MAPPED_PUSH_M)
            category = ROLES[role].category
            cands.append(_Cand(f"mapped/{p.id}", role, "mapped", category, 0, 1.0, options, p.id))
    for row in sorted(features.rows, key=lambda r: r.id):
        tags = dict(row.tags)
        for k, (x, y, _, _, _) in enumerate(
            _stations(row.points, TREE_ROW_SPACING_M, TREE_ROW_SPACING_M / 2)
        ):
            key = f"{row.id}/{k}"
            role = _tree_role(tags, row.id, FOREST_CONIFER_SHARE)
            cands.append(
                _Cand(f"mapped/{key}", role, "mapped", "tree", 0, 0.9, [(x, y, None)], row.id)
            )
    return cands


@dataclass(frozen=True)
class _Junctions:
    incident: Mapping[str, tuple[RoadEdge, ...]]
    xy: Mapping[str, tuple[float, float]]
    index: Mapping[str, int] = field(default_factory=dict)
    """Edge ID -> position in the graph's edge list (the keep-out index owner)."""
    every: Mapping[str, tuple[RoadEdge, ...]] = field(default_factory=dict)
    """Node -> every vehicle edge at it."""
    aligned: Mapping[tuple[str, str], tuple[tuple[int, str], ...]] = field(default_factory=dict)
    """(node, edge ID) -> (index, ID) of every vehicle edge at the node along the same
    axis (within ``SIGNAL_ALIGNED_DEG``), the edge itself included."""


def _junctions(graph: RoadGraph) -> _Junctions:
    inc: dict[str, list[RoadEdge]] = {}
    for e in graph.edges:
        if _is_road(e):
            inc.setdefault(e.start, []).append(e)
            if e.end != e.start:
                inc.setdefault(e.end, []).append(e)
    xy = {n.id: (n.x, n.y) for n in graph.nodes}
    index = {e.id: k for k, e in enumerate(graph.edges)}
    every: dict[str, list[RoadEdge]] = {}
    for e in graph.edges:
        if e.for_vehicles:
            every.setdefault(e.start, []).append(e)
            if e.end != e.start:
                every.setdefault(e.end, []).append(e)
    aligned: dict[tuple[str, str], tuple[tuple[int, str], ...]] = {}
    for node, es in inc.items():
        if len(es) < 3:
            continue
        dirs = {}
        for e in every.get(node, ()):
            pts = _toward(e, node)
            bx, by = _back_point(pts, min(12.0, max(_length(pts) * 0.5, 1.0)))
            nx, ny = xy[node]
            dirs[e.id] = math.degrees(math.atan2(ny - by, nx - bx)) % 180.0
        for e in es:
            here = dirs.get(e.id)
            if here is None:
                continue
            same = []
            for other in every.get(node, ()):
                d = abs(dirs[other.id] - here) % 180.0
                if min(d, 180.0 - d) <= SIGNAL_ALIGNED_DEG:
                    same.append((index[other.id], other.id))
            aligned[(node, e.id)] = tuple(sorted(same))
    return _Junctions(
        {k: tuple(v) for k, v in sorted(inc.items())},
        xy,
        index,
        {k: tuple(v) for k, v in sorted(every.items())},
        aligned,
    )


def _approaches(j: _Junctions, node: str) -> list[RoadEdge]:
    """Incident road edges whose traffic may travel toward the node."""
    return [e for e in j.incident.get(node, ()) if not e.oneway or e.end == node]


def _approach_spot(
    j: _Junctions, node: str, edge: RoadEdge, kerb: float
) -> tuple[float, float, float, list[float]]:
    """Unit travel direction (dx, dy) toward the node, the kerb offset from the
    approach's centreline and the stop-line distances (back from the node) to try."""
    pts = _toward(edge, node)
    nx, ny = j.xy[node]
    bx, by = _back_point(pts, min(12.0, max(_length(pts) * 0.5, 1.0)))
    dx, dy = nx - bx, ny - by
    norm = math.hypot(dx, dy) or 1.0
    dx, dy = dx / norm, dy / norm
    others = [e.width_m / 2 for e in j.incident.get(node, ()) if e.id != edge.id]
    back = (max(others) if others else 0.0) + SIGNAL_BACK_M
    return dx, dy, edge.width_m / 2 + kerb, [back, back + 2.0, back + 4.0, back + 7.0]


def _signal_options(
    j: _Junctions, node: str, edge: RoadEdge, heading: float, wide: bool, right_hand: bool
) -> list[tuple[str, list[tuple[float, float, float | None]], str]]:
    """Positions to try for an approach's light, in order of preference, each group
    with the role (model) it needs and a name for the report:

    1. ``near``: the usual side at the stop line, then further back;
    2. ``other_kerb``: the opposite kerb of the approach at the same distances;
    3. ``far``: across the junction on the right of the approach, facing it, with the
       long-arm model so the lamp still hangs over the lanes.

    All keep the same heading, the one that faces the arriving cars, so the light shows
    the approach's phase and its lamps face the right way. A light's arm reaches over
    the lanes only from the right kerb; on the left kerb it would reach away from the
    road, so a light there takes the short-arm model. In right-hand traffic the usual
    side is the right kerb; in left-hand traffic it is the left kerb, and the right
    kerb comes second."""
    nx, ny = j.xy[node]
    dx, dy, side, backs = _approach_spot(j, node, edge, SIGNAL_KERB_M)
    rx, ry = dy, -dx  # the right of the approach
    backs_all = backs + [backs[0] + b for b in SIGNAL_EXTRA_BACK_M]
    role = "traffic_light_wide" if wide else "traffic_light"
    Opt = tuple[float, float, float | None]
    right: list[Opt] = [
        (nx - dx * b + rx * side, ny - dy * b + ry * side, heading) for b in backs_all
    ]
    left: list[Opt] = [
        (nx - dx * b - rx * side, ny - dy * b - ry * side, heading) for b in backs_all
    ]
    far: list[Opt] = [(nx + dx * b + rx * side, ny + dy * b + ry * side, heading) for b in backs]
    if right_hand:
        return [
            ("near", right, role),
            ("other_kerb", left, "traffic_light"),
            ("far", far, "traffic_light_wide"),
        ]
    return [
        ("near", left, "traffic_light"),
        ("other_kerb", right, role),
        ("far", far, "traffic_light_wide"),
    ]


SIGNAL_CHAIN_M = 40.0
"""How far back along its own road (through plain joints) a light's approach reaches."""


def _same_road(j: _Junctions, node: str, edge: RoadEdge) -> set[int]:
    """Edge indices (in ``ctx`` order: the graph's) of the approach, the edges at the
    node along its axis, and the edges the approach continues from (followed back
    through joints where the road goes on within ``SIGNAL_ALIGNED_DEG``, up to
    ``SIGNAL_CHAIN_M``): the road a light may stand next to."""
    out = {e_index for e_index, _ in j.aligned.get((node, edge.id), ())}
    out.add(j.index[edge.id])
    here, cur, walked = node, edge, 0.0
    for _ in range(20):
        far = cur.start if cur.end == here else cur.end
        walked += _length(np.asarray(cur.points, dtype=np.float64))
        if walked >= SIGNAL_CHAIN_M:
            break
        a = _toward(cur, here)
        heading = math.atan2(a[-1][1] - a[0][1], a[-1][0] - a[0][0])
        best = None
        for other in j.every.get(far, ()):
            if other.id == cur.id:
                continue
            pts = _toward(other, far)
            h2 = math.atan2(pts[-1][1] - pts[0][1], pts[-1][0] - pts[0][0])
            turn = abs((math.degrees(h2 - heading) + 180.0) % 360.0 - 180.0)
            if turn <= SIGNAL_ALIGNED_DEG and (best is None or turn < best[0]):
                best = (turn, other)
        if best is None:
            break
        cur, here = best[1], far
        out.add(j.index[cur.id])
    return out


def light_phase(p: Placement) -> int:
    """The phase the game shows on a placed light: from its +y axis (heading + 90)."""
    return gsignals.phase_of_angle(p.heading + 90.0)


def _signals(
    features: PropFeatures, graph: RoadGraph, rules: PropRules, ctx: _Ctx
) -> tuple[list[_Cand], list[str], int, list[tuple[str, str, int]]]:
    j = _junctions(graph)
    nodes = [n for n, es in j.incident.items() if len(es) >= 3]
    if not nodes:
        return [], [], sum(1 for p in features.points if p.kind == "traffic_signals"), []
    arr = np.array([j.xy[n] for n in nodes])
    lit: set[str] = set()
    unmatched = 0
    for p in features.points:
        if p.kind != "traffic_signals":
            continue
        d = np.hypot(arr[:, 0] - p.x, arr[:, 1] - p.y)
        k = int(np.argmin(d))
        if d[k] <= SIGNAL_SNAP_M:
            lit.add(nodes[k])
        else:
            unmatched += 1
    cands = []
    phases: list[tuple[str, str, int]] = []
    margins = (0.3, 0.8, 0.5)
    for node in sorted(lit):
        approaches = _approaches(j, node)
        spots = [_approach_spot(j, node, edge, SIGNAL_KERB_M) for edge in approaches]
        assigned = gsignals.assign_phases([(sp[0], sp[1]) for sp in spots])
        for edge, (dx, dy, _, _), phase in zip(approaches, spots, assigned, strict=True):
            phases.append((node, edge.id, phase))
            # The right of the approach on either driving side: the heading that faces
            # the arriving cars (``_signal_options``).
            rx, ry = dy, -dx
            # +y of a road_neg_x light runs along the approach; turn it into the
            # window of its phase if the approach direction is outside it
            forward = _deg(dx, dy)
            heading = _deg(rx, ry) + gsignals.heading_for_phase(forward, phase) - forward
            wide = edge.width_m >= SIGNAL_WIDE_M or edge.lanes_forward >= 2
            groups = _signal_options(j, node, edge, heading, wide, rules.right_hand)
            own = _same_road(j, node, edge)
            chosen = None
            why: list[str] = []
            for name, options, role in groups:
                xs = np.array([o[0] for o in options])
                ys = np.array([o[1] for o in options])
                codes = _check(ctx, xs, ys, np.tile(np.array(margins), (len(options), 1)))
                free = []
                for o, code in zip(options, codes, strict=True):
                    if code:
                        why.append(_REASONS.get(int(code), "?"))
                    elif (
                        ctx.roads.clearance_except(o[0], o[1], own, (dx, dy), SIGNAL_ALIGNED_DEG)
                        < SIGNAL_OTHER_CLEAR_M
                    ):
                        why.append("near another carriageway")
                    else:
                        free.append(o)
                if free:
                    chosen = (name, free, role)
                    break
            if chosen is None:
                ctx.count("signals:no legal spot")
                for reason in sorted(set(why)):
                    ctx.count(f"signals:no legal spot, tried {reason}")
                continue
            name, free, role = chosen
            ctx.count(f"signals:placed {name}")
            cands.append(
                _Cand(
                    f"signals/{node}/{edge.id}",
                    role,
                    "signals",
                    "traffic_light",
                    1,
                    1.0,
                    free,
                    node,
                    margins=margins,
                )
            )
    return cands, sorted(lit), unmatched, sorted(phases)


def _stop_signs(
    features: PropFeatures, graph: RoadGraph, rules: PropRules, ctx: _Ctx, lit: Iterable[str]
) -> list[_Cand]:
    j = _junctions(graph)
    lit_set = set(lit)
    cands = []

    def place(node: str, edge: RoadEdge, key: str, rule_value: float) -> None:
        nx, ny = j.xy[node]
        dx, dy, side, backs = _approach_spot(j, node, edge, STOP_KERB_M)
        rx, ry = (dy, -dx) if rules.right_hand else (-dy, dx)
        # The face looks at the arriving cars on either driving side: the heading of a
        # sign on the right kerb.
        heading = _deg(dy, -dx)
        options: list[tuple[float, float, float | None]] = [
            (nx - dx * b + rx * side, ny - dy * b + ry * side, heading) for b in backs
        ]
        cands.append(
            _Cand(key, "stop_sign", "stop_signs", "stop_sign", 1, rule_value, options, node)
        )

    done: set[tuple[str, str]] = set()
    nodes = [n for n, es in j.incident.items() if len(es) >= 3]
    arr = np.array([j.xy[n] for n in nodes]) if nodes else np.zeros((0, 2))
    for p in features.points:
        if p.kind not in ("stop", "give_way") or not nodes:
            continue
        near = ctx.roads.nearest(p.x, p.y)
        d = np.hypot(arr[:, 0] - p.x, arr[:, 1] - p.y)
        k = int(np.argmin(d))
        if d[k] > SIGNAL_SNAP_M:
            ctx.count("stop_signs:mapped sign not near a junction")
            continue
        node = nodes[k]
        best = None
        for edge in _approaches(j, node):
            pts = np.asarray(edge.points)
            dist = float(np.min(np.hypot(pts[:, 0] - p.x, pts[:, 1] - p.y)))
            if best is None or dist < best[0]:
                best = (dist, edge)
        if best is None or near is None:
            continue
        done.add((node, best[1].id))
        place(node, best[1], f"stop_signs/{p.id}", 1.0)
    for node in nodes:
        if node in lit_set:
            continue
        edges = j.incident[node]
        major = max(_rank(e.highway) for e in edges)
        if major < STOP_MAJOR_RANK:
            continue
        for edge in _approaches(j, node):
            if _rank(edge.highway) >= major or (node, edge.id) in done:
                continue
            place(node, edge, f"stop_signs/{node}/{edge.id}", 0.9)
    return cands


def _built_up(x: F64, y: F64, centroids: F64, areas: Sequence[PropArea]) -> NDArray[np.bool_]:
    out = np.zeros(x.shape, dtype=bool)
    if centroids.size:
        cell = BUILT_UP_RADIUS_M
        grid: dict[tuple[int, int], list[int]] = {}
        for i, (cx, cy) in enumerate(centroids):
            grid.setdefault((math.floor(cy / cell), math.floor(cx / cell)), []).append(i)
        for k in range(x.size):
            r, c = math.floor(y[k] / cell), math.floor(x[k] / cell)
            count = 0
            for rr in (r - 1, r, r + 1):
                for cc in (c - 1, c, c + 1):
                    for i in grid.get((rr, cc), ()):
                        if (centroids[i, 0] - x[k]) ** 2 + (centroids[i, 1] - y[k]) ** 2 <= cell**2:
                            count += 1
            out[k] = count >= BUILT_UP_MIN_BUILDINGS
    for area in areas:
        if out.all():
            break
        x0, y0, x1, y1 = area.bbox()
        sel = ~out & (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
        if sel.any():
            idx = np.flatnonzero(sel)
            out[idx[points_inside(area.rings, x[idx], y[idx])]] = True
    return out


def _lamps(
    graph: RoadGraph,
    features: PropFeatures,
    centroids: F64,
    commercial: set[str],
    rules: PropRules,
) -> list[_Cand]:
    raw: list[tuple[str, RoadEdge, int, float, float, float, float]] = []
    j = _junctions(graph)
    for edge in graph.edges:
        if not _is_road(edge) or edge.bridge:
            continue
        spacing = LAMP_SPACING_M.get(edge.highway.removesuffix("_link"))
        if spacing is None:
            continue
        pts = np.asarray(edge.points, dtype=np.float64)
        total = _length(pts)
        phase = spacing * (0.25 + 0.5 * _h("lamp-phase", edge.id))
        ends_busy = (
            len(j.incident.get(edge.start, ())) >= 3,
            len(j.incident.get(edge.end, ())) >= 3,
        )
        for k, (x, y, tx, ty, s) in enumerate(_stations(pts, spacing, phase)):
            if (ends_busy[0] and s < LAMP_JUNCTION_CLEAR_M) or (
                ends_busy[1] and total - s < LAMP_JUNCTION_CLEAR_M
            ):
                continue
            raw.append((edge.id, edge, k, x, y, tx, ty))
    if not raw:
        return []
    xs = np.array([r[3] for r in raw])
    ys = np.array([r[4] for r in raw])
    lit = _built_up(xs, ys, centroids, features.areas_of(*BUILT_UP_AREAS))
    cands = []
    for (eid, edge, k, x, y, tx, ty), ok in zip(raw, lit, strict=True):
        if not ok:
            continue
        alternate = 1.0 if k % 2 == 0 else -1.0
        side = (-1.0 if rules.right_hand else 1.0) if edge.divided else alternate
        nx, ny = -ty * side, tx * side
        base = edge.width_m / 2 + LAMP_SETBACK_M
        options: list[tuple[float, float, float | None]] = [
            (x + nx * (base + extra), y + ny * (base + extra), _deg(nx, ny))
            for extra in (0.0, 1.5, 3.0)
        ]
        if eid in commercial:
            role = "lamp_downtown"
        elif _rank(edge.highway) >= 3:
            role = "lamp_main"
        else:
            role = "lamp_residential"
        cands.append(
            _Cand(
                f"lamps/{eid}/{k}",
                role,
                "lamps",
                "lamp",
                2,
                0.9 if _rank(edge.highway) >= 3 else 0.8,
                options,
                eid,
            )
        )
    return cands


def _commercial_edges(
    graph: RoadGraph, buildings: Sequence[Building], features: PropFeatures
) -> set[str]:
    pts = np.array(
        [b.centroid for b in buildings if b.type_class in COMMERCIAL_CLASSES], dtype=np.float64
    ).reshape(-1, 2)
    areas = features.areas_of("commercial")
    near = _NearCount(pts, COMMERCIAL_RADIUS_M)
    out: set[str] = set()
    # Edges short of buildings, with the middle sample the area test takes.
    ask: list[tuple[str, float, float]] = []
    for edge in graph.edges:
        if not _is_road(edge) or _rank(edge.highway) < 1:
            continue
        line = np.asarray(edge.points, dtype=np.float64)
        samples = [line[0], line[-1], *(s[:2] for s in _stations(line, 25.0, 12.5))]
        sx = np.array([s[0] for s in samples])
        sy = np.array([s[1] for s in samples])
        hits = near.count(sx, sy)
        if hits >= COMMERCIAL_MIN_BUILDINGS:
            out.add(edge.id)
        elif areas:
            ask.append((edge.id, float(sx[len(sx) // 2]), float(sy[len(sy) // 2])))
    if ask:
        # One even-odd test per area over all the middles: a point's answer is its own
        # crossings, so this is the answer of one test per edge and area.
        mx = np.array([a[1] for a in ask], dtype=np.float64)
        my = np.array([a[2] for a in ask], dtype=np.float64)
        inside = np.zeros(len(ask), dtype=bool)
        for a in areas:
            inside |= points_inside(a.rings, mx, my)
        out.update(eid for (eid, _, _), hit in zip(ask, inside.tolist(), strict=True) if hit)
    return out


class _NearCount:
    """How many of the points ``pts`` (n, 2) lie within ``radius`` (<=) of the nearest
    of some samples: ``count`` gives what ``(hypot(all pairs).min(axis=1) <= radius)
    .sum()`` gives, measuring only the points inside the samples' box grown by the
    radius and a metre (a point outside it is farther than the radius from every
    sample in x or in y, so its count was 0); the points are sorted by x once."""

    PAD_M = 1.0

    def __init__(self, pts: F64, radius: float) -> None:
        self.pts = pts
        self.radius = radius
        self.finite = bool(np.isfinite(pts).all())
        self.order = np.argsort(pts[:, 0], kind="stable") if pts.size else np.zeros(0, np.int64)
        self.xs = pts[self.order, 0] if pts.size else np.zeros(0)

    def count(self, sx: F64, sy: F64) -> int:
        pts = self.pts
        if not pts.size:
            return 0
        if not (self.finite and np.isfinite(sx).all() and np.isfinite(sy).all()):
            d = np.hypot(pts[:, 0][:, None] - sx[None, :], pts[:, 1][:, None] - sy[None, :])
            return int((d.min(axis=1) <= self.radius).sum())
        reach = self.radius + self.PAD_M
        a = int(np.searchsorted(self.xs, float(sx.min()) - reach, side="left"))
        b = int(np.searchsorted(self.xs, float(sx.max()) + reach, side="right"))
        if a >= b:
            return 0
        cand = self.order[a:b]
        py = pts[cand, 1]
        cand = cand[(py >= float(sy.min()) - reach) & (py <= float(sy.max()) + reach)]
        if not cand.size:
            return 0
        sub = pts[cand]
        d = np.hypot(sub[:, 0][:, None] - sx[None, :], sub[:, 1][:, None] - sy[None, :])
        return int((d.min(axis=1) <= self.radius).sum())


def _commercial(graph: RoadGraph, commercial: set[str], rules: PropRules) -> list[_Cand]:
    cands = []
    for edge in graph.edges:
        if edge.id not in commercial or edge.bridge:
            continue
        pts = np.asarray(edge.points, dtype=np.float64)
        right = -1.0 if rules.right_hand else 1.0
        phase = HYDRANT_SPACING_M * _h("hydrant-phase", edge.id)
        for k, (x, y, tx, ty, _) in enumerate(_stations(pts, HYDRANT_SPACING_M, phase)):
            nx, ny = -ty * right, tx * right
            off = edge.width_m / 2 + STOP_KERB_M
            cands.append(
                _Cand(
                    f"commercial/{edge.id}/h{k}",
                    "hydrant",
                    "commercial",
                    "hydrant",
                    2,
                    0.85,
                    [
                        (x + nx * off, y + ny * off, None),
                        (x + nx * (off + 1), y + ny * (off + 1), None),
                    ],
                    edge.id,
                )
            )
        phase = BIN_SPACING_M * _h("bin-phase", edge.id)
        for k, (x, y, tx, ty, _) in enumerate(_stations(pts, BIN_SPACING_M, phase)):
            side = 1.0 if k % 2 == 0 else -1.0
            nx, ny = -ty * side, tx * side
            off = edge.width_m / 2 + 1.0
            cands.append(
                _Cand(
                    f"commercial/{edge.id}/b{k}",
                    "bin",
                    "commercial",
                    "bin",
                    2,
                    0.85,
                    [
                        (x + nx * off, y + ny * off, None),
                        (x + nx * (off + 1), y + ny * (off + 1), None),
                    ],
                    edge.id,
                )
            )
    return cands


def _street_trees(graph: RoadGraph) -> list[_Cand]:
    cands = []
    along, across = STREET_TREE_JITTER_M
    for edge in graph.edges:
        if not _is_road(edge) or edge.bridge:
            continue
        if edge.highway not in ("residential", "living_street"):
            continue
        pts = np.asarray(edge.points, dtype=np.float64)
        total = _length(pts)
        for side, offset in ((1.0, 0.0), (-1.0, STREET_TREE_SPACING_M / 2)):
            first = STREET_TREE_END_CLEAR_M + offset
            for k, (x, y, tx, ty, s) in enumerate(_stations(pts, STREET_TREE_SPACING_M, first)):
                if total - s < STREET_TREE_END_CLEAR_M:
                    continue
                key = f"{edge.id}/{'l' if side > 0 else 'r'}{k}"
                if _h("gap", key) < STREET_TREE_GAP:
                    continue
                ja = (_h("along", key) - 0.5) * along
                jc = (_h("across", key) - 0.5) * across
                nx, ny = -ty * side, tx * side
                cx, cy = x + tx * ja, y + ty * ja
                options: list[tuple[float, float, float | None]] = []
                for setback in (STREET_TREE_SETBACK_M, STREET_TREE_SETBACK_M - 0.7, 4.5):
                    d = edge.width_m / 2 + setback + jc
                    options.append((cx + nx * d, cy + ny * d, None))
                cands.append(
                    _Cand(
                        f"street_trees/{key}",
                        "street_tree",
                        "street_trees",
                        "tree",
                        3,
                        STREET_TREE_VALUE,
                        options,
                        edge.id,
                    )
                )
    return cands


def _grid_points(
    x0: float, y0: float, x1: float, y1: float, step: float, lo: float, salt: str
) -> tuple[F64, F64, list[tuple[int, int]]]:
    """Jittered points of the global grid anchored at ``lo`` inside the box."""
    c0, c1 = math.floor((x0 - lo) / step), math.floor((x1 - lo) / step)
    r0, r1 = math.floor((y0 - lo) / step), math.floor((y1 - lo) / step)
    xs, ys, cells = [], [], []
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            jx = (_h(salt, "x", r, c) - 0.5) * FOREST_JITTER * step
            jy = (_h(salt, "y", r, c) - 0.5) * FOREST_JITTER * step
            xs.append(lo + (c + 0.5) * step + jx)
            ys.append(lo + (r + 0.5) * step + jy)
            cells.append((r, c))
    return np.array(xs, dtype=np.float64), np.array(ys, dtype=np.float64), cells


def _parks(features: PropFeatures) -> list[_Cand]:
    cands = []
    blockers = features.areas_of("sport", "parking")
    seen: set[tuple[str, int, int]] = set()
    for area in features.areas_of("park", "cemetery"):
        step = PARK_SPACING_M[area.kind]
        x0, y0, x1, y1 = area.bbox()
        xs, ys, cells = _grid_points(x0, y0, x1, y1, step, -CORE_HALF_M, area.kind)
        if not xs.size:
            continue
        inside = points_inside(area.rings, xs, ys)
        for b in blockers:
            bx0, by0, bx1, by1 = b.bbox()
            sel = inside & (xs >= bx0) & (xs <= bx1) & (ys >= by0) & (ys <= by1)
            if sel.any():
                idx = np.flatnonzero(sel)
                inside[idx[points_inside(b.rings, xs[idx], ys[idx])]] = False
        for k in np.flatnonzero(inside):
            r, c = cells[k]
            if (area.kind, r, c) in seen:
                continue
            seen.add((area.kind, r, c))
            key = f"{area.kind}/{r}_{c}"
            if _h("keep", key) >= PARK_KEEP[area.kind]:
                continue
            bush = area.kind == "park" and _h("bush", key) < PARK_BUSH_SHARE
            role, cat = ("bush", "bush") if bush else ("park_tree", "tree")
            cands.append(
                _Cand(
                    f"parks/{key}",
                    role,
                    "parks",
                    cat,
                    3,
                    PARK_VALUE,
                    [(float(xs[k]), float(ys[k]), None)],
                    area.id,
                )
            )
    return cands


def _forest_points(
    woods: Sequence[PropArea], ctx: _Ctx, step: float
) -> tuple[F64, F64, F64, F64, list[tuple[int, int]], list[PropArea]]:
    """Grid points inside woods with their value ``v`` (see the module docstring) and
    their distance to the nearest road or path."""
    lo = ctx.extent[0]
    all_x: list[F64] = []
    all_y: list[F64] = []
    all_v: list[F64] = []
    all_d: list[F64] = []
    all_cells: list[tuple[int, int]] = []
    owners: list[PropArea] = []
    seen: set[tuple[int, int]] = set()
    for wood in woods:
        x0, y0, x1, y1 = wood.bbox()
        x0, y0 = max(x0, ctx.extent[0]), max(y0, ctx.extent[0])
        x1, y1 = min(x1, ctx.extent[1]), min(y1, ctx.extent[1])
        if x1 <= x0 or y1 <= y0:
            continue
        xs, ys, cells = _grid_points(x0, y0, x1, y1, step, lo, f"forest{step:.3f}")
        if not xs.size:
            continue
        inside = points_inside(wood.rings, xs, ys)
        idx = [k for k in np.flatnonzero(inside) if cells[k] not in seen]
        if not idx:
            continue
        sel = np.array(idx, dtype=np.int64)
        for k in idx:
            seen.add(cells[k])
        px, py = xs[sel], ys[sel]
        d_edge = distance_to_rings(wood.rings, px, py)
        d_road = np.minimum(ctx.roads.clearance(px, py), ctx.paths.clearance(px, py))
        v = np.maximum(
            np.exp(-d_edge / FOREST_EDGE_FALLOFF_M),
            np.exp(-np.maximum(d_road, 0.0) / FOREST_ROAD_FALLOFF_M),
        )
        all_x.append(px)
        all_y.append(py)
        all_v.append(v)
        all_d.append(d_road)
        all_cells += [cells[k] for k in idx]
        owners += [wood] * len(idx)
    if not all_x:
        empty = np.zeros(0)
        return empty, empty, empty, empty, [], []
    return (
        np.concatenate(all_x),
        np.concatenate(all_y),
        np.concatenate(all_v),
        np.concatenate(all_d),
        all_cells,
        owners,
    )


def _forest(
    woods: Sequence[PropArea],
    ctx: _Ctx,
    target: float,
    models: PropModels,
    ground: GroundFn | None,
    reach: float | None = None,
) -> tuple[list[_Cand], float | None]:
    if target <= 0 or not woods:
        return [], None
    _, _, v_probe, d_probe, _, _ = _forest_points(woods, ctx, FOREST_PROBE_M)
    if reach is not None:
        v_probe = v_probe[d_probe <= reach]
    expected = float((FOREST_P_MIN + (1 - FOREST_P_MIN) * v_probe).sum())
    if expected <= 0:
        return [], None
    step = FOREST_PROBE_M * math.sqrt(expected / target)
    step = min(max(step, FOREST_SPACING_M[0]), FOREST_SPACING_M[1])
    step = round(step, 2)
    xs, ys, vs, ds, cells, owners = _forest_points(woods, ctx, step)
    keep = [
        k
        for k in range(xs.size)
        if reach is None or ds[k] <= reach
        if _h("forest-keep", step, cells[k]) < FOREST_P_MIN + (1 - FOREST_P_MIN) * vs[k]
    ]
    gentle = np.ones(len(keep), dtype=bool)
    if ground is not None and keep:
        kx, ky = xs[keep], ys[keep]
        e = 4.0
        dzx = (ground(kx + e, ky) - ground(kx - e, ky)) / (2 * e)
        dzy = (ground(kx, ky + e) - ground(kx, ky - e)) / (2 * e)
        gentle = np.degrees(np.arctan(np.hypot(dzx, dzy))) <= FOREST_GROUP_MAX_SLOPE_DEG
    has_group = bool(models.roles.get("forest_group"))
    cands = []
    for n, k in enumerate(keep):
        r, c = cells[k]
        key = f"{r:04d}_{c:04d}"
        leaf = owners[k].tag("leaf_type")
        v = float(vs[k])
        if leaf == "needleleaved":
            conifer = True
        elif leaf == "broadleaved":
            conifer = False
        else:
            conifer = _h("forest-leaf", key) < FOREST_CONIFER_SHARE
        role = "forest_conifer" if conifer else "forest_deciduous"
        group = (
            has_group
            and leaf != "broadleaved"
            and v < FOREST_GROUP_MAX_V
            and bool(gentle[n])
            and _h("forest-group", key) < FOREST_GROUP_SHARE
        )
        radius = None
        margins = FOREST_MARGINS_M
        if group:
            role = "forest_group"
            model = models.pick(role, f"forest/{key}")
            if model is not None:
                radius = max(CLEARANCE_M["tree"], 0.45 * model.radius)
                margins = (max(FOREST_MARGINS_M[0], radius), FOREST_MARGINS_M[1], max(3.0, radius))
        cands.append(
            _Cand(
                f"forest/{key}",
                role,
                "forest",
                "tree",
                3 if v >= FOREST_EDGE_V else 5,
                v,
                [(float(xs[k]), float(ys[k]), None)],
                owners[k].id,
                margins=margins,
                radius=radius,
            )
        )
    return cands, step


# --------------------------------------------------------------------------------------
# Decide
# --------------------------------------------------------------------------------------


def _space(
    graph: RoadGraph | None,
    buildings: Sequence[Building],
    water: WaterBuild | None,
    extent: tuple[float, float],
    keep_out: Sequence[RoadEdge] = (),
    on_road: Callable[[F64, F64], NDArray[np.bool_]] | None = None,
) -> _Ctx:
    roads: list[tuple[float, float, float, float, float, int]] = []
    paths: list[tuple[float, float, float, float, float, int]] = []
    edges = (tuple(graph.edges) if graph is not None else ()) + tuple(keep_out)
    if edges:
        for n, edge in enumerate(edges):
            if edge.tunnel:
                continue
            pts = edge.points
            half = edge.width_m / 2 + (BRIDGE_EXTRA_M if edge.bridge else 0.0)
            target = roads if edge.for_vehicles else paths if edge.mode == "pedestrian" else None
            if target is None:
                continue
            for (ax, ay), (bx, by) in itertools.pairwise(pts):
                target.append((ax, ay, bx, by, half, n))
    rings = [b.rings for b in sorted(buildings, key=lambda b: b.id)]
    walk_keeps: list[tuple[float, float, float, float, float, int]] = []
    for n, edge in enumerate(keep_out):
        if edge.highway not in NUDGE_KINDS:
            continue
        for (ax, ay), (bx, by) in itertools.pairwise(edge.points):
            walk_keeps.append((ax, ay, bx, by, edge.width_m / 2, n))
    return _Ctx(
        extent,
        SegmentIndex(roads, reach=60.0),
        SegmentIndex(paths, reach=60.0),
        BuildingIndex(rings),
        WaterMask(water, WATER_MARGIN_M),
        {},
        SegmentIndex(walk_keeps, reach=60.0) if walk_keeps else None,
        on_road=on_road,
    )


def _accept(
    resolved: list[tuple[_Cand, float, float, float | None]],
    models: PropModels,
    ctx: _Ctx,
    occupancy: Occupancy,
) -> list[Placement]:
    resolved.sort(key=lambda r: (r[0].tier, -r[0].value, r[0].id))
    out = []
    for cand, x, y, heading in resolved:
        model = models.pick(cand.role, cand.id)
        if model is None:
            ctx.count(f"{cand.rule}:no model for {cand.role}")
            continue
        if not in_core_box(x, y):
            ctx.count(f"{cand.rule}:outside the core box")
            continue
        radius = cand.radius or CLEARANCE_M.get(cand.category, 1.0)
        if not occupancy.free(x, y, radius):
            ctx.count(f"{cand.rule}:clearance")
            continue
        occupancy.add(x, y, radius)
        if heading is None:
            heading = _heading(model.facing, ctx.roads.nearest(x, y), x, y, cand.id)
        else:
            heading = _adapt(heading, model.facing, cand.id)
        veg = model.category in ("tree", "bush")
        foot = TREE_FOOT_M if veg else FURNITURE_FOOT_M
        if model.role == "forest_group":
            foot = max(TREE_FOOT_M, 0.25 * model.radius)
        out.append(
            Placement(
                id=cand.id,
                model=model.name,
                model_id=model.model_id,
                x=round(x, 3),
                y=round(y, 3),
                base_z=model.base_z,
                heading=round(heading % 360.0, 3),
                rule=cand.rule,
                category=cand.category,
                tier=cand.tier,
                value=round(cand.value, 6),
                source=cand.source,
                tile=tile_index(x, y),
                foot_m=foot,
                sink_m=TREE_SINK_M if veg else FURNITURE_SINK_M,
                dynamic=model.dynamic,
            )
        )
    return out


BUDGET_FIRST = ("signals", "stop_signs")
"""Rules whose placements the budget keeps before all others (module notes, step 4)."""


def _thin(placements: list[Placement], budget: PropBudget) -> list[Placement]:
    order = sorted(placements, key=lambda p: (p.rule not in BUDGET_FIRST, p.tier, -p.value, p.id))
    per_tile: dict[int, int] = {}
    dynamic = 0
    kept: list[Placement] = []
    for p in order:
        if len(kept) >= budget.total:
            break
        if per_tile.get(p.tile, 0) >= budget.per_tile:
            continue
        if p.dynamic and dynamic >= budget.dynamic:
            continue
        per_tile[p.tile] = per_tile.get(p.tile, 0) + 1
        dynamic += int(p.dynamic)
        kept.append(p)
    return kept


def _peak(
    placements: Sequence[Placement], radius: float, extent: tuple[float, float]
) -> tuple[int, float, float, float]:
    if not placements:
        return (0, 0.0, 0.0, radius)
    cell = 50.0
    lo, hi = extent
    n = max(1, math.ceil((hi - lo) / cell))
    hist = np.zeros((n, n), dtype=np.int64)
    for p in placements:
        r = min(max(int((p.y - lo) // cell), 0), n - 1)
        c = min(max(int((p.x - lo) // cell), 0), n - 1)
        hist[r, c] += 1
    k = math.ceil(radius / cell)
    offs = [
        (dr, dc)
        for dr in range(-k, k + 1)
        for dc in range(-k, k + 1)
        if (dr * cell) ** 2 + (dc * cell) ** 2 <= radius**2
    ]
    pad = np.pad(hist, k)
    total = np.zeros_like(hist)
    for dr, dc in offs:
        total += pad[k + dr : k + dr + n, k + dc : k + dc + n]
    br, bc = (int(v) for v in np.unravel_index(int(np.argmax(total)), total.shape))
    return (int(total[br, bc]), lo + (bc + 0.5) * cell, lo + (br + 0.5) * cell, radius)


def decide_props(
    features: PropFeatures,
    models: PropModels,
    *,
    graph: RoadGraph | None = None,
    buildings: Sequence[Building] = (),
    water: WaterBuild | None = None,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    rules: PropRules = PropRules(),
    budget: PropBudget = PropBudget(),
    ground: GroundFn | None = None,
    peak_radius_m: float = 300.0,
    keep_out: Sequence[RoadEdge] = (),
    on_road: Callable[[F64, F64], NDArray[np.bool_]] | None = None,
) -> PropPlan:
    """Placements for the features (see the module docstring for the method).

    ``graph`` is the cleaned road graph (``generate.roads.clean_graph``), ``buildings``
    the buildings that are drawn, ``water`` the water bodies. ``ground`` (optional,
    terrain height for arrays of x, y) only keeps tree groups off steep slopes.
    ``keep_out`` are more carriageways to keep clear (airfield strips and aprons,
    ``airfield.keep_out_edges``); they take no part in the road rules. ``on_road``
    tests points against the drawn road surface, kept clear like a carriageway.
    """
    ctx = _space(graph, buildings, water, extent, keep_out, on_road)
    graph = graph if graph is not None else RoadGraph((), ())
    notes: list[str] = list(models.notes)
    cands: list[_Cand] = []
    lit: list[str] = []
    phases: list[tuple[str, str, int]] = []
    if rules.mapped:
        cands += _mapped(features, ctx)
    if rules.signals:
        sig, lit, unmatched, phases = _signals(features, graph, rules, ctx)
        cands += sig
        if unmatched:
            notes.append(f"{unmatched} mapped signals not within {SIGNAL_SNAP_M:g} m of a junction")
    if rules.stop_signs:
        cands += _stop_signs(features, graph, rules, ctx, lit)
    commercial = (
        _commercial_edges(graph, buildings, features)
        if (rules.lamps or rules.commercial)
        else set()
    )
    if rules.lamps:
        centroids = np.array([b.centroid for b in buildings], dtype=np.float64).reshape(-1, 2)
        cands += _lamps(graph, features, centroids, commercial, rules)
    if rules.commercial:
        cands += _commercial(graph, commercial, rules)
    if rules.street_trees:
        cands += _street_trees(graph)
    if rules.parks:
        cands += _parks(features)
    occupancy = Occupancy()
    accepted = _accept(_resolve(ctx, cands), models, ctx, occupancy)
    spacing = None
    if rules.forest:
        left = (budget.total - len(accepted)) * FOREST_BUDGET_SHARE
        # With forest stands the woods are filled without objects: stock trees only take
        # what the other rules leave, never a floor that would thin street trees.
        floor = 0.0 if rules.forest_reach_m is not None else budget.total * FOREST_MIN_SHARE
        target = max(left, floor)
        forest, spacing = _forest(
            features.areas_of("wood"), ctx, target, models, ground, rules.forest_reach_m
        )
        accepted += _accept(_resolve(ctx, forest), models, ctx, occupancy)
    before: dict[str, int] = {}
    for p in accepted:
        before[p.category] = before.get(p.category, 0) + 1
    kept = _thin(accepted, budget)
    thinned = len(accepted) - len(kept)
    if thinned:
        ctx.count("budget", thinned)
    kept.sort(key=lambda p: p.id)
    after: dict[str, int] = {}
    by_rule: dict[str, int] = {}
    used: dict[str, int] = {}
    tiles: dict[int, int] = {}
    for p in kept:
        after[p.category] = after.get(p.category, 0) + 1
        by_rule[p.rule] = by_rule.get(p.rule, 0) + 1
        used[p.model] = used.get(p.model, 0) + 1
        tiles[p.tile] = tiles.get(p.tile, 0) + 1
    dense = max(sorted(tiles), key=lambda t: tiles[t]) if tiles else -1
    want = {f"signals/{n}/{e}": ph for n, e, ph in phases}
    wrong = sum(1 for p in kept if p.id in want and light_phase(p) != want[p.id])
    if wrong:
        notes.append(f"{wrong} traffic lights show another phase than their approach")
    # An approach whose light was not placed (no legal spot, a clash, the budget) is
    # left unlit in the path files too, so cars never stop at a light nobody sees.
    placed = {p.id for p in kept if p.rule == "signals"}
    unlit = [ph for ph in phases if f"signals/{ph[0]}/{ph[1]}" not in placed]
    if unlit:
        notes.append(f"{len(unlit)} signalled approaches left unlit: no light could be placed")
    phases = [ph for ph in phases if f"signals/{ph[0]}/{ph[1]}" in placed]
    return PropPlan(
        placements=tuple(kept),
        before=dict(sorted(before.items())),
        after=dict(sorted(after.items())),
        by_rule=dict(sorted(by_rule.items())),
        rejected=dict(sorted(ctx.rejected.items())),
        nudged=dict(sorted(ctx.nudged.items())),
        models_used=dict(sorted(used.items(), key=lambda kv: (-kv[1], kv[0]))),
        densest_tile=(dense, tiles.get(dense, 0)),
        peak_within=_peak(kept, peak_radius_m, extent),
        forest_spacing_m=spacing,
        signal_junctions=tuple(lit),
        notes=tuple(notes),
        signal_phases=tuple(phases),
        signal_unlit=tuple(unlit),
    )


# --------------------------------------------------------------------------------------
# Height and canopy colour
# --------------------------------------------------------------------------------------


def ground_heights(placements: Sequence[Placement], height: GroundFn) -> F64:
    """Origin Z per placement: the lowest terrain over the foot (centre and four points
    at ``foot_m``), minus ``base_z`` and the sink. Models stay upright."""
    if not placements:
        return np.zeros(0)
    x = np.array([p.x for p in placements])
    y = np.array([p.y for p in placements])
    foot = np.array([p.foot_m for p in placements])
    samples = [height(x, y)]
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        samples.append(height(x + dx * foot, y + dy * foot))
    low = np.min(np.stack([np.asarray(s, dtype=np.float64) for s in samples]), axis=0)
    base = np.array([p.base_z for p in placements])
    sink = np.array([p.sink_m for p in placements])
    out: F64 = low - base - sink
    return out


def _box_blur(a: NDArray[np.float64], k: int) -> NDArray[np.float64]:
    if k <= 0:
        return a
    out = a
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (k + 1, k)
        c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis)
        size = c.shape[axis]
        hi = np.take(c, np.arange(2 * k + 1, size), axis=axis)
        lo = np.take(c, np.arange(0, size - 2 * k - 1), axis=axis)
        out = (hi - lo) / (2 * k + 1)
    return out


def forest_weight(
    features: PropFeatures,
    origin: tuple[float, float],
    spacing: float,
    shape: tuple[int, int],
    *,
    feather_m: float = 50.0,
    kinds: tuple[str, ...] = ("wood",),
) -> NDArray[np.float32]:
    """A weight in [0, 1] per height-grid node (node (r, c) at origin + (c, r) *
    spacing): 1 deep inside mapped woods, 0 outside, feathered across the edge over
    about ``feather_m`` (two box blurs, so the edge itself is near 0.5). Even-odd per
    wood, so clearings stay clear; overlapping woods join."""
    mask = np.zeros(shape, dtype=bool)
    for area in features.areas_of(*kinds):
        mask |= fill_even_odd(area.rings, origin[0], origin[1], spacing, shape)
    k = max(0, round(feather_m / spacing / 4))
    weight = _box_blur(_box_blur(mask.astype(np.float64), k), k)
    return np.clip(weight, 0.0, 1.0).astype(np.float32)


# --------------------------------------------------------------------------------------
# Keep-out test for other stages (forest stands)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class KeepOut:
    """Where something may stand, from the same spatial indexes the props use: ``free``
    is True where a point is at least the given clearances from every carriageway,
    walk, building, water and extra keep-out line; ``road_distance`` is metres beyond
    the nearest carriageway or walk edge (at most the index reach, 60 m)."""

    free: Callable[[F64, F64], NDArray[np.bool_]]
    road_distance: Callable[[F64, F64], F64]


def keep_out_test(
    *,
    graph: RoadGraph | None,
    buildings: Sequence[Building],
    water: WaterBuild | None,
    extent: tuple[float, float],
    road_m: float,
    path_m: float,
    building_m: float,
    water_m: float,
    keep_out: Sequence[RoadEdge] = (),
    lines: Sequence[tuple[F64, float]] = (),
) -> KeepOut:
    """A keep-out test (``KeepOut``). ``lines`` are more keep-out polylines with their
    half widths (rail beds, flood banks), kept ``road_m`` clear like a carriageway."""
    ctx = _space(graph, buildings, water, extent, keep_out)
    wet = WaterMask(water, water_m)
    segs = []
    for n, (pts, half) in enumerate(lines):
        p = np.asarray(pts, dtype=np.float64)
        for (ax, ay), (bx, by) in itertools.pairwise(p[:, :2]):
            segs.append((float(ax), float(ay), float(bx), float(by), float(half), n))
    extra = SegmentIndex(segs, reach=60.0)

    def free(x: F64, y: F64) -> NDArray[np.bool_]:
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        margins = np.tile(np.array([road_m, path_m, building_m]), (x.size, 1))
        ok: NDArray[np.bool_] = _check(ctx, x, y, margins) == 0
        if ok.any():
            idx = np.flatnonzero(ok)
            bad = wet.wet(x[idx], y[idx]) | (extra.clearance(x[idx], y[idx]) < road_m)
            ok[idx[bad]] = False
        return ok

    def road_distance(x: F64, y: F64) -> F64:
        out: F64 = np.minimum(ctx.roads.clearance(x, y), ctx.paths.clearance(x, y))
        return out

    return KeepOut(free, road_distance)
