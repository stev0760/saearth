"""The forest lines of a regional preset (``forest ...``): which kinds of tree a wood is
filled with, how densely, how the edge frays, what keeps trees away, how big the trees
are and how they are built from stock textures. Another biome is another table.

The regional preset (``data/presets/<name>.txt``) is shared with the building preset,
the bridge style and the street style; each reads its own first word and skips the
others. Forms (key=value pairs; ranges as ``lo-hi``; several ``stand``, ``clear`` or
``collide`` lines add up, a later value winning):

    forest kind <name> type=broadleaf|conifer leaf=<look> bark=<look>
                height=<m-m> crown=<share> spread=<share> lift=<deg> trunk=<m>
                form=branch|clump
    forest mix <leaf_type> <kind>=<weight> ...       broadleaved, needleleaved, mixed
    forest default <leaf_type>                       the mix of a wood with no leaf_type
    forest zone above=<m> kinds=<kind>:<weight>,... [blend=<m>]
                the trees where the ground stands at least <m> over the sea (the
                highest zone that holds wins; under every zone a wood's own mix),
                the line wandering <m> blend up and down from tree to tree: the
                vegetation belts of a mountain (docs/spikes/100). A wood mapped
                with a leaf type takes only the zone's kinds of that type
    forest zones latitude=<deg> lapse=<m>
                the zone heights hold at <deg> of latitude (north or south); each
                degree nearer a pole lowers every zone by <m> metres and each degree
                nearer the equator raises it, as the tree line falls with latitude
                (``ForestStyle.at_latitude``). Without the line the heights hold
                everywhere
    forest stand spacing=<m> jitter=<0..1> edge=<m> edge_keep=<0..1> ragged=<m>
                 steep=<deg> steep_keep=<0..1> rock_keep=<0..1> scale=<lo-hi>
                 lean=<deg> variants=<n> cards=<n>
    forest area <kind> density=<share> scale=<share>  mapped areas that get stands
    forest clear road=<m> path=<m> building=<m> water=<m> prop=<m>
    forest collide half=<m> height=<m> reach=<m|all>
    forest edge spacing=<m> start=<m> depth=<m> keep=<0..1> taper=<m> clear=<m>
                scale=<lo-hi> kinds=<kind>:<weight>,...    the thicket at the map edge

Looks are names of ``data/textures/stock-looks.txt`` (names only, rule 1). ``crown``
is the share of the height the leaves cover (from the top down), ``spread`` the crown
radius as a share of the height, ``lift`` the angle of the branch cards above the
horizontal (stock elms lift theirs about 50 degrees, pines about 15, spruces droop
about 20 below: measured on the user's files, docs/spikes/24-forest-stands.md).
"""

from __future__ import annotations

import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field, replace

TREE_TYPES = ("broadleaf", "conifer")
ZONE_BLEND_M = 60.0
"""Own choice: how far a vegetation belt's lower line wanders up and down from tree to
tree, so the change from one belt to the next is a ragged band, not a contour."""
LEAF_TYPES = ("broadleaved", "needleleaved", "mixed")
FORMS = ("branch", "clump")


class ForestStyleError(ValueError):
    pass


@dataclass(frozen=True)
class TreeKind:
    name: str
    type: str
    leaf: str
    """Look of the branch cards."""
    bark: str
    """Look of the trunk."""
    height_m: tuple[float, float] = (14.0, 22.0)
    crown: float = 0.6
    spread: float = 0.35
    lift_deg: float = 40.0
    trunk_m: float = 0.3
    """Trunk radius at the foot."""
    form: str = "branch"
    """``branch``: the leaf look is a branch sprite (stem on its left edge), cards run
    out from the trunk; ``clump``: the leaf look is a whole leaf mass, cards stand round
    the crown facing out."""


