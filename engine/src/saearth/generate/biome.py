"""Biomes: the regional base look of a map, as one small table (``data/biomes/biomes.txt``).

A map gets one biome from its climate class, the Koeppen-Geiger class that already
picks its weather (``saearth.model.weather.koppen_class``); a recipe may name one
(``"biome"`` setting). A biome may hand a map of its classes to another biome when the
map's land cover is wooded (``wooded=<share>:<biome>``): the wet coasts of a dry-summer
class (Csb on the Pacific Northwest coast) keep the temperate look, told apart by the
share of trees on the core's open land (``landcover.LandCoverLayer.open_share``). The
biome says:

- the default open ground and the lawn round buildings (look and SA surface), when
  they differ from the stock tables (``ground`` lines);
- the tree mix of a wood that names no leaf type, on top of the regional preset's
  ``forest`` table (``woods``);
- what farmland looks like (``field``), what borders a field (``bound``), the field-edge
  and orchard trees (``trees``) and the field layout numbers (``fields``), read by
  ``saearth.generate.farmland``;
- the building preset it is meant for (``preset``; information only for now).

The file format is in the file's own header. Names only (rule 1): looks are names of
``data/textures/stock-looks.txt``, surfaces names of the stock ``surfinfo.dat`` (resolved
against the user's install at build time, ``surface_overrides``), tree kinds names of the
preset's ``forest kind`` lines. The module holds no biome name and no place; every
choice is in the file. Pure: same text, same result.
"""

from __future__ import annotations

import dataclasses
import os
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from saearth.generate.groundlook import GROUND_LOOK
from saearth.generate.surfaces import FIELD_SLOTS, Surface

__all__ = [
    "FIELD_USES",
    "Biome",
    "BiomeError",
    "BiomeTable",
    "Bound",
    "FieldRules",
    "LookChoice",
    "TreeRule",
    "default_biomes_file",
    "load_biomes",
    "parse_biomes",
    "preset_ground",
    "surface_overrides",
]

ENV_BIOMES_FILE = "SAEARTH_BIOMES_FILE"
FIELD_USES = ("crop", "pasture", "meadow", "orchard")
GROUND_KEYS: Mapping[str, Surface] = {
    "open": Surface.FIELD,
    "lawn": Surface.URBAN_GRASS,
    "rock": Surface.ROCK,
    "scrub": Surface.SCRUB,
}
COVER_CLASSES = ("bare", "shrub", "grassland", "cropland", "wetland")
"""Land-cover classes a ``cover`` line may give a ground look (``landcover.Cover``
names, lower case)."""


class BiomeError(ValueError):
    pass


@dataclass(frozen=True)
class LookChoice:
    look: str
    surface: str
    """SA surface name (``surfinfo.dat``)."""
    weight: float = 1.0


@dataclass(frozen=True)
class Bound:
    """What borders a field of one use, as shares of its sides."""

    fence: float = 0.0
    hedge: float = 0.0
    trees: float = 0.0
    fence_look: str = "rails"
    """Look role of the kit's ``fences`` line (``kit fences rails=<look>``)."""
    height_m: float = 1.2


@dataclass(frozen=True)
class TreeRule:
    kinds: tuple[tuple[str, float], ...]
    spacing_m: float = 5.0
    scale: tuple[float, float] = (0.35, 0.8)
    jitter: float = 0.5
    offset_m: float = 1.5
    """Hedgerow: how far inside the field the line runs."""
    row_m: float = 6.0
    """Orchard: distance between rows."""
    inset_m: float = 4.0
    """Orchard: rows keep this far inside the outline."""


@dataclass(frozen=True)
class FieldRules:
    min_m2: float = 4000.0
    max_m2: float = 160000.0
    simplify_m: float = 6.0
    cut_m: float = 4.0
    clear_m: float = 3.0
    wood_clear_m: float = 12.0
    pasture_min_m2: float = 20000.0
    pasture_clear_m: float = 40.0
    near_m: float = 40.0
    track_share: float = 0.6
    land_cover: bool = True
    """Fields from the land-cover layer too; ``no``: mapped fields only (an arid place
    farms only where it irrigates, and the map data shows those)."""
    yards: float = 12.0
    """At most this many farmyards added round farm buildings for parked farm vehicles."""


