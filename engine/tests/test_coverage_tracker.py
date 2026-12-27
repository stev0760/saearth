"""The biome and locale coverage tracker (saearth.model.coverage): the data holds against
the tables a build reads, and the document says what the data says. Owner, 2026-12-04:
"We do not want drift across sessions." """

from __future__ import annotations

import pytest

from saearth.generate.biome import BiomeTable, load_biomes
from saearth.generate.locales import LocaleTable, load_locales
from saearth.model import coverage as cv


@pytest.fixture(scope="module")
def tables() -> tuple[str, dict[str, str], LocaleTable, BiomeTable]:
    return (
        cv.COVERAGE_FILE.read_text(encoding="utf-8"),
        cv.load_countries(),
        load_locales(),
        load_biomes(),
    )


def _problems(text: str, tables: tuple[str, dict[str, str], LocaleTable, BiomeTable]) -> list[str]:
    _, countries, locales, biomes = tables
    return cv.problems(cv.parse_coverage(text), countries, locales, biomes)


def test_the_tracker_holds(tables: tuple[str, dict[str, str], LocaleTable, BiomeTable]) -> None:
    assert _problems(tables[0], tables) == []


def test_every_country_is_listed() -> None:
    countries = cv.load_countries()
    assert len(countries) == 250  # 249 ISO 3166-1 codes and Kosovo
    assert countries["XK"] == "Kosovo" and countries["BR"] == "Brazil"


def test_the_document_says_what_the_data_says(
    tables: tuple[str, dict[str, str], LocaleTable, BiomeTable],
) -> None:
    text, countries, locales, biomes = tables
    generated = cv.blocks(cv.parse_coverage(text), countries, locales, biomes)
    in_doc = cv.doc_blocks(cv.DOC_FILE.read_text(encoding="utf-8"))
    for name in cv.BLOCKS:
        assert in_doc[name] == generated[name], (
            f"the {name} block of {cv.DOC_FILE.name} is not what the data says: "
            "run python tools/dev.py py tools/coverage_tables.py"
        )


def test_a_country_in_no_row_fails(
    tables: tuple[str, dict[str, str], LocaleTable, BiomeTable],
) -> None:
    text = tables[0].replace("codes=JP ", "codes= ")
    assert any("countries in no row: JP" in p for p in _problems(text, tables))


def test_a_country_in_two_rows_fails(
    tables: tuple[str, dict[str, str], LocaleTable, BiomeTable],
) -> None:
    text = tables[0].replace("codes=JP ", "codes=JP,CN ")
    assert any("country CN sits in 2 rows" in p for p in _problems(text, tables))


def test_built_needs_the_line_and_the_evidence(
    tables: tuple[str, dict[str, str], LocaleTable, BiomeTable],
) -> None:
    # Claiming Japan built: the build has no locale line for it.
    text = tables[0].replace(
        "locale-row japan status=planned",
        "locale-row japan status=built seen=docs/spikes/18-facades.md",
    )
    found = _problems(text, tables)
    assert any("japan: built, but the locale table has no line" in p for p in found)
    # A built row with no spike, or a spike that is not there.
    text = tables[0].replace(" seen=docs/spikes/84-european-town.md", "")
    assert any("central-europe: built, but no seen=" in p for p in _problems(text, tables))
    text = tables[0].replace("seen=docs/spikes/84-european-town.md", "seen=docs/spikes/no-such.md")
    assert any("does not exist" in p for p in _problems(text, tables))


def test_unseen_needs_the_line_and_no_evidence(
    tables: tuple[str, dict[str, str], LocaleTable, BiomeTable],
) -> None:
    """``unseen``: the build has the line, nobody has seen it in game yet."""
    assert not _problems(tables[0], tables)
    row = 'locale-row us-mountain status=unseen name="US Mountain West" test=Durango'
    assert row in tables[0]
    # Japan unseen: the build has no locale line for it.
    text = tables[0].replace("locale-row japan status=planned", "locale-row japan status=unseen")
    assert any(
        "japan: unseen, but the locale table has no line" in p for p in _problems(text, tables)
    )
    # Evidence makes it built, not unseen.
    text = tables[0].replace(
        "us-mountain status=unseen", "us-mountain status=unseen seen=docs/spikes/18-facades.md"
    )
    assert any(
        "us-mountain: seen= on a row that is not built" in p for p in _problems(text, tables)
    )
    # Called planned while the build has the line.
    text = tables[0].replace("us-mountain status=unseen", "us-mountain status=planned")
    assert any(
        "us-mountain: the locale table has the line, but the row says planned" in p
        for p in _problems(text, tables)
    )
    # The summary counts it apart from the rows seen in game.
    cov = cv.parse_coverage(tables[0])
    assert cv.counts(cov, *tables[1:])["rows_unseen"] == 1
    assert "1 built but not seen in game yet" in cv.summary(cov, *tables[1:])


def test_a_built_locale_marked_planned_fails(
    tables: tuple[str, dict[str, str], LocaleTable, BiomeTable],
) -> None:
    text = (
        tables[0]
        .replace("locale-row nordic status=built name=", "locale-row nordic status=planned name=")
        .replace(" seen=docs/spikes/89-nordic-and-post-soviet.md codes=SE", " codes=SE")
    )
    found = _problems(text, tables)
    wanted = "nordic: the locale table has the line, but the row says planned"
    assert any(wanted in p for p in found)


def test_a_biome_claimed_built_fails(
    tables: tuple[str, dict[str, str], LocaleTable, BiomeTable],
) -> None:
    text = tables[0].replace(
        "biome-row tropical-wet status=planned",
        "biome-row tropical-wet status=built seen=docs/spikes/57-biomes-and-farmland.md",
    )
    found = _problems(text, tables)
    assert any("tropical-wet: built, but the biome table has no biome" in p for p in found)


def test_a_climate_class_in_no_row_fails(
    tables: tuple[str, dict[str, str], LocaleTable, BiomeTable],
) -> None:
    text = tables[0].replace("climates=ET ", "climates= ")
    assert any("climate classes in no row: ET" in p for p in _problems(text, tables))


def test_the_summary_counts_add_up(
    tables: tuple[str, dict[str, str], LocaleTable, BiomeTable],
) -> None:
    text, countries, locales, biomes = tables
    n = cv.counts(cv.parse_coverage(text), countries, locales, biomes)
    assert n["own"] + n["agreed_default"] + n["proposed"] + n["not_planned"] == n["countries"]
    assert n["classes"] == 31
