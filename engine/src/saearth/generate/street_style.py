"""The streetscape lines of a regional preset (``street ...``): which kinds of street
get sidewalks and how wide, kerb heights, the looks of walks, steps and kerbs, default
handrails, door walks, downtown paving and the default height of flood banks.

The regional preset (``data/presets/<name>.txt``) is shared with the building preset
(``building_preset``) and the bridge style (``bridges.parse_structure_style``); each
reads its own first word and skips the others. Forms (key=value pairs, all optional):

    street looks walk=<look> sidewalk=<look> kerb=<look> steps=<look> rail=<look>
                 bricks=<look> asphalt=<look> gravel=<look> dirt=<look>
    street surface <osm surface>=<role> ...      the look role of a mapped surface value
    street widths footway=<m> path=<m> cycleway=<m> pedestrian=<m> steps=<m> sidewalk=<m>
    street walk lift=<m> min_width=<m>
    street kind <kind> groups=a,b classes=a,b campus=yes|no
    street sidewalk <kind> <road groups a,b|any> width=<m> kerb=<m>
    street join gap=<m> max_width=<m>
    street fronts min=<n> share=<0..1>
    street paving kinds=a,b ring=<m>
    street steps riser=<m> tread=<m> ramp=<grade> rail_rise=<m> rail_height=<m>
                 rail_both=<m width> extend=<m>
    street doors width=<m> reach=<m> steps_from=<m> max_rise=<m> long_rise=<m> kinds=a,b
    street bank height=<m> crest=<m> slope=<run per rise> smooth=<m> clear=<m>
                above_high=<m>

Kinds of street are derived from the buildings that front a street (``street kind``
lines, first match wins; ``rural`` when no building fronts it). Road groups are those
of ``roadlook.GROUP_OF`` (motorway, main, minor, service, track).
"""

from __future__ import annotations

import math
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

ROLES = ("walk", "sidewalk", "kerb", "steps", "rail", "bricks", "asphalt", "gravel", "dirt")
"""Look roles; ``looks`` maps each to a look name of ``data/textures/stock-looks.txt``."""
UNPAVED_ROLES = frozenset({"gravel", "dirt"})
"""Roles that draw a walk as unpaved ground: every surface ``roadlook.is_unpaved`` counts
takes one of these (``look_role``), so a way a story course counts as trail is never
drawn paved."""


class StreetStyleError(ValueError):
    pass


@dataclass(frozen=True)
class KindRule:
    """A kind of street: fronted mostly by buildings of these land-use groups or
    classes (``campus``: or by buildings on a mapped campus)."""

    name: str
    groups: frozenset[str] = frozenset()
    classes: frozenset[str] = frozenset()
    campus: bool = False


@dataclass(frozen=True)
class SidewalkRule:
    kind: str
    groups: frozenset[str]
    """Road groups; empty means any."""
    width_m: float
    kerb_m: float


