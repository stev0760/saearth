"""The biome and locale coverage tracker as data (``data/locales/coverage.txt``).

Every country (``data/locales/countries.txt``: the ISO 3166-1 codes plus Kosovo) and every
Koeppen-Geiger climate class sits in exactly one row of the tracker, and each row says how
far its work is. ``problems`` checks the rows against the tables a build reads (the
locale table and the biome table, through their own loaders), so a row can only say
"built" when the build has the line and a spike shows it seen in game; a row whose line
the build has but nobody has seen in game yet says "unseen". The tables and
the summary in ``docs/research/biomes-and-locales.md`` are written from the data
(``update_doc``; ``tools/coverage_tables.py``), and a test checks that the document says
what the data says. Owner, 2026-12-04: "We do not want drift across sessions."
"""

from __future__ import annotations

import re
import shlex
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from saearth.generate.biome import BiomeTable
from saearth.generate.locales import Locale, LocaleTable

REPO = Path(__file__).resolve().parents[4]
COVERAGE_FILE = REPO / "data" / "locales" / "coverage.txt"
COUNTRIES_FILE = REPO / "data" / "locales" / "countries.txt"
DOC_FILE = REPO / "docs" / "research" / "biomes-and-locales.md"

KOPPEN = (
    "Af", "Am", "Aw", "As",
    "BWh", "BWk", "BSh", "BSk",
    "Csa", "Csb", "Csc", "Cwa", "Cwb", "Cwc", "Cfa", "Cfb", "Cfc",
    "Dsa", "Dsb", "Dsc", "Dsd", "Dwa", "Dwb", "Dwc", "Dwd", "Dfa", "Dfb", "Dfc", "Dfd",
    "ET", "EF",
)  # fmt: skip
"""Every Koeppen-Geiger class (Beck et al. 2023), the key of the biome rows."""
STATUSES = ("built", "unseen", "planned", "later", "proposed", "not-planned")
IN_TABLE = ("built", "unseen")
"""The statuses of a row whose line is in the table a build reads."""
_ID = re.compile(r"^[a-z][a-z0-9-]*$")
_CODE = re.compile(r"^[A-Z]{2}$")
_REGION = re.compile(r"^[A-Z]{2}-[A-Z0-9]{1,3}$")


class CoverageError(ValueError):
    pass


@dataclass(frozen=True)
class LocaleRow:
    id: str
    status: str
    name: str
    test: str
    seen: str = ""
    codes: tuple[str, ...] = ()
    pending: tuple[str, ...] = ()
    proposed: tuple[str, ...] = ()
    country: str = ""
    regions: tuple[str, ...] = ()
    note: str = ""
    scripts: str = ""

    @property
    def all_codes(self) -> tuple[str, ...]:
        return self.codes + self.pending + self.proposed


@dataclass(frozen=True)
class BiomeRow:
    id: str
    status: str
    climates: tuple[str, ...]
    test: str
    seen: str = ""
    note: str = ""


@dataclass(frozen=True)
class Coverage:
    locales: tuple[LocaleRow, ...]
    biomes: tuple[BiomeRow, ...]


def _list(value: str) -> tuple[str, ...]:
    return tuple(v.strip() for v in value.split(",") if v.strip())


def parse_coverage(text: str) -> Coverage:
    locales: list[LocaleRow] = []
    biomes: list[BiomeRow] = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        words = shlex.split(line)
        if len(words) < 2 or words[0] not in ("locale-row", "biome-row"):
            raise CoverageError(f"coverage line {number}: expected locale-row or biome-row")
        kind, row_id = words[0], words[1]
        fields: dict[str, str] = {}
        for word in words[2:]:
            key, sep, value = word.partition("=")
            if not sep:
                raise CoverageError(f"coverage line {number}: expected key=value, got {word!r}")
            fields[key] = value
        status = fields.pop("status", "")
        test = fields.pop("test", "")
        seen = fields.pop("seen", "")
        note = fields.pop("note", "")
        if kind == "locale-row":
            locales.append(
                LocaleRow(
                    row_id,
                    status,
                    fields.pop("name", ""),
                    test,
                    seen,
                    _list(fields.pop("codes", "")),
                    _list(fields.pop("pending", "")),
                    _list(fields.pop("proposed", "")),
                    fields.pop("country", ""),
                    _list(fields.pop("regions", "")),
                    note,
                    fields.pop("scripts", ""),
                )
            )
        else:
            biomes.append(
                BiomeRow(row_id, status, _list(fields.pop("climates", "")), test, seen, note)
            )
        if fields:
            raise CoverageError(f"coverage line {number}: unknown keys {sorted(fields)}")
    return Coverage(tuple(locales), tuple(biomes))


