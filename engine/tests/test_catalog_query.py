"""Curated tag merge, classification rules, queries and the two engine functions."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.catalog import Catalog, build_index, building_candidates, find_models, required_assets
from saearth.catalog.rules import classify
from saearth.catalog.tags import TagFormatError, load_tag_files, parse_tag_line
from saearth.config import Config
from test_catalog_install import make_install


@pytest.fixture(scope="module")
def catalog_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("catalog")
    install = make_install(root / "game")
    out = root / "library" / "catalog"
    build_index(install, out)
    return out


def test_tag_line_format() -> None:
    entry = parse_tag_line(
        'tst_house01  kind=building use=residential tags=pitched_roof,Porch note="a # b"  # c',
        "x.tags:1",
    )
    assert entry is not None
    assert entry.name == "tst_house01"
    assert entry.values == {"kind": "building", "use": "residential", "note": "a # b"}
    assert entry.tags == ["pitched_roof", "porch"]
    assert parse_tag_line("   # only a comment", "x.tags:2") is None
    for bad in ("tst kind=castle", "tst colour=red", "tst whole=most", "tst kind", "kind=tree"):
        with pytest.raises(TagFormatError):
            parse_tag_line(bad, "x.tags:3")


def test_curated_beats_automatic(tmp_path: Path, catalog_dir: Path) -> None:
    tags = tmp_path / "tags"
    tags.mkdir()
    (tags / "a.tags").write_text(
        "tst_lamppost kind=street_furniture subtype=bollard tags=light\n"
        "tst_house01 use=commercial whole=block tags=porch\n"
        "no_such_model kind=tree\n",
        encoding="utf-8",
    )
    (tags / "b.tags").write_text("TST_HOUSE01 tags=brick note=later\n", encoding="utf-8")
    merged = load_tag_files(tags)
    assert merged["tst_house01"].sources == ["a.tags:2", "b.tags:1"]

    catalog = Catalog.load(catalog_dir, tags_dir=tags)
    assert catalog.unmatched_tags == ["no_such_model"]
    lamp = catalog.get("tst_lamppost")
    assert lamp is not None
    assert lamp["auto"]["subtype"] == "lamp"  # the automatic result is kept as is
    assert lamp["final"]["subtype"] == "bollard" and lamp["final"]["confidence"] == 1.0
    assert lamp["final"]["source"] == "curated"
    house = catalog.get("tst_house01")
    assert house is not None
    final = house["final"]
    assert final["kind"] == "building" and final["source"] == "auto+curated"
    assert final["confidence"] == house["auto"]["confidence"]  # kind was not curated
    assert final["attrs"]["use"] == "commercial" and final["attrs"]["use_confidence"] == 1.0
    assert final["attrs"]["whole"] == "block"
    assert final["tags"] == ["brick", "porch"] and final["note"] == "later"
    plain = Catalog.load(catalog_dir, tags_dir=None).get("tst_house01")
    assert plain is not None and plain["final"]["source"] == "auto"


def record(name: str, **extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 1,
        "name": name,
        "ide": "data/maps/LA/LAe.ide",
        "region": "la",
        "city": "la",
        "txd": "x",
        "flags": 0,
        "draw_distance": 100.0,
        "dff": None,
        "col": None,
        "placed": {"count": 1, "cities": {"la": 1}},
        "footprint": None,
    }
    base.update(extra)
    return base


def test_rules_tiers_and_honesty() -> None:
    # Placement evidence (tier 3) beats a building word in the name.
    lod = classify(record("bighouse_far", placed={"count": 1, "lod_of_count": 4, "cities": {}}))
    assert lod.kind == "lod" and lod.confidence >= 0.9
    # Nothing to go on: unknown, not a guess.
    nothing = classify(record("xq_7"))
    assert nothing.kind == "unknown" and nothing.confidence == 0.0
    # The road flag.
    road = classify(record("xq_8", flags=0x1))
    assert road.kind == "road"
    # Additive blending means night lights.
    lights = classify(record("xq_9", flags=0x8))
    assert (lights.kind, lights.subtype) == ("other", "night_lights")
    # Vehicle mod file.
    mod = classify(record("spl_b_mar_m", region="veh_mods", city=None))
    assert (mod.kind, mod.subtype) == ("vehicle", "tuning_part")
    # Every result explains itself.
    assert all(c.reasons for c in (lod, nothing, road, lights, mod))


def test_find_models(catalog_dir: Path) -> None:
    catalog = Catalog.load(catalog_dir, tags_dir=None)
    buildings = find_models(catalog, kind="building")
    assert {r["name"] for r in buildings} >= {"tst_house01", "tst_shop01"}
    assert [r["name"] for r in find_models(catalog, kind="building", use="commercial")] == [
        "tst_shop01"
    ]
    assert [r["name"] for r in find_models(catalog, subtype="lamp")] == ["tst_lamppost"]
    assert find_models(catalog, name_contains="LAMP")[0]["name"] == "tst_lamppost"
    assert find_models(catalog, kind="tree", style="la") == []
    confident = find_models(catalog, min_confidence=0.9)
    assert all(r["final"]["confidence"] >= 0.9 for r in confident)
    assert len(find_models(catalog, limit=2)) == 2


def test_building_candidates(catalog_dir: Path) -> None:
    catalog = Catalog.load(catalog_dir, tags_dir=None)
    # A real 8 x 12 m house whose long side runs north (90 degrees).
    found = building_candidates(catalog, width=8.0, depth=12.0, area=96.0, height=6.0)
    assert found[0]["name"] == "tst_house01"
    best = found[0]
    assert best["measures"]["size_error"] == pytest.approx(0.0, abs=1e-3)
    assert best["measures"]["aspect_error"] == pytest.approx(0.0, abs=1e-3)
    assert best["measures"]["fill_error"] == pytest.approx(0.0, abs=1e-3)
    assert best["fit"] == pytest.approx(1.0, abs=1e-3)
    assert best["heading"] == 90.0 and best["heading_alt"] == 270.0
    assert best["model"]["from"] == "structure"
    # An L-shaped target with its mask prefers the L-shaped shop over the boxes.
    l_mask = "ffffffff" + "f0f0f0f0"
    found = building_candidates(catalog, width=20.0, depth=20.0, area=300.0, mask=l_mask)
    assert found[0]["name"] == "tst_shop01"
    assert found[0]["measures"]["shape_iou"] == pytest.approx(1.0)
    # Nothing within a factor of two.
    assert building_candidates(catalog, width=200.0, depth=150.0) == []
    with pytest.raises(ValueError):
        building_candidates(catalog, width=0.0, depth=5.0)


def test_candidate_placement_lands_on_target(catalog_dir: Path) -> None:
    catalog = Catalog.load(catalog_dir, tags_dir=None)
    found = building_candidates(
        catalog, width=10.0, depth=4.0, angle=75.0, min_confidence=0.0, include_parts=True
    )
    turned = next(c for c in found if c["name"] == "tst_turned")
    # Turning the model by heading and moving its origin to origin_offset must put its
    # rectangle centre on the target centre (0, 0) with the long side at 75 degrees.
    h = math.radians(turned["heading"])
    cx, cy = turned["model"]["cx"], turned["model"]["cy"]
    x = cx * math.cos(h) - cy * math.sin(h) + turned["origin_offset"][0]
    y = cx * math.sin(h) + cy * math.cos(h) + turned["origin_offset"][1]
    assert (x, y) == pytest.approx((0.0, 0.0), abs=1e-3)
    assert math.fmod(turned["model"]["angle"] + turned["heading"], 180.0) == pytest.approx(75.0)


def test_required_assets(catalog_dir: Path) -> None:
    catalog = Catalog.load(catalog_dir, tags_dir=None)
    needs = required_assets(catalog, ["TST_HOUSE01", "tst_lamppost", "nope"])
    assert needs["models"] == ["LODtst_house01", "tst_house01", "tst_lamppost"]
    assert needs["lods_added"] == ["LODtst_house01"]
    assert needs["missing"] == ["nope"]
    assert needs["dff"] == ["LODtst_house01.dff", "tst_house01.dff", "tst_lamppost.dff"]
    assert needs["txd"] == ["tst_lod.txd", "tst_parent.txd", "tst_street.txd", "tst_town.txd"]
    assert needs["col"] == ["countrys_1.col", "countrys_2.col"]
    assert needs["col_members"]["countrys_1.col"] == ["tst_house01", "tst_shop01", "tst_turned"]
    assert set(needs["entries"]) == {"gta3.img"}
    assert needs["missing_files"] == []
    interior = required_assets(catalog, ["int_tst_chair"])
    assert interior["entries"] == {
        "gta_int.img": ["int_tst_chair.dff", "props_1.col", "tst_int.txd"]
    }
    broken = required_assets(catalog, ["tst_missing"])
    assert ("tst_missing", "dff") in broken["missing_files"]


def test_engine_functions(tmp_path: Path) -> None:
    install = make_install(tmp_path / "game")
    library = tmp_path / "library"
    seen: list[tuple[float, str]] = []
    ctx = EngineContext(Config(library=library, sa_install=install, work_copy=None), "test")
    ctx = ctx.with_progress(lambda f, m: seen.append((f, m)))

    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "search_models", {"kind": "building"})  # nothing built yet
    result = REGISTRY.call(ctx, "build_catalog")
    assert result["rebuilt"] is True and result["models"] == 8
    assert seen[0][0] == 0.0 and seen[-1][0] == 1.0
    assert (library / "catalog" / "index.json.gz").is_file()
    again = REGISTRY.call(ctx, "build_catalog", {})
    assert again["rebuilt"] is False

    found = REGISTRY.call(ctx, "search_models", {"kind": "street_furniture", "min_confidence": 0.5})
    assert found["total"] == 1
    assert found["models"][0]["name"] == "tst_lamppost"
    assert found["models"][0]["subtype"] == "lamp"
    assert REGISTRY.get("search_models").read_only
    assert not REGISTRY.get("build_catalog").read_only
    assert REGISTRY.get("build_catalog").idempotent

    no_install = EngineContext(Config(library=library, sa_install=None, work_copy=None), "test")
    with pytest.raises(EngineError):
        REGISTRY.call(no_install, "build_catalog")
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "search_models", {"limit": 0})


def test_mask_turns_with_a_tall_target() -> None:
    """A target given with depth > width is turned to width >= depth; its mask must be
    turned the same way, so the same L shape still matches itself perfectly."""
    from saearth.catalog.build import _footprint_dict
    from saearth.catalog.footprint import Rect, compute_footprint, mask_hex, rasterise
    from test_catalog_footprint import box, union

    positions, faces = union(box(0, 0, 0, 30, 10, 6), box(0, 10, 0, 10, 20, 6))
    footprint = compute_footprint(positions, faces)
    rect = footprint.lot.rect
    assert (rect.width, rect.depth, rect.angle) == (30.0, 20.0, 0.0)
    rec = record(
        "tst_l_house",
        footprint=_footprint_dict(footprint),
        col={"img": "x", "entry": "x.col", "bounds_only": False, "faces": 1, "surfaces": []},
        auto={
            "kind": "building",
            "subtype": None,
            "confidence": 0.9,
            "reasons": [],
            "attrs": {"whole": "whole", "whole_confidence": 0.9},
        },
    )
    catalog = Catalog.from_records([rec])
    # The same footprint described with width along +Y (90 degrees) and depth along -X.
    tall = Rect(rect.cx, rect.cy, rect.depth, rect.width, 90.0)
    tall_mask = mask_hex(rasterise(positions[:, :2], faces, tall))
    found = building_candidates(
        catalog, width=20.0, depth=30.0, angle=90.0, area=400.0, mask=tall_mask
    )
    assert found[0]["measures"]["shape_iou"] == pytest.approx(1.0)
