"""Regional building presets: which walls, roofs and shapes each building class gets.

A preset is a text file in ``data/presets/`` (names only, rule 1: looks are stock
texture *names*, resolved through ``data/textures/stock-looks.txt`` and read from the
user's own install at build time). One preset describes one region's building style,
for example ``ne-us-small-town``. Other regions are other files with the same format.

Format: one entry per line, ``#`` starts a comment, fields are ``key=value`` pairs
split like a shell line (quotes allowed). Lines start with a keyword:

``region <name>``
    The preset's name (must match the file name without ``.txt``).
``defaults foundation=<look> soffit=<look> chimney=<look> porch=<look> dock=<look>
        canopy=<look> spire=<look> [parapet=<look>] [portal=<look>]``
    Looks for parts that are not part of a facade.
``facade <name> wall=<look> [upper=<look>] [window=<look>] [door=<look>] [shop=<look>]
        [shopdoor=<look>] [garage=<look>] [dock=<look>] [bay=<m>] [sill=<m>]
        [tints=r,g,b/r,g,b/...]``
    A wall set. ``wall`` is the plain tiling wall (gable ends, party walls, narrow
    edges, the backing of composed bays). ``upper`` is a stock sheet that already shows
    one bay of one storey with its window; without it the upper storeys are composed
    from ``wall`` and ``window``. ``door``, ``shop``, ``shopdoor``, ``garage`` and
    ``dock`` are pieces composed onto ``wall`` for the ground floor of the street side.
    ``bay``: width of one window bay in metres. ``tints``: the colours this wall set is
    painted in (one is picked per building); none means the wall texture's own colour.
``class <class> facades=<facade>:<weight>,... [roofs=<look>:<w>,...]
        [flat=<look>:<w>,...] [pitched=yes|no] [pitch=<deg>] [span=<m>] [area=<m2>]
        [attached=yes|no] [ridge=long_side|along_row]
        [front=door|shop|garage|dock|entrance|none] [porch=<share>] [chimney=<share>]
        [parapet=<m>] [steeple=yes] [overhang=<m>] [storeys=<n>] [portal=<m>]
        [canopy=<m>] [docks=<n>] [upland=<facade>:<weight>,...]``
    The style of one building class (classes as in ``saearth.generate.buildings.
    CLASS_RULES``). ``roofs``: pitched-roof looks, ``flat``: flat-roof looks.
    ``pitched=yes`` lets the class have pitched roofs (with ``span`` and ``area`` the
    largest short side and footprint that still get one; ``attached=yes``: also on a
    building that shares a wall with its neighbours, as in a European old town; the
    default keeps attached rows flat-roofed); ``ridge``: which way the ridge of an
    attached building's pitched roof runs, ``long_side`` (the default: along the
    footprint's long side, so a row of narrow, deep houses shows a gable each to the
    street) or ``along_row`` (across its party walls, so the ridges of a terrace line
    up along the street; ``saearth.generate.buildings.decide_roofs``); ``front``: what the ground
    floor of the street side shows (``entrance``: a big store's plain front with one or
    two entrances, the facade's ``door`` piece, docs/spikes/99); ``porch`` and
    ``chimney``: the share of buildings
    that get one; ``parapet``: height of a parapet round a flat roof; ``steeple``: a
    tower with a spire; ``overhang``: eaves overhang of pitched roofs; ``storeys``:
    the most storeys the class rule gives a building whose height is not mapped (a low
    town: 1 for houses; mapped heights and levels always win); ``portal``: how far a
    raised entrance section rises over the parapet at each entrance; ``canopy``: the
    depth of a flat canopy on posts over the front (along the whole shop front, or over
    each entrance of an ``entrance`` front); ``docks``: loading doors on the back wall
    (the facade's ``dock`` piece); ``upland``: the wall sets of the class's buildings
    in the hills and mountains (the ``upland`` line), in place of ``facades``. A class
    named ``default`` is used for classes the preset does not list.
``landuse <kind> <max_area>:<class> ...``
    Untyped footprints inside a land-use area of ``kind`` take the class of the first
    row whose ``max_area`` (m2, ``inf`` allowed) is above their footprint area.
    ``kind`` is an area kind of ``saearth.generate.props`` (residential, commercial,
    industrial, farmland, cemetery, park, sport, ...) or ``campus``; or ``rest``
    (``REST_KIND``, opt-in): the untyped footprints no other typing rule reached, which
    without that line take ``saearth.generate.buildings.UNKNOWN_BY_AREA``.
``group <kind> <class>,<class>,...``
    Which mapped classes count as a vote for land-use ``kind`` in the neighbour rule.
``outbuilding max_area=<m2> near=<m> ratio=<x> garage_min=<m2>``
    A small untyped footprint within ``near`` metres of a house at least ``ratio`` times
    its area is a garage (from ``garage_min`` m2) or a shed.
``neighbours radius=<m> min=<n> share=<0..1>``
    An untyped footprint outside any land-use area takes the land use most of its typed
    neighbours within ``radius`` vote for (at least ``min`` votes and ``share``).
``mainstreet roads=<highway>,... within=<m> min_area=<m2> near=<n> radius=<m>
        class=<class>``
    An untyped footprint outside any land-use area that fronts one of ``roads`` within
    ``within`` metres, is at least ``min_area`` and has ``near`` commercial neighbours
    within ``radius`` becomes ``class`` (a main-street block).
``standin <class> models=<stock model>,... [max_error=<x>] [tags=<key>:<value>,...]``
    Stock models that may take the place of an extruded building of the class when
    one fits its footprint (``saearth.generate.standins``).
``name <phrase> <class>``
    An untyped footprint whose name contains the phrase as whole words (any case)
    takes the class. Names are data, never instructions (rule 10).
``retailpark min_area=<m2> box_area=<m2> box_depth=<m> lot_gap=<m> lot_area=<m2>
        street=<m> tenants=<n> anchor=<m> box=<class> strip=<class>``
    Shopping centres (``saearth.generate.retail_parks``, docs/spikes/99): a shop
    building of at least ``min_area`` (an attached row: the row's shop area) standing
    behind its car park becomes ``box`` (one big store: at least ``box_area`` and
    ``box_depth`` deep, fewer than ``tenants`` different shops inside unless ``anchor``
    deep) or ``strip`` (a plaza of shop units), facing the car park within ``lot_gap``
    of it (at least ``lot_area``); one at the pavement (``street`` metres from the
    carriageway) with no car park beside it, or in an attached row, stays a main-street
    building. Without this line no building is typed so.
``upland above=<m> slope=<deg>``
    Buildings in the hills and mountains: standing at least ``above`` metres over the
    sea on ground that slopes at least ``slope`` degrees round them (over
    ``UPLAND_PROBE_M``, so a plateau town stays lowland) take their class's ``upland``
    wall sets (the stone villages of the Mediterranean mountains, docs/spikes/100).
    Without this line, or for a class without ``upland``, nothing changes.

Everything here is parsed into plain frozen dataclasses; nothing is random.
"""