@dataclass(frozen=True)
class StandRule:
    spacing_m: float = 6.0
    """Mean distance between trees inside a wood."""
    jitter: float = 0.9
    edge_m: float = 20.0
    """Depth over which the edge thins (keep rises from ``edge_keep`` to 1)."""
    edge_keep: float = 0.45
    ragged_m: float = 10.0
    """How far the thinned edge wanders in and out along the wood's outline."""
    steep_deg: float = 32.0
    steep_keep: float = 0.5
    rock_keep: float = 0.25
    scale: tuple[float, float] = (0.8, 1.15)
    lean_deg: float = 4.0
    variants: int = 4
    """Shapes per kind (seeded)."""
    cards: int = 6
    """Branch cards per tree (each 4 vertices); the trunk adds 6 vertices."""


@dataclass(frozen=True)
class AreaRule:
    density: float = 1.0
    scale: float = 1.0


@dataclass(frozen=True)
class Clearance:
    road_m: float = 2.5
    """Trunk to carriageway edge."""
    path_m: float = 1.5
    building_m: float = 3.0
    water_m: float = 2.0
    prop_m: float = 3.0
    """Trunk to a placed stock tree or piece of street furniture."""


@dataclass(frozen=True)
class Collide:
    half_m: float = 0.3
    """Half width of a trunk's box (stock tree boxes: 0.2 to 0.4 m)."""
    height_m: float = 6.0
    reach_m: float | None = None
    """Only trunks within this distance of a road or path collide; None: all."""


@dataclass(frozen=True)
class EdgeThicket:
    """The thicket inside the map edge where woods meet it (``saearth.generate.thicket``):
    young trees at ``spacing_m``, in a strip from ``start_m`` inside the edge (past the
    edge fence and its keep-out) ``depth_m`` deep."""

    spacing_m: float = 2.5
    start_m: float = 10.0
    depth_m: float = 16.0
    keep: float = 0.9
    taper_m: float = 25.0
    """The strip thins out over this length at the ends of a wooded stretch of edge."""
    clear_m: float = 1.2
    """Trunk to the nearest stand tree."""
    scale: tuple[float, float] = (0.3, 0.5)
    """Young trees: their kind's size times this, so the leaves reach down to eye
    height."""
    kinds: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True)
class ForestZone:
    """A vegetation belt (``forest zone`` line): the kinds of the woods from
    ``above_m`` over the sea up (``stands.plan_stands``)."""

    above_m: float
    kinds: tuple[tuple[str, float], ...]
    blend_m: float = ZONE_BLEND_M


@dataclass(frozen=True)
class ForestStyle:
    kinds: Mapping[str, TreeKind] = field(default_factory=dict)
    mixes: Mapping[str, tuple[tuple[str, float], ...]] = field(default_factory=dict)
    default: str = "mixed"
    stand: StandRule = field(default_factory=StandRule)
    areas: Mapping[str, AreaRule] = field(default_factory=lambda: {"wood": AreaRule()})
    clear: Clearance = field(default_factory=Clearance)
    collide: Collide = field(default_factory=Collide)
    edge: EdgeThicket | None = None
    """The edge thicket (``forest edge`` line); None: no thicket."""
    zones: tuple[ForestZone, ...] = ()
    """Vegetation belts by height over the sea, lowest first (``forest zone``)."""
    zone_latitude: float | None = None
    """The latitude the zone heights hold at (``forest zones``); None: everywhere."""
    zone_lapse_m: float = 0.0
    """Metres the zones fall per degree of latitude nearer a pole (``forest zones``)."""

    def at_latitude(self, latitude: float) -> ForestStyle:
        """The style with its zone heights for a map at ``latitude`` (degrees, north or
        south): each zone moves down by ``zone_lapse_m`` per degree the map lies nearer a
        pole than ``zone_latitude``, and up per degree nearer the equator. The same
        style when it has no ``forest zones`` line or no zones."""
        if self.zone_latitude is None or not self.zones:
            return self
        shift = self.zone_lapse_m * (abs(latitude) - abs(self.zone_latitude))
        zones = tuple(replace(z, above_m=z.above_m - shift) for z in self.zones)
        return replace(self, zones=zones, zone_latitude=None, zone_lapse_m=0.0)

    def mix(self, leaf_type: str | None) -> tuple[tuple[str, float], ...]:
        """The kinds and weights for a wood's ``leaf_type`` (the default when silent or
        unknown)."""
        if leaf_type is not None and leaf_type in self.mixes:
            return self.mixes[leaf_type]
        return self.mixes.get(self.default, ())

    def looks(self) -> set[str]:
        return {k.leaf for k in self.kinds.values()} | {k.bark for k in self.kinds.values()}


