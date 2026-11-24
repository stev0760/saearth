"""Path compiler against the 64 stock path files. Skipped unless SAEARTH_SA_INSTALL is set.

Reads gta3.img read-only and keeps everything in memory (rule 1: no game bytes are
written anywhere). Run with ``-s`` to see the field-by-field match table.
"""

from __future__ import annotations

import functools
from pathlib import Path

import pytest
from rwfury import Img, SaPathFile

from saearth.generate import _pathformat as fmt
from saearth.generate import signals
from saearth.generate._pathcheck import check_areas
from saearth.generate._pathcompare import compare_areas
from saearth.generate._pathdecompile import decompile
from saearth.generate._pathformat import AreaFile, read_area, write_area
from saearth.generate.pathnodes import CompileOptions, compile_paths


@functools.cache
def _load(install: str) -> tuple[dict[int, bytes], dict[int, AreaFile], dict[int, AreaFile]]:
    img = Img.from_file(str(Path(install) / "models" / "gta3.img"))
    raw = {}
    for i in range(64):
        data = img.read(f"nodes{i}.dat")
        total, _, _, navi, links = fmt.HEADER.unpack_from(data, 0)
        raw[i] = data[: fmt.file_size(total, navi, links)]  # drop IMG sector padding
    stock = {i: read_area(d, i) for i, d in raw.items()}
    compiled = compile_paths(
        decompile(stock),
        CompileOptions(resample=False, max_lanes_per_direction=7, max_lanes_two_way=7),
    )
    return raw, stock, {a.area: a for a in compiled.areas}


@pytest.fixture
def stock_bytes(sa_install: Path) -> dict[int, bytes]:
    return _load(str(sa_install))[0]


@pytest.fixture
def stock(sa_install: Path) -> dict[int, AreaFile]:
    return _load(str(sa_install))[1]


@pytest.fixture
def regenerated(sa_install: Path) -> dict[int, AreaFile]:
    return _load(str(sa_install))[2]


def test_codec_round_trips_stock_files(stock_bytes: dict[int, bytes]) -> None:
    for i, data in stock_bytes.items():
        assert write_area(read_area(data, i)) == data, i
        assert fmt.spare_blocks_are_stock(data), i


def test_rwfury_misplaces_intersection_flags(
    stock_bytes: dict[int, bytes], stock: dict[int, AreaFile]
) -> None:
    """rwfury reads the flags right after the lengths, skipping no spare block."""
    shifted = 0
    for i, data in stock_bytes.items():
        rw = SaPathFile.from_bytes(data, area_id=i)
        ours = stock[i]
        assert rw.link_lengths == ours.lengths
        links = len(ours.links)
        expect = [0] * min(192, links) + ours.junctions[: max(0, links - 192)]
        assert [int(f) for f in rw.intersection_flags] == expect
        shifted += any(ours.junctions)
    assert shifted > 0


def test_stock_files_pass_the_invariants(stock: dict[int, AreaFile]) -> None:
    assert check_areas(stock) == []


def test_regenerated_files_pass_the_invariants(regenerated: dict[int, AreaFile]) -> None:
    assert check_areas(regenerated) == []
    for a in regenerated.values():
        SaPathFile.from_bytes(write_area(a), area_id=a.area).validate()


def test_regenerated_tables_match_stock(
    stock: dict[int, AreaFile], regenerated: dict[int, AreaFile]
) -> None:
    c = compare_areas(stock, regenerated)
    print("\n" + c.table())
    # matching runs stock -> ours; equal totals rule out extra nodes or links in ours
    assert sum(len(a.nodes) for a in regenerated.values()) == sum(
        len(a.nodes) for a in stock.values()
    )
    stock_links = sum(len(a.links) for a in stock.values())
    assert sum(len(a.links) for a in regenerated.values()) == stock_links - 4  # duplicates
    exact = [
        "vehicle nodes present", "ped nodes present", "vehicle links present",
        "ped links present", "vehicle node flags", "vehicle node width", "ped node width",
        "vehicle link count per node", "ped link count per node", "vehicle intersection flags",
        "ped intersection flags", "navi lanes (both directions)", "navi traffic light end",
        "navi traffic light behaviour",
        "navi direction (+-1)", "flood-fill components (stock -> ours 1:1)",
        "flood-fill components (ours -> stock 1:1)",
    ]  # fmt: skip
    for name in exact:
        assert c.ratio(name) == 1.0, name
    # Explained differences (docs/research/path-nodes-format.md, "Stock round trip"):
    assert c.ratio("ped node flags") > 0.9998  # 4 nodes with duplicate links
    assert c.ratio("vehicle nodes in same area") > 0.999  # nodes on a cell line
    assert c.ratio("ped nodes in same area") > 0.999
    assert c.ratio("vehicle link length") > 0.99  # stock measured unquantised positions
    assert c.ratio("ped link length") > 0.99
    assert c.ratio("navi width") > 0.995  # stock is not always min(end widths)
    assert c.ratio("navi position (+-0.125 m)") > 0.75  # 21% of stock navi off the chord


def test_stock_light_phase_follows_the_game_orientation_rule(stock: dict[int, AreaFile]) -> None:
    """Lit navi phase = the game's light-object rule on the lit link's direction."""
    lit = agree = axis = 0
    for area in stock.values():
        for navi in area.navi:
            if not navi.light_behaviour:
                continue
            lit += 1
            agree += navi.light_behaviour == signals.phase_of_direction(navi.dx, navi.dy)
            axis += navi.light_behaviour == (1 if abs(navi.dy) > abs(navi.dx) else 2)
    print(f"\nlit navi {lit}: orientation rule {agree}, |dy| > |dx| rule {axis}")
    assert lit == 1689
    assert agree >= 1680 and agree > axis


def test_resampled_stock_graph_compiles_within_limits(stock: dict[int, AreaFile]) -> None:
    compiled = compile_paths(decompile(stock))
    areas = {a.area: a for a in compiled.areas}
    assert check_areas(areas) == []
    assert max(len(a.navi) for a in areas.values()) <= fmt.MAX_NAVI_PER_AREA
    nodes = sum(len(a.nodes) for a in areas.values())
    stock_nodes = sum(len(a.nodes) for a in stock.values())
    print(f"\nresampled stock graph: {nodes} nodes (stock {stock_nodes})")
