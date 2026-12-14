"""Zones: named, typed boxes that cover the whole core, for info.zon, text and population.

The game names the place the player is in after the smallest navigation zone box that
holds them (``CTheZones::FindSmallestZoneForPosition``: smallest by width plus height;
of two boxes the same size the one listed first; the whole-map ``SAN_AND`` box is the
starting candidate, so a box must be strictly smaller than the 6 km map to win). The
same box picks the population type, through its zone-info record. This stage writes no
game file (rule 6); ``ZonePlan`` holds plain data and the writers turn it into
info.zon, map.zon, text entries and script lines.

How the core is divided (all on a 50 m grid of cell centres, ``CELL_M``):

1. Names, from the least to the most specific, later layers overwriting earlier ones:
   an invented fallback per 2 km block (``"<town> North"``, the centre block plain
   ``"<town>"``); townships; protected areas; islands; incorporated places (city,
   borough, town, village polygons and ``place=*`` polygons); place nodes without a
   polygon of their name, as squares whose size depends on the place type, never over
   an incorporated place; named areas (parks, campuses, cemeteries, golf courses,
   industrial estates, named housing, airports). Inside each layer a smaller polygon
   wins over a larger one.
2. Kinds (``KINDS``): residential inside incorporated places, countryside elsewhere;
   then land use (residential, commercial, industrial, parks, woods and fields); then
   Downtown (invented: the commercial land nearest the town's place node, or a square
   round it); then the named areas' own kinds; water last.
3. Each cell's (name, kind) pair is its label. Patches under ``MIN_PATCH_CELLS`` are
   folded into the neighbour they share most border with; then each label is cut into
   rectangles row by row. If that needs more boxes than the budget, the grid is
   coarsened (100 m, 150 m, ...) and the cut repeated, so the result always fits.

Boxes tile the core with no gap and no overlap (edges are shared; the game counts an
edge in both boxes, and the smaller wins there). Every box carries a stable ID made from
its district's source feature, a display name, a kind and a stock population type.

Names are third-party text (rule 10): ``sanitize_name`` keeps only characters the stock
zone names use (letters, digits, space, ``'``, ``-``, ``.``), folds accents and dashes,
drops anything that could be a game formatting code (``~``), and fits the stock length
(``MAX_NAME_LEN``) with deterministic abbreviations. Each district records its original
name and whether it was mapped or invented.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from saearth.fetch.places import RawPlaces
from saearth.model.coords import CORE_HALF_M, LocalFrame

F64 = NDArray[np.float64]
I32 = NDArray[np.int32]
B = NDArray[np.bool_]

# --------------------------------------------------------------------------------------
# Game facts
# --------------------------------------------------------------------------------------

POP_TYPES: Mapping[str, int] = {
    "BUSINESS": 0,
    "DESERT": 1,
    "ENTERTAINMENT": 2,
    "COUNTRYSIDE": 3,
    "RESIDENTIAL_RICH": 4,
    "RESIDENTIAL_AVERAGE": 5,
    "RESIDENTIAL_POOR": 6,
    "GANGLAND": 7,
    "BEACH": 8,
    "SHOPPING": 9,
    "PARK": 10,
    "INDUSTRY": 11,
    "ENTERTAINMENT_BUSY": 12,
    "SHOPPING_BUSY": 13,
    "SHOPPING_POSH": 14,
    "RESIDENTIAL_RICH_SECLUDED": 15,
    "AIRPORT": 16,
    "GOLF_CLUB": 17,
    "OUT_OF_TOWN_FACTORY": 18,
    "AIRPORT_RUNWAY": 19,
}
"""The 20 stock population types: the section order of data/popcycle.dat (read only)
and ``eZonePopulationType`` in gta-reversed. A zone the script never sets keeps
RESIDENTIAL_AVERAGE (gta-reversed ``CZoneInfo`` default)."""

KINDS: tuple[str, ...] = (
    "countryside",
    "residential",
    "industrial",
    "downtown",
    "campus",
    "park",
    "water",
)

KIND_POP: Mapping[str, str] = {
    "downtown": "SHOPPING",
    "residential": "RESIDENTIAL_AVERAGE",
    "industrial": "INDUSTRY",
    "campus": "SHOPPING",
    "park": "PARK",
    "countryside": "COUNTRYSIDE",
    "water": "COUNTRYSIDE",
}
"""Population type per kind for a small temperate town: no beach, desert, casino or
gang types. SHOPPING is the stock "mainly average people shop here" mix; on a campus it
gives the young casual crowd. Water gets the sparse countryside mix."""

CATEGORY_POP: Mapping[str, str] = {"golf_course": "GOLF_CLUB"}
"""Named-area categories with their own population type, over the kind's."""

MAX_ZONES = 379
"""Navigation zones a file may add (380 in the game, one taken by ``SAN_AND``)."""
DEFAULT_BUDGET = 350
"""Boxes the stage aims for, leaving a few of the 379 for hand-made zones."""
CELL_M = 50.0
COARSER = (1, 2, 3, 4, 5, 6, 8, 10, 12)
"""Grid coarsening factors tried in order (50 m to 600 m cells)."""
MIN_PATCH_CELLS = 8
"""Patches under this many 50 m cells (2 ha) are folded into a neighbour."""
MIN_NAMED_CELLS = 8
"""Named areas covering fewer cells are dropped (their name would only flash by). The
default of ``build_zones(min_named_cells=...)``; a named area that meets the minimum is
also kept through folding and grid coarsening (see ``_fold_small``, ``_coarsen``)."""
WATER_COVER = 0.5
"""A cell is water when at least this share of it is water."""
Z_MIN = -500
Z_MAX = 2000
BLOCK_M = 2000.0
"""Fallback name blocks: a 3 x 3 grid over the core."""
DOWNTOWN_REACH_M = 800.0
"""Commercial land this close to the town's place node can be Downtown."""
DOWNTOWN_HALF_M = 300.0
"""Half the side of the invented Downtown square when no commercial land is mapped."""
DOWNTOWN_MAX_HALF_M = 700.0

PLACE_NODE_HALF_M: Mapping[str, float] = {
    "city": 1500.0,
    "town": 1000.0,
    "suburb": 600.0,
    "village": 500.0,
    "quarter": 400.0,
    "neighbourhood": 300.0,
    "hamlet": 300.0,
    "locality": 200.0,
    "isolated_dwelling": 100.0,
}
"""Half the side of the square a place node names when it has no polygon."""

INCORPORATED_BORDERS = frozenset({"city", "borough", "town", "village"})
INCORPORATED_PLACES = frozenset(
    {"city", "town", "village", "suburb", "quarter", "neighbourhood", "hamlet"}
)
TOWN_PLACES = ("city", "town", "village")
BUILT_UP_NODES = frozenset({"city", "town", "village", "suburb", "quarter", "neighbourhood"})
"""Place nodes whose square defaults to residential; a hamlet's stays countryside
unless land use says otherwise."""

# --------------------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------------------

MAX_NAME_LEN = 26
"""The longest stock zone name ("Randolph Industrial Estate"); the name is drawn in the
gothic font right-aligned with a 180 px wrap, so longer names may wrap."""

