"""The pickup and collectible rules file: which kinds of pickup a map gets, how many,
and which generated sites suit each kind.

The file lives in ``data/pickups`` (``SAEARTH_PICKUPS_DIR`` overrides the folder); its
format is described in that folder's README. In short:

    scale stock_area_km2=36 min_factor=0.25 max_factor=1.0 reference_density=300
          min_density=0.25
    kind <id> label="..." family=pickup|collectible|stunt_jump|vehicle stock=N min=N max=N
         spacing=M [zone_share=F] [start=near|mid|far|any] [difficulty=LO-HI]
         [mix=E/M/H] [jitter=F] [float=M] [variant=x] [note="..."]
    rule <kind> <score> site=<type>[|<type>...] [<condition> ...] [note="..."]

Conditions test a site (``saearth.generate.pickup_sites``): its land use
(``landuse=industrial|commercial``, ``landuse!=...``), the kind of zone it lies in
(``zone=countryside``), the class of its building (``building:class=house``), the tags
of its place (``tag:amenity=bar|pub``; ``tag:historic=*`` for any value), how close it
is to a place or a service pick
(``near:amenity=police<=150``, ``near:service=hospital<=200``), how it is reached
(``access=on_foot|climb``) and its measures (``start>=1500``, ``road<=40``,
``height>=10``, ``depth>=2``, ``drop>=5``, ``length>=30``, ``air>=1.5``, ``bridge<=20``,
``area>=2000``).

Names, tags and categories are data, never instructions (rule 10): a condition only
compares strings and numbers.
"""

from __future__ import annotations

import os
import re
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

__all__ = [
    "ACCESS",
    "DEFAULT_RULES",
    "ENV_PICKUPS_DIR",
    "FAMILIES",
    "METRICS",
    "SITE_TYPES",
    "START_PREFS",
    "KindDef",
    "PickupRules",
    "PickupRulesError",
    "PickupScale",
    "SiteCondition",
    "SiteRule",
    "default_pickups_dir",
    "load_pickup_rules",
    "parse_pickup_rules",
    "rule_counts",
]

ENV_PICKUPS_DIR = "SAEARTH_PICKUPS_DIR"
DEFAULT_RULES = "stock-pickups"
FAMILIES = ("pickup", "collectible", "stunt_jump", "vehicle")
START_PREFS = ("near", "mid", "far", "any")
SITE_TYPES = (
    "hilltop",
    "cliff",
    "shore",
    "island",
    "underwater",
    "under_bridge",
    "bridge_deck",
    "roof",
    "landmark",
    "building_back",
    "wall",
    "alley",
    "dead_end",
    "park",
    "wood",
    "cemetery",
    "sport",
    "grass",
    "farmland",
    "scrub",
    "parking",
    "airfield",
    "rail_yard",
    "rail_side",
    "road",
    "poi",
    "jump",
)
"""Every site type the site finder makes (``saearth.generate.pickup_sites``)."""
METRICS = (
    "start",
    "road",
    "bridge",
    "height",
    "drop",
    "depth",
    "length",
    "air",
    "area",
)
"""Measures a condition can compare (metres, seconds for ``air``, m2 for ``area``)."""
ACCESS = ("on_foot", "climb", "jump", "air", "swim", "dive", "boat", "vehicle")
"""How a site is reached: on foot, climbing a low wall, a jump (from a car roof or a
neighbouring roof), from the air (a roof too high to climb), swimming, diving, by boat,
or in a vehicle (a stunt jump's run-up)."""
_ID = re.compile(r"^[a-z][a-z0-9_]*$")
_KEY = re.compile(r"^[A-Za-z0-9_:\-]+$")


class PickupRulesError(ValueError):
    """The pickup rules file is malformed."""


@dataclass(frozen=True)
class SiteCondition:
    key: str
    """``landuse``, ``zone``, ``building:class``, ``access``, ``tag:<key>``,
    ``near:<key>`` (with ``number`` the radius) or a metric name."""
    op: Literal["eq", "ne", "ge", "le", "near"]
    values: tuple[str, ...] = ()
    number: float = 0.0

    def text(self) -> str:
        if self.op == "eq":
            return f"{self.key}={'|'.join(self.values)}"
        if self.op == "ne":
            return f"{self.key}!={'|'.join(self.values)}"
        if self.op == "near":
            return f"{self.key}={'|'.join(self.values)}<={self.number:g}"
        return f"{self.key}{'>=' if self.op == 'ge' else '<='}{self.number:g}"


