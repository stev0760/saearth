"""The service mapping file: which real places suit which stock game service.

The file lives in ``data/services`` (``SAEARTH_SERVICES_DIR`` overrides the folder);
its format is described in that folder's README. In short:

    scale reference_density=300 min_density=0.25 max_density=2.0 stock_area_km2=36
    service <id> label="..." stock=N min=N max=N spacing=M entry=door|drive_in|marker|area
            [fill=any|real] [garage_bonus=<score>]
    rule <service> real|substitute <score> <condition> [<condition> ...] [variant=x] [note="..."]

``fill=real`` (default ``any``): the service's substitutes are picked only when the map
has no real match for it at all (respawn points and the gun shop: a fish and boat office
never stands in for a police station the town has). ``garage_bonus`` (default 0): added
to the score of a candidate whose building has a garage of its own that takes a car
(``saearth.generate.house_garages``): safe houses with a real garage come first.

Conditions test a place's tags (``key=value``, ``key=a|b``, ``key=*``, ``key!=value``;
an OpenStreetMap multi-value ``a;b`` matches each of its values),
whole words of its name (``name~word``) or the building it stands in
(``building:class=house|terrace``, ``building:area>=80``, ``building:area<=400``). A rule
whose conditions are all ``building:`` ones is a building rule: it is tried on every
building, with or without a place in it.

Names, tags and categories are data, never instructions (rule 10): a condition only
compares strings.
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
    "DEFAULT_RULES",
    "ENTRY_KINDS",
    "ENV_SERVICES_DIR",
    "FILL_KINDS",
    "MATCH_KINDS",
    "Condition",
    "Rule",
    "Scale",
    "ServiceDef",
    "ServiceRules",
    "ServiceRulesError",
    "default_services_dir",
    "load_service_rules",
    "parse_service_rules",
]

ENV_SERVICES_DIR = "SAEARTH_SERVICES_DIR"
DEFAULT_RULES = "stock-services"
ENTRY_KINDS = ("door", "drive_in", "marker", "area")
FILL_KINDS = ("any", "real")
MATCH_KINDS = ("real", "substitute")
_ID = re.compile(r"^[a-z][a-z0-9_]*$")
_KEY = re.compile(r"^[A-Za-z0-9_:\-]+$")

MatchKind = Literal["real", "substitute"]


class ServiceRulesError(ValueError):
    """The service mapping file is malformed."""


@dataclass(frozen=True)
class Condition:
    key: str
    """A tag key, ``name`` (for ``~``), or ``building:class`` / ``building:area``."""
    op: Literal["eq", "ne", "present", "word", "ge", "le"]
    values: tuple[str, ...] = ()
    number: float = 0.0

    @property
    def on_building(self) -> bool:
        return self.key.startswith("building:")

    def text(self) -> str:
        if self.op == "present":
            return f"{self.key}=*"
        if self.op == "eq":
            return f"{self.key}={'|'.join(self.values)}"
        if self.op == "ne":
            return f"{self.key}!={'|'.join(self.values)}"
        if self.op == "word":
            return f"{self.key}~{self.values[0]}"
        return f"{self.key}{'>=' if self.op == 'ge' else '<='}{self.number:g}"


@dataclass(frozen=True)
class Rule:
    service: str
    kind: MatchKind
    score: float
    conditions: tuple[Condition, ...]
    variant: str | None
    note: str | None
    line: int

    @property
    def place_conditions(self) -> tuple[Condition, ...]:
        return tuple(c for c in self.conditions if not c.on_building)

    @property
    def building_conditions(self) -> tuple[Condition, ...]:
        return tuple(c for c in self.conditions if c.on_building)

    @property
    def building_only(self) -> bool:
        return not self.place_conditions

    def text(self) -> str:
        return " ".join(c.text() for c in self.conditions)

    def matches_place(self, tags: Sequence[tuple[str, str]], name: str | None) -> bool:
        """The place conditions against a place's tags (keys may repeat)."""
        for c in self.place_conditions:
            if c.op == "word":
                if not name or c.values[0] not in _words(name):
                    return False
                continue
            have = {part for k, v in tags if k == c.key for part in tag_values(v)}
            if c.op == "present" and not have:
                return False
            if c.op == "eq" and not (have & set(c.values)):
                return False
            if c.op == "ne" and have & set(c.values):
                return False
        return True

    def matches_building(self, cls: str | None, area_m2: float | None) -> bool:
        """The building conditions against a building's class and footprint area; a
        rule with building conditions never matches without a building."""
        for c in self.building_conditions:
            if c.key == "building:class":
                if cls is None:
                    return False
                if c.op == "eq" and cls not in c.values:
                    return False
                if c.op == "ne" and cls in c.values:
                    return False
            elif c.key == "building:area":
                if area_m2 is None:
                    return False
                if c.op == "ge" and area_m2 < c.number:
                    return False
                if c.op == "le" and area_m2 > c.number:
                    return False
        return True