_DASHES = dict.fromkeys((0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212), "-")
_QUOTES = dict.fromkeys((0x2018, 0x2019, 0x201B, 0x02BC, 0x0060, 0x00B4), "'")
_INITIAL = re.compile(r"[A-Z]\.")
_ALLOWED = re.compile(r"[^A-Za-z0-9 '\-.]")
ABBREVIATIONS: tuple[tuple[str, str], ...] = (
    ("University", "Univ."),
    ("Township", "Twp."),
    ("Memorial", "Mem."),
    ("Elementary", "Elem."),
    ("International", "Intl."),
    ("Association", "Assn."),
    ("Saint", "St."),
    ("Mountain", "Mtn."),
    ("Mount", "Mt."),
    ("Junior", "Jr."),
    ("Senior", "Sr."),
    ("North", "N."),
    ("South", "S."),
    ("East", "E."),
    ("West", "W."),
)
"""Whole-word abbreviations tried, in order, when a name is too long."""
DROPPABLE = frozenset(
    {
        "Area",
        "Baptist",
        "Branch",
        "Catholic",
        "Community",
        "County",
        "Fork",
        "Jewish",
        "Lutheran",
        "Mem.",
        "Methodist",
        "Municipal",
        "Presbyterian",
        "Public",
        "Regional",
    }
)
"""Descriptive words a too-long name may lose (after abbreviation)."""


def _latin_letter(ch: str) -> bool:
    """A Latin letter: its Unicode name says so, or its compatibility form (``ª``,
    ``ﬁ``, a full-width letter) is Latin letters."""
    if "LATIN" in unicodedata.name(ch, ""):
        return True
    folded = [c for c in unicodedata.normalize("NFKC", ch) if c.isalpha()]
    return bool(folded) and all("LATIN" in unicodedata.name(c, "") for c in folded)


def mostly_latin(text: str) -> bool:
    """Whether the original text has letters and at least half of them are Latin letters
    (accents allowed). Only letters count: digits, spaces, punctuation and symbols such
    as ``№`` do not, so a text with no letters fails (it used to pass when a symbol
    folds into letters, ``№`` into "No"). A name mostly in another script is not usable
    as a Latin name: sanitizing it would leave only its few Latin letters and symbols,
    such as "No50" from "Школа №50" (docs/spikes/89)."""
    letters = [c for c in text if unicodedata.category(c).startswith("L")]
    return bool(letters) and 2 * sum(1 for c in letters if _latin_letter(c)) >= len(letters)


def sanitize_name(text: str | None) -> str | None:
    """Third-party text to characters the game's zone font is known to show, or None.

    None when the text's letters are mostly outside the Latin script (``mostly_latin``),
    so the caller falls back to the next name (``name:en`` and the like) or leaves the
    feature out. Otherwise accents are folded (NFKD), dashes and quotes made plain,
    ``&`` spelt out, every other character (including ``~``, which starts a game
    formatting code, ``#`` and control characters) dropped, and spaces collapsed."""
    if text is None or not mostly_latin(text):
        return None
    value = unicodedata.normalize("NFKC", text).translate(_DASHES).translate(_QUOTES)
    value = re.sub(r"~[^~\s]{0,3}~", " ", value)  # game formatting codes such as ~r~
    value = value.replace("&", " and ")
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = _ALLOWED.sub(" ", value)
    value = re.sub(r"\s*-\s*", "-", value)
    value = re.sub(r"\s+", " ", value).strip(" -.'")
    return value if any(ch.isalpha() for ch in value) else None


def fit_name(candidates: Sequence[str | None], limit: int = MAX_NAME_LEN) -> str | None:
    """The first candidate that fits once sanitised; else the first one shortened.

    Shortening, each step only while the name is still too long: initials dropped
    (``"William T. Piper"``); the abbreviations in ``ABBREVIATIONS`` one by one;
    descriptive words in ``DROPPABLE`` dropped from the right (``"St. Agnes Catholic
    Cemetery"`` gives ``"St. Agnes Cemetery"``); the longest part either side of a dash
    (``"Commonwealth University-Lock Haven"`` gives ``"Commonwealth University"``);
    words dropped from the end; finally a hard cut."""
    clean = [c for c in (sanitize_name(x) for x in candidates) if c]
    if not clean:
        return None
    for c in clean:
        if len(c) <= limit:
            return c
    name = clean[0]
    words = name.split(" ")
    if len(words) > 2:
        kept = [w for i, w in enumerate(words) if i == 0 or not _INITIAL.fullmatch(w)]
        name = " ".join(kept)
    for long, short in ABBREVIATIONS:
        if len(name) <= limit:
            return name
        name = re.sub(r"\b" + re.escape(long) + r"\b", short, name)
    words = name.split(" ")
    for i in range(len(words) - 2, 0, -1):
        if len(" ".join(words)) <= limit:
            break
        if words[i] in DROPPABLE:
            words.pop(i)
    name = " ".join(words)
    if len(name) <= limit:
        return name
    parts = [p.strip() for p in clean[0].split("-") if p.strip()]
    fitting = [p for p in parts if len(p) <= limit and any(ch.isalpha() for ch in p)]
    if len(parts) > 1 and fitting:
        return max(fitting, key=lambda p: (len(p), -parts.index(p)))
    words = name.split(" ")
    while len(" ".join(words)) > limit and len(words) > 1:
        words = words[:-1]
    out = " ".join(words)
    return out[:limit].rstrip(" -.'") if len(out) > limit else out


def _tag_names(tags: Mapping[str, str]) -> list[str | None]:
    alts = (tags.get("alt_name") or "").split(";")
    return [
        tags.get("name"),
        tags.get("name:en"),
        tags.get("short_name"),
        *[a.strip() for a in alts if a.strip()],
    ]


def _latin_fallbacks(tags: Mapping[str, str]) -> list[str | None]:
    """Names to try when none of ``_tag_names`` is in Latin letters: ``int_name``, a
    ``name:<lang>`` in Latin letters (a ``-Latn`` key first), then the name romanized
    where the script has a simple scheme (Greek in ELOT 743, as on Greek road signs;
    ``signtext.romanize``). The order of the sign rule (spike 40)."""
    from saearth.generate.signtext import romanize

    langs = sorted(k for k in tags if k.startswith("name:") and k != "name:en")
    name = tags.get("name")
    return [
        tags.get("int_name"),
        *[tags.get(k) for k in sorted(langs, key=lambda k: (not k.endswith("-Latn"), k))],
        romanize(name) if name else None,
    ]


def display_name(tags: Mapping[str, str]) -> str | None:
    """The name a zone shows for a feature with these tags (Latin letters only, the game's
    zone font), or None. A name in another script falls back to ``_latin_fallbacks`` only
    when no name of ``_tag_names`` fits, so a long Latin name is still shortened rather
    than swapped for another language's."""
    return fit_name(_tag_names(tags)) or fit_name(_latin_fallbacks(tags))


# --------------------------------------------------------------------------------------
# Geometry helpers (copied from generate._propfeatures so this stage does not depend on
# the props stage's private module)
# --------------------------------------------------------------------------------------


def join_rings(ways: Sequence[tuple[str, ...]]) -> list[tuple[str, ...]]:
    """Closed rings (as node-ref tuples, closing ref repeated) from way pieces joined
    end to end. Pieces that do not close are dropped. Deterministic for a given order."""
    rings: list[tuple[str, ...]] = []
    open_: list[list[str]] = []
    for way in ways:
        if len(way) < 2:
            continue
        if way[0] == way[-1]:
            if len(way) >= 4:
                rings.append(tuple(way))
            continue
        open_.append(list(way))
    while open_:
        current = open_.pop(0)
        grown = True
        while grown and current[0] != current[-1]:
            grown = False
            for i, other in enumerate(open_):
                if other[0] == current[-1]:
                    current += other[1:]
                elif other[-1] == current[-1]:
                    current += other[-2::-1]
                elif other[-1] == current[0]:
                    current = other[:-1] + current
                elif other[0] == current[0]:
                    current = other[:0:-1] + current
                else:
                    continue
                open_.pop(i)
                grown = True
                break
        if current[0] == current[-1] and len(current) >= 4:
            rings.append(tuple(current))
    return rings