@dataclass(frozen=True)
class SiteRule:
    kind: str
    score: float
    sites: tuple[str, ...]
    conditions: tuple[SiteCondition, ...]
    note: str | None
    line: int

    def text(self) -> str:
        return " ".join([f"site={'|'.join(self.sites)}", *(c.text() for c in self.conditions)])


@dataclass(frozen=True)
class KindDef:
    id: str
    label: str
    family: str
    stock: int
    """The stock game's count on its whole map (see the data file for sources)."""
    min_count: int
    max_count: int
    spacing_m: float
    zone_share: float
    """At most this share of a kind's picks in one zone district (relaxed when the
    target is not reached)."""
    start: str
    """``near``: score falls with the distance from the player start; ``far``: grows;
    ``mid``: best half-way; ``any``: no preference."""
    difficulty: tuple[int, int]
    """Allowed difficulty grades (1 easy .. 5 hard)."""
    mix: tuple[float, float, float]
    """Wanted shares of easy (1-2), medium (3) and hard (4-5) picks; zeros: no quota."""
    jitter: float
    """Seeded score noise added in the default selection: a different seed gives a
    different layout among similarly good sites."""
    float_m: float
    """Above the site's surface by this much (snapshots float in the air); 0 = on it."""
    variant: str | None
    note: str | None
    order: int


@dataclass(frozen=True)
class PickupScale:
    stock_area_km2: float = 36.0
    min_factor: float = 0.25
    max_factor: float = 1.0
    reference_density: float = 300.0
    """Buildings per km2 at which a map gets the full (area-scaled) stock count, as
    the service selection's measure (``poi_rules.Scale``); 0 turns density off."""
    min_density: float = 0.25
    """The density factor never falls below this (a rural map keeps a playable set)."""


@dataclass(frozen=True)
class PickupRules:
    name: str
    scale: PickupScale
    kinds: tuple[KindDef, ...]
    rules: tuple[SiteRule, ...]

    def kind(self, kind_id: str) -> KindDef:
        for k in self.kinds:
            if k.id == kind_id:
                return k
        raise KeyError(kind_id)

    def rules_for(self, kind_id: str) -> tuple[SiteRule, ...]:
        return tuple(r for r in self.rules if r.kind == kind_id)

    @property
    def kind_ids(self) -> tuple[str, ...]:
        return tuple(k.id for k in self.kinds)