@dataclass(frozen=True)
class ServiceDef:
    id: str
    label: str
    stock: int
    """Rough count on the stock map (own estimate, see the data file)."""
    min_count: int
    max_count: int
    spacing_m: float
    entry: str
    """How the player uses it: ``door`` (a door marker into an interior), ``drive_in``
    (a garage), ``marker`` (a spot on the ground), ``area`` (a site)."""
    note: str | None
    order: int
    """Position in the file: earlier services take a building first."""
    fill: str = "any"
    """``any``: substitutes fill the target where real matches run short; ``real``:
    substitutes only when the service has no real candidate at all."""
    garage_bonus: float = 0.0
    """Added to the score of a candidate whose building has its own garage that takes a
    car (a mapped garage or an outbuilding beside it, ``house_garages.find_garage``)."""


@dataclass(frozen=True)
class Scale:
    reference_density: float = 300.0
    """Buildings per km2 at which a map gets the stock share of each service."""
    min_density: float = 0.25
    max_density: float = 2.0
    stock_area_km2: float = 36.0


@dataclass(frozen=True)
class ServiceRules:
    name: str
    scale: Scale
    services: tuple[ServiceDef, ...]
    rules: tuple[Rule, ...]
    """In file order."""

    def service(self, service_id: str) -> ServiceDef:
        for s in self.services:
            if s.id == service_id:
                return s
        raise KeyError(service_id)

    def rules_for(self, service_id: str) -> tuple[Rule, ...]:
        return tuple(r for r in self.rules if r.service == service_id)

    @property
    def service_ids(self) -> tuple[str, ...]:
        return tuple(s.id for s in self.services)


_WORD = re.compile(r"[a-z0-9]+")


def tag_values(value: str) -> tuple[str, ...]:
    """The values of an OpenStreetMap tag value: ``a;b`` holds ``a`` and ``b`` (trimmed,
    empty parts dropped); a value without ``;`` is itself."""
    if ";" not in value:
        return (value,)
    parts = tuple(p.strip() for p in value.split(";") if p.strip())
    return parts or (value,)


def _words(text: str) -> frozenset[str]:
    return frozenset(_WORD.findall(text.lower()))