@dataclass(frozen=True)
class Biome:
    name: str
    climates: tuple[str, ...] = ()
    default: bool = False
    preset: str = ""
    tested: bool = True
    wooded_share: float | None = None
    """A map of this biome's classes whose open land is at least this share trees takes
    ``wooded_biome`` instead (None: no such rule)."""
    wooded_biome: str = ""
    ground: Mapping[str, tuple[str, str]] = field(default_factory=dict)
    """``open`` / ``lawn`` -> (look, SA surface name)."""
    woods_mix: str | None = None
    woods_scrub: bool = True
    """Whether mapped and land-cover scrub gets stand trees (the preset's ``forest area
    scrub``); a desert's shrubland is not a young wood."""
    cover: Mapping[str, tuple[LookChoice, ...]] = field(default_factory=dict)
    """Land-cover class -> ground looks of open ground that no OSM area maps."""
    fields: Mapping[str, tuple[LookChoice, ...]] = field(default_factory=dict)
    bounds: Mapping[str, Bound] = field(default_factory=dict)
    trees: Mapping[str, TreeRule] = field(default_factory=dict)
    rules: FieldRules = field(default_factory=FieldRules)

    @property
    def farmland(self) -> bool:
        """Whether this biome has farmland rules (a field table)."""
        return bool(self.fields)

    def slots(self) -> tuple[tuple[str, str], ...]:
        """The distinct (look, surface) pairs of the field table in file order: slot k is
        ``FIELD_SLOTS[k]``."""
        out: list[tuple[str, str]] = []
        groups = [self.fields.get(u, ()) for u in FIELD_USES]
        groups += [self.cover.get(c, ()) for c in COVER_CLASSES]
        for choices in groups:
            for c in choices:
                pair = (c.look, c.surface)
                if pair not in out:
                    out.append(pair)
        return tuple(out)

    def slot_code(self, use: str, index: int) -> int:
        """The ``Surface`` code of choice ``index`` of a use's looks."""
        c = self.fields[use][index]
        return int(FIELD_SLOTS[self.slots().index((c.look, c.surface))])

    def cover_codes(self, cls: str) -> tuple[tuple[int, float], ...]:
        """(``Surface`` code, weight) of a land-cover class's ground looks."""
        slots = self.slots()
        return tuple(
            (int(FIELD_SLOTS[slots.index((c.look, c.surface))]), c.weight)
            for c in self.cover.get(cls, ())
        )

    def with_ground(self, ground: Mapping[str, tuple[str, str]]) -> Biome:
        """This biome with the given ground looks in place of its own (``preset_ground``);
        itself when there are none."""
        if not ground:
            return self
        return replace(self, ground={**self.ground, **ground})

    def ground_look_table(self, fields: bool = True) -> dict[Surface, str]:
        """``groundlook.GROUND_LOOK`` with this biome's ground looks and (``fields``) its
        field looks: the table the texturing stage draws with. Without ground and field
        lines it equals the stock table."""
        out = dict(GROUND_LOOK)
        for key, (look, _surface) in sorted(self.ground.items()):
            out[GROUND_KEYS[key]] = look
        if fields:
            for k, (look, _surface) in enumerate(self.slots()):
                out[FIELD_SLOTS[k]] = look
        return out

    def surface_names(self) -> dict[Surface, str]:
        """``Surface`` -> SA surface name, for the classes this biome sets."""
        out: dict[Surface, str] = {}
        for key, (_look, surface) in sorted(self.ground.items()):
            out[GROUND_KEYS[key]] = surface
        for k, (_look, surface) in enumerate(self.slots()):
            out[FIELD_SLOTS[k]] = surface
        return out

    def looks(self) -> set[str]:
        return set(self.ground_look_table().values())


@dataclass(frozen=True)
class BiomeTable:
    biomes: Mapping[str, Biome]

    def named(self, name: str) -> Biome:
        if name not in self.biomes:
            raise BiomeError(f"no biome {name!r} (known: {', '.join(sorted(self.biomes))})")
        return self.biomes[name]

    def default(self) -> Biome:
        found = [b for b in self.biomes.values() if b.default]
        if len(found) != 1:
            raise BiomeError("the biome table needs exactly one biome with climates=default")
        return found[0]

    def for_climate(self, koppen: str | None) -> Biome:
        """The biome of a Koeppen-Geiger class (``None``: no class known): the biome that
        names the class, else the default biome. A biome with a ``wooded`` rule is
        returned as it is; ``for_cover`` applies the rule."""
        if koppen:
            for b in sorted(self.biomes.values(), key=lambda b: b.name):
                if koppen in b.climates:
                    return b
        return self.default()

    def for_cover(self, biome: Biome, wooded: float | None) -> Biome:
        """The biome a map takes after the ``wooded`` rule of its climate's biome.
        ``wooded`` is the share of trees on the core's open land (None: no land cover to
        tell). At or above the rule's share, or with no land cover, the rule's other
        biome (the look such maps had before the rule); else the biome itself. A biome
        without the rule is returned as it is."""
        if biome.wooded_share is None:
            return biome
        if wooded is None or wooded >= biome.wooded_share:
            return self.named(biome.wooded_biome)
        return biome


