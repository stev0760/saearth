"""Automatic first-pass classification of stock models: the rules, as data, in one place.

Every record gets ``auto`` = {kind, subtype, attrs, confidence, reasons}.

Kinds (``KINDS``): building, building_part, tree, bush, rock, street_furniture,
vehicle, interior, land, road, lod, other, unknown. Street furniture subtypes: lamp,
traffic_light, sign, billboard, bench, bin, hydrant, fence, wall, barrier, bollard,
phone, mailbox, newsstand, bus_stop, parking_meter, vending, power_line, pole, atm.
Other subtypes: overlay (alpha detail sheets), night_lights, prop, container.

How a kind is chosen
--------------------
Each ``Rule`` below has a kind, an optional subtype, a weight (0..1), a tier and a
``When`` condition over facts about the record (``facts``). All matching rules are
collected. Per kind, the weights combine as a noisy OR: score = 1 - prod(1 - w).

The winning kind comes from the highest tier that has any match (3: structural facts
such as LOD links or the vehicle-mod file; 2: direct evidence such as names, flags or
collision surfaces; 1: shape alone). Lower tiers still add to that kind's score.
Confidence = winner's score - 0.5 x the best other kind's score in the winning tier,
clipped to 0..0.97. With no match, or a confidence under ``MIN_CONFIDENCE``, the kind
is ``unknown`` and the reasons keep the best guess. A wrong confident tag is worse than
"unknown", so weights are deliberately modest: names in San Andreas are abbreviations
written by many artists, and shape alone rarely exceeds 0.45.

Attributes
----------
- ``style``: the city the model's IDE file belongs to (la, sf, vegas, country), else
  where the stock map places it most (``placed_city``), else absent.
- ``use`` (buildings and parts): residential, commercial, industrial or civic from
  ``USE_RULES`` (name words weigh 0.6, texture words 0.25); the best use is kept when
  its score is at least 0.4, with its own confidence.
- ``size``: tiny (< 20 m^2), small (< 150), medium (< 600), large (< 2500) or huge. For
  buildings and parts by the structure footprint area (lot area when there is no
  structure); for everything else by the plan rectangle (width x depth), so a tree is
  sized by its crown, not by the little its fronds cover.
- ``whole`` (buildings): whole, block (several buildings or a city block), or part
  (see ``building_shape``), with ``whole_confidence``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

#: Bump whenever a rule, weight or threshold changes; it forces a catalogue rebuild.
RULES_VERSION = 1

KINDS = (
    "building",
    "building_part",
    "tree",
    "bush",
    "rock",
    "street_furniture",
    "vehicle",
    "interior",
    "land",
    "road",
    "lod",
    "other",
    "unknown",
)
MIN_CONFIDENCE = 0.25
MAX_CONFIDENCE = 0.97

# IDE flag bits (saearth.writers.ide.IdeFlags).
IS_ROAD = 0x1
DRAW_LAST = 0x4
ADDITIVE = 0x8
TREE = 0x2000
PALM = 0x4000

TERRAIN_SURFACES = (
    "GRASS",
    "GOLFGRASS",
    "STEEP_SLIDYGRASS",
    "MEADOW",
    "WASTEGROUND",
    "WOODLANDGROUND",
    "VEGETATION",
    "MUD",
    "DIRT",
    "SAND",
    "ROCK",
    "STEEP_CLIFF",
    "WATER",
    "CORNFIELD",
    "FLOWERBED",
    "P_",
)
ROCK_SURFACES = ("ROCK_", "STEEP_CLIFF")
ROAD_SURFACES = ("TARMAC", "PAVEMENT", "PAINTED_GROUND", "RAILTRACK")


# --- facts ---------------------------------------------------------------------------


def _share(surfaces: list[list[Any]], prefixes: tuple[str, ...]) -> float:
    total = sum(int(c) for _n, c in surfaces)
    if not total:
        return 0.0
    hit = sum(int(c) for n, c in surfaces if str(n).startswith(prefixes))
    return hit / total


def facts(record: dict[str, Any]) -> dict[str, Any]:
    """The values rules look at, derived from one index record."""
    name = str(record["name"]).lower()
    fp = record.get("footprint") or {}
    lot = fp.get("lot") or {}
    structure = fp.get("structure") or {}
    lot_rect = lot.get("rect") or {}
    st_rect = structure.get("rect") or lot_rect
    col = record.get("col") or {}
    dff = record.get("dff") or {}
    placed = record.get("placed") or {}
    height = float(fp.get("z_max", 0.0)) - float(fp.get("ground_z", 0.0)) if fp else 0.0
    cities = placed.get("cities") or {}
    placed_city = max(sorted(cities), key=lambda c: cities[c]) if cities else None
    exterior = sum(int(v) for v in cities.values())
    surfaces = col.get("surfaces") or []
    return {
        "name": name,
        "ide": str(record["ide"]).lower().rsplit("/", 1)[-1].rsplit(".", 1)[0],
        "region": record["region"],
        "city": record.get("city"),
        "txd": str(record.get("txd", "")).lower(),
        "flags": int(record["flags"]),
        "draw_distance": float(record["draw_distance"]),
        "textures": " ".join(dff.get("textures") or []),
        "has_dff": bool(dff),
        "has_col": bool(col),
        "bounds_only": bool(col.get("bounds_only", False)),
        "col_faces": int(col.get("faces", 0)),
        "surfaces": surfaces,
        "placed": int(placed.get("count", 0)),
        "interior_placed": int(placed.get("interior", 0)),
        "exterior_placed": exterior,
        "placed_city": placed_city,
        "lod_of": int(placed.get("lod_of_count", 0)),
        "has_lod": placed.get("lod") is not None,
        "width": float(lot_rect.get("width", 0.0)),
        "depth": float(lot_rect.get("depth", 0.0)),
        "lot_area": float(lot.get("area", 0.0)),
        "lot_fill": float(lot.get("fill_rect", 0.0)),
        "st_width": float(st_rect.get("width", 0.0)),
        "st_depth": float(st_rect.get("depth", 0.0)),
        "st_area": float(structure.get("area", lot.get("area", 0.0))),
        "st_fill": float(structure.get("fill_rect", lot.get("fill_rect", 0.0))),
        "has_structure": bool(structure),
        "height": height,
        "triangles": int(dff.get("triangles", 0)),
    }


# --- conditions and rules ------------------------------------------------------------


@dataclass(frozen=True)
class When:
    """All set fields must hold. Name and texture tests are lower-case substring tests
    unless given as regular expressions (``name_re``)."""

    name_any: tuple[str, ...] = ()
    name_re: str | None = None
    name_prefix: tuple[str, ...] = ()
    name_none: tuple[str, ...] = ()
    txd_any: tuple[str, ...] = ()
    texture_any: tuple[str, ...] = ()
    region_in: tuple[str, ...] = ()
    region_not: tuple[str, ...] = ()
    ide_in: tuple[str, ...] = ()
    ide_not: tuple[str, ...] = ()
    flags_any: int = 0
    flags_none: int = 0
    surface_any: tuple[str, ...] = ()
    surface_share: float = 0.5
    has_col: bool | None = None
    bounds_only: bool | None = None
    min_lod_of: int = 0
    only_interior: bool = False
    never_placed: bool | None = None
    min_dd: float | None = None
    min_height: float | None = None
    max_height: float | None = None
    min_width: float | None = None
    max_width: float | None = None
    max_extent: float | None = None
    min_st_area: float | None = None
    max_st_area: float | None = None
    min_st_fill: float | None = None
    max_lot_fill: float | None = None
    flat: float | None = None  # height < flat x width
    test: Callable[[dict[str, Any]], bool] | None = None

    def matches(self, f: dict[str, Any]) -> bool:
        name = f["name"]
        if self.name_any and not any(k in name for k in self.name_any):
            return False
        if self.name_re is not None and not re.search(self.name_re, name):
            return False
        if self.name_prefix and not name.startswith(self.name_prefix):
            return False
        if self.name_none and any(k in name for k in self.name_none):
            return False
        if self.txd_any and not any(k in f["txd"] for k in self.txd_any):
            return False
        if self.texture_any and not any(k in f["textures"] for k in self.texture_any):
            return False
        if self.region_in and f["region"] not in self.region_in:
            return False
        if self.region_not and f["region"] in self.region_not:
            return False
        if self.ide_in and f["ide"] not in self.ide_in:
            return False
        if self.ide_not and f["ide"] in self.ide_not:
            return False
        if self.flags_any and not f["flags"] & self.flags_any:
            return False
        if self.flags_none and f["flags"] & self.flags_none:
            return False
        if self.surface_any and _share(f["surfaces"], self.surface_any) < self.surface_share:
            return False
        if self.has_col is not None and f["has_col"] != self.has_col:
            return False
        if self.bounds_only is not None and f["bounds_only"] != self.bounds_only:
            return False
        if self.min_lod_of and f["lod_of"] < self.min_lod_of:
            return False
        if self.only_interior and not (f["interior_placed"] > 0 and f["exterior_placed"] == 0):
            return False
        if self.never_placed is not None and (f["placed"] == 0) != self.never_placed:
            return False
        if self.min_dd is not None and f["draw_distance"] < self.min_dd:
            return False
        if not f["has_dff"] and any(
            v is not None
            for v in (
                self.min_height,
                self.max_height,
                self.min_width,
                self.max_width,
                self.max_extent,
                self.min_st_area,
                self.max_st_area,
                self.min_st_fill,
                self.max_lot_fill,
                self.flat,
            )
        ):
            return False
        if self.min_height is not None and f["height"] < self.min_height:
            return False
        if self.max_height is not None and f["height"] > self.max_height:
            return False
        if self.min_width is not None and f["width"] < self.min_width:
            return False
        if self.max_width is not None and f["width"] > self.max_width:
            return False
        if self.max_extent is not None and max(f["width"], f["height"]) > self.max_extent:
            return False
        if self.min_st_area is not None and f["st_area"] < self.min_st_area:
            return False
        if self.max_st_area is not None and f["st_area"] > self.max_st_area:
            return False
        if self.min_st_fill is not None and f["st_fill"] < self.min_st_fill:
            return False
        if self.max_lot_fill is not None and f["lot_fill"] > self.max_lot_fill:
            return False
        if self.flat is not None and f["height"] >= self.flat * max(f["width"], 1e-6):
            return False
        return self.test is None or self.test(f)


@dataclass(frozen=True)
class Rule:
    id: str
    kind: str
    weight: float
    when: When
    tier: int = 2
    subtype: str | None = None
    note: str = ""


# Name word lists, reused by several rules.
#: Names that contain a building word but are not a whole building.
NOT_WHOLE = ("sign", "door", "gate", "fence", "fnc", "wall", "alpha", "trans", "nitewin", "lod")
NOT_RESIDENTIAL = (
    "lighthouse",
    "guardhouse",
    "warehouse",
    "whouse",
    "warhus",
    "warhse",
    "outhouse",
    "doghouse",
    "greenhouse",
    "pumphouse",
    "boathouse",
    "clubhouse",
)
RESIDENTIAL_WORDS = (
    "house",
    "hous",
    "hse",
    "hus",
    "haus",
    "hoos",
    "home",
    "villa",
    "bungalow",
    "mansion",
    "cabin",
    "shack",
    "apart",
    "aprt",
    "flats",
    "condo",
    "tenement",
    "trailer",
    "caravan",
    "duplex",
    "burb",
    "ranch",
    "farmhs",
    "farmhouse",
)
COMMERCIAL_WORDS = (
    "shop",
    "store",
    "mall",
    "motel",
    "hotel",
    "casino",
    "diner",
    "burger",
    "burg_",
    "pizz",
    "stall",
    "liq",
    "cluck",
    "bank",
    "office",
    "offc",
    "offven",
    "plaza",
    "market",
    "cinema",
    "theatre",
    "saloon",
    "salon",
    "liquor",
    "pawn",
    "strip",
    "laundr",
    "dryclean",
    "restaur",
    "cafe",
    "donut",
    "garage",
    "petrol",
    "gasstat",
    "carwash",
    "dealer",
    "showroom",
    "barber",
    "tattoo",
    "ammu",
    "club",
    "pub_",
)
INDUSTRIAL_WORDS = (
    "warehouse",
    "wrhse",
    "whouse",
    "wareh",
    "warhs",
    "warhus",
    "factory",
    "fact0",
    "fact1",
    "fact_",
    "indust",
    "depot",
    "hangar",
    "hanger",
    "silo",
    "shed",
    "barn",
    "refiner",
    "foundry",
    "sawmill",
    "mill_",
    "works",
    "storage",
    "dock",
    "freight",
    "frght",
    "cargo",
    "substa",
    "powerst",
    "gasworks",
    "plant0",
    "tank",
)
CIVIC_WORDS = (
    "church",
    "chapel",
    "chrch",
    "school",
    "schl",
    "college",
    "univ",
    "hosp",
    "medic",
    "police",
    "copshop",
    "cop_",
    "sherif",
    "firestat",
    "firehouse",
    "library",
    "court",
    "cityhall",
    "townhall",
    "jail",
    "prison",
    "station",
    "stadium",
    "stad",
    "museum",
    "temple",
    "observ",
)
GENERIC_BUILDING_WORDS = (
    "build",
    "bldg",
    "bld",
    "bild",
    "skyscr",
    "scraper",
    "tower",
    "twr",
    "block",
    "blok",
    "blk",
)
PART_WORDS = (
    "roof",
    "wall",
    "door",
    "window",
    "windw",
    "awning",
    "awn",
    "balcon",
    "balcny",
    "stair",
    "steps",
    "porch",
    "chimney",
    "facade",
    "frnt",
    "front",
    "fescape",
    "firescape",
    "fireesc",
    "fire_esc",
    "ledge",
    "aircon",
    "acbox",
    "detail",
    "pillar",
    "column",
    "canopy",
    "trim",
    "gutter",
    "vent",
)
ALPHA_WORDS = ("alpha", "alfa", "trans", "nitewin", "nightwin", "lanitewin")
VEG_EXCLUDE = ("cable", "wire", "lod", "shop", "plantbox", "powerplant", "vegasplant")

RULES: tuple[Rule, ...] = (
    # --- tier 3: structural facts -------------------------------------------------------
    Rule("lod.used", "lod", 0.95, When(min_lod_of=1), 3, None, "used as a LOD by placements"),
    Rule("lod.prefix", "lod", 0.9, When(name_prefix=("lod",)), 3, None, "name starts with LOD"),
    Rule(
        "lod.word",
        "lod",
        0.8,
        When(name_any=("lod",), min_dd=300.0, has_col=False),
        3,
        None,
        "name has LOD, long draw distance, no collision",
    ),
    Rule(
        "vehicle.mods",
        "vehicle",
        0.95,
        When(region_in=("veh_mods",)),
        3,
        "tuning_part",
        "defined in the vehicle-mod file",
    ),
    Rule(
        "interior.placed",
        "interior",
        0.85,
        When(only_interior=True),
        3,
        None,
        "placed only inside interiors",
    ),
    Rule(
        "interior.file",
        "interior",
        0.75,
        When(region_in=("interior",), ide_not=("propext",)),
        3,
        None,
        "defined in an interior file",
    ),
    Rule(
        "other.nightlights",
        "other",
        0.9,
        When(flags_any=ADDITIVE),
        3,
        "night_lights",
        "additive blending (night window lights)",
    ),
    # --- tier 2: names, flags and surfaces ------------------------------------------------
    Rule("tree.palmflag", "tree", 0.85, When(flags_any=PALM), 2, "palm", "IDE palm flag"),
    Rule(
        "tree.flag",
        "tree",
        0.6,
        When(flags_any=TREE, name_none=VEG_EXCLUDE, min_height=5.0),
        2,
        None,
        "IDE sways-in-wind flag, at least 5 m tall",
    ),
    Rule(
        "bush.flag",
        "bush",
        0.6,
        When(flags_any=TREE, name_none=VEG_EXCLUDE, max_height=5.0),
        2,
        None,
        "IDE sways-in-wind flag, under 5 m tall",
    ),
    Rule(
        "tree.txd",
        "tree",
        0.7,
        When(txd_any=("gta_tree",), min_height=4.0),
        2,
        None,
        "tree texture archive, at least 4 m tall",
    ),
    Rule(
        "tree.palm",
        "tree",
        0.8,
        When(name_any=("palm",), name_none=("palmc", "palace", "palo", "palm_spr")),
        2,
        "palm",
        "name: palm",
    ),
    Rule(
        "tree.conifer",
        "tree",
        0.8,
        When(
            name_re=r"pine|cedar|redwood|spruce|conifer|cypress|firtree|(^|_)fir|sm_fir",
            name_none=("spine", "firm", "first", "fire", "firscape", "fescape", "pineapple"),
        ),
        2,
        "conifer",
        "name: pine, fir, cedar or similar",
    ),
    Rule(
        "tree.deciduous",
        "tree",
        0.75,
        When(
            name_any=(
                "oak",
                "elm",
                "birch",
                "willow",
                "aspen",
                "poplar",
                "maple",
                "beech",
                "sycamore",
            ),
            name_none=("cloak", "soak", "helm", "oakl", "smash"),
        ),
        2,
        "deciduous",
        "name: oak, elm, birch or similar",
    ),
    Rule(
        "tree.desert",
        "tree",
        0.75,
        When(name_any=("josh",), name_none=("lod",)),
        2,
        "desert",
        "name: joshua tree",
    ),
    Rule(
        "tree.word",
        "tree",
        0.75,
        When(name_any=("tree",), name_none=("street", "treeside", "tree_lod", *VEG_EXCLUDE)),
        2,
        None,
        "name: tree",
    ),
    Rule(
        "tree.dead",
        "tree",
        0.7,
        When(name_any=("dead_tree", "deadtree", "treedead")),
        2,
        "dead",
        "name: dead tree",
    ),
    Rule(
        "bush.word",
        "bush",
        0.75,
        When(name_any=("bush", "shrub", "scrub"), name_none=VEG_EXCLUDE),
        2,
        "shrub",
        "name: bush or shrub",
    ),
    Rule(
        "bush.hedge",
        "bush",
        0.7,
        When(name_any=("hedge", "hdge"), name_none=VEG_EXCLUDE),
        2,
        "hedge",
        "name: hedge",
    ),
    Rule(
        "bush.grass",
        "bush",
        0.65,
        When(
            name_any=("grass", "weed", "reed", "fern"),
            name_none=("grassland", "grasspatch", "ground", *VEG_EXCLUDE),
        ),
        2,
        "grass",
        "name: grass, weeds, reeds or ferns",
    ),
    Rule(
        "bush.flower",
        "bush",
        0.65,
        When(name_any=("flower", "flwr"), name_none=VEG_EXCLUDE),
        2,
        "flowers",
        "name: flowers",
    ),
    Rule(
        "bush.cactus",
        "bush",
        0.75,
        When(name_any=("cact", "agave", "yucca")),
        2,
        "cactus",
        "name: cactus or agave",
    ),
    Rule(
        "bush.ivy", "bush", 0.6, When(name_any=("ivy",), name_none=("ivyr",)), 2, "ivy", "name: ivy"
    ),
    Rule(
        "bush.planter",
        "bush",
        0.6,
        When(name_any=("planter", "plantbox", "plantpot", "pot_plant", "potplant", "veg_palmkb")),
        2,
        "planter",
        "name: planter or potted plant",
    ),
    Rule(
        "bush.procveg",
        "bush",
        0.55,
        When(name_prefix=("genveg", "veg_", "sm_veg", "new_bush")),
        2,
        None,
        "vegetation name prefix",
    ),
    Rule(
        "bush.txd",
        "bush",
        0.6,
        When(txd_any=("bush", "veg_leaves", "gta_potplant", "kbplant")),
        2,
        None,
        "vegetation texture archive",
    ),
    Rule(
        "rock.word",
        "rock",
        0.75,
        When(
            name_any=("rock", "boulder", "cliff", "clif", "crag", "stone"),
            name_none=("rockstar", "stonewall", "stone_wall", "brownstone", "rockgp", "sandstone"),
        ),
        2,
        None,
        "name: rock, boulder or cliff",
    ),
    Rule(
        "rock.group", "rock", 0.6, When(name_any=("rockgp",)), 2, "rock_group", "name: rock group"
    ),
    Rule(
        "rock.surface",
        "rock",
        0.55,
        When(surface_any=ROCK_SURFACES, surface_share=0.6, max_width=60.0),
        2,
        None,
        "collision mostly rock or cliff surface",
    ),
    Rule("road.flag", "road", 0.85, When(flags_any=IS_ROAD), 2, None, "IDE road flag"),
    Rule(
        "road.word",
        "road",
        0.75,
        When(
            name_any=(
                "road",
                "freeway",
                "frway",
                "fway",
                "hiway",
                "hway",
                "highway",
                "junct",
                "xing",
                "crossing",
                "roundab",
                "overpass",
                "flyover",
                "motorway",
                "street",
                "strt",
                "rdbit",
                "rd_",
                "_rd",
            ),
            name_none=(
                "roadsign",
                "roadbar",
                "roadblock",
                "roadworks",
                "roadwarn",
                "railroad",
                "rdbarr",
                "streetlamp",
                "streetlight",
                "lamp",
                "sign",
            ),
        ),
        2,
        None,
        "name: road, freeway or junction",
    ),
    Rule(
        "road.bridge", "road", 0.7, When(name_any=("bridge", "brig")), 2, "bridge", "name: bridge"
    ),
    Rule(
        "road.rail",
        "road",
        0.7,
        When(
            name_any=("rail", "traintrack", "trntrk", "traintrax", "trainline", "track"),
            name_none=("railing", "handrail", "guardrail", "rail_fence", "trainfence"),
        ),
        2,
        "rail",
        "name: railway or track",
    ),
    Rule(
        "road.railsurface",
        "road",
        0.6,
        When(surface_any=("RAILTRACK",), surface_share=0.3),
        2,
        "rail",
        "collision has rail track surface",
    ),
    Rule(
        "road.tunnel",
        "road",
        0.55,
        When(name_any=("tunnel", "tunn", "tunl")),
        2,
        "tunnel",
        "name: tunnel",
    ),
    Rule(
        "road.carpark",
        "road",
        0.55,
        When(name_any=("carpark", "cpark", "parking", "car_park")),
        2,
        "parking",
        "name: car park",
    ),
    Rule(
        "road.surface",
        "road",
        0.5,
        When(surface_any=ROAD_SURFACES, surface_share=0.6, flat=0.15, min_width=20.0),
        2,
        None,
        "flat, mostly tarmac or pavement collision",
    ),
    Rule("land.seabed", "land", 0.9, When(ide_in=("seabed",)), 2, "seabed", "seabed file"),
    Rule(
        "land.word",
        "land",
        0.65,
        When(
            name_any=(
                "land",
                "ground",
                "grnd",
                "gnd",
                "hill",
                "beach",
                "coast",
                "seabed",
                "sea_",
                "river",
                "canal",
                "field",
                "farmland",
                "desert",
                "terrain",
                "lawn_",
                "_bit_",
                "landbit",
                "dirt",
                "sand",
                "shore",
            ),
            name_none=(
                "island_",
                "hillhouse",
                "hillhse",
                "hilltophse",
                "house",
                "hse",
                "tree",
                "rock",
            ),
        ),
        2,
        "terrain",
        "name: land, ground, hill, beach or similar",
    ),
    Rule(
        "land.surface",
        "land",
        0.6,
        When(surface_any=TERRAIN_SURFACES, surface_share=0.5, min_width=40.0),
        2,
        "terrain",
        "collision mostly ground surfaces (grass, dirt, sand, rock)",
    ),
    Rule(
        "sf.lamp",
        "street_furniture",
        0.85,
        When(
            name_any=("lamp", "streetlight", "strtlight", "strtlite", "lightpole", "lightpost"),
            name_none=("traffic", "lampshade", "tablelamp"),
        ),
        2,
        "lamp",
        "name: lamp or street light",
    ),
    Rule(
        "sf.trafficlight",
        "street_furniture",
        0.9,
        When(
            name_any=(
                "traffic",
                "trafficlight",
                "trafflight",
                "trflite",
                "trfclite",
                "trafficlite",
                "tlight",
                "traflite",
            )
        ),
        2,
        "traffic_light",
        "name: traffic light",
    ),
    Rule(
        "sf.lampsurface",
        "street_furniture",
        0.6,
        When(surface_any=("LAMP_POST",), surface_share=0.5, max_width=12.0),
        2,
        "lamp",
        "collision is lamp-post surface",
    ),
    Rule(
        "sf.hydrant",
        "street_furniture",
        0.9,
        When(name_any=("hydrant",)),
        2,
        "hydrant",
        "name: hydrant",
    ),
    Rule(
        "sf.hydrantsurface",
        "street_furniture",
        0.85,
        When(surface_any=("FIRE_HYDRANT",), surface_share=0.5),
        2,
        "hydrant",
        "collision is fire-hydrant surface",
    ),
    Rule(
        "sf.billboard",
        "street_furniture",
        0.75,
        When(name_any=("billb", "bilbrd", "billbrd", "hoarding", "addboard", "adboard", "bboard")),
        2,
        "billboard",
        "name: billboard",
    ),
    Rule(
        "sf.sign",
        "street_furniture",
        0.65,
        When(name_any=("sign", "sgn", "_sig"), name_none=("design", "signal", "bbsign")),
        2,
        "sign",
        "name: sign",
    ),
    Rule(
        "sf.bench",
        "street_furniture",
        0.7,
        When(name_any=("bench",), region_not=("interior",)),
        2,
        "bench",
        "name: bench",
    ),
    Rule(
        "sf.bin",
        "street_furniture",
        0.75,
        When(
            name_re=r"(^|_)bin|bin(_|\d|$)|trash|dumpster|litter|rubbish|wheeliebin|skip_",
            name_none=("cabin", "robin", "binocular", "bins_lod"),
        ),
        2,
        "bin",
        "name: bin, trash can or dumpster",
    ),
    Rule(
        "sf.binsurface",
        "street_furniture",
        0.7,
        When(surface_any=("METAL_DUMPSTER", "PLASTIC_DUMPSTER", "BIN_BAG"), surface_share=0.5),
        2,
        "bin",
        "collision is dumpster or bin-bag surface",
    ),
    Rule(
        "sf.fence",
        "street_furniture",
        0.65,
        When(
            name_any=("fence", "fenc", "fnce", "fnc", "railing", "gate"),
            name_none=("gatehouse", "fencehouse"),
        ),
        2,
        "fence",
        "name: fence, railing or gate",
    ),
    Rule(
        "sf.fencesurface",
        "street_furniture",
        0.6,
        When(
            surface_any=(
                "WOOD_PICKET_FENCE",
                "WOOD_SLATTED_FENCE",
                "WOOD_RANCH_FENCE",
                "METAL_CHAIN_FENCE",
                "METAL_GATE",
            ),
            surface_share=0.5,
        ),
        2,
        "fence",
        "collision is fence or gate surface",
    ),
    Rule(
        "sf.wall",
        "street_furniture",
        0.45,
        When(name_any=("wall",), max_height=4.0, test=lambda f: f["st_depth"] < 2.0),
        2,
        "wall",
        "name: wall, low and thin",
    ),
    Rule(
        "sf.barrier",
        "street_furniture",
        0.65,
        When(
            name_any=(
                "barrier",
                "mountbarr",
                "roadblock",
                "roadbar",
                "cone",
                "crashbar",
                "rdbarr",
                "roadworks",
                "dockbarr",
            ),
            name_none=("barrio", "silicone"),
        ),
        2,
        "barrier",
        "name: barrier or cone",
    ),
    Rule(
        "sf.barriersurface",
        "street_furniture",
        0.65,
        When(surface_any=("PLASTIC_CONE", "PLASTICBARRIER"), surface_share=0.5),
        2,
        "barrier",
        "collision is cone or plastic barrier surface",
    ),
    Rule(
        "sf.bollard",
        "street_furniture",
        0.75,
        When(name_any=("bollard",)),
        2,
        "bollard",
        "name: bollard",
    ),
    Rule(
        "sf.phone",
        "street_furniture",
        0.7,
        When(name_any=("phone", "kiosk", "booth")),
        2,
        "phone",
        "name: phone or kiosk",
    ),
    Rule(
        "sf.mailbox",
        "street_furniture",
        0.8,
        When(name_any=("postbox", "mailbox", "letterbox")),
        2,
        "mailbox",
        "name: post box",
    ),
    Rule(
        "sf.news",
        "street_furniture",
        0.75,
        When(name_any=("newstand", "newsstand", "newspaper", "newsvend")),
        2,
        "newsstand",
        "name: news stand",
    ),
    Rule(
        "sf.newssurface",
        "street_furniture",
        0.55,
        When(surface_any=("NEWS_VENDOR",), surface_share=0.5),
        2,
        "newsstand",
        "collision is news-vendor surface",
    ),
    Rule(
        "sf.busstop",
        "street_furniture",
        0.8,
        When(name_any=("busstop", "bus_stop", "tramstop", "busshelter", "bus_shelter", "busstp")),
        2,
        "bus_stop",
        "name: bus or tram stop",
    ),
    Rule(
        "sf.meter",
        "street_furniture",
        0.8,
        When(name_any=("parkmeter", "parkingmeter", "meter")),
        2,
        "parking_meter",
        "name: parking meter",
    ),
    Rule(
        "sf.vending",
        "street_furniture",
        0.75,
        When(name_any=("vend", "sprunk", "candy_mac")),
        2,
        "vending",
        "name: vending machine",
    ),
    Rule(
        "sf.atm",
        "street_furniture",
        0.7,
        When(name_re=r"(^|_)atm|cashmach"),
        2,
        "atm",
        "name: cash machine",
    ),
    Rule(
        "sf.power",
        "street_furniture",
        0.7,
        When(
            name_any=(
                "pylon",
                "telegraph",
                "telepole",
                "powerpole",
                "pwrpole",
                "powerline",
                "powercable",
                "telewire",
                "wires",
                "cable",
                "teline",
                "slines",
                "elecpole",
            )
        ),
        2,
        "power_line",
        "name: power line, pylon or wires",
    ),
    Rule(
        "sf.pole",
        "street_furniture",
        0.5,
        When(name_any=("pole", "post_", "flagpole")),
        2,
        "pole",
        "name: pole or post",
    ),
    Rule(
        "other.container",
        "other",
        0.7,
        When(surface_any=("CONTAINER",), surface_share=0.5),
        2,
        "container",
        "collision is container surface",
    ),
    Rule(
        "other.containername",
        "other",
        0.65,
        When(name_any=("container", "contain", "cargobox")),
        2,
        "container",
        "name: container",
    ),
    Rule(
        "other.overlay",
        "other",
        0.6,
        When(flags_any=DRAW_LAST, max_lot_fill=0.1, test=lambda f: f["col_faces"] == 0),
        1,
        "overlay",
        "drawn last (alpha), almost no area from above, no collision mesh",
    ),
    Rule(
        "other.alpha",
        "other",
        0.55,
        When(name_any=ALPHA_WORDS),
        1,
        "overlay",
        "name: alpha or transparent detail",
    ),
    Rule(
        "other.prop",
        "other",
        0.5,
        When(
            name_any=(
                "crate",
                "barrel",
                "box",
                "pallet",
                "palette",
                "drum",
                "pile",
                "junk",
                "tyre",
                "tire",
                "bag",
                "plank",
                "logs",
                "debris",
                "rubble",
                "scaff",
                "generator",
                "table",
                "chair",
                "umbrella",
                "parasol",
                "lounger",
            ),
            name_none=("boxhouse", "boxhse", "boxbld", "bigbox"),
            max_extent=12.0,
        ),
        2,
        "prop",
        "name: crate, barrel, pallet or similar prop",
    ),
    Rule(
        "vehicle.name",
        "vehicle",
        0.6,
        When(
            name_re=r"wreck|junkcar|carwreck|(^|_)car\d|boat|yacht|plane|heli|train_|tram_|"
            r"carriage|_bus\d|truck|lorry|forklift|tractor|trailerx",
            name_none=(
                "carpark",
                "boatshed",
                "boathouse",
                "helipad",
                "planter",
                "explane",
                "trainline",
                "trainfence",
            ),
        ),
        2,
        None,
        "name: wreck, boat, plane or other vehicle",
    ),
    Rule(
        "vehicle.pump",
        "vehicle",
        0.6,
        When(name_any=("gaspump", "petrolpump", "fuelpump", "pump_", "washgas", "carwash_")),
        2,
        "fuel_pump",
        "name: fuel pump",
    ),
    Rule(
        "building.residential",
        "building",
        0.6,
        When(name_any=RESIDENTIAL_WORDS, name_none=NOT_RESIDENTIAL + NOT_WHOLE, min_height=2.5),
        2,
        None,
        "name: house, apartment or similar",
    ),
    Rule(
        "building.commercial",
        "building",
        0.55,
        When(
            name_any=COMMERCIAL_WORDS,
            name_none=("lod", "awn", "shopping", *NOT_WHOLE),
            min_height=2.5,
        ),
        2,
        None,
        "name: shop, hotel, office or similar",
    ),
    Rule(
        "building.industrial",
        "building",
        0.55,
        When(
            name_any=INDUSTRIAL_WORDS,
            name_none=("dockcrane", "dockbarr", "tanker", *NOT_WHOLE),
            min_height=2.5,
            min_st_area=15.0,
        ),
        2,
        None,
        "name: warehouse, factory, barn or similar",
    ),
    Rule(
        "building.civic",
        "building",
        0.55,
        When(name_any=CIVIC_WORDS, name_none=("stadwall", *NOT_WHOLE), min_height=2.5),
        2,
        None,
        "name: church, school, hospital or similar",
    ),
    Rule(
        "building.generic",
        "building",
        0.5,
        When(
            name_any=GENERIC_BUILDING_WORDS,
            name_none=("buildsite", "build_site", "bldsite", "blockade", *NOT_WHOLE),
            min_height=3.0,
        ),
        2,
        None,
        "name: building, block or tower",
    ),
    Rule(
        "part.word",
        "building_part",
        0.5,
        When(
            name_any=PART_WORDS,
            name_none=("rock", "tree", "garagedoor", "seawall"),
            test=lambda f: f["region"] in ("la", "sf", "vegas", "country", "leveldes"),
        ),
        2,
        None,
        "name: roof, wall, door, awning, balcony or another building part",
    ),
    Rule(
        "part.small",
        "building_part",
        0.45,
        When(
            name_any=RESIDENTIAL_WORDS
            + COMMERCIAL_WORDS
            + INDUSTRIAL_WORDS
            + CIVIC_WORDS
            + GENERIC_BUILDING_WORDS,
            name_none=NOT_RESIDENTIAL + ALPHA_WORDS,
            test=lambda f: f["has_dff"] and (f["height"] < 2.5 or f["st_area"] < 15.0),
        ),
        2,
        None,
        "named after a building but too low or too small to be one",
    ),
    # --- tier 1: shape only -----------------------------------------------------------------
    Rule(
        "shape.building",
        "building",
        0.45,
        When(
            has_col=True,
            bounds_only=False,
            min_height=3.0,
            min_st_area=20.0,
            max_st_area=6000.0,
            min_st_fill=0.45,
            max_width=160.0,
            region_in=("la", "sf", "vegas", "country", "leveldes", "generic"),
        ),
        1,
        None,
        "shape: solid, at least 3 m tall, 20 to 6000 m^2 standing structure",
    ),
    Rule(
        "shape.land",
        "land",
        0.45,
        When(min_width=100.0, flat=0.2),
        1,
        "terrain",
        "shape: wide and flat for its size",
    ),
    Rule(
        "shape.pole",
        "street_furniture",
        0.3,
        When(min_height=3.0, test=lambda f: f["has_dff"] and max(f["width"], f["depth"]) < 1.5),
        1,
        "pole",
        "shape: tall and thin",
    ),
    Rule(
        "shape.prop",
        "other",
        0.3,
        When(max_extent=3.0, region_not=("interior",)),
        1,
        "prop",
        "shape: small object",
    ),
)


@dataclass(frozen=True)
class UseRule:
    use: str
    weight: float
    when: When
    note: str


USE_RULES: tuple[UseRule, ...] = (
    UseRule(
        "residential", 0.6, When(name_any=RESIDENTIAL_WORDS, name_none=NOT_RESIDENTIAL), "name"
    ),
    UseRule("commercial", 0.6, When(name_any=COMMERCIAL_WORDS), "name"),
    UseRule("industrial", 0.6, When(name_any=INDUSTRIAL_WORDS), "name"),
    UseRule("civic", 0.6, When(name_any=CIVIC_WORDS), "name"),
    UseRule(
        "residential",
        0.25,
        When(
            texture_any=(
                "shingle",
                "clayroof",
                "chimney",
                "patiodoor",
                "woodfence",
                "picket",
                "hedge",
                "porch",
                "garagedoor",
                "housewal",
                "hsewal",
                "boxhouse",
                "preswin",
                "presdoor",
                "laundry",
                "curtain",
            )
        ),
        "textures",
    ),
    UseRule(
        "commercial",
        0.25,
        When(
            texture_any=(
                "shopfr",
                "shpfrnt",
                "shopwin",
                "shopdoor",
                "shop",
                "awning",
                "neon",
                "store",
                "sign",
                "pawn",
                "menu",
                "casino",
                "motel",
            )
        ),
        "textures",
    ),
    UseRule(
        "industrial",
        0.25,
        When(
            texture_any=(
                "corrug",
                "warehouse",
                "whouse",
                "redmetal",
                "bluemetal",
                "rustymet",
                "factory",
                "ladder",
                "girder",
                "indust",
                "metalwall",
                "corrroof",
            )
        ),
        "textures",
    ),
)


# --- evaluation ------------------------------------------------------------------------


@dataclass
class Classification:
    kind: str
    subtype: str | None
    confidence: float
    reasons: list[str] = field(default_factory=list)
    attrs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "subtype": self.subtype,
            "confidence": round(self.confidence, 3),
            "reasons": self.reasons,
            "attrs": self.attrs,
        }


def _noisy_or(weights: list[float]) -> float:
    p = 1.0
    for w in weights:
        p *= 1.0 - w
    return 1.0 - p


def size_class(area: float) -> str:
    if area < 20.0:
        return "tiny"
    if area < 150.0:
        return "small"
    if area < 600.0:
        return "medium"
    if area < 2500.0:
        return "large"
    return "huge"


def building_shape(f: dict[str, Any]) -> tuple[str, float, str]:
    """(whole | block | part, confidence, reason) for a model classified as a building.

    - block: names with block, blok or blk, or a structure over 3000 m^2: several
      buildings or a city block in one model.
    - part: a name with a part word, or a structure under 12 m^2, under 2.5 m tall, or
      with a fill under 0.3 (an open shell or a scattered set of pieces).
    - whole: otherwise.
    """
    name = f["name"]
    if any(k in name for k in ("block", "blok", "blk")):
        return "block", 0.6, "name says block"
    if f["st_area"] > 3000.0:
        return "block", 0.5, "structure larger than 3000 m^2"
    if any(k in name for k in PART_WORDS):
        return "part", 0.55, "name has a part word"
    if f["st_area"] < 12.0 or f["height"] < 2.5:
        return "part", 0.5, "too small or too low for a whole building"
    if f["st_fill"] < 0.3:
        return "part", 0.4, "structure fills under 30 % of its rectangle"
    confidence = 0.55 if f["st_fill"] >= 0.6 else 0.45
    if f["bounds_only"] or not f["has_col"]:
        confidence -= 0.15
    return "whole", confidence, "solid structure of building size"


def classify(record: dict[str, Any]) -> Classification:
    f = facts(record)
    matched = [rule for rule in RULES if rule.when.matches(f)]
    attrs: dict[str, Any] = {}
    style = f["city"] or (f["placed_city"] if f["region"] not in ("interior",) else None)
    if style:
        attrs["style"] = style
    if f["has_dff"]:
        attrs["size"] = size_class(f["width"] * f["depth"])
    if not matched:
        return Classification("unknown", None, 0.0, ["no rule matched"], attrs)

    by_kind: dict[str, list[Rule]] = {}
    for rule in matched:
        by_kind.setdefault(rule.kind, []).append(rule)
    scores = {k: _noisy_or([r.weight for r in rules]) for k, rules in by_kind.items()}
    top_tier = max(rule.tier for rule in matched)
    tier_kinds = sorted({r.kind for r in matched if r.tier == top_tier})
    winner = max(tier_kinds, key=lambda k: (scores[k], -KINDS.index(k)))
    rivals = [
        _noisy_or([r.weight for r in by_kind[k] if r.tier == top_tier])
        for k in tier_kinds
        if k != winner
    ]
    confidence = scores[winner] - 0.5 * (max(rivals) if rivals else 0.0)
    confidence = max(0.0, min(MAX_CONFIDENCE, confidence))
    own = sorted(by_kind[winner], key=lambda r: (-r.tier, -r.weight, r.id))
    subtype = next((r.subtype for r in own if r.subtype), None)
    reasons = [f"{r.id}: {r.note} ({r.weight:g})" for r in own]
    others = sorted((k for k in by_kind if k != winner), key=lambda k: (-scores[k], k))
    reasons += [f"also {k} {scores[k]:.2f}" for k in others[:3]]

    if winner in ("building", "building_part"):
        uses: dict[str, list[float]] = {}
        use_notes: dict[str, list[str]] = {}
        for use_rule in USE_RULES:
            if use_rule.when.matches(f):
                uses.setdefault(use_rule.use, []).append(use_rule.weight)
                use_notes.setdefault(use_rule.use, []).append(use_rule.note)
        if uses:
            use_scores = {u: _noisy_or(w) for u, w in uses.items()}
            best = max(sorted(use_scores), key=lambda u: use_scores[u])
            second = max((v for u, v in use_scores.items() if u != best), default=0.0)
            use_conf = use_scores[best] - 0.5 * second
            if use_scores[best] >= 0.4 and use_conf > 0.2:
                attrs["use"] = best
                attrs["use_confidence"] = round(use_conf, 3)
                reasons.append(f"use {best}: {', '.join(use_notes[best])}")
    if winner in ("building", "building_part") and f["has_dff"]:
        attrs["size"] = size_class(f["st_area"] if f["has_structure"] else f["lot_area"])
    if winner == "building":
        whole, whole_conf, why = building_shape(f)
        attrs["whole"] = whole
        attrs["whole_confidence"] = round(whole_conf, 3)
        reasons.append(f"{whole}: {why}")
    if confidence < MIN_CONFIDENCE:
        reasons.insert(0, f"best guess {winner} at {confidence:.2f}, below {MIN_CONFIDENCE}")
        return Classification("unknown", None, confidence, reasons, attrs)
    return Classification(winner, subtype, confidence, reasons, attrs)


def classify_all(records: list[dict[str, Any]]) -> None:
    """Set ``record["auto"]`` on every record."""
    for record in records:
        record["auto"] = classify(record).to_dict()
