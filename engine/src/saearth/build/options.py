"""Build options: every switch of the map builder, in one frozen object.

The options fall into three groups (docs/research/app-first-run.md, "build in the app"):

- **Map settings** (``MAP_SETTINGS``): the user's choices. An app build takes them from
  the recipe (``recipe.ring_km`` and a few plain keys of ``recipe.settings``, see
  ``from_recipe``); everything else takes the app defaults, which are the option set
  the Lock Haven test map is built and played with.
- **Tuning** (``TUNING``): values with one good setting found in the spikes (stand-in
  distances, skirts, the stand-in tile list). Changing a default here changes the
  output, so it goes with a ``GENERATOR_VERSION`` bump.
- **Spike-only** (``SPIKE_ONLY``): switches kept for comparisons in
  ``tools/spikes/realterrain.py`` (``--no-drape``, ``--mapped-widths`` and so on).
  Recipes cannot set them.

Field names are the ``realterrain.py`` argparse names, so the spike script parses
straight into this object. ``normalised`` applies the rules that tie options together
(parked vehicles need the airfield, facades need buildings and textures, ...), once,
for every front door.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from saearth.model import coords

RAIL_ABOVE_BED_M = 0.1
"""Track node height above the ballast top (docs/spikes/17-railway.md)."""

BAD_STANDIN_TILES = (552,)
"""Tiles that get no stand-in: a stand-in on the north-west corner tile crashes the game
within the first frames, cause unknown (docs/spikes/03-real-terrain.md). A tile index,
not a place: the same for every map."""

TESTED_SHOPS = (
    "ammu_nation",
    "burger_shot",
    "cluckin_bell",
    "well_stacked_pizza",
    "tattoo",
    "gym",
    "twenty_four_seven",
    "barber",
    "clothes_shop",
)
"""The stock shops whose doors were tried in game (docs/spikes/20-shop-doors.md). The
barber and the clothes shops were the last to join: the unattended test could not work
their menus with injected keys, so they stayed behind a switch until the owner used
them by hand in the game on 2026-11-29 and found them to work."""

UNTRIED_SHOPS: tuple[str, ...] = ()
"""Stock shops that are ready but not proven by a person, built only when the map's
``untried_shops`` setting asks for them. None at the moment."""

BETTING_SHOP = "betting_shop"
"""The betting shop's door, made when the ``betting`` side job is on (docs/spikes/72)."""

FOREST_SPACING_M: dict[str, float | None] = {"dense": 4.5, "normal": None, "sparse": 9.0}
"""Mean tree spacing in mapped woods by the plain "forest" setting (None: the regional
preset's own spacing)."""
FOREST_CHOICES = ("dense", "normal", "sparse", "off")
DRIVING_SIDES = ("right", "left")


def standin_tiles() -> str:
    return ",".join(str(i) for i in range(coords.TILE_COUNT) if i not in BAD_STANDIN_TILES)


class BuildOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # Map settings
    ring_km: float = 0.0
    far_clip: float = 3000.0
    roads: bool = False
    water: bool = False
    buildings: bool = False
    buildings_source: Literal["osm", "overture"] = "overture"
    building_preset: str = ""
    """The regional building preset (``data/presets/<name>.txt``). Empty (the default):
    the map's biome names it (``data/biomes/biomes.txt``), else ``ne-us-small-town``. A
    recipe's ``"building_preset"`` setting or the user's choice wins (docs/spikes/65)."""
    props: bool = False
    stands: bool = True
    stand_spacing: float | None = None
    zones: bool = False
    parked: bool = False
    airfield: bool = False
    rail: bool = True
    rail_freight_only: bool = False
    rail_boxcars: bool = False
    rail_max_speed: float = 0.0
    shops: str = ""
    garages: bool = False
    shop_blips: bool = True
    shop_globals: bool | None = None
    pickups: str = "all"
    safe_houses: bool = False
    garage_doors: bool = True
    """A stock garage door (``DYN_GARAGE_DOOR``) in the open side of each drive-in
    safe-house garage (docs/spikes/46); off if it misbehaves in game."""
    side_jobs: str = ""
    """Stock side jobs lifted from the user's own main.scm, comma separated
    ("firefighter"; docs/spikes/56). Off until proven in game."""
    start_money: int | None = None
    streaming_mb: int | None = None
    service_restarts: bool = True
    no_business: bool = False
    no_signs: bool = False

    # Tuning
    surfaces: bool = False
    tree_lods: bool = False
    facades: bool = True
    standins: bool = True
    textures: bool = True
    radar: bool = True
    round_crowns: bool = True
    stand_cards: int | None = None
    lod_distance: float = 1500.0
    lod_stride: int = 2
    lod_sink: float = 0.5
    skirts: float = 6.0
    lod_col: bool = False
    lod_tiles: str = ""
    lod_count: int = 0
    tiles_per_ipl: int = 144
    tile_distance: float = 299.0
    street_distance: float = 120.0
    forest_distance: float = 200.0
    forest_lod_distance: float = 1500.0
    lod_look: bool = True
    flatten: bool = True
    building_atlas: bool = True
    rail_height: float = RAIL_ABOVE_BED_M
    kit: bool = True
    """The lived-in kit: poles, bins, yard clutter, mapped small things and fences
    (docs/spikes/33-lived-in-kit.md)."""
    # Night and ground, far land (docs/spikes/31-night-ground-ring.md)
    far_land: bool = True
    far_forest: bool = True
    ring_land_cover: bool = True
    """The ring's woods from map data (data source ``ring_land_cover``), inferred from
    the core where it is missing (docs/spikes/39-ring-land-cover.md)."""
    land_cover: bool = True
    """Unmapped woods in the core from the satellite land cover (data source
    ``land_cover``, ESA WorldCover 10 m), only where OpenStreetMap maps no land use
    (docs/spikes/55-map-data-sources.md). Off, or not downloaded: as before."""
    farmland: bool = True
    """Farmland by rule: field ground, fences, hedges, tree lines, orchards, farm tracks
    (docs/spikes/57-biomes-and-farmland.md), where the biome has a field table."""
    power_lines: bool = True
    """Power lines (docs/spikes/76-power-lines.md): the stock pylon at mapped towers and
    wires between the kit's poles and along the mapped lines (needs ``kit`` and
    ``textures``)."""
    biome: str = ""
    """The biome by name (``data/biomes/biomes.txt``); empty: from the climate class."""
    edge_thicket: bool = True
    """A dense strip of young trees inside the map edge where woods meet it
    (docs/spikes/39-ring-land-cover.md)."""
    night_colours: bool = True
    lights: bool = True
    plant_budget: bool = True
    procobj: bool = True
    # Map edge and water exits (docs/spikes/34-map-edges-and-water-exits.md)
    map_edge: bool = True
    """Roadblocks, fences, the invisible wall and apron, traffic paths cut short, the
    plugin's [edge] boundary."""
    water_exits: bool = True
    """Beaches where a swimmer would be trapped; the trap check."""
    # Road signs and real names (docs/spikes/35-road-signs-and-names.md)
    shop_names: bool = True
    """Generic local businesses show the place's own name from the map data."""
    matched_fronts: bool = True
    """Matched shops that are not picks keep a front and sign (no door)."""
    fuel_sign_names: bool = True
    """Fuel stations' pole signs show the station's own name and invented prices; off:
    the stock sign as it is (docs/spikes/75)."""
    sign_fronts: bool = True
    """Buildings set back from their street face their car park or drive for signs."""
    road_signs: bool = True
    """Stop, give way, one-way, no entry, dead end, railway and warning signs."""
    street_names: bool = True
    """Street name blades at junctions of named streets."""
    sign_text: bool = True
    """Direction and exit signs with stock road-sign text (2d effects)."""
    knock_over_signs: bool = True
    """Sign posts knock over like the stock sign poles (object.dat rows, docs/spikes/44)."""
    driving_side: Literal["right", "left"] = "right"
    """The side traffic drives on, for the whole map (owner's decision 16; PLAN BL-9e).
    Left: every two-way road's paths become two one-way chains, each on the left of its
    own direction (docs/spikes/82), and divided roads, road signs, street furniture,
    kerbside parking and bridge lamps take the left side."""
    lane_mirror: bool = False
    """Prototype (BL-9b, docs/research/left-hand-traffic.md): with ``driving_side`` left,
    the paths stay ordinary two-way roads and the runtime plugin mirrors the game's lanes
    to the left of the path line (``[traffic] mirror_lanes=1`` in saearth-map.ini), in
    place of the two one-way chains of docs/spikes/82. No effect on a right-hand map.
    Read from a recipe's settings as ``"lane_mirror": true``; not an app switch."""

    # Spike-only comparisons
    no_paths: bool = False
    mapped_widths: bool = False
    no_drape: bool = False
    road_section: Literal["level", "follow"] = "level"
    no_structures: bool = False
    no_guardrails: bool = False
    no_streetscape: bool = False
    no_banks: bool = False
    no_long_stairs: bool = False
    parked_ipl: bool = False
    unlinked: bool = False
    lod_far: bool = False
    lod_inset: float = 0.0
    no_lod: bool = False
    sign_test_names: bool = False

    def normalised(self) -> BuildOptions:
        """The options with the rules that tie them together applied. Idempotent."""
        facades = self.facades and self.buildings and self.textures
        changes: dict[str, Any] = {
            "airfield": self.airfield or self.parked,
            "facades": facades,
            "standins": self.standins and facades,
            "rail": self.rail and self.roads,
        }
        if self.lod_tiles:
            changes["lod_count"] = len(self.lod_tiles.split(","))
        return self.model_copy(update=changes)

    def notes(self) -> list[str]:
        """What ``normalised`` turns off, in words (for the build log)."""
        out = []
        if self.rail and not self.roads:
            out.append("rail: left out, it needs --roads (level crossings, road pins, path nodes)")
        return out

    def shop_services(self) -> set[str]:
        return {v for v in self.shops.split(",") if v}

    def to_json(self) -> dict[str, Any]:
        out = self.model_dump(mode="json")
        # Left out while off, so adding the prototype does not mark every built map's
        # switches as changed (``manifest.outdated`` compares this dict).
        for key in OMITTED_WHEN_OFF:
            if not out[key]:
                del out[key]
        return dict(sorted(out.items()))

    @property
    def right_hand(self) -> bool:
        """Traffic drives on the right (``driving_side``)."""
        return self.driving_side == "right"

    @classmethod
    def app_defaults(cls) -> BuildOptions:
        """The full map: the option set the Lock Haven test map is played with
        (docs/dev-setup.md, "the build the owner plays")."""
        return cls(
            ring_km=20.0,
            far_clip=22000.0,
            roads=True,
            water=True,
            buildings=True,
            props=True,
            surfaces=True,
            tree_lods=True,
            zones=True,
            parked=True,
            airfield=True,
            rail_freight_only=True,
            rail_boxcars=True,
            rail_max_speed=12.0,
            shops=",".join(TESTED_SHOPS),
            garages=True,
            safe_houses=True,
            lod_col=True,
            lod_tiles=standin_tiles(),
        ).normalised()

    @classmethod
    def from_recipe(cls, ring_km: float, settings: Mapping[str, Any] | None) -> BuildOptions:
        """The options of an app build: the app defaults with the recipe's map settings.

        ``recipe.ring_km`` sets the scenic ring; the far clip follows it (the ring's
        reach plus 2 km, at most 32000, the game's ceiling) unless ``far_clip_m`` is
        set. The plain settings keys, all optional (``APP_SWITCHES``):

            "forest": "dense" | "normal" | "sparse" | "off"   trees in mapped woods
            "shops": true | false            shop doors and Pay 'n' Spray garages
            "pickups": true | false          pickups, collectibles, jumps, hidden cars
            "parked_vehicles": true | false
            "trains": true | false
            "name_signs": true | false       name boards from the map data
            "untried_shops": true | false    shops in ``UNTRIED_SHOPS`` (none now)
            "land_cover": true | false       unmapped woods from satellite land cover
            "farmland": true | false         fields, fences, hedges by rule (spike 57)
            "power_lines": true | false      pylons and wires (spike 76)
            "biome": name                    the biome (data/biomes); default by climate
            "locale": name                   the locale (data/locales); default by country
            "building_preset": name          the building preset; default: the locale's
            "far_clip_m": number
            "driving_side": "right" | "left" traffic drives on that side (default right)
            "lane_mirror": true | false      prototype: left-hand lanes by the plugin (BL-9b)

        ``start_money``, ``weapon_tiers`` and ``streaming_memory_mb`` are read by the
        script and the plugin settings as before (``saearth.scm.settings``).
        """
        s = dict(settings or {})
        base = cls.app_defaults()
        far = s.get("far_clip_m")
        if far is None:
            far = min(ring_km * 1000.0 + 2000.0, 32000.0) if ring_km > 0 else 3000.0
        forest = s.get("forest", "normal")
        if forest not in FOREST_CHOICES:
            raise ValueError(f"forest must be one of {FOREST_CHOICES}, got {forest!r}")
        side = s.get("driving_side", "right")
        if side not in DRIVING_SIDES:
            raise ValueError(f"driving_side must be one of {DRIVING_SIDES}, got {side!r}")
        shops = _flag(s, "shops", True)
        shop_list = base.shops
        if _flag(s, "untried_shops", False):
            shop_list = ",".join([*base.shops.split(","), *UNTRIED_SHOPS])
        if "betting" in _side_jobs(s).split(","):
            # The stock horse-race betting needs its shop's door (docs/spikes/72).
            shop_list = ",".join([*shop_list.split(","), BETTING_SHOP])
        update: dict[str, Any] = {
            "ring_km": float(ring_km),
            "far_clip": float(far),
            "stands": forest != "off",
            "stand_spacing": FOREST_SPACING_M.get(forest),
            "shops": shop_list if shops else "",
            "garages": shops,
            "safe_houses": shops,
            "pickups": "all" if _flag(s, "pickups", True) else "none",
            "parked": _flag(s, "parked_vehicles", True),
            "rail": _flag(s, "trains", True),
            "no_signs": not _flag(s, "name_signs", True),
            "land_cover": _flag(s, "land_cover", True),
            "farmland": _flag(s, "farmland", True),
            "power_lines": _flag(s, "power_lines", True),
            "side_jobs": _side_jobs(s),
            "building_preset": str(s.get("building_preset", "") or ""),
            "driving_side": side,
            "lane_mirror": _flag(s, "lane_mirror", False),
        }
        if not update["parked"]:
            update["airfield"] = True  # the airfield surface stays; only the vehicles go
        return base.model_copy(update=update).normalised()