def fill_even_odd(
    rings: Sequence[F64], x0: float, y0: float, step: float, shape: tuple[int, int]
) -> NDArray[np.bool_]:
    """Nodes (r, c) at (x0 + c * step, y0 + r * step) inside the rings (even-odd), by
    scanline: for every row, the crossings of all ring edges toggle the parity."""
    rows, cols = shape
    out = np.zeros(shape, dtype=bool)
    for ring in rings:
        if len(ring) < 3:
            continue
        ax, ay = ring[:, 0], ring[:, 1]
        bx, by = np.roll(ax, -1), np.roll(ay, -1)
        for i in range(len(ax)):
            ya, yb = ay[i], by[i]
            if ya == yb:
                continue
            ylo, yhi = (ya, yb) if ya < yb else (yb, ya)
            r0 = max(int(np.ceil((ylo - y0) / step)), 0)
            r1 = min(int(np.ceil((yhi - y0) / step)) - 1, rows - 1)
            if r1 < r0:
                continue
            ys = y0 + np.arange(r0, r1 + 1) * step
            xc = ax[i] + (ys - ya) * (bx[i] - ax[i]) / (yb - ya)
            # Toggle every node left of the crossing: nodes with x < xc.
            cut = np.clip(np.ceil((xc - x0) / step).astype(np.int64), 0, cols)
            for k, r in enumerate(range(r0, r1 + 1)):
                if cut[k] > 0:
                    out[r, : cut[k]] ^= True
    return out


# --------------------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class PlaceArea:
    """A named polygon from the place data, in local metres."""

    id: str
    layer: str
    """``township``, ``protected``, ``island``, ``incorporated`` or ``named``."""
    category: str
    """What it is: ``city``, ``township``, ``park``, ``university``, ``cemetery``..."""
    kind: str | None
    """The zone kind it gives (named areas only)."""
    name: str
    """Original name, as mapped."""
    display: str
    rings: tuple[F64, ...]

    @property
    def area_m2(self) -> float:
        total = 0.0
        for ring in self.rings:
            x, y = ring[:, 0], ring[:, 1]
            total += 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))
        return abs(total)


@dataclass(frozen=True)
class PlacePoint:
    id: str
    category: str
    name: str
    display: str
    x: float
    y: float


@dataclass(frozen=True, eq=False)
class WaterName:
    """A named river or lake (line or ring points), used to name water cells."""

    id: str
    name: str
    display: str
    points: F64


@dataclass(frozen=True, eq=False)
class PlaceFeatures:
    points: tuple[PlacePoint, ...]
    areas: tuple[PlaceArea, ...]
    waters: tuple[WaterName, ...]
    dropped: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, eq=False)
class LandArea:
    """Land use, in local metres. ``kind`` uses the props stage's area kinds
    (``residential``, ``commercial``, ``industrial``, ``park``, ``cemetery``, ``sport``,
    ``wood``, ``scrub``, ``grass``, ``farmland``, ``reserve``, ``parking``)."""

    id: str
    kind: str
    rings: tuple[F64, ...]


@dataclass(frozen=True, eq=False)
class WaterArea:
    """Water as a mask on a square lattice: cell (r, c) spans ``lo + c*m`` in x and
    ``lo + r*m`` in y, the mask is stored from row ``r0`` and column ``c0``."""

    id: str
    name: str | None
    lo: float
    m: float
    r0: int
    c0: int
    mask: B


LAND_KIND_TO_ZONE: Mapping[str, str] = {
    "residential": "residential",
    "commercial": "downtown",
    "industrial": "industrial",
    "park": "park",
    "cemetery": "park",
    "sport": "park",
    "wood": "countryside",
    "scrub": "countryside",
    "grass": "countryside",
    "farmland": "countryside",
    "reserve": "countryside",
}
"""Land-use kind to zone kind. Commercial land is ``downtown`` (shopping crowd) even
outside the town centre; only the town centre gets the Downtown name."""


