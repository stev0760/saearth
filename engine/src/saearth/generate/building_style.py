"""Which wall set, roof and extras each building gets, from the regional preset.

``choose_styles(buildings, preset, fronts, groups)`` (after ``decide_roofs``) returns a
``BuildingStyle`` per building. Every choice is a weighted pick seeded by SHA-256 of a
stable ID (never Python's salted ``hash``, never random), so a building looks the same
in every build:

- the wall set (facade) and the roof look are seeded by the building's *group*: the
  attached row it belongs to (``building_class.attached_groups``), so a row of attached
  houses or a main-street block shares its brick and its roof; a detached building is
  its own group;
- the paint colour (one of the facade's tints) and a brightness variation of up to 5 %
  are seeded by the building's own ID, so neighbours in a row still differ a little;
- the street front (``building_class.road_fronts``) decides where the door, shopfront,
  garage door or loading doors go, and whether a porch fits: a porch needs a pitched
  roof and ``PORCH_DEPTH_M`` plus a metre of setback, a shopfront needs the street
  within ``SHOPFRONT_SETBACK_M`` (a shopping centre's front faces its car park and keeps
  its shopfront however far the street is, docs/spikes/99);
- a shopping centre's raised entrance sections, canopy and loading doors come from its
  class (``portal``, ``canopy``, ``docks``), the doors only where the wall set has a
  ``dock`` piece.

``roof_rules(preset)`` gives ``saearth.generate.buildings.decide_roofs`` the classes that
may have pitched roofs in this region.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate.building_class import Front
from saearth.generate.building_preset import UPLAND_PROBE_M, BuildingPreset, UplandRule
from saearth.generate.buildings import RETAIL_PARK_CLASSES, RoofRule, rule_class
from saearth.model.buildings import Building

__all__ = [
    "FRONT_MAX_M",
    "PORCH_DEPTH_M",
    "SHOPFRONT_SETBACK_M",
    "BuildingStyle",
    "apply_look_overrides",
    "choose_styles",
    "roof_rules",
    "style_counts",
]

Rgb = tuple[int, int, int]

PORCH_DEPTH_M = 2.2
"""Own estimate: a front porch about 7 ft deep."""
SHOPFRONT_SETBACK_M = 8.0
"""Own choice: a shopfront only when the street edge is this close (a main-street
block stands at the pavement)."""
FRONT_MAX_M = 40.0
"""Own choice: a building further than this from its street has no street front (no
door side is chosen; every wall is drawn alike)."""
PITCHED_CLASSES_DEFAULT = ("house", "residential")


@dataclass(frozen=True)
class BuildingStyle:
    cls: str
    facade: str
    tint: Rgb | None
    """Paint colour of the walls (None: the wall texture's own colour)."""
    roof_look: str
    roof_shade: float
    """Brightness factor of the roof colour (0.95 .. 1.05)."""
    front: tuple[float, float] | None
    """Unit direction to the street, when the building has a street front."""
    front_kind: str
    """``door``, ``shop``, ``garage``, ``dock``, ``entrance`` or ``none``."""
    setback_m: float | None
    porch: bool = False
    stoop: bool = False
    chimney: bool = False
    parapet_m: float = 0.0
    steeple: bool = False
    dock: bool = False
    overhang_m: float = 0.0
    group: str = ""
    portal_m: float = 0.0
    """A raised entrance section this far over the parapet (shopping centres)."""
    canopy_m: float = 0.0
    """A canopy this deep over the entrances or the shop front."""
    docks: int = 0
    """Loading doors on the back wall."""
    store: bool = False
    """A shopping centre (``RETAIL_PARK_CLASSES``) with a front: every wall facing the
    front is a front wall (``_facademesh.facing_edges``)."""
    shop_wing: bool = False
    """Its wall set has shop pieces, so a big store's shallow wing is drawn as shop
    units."""


def _hash(*parts: str) -> int:
    text = "\x1f".join(parts)
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")


def _unit(h: int) -> float:
    return (h % 1_000_003) / 1_000_003


def _pick(choices: Sequence[tuple[str, float]], h: int) -> str:
    total = sum(w for _, w in choices)
    x = _unit(h) * total
    for name, w in choices:
        if x < w:
            return name
        x -= w
    return choices[-1][0]


def apply_look_overrides(
    styles: Mapping[str, BuildingStyle],
    overrides: Mapping[str, Mapping[str, str]],
    preset: BuildingPreset,
) -> dict[str, BuildingStyle]:
    """The styles with the looks chosen by hand (``building_edits.look_overrides``):
    ``facade`` (a wall set of the preset), ``roof`` (a roof look) and ``shopfront``
    (``on``: a shopfront where the wall set has one and the building has a street front;
    ``off``: a door instead). A name the preset does not have is ignored."""
    from dataclasses import replace

    out = dict(styles)
    for bid, wanted in sorted(overrides.items()):
        st = out.get(bid)
        if st is None:
            continue
        name = wanted.get("facade")
        if name is not None and name in preset.facades:
            chosen = preset.facades[name]
            st = replace(
                st,
                facade=name,
                docks=st.docks if chosen.dock is not None else 0,
                shop_wing=st.store and chosen.shop is not None,
            )
            if st.front_kind != "none" and chosen.piece(st.front_kind) is None:
                st = replace(st, front_kind="door" if chosen.door is not None else "none")
        roof = wanted.get("roof")
        if roof is not None:
            st = replace(st, roof_look=roof)
        shop = wanted.get("shopfront")
        facade = preset.facades.get(st.facade)
        if shop == "on" and st.front is not None and facade is not None and facade.shop:
            st = replace(st, front_kind="shop", porch=False, stoop=False)
        elif shop == "off" and st.front_kind == "shop":
            st = replace(st, front_kind="door" if facade is not None and facade.door else "none")
        out[bid] = st
    return out


def roof_rules(preset: BuildingPreset) -> dict[str, RoofRule]:
    """Classes whose preset style says ``pitched=yes`` or ``pitched=no`` (with their
    pitch, largest span and footprint), for ``decide_roofs``."""
    out: dict[str, RoofRule] = {}
    for cls, style in sorted(preset.classes.items()):
        if style.pitched is None:
            continue
        out[cls] = RoofRule(
            style.pitched,
            style.pitch_deg,
            style.span_m,
            style.area_m2,
            style.attached,
            style.ridge_along_row,
        )
    return out


def storey_caps(preset: BuildingPreset) -> dict[str, int]:
    """Classes whose preset style caps the rule's storeys (``storeys=``), for
    ``decide_heights``."""
    return {
        cls: style.storeys
        for cls, style in sorted(preset.classes.items())
        if style.storeys is not None
    }


def upland_buildings(
    buildings: Sequence[Building],
    rule: UplandRule,
    ground: Callable[[NDArray[np.float64], NDArray[np.float64]], NDArray[np.floating]],
) -> frozenset[str]:
    """The buildings in the hills and mountains (``rule``): at least ``above_m`` over the
    sea at their centroid, on ground sloping at least ``slope_deg`` there, measured
    ``UPLAND_PROBE_M`` either side. ``ground(xs, ys)``: the real height over the sea."""
    if not buildings:
        return frozenset()
    x = np.array([b.centroid[0] for b in buildings], dtype=np.float64)
    y = np.array([b.centroid[1] for b in buildings], dtype=np.float64)
    e = UPLAND_PROBE_M
    z = np.asarray(ground(x, y), dtype=np.float64)
    dzx = (np.asarray(ground(x + e, y)) - np.asarray(ground(x - e, y))) / (2 * e)
    dzy = (np.asarray(ground(x, y + e)) - np.asarray(ground(x, y - e))) / (2 * e)
    slope = np.degrees(np.arctan(np.hypot(dzx, dzy)))
    keep = (z >= rule.above_m) & (slope >= rule.slope_deg - 1e-9)
    return frozenset(b.id for b, k in zip(buildings, keep.tolist(), strict=True) if k)


def choose_styles(
    buildings: Sequence[Building],
    preset: BuildingPreset,
    fronts: Mapping[str, Front],
    groups: Mapping[str, str] | None = None,
    upland: frozenset[str] = frozenset(),
) -> dict[str, BuildingStyle]:
    """The style of every building (after ``decide_roofs``); see the module docstring.
    ``upland``: buildings in the hills and mountains (``upland_buildings``), which take
    their class's ``upland`` wall sets where it has them."""
    out: dict[str, BuildingStyle] = {}
    for b in sorted(buildings, key=lambda x: x.id):
        cls = rule_class(b)
        cs = preset.style(cls)
        group = (groups or {}).get(b.id, b.id)
        mix = cs.upland if cs.upland and b.id in upland else cs.facades
        facade = preset.facades[_pick(mix, _hash(group, "facade"))]
        tint = None
        if facade.tints:
            base = facade.tints[_hash(b.id, "tint") % len(facade.tints)]
            k = 0.95 + 0.10 * _unit(_hash(b.id, "shade"))
            tint = (
                min(round(base[0] * k), 255),
                min(round(base[1] * k), 255),
                min(round(base[2] * k), 255),
            )
        pitched = b.roof in ("gabled", "hipped")
        roof_choices = cs.roofs if pitched and cs.roofs else cs.flat or cs.roofs
        if not roof_choices:
            roof_choices = preset.style("default").flat or preset.style("default").roofs
        roof_look = _pick(roof_choices, _hash(group, "roof"))
        roof_shade = 0.95 + 0.10 * _unit(_hash(b.id, "roofshade"))
        f = fronts.get(b.id)
        front = None
        setback = None
        kind = "none"
        if f is not None and f.setback_m <= FRONT_MAX_M and cls != "canopy":
            front = f.direction
            setback = f.setback_m
            kind = cs.front
            far = f.setback_m > SHOPFRONT_SETBACK_M and cls not in RETAIL_PARK_CLASSES
            if kind == "shop" and (far or facade.shop is None):
                kind = "door"
            if kind != "none" and facade.piece(kind) is None:
                kind = "door" if facade.door is not None else "none"
        porch = (
            kind == "door"
            and pitched
            and setback is not None
            and setback >= PORCH_DEPTH_M + 1.0
            and _unit(_hash(b.id, "porch")) < cs.porch
        )
        stoop = kind == "door" and not porch and setback is not None and setback >= 2.0
        chimney = pitched and _unit(_hash(b.id, "chimney")) < cs.chimney
        out[b.id] = BuildingStyle(
            cls,
            facade.name,
            tint,
            roof_look,
            roof_shade,
            front,
            kind,
            setback,
            porch=porch,
            stoop=stoop,
            chimney=chimney,
            parapet_m=cs.parapet_m if b.roof == "flat" else 0.0,
            # A generated steeple stands on a whole building; a mapped tower is a part.
            steeple=cs.steeple and b.kind == "building",
            dock=kind == "dock" and cs.front == "dock",
            overhang_m=cs.overhang_m if pitched else 0.0,
            group=group,
            portal_m=cs.portal_m if kind in ("entrance", "shop") and not pitched else 0.0,
            canopy_m=cs.canopy_m if kind in ("entrance", "shop") else 0.0,
            docks=cs.docks if facade.dock is not None and front is not None else 0,
            store=cls in RETAIL_PARK_CLASSES and front is not None,
            shop_wing=cls in RETAIL_PARK_CLASSES and front is not None and facade.shop is not None,
        )
    return out


def style_counts(styles: Mapping[str, BuildingStyle]) -> dict[str, dict[str, int]]:
    """Counts by facade, roof look, front kind and extra, for the build log."""
    out: dict[str, dict[str, int]] = {"facade": {}, "roof": {}, "front": {}, "extras": {}}
    for s in styles.values():
        out["facade"][s.facade] = out["facade"].get(s.facade, 0) + 1
        out["roof"][s.roof_look] = out["roof"].get(s.roof_look, 0) + 1
        out["front"][s.front_kind] = out["front"].get(s.front_kind, 0) + 1
        for name, on in (
            ("porch", s.porch),
            ("stoop", s.stoop),
            ("chimney", s.chimney),
            ("parapet", s.parapet_m > 0),
            ("steeple", s.steeple),
            ("dock", s.dock),
            ("portal", s.portal_m > 0),
            ("canopy", s.canopy_m > 0),
            ("docks", s.docks > 0),
        ):
            if on:
                out["extras"][name] = out["extras"].get(name, 0) + 1
    return {k: dict(sorted(v.items())) for k, v in out.items()}