def preset_ground(text: str, where: str = "preset") -> dict[str, tuple[str, str]]:
    """The ground looks a regional building preset sets (``data/presets/``): its lines

        ground <open|lawn|rock|scrub> look=<look> surface=<SA surface>

    as key -> (look, SA surface name), the same keys as a biome's ``ground`` lines. A
    region's own habit wins over its climate's: the dry yards of a Mediterranean town
    against the watered lawns of a Californian one, both in the mediterranean biome
    (``Biome.with_ground``; docs/spikes/96)."""
    out: dict[str, tuple[str, str]] = {}
    for number, raw in enumerate(text.splitlines(), 1):
        body = raw.split("#", 1)[0].strip()
        if not body.startswith("ground "):
            continue
        at = f"{where}:{number}"
        words = shlex.split(body)
        if len(words) < 2 or words[1] not in GROUND_KEYS:
            raise BiomeError(f"{at}: ground {'|'.join(GROUND_KEYS)} look=... surface=...")
        kv = _pairs(words[2:], at, {"look", "surface"})
        if "look" not in kv or "surface" not in kv:
            raise BiomeError(f"{at}: ground needs look= and surface=")
        out[words[1]] = (kv["look"], kv["surface"])
    return out


def _pairs(rest: Sequence[str], where: str, allowed: set[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in rest:
        if "=" not in item:
            raise BiomeError(f"{where}: expected key=value, got {item!r}")
        k, v = item.split("=", 1)
        if k not in allowed:
            raise BiomeError(f"{where}: unknown key {k!r} (allowed: {', '.join(sorted(allowed))})")
        out[k] = v
    return out


def _num(text: str, where: str) -> float:
    try:
        return float(text)
    except ValueError:
        raise BiomeError(f"{where}: not a number: {text!r}") from None


def _range(text: str, where: str) -> tuple[float, float]:
    lo, sep, hi = text.partition("-")
    if not sep:
        v = _num(text, where)
        return (v, v)
    a, b = _num(lo, where), _num(hi, where)
    if b < a:
        raise BiomeError(f"{where}: range {text!r} runs backwards")
    return (a, b)


def _weights(text: str, where: str) -> tuple[tuple[str, float], ...]:
    out = []
    for part in text.split(","):
        name, _, w = part.partition(":")
        out.append((name, _num(w, where) if w else 1.0))
    return tuple(out)


def _choices(text: str, at: str) -> tuple[LookChoice, ...]:
    choices = []
    for part in text.split(","):
        bits = part.split(":")
        if len(bits) not in (2, 3) or not bits[0] or not bits[1]:
            raise BiomeError(f"{at}: looks entries are <look>:<surface>[:<weight>]")
        w = _num(bits[2], at) if len(bits) == 3 else 1.0
        if w <= 0:
            raise BiomeError(f"{at}: weights must be positive")
        choices.append(LookChoice(bits[0], bits[1], w))
    return tuple(choices)


def parse_biomes(text: str, where: str = "biomes") -> BiomeTable:
    """The biome table from the file's text (format in ``data/biomes/biomes.txt``)."""
    raw: dict[str, dict[str, object]] = {}
    order: list[str] = []

    def entry(name: str, at: str) -> dict[str, object]:
        if name not in raw:
            raise BiomeError(f"{at}: biome {name!r} is used before its 'biome' line")
        return raw[name]

    for n, line in enumerate(text.splitlines(), 1):
        body = line.split("#", 1)[0].strip()
        if not body:
            continue
        at = f"{where}:{n}"
        words = shlex.split(body)
        head = words[0]
        if head == "biome":
            if len(words) < 2:
                raise BiomeError(f"{at}: biome <name> climates=... preset=...")
            name = words[1]
            if name in raw:
                raise BiomeError(f"{at}: biome {name!r} given twice")
            kv = _pairs(words[2:], at, {"climates", "preset", "tested", "wooded"})
            climates = tuple(c for c in kv.get("climates", "").split(",") if c)
            wooded_share: float | None = None
            wooded_biome = ""
            if "wooded" in kv:
                share, sep, wooded_biome = kv["wooded"].partition(":")
                wooded_share = _num(share, at)
                if not sep or not wooded_biome or not 0.0 < wooded_share <= 1.0:
                    raise BiomeError(f"{at}: wooded=<share 0..1>:<biome>, got {kv['wooded']!r}")
            raw[name] = {
                "climates": tuple(c for c in climates if c != "default"),
                "default": "default" in climates,
                "preset": kv.get("preset", ""),
                "tested": kv.get("tested", "yes") != "no",
                "wooded_share": wooded_share,
                "wooded_biome": wooded_biome,
                "ground": {},
                "woods": None,
                "woods_scrub": True,
                "cover": {},
                "fields": {},
                "bounds": {},
                "trees": {},
                "rules": FieldRules(),
            }
            order.append(name)
            continue
        if len(words) < 2:
            raise BiomeError(f"{at}: {head} <biome> ...")
        b = entry(words[1], at)
        if head == "ground":
            if len(words) < 3 or words[2] not in GROUND_KEYS:
                raise BiomeError(f"{at}: ground <biome> open|lawn look=... surface=...")
            kv = _pairs(words[3:], at, {"look", "surface"})
            if "look" not in kv or "surface" not in kv:
                raise BiomeError(f"{at}: ground needs look= and surface=")
            b["ground"][words[2]] = (kv["look"], kv["surface"])  # type: ignore[index]
        elif head == "woods":
            kv = _pairs(words[2:], at, {"mix", "scrub"})
            b["woods"] = kv.get("mix")
            b["woods_scrub"] = kv.get("scrub", "yes") != "no"
        elif head == "cover":
            if len(words) < 3 or words[2] not in COVER_CLASSES:
                raise BiomeError(f"{at}: cover <biome> {'|'.join(COVER_CLASSES)} looks=...")
            kv = _pairs(words[3:], at, {"looks"})
            b["cover"][words[2]] = _choices(kv.get("looks", ""), at)  # type: ignore[index]
        elif head == "field":
            if len(words) < 3 or words[2] not in FIELD_USES:
                raise BiomeError(f"{at}: field <biome> {'|'.join(FIELD_USES)} looks=...")
            kv = _pairs(words[3:], at, {"looks"})
            b["fields"][words[2]] = _choices(kv.get("looks", ""), at)  # type: ignore[index]
        elif head == "bound":
            if len(words) < 3 or words[2] not in FIELD_USES:
                raise BiomeError(f"{at}: bound <biome> {'|'.join(FIELD_USES)} ...")
            kv = _pairs(words[3:], at, {"fence", "hedge", "trees", "fence_look", "height"})
            bound = Bound(
                fence=_num(kv.get("fence", "0"), at),
                hedge=_num(kv.get("hedge", "0"), at),
                trees=_num(kv.get("trees", "0"), at),
                fence_look=kv.get("fence_look", "rails"),
                height_m=_num(kv.get("height", "1.2"), at),
            )
            if min(bound.fence, bound.hedge, bound.trees) < 0 or (
                bound.fence + bound.hedge + bound.trees > 1.0 + 1e-9
            ):
                raise BiomeError(f"{at}: shares must be >= 0 and add up to at most 1")
            b["bounds"][words[2]] = bound  # type: ignore[index]
        elif head == "trees":
            if len(words) < 3 or words[2] not in ("hedgerow", "orchard"):
                raise BiomeError(f"{at}: trees <biome> hedgerow|orchard kinds=...")
            kv = _pairs(
                words[3:],
                at,
                {"kinds", "spacing", "scale", "jitter", "offset", "row", "inset"},
            )
            if "kinds" not in kv:
                raise BiomeError(f"{at}: trees needs kinds=")
            base = TreeRule(())
            b["trees"][words[2]] = TreeRule(  # type: ignore[index]
                kinds=_weights(kv["kinds"], at),
                spacing_m=_num(kv.get("spacing", str(base.spacing_m)), at),
                scale=_range(kv["scale"], at) if "scale" in kv else base.scale,
                jitter=_num(kv.get("jitter", str(base.jitter)), at),
                offset_m=_num(kv.get("offset", str(base.offset_m)), at),
                row_m=_num(kv.get("row", str(base.row_m)), at),
                inset_m=_num(kv.get("inset", str(base.inset_m)), at),
            )
        elif head == "fields":
            keys = {
                "min": "min_m2",
                "max": "max_m2",
                "simplify": "simplify_m",
                "cut": "cut_m",
                "clear": "clear_m",
                "wood_clear": "wood_clear_m",
                "pasture_min": "pasture_min_m2",
                "pasture_clear": "pasture_clear_m",
                "near": "near_m",
                "track_share": "track_share",
                "yards": "yards",
            }
            kv = _pairs(words[2:], at, {*keys, "landcover"})
            old_rules = b["rules"]
            assert isinstance(old_rules, FieldRules)
            flag = kv.pop("landcover", None)
            changes: dict[str, float | bool] = {keys[k]: _num(v, at) for k, v in kv.items()}
            if flag is not None:
                changes["land_cover"] = flag != "no"
            b["rules"] = dataclasses.replace(old_rules, **changes)  # type: ignore[arg-type]
        else:
            raise BiomeError(f"{at}: unknown line {head!r}")
    biomes: dict[str, Biome] = {}
    for name in order:
        r = raw[name]
        biome = Biome(
            name=name,
            climates=r["climates"],  # type: ignore[arg-type]
            default=bool(r["default"]),
            preset=str(r["preset"]),
            tested=bool(r["tested"]),
            wooded_share=r["wooded_share"],  # type: ignore[arg-type]
            wooded_biome=str(r["wooded_biome"]),
            ground=dict(r["ground"]),  # type: ignore[call-overload]
            woods_mix=r["woods"],  # type: ignore[arg-type]
            woods_scrub=bool(r["woods_scrub"]),
            cover=dict(r["cover"]),  # type: ignore[call-overload]
            fields=dict(r["fields"]),  # type: ignore[call-overload]
            bounds=dict(r["bounds"]),  # type: ignore[call-overload]
            trees=dict(r["trees"]),  # type: ignore[call-overload]
            rules=r["rules"],  # type: ignore[arg-type]
        )
        if len(biome.slots()) > len(FIELD_SLOTS):
            raise BiomeError(
                f"{where}: biome {name!r} has {len(biome.slots())} field looks, "
                f"at most {len(FIELD_SLOTS)}"
            )
        for use in biome.bounds:
            if use not in biome.fields:
                raise BiomeError(f"{where}: biome {name!r} bounds {use!r} with no field line")
        biomes[name] = biome
    table = BiomeTable(biomes)
    for one in biomes.values():
        if not one.wooded_biome:
            continue
        other = biomes.get(one.wooded_biome)
        if other is None or other is one:
            raise BiomeError(
                f"{where}: biome {one.name!r} hands wooded maps to {one.wooded_biome!r}, "
                "which is not another biome of the table"
            )
        if other.wooded_biome:
            raise BiomeError(
                f"{where}: biome {one.name!r} hands wooded maps to {other.name!r}, which has "
                "a wooded rule of its own"
            )
    seen: dict[str, str] = {}
    for one in biomes.values():
        for c in one.climates:
            if c in seen:
                raise BiomeError(f"{where}: climate {c} in both {seen[c]!r} and {one.name!r}")
            seen[c] = one.name
    if biomes:
        table.default()
    return table


def default_biomes_file() -> Path | None:
    """``SAEARTH_BIOMES_FILE`` if set, else ``data/biomes/biomes.txt`` of the checkout."""
    env = os.environ.get(ENV_BIOMES_FILE)
    if env:
        return Path(env)
    path = Path(__file__).resolve().parents[4] / "data" / "biomes" / "biomes.txt"
    return path if path.is_file() else None


def load_biomes(path: Path | None = None) -> BiomeTable:
    path = path or default_biomes_file()
    if path is None:
        raise BiomeError("no data/biomes/biomes.txt")
    return parse_biomes(path.read_text(encoding="utf-8"), path.name)


def surface_overrides(
    biome: Biome, names: Sequence[str]
) -> tuple[tuple[tuple[int, int], ...], list[str]]:
    """(``SurfaceGrid.overrides``, problems): the biome's SA surface names resolved to
    ids against the install's ``surfinfo.dat`` names in id order
    (``saearth.catalog.sources.read_surface_names``). A name not found is a problem and
    its class keeps the stock id."""
    index = {n.upper(): i for i, n in enumerate(names)}
    out: list[tuple[int, int]] = []
    problems: list[str] = []
    for surface, name in sorted(biome.surface_names().items()):
        sa = index.get(name.upper())
        if sa is None:
            problems.append(f"{surface.name}: surface {name} not in surfinfo.dat")
            continue
        out.append((int(surface), sa))
    return tuple(out), problems