@dataclass(frozen=True)
class StreetStyle:
    looks: Mapping[str, str] = field(
        default_factory=lambda: {
            "walk": "walk_concrete",
            "sidewalk": "walk_slabs",
            "kerb": "kerb",
            "steps": "walk_concrete",
            "rail": "bridge_steel",
            "bricks": "walk_bricks",
            "asphalt": "tarmac_minor",
            "gravel": "track_gravel",
            "dirt": "track_dirt",
        }
    )
    surfaces: Mapping[str, str] = field(
        default_factory=lambda: {
            "concrete": "walk",
            "paving_stones": "bricks",
            "sett": "bricks",
            "brick": "bricks",
            "bricks": "bricks",
            "cobblestone": "bricks",
            "asphalt": "asphalt",
            "paved": "walk",
            "gravel": "gravel",
            "fine_gravel": "gravel",
            "compacted": "gravel",
            "dirt": "gravel",
            "ground": "gravel",
            "unpaved": "gravel",
            "earth": "dirt",
            "grass": "dirt",
            "mud": "dirt",
            "sand": "dirt",
        }
    )
    """``surface`` tag value -> look role; any other unpaved surface
    (``roadlook.UNPAVED_SURFACES``) takes ``dirt``, anything else ``walk``."""
    widths: Mapping[str, float] = field(
        default_factory=lambda: {
            "footway": 1.8,
            "path": 1.2,
            "cycleway": 2.0,
            "pedestrian": 4.0,
            "bridleway": 1.5,
            "steps": 1.8,
            "sidewalk": 1.6,
        }
    )
    """Drawn width of a pedestrian way without a ``width`` tag, by class (``sidewalk``
    for ``footway=sidewalk``)."""
    walk_lift_m: float = 0.06
    min_width_m: float = 1.0
    kinds: tuple[KindRule, ...] = (
        KindRule("campus", classes=frozenset({"university", "school"}), campus=True),
        KindRule("commercial", groups=frozenset({"commercial"})),
        KindRule("industrial", groups=frozenset({"industrial"})),
        KindRule("residential", groups=frozenset({"residential"})),
    )
    sidewalks: tuple[SidewalkRule, ...] = ()
    join_gap_m: float = 1.5
    """A mapped sidewalk whose inner edge is this close to the drawn kerb becomes the
    kerbed sidewalk (drawn from the kerb out to its outer edge)."""
    join_max_width_m: float = 5.0
    fronts_min: int = 2
    fronts_share: float = 0.5
    paving_kinds: frozenset[str] = frozenset({"commercial"})
    paving_ring_m: float = 12.5
    riser_m: float = 0.17
    tread_m: float = 0.30
    ramp_grade: float = 0.08
    """Walks steeper than this become steps."""
    rail_rise_m: float = 1.0
    """Steps that climb more than this get a handrail when the map says nothing."""
    rail_height_m: float = 0.9
    rail_both_m: float = 0.0
    """Steps at least this wide get a rail on both sides (0: always both sides)."""
    extend_m: float = 4.0
    """Steps may run on past their low end by up to this to reach the ground."""
    door_walk_m: float = 1.2
    door_reach_m: float = 30.0
    door_steps_from_m: float = 0.2
    door_max_rise_m: float = 1.5
    door_long_rise_m: float = 0.0
    """A door higher than ``door_max_rise_m`` over the ground gets a long stair down
    (with handrails, turning along the wall where there is no room straight out) up to
    this rise; 0 turns long stairs off (docs/spikes/26-businesses-and-signs.md)."""
    door_flight_rise_m: float = 3.0
    """Most rise of one straight run of a door stair (about one storey, the usual
    building-code limit between landings); a higher door gets a stair that switches
    back with landings in front of the building (docs/spikes/30)."""
    door_move_rise_m: float = 0.0
    """A door standing more than this over the ground in front of it is moved down the
    same wall to the ground (a door in the walk-out storey) instead of getting a stair;
    0 never moves doors (docs/spikes/30)."""
    """A door walk that would climb more than this to the street is left out; the door
    keeps the steps down to the ground."""
    door_kinds: frozenset[str] = frozenset({"residential", "commercial", "campus", "industrial"})
    bank_height_m: float = 3.0
    bank_crest_m: float = 4.0
    bank_slope: float = 2.5
    """Bank sides: metres out per metre down (1:2.5)."""
    bank_smooth_m: float = 60.0
    bank_clear_m: float = 2.0
    bank_above_high_m: float = 1.0
    """The crest stands at least this far over the higher side too."""
    """Banks stop this far beyond the edge of a road that crosses them (cut through)."""

    def look_role(self, surface: str | None) -> str:
        from saearth.generate.roadlook import UNPAVED_SURFACES

        value = (surface or "").lower()
        role = self.surfaces.get(value)
        if role is None:
            return "dirt" if value in UNPAVED_SURFACES else "walk"
        if value in UNPAVED_SURFACES and role not in UNPAVED_ROLES:
            # A preset may pick the unpaved look, never a paved one for an unpaved way.
            return "dirt"
        return role

    def walk_role(self, surface: str | None, lone_trail: bool) -> str:
        """The look role of a walk: by its surface tag (``look_role``), and ``dirt`` for a
        way with no surface tag that ``roadlook.lone_trail_ids`` draws as dirt (a path
        alone in the woods or the hills; the walks of a park or a campus stay paved)."""
        if lone_trail and not surface:
            return "dirt"
        return self.look_role(surface)

    def width_of(self, highway: str, subclass: str | None) -> float:
        if highway == "footway" and subclass == "sidewalk" and "sidewalk" in self.widths:
            return self.widths["sidewalk"]
        return self.widths.get(highway, self.widths.get("footway", 1.8))

    def sidewalk(self, kind: str, group: str) -> SidewalkRule | None:
        for rule in self.sidewalks:
            if rule.kind == kind and (not rule.groups or group in rule.groups):
                return rule
        return None


