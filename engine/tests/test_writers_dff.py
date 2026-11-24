from __future__ import annotations

import math
import struct
from pathlib import Path

import pytest
from rwfury import Dff

from saearth.writers.dff import RW_VERSION_3_6_0_3, write_dff
from saearth.writers.mesh import Material, Tri, TriMesh, Vec3

# Chunk ids whose payload is a sequence of child chunks.
CONTAINERS = {0x10, 0x0E, 0x1A, 0x0F, 0x08, 0x07, 0x06, 0x14, 0x03}


def grid(n: int = 4, size: float = 10.0, z0: float = 5.0) -> tuple[list[Vec3], list[Tri]]:
    """(n+1)^2 vertices on a gently sloped grid and its CCW-from-above triangles."""
    pos: list[Vec3] = []
    for j in range(n + 1):
        for i in range(n + 1):
            pos.append((i * size / n - size / 2, j * size / n - size / 2, z0 + 0.1 * i + 0.05 * j))
    tris: list[Tri] = []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            b, c, d = a + 1, a + n + 1, a + n + 2
            tris += [(a, b, d), (a, d, c)]
    return pos, tris


def colour_mesh() -> TriMesh:
    pos, tris = grid()
    colours = [(i * 7 % 256, i * 13 % 256, i * 29 % 256, 255) for i in range(len(pos))]
    return TriMesh(pos, tris, colors=colours)


def textured_mesh() -> TriMesh:
    pos, tris = grid()
    uvs = [((p[0] + 5) / 10, (p[1] + 5) / 10) for p in pos]
    normals = [(0.0, 0.0, 1.0)] * len(pos)
    return TriMesh(
        pos,
        tris,
        normals=normals,
        uvs=uvs,
        material=Material((200, 180, 160, 255), "sae_grass"),
    )


def walk(data: bytes, start: int, end: int, out: list[tuple[int, int]], depth: int = 0) -> None:
    """Check that chunk sizes nest exactly and collect (id, version) for every chunk."""
    pos = start
    while pos < end:
        assert pos + 12 <= end, "truncated chunk header"
        cid, size, version = struct.unpack_from("<III", data, pos)
        assert pos + 12 + size <= end, f"chunk 0x{cid:x} overruns its parent"
        out.append((cid, version))
        if cid in CONTAINERS:
            walk(data, pos + 12, pos + 12 + size, out, depth + 1)
        pos += 12 + size
    assert pos == end


def test_vertex_colour_only_round_trip(tmp_path: Path) -> None:
    mesh = colour_mesh()
    out = tmp_path / "tile.dff"
    write_dff(mesh, out, model_name="sae_tile_0_0")
    data = out.read_bytes()

    chunks: list[tuple[int, int]] = []
    walk(data, 0, len(data), chunks)
    assert chunks[0][0] == 0x10
    assert {v for _c, v in chunks} == {RW_VERSION_3_6_0_3}
    ids = [c for c, _v in chunks]
    assert ids.count(0x06) == 0  # no texture chunk
    assert ids.count(0x050E) == 1  # bin mesh
    assert ids.count(0x0253F2FE) == 1  # frame name

    dff = Dff.from_file(str(out))
    assert dff.rw_version == RW_VERSION_3_6_0_3
    assert [f.name for f in dff.frames] == ["sae_tile_0_0"]
    assert dff.frames[0].parent == -1
    assert [(a.frame_index, a.geometry_index, a.flags) for a in dff.atomics] == [(0, 0, 5)]
    (geom,) = dff.geometries
    assert geom.flags == 0x02 | 0x08 | 0x20
    assert geom.num_uv_sets == 0
    assert len(geom.vertices) == mesh.vertex_count
    assert len(geom.triangles) == mesh.triangle_count
    assert [t[:3] for t in geom.triangles] == list(mesh.triangles)
    assert {t[3] for t in geom.triangles} == {0}
    assert geom.vertex_colors == list(mesh.colors or ())
    assert geom.normals == []
    for got, want in zip(geom.vertices, mesh.positions, strict=True):
        assert got == pytest.approx(want, abs=1e-5)
    (mat,) = geom.materials
    assert mat.texture_name == ""
    assert mat.color == (255, 255, 255, 255)
    assert geom.bin_mesh.flags == 0
    (split,) = geom.bin_mesh.splits
    assert split.material_index == 0
    assert split.indices == [i for t in mesh.triangles for i in t]
    cx, cy, cz, r = geom.bounding_sphere
    assert all(math.dist((cx, cy, cz), p) <= r for p in geom.vertices)
    lo, hi = mesh.bounds()
    assert (cx, cy, cz) == pytest.approx(tuple((a + b) / 2 for a, b in zip(lo, hi, strict=True)))


def test_textured_round_trip(tmp_path: Path) -> None:
    mesh = textured_mesh()
    out = tmp_path / "t.dff"
    write_dff(mesh, out, model_name="sae_t")
    (geom,) = Dff.from_file(str(out)).geometries
    assert geom.flags == 0x02 | 0x04 | 0x10 | 0x20 | 0x40
    assert geom.num_uv_sets == 1
    assert geom.vertex_colors == []
    assert geom.texcoord_sets[0] == list(mesh.uvs or ())  # quarter steps are exact in float32
    assert geom.normals == [(0.0, 0.0, 1.0)] * mesh.vertex_count
    (mat,) = geom.materials
    assert (mat.texture_name, mat.color) == ("sae_grass", (200, 180, 160, 255))


def test_front_face_matches_normal(tmp_path: Path) -> None:
    # A CCW-from-above triangle must read back with a +Z face normal, the convention
    # stock SA models follow (see the game_files test).
    out = tmp_path / "f.dff"
    write_dff(TriMesh([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)]), out, model_name="f")
    (geom,) = Dff.from_file(str(out)).geometries
    a, b, c = (geom.vertices[i] for i in geom.triangles[0][:3])
    nz = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    assert nz > 0


def test_deterministic(tmp_path: Path) -> None:
    for mesh in (colour_mesh(), textured_mesh()):
        write_dff(mesh, tmp_path / "a.dff", model_name="same")
        write_dff(mesh, tmp_path / "b.dff", model_name="same")
        assert (tmp_path / "a.dff").read_bytes() == (tmp_path / "b.dff").read_bytes()


@pytest.mark.parametrize("name", ["", "has space", "a" * 20, "dot.dff", "café"])
def test_bad_model_name(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError):
        write_dff(colour_mesh(), tmp_path / "x.dff", model_name=name)


def test_texture_needs_uvs(tmp_path: Path) -> None:
    pos, tris = grid(1)
    mesh = TriMesh(pos, tris, material=Material(texture="x"))
    with pytest.raises(ValueError, match="UVs"):
        write_dff(mesh, tmp_path / "x.dff", model_name="x")