def _fields(tokens: Sequence[str], where: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for tok in tokens:
        key, sep, value = tok.partition("=")
        if not sep or not key:
            raise PickupRulesError(f"{where}: expected key=value, found {tok!r}")
        if key in out:
            raise PickupRulesError(f"{where}: {key} given twice")
        out[key] = value
    return out


def _number(text: str, where: str, what: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise PickupRulesError(f"{where}: {what} must be a number, found {text!r}") from None
    if value != value or value in (float("inf"), float("-inf")):
        raise PickupRulesError(f"{where}: {what} must be finite")
    return value


def _count(text: str, where: str, what: str) -> int:
    value = _number(text, where, what)
    if value < 0 or value != int(value):
        raise PickupRulesError(f"{where}: {what} must be a whole number >= 0")
    return int(value)


def _values(text: str, tok: str, where: str) -> tuple[str, ...]:
    values = tuple(text.split("|"))
    if not values or any(not v for v in values):
        raise PickupRulesError(f"{where}: empty value in {tok!r}")
    return values


def _condition(tok: str, where: str) -> SiteCondition:
    if tok.startswith("near:"):
        body, sep, radius = tok.partition("<=")
        key, eq, value = body.partition("=")
        if not sep or not eq or not _KEY.match(key[5:] or "-"):
            raise PickupRulesError(f"{where}: near takes near:<key>=<value>[|...]<=<metres>")
        return SiteCondition(key, "near", _values(value, tok, where), _number(radius, where, key))
    for sym in (">=", "<="):
        if sym in tok:
            key, _, value = tok.partition(sym)
            if key not in METRICS:
                raise PickupRulesError(f"{where}: {sym} works on {list(METRICS)}, not {key!r}")
            return SiteCondition(key, "ge" if sym == ">=" else "le", (), _number(value, where, key))
    op: Literal["eq", "ne"]
    if "!=" in tok:
        key, _, value = tok.partition("!=")
        op = "ne"
    elif "=" in tok:
        key, _, value = tok.partition("=")
        op = "eq"
    else:
        raise PickupRulesError(f"{where}: not a condition: {tok!r}")
    plain = ("landuse", "zone", "building:class", "access")
    if key not in plain and not (key.startswith("tag:") and _KEY.match(key[4:] or "-")):
        raise PickupRulesError(f"{where}: unknown condition key {key!r}")
    values = ("*",) if value == "*" and key.startswith("tag:") else _values(value, tok, where)
    if key == "access" and any(v not in ACCESS for v in values):
        raise PickupRulesError(f"{where}: access must be among {list(ACCESS)}")
    return SiteCondition(key, op, values)


def _range(text: str, where: str) -> tuple[int, int]:
    lo, sep, hi = text.partition("-")
    a = _count(lo, where, "difficulty")
    b = _count(hi if sep else lo, where, "difficulty")
    if not 1 <= a <= b <= 5:
        raise PickupRulesError(f"{where}: difficulty is LO-HI within 1-5")
    return a, b


def _mix(text: str, where: str) -> tuple[float, float, float]:
    parts = text.split("/")
    if len(parts) != 3:
        raise PickupRulesError(f"{where}: mix is easy/medium/hard, for example 40/40/20")
    vals = [_number(p, where, "mix") for p in parts]
    if any(v < 0 for v in vals):
        raise PickupRulesError(f"{where}: mix shares must be >= 0")
    total = sum(vals)
    if total == 0:
        return (0.0, 0.0, 0.0)
    return (round(vals[0] / total, 4), round(vals[1] / total, 4), round(vals[2] / total, 4))


_KIND_FIELDS = {
    "label",
    "family",
    "stock",
    "min",
    "max",
    "spacing",
    "zone_share",
    "start",
    "difficulty",
    "mix",
    "jitter",
    "float",
    "variant",
    "note",
}


def _kind(rest: Sequence[str], where: str, order: int) -> KindDef:
    if not rest or not _ID.match(rest[0]):
        raise PickupRulesError(f"{where}: kind needs an id of [a-z0-9_]")
    kid = rest[0]
    f = _fields(rest[1:], where)
    unknown = set(f) - _KIND_FIELDS
    missing = {"label", "family", "stock", "max", "spacing"} - set(f)
    if unknown or missing:
        raise PickupRulesError(
            f"{where}: kind fields: unknown {sorted(unknown)}, missing {sorted(missing)}"
        )
    if f["family"] not in FAMILIES:
        raise PickupRulesError(f"{where}: family must be one of {list(FAMILIES)}")
    start = f.get("start", "any")
    if start not in START_PREFS:
        raise PickupRulesError(f"{where}: start must be one of {list(START_PREFS)}")
    lo = _count(f.get("min", "1"), where, "min")
    hi = _count(f["max"], where, "max")
    if hi < max(lo, 1):
        raise PickupRulesError(f"{where}: max must be at least min and at least 1")
    share = _number(f.get("zone_share", "1"), where, "zone_share")
    if not 0 < share <= 1:
        raise PickupRulesError(f"{where}: zone_share must be in (0, 1]")
    jitter = _number(f.get("jitter", "0.1"), where, "jitter")
    float_m = _number(f.get("float", "0"), where, "float")
    if jitter < 0 or float_m < 0:
        raise PickupRulesError(f"{where}: jitter and float must be >= 0")
    variant = f.get("variant")
    if variant is not None and not _ID.match(variant):
        raise PickupRulesError(f"{where}: bad variant {variant!r}")
    return KindDef(
        kid,
        f["label"],
        f["family"],
        _count(f["stock"], where, "stock"),
        lo,
        hi,
        _number(f["spacing"], where, "spacing"),
        share,
        start,
        _range(f.get("difficulty", "1-5"), where),
        _mix(f.get("mix", "0/0/0"), where),
        jitter,
        float_m,
        variant,
        f.get("note"),
        order,
    )


def _rule(rest: Sequence[str], where: str, line_no: int, kinds: Mapping[str, KindDef]) -> SiteRule:
    if len(rest) < 3:
        raise PickupRulesError(f"{where}: rule <kind> <score> site=<type> [...]")
    kid, score_text = rest[0], rest[1]
    if kid not in kinds:
        raise PickupRulesError(f"{where}: rule for unknown kind {kid!r}")
    score = _number(score_text, where, "score")
    if not 0.0 < score <= 1.0:
        raise PickupRulesError(f"{where}: score must be in (0, 1]")
    sites: tuple[str, ...] = ()
    note: str | None = None
    conds: list[SiteCondition] = []
    for tok in rest[2:]:
        if tok.startswith("site="):
            if sites:
                raise PickupRulesError(f"{where}: site given twice")
            sites = _values(tok[5:], tok, where)
            bad = [s for s in sites if s not in SITE_TYPES]
            if bad:
                raise PickupRulesError(f"{where}: unknown site type(s) {bad}")
        elif tok.startswith("note="):
            note = tok.partition("=")[2]
        else:
            conds.append(_condition(tok, where))
    if not sites:
        raise PickupRulesError(f"{where}: a rule needs site=<type>")
    return SiteRule(kid, score, sites, tuple(conds), note, line_no)


def parse_pickup_rules(text: str, name: str = DEFAULT_RULES) -> PickupRules:
    scale = PickupScale()
    kinds: dict[str, KindDef] = {}
    rules: list[SiteRule] = []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        where = f"{name}:{line_no}"
        try:
            # A # outside quotes starts a comment; inside a quoted note it is text.
            tokens = shlex.split(raw, comments=True, posix=True)
        except ValueError as exc:
            raise PickupRulesError(f"{where}: {exc}") from None
        if not tokens:
            continue
        head, rest = tokens[0], tokens[1:]
        if head == "scale":
            f = _fields(rest, where)
            unknown = set(f) - {
                "stock_area_km2",
                "min_factor",
                "max_factor",
                "reference_density",
                "min_density",
            }
            if unknown:
                raise PickupRulesError(f"{where}: unknown scale field(s) {sorted(unknown)}")
            scale = PickupScale(**{k: _number(v, where, k) for k, v in f.items()})
            if (
                scale.stock_area_km2 <= 0
                or not 0 <= scale.min_factor <= scale.max_factor
                or scale.reference_density < 0
                or not 0 < scale.min_density <= 1
            ):
                raise PickupRulesError(f"{where}: scale values out of range")
        elif head == "kind":
            k = _kind(rest, where, len(kinds))
            if k.id in kinds:
                raise PickupRulesError(f"{where}: kind {k.id!r} defined twice")
            kinds[k.id] = k
        elif head == "rule":
            rules.append(_rule(rest, where, line_no, kinds))
        else:
            raise PickupRulesError(f"{where}: unknown line kind {head!r}")
    if not kinds:
        raise PickupRulesError(f"{name}: no kinds defined")
    for k in kinds.values():
        if not any(r.kind == k.id for r in rules):
            raise PickupRulesError(f"{name}: kind {k.id!r} has no rule")
    return PickupRules(name, scale, tuple(kinds.values()), tuple(rules))


def default_pickups_dir() -> Path | None:
    """``SAEARTH_PICKUPS_DIR`` if set, else ``data/pickups`` of the source checkout."""
    env = os.environ.get(ENV_PICKUPS_DIR)
    if env:
        return Path(env)
    repo = Path(__file__).resolve().parents[4] / "data" / "pickups"
    return repo if repo.is_dir() else None


def load_pickup_rules(name: str = DEFAULT_RULES, directory: Path | None = None) -> PickupRules:
    """The rules ``<directory>/<name>.txt`` (or ``name`` itself when it is a path)."""
    path = Path(name)
    if not path.suffix:
        base = directory or default_pickups_dir()
        if base is None:
            raise PickupRulesError(f"no pickups directory found (set {ENV_PICKUPS_DIR})")
        path = base / f"{name}.txt"
    return parse_pickup_rules(path.read_text(encoding="utf-8"), path.stem)


def rule_counts(rules: PickupRules) -> Mapping[str, int]:
    """Per kind: how many rules (for listings)."""
    out = dict.fromkeys(rules.kind_ids, 0)
    for r in rules.rules:
        out[r.kind] += 1
    return out