DEFAULT_STREET_STYLE = StreetStyle()

_FLOATS = {
    ("walk", "lift"): "walk_lift_m",
    ("walk", "min_width"): "min_width_m",
    ("join", "gap"): "join_gap_m",
    ("join", "max_width"): "join_max_width_m",
    ("fronts", "share"): "fronts_share",
    ("paving", "ring"): "paving_ring_m",
    ("steps", "riser"): "riser_m",
    ("steps", "tread"): "tread_m",
    ("steps", "ramp"): "ramp_grade",
    ("steps", "rail_rise"): "rail_rise_m",
    ("steps", "rail_height"): "rail_height_m",
    ("steps", "rail_both"): "rail_both_m",
    ("steps", "extend"): "extend_m",
    ("doors", "width"): "door_walk_m",
    ("doors", "reach"): "door_reach_m",
    ("doors", "steps_from"): "door_steps_from_m",
    ("doors", "max_rise"): "door_max_rise_m",
    ("doors", "long_rise"): "door_long_rise_m",
    ("doors", "flight_rise"): "door_flight_rise_m",
    ("doors", "move_rise"): "door_move_rise_m",
    ("bank", "height"): "bank_height_m",
    ("bank", "crest"): "bank_crest_m",
    ("bank", "slope"): "bank_slope",
    ("bank", "smooth"): "bank_smooth_m",
    ("bank", "clear"): "bank_clear_m",
    ("bank", "above_high"): "bank_above_high_m",
}
_SETS = {("paving", "kinds"): "paving_kinds", ("doors", "kinds"): "door_kinds"}


def _num(value: str, at: str) -> float:
    try:
        out = float(value)
    except ValueError as err:
        raise StreetStyleError(f"{at}: {value!r} is not a number") from err
    if not math.isfinite(out) or out < 0:
        raise StreetStyleError(f"{at}: {value!r} must be a number >= 0")
    return out