def load_coverage(path: Path = COVERAGE_FILE) -> Coverage:
    return parse_coverage(path.read_text(encoding="utf-8"))


def load_countries(path: Path = COUNTRIES_FILE) -> dict[str, str]:
    """Code -> English name, in file order."""
    out: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        code, _, name = raw.partition("\t")
        out[code.strip()] = name.strip()
    return out


def _chosen(row: LocaleRow, table: LocaleTable) -> list[Locale | None]:
    """The locales the table picks today for the row's countries or regions."""
    if row.country:
        regions = row.regions or ("",)
        return [table.choose(row.country, r or None) for r in regions]
    return [table.choose(code, None) for code in row.all_codes]


def problems(
    cov: Coverage,
    countries: dict[str, str],
    locales: LocaleTable,
    biomes: BiomeTable,
    repo: Path = REPO,
) -> list[str]:
    """Everything in the tracker that does not hold; empty when it all does."""
    out: list[str] = []
    ids = [r.id for r in cov.locales] + [r.id for r in cov.biomes]
    for row_id, count in Counter(ids).items():
        if count > 1:
            out.append(f"row id {row_id} is used {count} times")
    rows: list[LocaleRow | BiomeRow] = [*cov.locales, *cov.biomes]
    for row in rows:
        if not _ID.match(row.id):
            out.append(f"row id {row.id!r} is not lower-case words and dashes")
        if row.status not in STATUSES:
            out.append(f"{row.id}: status {row.status!r} is not one of {', '.join(STATUSES)}")
        if not row.test:
            out.append(f"{row.id}: no test place (give one, or to-pick, or none)")
        if row.status == "built":
            if not row.seen:
                out.append(f"{row.id}: built, but no seen= spike shows it in game")
            elif not (repo / row.seen).is_file():
                out.append(f"{row.id}: seen={row.seen} does not exist")
        elif row.seen:
            out.append(f"{row.id}: seen= on a row that is not built ({row.status})")

    # Countries: every one in exactly one row, no unknown codes.
    placed = Counter(code for row in cov.locales for code in row.all_codes)
    for code, count in sorted(placed.items()):
        if code not in countries:
            out.append(f"country code {code} is not in countries.txt")
        if count > 1:
            out.append(f"country {code} sits in {count} rows")
    missing = [code for code in countries if code not in placed]
    if missing:
        out.append(f"countries in no row: {', '.join(missing)}")

    # Locale rows against the locale table a build reads.
    by_name = {loc.name: loc for loc in locales.locales}
    built = {row.id for row in cov.locales if row.status in IN_TABLE}
    for row in cov.locales:
        if row.country or row.regions:
            if row.codes or row.pending or row.proposed:
                out.append(f"{row.id}: a region row names its country and regions, not codes")
            if row.country not in countries:
                out.append(f"{row.id}: country {row.country!r} is unknown")
            bad = [r for r in row.regions if not _REGION.match(r) or r[:2] != row.country]
            if bad:
                out.append(f"{row.id}: regions not of {row.country}: {', '.join(bad)}")
        bad_codes = [c for c in row.all_codes if not _CODE.match(c)]
        if bad_codes:
            out.append(f"{row.id}: malformed codes {', '.join(bad_codes)}")
        loc = by_name.get(row.id)
        if row.status in IN_TABLE:
            if loc is None:
                out.append(f"{row.id}: {row.status}, but the locale table has no line of that name")
                continue
            if set(loc.countries) != set(row.codes):
                out.append(
                    f"{row.id}: the locale line names {sorted(loc.countries)}, "
                    f"the row {sorted(row.codes)}"
                )
            if set(loc.regions) != set(row.regions):
                out.append(
                    f"{row.id}: the locale line names regions {sorted(loc.regions)}, "
                    f"the row {sorted(row.regions)}"
                )
            for code in row.pending:
                chosen = locales.choose(code, None)
                if chosen is not None and chosen.name == row.id:
                    out.append(f"{row.id}: {code} is pending but the locale line names it")
        elif loc is not None:
            out.append(f"{row.id}: the locale table has the line, but the row says {row.status}")
    for loc in locales.locales:
        if not loc.default and loc.name not in built:
            out.append(f"locale {loc.name}: in the locale table but no built row")

    # Biome rows against the biome table a build reads.
    classes = Counter(c for row in cov.biomes for c in row.climates)
    for c, count in sorted(classes.items()):
        if c not in KOPPEN:
            out.append(f"climate class {c} is not a Koeppen-Geiger class")
        if count > 1:
            out.append(f"climate class {c} sits in {count} rows")
    no_row = [c for c in KOPPEN if c not in classes]
    if no_row:
        out.append(f"climate classes in no row: {', '.join(no_row)}")
    default = biomes.default()
    built_biomes = {row.id for row in cov.biomes if row.status in IN_TABLE}
    for row in cov.biomes:
        in_table = row.id in biomes.biomes
        if row.status in IN_TABLE:
            if not in_table:
                out.append(f"{row.id}: {row.status}, but the biome table has no biome of that name")
                continue
            for c in row.climates:
                got = biomes.for_climate(c).name
                if got != row.id:
                    out.append(f"{row.id}: the biome table gives {c} to {got}")
            biome = biomes.biomes[row.id]
            if not biome.default and set(biome.climates) != set(row.climates):
                out.append(
                    f"{row.id}: the biome line names {sorted(biome.climates)}, "
                    f"the row {sorted(row.climates)}"
                )
        else:
            if in_table:
                out.append(f"{row.id}: the biome table has it, but the row says {row.status}")
            for c in row.climates:
                got = biomes.for_climate(c).name
                if got != default.name:
                    out.append(f"{row.id}: not built, yet the biome table gives {c} to {got}")
    for name in biomes.biomes:
        if name not in built_biomes:
            out.append(f"biome {name}: in the biome table but no built row")
    return out


