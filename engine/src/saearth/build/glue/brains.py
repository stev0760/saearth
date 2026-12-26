"""Stock object brains in the map build: the names table
(``data/services/stock-brains.txt``) resolved against the user's own main.scm header and
kept model files into a ``saearth.scm.brains.BrainTable``.

Script numbers and model table entries are looked up by name in the user's own tables
(the ones our script carries over, ``saearth.scm.stock``), never taken from the repo. A
script or model that is not found, or a model no file of the map defines, gives a note
and no brain. The global offsets the stock scripts share only mean what they say in the
unmodified 1.0 script, so the shop table's expectation (``stock-doors.txt``) is checked
first, as for the shops and the safe houses.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from saearth.generate.poi_rules import default_services_dir

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from saearth.scm.brains import BrainTable
    from saearth.scm.minimal import StockTables
    from saearth.scm.stock import StockHeader

DEFAULT_BRAINS = "stock-brains"
_NAME = re.compile(r"^[A-Za-z0-9_]{1,23}$")


class BrainTableError(ValueError):
    """The brains table is malformed."""


@dataclass(frozen=True)
class BrainRule:
    script: str
    models: tuple[str, ...]
    radius: float
    chance: int = 100
    kind: int = -1


def parse_brain_table(text: str, source: str = "<text>") -> tuple[BrainRule, ...]:
    out: list[BrainRule] = []
    seen: set[str] = set()
    for number, raw in enumerate(text.splitlines(), start=1):
        where = f"{source}:{number}"
        try:
            tokens = shlex.split(raw, comments=True)
        except ValueError as exc:
            raise BrainTableError(f"{where}: {exc}") from exc
        if not tokens:
            continue
        if tokens[0] != "brain" or len(tokens) < 3:
            raise BrainTableError(f"{where}: brain <SCRIPT> models=... radius=...")
        script = tokens[1]
        if not _NAME.match(script) or len(script) > 19:
            raise BrainTableError(f"{where}: bad script name {script!r}")
        kv: dict[str, str] = {}
        for t in tokens[2:]:
            key, eq, value = t.partition("=")
            if not eq or key in kv:
                raise BrainTableError(f"{where}: expected key=value once, got {t!r}")
            kv[key] = value
        unknown = set(kv) - {"models", "radius", "chance", "type"}
        if unknown or "models" not in kv or "radius" not in kv:
            raise BrainTableError(f"{where}: needs models= and radius= (unknown {sorted(unknown)})")
        models = tuple(m for m in kv["models"].split(",") if m)
        for m in models:
            if not _NAME.match(m):
                raise BrainTableError(f"{where}: bad model name {m!r}")
            if m.upper() in seen:
                raise BrainTableError(f"{where}: model {m} has two brains")
            seen.add(m.upper())
        try:
            rule = BrainRule(
                script.upper(),
                models,
                float(kv["radius"]),
                int(kv.get("chance", "100")),
                int(kv.get("type", "-1")),
            )
        except ValueError as exc:
            raise BrainTableError(f"{where}: {exc}") from exc
        if not models or not 0 < rule.radius <= 200 or not 0 < rule.chance <= 100:
            raise BrainTableError(f"{where}: needs models, radius 0..200, chance 1..100")
        out.append(rule)
    return tuple(out)


def load_brain_table(
    name: str = DEFAULT_BRAINS, directory: Path | None = None
) -> tuple[BrainRule, ...]:
    path = Path(name)
    if not path.suffix:
        folder = directory or default_services_dir()
        if folder is None:
            raise BrainTableError("no data/services folder (set SAEARTH_SERVICES_DIR)")
        path = folder / f"{name}.txt"
    return parse_brain_table(path.read_text(encoding="utf-8"), str(path.name))


def resolve_brains(
    rules: Iterable[BrainRule],
    header: StockHeader,
    defined: set[str],
    expect_differs: Sequence[str] = (),
) -> tuple[BrainTable | None, list[str]]:
    """(BrainTable or None, notes): ``rules`` resolved against a stock header
    (``saearth.scm.stock.StockHeader``) and ``defined`` (lower-case model names the map
    keeps). ``expect_differs``: the shop table's differences from the expected script
    (any: no brains)."""
    from saearth.scm.brains import BrainTable, ObjectBrain

    if expect_differs:
        return None, ["object brains: off, main.scm is not the expected stock script"]
    scripts = {n.upper(): i for i, (n, _) in enumerate(header.streamed)}
    table = {n.upper(): i for i, n in enumerate(header.model_names) if n and i > 0}
    brains: list[ObjectBrain] = []
    notes: list[str] = []
    for rule in rules:
        if rule.script not in scripts:
            notes.append(f"object brains: script {rule.script} not in main.scm, no brain")
            continue
        for m in rule.models:
            entry = table.get(m.upper())
            if entry is None:
                notes.append(f"object brains: {m} not in main.scm's model table, no brain")
                continue
            if m.lower() not in defined:
                notes.append(f"object brains: {m} is not defined in this map, no brain")
                continue
            brains.append(
                ObjectBrain(
                    rule.script, scripts[rule.script], -entry, rule.chance, rule.radius, rule.kind
                )
            )
    if not brains:
        return None, notes
    out = BrainTable(tuple(brains))
    notes.append(
        f"object brains: {len(brains)} models given their stock scripts "
        f"({', '.join(out.scripts())})"
    )
    return out, notes


def brain_script(
    install: str | Path, stock_tables: StockTables | None = None
) -> tuple[StockTables | None, BrainTable | None, list[str]]:
    """(StockTables or None, BrainTable or None, notes) for the user's install. With
    ``stock_tables`` (already taken from main.scm for the shops) those are used; else
    they are read here, so a map without shops still gets its machines."""
    from saearth.build.glue import stock as stockglue
    from saearth.generate.shop_doors import load_door_table
    from saearth.scm.minimal import StockTables
    from saearth.scm.stock import read_header

    try:
        header = read_header(Path(install) / "data" / "script" / "main.scm")
        defined = stockglue.kept_model_names(Path(install))
    except (OSError, ValueError) as exc:
        return stock_tables, None, [f"object brains: off, the game files are not readable ({exc})"]
    differs = load_door_table().expect.check(
        [n for n, _ in header.streamed], len(header.model_names), header.global_space
    )
    table, notes = resolve_brains(load_brain_table(), header, defined, differs)
    if table is None:
        return stock_tables, None, notes
    if stock_tables is None:
        stock_tables = StockTables(tuple(header.model_names), tuple(header.streamed))
    return stock_tables, table, notes