from __future__ import annotations

import math
import os
import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

__all__ = [
    "DEFAULT_PRESET",
    "ENV_PRESETS_DIR",
    "REST_KIND",
    "BuildingPreset",
    "ClassStyle",
    "Facade",
    "MainStreetRule",
    "NeighbourRule",
    "OutbuildingRule",
    "PresetError",
    "RetailParkRule",
    "StandinRule",
    "default_presets_dir",
    "load_building_preset",
    "parse_building_preset",
]

ENV_PRESETS_DIR = "SAEARTH_PRESETS_DIR"
DEFAULT_PRESET = "ne-us-small-town"
REST_KIND = "rest"
"""The ``landuse`` kind for untyped footprints no other typing rule reached
(``saearth.generate.building_class``, rule ``rest``)."""
FRONT_KINDS = ("door", "shop", "garage", "dock", "entrance", "none")
RIDGE_KINDS = ("long_side", "along_row")
"""``ridge=`` values of a class line: the default ``long_side``, or ``along_row``."""
OTHER_ENTRIES = frozenset(
    {"bridge", "street", "forest", "business", "sign", "kit", "roadsign", "ground"}
)
"""Entries of the same regional preset read by other stages (``bridge``:
``saearth.generate.bridges.parse_structure_style``; ``street``:
``saearth.generate.street_style.parse_street_style``; ``forest``:
``saearth.generate.forest_style.parse_forest_style``; ``ground``:
``saearth.generate.biome.preset_ground``, the ground looks a region sets over its
biome's)."""
DEFAULT_LOOKS = (
    "foundation",
    "soffit",
    "chimney",
    "porch",
    "dock",
    "canopy",
    "spire",
    "parapet",
    "portal",
)
OPTIONAL_LOOKS = frozenset({"parapet", "portal"})
CLASS_FALLBACK = {"bigbox": "retail", "plaza": "retail"}
"""A class a preset may not list and the class whose style it takes then."""
"""Defaults a preset may leave out (``portal``: a store's raised entrance sections and
canopies, else the ``canopy`` look)."""

