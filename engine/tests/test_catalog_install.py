"""A small synthetic SA install written by our own writers, and the index built from it.

Nothing here comes from the game: every model, archive and text file is generated.
Other catalogue tests import ``make_install`` and ``built`` from this module.
"""

from __future__ import annotations

import math
import struct
from pathlib import Path

import pytest
from rwfury import Col

from saearth.catalog import Catalog, build_index, ensure_index, needs_rebuild, store
from saearth.catalog.build import BuildReport
from saearth.writers.col import build_col_model
from saearth.writers.dff import write_dff
from saearth.writers.ide import IdeObject, format_ide
from saearth.writers.img import write_img
from saearth.writers.ipl import IplInst, format_ipl, quaternion_from_heading
from saearth.writers.mesh import Material, Tri, TriMesh, Vec3

# Surface ids of our synthetic surfinfo.dat (names as the rules know them).
SURFACES = ["DEFAULT", "TARMAC", "GRASS_SHORT_LUSH", "LAMP_POST", "FIRE_HYDRANT"]
DEFAULT, TARMAC, GRASS, LAMP_POST, HYDRANT = range(5)

BOX_FACES: list[Tri] = [
    (0, 2, 3),
    (0, 3, 1),
    (4, 5, 7),
    (4, 7, 6),
    (0, 1, 5),
    (0, 5, 4),
    (2, 6, 7),
    (2, 7, 3),
    (0, 4, 6),
    (0, 6, 2),
    (1, 3, 7),
    (1, 7, 5),
]


