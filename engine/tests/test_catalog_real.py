"""The catalogue built from the developer's own install (SAEARTH_SA_INSTALL).

Skipped when the variable is unset (rule 1). The index goes to pytest's tmp folder and
nothing from it is kept. Expectations are derived from the install's own text files
where possible, not hard-coded from one copy of the game.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from saearth.catalog import Catalog, build_index, building_candidates, required_assets
from saearth.catalog.build import BuildReport
from saearth.catalog.sources import STATIC_SECTIONS, parse_ide_lenient, read_dat_lines, resolve

pytestmark = pytest.mark.game_files


Built = tuple[Path, Catalog, BuildReport, float]
_BUILT: dict[Path, Built] = {}


@pytest.fixture
def real(sa_install: Path, tmp_path_factory: pytest.TempPathFactory) -> Built:
    """The index of the real install, built once per test session (about a minute)."""
    if sa_install not in _BUILT:
        out = tmp_path_factory.mktemp("real-catalog")
        started = time.perf_counter()
        report = build_index(sa_install, out)
        seconds = time.perf_counter() - started
        _BUILT[sa_install] = (sa_install, Catalog.load(out, tags_dir=None), report, seconds)
    return _BUILT[sa_install]


def static_definitions(install: Path) -> dict[int, str]:
    """Static model ids and names straight from the IDE files, first definition wins."""
    out: dict[int, str] = {}
    for line in read_dat_lines(install):
        if line.kind != "ide":
            continue
        path = resolve(install, line.path)
        if path.is_file():
            for model in parse_ide_lenient(path.read_bytes().decode("latin-1")).models:
                if model.section in STATIC_SECTIONS:
                    out.setdefault(model.id, model.name)
    return out


def get(catalog: Catalog, name: str) -> dict[str, Any]:
    record = catalog.get(name)
    assert record is not None, name
    return record


def test_counts(real: Built) -> None:
    install, catalog, report, seconds = real
    definitions = static_definitions(install)
    assert len(catalog) == len(definitions) == report.models
    assert {int(r["id"]) for r in catalog} == set(definitions)
    assert report.dff_errors == [] and report.col_errors == [] and report.ipl_errors == []
    assert report.with_dff >= 0.99 * report.models
    # Every LOD link resolves, and stream-file links land on LOD-named models: the
    # check that stream files index their parent text file.
    assert report.lod_links > 1000 and report.lod_links_unresolved == 0
    assert report.stream_links_lod_named >= 0.9 * report.stream_links_checked
    assert seconds < 300.0


def test_well_known_models(real: Built) -> None:
    _install, catalog, _report, _seconds = real
    lamp = get(catalog, "lamppost1")
    assert lamp["col"]["surfaces"][0][0] == "LAMP_POST"
    assert (lamp["auto"]["kind"], lamp["auto"]["subtype"]) == ("street_furniture", "lamp")
    assert lamp["footprint"]["z_max"] - lamp["footprint"]["ground_z"] > 4.0

    hydrant = get(catalog, "fire_hydrant")
    assert hydrant["auto"]["subtype"] == "hydrant"

    palm = get(catalog, "veg_palm04")
    assert palm["flags"] & 0x4000  # the IDE palm flag
    assert (palm["auto"]["kind"], palm["auto"]["subtype"]) == ("tree", "palm")

    house = get(catalog, "swburbhaus01")
    assert house["region"] == "country"
    assert house["auto"]["kind"] == "building"
    assert house["auto"]["attrs"]["use"] == "residential"
    lod = get(catalog, str(house["placed"]["lod"]))
    assert str(lod["name"]).lower().startswith("lod")
    assert lod["auto"]["kind"] == "lod"
    assert lod["placed"]["lod_of_count"] >= house["placed"]["count"] > 1

    lod_col = lod["col"]
    assert lod_col is None or lod_col["bounds_only"]  # a LOD never has a collision mesh
    # Vehicle tuning parts.
    mods = [r for r in catalog if r["region"] == "veh_mods"]
    assert mods and all(r["auto"]["kind"] == "vehicle" for r in mods)


def test_queries_on_real_data(real: Built) -> None:
    _install, catalog, _report, _seconds = real
    found = building_candidates(catalog, width=14.0, depth=10.0, area=130.0, height=6.0)
    assert found and found[0]["fit"] > 0.3
    assert all(c["model"]["width"] > 7.0 for c in found)
    needs = required_assets(catalog, ["swburbhaus01"])
    assert any(name.lower().startswith("lod") for name in needs["lods_added"])
    assert needs["missing"] == [] and needs["missing_files"] == []
    assert needs["dff"] and needs["txd"] and needs["col"]