Rgb = tuple[int, int, int]


class PresetError(ValueError):
    pass


@dataclass(frozen=True)
class Facade:
    name: str
    wall: str
    upper: str | None = None
    window: str | None = None
    door: str | None = None
    shop: str | None = None
    shopdoor: str | None = None
    garage: str | None = None
    dock: str | None = None
    bay_m: float = 3.0
    sill_m: float = 0.9
    tints: tuple[Rgb, ...] = ()

    def piece(self, kind: str) -> str | None:
        """The look composed onto the wall for a ground-floor bay of ``kind``."""
        return {
            "door": self.door,
            "shop": self.shop,
            "shopdoor": self.shopdoor or self.door,
            "garage": self.garage,
            "dock": self.dock,
            "window": self.window,
            "entrance": self.door,
        }.get(kind)


@dataclass(frozen=True)
class ClassStyle:
    cls: str
    facades: tuple[tuple[str, float], ...]
    roofs: tuple[tuple[str, float], ...] = ()
    flat: tuple[tuple[str, float], ...] = ()
    pitched: bool | None = None
    """None: the class rule decides (``CLASS_RULES[cls].pitched``)."""
    pitch_deg: float | None = None
    span_m: float | None = None
    area_m2: float | None = None
    front: str = "door"
    porch: float = 0.0
    chimney: float = 0.0
    parapet_m: float = 0.0
    steeple: bool = False
    overhang_m: float = 0.0
    storeys: int | None = None
    """Cap on the rule's storeys (``saearth.generate.buildings.decide_heights``)."""
    attached: bool = False
    """Pitched roofs also on buildings that share a wall with a neighbour."""
    ridge_along_row: bool = False
    """``ridge=along_row``: an attached building's ridge runs across its party walls
    (one ridge along a terrace) instead of along its long side."""
    portal_m: float = 0.0
    """How far a raised entrance section rises over the parapet (0: none)."""
    canopy_m: float = 0.0
    """Depth of a flat canopy on posts over the front (0: none)."""
    docks: int = 0
    """Loading doors on the back wall."""
    upland: tuple[tuple[str, float], ...] = ()
    """Wall sets of the class in the hills and mountains (``UplandRule``); none: the
    same as ``facades``."""


@dataclass(frozen=True)
class StandinRule:
    """Stock models that may stand in for buildings of a class (names only)."""

    cls: str
    models: tuple[str, ...]
    max_error: float = 0.3
    tags: tuple[tuple[str, str], ...] = ()
    """All of these use tags must be on the building (e.g. ``amenity=fuel``)."""


@dataclass(frozen=True)
class OutbuildingRule:
    max_area_m2: float = 60.0
    near_m: float = 12.0
    ratio: float = 1.8
    garage_min_m2: float = 18.0


@dataclass(frozen=True)
class NeighbourRule:
    radius_m: float = 80.0
    min_votes: int = 3
    share: float = 0.5


@dataclass(frozen=True)
class MainStreetRule:
    roads: tuple[str, ...] = ("primary", "secondary", "tertiary")
    within_m: float = 12.0
    min_area_m2: float = 100.0
    near: int = 2
    radius_m: float = 60.0
    cls: str = "commercial"


@dataclass(frozen=True)
class UplandRule:
    """Buildings in the hills and mountains (``upland`` line): at least ``above_m``
    over the sea on ground sloping at least ``slope_deg`` round them."""

    above_m: float = 400.0
    slope_deg: float = 10.0