def _float(text: str, where: str, what: str) -> float:
    try:
        return float(text)
    except ValueError:
        raise ForestStyleError(f"{where}: {what} must be a number, got {text!r}") from None


def _range(text: str, where: str, what: str) -> tuple[float, float]:
    if "-" in text[1:]:
        lo, hi = text.split("-", 1) if not text.startswith("-") else (text, text)
        a, b = _float(lo, where, what), _float(hi, where, what)
    else:
        a = b = _float(text, where, what)
    if a > b:
        raise ForestStyleError(f"{where}: {what} range {text!r} runs backwards")
    return a, b


def _share(text: str, where: str, what: str) -> float:
    v = _float(text, where, what)
    if not 0.0 <= v <= 1.0:
        raise ForestStyleError(f"{where}: {what} must be 0..1, got {v}")
    return v


def _fields(rest: list[str], where: str, allowed: set[str]) -> dict[str, str]:
    out = {}
    for item in rest:
        if "=" not in item:
            raise ForestStyleError(f"{where}: expected key=value, got {item!r}")
        key, value = item.split("=", 1)
        if key not in allowed:
            raise ForestStyleError(f"{where}: unknown key {key!r} (allowed: {sorted(allowed)})")
        out[key] = value
    return out


def parse_forest_style(text: str, where: str = "preset") -> ForestStyle:
    """The ``forest`` lines of a preset text; other lines are skipped. A preset with no
    forest lines gives the defaults with no kinds (no stands)."""
    kinds: dict[str, TreeKind] = {}
    mixes: dict[str, tuple[tuple[str, float], ...]] = {}
    default = "mixed"
    stand = StandRule()
    areas: dict[str, AreaRule] = {}
    clear = Clearance()
    collide = Collide()
    edge: EdgeThicket | None = None
    zones: list[ForestZone] = []
    zone_latitude: float | None = None
    zone_lapse = 0.0
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        words = shlex.split(line)
        if words[0] != "forest":
            continue
        at = f"{where}:{number}"
        if len(words) < 2:
            raise ForestStyleError(f"{at}: forest line without a form")
        form, rest = words[1], words[2:]
        if form == "kind":
            if not rest:
                raise ForestStyleError(f"{at}: forest kind needs a name")
            name = rest[0]
            f = _fields(
                rest[1:],
                at,
                {"type", "leaf", "bark", "height", "crown", "spread", "lift", "trunk", "form"},
            )
            for need in ("type", "leaf", "bark"):
                if need not in f:
                    raise ForestStyleError(f"{at}: forest kind {name} needs {need}=")
            if f["type"] not in TREE_TYPES:
                raise ForestStyleError(f"{at}: type must be one of {TREE_TYPES}")
            base = TreeKind(name, f["type"], f["leaf"], f["bark"])
            kinds[name] = TreeKind(
                name,
                f["type"],
                f["leaf"],
                f["bark"],
                _range(f["height"], at, "height") if "height" in f else base.height_m,
                _share(f["crown"], at, "crown") if "crown" in f else base.crown,
                _share(f["spread"], at, "spread") if "spread" in f else base.spread,
                _float(f["lift"], at, "lift") if "lift" in f else base.lift_deg,
                _float(f["trunk"], at, "trunk") if "trunk" in f else base.trunk_m,
                f.get("form", base.form),
            )
            if kinds[name].form not in FORMS:
                raise ForestStyleError(f"{at}: form must be one of {FORMS}")
            if kinds[name].height_m[0] <= 0 or kinds[name].trunk_m <= 0:
                raise ForestStyleError(f"{at}: height and trunk must be positive")
        elif form == "mix":
            if not rest or rest[0] not in LEAF_TYPES:
                raise ForestStyleError(f"{at}: forest mix needs a leaf type of {LEAF_TYPES}")
            pairs = []
            for item in rest[1:]:
                if "=" not in item:
                    raise ForestStyleError(f"{at}: expected kind=weight, got {item!r}")
                k, w = item.split("=", 1)
                weight = _float(w, at, f"weight of {k}")
                if weight < 0:
                    raise ForestStyleError(f"{at}: weight of {k} must not be negative")
                pairs.append((k, weight))
            if not pairs or sum(w for _, w in pairs) <= 0:
                raise ForestStyleError(f"{at}: forest mix {rest[0]} needs a positive weight")
            mixes[rest[0]] = tuple(pairs)
        elif form == "zone":
            f = _fields(rest, at, {"above", "kinds", "blend"})
            if "above" not in f or "kinds" not in f:
                raise ForestStyleError(f"{at}: forest zone needs above= and kinds=")
            zone_kinds: list[tuple[str, float]] = []
            for item in f["kinds"].split(","):
                k, _, w = item.partition(":")
                weight = _float(w or "1", at, f"weight of {k}")
                if weight < 0:
                    raise ForestStyleError(f"{at}: weight of {k} must not be negative")
                zone_kinds.append((k, weight))
            if sum(w for _, w in zone_kinds) <= 0:
                raise ForestStyleError(f"{at}: forest zone needs a positive weight")
            blend = _float(f["blend"], at, "blend") if "blend" in f else ZONE_BLEND_M
            if blend < 0:
                raise ForestStyleError(f"{at}: blend must not be negative")
            zones.append(ForestZone(_float(f["above"], at, "above"), tuple(zone_kinds), blend))
        elif form == "zones":
            f = _fields(rest, at, {"latitude", "lapse"})
            if "latitude" not in f or "lapse" not in f:
                raise ForestStyleError(f"{at}: forest zones needs latitude= and lapse=")
            zone_latitude = _float(f["latitude"], at, "latitude")
            if not -90.0 <= zone_latitude <= 90.0:
                raise ForestStyleError(f"{at}: latitude must be -90..90")
            zone_lapse = _float(f["lapse"], at, "lapse")
            if zone_lapse < 0:
                raise ForestStyleError(f"{at}: lapse must not be negative")
        elif form == "default":
            if len(rest) != 1 or rest[0] not in LEAF_TYPES:
                raise ForestStyleError(f"{at}: forest default needs one of {LEAF_TYPES}")
            default = rest[0]
        elif form == "stand":
            f = _fields(
                rest,
                at,
                {
                    "spacing",
                    "jitter",
                    "edge",
                    "edge_keep",
                    "ragged",
                    "steep",
                    "steep_keep",
                    "rock_keep",
                    "scale",
                    "lean",
                    "variants",
                    "cards",
                },
            )
            s = stand  # several stand lines add up
            stand = StandRule(
                _float(f["spacing"], at, "spacing") if "spacing" in f else s.spacing_m,
                _share(f["jitter"], at, "jitter") if "jitter" in f else s.jitter,
                _float(f["edge"], at, "edge") if "edge" in f else s.edge_m,
                _share(f["edge_keep"], at, "edge_keep") if "edge_keep" in f else s.edge_keep,
                _float(f["ragged"], at, "ragged") if "ragged" in f else s.ragged_m,
                _float(f["steep"], at, "steep") if "steep" in f else s.steep_deg,
                _share(f["steep_keep"], at, "steep_keep") if "steep_keep" in f else s.steep_keep,
                _share(f["rock_keep"], at, "rock_keep") if "rock_keep" in f else s.rock_keep,
                _range(f["scale"], at, "scale") if "scale" in f else s.scale,
                _float(f["lean"], at, "lean") if "lean" in f else s.lean_deg,
                int(_float(f["variants"], at, "variants")) if "variants" in f else s.variants,
                int(_float(f["cards"], at, "cards")) if "cards" in f else s.cards,
            )
            if stand.spacing_m < 1.0 or stand.variants < 1 or stand.cards < 1:
                raise ForestStyleError(f"{at}: spacing >= 1 m, variants and cards >= 1")
        elif form == "area":
            if not rest:
                raise ForestStyleError(f"{at}: forest area needs a mapped kind")
            f = _fields(rest[1:], at, {"density", "scale"})
            areas[rest[0]] = AreaRule(
                _share(f["density"], at, "density") if "density" in f else 1.0,
                _float(f["scale"], at, "scale") if "scale" in f else 1.0,
            )
        elif form == "clear":
            f = _fields(rest, at, {"road", "path", "building", "water", "prop"})
            c = clear
            clear = Clearance(
                *(
                    _float(f[k], at, k) if k in f else getattr(c, f"{k}_m")
                    for k in ("road", "path", "building", "water", "prop")
                )
            )
        elif form == "collide":
            f = _fields(rest, at, {"half", "height", "reach"})
            c0 = collide
            reach = f.get("reach")
            collide = Collide(
                _float(f["half"], at, "half") if "half" in f else c0.half_m,
                _float(f["height"], at, "height") if "height" in f else c0.height_m,
                None if reach in (None, "all") else _float(str(reach), at, "reach"),
            )
        elif form == "edge":
            f = _fields(
                rest,
                at,
                {"spacing", "start", "depth", "keep", "taper", "clear", "scale", "kinds"},
            )
            e0 = edge or EdgeThicket()
            edge_kinds: tuple[tuple[str, float], ...] = e0.kinds
            if "kinds" in f:
                parsed: list[tuple[str, float]] = []
                for item in f["kinds"].split(","):
                    k, _, w = item.partition(":")
                    weight = _float(w or "1", at, f"weight of {k}")
                    if weight < 0:
                        raise ForestStyleError(f"{at}: weight of {k} must not be negative")
                    parsed.append((k, weight))
                edge_kinds = tuple(parsed)
            edge = EdgeThicket(
                _float(f["spacing"], at, "spacing") if "spacing" in f else e0.spacing_m,
                _float(f["start"], at, "start") if "start" in f else e0.start_m,
                _float(f["depth"], at, "depth") if "depth" in f else e0.depth_m,
                _share(f["keep"], at, "keep") if "keep" in f else e0.keep,
                _float(f["taper"], at, "taper") if "taper" in f else e0.taper_m,
                _float(f["clear"], at, "clear") if "clear" in f else e0.clear_m,
                _range(f["scale"], at, "scale") if "scale" in f else e0.scale,
                edge_kinds,
            )
            if edge.spacing_m < 1.0 or edge.depth_m <= 0 or edge.start_m < 0:
                raise ForestStyleError(f"{at}: edge spacing >= 1 m, depth > 0, start >= 0")
        else:
            raise ForestStyleError(f"{at}: unknown forest form {form!r}")
    for leaf, kind_weights in mixes.items():
        for k, _ in kind_weights:
            if k not in kinds:
                raise ForestStyleError(f"{where}: forest mix {leaf} names unknown kind {k!r}")
    if edge is not None:
        for k, _ in edge.kinds:
            if k not in kinds:
                raise ForestStyleError(f"{where}: forest edge names unknown kind {k!r}")
    for zone in zones:
        for k, _ in zone.kinds:
            if k not in kinds:
                raise ForestStyleError(f"{where}: forest zone names unknown kind {k!r}")
    if len({z.above_m for z in zones}) != len(zones):
        raise ForestStyleError(f"{where}: two forest zones start at the same height")
    if zone_latitude is not None and not zones:
        raise ForestStyleError(f"{where}: forest zones without a forest zone line")
    if kinds and default not in mixes:
        raise ForestStyleError(f"{where}: no forest mix for the default {default!r}")
    return ForestStyle(
        kinds=kinds,
        mixes=mixes,
        default=default,
        stand=stand,
        areas=areas or {"wood": AreaRule()},
        clear=clear,
        collide=collide,
        edge=edge,
        zones=tuple(sorted(zones, key=lambda z: z.above_m)),
        zone_latitude=zone_latitude,
        zone_lapse_m=zone_lapse,
    )