MAP_SETTINGS = (
    "ring_km",
    "far_clip",
    "roads",
    "water",
    "buildings",
    "buildings_source",
    "building_preset",
    "props",
    "stands",
    "stand_spacing",
    "zones",
    "parked",
    "airfield",
    "rail",
    "rail_freight_only",
    "rail_boxcars",
    "rail_max_speed",
    "shops",
    "garages",
    "shop_blips",
    "shop_globals",
    "pickups",
    "safe_houses",
    "garage_doors",
    "side_jobs",
    "start_money",
    "streaming_mb",
    "service_restarts",
    "no_business",
    "no_signs",
    "driving_side",
    "lane_mirror",
)
TUNING = (
    "surfaces",
    "tree_lods",
    "facades",
    "standins",
    "textures",
    "radar",
    "round_crowns",
    "stand_cards",
    "lod_distance",
    "lod_stride",
    "lod_sink",
    "skirts",
    "lod_col",
    "lod_tiles",
    "lod_count",
    "tiles_per_ipl",
    "tile_distance",
    "street_distance",
    "forest_distance",
    "forest_lod_distance",
    "lod_look",
    "flatten",
    "building_atlas",
    "rail_height",
    "kit",
    "far_land",
    "far_forest",
    "ring_land_cover",
    "land_cover",
    "farmland",
    "power_lines",
    "biome",
    "edge_thicket",
    "night_colours",
    "lights",
    "plant_budget",
    "procobj",
    "map_edge",
    "water_exits",
    "shop_names",
    "matched_fronts",
    "fuel_sign_names",
    "sign_fronts",
    "road_signs",
    "street_names",
    "sign_text",
    "knock_over_signs",
)
SPIKE_ONLY = (
    "no_paths",
    "mapped_widths",
    "no_drape",
    "road_section",
    "no_structures",
    "no_guardrails",
    "no_streetscape",
    "no_banks",
    "no_long_stairs",
    "parked_ipl",
    "unlinked",
    "lod_far",
    "lod_inset",
    "no_lod",
    "sign_test_names",
)
OMITTED_WHEN_OFF = ("lane_mirror",)
"""Options left out of ``to_json`` while false (prototypes added after maps were built)."""

APP_SWITCHES = (
    "forest",
    "shops",
    "pickups",
    "parked_vehicles",
    "trains",
    "name_signs",
    "driving_side",
)
"""The recipe settings the app shows, in this order (``from_recipe``)."""


def _side_jobs(settings: Mapping[str, Any]) -> str:
    """The recipe's ``side_jobs`` setting (comma-separated job names and ``missions``;
    off when missing). Not one of the app's switches: set through set_build_switches."""
    value = settings.get("side_jobs", "")
    if not isinstance(value, str):
        raise ValueError(f"side_jobs must be text, got {value!r}")
    from saearth.build.glue.sidejobs import wanted_jobs

    return ",".join(wanted_jobs(value))


def _flag(settings: Mapping[str, Any], key: str, default: bool) -> bool:
    value = settings.get(key, default)
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be true or false, got {value!r}")
    return value