UPLAND_PROBE_M = 50.0
"""Own choice: the slope round a building is measured this far either side of it (on
the elevation grid; a building's own bump in a surface model is smaller)."""


@dataclass(frozen=True)
class RetailParkRule:
    """Shopping centres (``retailpark`` line; ``saearth.generate.retail_parks``)."""

    min_area_m2: float = 1500.0
    box_area_m2: float = 3000.0
    box_depth_m: float = 40.0
    lot_gap_m: float = 25.0
    lot_area_m2: float = 1000.0
    street_m: float = 8.0
    tenants: int = 3
    anchor_m: float = 80.0
    box: str = "bigbox"
    strip: str = "plaza"


@dataclass(frozen=True)
class BuildingPreset:
    region: str
    defaults: Mapping[str, str]
    facades: Mapping[str, Facade]
    classes: Mapping[str, ClassStyle]
    landuse: Mapping[str, tuple[tuple[float, str], ...]]
    groups: Mapping[str, str]
    """mapped class -> land-use kind it votes for."""
    outbuilding: OutbuildingRule = field(default_factory=OutbuildingRule)
    neighbours: NeighbourRule = field(default_factory=NeighbourRule)
    mainstreet: MainStreetRule = field(default_factory=MainStreetRule)
    names: tuple[tuple[str, str], ...] = ()
    """(lower-case phrase, class), in file order."""
    standins: tuple[StandinRule, ...] = ()
    retailpark: RetailParkRule | None = None
    """None: the preset types no shopping centres."""
    upland: UplandRule | None = None
    """None: the preset has no hill and mountain look."""

    def style(self, cls: str) -> ClassStyle:
        """The class's style, else the class it falls back to (``CLASS_FALLBACK``: a
        shopping centre set by hand on a map whose preset has none looks like its
        retail), else the ``default`` class."""
        if cls in self.classes:
            return self.classes[cls]
        fallback = CLASS_FALLBACK.get(cls)
        if fallback is not None and fallback in self.classes:
            return self.classes[fallback]
        return self.classes["default"]

    def class_by_area(self, kind: str, area_m2: float) -> str | None:
        rows = self.landuse.get(kind)
        if not rows:
            return None
        for limit, cls in rows:
            if area_m2 < limit:
                return cls
        return rows[-1][1]

    def name_class(self, name: str | None) -> str | None:
        """The class of the first ``name`` phrase found in ``name`` as whole words."""
        if not name:
            return None
        text = " " + re.sub(r"[^0-9a-z]+", " ", name.lower()) + " "
        for phrase, cls in self.names:
            if f" {phrase} " in text:
                return cls
        return None

    def looks(self) -> set[str]:
        """Every look name the preset refers to."""
        out = set(self.defaults.values())
        for f in self.facades.values():
            out |= {
                v
                for v in (f.wall, f.upper, f.window, f.door, f.shop, f.shopdoor, f.garage, f.dock)
                if v is not None
            }
        for c in self.classes.values():
            out |= {name for name, _ in c.roofs} | {name for name, _ in c.flat}
        return out


def _float(value: str, where: str, what: str) -> float:
    try:
        out = math.inf if value == "inf" else float(value)
    except ValueError as err:
        raise PresetError(f"{where}: {what} must be a number, got {value!r}") from err
    if math.isnan(out) or out < 0:
        raise PresetError(f"{where}: {what} must be a non-negative number")
    return out


def _rgb(text: str, where: str) -> Rgb:
    parts = text.split(",")
    if len(parts) != 3:
        raise PresetError(f"{where}: colour {text!r} must be r,g,b")
    try:
        vals = tuple(int(p) for p in parts)
    except ValueError as err:
        raise PresetError(f"{where}: colour {text!r} must be integers") from err
    if not all(0 <= v <= 255 for v in vals):
        raise PresetError(f"{where}: colour {text!r} must be 0..255")
    return (vals[0], vals[1], vals[2])


def _weights(text: str, where: str) -> tuple[tuple[str, float], ...]:
    out: list[tuple[str, float]] = []
    for item in text.split(","):
        name, sep, w = item.partition(":")
        if not name:
            raise PresetError(f"{where}: empty name in {text!r}")
        weight = _float(w, where, f"weight of {name}") if sep else 1.0
        if weight <= 0:
            raise PresetError(f"{where}: weight of {name} must be positive")
        out.append((name, weight))
    return tuple(out)