def _codes_text(codes: tuple[str, ...]) -> str:
    return " ".join(codes) if codes else ""


def _locale_look(loc: Locale | None) -> str:
    if loc is None:
        return "no locale"
    arid = loc.by_biome.get("arid")
    tail = f"; {arid} in the arid biome" if arid and arid != loc.preset else ""
    return f"{loc.name} ({loc.preset}{tail})"


def _drives(row: LocaleRow, table: LocaleTable) -> str:
    codes = (row.country,) if row.country else row.all_codes
    left = [c for c in codes if table.drives_left(c)]
    if not codes:
        return ""
    if not left:
        return "right"
    if len(left) == len(codes):
        return "left"
    return "right; left: " + " ".join(left)


def _today(row: LocaleRow, table: LocaleTable) -> str:
    chosen = _chosen(row, table)
    names = []
    for loc in chosen:
        text = "its own" if loc is not None and loc.name == row.id else _locale_look(loc)
        if text not in names:
            names.append(text)
    if row.status in IN_TABLE and row.pending:
        default = next((loc for loc in table.locales if loc.default), None)
        return f"its own; pending ones {_locale_look(default)}"
    if row.status in IN_TABLE and row.proposed:
        default = next((loc for loc in table.locales if loc.default), None)
        return f"its own; proposed ones {_locale_look(default)}"
    return "; ".join(names)


def counts(
    cov: Coverage, countries: dict[str, str], locales: LocaleTable, biomes: BiomeTable
) -> dict[str, int]:
    own = 0
    for row in cov.locales:
        if row.status in IN_TABLE:
            own += sum(
                1
                for code in row.codes
                if (chosen := locales.choose(code, None)) is not None and chosen.name == row.id
            )
    agreed = sum(len(row.codes) for row in cov.locales if row.status in ("planned", "later")) + sum(
        len(row.pending) for row in cov.locales if row.status in IN_TABLE
    )
    proposed = sum(len(row.proposed) for row in cov.locales)
    not_planned = sum(len(row.all_codes) for row in cov.locales if row.status == "not-planned")
    status_rows = Counter(row.status for row in cov.locales)
    biome_status = Counter(row.status for row in cov.biomes)
    classes_own = sum(len(row.climates) for row in cov.biomes if row.status in IN_TABLE)
    return {
        "countries": len(countries),
        "own": own,
        "agreed_default": agreed,
        "proposed": proposed,
        "not_planned": not_planned,
        "rows_built": status_rows["built"],
        "rows_unseen": status_rows["unseen"],
        "rows_planned": status_rows["planned"] + status_rows["later"],
        "rows_proposed": status_rows["proposed"],
        "rows_not_planned": status_rows["not-planned"],
        "biomes_built": biome_status["built"],
        "biomes_unseen": biome_status["unseen"],
        "biomes_with_towns": len(cov.biomes) - biome_status["not-planned"],
        "biomes_planned": biome_status["planned"],
        "biomes_later": biome_status["later"],
        "classes": len(KOPPEN),
        "classes_own": classes_own,
    }