def _fields(tokens: Sequence[str], where: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for tok in tokens:
        key, sep, value = tok.partition("=")
        if not sep or not key:
            raise ServiceRulesError(f"{where}: expected key=value, found {tok!r}")
        if key in out:
            raise ServiceRulesError(f"{where}: {key} given twice")
        out[key] = value
    return out


def _number(text: str, where: str, what: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise ServiceRulesError(f"{where}: {what} must be a number, found {text!r}") from None
    if value != value or value in (float("inf"), float("-inf")):
        raise ServiceRulesError(f"{where}: {what} must be finite")
    return value


def _count(text: str, where: str, what: str) -> int:
    value = _number(text, where, what)
    if value < 0 or value != int(value):
        raise ServiceRulesError(f"{where}: {what} must be a whole number >= 0")
    return int(value)


def _condition(tok: str, where: str) -> Condition:
    for op, sym in (("ge", ">="), ("le", "<=")):
        if sym in tok:
            key, _, value = tok.partition(sym)
            if key != "building:area":
                raise ServiceRulesError(f"{where}: {sym} works on building:area only")
            return Condition(key, op, (), _number(value, where, key))  # type: ignore[arg-type]
    if "!=" in tok:
        key, _, value = tok.partition("!=")
        op = "ne"
    elif "~" in tok:
        key, _, value = tok.partition("~")
        if key != "name" or not _WORD.fullmatch(value.lower()):
            raise ServiceRulesError(f"{where}: ~ takes name~<one word>, found {tok!r}")
        return Condition("name", "word", (value.lower(),))
    elif "=" in tok:
        key, _, value = tok.partition("=")
        op = "present" if value == "*" else "eq"
    else:
        raise ServiceRulesError(f"{where}: not a condition: {tok!r}")
    if not key or not _KEY.match(key):
        raise ServiceRulesError(f"{where}: bad key in {tok!r}")
    if key.startswith("building:") and key != "building:class":
        raise ServiceRulesError(f"{where}: unknown building condition {key!r}")
    if op == "present":
        if key.startswith("building:"):
            raise ServiceRulesError(f"{where}: {key}=* is not allowed")
        return Condition(key, "present")
    values = tuple(v for v in value.split("|"))
    if not values or any(not v for v in values):
        raise ServiceRulesError(f"{where}: empty value in {tok!r}")
    return Condition(key, op, values)  # type: ignore[arg-type]


def parse_service_rules(text: str, name: str = DEFAULT_RULES) -> ServiceRules:
    scale = Scale()
    services: dict[str, ServiceDef] = {}
    rules: list[Rule] = []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        where = f"{name}:{line_no}"
        try:
            # A # outside quotes starts a comment; inside a quoted note it is text.
            tokens = shlex.split(raw, comments=True, posix=True)
        except ValueError as exc:
            raise ServiceRulesError(f"{where}: {exc}") from None
        if not tokens:
            continue
        head, rest = tokens[0], tokens[1:]
        if head == "scale":
            f = _fields(rest, where)
            unknown = set(f) - {
                "reference_density",
                "min_density",
                "max_density",
                "stock_area_km2",
            }
            if unknown:
                raise ServiceRulesError(f"{where}: unknown scale field(s) {sorted(unknown)}")
            scale = Scale(**{k: _number(v, where, k) for k, v in f.items()})
            if scale.reference_density <= 0 or scale.stock_area_km2 <= 0:
                raise ServiceRulesError(f"{where}: scale values must be positive")
        elif head == "service":
            if not rest or not _ID.match(rest[0]):
                raise ServiceRulesError(f"{where}: service needs an id of [a-z0-9_]")
            sid = rest[0]
            if sid in services:
                raise ServiceRulesError(f"{where}: service {sid!r} defined twice")
            f = _fields(rest[1:], where)
            allowed = {
                "label",
                "stock",
                "min",
                "max",
                "spacing",
                "entry",
                "note",
                "fill",
                "garage_bonus",
            }
            unknown = set(f) - allowed
            missing = {"label", "stock", "max", "spacing", "entry"} - set(f)
            if unknown or missing:
                raise ServiceRulesError(
                    f"{where}: service fields: unknown {sorted(unknown)}, missing {sorted(missing)}"
                )
            if f["entry"] not in ENTRY_KINDS:
                raise ServiceRulesError(f"{where}: entry must be one of {list(ENTRY_KINDS)}")
            fill = f.get("fill", "any")
            if fill not in FILL_KINDS:
                raise ServiceRulesError(f"{where}: fill must be one of {list(FILL_KINDS)}")
            lo = _count(f.get("min", "1"), where, "min")
            hi = _count(f["max"], where, "max")
            if hi < max(lo, 1):
                raise ServiceRulesError(f"{where}: max must be at least min and at least 1")
            services[sid] = ServiceDef(
                sid,
                f["label"],
                _count(f["stock"], where, "stock"),
                lo,
                hi,
                _number(f["spacing"], where, "spacing"),
                f["entry"],
                f.get("note"),
                len(services),
                fill,
                _number(f.get("garage_bonus", "0"), where, "garage_bonus"),
            )
        elif head == "rule":
            if len(rest) < 4:
                raise ServiceRulesError(f"{where}: rule <service> <kind> <score> <conditions>")
            sid, kind, score_text = rest[0], rest[1], rest[2]
            if sid not in services:
                raise ServiceRulesError(f"{where}: rule for unknown service {sid!r}")
            if kind not in MATCH_KINDS:
                raise ServiceRulesError(f"{where}: kind must be real or substitute")
            score = _number(score_text, where, "score")
            if not 0.0 < score <= 1.0:
                raise ServiceRulesError(f"{where}: score must be in (0, 1]")
            variant: str | None = None
            note: str | None = None
            conds: list[Condition] = []
            for tok in rest[3:]:
                if tok.startswith("variant="):
                    variant = tok.partition("=")[2]
                    if not _ID.match(variant):
                        raise ServiceRulesError(f"{where}: bad variant {variant!r}")
                elif tok.startswith("note="):
                    note = tok.partition("=")[2]
                else:
                    conds.append(_condition(tok, where))
            if not conds:
                raise ServiceRulesError(f"{where}: a rule needs at least one condition")
            rules.append(
                Rule(sid, kind, score, tuple(conds), variant, note, line_no)  # type: ignore[arg-type]
            )
        else:
            raise ServiceRulesError(f"{where}: unknown line kind {head!r}")
    if not services:
        raise ServiceRulesError(f"{name}: no services defined")
    return ServiceRules(name, scale, tuple(services.values()), tuple(rules))


def default_services_dir() -> Path | None:
    """``SAEARTH_SERVICES_DIR`` if set, else ``data/services`` of the source checkout."""
    env = os.environ.get(ENV_SERVICES_DIR)
    if env:
        return Path(env)
    repo = Path(__file__).resolve().parents[4] / "data" / "services"
    return repo if repo.is_dir() else None


def load_service_rules(name: str = DEFAULT_RULES, directory: Path | None = None) -> ServiceRules:
    """The mapping ``<directory>/<name>.txt`` (or ``name`` itself when it is a path)."""
    path = Path(name)
    if not path.suffix:
        base = directory or default_services_dir()
        if base is None:
            raise ServiceRulesError(f"no services directory found (set {ENV_SERVICES_DIR})")
        path = base / f"{name}.txt"
    return parse_service_rules(path.read_text(encoding="utf-8"), path.stem)


def rule_summary(rules: ServiceRules) -> Mapping[str, Mapping[str, int]]:
    """Per service: how many real and substitute rules (for listings)."""
    out: dict[str, dict[str, int]] = {s: {"real": 0, "substitute": 0} for s in rules.service_ids}
    for r in rules.rules:
        out[r.service][r.kind] += 1
    return out