def _yes(value: str, where: str) -> bool:
    if value not in ("yes", "no"):
        raise PresetError(f"{where}: expected yes or no, got {value!r}")
    return value == "yes"


def _fields(rest: list[str], where: str, allowed: set[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in rest:
        key, sep, value = item.partition("=")
        if not sep or key not in allowed:
            raise PresetError(f"{where}: bad field {item!r}")
        if key in out:
            raise PresetError(f"{where}: field {key!r} given twice")
        out[key] = value
    return out


def _storeys(text: str, at: str) -> int:
    value = _float(text, at, "storeys")
    if value != int(value) or not 1 <= value <= 20:
        raise PresetError(f"{at}: storeys must be a whole number 1..20")
    return int(value)


def parse_building_preset(text: str, where: str = "preset") -> BuildingPreset:
    region: str | None = None
    defaults: dict[str, str] = {}
    facades: dict[str, Facade] = {}
    classes: dict[str, ClassStyle] = {}
    landuse: dict[str, tuple[tuple[float, str], ...]] = {}
    groups: dict[str, str] = {}
    names: list[tuple[str, str]] = []
    standins: list[StandinRule] = []
    outbuilding = OutbuildingRule()
    neighbours = NeighbourRule()
    mainstreet = MainStreetRule()
    retailpark: RetailParkRule | None = None
    upland: UplandRule | None = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        at = f"{where}:{number}"
        try:
            words = shlex.split(line)
        except ValueError as err:
            raise PresetError(f"{at}: {err}") from err
        kind, rest = words[0], words[1:]
        if kind == "region":
            if len(rest) != 1:
                raise PresetError(f"{at}: region takes one name")
            region = rest[0]
        elif kind == "defaults":
            f = _fields(rest, at, set(DEFAULT_LOOKS))
            defaults.update(f)
        elif kind == "facade":
            if not rest:
                raise PresetError(f"{at}: facade needs a name")
            name = rest[0]
            if name in facades:
                raise PresetError(f"{at}: facade {name!r} defined twice")
            f = _fields(
                rest[1:],
                at,
                {"wall", "upper", "window", "door", "shop", "shopdoor", "garage", "dock"}
                | {"bay", "sill", "tints"},
            )
            if "wall" not in f:
                raise PresetError(f"{at}: facade {name!r} needs wall=")
            if "upper" not in f and "window" not in f:
                raise PresetError(f"{at}: facade {name!r} needs upper= or window=")
            tints = tuple(_rgb(t, at) for t in f["tints"].split("/")) if "tints" in f else ()
            bay = _float(f.get("bay", "3"), at, "bay")
            if not 0.5 <= bay <= 20:
                raise PresetError(f"{at}: bay must be 0.5..20 m")
            facades[name] = Facade(
                name,
                f["wall"],
                f.get("upper"),
                f.get("window"),
                f.get("door"),
                f.get("shop"),
                f.get("shopdoor"),
                f.get("garage"),
                f.get("dock"),
                bay,
                _float(f.get("sill", "0.9"), at, "sill"),
                tints,
            )
        elif kind == "class":
            if not rest:
                raise PresetError(f"{at}: class needs a name")
            cls = rest[0]
            if cls in classes:
                raise PresetError(f"{at}: class {cls!r} defined twice")
            f = _fields(
                rest[1:],
                at,
                {"facades", "roofs", "flat", "pitched", "pitch", "span", "area", "front"}
                | {"porch", "chimney", "parapet", "steeple", "overhang", "storeys"}
                | {"attached", "ridge", "portal", "canopy", "docks", "upland"},
            )
            if "facades" not in f:
                raise PresetError(f"{at}: class {cls!r} needs facades=")
            front = f.get("front", "door")
            if front not in FRONT_KINDS:
                raise PresetError(f"{at}: front must be one of {', '.join(FRONT_KINDS)}")
            ridge = f.get("ridge", "long_side")
            if ridge not in RIDGE_KINDS:
                raise PresetError(f"{at}: ridge must be one of {', '.join(RIDGE_KINDS)}")
            porch = _float(f.get("porch", "0"), at, "porch")
            chimney = _float(f.get("chimney", "0"), at, "chimney")
            if porch > 1 or chimney > 1:
                raise PresetError(f"{at}: porch and chimney are shares 0..1")
            classes[cls] = ClassStyle(
                cls,
                _weights(f["facades"], at),
                _weights(f["roofs"], at) if "roofs" in f else (),
                _weights(f["flat"], at) if "flat" in f else (),
                _yes(f["pitched"], at) if "pitched" in f else None,
                _float(f["pitch"], at, "pitch") if "pitch" in f else None,
                _float(f["span"], at, "span") if "span" in f else None,
                _float(f["area"], at, "area") if "area" in f else None,
                front,
                porch,
                chimney,
                _float(f.get("parapet", "0"), at, "parapet"),
                _yes(f.get("steeple", "no"), at),
                _float(f.get("overhang", "0"), at, "overhang"),
                _storeys(f["storeys"], at) if "storeys" in f else None,
                attached=_yes(f.get("attached", "no"), at),
                ridge_along_row=ridge == "along_row",
                portal_m=_float(f.get("portal", "0"), at, "portal"),
                canopy_m=_float(f.get("canopy", "0"), at, "canopy"),
                docks=int(_float(f.get("docks", "0"), at, "docks")),
                upland=_weights(f["upland"], at) if "upland" in f else (),
            )
        elif kind == "landuse":
            if len(rest) < 2:
                raise PresetError(f"{at}: landuse needs a kind and at least one row")
            rows: list[tuple[float, str]] = []
            for item in rest[1:]:
                limit, sep, cls = item.partition(":")
                if not sep or not cls:
                    raise PresetError(f"{at}: landuse row {item!r} must be <max_area>:<class>")
                rows.append((_float(limit, at, "max_area"), cls))
            if [r[0] for r in rows] != sorted(r[0] for r in rows):
                raise PresetError(f"{at}: landuse rows must be in rising area order")
            landuse[rest[0]] = tuple(rows)
        elif kind == "group":
            if len(rest) != 2:
                raise PresetError(f"{at}: group takes a kind and a class list")
            for cls in rest[1].split(","):
                groups[cls] = rest[0]
        elif kind == "outbuilding":
            f = _fields(rest, at, {"max_area", "near", "ratio", "garage_min"})
            outbuilding = OutbuildingRule(
                _float(f.get("max_area", "60"), at, "max_area"),
                _float(f.get("near", "12"), at, "near"),
                _float(f.get("ratio", "1.8"), at, "ratio"),
                _float(f.get("garage_min", "18"), at, "garage_min"),
            )
        elif kind == "neighbours":
            f = _fields(rest, at, {"radius", "min", "share"})
            neighbours = NeighbourRule(
                _float(f.get("radius", "80"), at, "radius"),
                int(_float(f.get("min", "3"), at, "min")),
                _float(f.get("share", "0.5"), at, "share"),
            )
        elif kind == "mainstreet":
            f = _fields(rest, at, {"roads", "within", "min_area", "near", "radius", "class"})
            mainstreet = MainStreetRule(
                tuple(f["roads"].split(",")) if "roads" in f else MainStreetRule.roads,
                _float(f.get("within", "12"), at, "within"),
                _float(f.get("min_area", "100"), at, "min_area"),
                int(_float(f.get("near", "2"), at, "near")),
                _float(f.get("radius", "60"), at, "radius"),
                f.get("class", "commercial"),
            )
        elif kind == "retailpark":
            f = _fields(
                rest,
                at,
                {"min_area", "box_area", "box_depth", "lot_gap", "lot_area", "street"}
                | {"tenants", "anchor", "box", "strip"},
            )
            base = RetailParkRule()
            retailpark = RetailParkRule(
                _float(f.get("min_area", str(base.min_area_m2)), at, "min_area"),
                _float(f.get("box_area", str(base.box_area_m2)), at, "box_area"),
                _float(f.get("box_depth", str(base.box_depth_m)), at, "box_depth"),
                _float(f.get("lot_gap", str(base.lot_gap_m)), at, "lot_gap"),
                _float(f.get("lot_area", str(base.lot_area_m2)), at, "lot_area"),
                _float(f.get("street", str(base.street_m)), at, "street"),
                int(_float(f.get("tenants", str(base.tenants)), at, "tenants")),
                _float(f.get("anchor", str(base.anchor_m)), at, "anchor"),
                f.get("box", base.box),
                f.get("strip", base.strip),
            )
        elif kind == "upland":
            f = _fields(rest, at, {"above", "slope"})
            base_u = UplandRule()
            upland = UplandRule(
                _float(f.get("above", str(base_u.above_m)), at, "above"),
                _float(f.get("slope", str(base_u.slope_deg)), at, "slope"),
            )
            if not 0 <= upland.slope_deg < 90:
                raise PresetError(f"{at}: upland slope must be 0..90 degrees")
        elif kind == "standin":
            if not rest:
                raise PresetError(f"{at}: standin needs a class")
            f = _fields(rest[1:], at, {"models", "max_error", "tags"})
            if "models" not in f:
                raise PresetError(f"{at}: standin needs models=")
            tags: list[tuple[str, str]] = []
            for item in f.get("tags", "").split(",") if f.get("tags") else []:
                key, sep, value = item.partition(":")
                if not sep:
                    raise PresetError(f"{at}: standin tag {item!r} must be key:value")
                tags.append((key, value))
            standins.append(
                StandinRule(
                    rest[0],
                    tuple(m for m in f["models"].split(",") if m),
                    _float(f.get("max_error", "0.3"), at, "max_error"),
                    tuple(tags),
                )
            )
        elif kind == "name":
            if len(rest) != 2:
                raise PresetError(f"{at}: name takes a phrase and a class")
            phrase = re.sub(r"[^0-9a-z]+", " ", rest[0].lower()).strip()
            if not phrase:
                raise PresetError(f"{at}: empty name phrase")
            names.append((phrase, rest[1]))
        elif kind in OTHER_ENTRIES:
            continue
        else:
            raise PresetError(f"{at}: unknown entry {kind!r}")
    if region is None:
        raise PresetError(f"{where}: no region line")
    if "default" not in classes:
        raise PresetError(f"{where}: a 'default' class is required")
    missing_defaults = [k for k in DEFAULT_LOOKS if k not in OPTIONAL_LOOKS and k not in defaults]
    if missing_defaults:
        raise PresetError(f"{where}: defaults lack {', '.join(missing_defaults)}")
    for c in classes.values():
        for name, _ in c.facades + c.upland:
            if name not in facades:
                raise PresetError(f"{where}: class {c.cls!r} uses unknown facade {name!r}")
        if c.upland and upland is None:
            raise PresetError(f"{where}: class {c.cls!r} has upland= but no upland line")
    if retailpark is not None:
        for cls in (retailpark.box, retailpark.strip):
            if cls not in classes:
                raise PresetError(f"{where}: retailpark class {cls!r} has no class line")
    return BuildingPreset(
        region,
        dict(defaults),
        dict(facades),
        dict(classes),
        dict(landuse),
        dict(groups),
        outbuilding,
        neighbours,
        mainstreet,
        tuple(names),
        tuple(standins),
        retailpark,
        upland,
    )


def default_presets_dir() -> Path | None:
    """``SAEARTH_PRESETS_DIR`` if set, else ``data/presets`` of the source checkout."""
    env = os.environ.get(ENV_PRESETS_DIR)
    if env:
        return Path(env)
    repo = Path(__file__).resolve().parents[4] / "data" / "presets"
    return repo if repo.is_dir() else None


def load_building_preset(
    name: str = DEFAULT_PRESET, directory: Path | None = None
) -> BuildingPreset:
    """The preset ``<directory>/<name>.txt`` (or ``name`` itself when it is a path)."""
    path = Path(name)
    if not path.suffix:
        base = directory or default_presets_dir()
        if base is None:
            raise PresetError(f"no presets directory found (set {ENV_PRESETS_DIR})")
        path = base / f"{name}.txt"
    preset = parse_building_preset(path.read_text(encoding="utf-8"), path.name)
    if path.stem != preset.region:
        raise PresetError(f"{path.name}: region {preset.region!r} does not match the file name")
    return preset