class _PropAreaLike(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def kind(self) -> str: ...
    @property
    def rings(self) -> tuple[F64, ...]: ...


class _PropFeaturesLike(Protocol):
    @property
    def areas(self) -> tuple[_PropAreaLike, ...]: ...


class _PatchLike(Protocol):
    @property
    def r0(self) -> int: ...
    @property
    def c0(self) -> int: ...
    @property
    def mask(self) -> B: ...


class _WaterBodyLike(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def name(self) -> str | None: ...
    @property
    def patch(self) -> _PatchLike: ...


class _LatticeLike(Protocol):
    @property
    def lo(self) -> float: ...
    @property
    def m(self) -> float: ...


class _WaterBuildLike(Protocol):
    @property
    def lattice(self) -> _LatticeLike: ...
    @property
    def bodies(self) -> tuple[_WaterBodyLike, ...]: ...


def land_areas_from_props(features: _PropFeaturesLike) -> tuple[LandArea, ...]:
    """Land use from the props stage's features (``generate.props.build_prop_features``),
    without importing that stage."""
    return tuple(
        LandArea(a.id, a.kind, tuple(a.rings))
        for a in sorted(features.areas, key=lambda a: a.id)
        if a.kind in LAND_KIND_TO_ZONE
    )


def water_areas_from_build(build: _WaterBuildLike) -> tuple[WaterArea, ...]:
    """Water from the water stage's bodies (``generate.water.build_water_bodies``)."""
    lat = build.lattice
    return tuple(
        WaterArea(b.id, b.name, float(lat.lo), float(lat.m), b.patch.r0, b.patch.c0, b.patch.mask)
        for b in sorted(build.bodies, key=lambda b: b.id)
    )


def _area_category(tags: Mapping[str, str]) -> tuple[str, str, str | None] | None:
    """(layer, category, kind) of a polygon from the place data, or None."""
    if tags.get("boundary") == "administrative":
        border = tags.get("border_type", "")
        if border in INCORPORATED_BORDERS:
            return ("incorporated", border, None)
        return ("township", border or "municipality", None)
    if tags.get("boundary") == "protected_area" or tags.get("leisure") == "nature_reserve":
        return ("protected", "protected_area", None)
    place = tags.get("place")
    if place in ("island", "islet"):
        return ("island", place, None)
    if place in INCORPORATED_PLACES or place in ("locality", "isolated_dwelling"):
        return ("incorporated", place, None)
    if tags.get("aeroway") == "aerodrome":
        return ("named", "aerodrome", "countryside")
    amenity = tags.get("amenity")
    if amenity in ("university", "college", "school", "hospital", "prison"):
        return ("named", amenity, "campus")
    if amenity == "grave_yard" or tags.get("landuse") == "cemetery":
        return ("named", "cemetery", "park")
    leisure = tags.get("leisure")
    if leisure in ("park", "common", "recreation_ground", "stadium", "sports_centre"):
        return ("named", leisure, "park")
    if leisure in ("golf_course", "marina"):
        return ("named", leisure, "park")
    landuse = tags.get("landuse")
    if landuse in ("industrial", "railway", "quarry"):
        return ("named", landuse, "industrial")
    if landuse in ("residential",):
        return ("named", landuse, "residential")
    if landuse in ("commercial", "retail"):
        return ("named", landuse, "downtown")
    if landuse == "recreation_ground":
        return ("named", landuse, "park")
    return None


def build_place_features(
    raw: RawPlaces,
    frame: LocalFrame,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
) -> PlaceFeatures:
    """Named points, named polygons and named waters touching the extent, in local
    metres. Features with no usable name (after ``fit_name``) are dropped and listed."""
    lo, hi = extent
    projected: dict[str, tuple[float, float]] = {}
    dropped: list[tuple[str, str]] = []

    def xy(ref: str) -> tuple[float, float] | None:
        if ref not in projected:
            if ref not in raw.nodes:
                return None
            projected[ref] = frame.to_local(*raw.nodes[ref])
        return projected[ref]

    def line(refs: Sequence[str]) -> F64 | None:
        pts = [xy(r) for r in refs]
        if any(p is None for p in pts):
            return None
        return np.array(pts, dtype=np.float64)

    def touches(pts: F64, pad: float = 0.0) -> bool:
        return bool(
            pts[:, 0].max() >= lo - pad
            and pts[:, 0].min() <= hi + pad
            and pts[:, 1].max() >= lo - pad
            and pts[:, 1].min() <= hi + pad
        )

    points: list[PlacePoint] = []
    for node in raw.points:
        tags = node.tag_map()
        category = tags.get("place") or ("aerodrome" if tags.get("aeroway") else None)
        if category is None:
            continue
        name = tags.get("name")
        display = display_name(tags)
        if not name or not display:
            dropped.append((node.feature_id, "no usable name"))
            continue
        x, y = frame.to_local(node.lat, node.lon)
        half = PLACE_NODE_HALF_M.get(category, 300.0)
        if not (lo - half <= x <= hi + half and lo - half <= y <= hi + half):
            continue
        points.append(PlacePoint(node.feature_id, category, name, display, x, y))

    areas: list[PlaceArea] = []
    waters: list[WaterName] = []
    ways = {w.feature_id: w for w in raw.ways}

    def add_area(fid: str, tags: Mapping[str, str], rings: list[F64]) -> None:
        found = _area_category(tags)
        if found is None:
            return
        name = tags.get("name")
        display = display_name(tags)
        if not name or not display:
            if tags.get("name") is not None or found[0] != "island":
                dropped.append((fid, "no usable name"))
            return
        if not any(touches(r) for r in rings):
            return
        areas.append(PlaceArea(fid, found[0], found[1], found[2], name, display, tuple(rings)))

    for way in raw.ways:
        tags = way.tag_map()
        if not tags:
            continue
        if tags.get("waterway") in ("river", "canal") or tags.get("natural") == "water":
            name = tags.get("name")
            display = display_name(tags)
            pts = line(way.node_refs)
            if name and display and pts is not None and len(pts) >= 2 and touches(pts, 200.0):
                waters.append(WaterName(way.feature_id, name, display, pts))
            continue
        if len(way.node_refs) < 4 or way.node_refs[0] != way.node_refs[-1]:
            continue
        pts = line(way.node_refs[:-1])
        if pts is None:
            dropped.append((way.feature_id, "area way with missing nodes"))
            continue
        add_area(way.feature_id, tags, [pts])
    for rel in raw.relations:
        tags = rel.tag_map()
        if tags.get("type") not in ("multipolygon", "boundary"):
            continue
        pieces = [
            ways[m.ref].node_refs
            for m in rel.members
            if m.kind == "way" and m.ref in ways and m.role in ("outer", "inner", "")
        ]
        rings = []
        for ring in join_rings(pieces):
            pts = line(ring[:-1])
            if pts is not None and len(pts) >= 3:
                rings.append(pts)
        if not rings:
            if _area_category(tags) is not None:
                dropped.append((rel.feature_id, "relation with no closed ring"))
            continue
        if tags.get("natural") == "water":
            display = display_name(tags)
            name = tags.get("name")
            if name and display:
                waters.append(WaterName(rel.feature_id, name, display, np.concatenate(rings)))
            continue
        add_area(rel.feature_id, tags, rings)

    points.sort(key=lambda p: p.id)
    areas.sort(key=lambda a: a.id)
    waters.sort(key=lambda w: w.id)
    return PlaceFeatures(tuple(points), tuple(areas), tuple(waters), tuple(sorted(dropped)))


# --------------------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class District:
    """One display name: every box with this name shares its text key."""

    id: str
    """Stable: ``zone:`` plus the source feature ID, or ``zone:invented:...``."""
    name: str
    """Shown in game (sanitised, fitted)."""
    original: str | None
    """The name as mapped (None for invented names)."""
    source: str
    """``mapped`` or ``invented``."""
    category: str
    feature_ids: tuple[str, ...]
    text_key: str = ""


@dataclass(frozen=True)
class Zone:
    """One box. Coordinates are whole metres; the box spans ``x1..x2``, ``y1..y2``."""

    id: str
    """The district ID, the kind and the south-west corner: stable while the box is.
    Hand edits should key on the district ID; labels (``SZ...``) and text keys
    (``SN...``) belong to one build and are renumbered when the data changes."""
    label: str
    """Zone label in info.zon (unique per box); scripts address the box by it."""
    district: str
    text_key: str
    name: str
    kind: str
    pop_type: int
    x1: int
    y1: int
    x2: int
    y2: int
    z1: int = Z_MIN
    z2: int = Z_MAX


@dataclass(frozen=True)
class ZonePlan:
    map_name: str
    """The name of the whole area (the town), for the whole-map ``SAN_AND`` text."""
    zones: tuple[Zone, ...]
    districts: tuple[District, ...]
    cell_m: float
    dropped: tuple[tuple[str, str], ...] = ()
    notes: tuple[str, ...] = ()
    stats: Mapping[str, int] = field(default_factory=dict)

    def text_entries(self, *, whole_map_key: str | None = "SAN_AND") -> dict[str, str]:
        """Text key to display name, for an FXT or a merged GXT. With
        ``whole_map_key`` the stock whole-map name is replaced by ``map_name``."""
        out = {d.text_key: d.name for d in self.districts}
        if whole_map_key:
            out[whole_map_key] = self.map_name
        return out

    def population(self) -> list[tuple[str, int]]:
        """(zone label, population type) for every box, in file order."""
        return [(z.label, z.pop_type) for z in self.zones]


# --------------------------------------------------------------------------------------
# The stage
# --------------------------------------------------------------------------------------


@dataclass
class _Grid:
    lo: float
    step: float
    n: int

    def centres(self) -> F64:
        return np.asarray(self.lo + (np.arange(self.n) + 0.5) * self.step, dtype=np.float64)

    def fill(self, rings: Sequence[F64]) -> B:
        x0 = self.lo + 0.5 * self.step
        return fill_even_odd(rings, x0, x0, self.step, (self.n, self.n))


def _compass(row: int, col: int) -> str:
    ns = ("South", "", "North")[row]
    ew = ("West", "", "East")[col]
    return (ns + ew.lower()) if ns and ew else (ns or ew)


def _pick_town(features: PlaceFeatures) -> PlacePoint | None:
    for category in TOWN_PLACES:
        found = [p for p in features.points if p.category == category]
        if found:
            return min(found, key=lambda p: (math.hypot(p.x, p.y), p.id))
    return None


def _water_cover(water: Sequence[WaterArea], grid: _Grid) -> tuple[F64, I32]:
    """Share of each cell that is water, and the index of the water area covering most
    of it (-1 for none)."""
    sub = 5
    offs = (np.arange(sub) + 0.5) / sub * grid.step
    share = np.zeros((grid.n, grid.n))
    best = np.full((grid.n, grid.n), -1, dtype=np.int32)
    best_share = np.zeros((grid.n, grid.n))
    xs = (grid.lo + np.arange(grid.n)[:, None] * grid.step + offs[None, :]).ravel()
    for i, area in enumerate(water):
        h, w = area.mask.shape
        lattice = np.floor((xs - area.lo) / area.m).astype(np.int64)
        cols = lattice - area.c0  # sample x positions, as mask columns
        rows = lattice - area.r0  # the same positions along y, as mask rows
        cin = (cols >= 0) & (cols < w)
        rin = (rows >= 0) & (rows < h)
        if not cin.any() or not rin.any():
            continue
        sel = area.mask[np.ix_(np.where(rin, rows, 0), np.where(cin, cols, 0))]
        sel &= rin[:, None] & cin[None, :]
        counts = sel.reshape(grid.n, sub, grid.n, sub).sum(axis=(1, 3)) / (sub * sub)
        share += counts
        better = counts > best_share
        best[better] = i
        best_share[better] = counts[better]
    return np.minimum(share, 1.0), best


def _components(labels: I32, connect8: bool = False) -> tuple[I32, int]:
    n_rows, n_cols = labels.shape
    comp = np.full(labels.shape, -1, dtype=np.int32)
    count = 0
    steps = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    if connect8:
        steps += [(1, 1), (1, -1), (-1, 1), (-1, -1)]
    for r in range(n_rows):
        for c in range(n_cols):
            if comp[r, c] >= 0:
                continue
            lab = labels[r, c]
            stack = [(r, c)]
            comp[r, c] = count
            while stack:
                y, x = stack.pop()
                for dy, dx in steps:
                    yy, xx = y + dy, x + dx
                    if (
                        0 <= yy < n_rows
                        and 0 <= xx < n_cols
                        and comp[yy, xx] < 0
                        and labels[yy, xx] == lab
                    ):
                        comp[yy, xx] = count
                        stack.append((yy, xx))
            count += 1
    return comp, count


def _fold_small(
    labels: I32, min_cells: int, keep: frozenset[int] = frozenset(), keep_cells: int = 1
) -> I32:
    """Fold patches under ``min_cells`` into the neighbouring label they share most
    border with (ties: the lower label). Repeats until no small patch is left. Patches
    of a label in ``keep`` are folded only when under ``keep_cells``."""
    out = labels.copy()
    for _ in range(50):
        comp, count = _components(out)
        sizes = np.bincount(comp.ravel(), minlength=count)
        first = np.zeros(count, dtype=np.int64)
        flat = comp.ravel()
        first[flat[::-1]] = np.arange(flat.size)[::-1]
        lab_of = out.ravel()[first]
        small = [
            k
            for k in range(count)
            if sizes[k] < (keep_cells if int(lab_of[k]) in keep else min_cells)
        ]
        if not small:
            break
        changed = False
        for k in sorted(small, key=lambda k: (int(sizes[k]), k)):
            cells = comp == k
            if not cells.any():
                continue
            border: dict[int, int] = {}
            ys, xs = np.nonzero(cells)
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                yy, xx = ys + dy, xs + dx
                ok = (yy >= 0) & (yy < out.shape[0]) & (xx >= 0) & (xx < out.shape[1])
                for lab in out[yy[ok], xx[ok]]:
                    if lab != out[ys[0], xs[0]]:
                        border[int(lab)] = border.get(int(lab), 0) + 1
            if not border:
                continue
            target = min(border, key=lambda lab: (-border[lab], lab))
            out[cells] = target
            comp[cells] = -2
            changed = True
        if not changed:
            break
    return out


def _rectangles(labels: I32) -> list[tuple[int, int, int, int, int]]:
    """(label, row0, col0, row1, col1) inclusive, covering every cell once: the first
    uncovered cell in row-major order grows right while the label holds, then down
    while the whole row segment holds. (On Python lists: the same comparisons as on
    the array, without numpy's cost per cell.)"""
    n_rows, n_cols = labels.shape
    grid: list[list[int]] = labels.tolist()
    done = [[False] * n_cols for _ in range(n_rows)]
    out: list[tuple[int, int, int, int, int]] = []
    for r in range(n_rows):
        row, row_done = grid[r], done[r]
        for c in range(n_cols):
            if row_done[c]:
                continue
            lab = row[c]
            c1 = c
            while c1 + 1 < n_cols and not row_done[c1 + 1] and row[c1 + 1] == lab:
                c1 += 1
            width = c1 - c + 1
            r1 = r
            while r1 + 1 < n_rows:
                below = grid[r1 + 1]
                if below[c : c1 + 1] == [lab] * width and not any(done[r1 + 1][c : c1 + 1]):
                    r1 += 1
                else:
                    break
            for rr in range(r, r1 + 1):
                done[rr][c : c1 + 1] = [True] * width
            out.append((int(lab), r, c, r1, c1))
    return out


def _box_size(box: tuple[int, int, int, int, int]) -> int:
    _, r0, c0, r1, c1 = box
    return (r1 - r0 + 1) + (c1 - c0 + 1)


def _winners(boxes: Sequence[tuple[int, int, int, int, int]], shape: tuple[int, int]) -> I32:
    """The label the game shows in each cell: of the boxes holding the cell centre, the
    one with the smallest width plus height, the earlier of two the same size
    (``CTheZones::FindSmallestZoneForPosition``). -1 where no box holds the cell."""
    out = np.full(shape, -1, dtype=np.int32)
    best = np.full(shape, np.iinfo(np.int32).max, dtype=np.int64)
    for box in boxes:
        lab, r0, c0, r1, c1 = box
        size = _box_size(box)
        view = best[r0 : r1 + 1, c0 : c1 + 1]
        better = size < view
        view[better] = size
        out[r0 : r1 + 1, c0 : c1 + 1][better] = lab
    return out


def _cut(mask: B) -> list[tuple[int, int, int, int]]:
    """Rectangles (row0, col0, row1, col1) tiling ``mask``: the row-wise or the
    column-wise greedy cut of ``_rectangles``, whichever needs fewer."""
    lab = np.where(mask, 1, 0).astype(np.int32)
    rows = [(r0, c0, r1, c1) for v, r0, c0, r1, c1 in _rectangles(lab) if v == 1]
    cols = [(r0, c0, r1, c1) for v, c0, r0, c1, r1 in _rectangles(lab.T) if v == 1]
    return cols if len(cols) < len(rows) else rows


def _nested_cover(labels: I32) -> list[tuple[int, int, int, int, int]]:
    """Boxes (label, row0, col0, row1, col1) that give ``labels`` under the game's
    smallest-box rule, using nesting: a patch is cut with its holes filled (the boxes
    lie under the smaller boxes of what it encloses), which needs far fewer boxes than
    cutting round every enclosed patch. The result is checked cell by cell; a patch
    whose filled boxes would win over something it encloses is cut exactly instead,
    until every cell shows its own label. Boxes are listed smallest first."""
    comp, count = _components(labels)
    exact: set[int] = set()
    filled: dict[int, B] = {}
    for k in range(count):
        cells = comp == k
        ys, xs = np.nonzero(cells)
        r0, r1, c0, c1 = ys.min(), ys.max(), xs.min(), xs.max()
        sub = cells[r0 : r1 + 1, c0 : c1 + 1]
        # Holes: cells of the bounding box not reachable from outside it.
        pad = np.pad(~sub, 1, constant_values=True)
        seen = np.zeros(pad.shape, dtype=bool)
        stack = [(0, 0)]
        seen[0, 0] = True
        while stack:
            y, x = stack.pop()
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                yy, xx = y + dy, x + dx
                if (
                    0 <= yy < pad.shape[0]
                    and 0 <= xx < pad.shape[1]
                    and pad[yy, xx]
                    and not seen[yy, xx]
                ):
                    seen[yy, xx] = True
                    stack.append((yy, xx))
        full = np.zeros(labels.shape, dtype=bool)
        full[r0 : r1 + 1, c0 : c1 + 1] = sub | ~seen[1:-1, 1:-1]
        filled[k] = full
    lab_of = {k: int(labels[comp == k].flat[0]) for k in range(count)}
    # A patch's cut depends only on its mask (filled, or exact once listed), so each is
    # made once and kept for the later rounds.
    cuts: dict[tuple[int, bool], list[tuple[int, int, int, int]]] = {}
    for _ in range(count + 1):
        boxes: list[tuple[int, int, int, int, int, int]] = []  # + owning component
        for k in range(count):
            key = (k, k in exact)
            if key not in cuts:
                cuts[key] = _cut((comp == k) if k in exact else filled[k])
            for r0, c0, r1, c1 in cuts[key]:
                boxes.append((lab_of[k], r0, c0, r1, c1, k))
        boxes.sort(key=lambda b: (_box_size(b[:5]), b[1], b[2], b[5]))
        win = np.full(labels.shape, -1, dtype=np.int32)
        best = np.full(labels.shape, np.iinfo(np.int32).max, dtype=np.int64)
        for b in boxes:
            _, r0, c0, r1, c1, k = b
            size = _box_size(b[:5])
            view = best[r0 : r1 + 1, c0 : c1 + 1]
            better = size < view
            view[better] = size
            win[r0 : r1 + 1, c0 : c1 + 1][better] = k
        wrong = win != comp
        if not wrong.any():
            return [b[:5] for b in boxes]
        exact |= {int(k) for k in np.unique(win[wrong])}
    raise AssertionError("nested cover did not converge")  # pragma: no cover


NAMED_BLOCK_SHARE = 0.5
"""When the grid is coarsened, a kept (named) label takes a block it covers at least
this share of, so a small park is not outvoted by the streets round it. (Lock Haven,
100 m grid: 0.5 kept one more name than 0.25 with fewer boxes; 0.25 let parks eat
into a narrow creek.)"""


def _coarsen(labels: I32, k: int, keep: frozenset[int] = frozenset()) -> I32:
    """Majority label of each k x k block (ties: the lower label). A label in ``keep``
    covering at least ``NAMED_BLOCK_SHARE`` of a block takes it (the largest such,
    ties: the lower label)."""
    if k == 1:
        return labels
    n = labels.shape[0] // k
    blocks = labels[: n * k, : n * k].reshape(n, k, n, k).transpose(0, 2, 1, 3).reshape(n, n, -1)
    out = np.empty((n, n), dtype=np.int32)
    need = NAMED_BLOCK_SHARE * k * k
    for r in range(n):
        for c in range(n):
            vals, counts = np.unique(blocks[r, c], return_counts=True)
            pick = int(vals[np.argmax(counts)])
            if keep:
                best = -1
                for v, cnt in zip(vals.tolist(), counts.tolist(), strict=True):
                    if v in keep and cnt >= need and (best < 0 or cnt > best):
                        best, pick = cnt, v
            out[r, c] = pick
    return out


def build_zones(
    places: PlaceFeatures,
    land: Sequence[LandArea] = (),
    water: Sequence[WaterArea] = (),
    *,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    town_name: str | None = None,
    budget: int = DEFAULT_BUDGET,
    label_prefix: str = "SZ",
    key_prefix: str = "SN",
    protected_names: bool = False,
    min_named_cells: int = MIN_NAMED_CELLS,
    nested: bool = True,
) -> ZonePlan:
    """Divide the extent into named, typed boxes (see the module docstring).

    ``town_name`` overrides the name of the area (else the city, town or village node
    nearest the centre). ``budget`` caps the box count (at most ``MAX_ZONES``). Zone
    labels are ``label_prefix`` plus a number, text keys ``key_prefix`` plus a number,
    both at most 7 characters. With ``protected_names`` protected areas (state forests,
    nature reserves) name the land they cover over townships; off by default because
    their ragged outlines cost many boxes (Lock Haven: the grid falls from 100 m to
    150 m to fit). ``min_named_cells`` is the smallest named area (in 50 m cells, so 4
    is one hectare) that gets a zone; one that does is kept through folding and
    coarsening. With ``nested`` (the default) boxes may lie inside larger ones and the
    game's smallest-box rule decides (``_nested_cover``); without it they tile the core
    with no overlap."""
    if min_named_cells < 1:
        raise ValueError(f"min_named_cells must be at least 1, got {min_named_cells}")
    if not 1 <= budget <= MAX_ZONES:
        raise ValueError(f"budget must be 1..{MAX_ZONES}, got {budget}")
    for prefix in (label_prefix, key_prefix):
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,3}", prefix):
            raise ValueError(f"prefix {prefix!r} must be 1..4 of A-Z, 0-9 and '_'")
    lo, hi = extent
    n = round((hi - lo) / CELL_M)
    if n * CELL_M != hi - lo or n % 12:
        raise ValueError(f"extent {extent} must be a multiple of {12 * CELL_M:g} m")
    grid = _Grid(lo, CELL_M, n)
    xs = grid.centres()
    gx, gy = np.meshgrid(xs, xs)  # [row = y, col = x]
    notes: list[str] = []
    dropped: list[tuple[str, str]] = list(places.dropped)

    town = _pick_town(places)
    map_name = fit_name([town_name]) if town_name else None
    if map_name is None and town is not None:
        map_name = town.display
    if map_name is None:
        incorporated = [a for a in places.areas if a.layer == "incorporated"]
        if incorporated:
            map_name = max(incorporated, key=lambda a: (a.area_m2, a.id)).display
    if map_name is None:
        map_name = "Unnamed"
        notes.append("no town name in the data; the area is called 'Unnamed'")

    districts: list[District] = []
    index: dict[str, int] = {}

    def district(
        did: str, name: str, original: str | None, category: str, fids: tuple[str, ...]
    ) -> int:
        if did not in index:
            source = "mapped" if original is not None else "invented"
            index[did] = len(districts)
            districts.append(District(did, name, original, source, category, fids))
        return index[did]

    name_of = np.full((n, n), -1, dtype=np.int32)
    rank = np.zeros((n, n), dtype=np.int32)  # 0 fallback, 1 township, 2 island, 3 incorp.

    # 1. Fallback blocks.
    per = round((hi - lo) / BLOCK_M)
    for br in range(per):
        for bc in range(per):
            label = _compass(min(br * 3 // per, 2), min(bc * 3 // per, 2))
            name = fit_name([f"{map_name} {label}".strip()]) or map_name
            d = district(f"zone:invented:block-{br}-{bc}", name, None, "fallback", ())
            sel = (gy >= lo + br * BLOCK_M) & (gy < lo + (br + 1) * BLOCK_M)
            sel &= (gx >= lo + bc * BLOCK_M) & (gx < lo + (bc + 1) * BLOCK_M)
            name_of[sel] = d

    masks: dict[str, B] = {}

    def mask_of(area: PlaceArea) -> B:
        if area.id not in masks:
            masks[area.id] = grid.fill(area.rings)
        return masks[area.id]

    layer_rank = {"township": 1, "protected": 1, "island": 2, "incorporated": 3}
    incorporated_ids: set[int] = set()
    layers = ("township", "protected", "island", "incorporated")
    for layer in layers if protected_names else tuple(x for x in layers if x != "protected"):
        group = [a for a in places.areas if a.layer == layer]
        for area in sorted(group, key=lambda a: (-a.area_m2, a.id)):
            m = mask_of(area)
            if not m.any():
                continue
            d = district(f"zone:{area.id}", area.display, area.name, area.category, (area.id,))
            if layer == "incorporated":
                incorporated_ids.add(d)
            name_of[m] = d
            rank[m] = layer_rank[layer]

    # Place nodes without a polygon of the same name: squares, nearest node wins.
    polygon_names = {a.display.lower() for a in places.areas if a.layer != "named"}
    best = np.full((n, n), np.inf)
    for p in sorted(places.points, key=lambda p: p.id):
        if p.category not in PLACE_NODE_HALF_M or p.display.lower() in polygon_names:
            continue
        half = PLACE_NODE_HALF_M[p.category]
        dist = np.maximum(np.abs(gx - p.x), np.abs(gy - p.y))
        sel = (dist <= half) & (dist < best) & (rank < 3)
        if not sel.any():
            continue
        d = district(f"zone:{p.id}", p.display, p.name, p.category, (p.id,))
        if p.category in BUILT_UP_NODES:
            incorporated_ids.add(d)
        name_of[sel] = d
        best[sel] = dist[sel]

    # 2. Kinds.
    kind = np.zeros((n, n), dtype=np.int32)  # countryside
    kcode = {k: i for i, k in enumerate(KINDS)}
    in_town = np.isin(name_of, np.array(sorted(incorporated_ids), dtype=np.int32))
    kind[in_town] = kcode["residential"]
    commercial = np.zeros((n, n), dtype=bool)
    for la in sorted(land, key=lambda a: (-_ring_area(a.rings), a.id)):
        zk = LAND_KIND_TO_ZONE.get(la.kind)
        if zk is None:
            continue
        m = grid.fill(la.rings)
        if zk == "countryside":
            # Woods and fields inside a town stay as they are (parks, yards).
            m &= ~in_town
        kind[m] = kcode[zk]
        if la.kind == "commercial":
            commercial |= m

    # Downtown.
    if town is not None:
        town_d = name_of[_cell(grid, town.x, town.y)] if _inside(grid, town.x, town.y) else -1
        box = _downtown_box(grid, gx, gy, commercial, town, name_of == town_d)
        x0, y0, x1, y1 = box
        sel = (gx >= x0) & (gx < x1) & (gy >= y0) & (gy < y1) & in_town
        if sel.any():
            name = fit_name([f"Downtown {map_name}", "Downtown"]) or "Downtown"
            d = district("zone:invented:downtown", name, None, "downtown", (town.id,))
            name_of[sel] = d
            kind[sel] = kcode["downtown"]
    else:
        notes.append("no town node: no Downtown")

    # Named areas.
    named = [a for a in places.areas if a.layer == "named"]
    pop_override: dict[int, str] = {}
    named_ids: set[int] = set()
    for area in sorted(named, key=lambda a: (-a.area_m2, a.id)):
        m = mask_of(area)
        if int(m.sum()) < min_named_cells:
            dropped.append((area.id, f"named area under {min_named_cells} cells"))
            continue
        d = district(f"zone:{area.id}", area.display, area.name, area.category, (area.id,))
        named_ids.add(d)
        name_of[m] = d
        if area.kind is not None:
            kind[m] = kcode[area.kind]
        if area.category in CATEGORY_POP:
            pop_override[d] = CATEGORY_POP[area.category]
    for p in places.points:
        if p.category == "aerodrome" and _inside(grid, p.x, p.y):
            dist = np.maximum(np.abs(gx - p.x), np.abs(gy - p.y))
            sel = (dist <= 300.0) & (kind == kcode["countryside"])
            if int(sel.sum()) >= min_named_cells:
                d = district(f"zone:{p.id}", p.display, p.name, p.category, (p.id,))
                name_of[sel] = d

    # Water, named after the river or lake where one is mapped.
    if water:
        share, which = _water_cover(water, grid)
        wet = share >= WATER_COVER
        kind[wet] = kcode["water"]
        for i, warea in enumerate(water):
            shown = _water_display(warea, places.waters)
            sel = wet & (which == i)
            if shown is None or not sel.any():
                continue
            wname, wid = shown
            d = district(f"zone:{wid}", wname, _original(places.waters, wid), "water", (wid,))
            name_of[sel] = d

    # 3. Labels, small patches, rectangles.
    combo = name_of.astype(np.int64) * len(KINDS) + kind
    uniq, inverse = np.unique(combo, return_inverse=True)
    labels = inverse.reshape(n, n).astype(np.int32)
    # Labels of named areas: folded only below the named minimum, never outvoted when
    # the grid is coarsened while they still cover a fair share of a block.
    keep = frozenset(i for i, v in enumerate(uniq.tolist()) if v // len(KINDS) in named_ids)
    keep_cells = min(min_named_cells, MIN_PATCH_CELLS)
    labels = _fold_small(labels, MIN_PATCH_CELLS, keep, keep_cells)
    chosen: list[tuple[int, int, int, int, int]] = []
    factor = 1
    for factor in COARSER:
        if n % factor:
            continue
        grid_labels = (
            labels if factor == 1 else _fold_small(_coarsen(labels, factor, keep), 2, keep, 1)
        )
        if nested:
            chosen = _nested_cover(grid_labels)
        else:
            by_rows = _rectangles(grid_labels)
            by_cols = [(lab, r0, c0, r1, c1) for lab, c0, r0, c1, r1 in _rectangles(grid_labels.T)]
            chosen = by_cols if len(by_cols) < len(by_rows) else by_rows
        if len(chosen) <= budget:
            break
    else:
        raise ValueError(f"could not fit the zones into {budget} boxes")
    step = CELL_M * factor
    if factor > 1:
        notes.append(f"grid coarsened to {step:g} m to fit {budget} boxes")

    # Exact tiling: boxes sorted by district, kind and position for a stable file.
    # Nested: smallest first, in the order the cover was checked in, since of two boxes
    # the same size holding a point the game takes the earlier.
    if nested and (_winners(chosen, grid_labels.shape) != grid_labels).any():
        raise AssertionError("nested zone boxes do not reproduce the labels")
    boxes = []
    order: dict[tuple[int, str, int, int, int, int], int] = {}
    for j, (lab, r0, c0, r1, c1) in enumerate(chosen):
        value = int(uniq[lab])
        d, kind_index = divmod(value, len(KINDS))
        x1 = round(lo + c0 * step)
        x2 = round(lo + (c1 + 1) * step)
        y1 = round(lo + r0 * step)
        y2 = round(lo + (r1 + 1) * step)
        if x1 <= lo and x2 >= hi and y1 <= lo and y2 >= hi:
            x2 -= 1  # must be smaller than the game's whole-map zone to win
        boxes.append((d, KINDS[kind_index], x1, y1, x2, y2))
        order[boxes[-1]] = j
    used = sorted({b[0] for b in boxes}, key=lambda d: districts[d].id)
    # One text key per display name: boxes of two districts with the same name (two
    # pieces of one river) then read as one place and the name is not shown again.
    names = sorted({districts[d].name for d in used})
    if len(names) > 10 ** (7 - len(key_prefix)) - 1:
        raise ValueError("too many names for the text key scheme")
    width_key = max(3, 7 - len(key_prefix))
    key_of = {name: f"{key_prefix}{j:0{width_key}d}" for j, name in enumerate(names, start=1)}
    keyed: dict[int, District] = {}
    for d in used:
        keyed[d] = replace(districts[d], text_key=key_of[districts[d].name])
    if nested:
        boxes.sort(key=lambda b: ((b[4] - b[2]) + (b[5] - b[3]), order[b]))
    else:
        boxes.sort(key=lambda b: (districts[b[0]].id, b[1], b[3], b[2]))
    zones: list[Zone] = []
    width = max(3, 7 - len(label_prefix))
    for i, (d, box_kind, x1, y1, x2, y2) in enumerate(boxes, start=1):
        dist_ = keyed[d]
        pop = POP_TYPES[pop_override.get(d, KIND_POP[box_kind])]
        zone_label = f"{label_prefix}{i:0{width}d}"
        if len(zone_label) > 7:
            raise ValueError(f"zone label {zone_label} is longer than 7 characters")
        zones.append(
            Zone(
                id=f"{dist_.id}/{box_kind}/{x1}_{y1}",
                label=zone_label,
                district=dist_.id,
                text_key=dist_.text_key,
                name=dist_.name,
                kind=box_kind,
                pop_type=pop,
                x1=x1,
                y1=y1,
                x2=x2,
                y2=y2,
            )
        )
    out_districts = tuple(keyed[d] for d in used)
    stats = {
        "boxes": len(zones),
        "districts": len(out_districts),
        "mapped": sum(1 for d in out_districts if d.source == "mapped"),
        "invented": sum(1 for d in out_districts if d.source == "invented"),
        "cell_m": int(step),
    }
    return ZonePlan(
        map_name=map_name,
        zones=tuple(zones),
        districts=out_districts,
        cell_m=step,
        dropped=tuple(sorted(set(dropped))),
        notes=tuple(notes),
        stats=stats,
    )


MIN_NAMED_CHOICES = (2, 3, 4, 5, 6, 8)
"""Named-area minimums ``choose_min_named_cells`` tries (50 m cells: 0.5 to 2 ha)."""


@dataclass(frozen=True)
class NamedSweep:
    """One tried minimum: boxes, grid and display names it gave."""

    min_named_cells: int
    boxes: int
    cell_m: float
    names: tuple[str, ...]


def choose_min_named_cells(
    places: PlaceFeatures,
    land: Sequence[LandArea] = (),
    water: Sequence[WaterArea] = (),
    *,
    choices: Sequence[int] = MIN_NAMED_CHOICES,
    budget: int = DEFAULT_BUDGET,
    **kwargs: Any,
) -> tuple[ZonePlan, tuple[NamedSweep, ...]]:
    """The plan with the smallest named-area minimum in ``choices`` that fits
    ``budget`` boxes on the grid the largest minimum gets (a coarser grid would lose
    more names than a small park gains). Of minimums that give the same names the
    larger is kept (fewer boxes). Returns the plan and every try, for the report.
    Other keywords go to ``build_zones``."""
    tries: list[tuple[ZonePlan, NamedSweep]] = []
    for m in sorted(set(choices), reverse=True):
        plan = build_zones(places, land, water, budget=budget, min_named_cells=m, **kwargs)
        names = tuple(sorted({d.name for d in plan.districts}))
        tries.append((plan, NamedSweep(m, len(plan.zones), plan.cell_m, names)))
    finest = tries[0][1].cell_m
    best = tries[0]
    for plan, sweep in tries[1:]:
        if sweep.cell_m <= finest and len(sweep.names) > len(best[1].names):
            best = (plan, sweep)
    return best[0], tuple(t[1] for t in tries)


def _ring_area(rings: Sequence[F64]) -> float:
    total = 0.0
    for ring in rings:
        x, y = ring[:, 0], ring[:, 1]
        total += 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))
    return abs(total)


def _inside(grid: _Grid, x: float, y: float) -> bool:
    return (
        grid.lo <= x < grid.lo + grid.n * grid.step and grid.lo <= y < grid.lo + grid.n * grid.step
    )


def _cell(grid: _Grid, x: float, y: float) -> tuple[int, int]:
    return (int((y - grid.lo) // grid.step), int((x - grid.lo) // grid.step))


def _downtown_box(
    grid: _Grid, gx: F64, gy: F64, commercial: B, town: PlacePoint, town_cells: B
) -> tuple[float, float, float, float]:
    """The bounding box of the commercial patch nearest the town node (within
    ``DOWNTOWN_REACH_M``, capped at ``DOWNTOWN_MAX_HALF_M`` round the node), else a
    square of ``DOWNTOWN_HALF_M`` round the node. Snapped to the grid."""
    cand = commercial & town_cells
    box = None
    if cand.any():
        comp, count = _components(cand.astype(np.int32), connect8=True)
        best: tuple[float, int] | None = None
        for k in range(count):
            cells = (comp == k) & cand
            if not cells.any():
                continue
            dist = float(np.min(np.hypot(gx[cells] - town.x, gy[cells] - town.y)))
            if dist <= DOWNTOWN_REACH_M and (best is None or (dist, k) < best):
                best = (dist, k)
        if best is not None:
            cells = (comp == best[1]) & cand
            half = grid.step / 2
            x0 = max(float(gx[cells].min()) - half, town.x - DOWNTOWN_MAX_HALF_M)
            x1 = min(float(gx[cells].max()) + half, town.x + DOWNTOWN_MAX_HALF_M)
            y0 = max(float(gy[cells].min()) - half, town.y - DOWNTOWN_MAX_HALF_M)
            y1 = min(float(gy[cells].max()) + half, town.y + DOWNTOWN_MAX_HALF_M)
            box = (min(x0, town.x), min(y0, town.y), max(x1, town.x), max(y1, town.y))
    if box is None:
        h = DOWNTOWN_HALF_M
        box = (town.x - h, town.y - h, town.x + h, town.y + h)
    return box


def _water_display(area: WaterArea, names: Sequence[WaterName]) -> tuple[str, str] | None:
    """(display name, feature id) for a water area: its own name, else the named river
    or lake with most points inside its mask."""
    if area.name:
        shown = fit_name([area.name])
        if shown:
            return shown, area.id
    h, w = area.mask.shape
    best: tuple[int, str, str] | None = None
    for wn in names:
        cols = np.floor((wn.points[:, 0] - area.lo) / area.m).astype(np.int64) - area.c0
        rows = np.floor((wn.points[:, 1] - area.lo) / area.m).astype(np.int64) - area.r0
        ok = (cols >= 0) & (cols < w) & (rows >= 0) & (rows < h)
        hits = int(area.mask[rows[ok], cols[ok]].sum()) if ok.any() else 0
        if hits and (best is None or (-hits, wn.id) < (-best[0], best[2])):
            best = (hits, wn.display, wn.id)
    if best is None:
        return None
    return best[1], best[2]


def _original(names: Sequence[WaterName], fid: str) -> str | None:
    for wn in names:
        if wn.id == fid:
            return wn.name
    return None


# --------------------------------------------------------------------------------------
# Street names (data for later; the stock game has no street-name display)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class StreetName:
    name: str
    """Display form (sanitised, fitted)."""
    original: str
    length_m: float
    bbox: tuple[float, float, float, float]
    edge_ids: tuple[str, ...]


class _EdgeLike(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def name(self) -> str | None: ...
    @property
    def highway(self) -> str: ...
    @property
    def points(self) -> tuple[tuple[float, float], ...]: ...


class _GraphLike(Protocol):
    @property
    def edges(self) -> tuple[_EdgeLike, ...]: ...


STREET_HIGHWAYS = frozenset(
    {
        "motorway",
        "trunk",
        "primary",
        "secondary",
        "tertiary",
        "unclassified",
        "residential",
        "living_street",
        "motorway_link",
        "trunk_link",
        "primary_link",
        "secondary_link",
        "tertiary_link",
    }
)


def street_names(graph: _GraphLike, limit: int = MAX_NAME_LEN) -> tuple[StreetName, ...]:
    """Named streets of the road graph, one entry per original name, longest first."""
    groups: dict[str, list[_EdgeLike]] = {}
    for e in graph.edges:
        if e.name and e.highway in STREET_HIGHWAYS:
            groups.setdefault(e.name, []).append(e)
    out: list[StreetName] = []
    for original, edges in groups.items():
        shown = fit_name([original], limit)
        if not shown:
            continue
        pts = np.array([p[:2] for e in edges for p in e.points], dtype=np.float64)
        length = 0.0
        for e in edges:
            seg = np.array([p[:2] for p in e.points], dtype=np.float64)
            length += float(np.hypot(*np.diff(seg, axis=0).T).sum())
        bbox = (
            float(pts[:, 0].min()),
            float(pts[:, 1].min()),
            float(pts[:, 0].max()),
            float(pts[:, 1].max()),
        )
        out.append(
            StreetName(shown, original, round(length, 1), bbox, tuple(sorted(e.id for e in edges)))
        )
    out.sort(key=lambda s: (-s.length_m, s.original))
    return tuple(out)