def _pairs(words: Sequence[str], at: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for word in words:
        key, sep, value = word.partition("=")
        if not sep or not key or not value:
            raise StreetStyleError(f"{at}: expected key=value, got {word!r}")
        if key in out:
            raise StreetStyleError(f"{at}: {key} given twice")
        out[key] = value
    return out


def _set(value: str) -> frozenset[str]:
    return frozenset(v for v in value.split(",") if v and v != "any")


def parse_street_style(
    text: str, where: str = "preset", base: StreetStyle = DEFAULT_STREET_STYLE
) -> StreetStyle:
    """The ``street`` lines of a regional preset over ``base`` (see the module notes).
    Other lines are left to their own parsers."""
    looks = dict(base.looks)
    surfaces = dict(base.surfaces)
    widths = dict(base.widths)
    kinds: list[KindRule] | None = None
    sidewalks: list[SidewalkRule] = []
    values: dict[str, object] = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        at = f"{where}:{number}"
        try:
            words = shlex.split(line)
        except ValueError as err:
            raise StreetStyleError(f"{at}: {err}") from err
        if words[0] != "street":
            continue
        if len(words) < 2:
            raise StreetStyleError(f"{at}: street needs an entry")
        entry, rest = words[1], words[2:]
        if entry == "kind":
            if not rest:
                raise StreetStyleError(f"{at}: street kind needs a name")
            pairs = _pairs(rest[1:], at)
            unknown = set(pairs) - {"groups", "classes", "campus"}
            if unknown:
                raise StreetStyleError(f"{at}: unknown street kind keys {sorted(unknown)}")
            campus = pairs.get("campus", "no")
            if campus not in ("yes", "no"):
                raise StreetStyleError(f"{at}: campus must be yes or no")
            kinds = [] if kinds is None else kinds
            kinds.append(
                KindRule(
                    rest[0],
                    _set(pairs.get("groups", "")),
                    _set(pairs.get("classes", "")),
                    campus == "yes",
                )
            )
            continue
        if entry == "sidewalk":
            if len(rest) < 2:
                raise StreetStyleError(f"{at}: street sidewalk takes a kind and road groups")
            pairs = _pairs(rest[2:], at)
            unknown = set(pairs) - {"width", "kerb"}
            if unknown:
                raise StreetStyleError(f"{at}: unknown street sidewalk keys {sorted(unknown)}")
            sidewalks.append(
                SidewalkRule(
                    rest[0],
                    _set(rest[1]),
                    _num(pairs.get("width", "0"), at),
                    _num(pairs.get("kerb", "0.12"), at),
                )
            )
            continue
        pairs = _pairs(rest, at)
        if entry == "looks":
            for role, look in pairs.items():
                if role not in ROLES:
                    raise StreetStyleError(f"{at}: unknown look role {role!r}")
                looks[role] = look
        elif entry == "surface":
            for value, role in pairs.items():
                if role not in ROLES:
                    raise StreetStyleError(f"{at}: unknown look role {role!r}")
                surfaces[value] = role
        elif entry == "widths":
            for cls, value in pairs.items():
                widths[cls] = _num(value, at)
        elif entry == "fronts" and "min" in pairs:
            values["fronts_min"] = int(_num(pairs.pop("min"), at))
            for key, value in pairs.items():
                if (entry, key) not in _FLOATS:
                    raise StreetStyleError(f"{at}: unknown street {entry} key {key!r}")
                values[_FLOATS[(entry, key)]] = _num(value, at)
        elif entry in {e for e, _ in _FLOATS} | {e for e, _ in _SETS}:
            for key, value in pairs.items():
                if (entry, key) in _FLOATS:
                    values[_FLOATS[(entry, key)]] = _num(value, at)
                elif (entry, key) in _SETS:
                    values[_SETS[(entry, key)]] = _set(value)
                else:
                    raise StreetStyleError(f"{at}: unknown street {entry} key {key!r}")
        else:
            raise StreetStyleError(f"{at}: unknown street entry {entry!r}")
    return replace(
        base,
        looks=looks,
        surfaces=surfaces,
        widths=widths,
        kinds=tuple(kinds) if kinds is not None else base.kinds,
        sidewalks=tuple(sidewalks) if sidewalks else base.sidewalks,
        **values,  # type: ignore[arg-type]
    )


def load_street_style(name: str, directory: Path | None = None) -> StreetStyle:
    """The ``street`` lines of the regional preset ``<directory>/<name>.txt`` (the
    building preset's file; ``building_preset.default_presets_dir`` by default)."""
    from saearth.generate.building_preset import DEFAULT_PRESET, default_presets_dir

    path = Path(name or DEFAULT_PRESET)
    if not path.suffix:
        root = directory or default_presets_dir()
        if root is None:
            raise StreetStyleError("no presets directory found")
        path = root / f"{path.name}.txt"
    return parse_street_style(path.read_text(encoding="utf-8"), path.name)