def summary(
    cov: Coverage, countries: dict[str, str], locales: LocaleTable, biomes: BiomeTable
) -> str:
    n = counts(cov, countries, locales, biomes)
    fallback = biomes.default().name
    return "\n".join(
        [
            f"- Countries and territories: {n['countries']} (the ISO 3166-1 codes and Kosovo).",
            f"- With a locale of their own: {n['own']}.",
            f"- In an agreed row, but on the default look today: {n['agreed_default']}.",
            f"- Placed by the gap check of 2026-12-04, for the owner to agree: {n['proposed']}.",
            f"- Not planned (no towns): {n['not_planned']}.",
            f"- Locale rows: {n['rows_built']} built, "
            f"{n['rows_unseen']} built but not seen in game yet, {n['rows_planned']} planned, "
            f"{n['rows_proposed']} proposed, {n['rows_not_planned']} not planned.",
            f"- Biomes: {n['biomes_built']} built"
            + (
                f" and {n['biomes_unseen']} built but not seen in game yet"
                if n["biomes_unseen"]
                else ""
            )
            + f" of {n['biomes_with_towns']} with towns "
            f"({n['biomes_planned']} planned, {n['biomes_later']} later); "
            f"{n['classes_own']} of {n['classes']} climate classes have a biome of their own, "
            f"the other {n['classes'] - n['classes_own']} take {fallback}.",
        ]
    )


def _cell(text: str) -> str:
    return text.replace("|", "/")


def locale_table(cov: Coverage, locales: LocaleTable) -> str:
    lines = [
        "| Row | Status | Countries | Pending (default look) | Proposed (owner to agree) "
        "| Drives | Scripts | Today a map there gets | Test place | Seen in game | Note |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in cov.locales:
        where = (
            f"{row.country}: {', '.join(row.regions)}"
            if row.country and row.regions
            else (f"{row.country}: states to list" if row.country else _codes_text(row.codes))
        )
        seen = f"`{Path(row.seen).name}`" if row.seen else ""
        cells = [
            row.name,
            row.status,
            where,
            _codes_text(row.pending),
            _codes_text(row.proposed),
            _drives(row, locales),
            row.scripts,
            _today(row, locales),
            row.test,
            seen,
            row.note,
        ]
        lines.append("| " + " | ".join(_cell(c) for c in cells) + " |")
    return "\n".join(lines)


def biome_table(cov: Coverage, biomes: BiomeTable) -> str:
    lines = [
        "| Biome | Status | Climate classes | Today a map there gets | Test place "
        "| Seen in game | Note |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in cov.biomes:
        got = sorted({biomes.for_climate(c).name for c in row.climates})
        today = "its own" if got == [row.id] else ", ".join(got)
        seen = f"`{Path(row.seen).name}`" if row.seen else ""
        cells = [row.id, row.status, ", ".join(row.climates), today, row.test, seen, row.note]
        lines.append("| " + " | ".join(_cell(c) for c in cells) + " |")
    return "\n".join(lines)


BLOCKS = ("summary", "locales", "biomes")


def blocks(
    cov: Coverage, countries: dict[str, str], locales: LocaleTable, biomes: BiomeTable
) -> dict[str, str]:
    return {
        "summary": summary(cov, countries, locales, biomes),
        "locales": locale_table(cov, locales),
        "biomes": biome_table(cov, biomes),
    }


def _marker(name: str) -> tuple[str, str]:
    return f"<!-- coverage:{name} (written from data/locales/coverage.txt) -->", (
        f"<!-- /coverage:{name} -->"
    )


def doc_blocks(text: str) -> dict[str, str]:
    """The generated blocks as they stand in the document."""
    out: dict[str, str] = {}
    for name in BLOCKS:
        start, end = _marker(name)
        if text.count(start) != 1 or text.count(end) != 1:
            raise CoverageError(f"the document needs one {start} and one {end}")
        a = text.index(start) + len(start)
        out[name] = text[a : text.index(end)].strip("\n")
    return out


def update_doc(text: str, generated: dict[str, str]) -> str:
    for name in BLOCKS:
        start, end = _marker(name)
        if text.count(start) != 1 or text.count(end) != 1:
            raise CoverageError(f"the document needs one {start} and one {end}")
        a = text.index(start) + len(start)
        b = text.index(end)
        text = text[:a] + "\n" + generated[name] + "\n" + text[b:]
    return text