def boxes(*parts: tuple[float, float, float, float, float, float]) -> tuple[list[Vec3], list[Tri]]:
    positions: list[Vec3] = []
    faces: list[Tri] = []
    for x0, y0, z0, x1, y1, z1 in parts:
        base = len(positions)
        positions += [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
        faces += [(a + base, b + base, c + base) for a, b, c in BOX_FACES]
    return positions, faces


def turned(positions: list[Vec3], degrees: float) -> list[Vec3]:
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    return [(x * c - y * s, x * s + y * c, z) for x, y, z in positions]


def mesh(positions: list[Vec3], faces: list[Tri], texture: str) -> TriMesh:
    return TriMesh(
        positions,
        faces,
        uvs=[(x * 0.1, y * 0.1) for x, y, _z in positions],
        material=Material(texture=texture),
    )


# name -> (positions, faces, texture, collision surface or None for no collision)
MODELS: dict[str, tuple[list[Vec3], list[Tri], str, int | None]] = {}


def _models() -> dict[str, tuple[list[Vec3], list[Tri], str, int | None]]:
    if MODELS:
        return MODELS
    lot_house = boxes((-15, -10, -0.2, 15, 10, 0.0), (-6, -4, 0.0, 6, 4, 6.0))
    MODELS["tst_house01"] = (*lot_house, "tst_shingles", DEFAULT)
    MODELS["LODtst_house01"] = (*boxes((-15, -10, 0, 15, 10, 6)), "tst_lodtex", None)
    MODELS["tst_shop01"] = (
        *boxes((0, 0, 0, 20, 10, 5), (0, 10, 0, 10, 20, 5)),
        "tst_shopfr",
        DEFAULT,
    )
    pos, faces = boxes((-5, -2, 0, 5, 2, 4))
    MODELS["tst_turned"] = (turned(pos, 30.0), faces, "tst_brick", DEFAULT)
    MODELS["tst_lamppost"] = (*boxes((-0.15, -0.15, 0, 0.15, 0.15, 6)), "tst_metal", LAMP_POST)
    MODELS["veg_tst_tree"] = (
        *boxes((-0.3, -0.3, 0, 0.3, 0.3, 4), (-3, -3, 4, 3, 3, 10)),
        "tst_leaves",
        DEFAULT,
    )
    MODELS["int_tst_chair"] = (*boxes((0, 0, 0, 0.6, 0.6, 0.9)), "tst_fabric", DEFAULT)
    return MODELS


def _col_bytes(names: list[str]) -> bytes:
    col = Col()
    for name in names:
        positions, faces, _tex, surface = _models()[name]
        assert surface is not None
        col.models.append(
            build_col_model(
                TriMesh(positions, faces), model_name=name, materials=[surface] * len(faces)
            )
        )
    return bytes(col.to_bytes())


def _binary_ipl(insts: list[tuple[int, int, tuple[float, float, float], float, int]]) -> bytes:
    """bnry layout: header (76 bytes), then 40-byte instances."""
    header = bytearray(76)
    header[0:4] = b"bnry"
    struct.pack_into("<i", header, 4, len(insts))
    struct.pack_into("<i", header, 28, 76)
    struct.pack_into("<i", header, 60, 76 + 40 * len(insts))
    body = bytearray()
    for model_id, interior, (x, y, z), heading, lod in insts:
        qx, qy, qz, qw = quaternion_from_heading(heading)
        body += struct.pack("<7f3i", x, y, z, qx, qy, qz, qw, model_id, interior, lod)
    return bytes(header + body)


def make_install(root: Path, *, extra_model: bool = False) -> Path:
    """Write a tiny install under ``root`` and return it."""
    data = root / "data"
    maps = data / "maps"
    (maps / "country").mkdir(parents=True)
    (maps / "generic").mkdir(parents=True)
    (maps / "interior").mkdir(parents=True)
    (root / "models").mkdir()
    (data / "default.dat").write_text("# default\nIDE DATA\\DEFAULT.IDE\n", encoding="ascii")
    (data / "DEFAULT.IDE").write_text("objs\nend\n", encoding="ascii")
    (data / "gta.dat").write_text(
        "IDE DATA\\MAPS\\generic\\vegepart.IDE\n"
        "IDE DATA\\MAPS\\country\\countryS.IDE\n"
        "IDE DATA\\MAPS\\interior\\props.IDE\n"
        "IPL DATA\\MAPS\\country\\countryS.IPL\n"
        "IPL DATA\\MAPS\\interior\\props.IPL\n",
        encoding="ascii",
    )
    (data / "surfinfo.dat").write_text(
        "# synthetic\n" + "".join(f"{name}\tX\n" for name in SURFACES), encoding="ascii"
    )
    country = [
        IdeObject(1000, "tst_house01", "tst_town", 150, 0),
        IdeObject(1001, "LODtst_house01", "tst_lod", 1000, 0),
        IdeObject(1002, "tst_shop01", "tst_town", 150, 0),
        IdeObject(1003, "tst_turned", "tst_town", 150, 0),
        IdeObject(1004, "tst_lamppost", "tst_street", 100, 0),
        IdeObject(1005, "tst_missing", "tst_town", 100, 0),
    ]
    if extra_model:
        country.append(IdeObject(1006, "tst_extra", "tst_town", 100, 0))
    (maps / "country" / "countryS.IDE").write_text(
        format_ide(country) + "txdp\ntst_town, tst_parent\nend\n", encoding="ascii"
    )
    (maps / "generic" / "vegepart.IDE").write_text(
        format_ide([IdeObject(615, "veg_tst_tree", "gta_tree_tst", 150, 0x2000)]),
        encoding="ascii",
    )
    (maps / "interior" / "props.IDE").write_text(
        format_ide([IdeObject(2000, "int_tst_chair", "tst_int", 50, 0)]), encoding="ascii"
    )
    upright = (0.0, 0.0, 0.0, 1.0)
    tilt = math.radians(10.0) / 2.0
    (maps / "country" / "countryS.IPL").write_text(
        format_ipl(
            [
                IplInst(1001, "LODtst_house01", 0, 100, 100, 10, *upright, -1),
                IplInst(1004, "tst_lamppost", 0, 120, 100, 10, *upright, -1),
                IplInst(
                    1004, "tst_lamppost", 0, 130, 100, 10, math.sin(tilt), 0, 0, math.cos(tilt), -1
                ),
                IplInst(1002, "tst_shop01", 0, 150, 100, 10, *upright, -1),
                IplInst(615, "veg_tst_tree", 0, 160, 100, 10, *upright, -1),
            ]
        ),
        encoding="ascii",
    )
    (maps / "interior" / "props.IPL").write_text(
        format_ipl([IplInst(2000, "int_tst_chair", 5, 0, 0, 1000, *upright, -1)]), encoding="ascii"
    )

    scratch = root.parent / f"{root.name}-scratch"
    scratch.mkdir()
    entries: list[tuple[str, bytes]] = []
    interior: list[tuple[str, bytes]] = []
    for name, (positions, faces, texture, _surface) in _models().items():
        path = scratch / f"{name}.dff"
        write_dff(mesh(positions, faces, texture), path, model_name=name)
        (interior if name.startswith("int_") else entries).append(
            (f"{name}.dff", path.read_bytes())
        )
    entries.append(("countrys_1.col", _col_bytes(["tst_house01", "tst_shop01", "tst_turned"])))
    entries.append(("countrys_2.col", _col_bytes(["tst_lamppost", "veg_tst_tree"])))
    interior.append(("props_1.col", _col_bytes(["int_tst_chair"])))
    for txd in ("tst_town", "tst_parent", "tst_lod", "tst_street", "gta_tree_tst"):
        entries.append((f"{txd}.txd", b"synthetic texture archive placeholder"))
    interior.append(("tst_int.txd", b"synthetic texture archive placeholder"))
    # Three houses streamed from a binary file, linked to the LOD instance (index 0)
    # of the parent text file countryS.ipl.
    entries.append(
        (
            "countrys_stream0.ipl",
            _binary_ipl(
                [
                    (1000, 0, (100.0, 100.0, 10.0), 0.0, 0),
                    (1000, 0, (200.0, 100.0, 10.0), 90.0, 0),
                    (1000, 0, (300.0, 100.0, 10.0), 0.0, 0),
                ]
            ),
        )
    )
    write_img(entries, root / "models" / "gta3.img")
    write_img(interior, root / "models" / "gta_int.img")
    return root


@pytest.fixture
def install(tmp_path: Path) -> Path:
    return make_install(tmp_path / "game")


def built(tmp_path: Path, install: Path) -> tuple[Path, BuildReport]:
    out = tmp_path / "library" / "catalog"
    report = build_index(install, out)
    return out, report


def test_index_records(tmp_path: Path, install: Path) -> None:
    out, report = built(tmp_path, install)
    assert report.models == 8
    assert report.with_dff == 7  # tst_missing has no model file
    assert report.with_col == 6  # LOD and missing have no collision
    assert report.dff_errors == [] and report.col_errors == [] and report.ipl_errors == []
    assert (report.lod_links, report.lod_links_unresolved) == (3, 0)
    assert (report.stream_links_checked, report.stream_links_lod_named) == (3, 3)

    catalog = Catalog.load(out, tags_dir=None)
    house = catalog.get("TST_HOUSE01")
    assert house is not None
    assert house["region"] == "country" and house["city"] == "country"
    assert house["ide"] == "data/maps/country/countryS.IDE"
    assert house["dff"]["img"] == "gta3.img" and house["dff"]["entry"] == "tst_house01.dff"
    assert house["dff"]["textures"] == ["tst_shingles"]
    assert house["dff"]["triangles"] == 24 and house["dff"]["vertices"] == 16
    assert house["col"]["entry"] == "countrys_1.col"
    assert house["col"]["surfaces"] == [["DEFAULT", 24]]
    assert not house["col"]["bounds_only"]
    assert house["txd_entry"] == {"img": "gta3.img", "entry": "tst_town.txd"}
    assert house["txd_parents"] == [
        {"name": "tst_parent", "img": "gta3.img", "entry": "tst_parent.txd"}
    ]
    assert house["placed"]["count"] == 3 and house["placed"]["lod"] == "LODtst_house01"
    assert house["placed"]["tilted"] == 0

    lod = catalog.get("LODtst_house01")
    assert lod is not None
    assert lod["placed"]["lod_of"] == ["tst_house01"] and lod["placed"]["lod_of_count"] == 3
    lamp = catalog.get("tst_lamppost")
    assert lamp is not None
    assert lamp["placed"]["count"] == 2 and lamp["placed"]["tilted"] == 1
    assert lamp["placed"]["tilt_max"] == pytest.approx(10.0, abs=0.1)
    chair = catalog.get("int_tst_chair")
    assert chair is not None
    assert chair["dff"]["img"] == "gta_int.img" and chair["placed"]["interior"] == 1
    missing = catalog.get("tst_missing")
    assert missing is not None and missing["dff"] is None and missing["footprint"] is None


def test_footprints_in_the_index(tmp_path: Path, install: Path) -> None:
    out, _ = built(tmp_path, install)
    catalog = Catalog.load(out, tags_dir=None)
    house = catalog.get("tst_house01")
    assert house is not None
    fp = house["footprint"]
    assert fp["ground_z"] == 0.0 and fp["ground_from"] == "floor"
    assert fp["lot"]["rect"]["width"] == 30.0 and fp["lot"]["rect"]["depth"] == 20.0
    assert fp["structure"]["rect"]["width"] == 12.0 and fp["structure"]["rect"]["depth"] == 8.0
    turned_box = catalog.get("tst_turned")
    assert turned_box is not None
    rect = turned_box["footprint"]["lot"]["rect"]
    assert rect["angle"] == pytest.approx(30.0, abs=0.05)
    assert (rect["width"], rect["depth"]) == pytest.approx((10.0, 4.0), abs=0.01)
    shop = catalog.get("tst_shop01")
    assert shop is not None
    assert shop["footprint"]["lot"]["fill_rect"] == pytest.approx(0.75)


def test_classification(tmp_path: Path, install: Path) -> None:
    out, _ = built(tmp_path, install)
    catalog = Catalog.load(out, tags_dir=None)

    def auto(name: str) -> dict[str, object]:
        record = catalog.get(name)
        assert record is not None
        result: dict[str, object] = record["auto"]
        return result

    assert auto("LODtst_house01")["kind"] == "lod"
    house = auto("tst_house01")
    assert house["kind"] == "building"
    assert house["attrs"] == {
        "size": "small",
        "style": "country",
        "use": "residential",
        "use_confidence": 0.7,  # name 0.6 and the shingles texture 0.25
        "whole": "whole",
        "whole_confidence": 0.55,
    }
    shop = auto("tst_shop01")
    assert shop["kind"] == "building" and shop["attrs"]["use"] == "commercial"  # type: ignore[index]
    lamp = auto("tst_lamppost")
    assert (lamp["kind"], lamp["subtype"]) == ("street_furniture", "lamp")
    assert float(lamp["confidence"]) >= 0.85  # type: ignore[arg-type]
    assert auto("veg_tst_tree")["kind"] == "tree"
    assert auto("int_tst_chair")["kind"] == "interior"
    assert auto("tst_missing")["kind"] == "unknown"


def test_deterministic(tmp_path: Path, install: Path) -> None:
    first = tmp_path / "one"
    second = tmp_path / "two"
    build_index(install, first)
    build_index(install, second)
    for name in (store.INDEX_FILE, store.MANIFEST_FILE):
        assert (first / name).read_bytes() == (second / name).read_bytes()
    # The same content from an install at another path gives the same bytes too.
    other = make_install(tmp_path / "elsewhere" / "game")
    third = tmp_path / "three"
    build_index(other, third)
    assert (first / store.INDEX_FILE).read_bytes() == (third / store.INDEX_FILE).read_bytes()


def test_manifest_rebuild_decision(tmp_path: Path, install: Path) -> None:
    out = tmp_path / "catalog"
    assert needs_rebuild(install, out)[0]  # nothing built yet
    first = ensure_index(install, out)
    assert first.rebuilt
    manifest = store.read_manifest(out)
    assert manifest is not None
    assert manifest["models"] == 8
    paths = [item["path"] for item in manifest["inputs"]]
    assert "models/gta3.img" in paths and "data/maps/country/countryS.IDE" in paths
    stale, current = needs_rebuild(install, out)
    assert not stale and current == manifest["inputs_hash"]
    again = ensure_index(install, out)
    assert not again.rebuilt and again.models == 8

    ide = install / "data" / "maps" / "country" / "countryS.IDE"
    ide.write_text(ide.read_text(encoding="ascii") + "\n", encoding="ascii")
    assert needs_rebuild(install, out)[0]
    assert ensure_index(install, out).rebuilt
    assert not needs_rebuild(install, out)[0]
    (out / store.INDEX_FILE).unlink()
    assert needs_rebuild(install, out)[0]


def test_hash_once_holds_one_answer_per_build_only(tmp_path: Path, install: Path) -> None:
    from saearth.catalog.build import hash_inputs, hash_once

    out = tmp_path / "catalog"
    ensure_index(install, out)
    before = hash_inputs(install)[1]
    ide = install / "data" / "maps" / "country" / "countryS.IDE"
    with hash_once():
        assert hash_inputs(install)[1] == before
        ide.write_text(ide.read_text(encoding="ascii") + "\n", encoding="ascii")
        # Within one build the install is hashed once: the first answer stands.
        assert hash_inputs(install)[1] == before
        assert not needs_rebuild(install, out)[0]
    # The next build hashes again and sees the change.
    assert hash_inputs(install)[1] != before
    assert needs_rebuild(install, out)[0]
    with hash_once():
        assert needs_rebuild(install, out)[0]
        assert ensure_index(install, out).rebuilt
        assert not needs_rebuild(install, out)[0]


def test_catalogue_is_read_once_per_build_as_separate_copies(tmp_path: Path, install: Path) -> None:
    from saearth.catalog.build import hash_once

    out = tmp_path / "catalog"
    build_index(install, out)
    plain = Catalog.load(out)
    with hash_once():
        first = Catalog.load(out)
        second = Catalog.load(out)
        assert first == plain and second == plain
        assert first is not second and first.models[0] is not second.models[0]
        first.models[0]["final"]["kind"] = "changed by a caller"
        assert Catalog.load(out) == plain  # a caller's change reaches no other copy
        # A catalogue rebuilt during the build is read again.
        build_index(make_install(tmp_path / "more", extra_model=True), out)
        assert len(Catalog.load(out)) == len(plain) + 1
    assert len(Catalog.load(out)) == len(plain) + 1


def test_new_model_changes_the_index(tmp_path: Path) -> None:
    plain = make_install(tmp_path / "a")
    extra = make_install(tmp_path / "b", extra_model=True)
    assert needs_rebuild(plain, tmp_path / "x")[1] != needs_rebuild(extra, tmp_path / "x")[1]
    report = build_index(extra, tmp_path / "out")
    assert report.models == 9
