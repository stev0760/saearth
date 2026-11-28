"""Checks the writers' format assumptions against the developer's own SA install.

Reads stock files from SAEARTH_SA_INSTALL at run time only; nothing from them is
stored. Skipped when the variable is unset (rule 1).
"""

from __future__ import annotations

import struct
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from rwfury import Col, Dff, Img

from saearth.writers.col import build_col_model, degenerate_faces, write_col
from saearth.writers.dff import RW_VERSION_3_6_0_3, write_dff
from saearth.writers.mesh import Material, TriMesh

pytestmark = pytest.mark.game_files


@pytest.fixture
def gta3(sa_install: Path) -> Any:
    return Img.from_file(str(sa_install / "models" / "gta3.img"))


def names(img: Any, suffix: str) -> list[str]:
    return sorted(e.name for e in img.entries if e.name.lower().endswith(suffix))


def cross_z(a: Any, b: Any, c: Any) -> float:
    return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))


def face_normal(a: Any, b: Any, c: Any) -> tuple[float, float, float]:
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - a[i] for i in range(3)]
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])


def test_stock_static_dff_assumptions(gta3: Any) -> None:
    seen = Counter[str]()
    winding = Counter[str]()
    for name in names(gta3, ".dff")[::97]:
        dff = Dff.from_bytes(gta3.read(name))
        if len(dff.atomics) != 1 or any(g.skin for g in dff.geometries):
            continue
        seen["static"] += 1
        seen["version_ok"] += dff.rw_version == RW_VERSION_3_6_0_3
        seen["atomic_flags_5"] += dff.atomics[0].flags == 5
        seen["frame_named_like_file"] += dff.frames[0].name.lower() == name[:-4].lower()
        for g in dff.geometries:
            seen["light_flag"] += bool(g.flags & 0x20)
            seen["geometries"] += 1
            for v1, v2, v3, _m in g.triangles[:40] if g.normals else ():
                n = face_normal(g.vertices[v1], g.vertices[v2], g.vertices[v3])
                vn = [sum(g.normals[i][k] for i in (v1, v2, v3)) for k in range(3)]
                d = sum(x * y for x, y in zip(n, vn, strict=True))
                winding["ccw" if d > 0 else "cw"] += 1
    assert seen["static"] > 50
    assert seen["version_ok"] == seen["static"]
    assert seen["atomic_flags_5"] == seen["static"]
    assert seen["frame_named_like_file"] > 0.9 * seen["static"]
    assert seen["light_flag"] > 0.9 * seen["geometries"]
    # rwfury's (v1, v2, v3) is the front-face order: our writer relies on this.
    assert winding["ccw"] > 0.95 * (winding["ccw"] + winding["cw"])


def test_stock_dff_geometry_survives_our_writer(gta3: Any, tmp_path: Path) -> None:
    # Re-express single-material stock geometry as a TriMesh, write it, read it back.
    checked = 0
    for name in names(gta3, ".dff")[::53]:
        dff = Dff.from_bytes(gta3.read(name))
        if len(dff.geometries) != 1 or len(dff.geometries[0].materials) != 1:
            continue
        g = dff.geometries[0]
        if g.skin or len(g.texcoord_sets) > 1 or not g.triangles:
            continue
        mat = g.materials[0]
        mesh = TriMesh(
            positions=g.vertices,
            triangles=[t[:3] for t in g.triangles],
            normals=g.normals or None,
            uvs=g.texcoord_sets[0] if g.texcoord_sets else None,
            colors=g.vertex_colors or None,
            material=Material(mat.color, mat.texture_name or None),
        )
        if mesh.material.texture and (mesh.uvs is None or not mesh.material.texture.isidentifier()):
            continue
        out = tmp_path / "x.dff"
        write_dff(mesh, out, model_name="sae_check")
        (back,) = Dff.from_file(str(out)).geometries
        assert back.vertices == g.vertices
        assert [t[:3] for t in back.triangles] == [t[:3] for t in g.triangles]
        assert back.vertex_colors == g.vertex_colors
        assert back.texcoord_sets == g.texcoord_sets[:1]
        assert back.normals == g.normals
        checked += 1
        if checked >= 20:
            break
    assert checked >= 5


def stock_col_models(gta3: Any, step: int) -> list[tuple[Any, bytes]]:
    out = []
    for name in names(gta3, ".col")[::step]:
        data = gta3.read(name)
        pos = 0
        while pos + 8 <= len(data) and data[pos : pos + 4] == b"COL3":
            size = struct.unpack_from("<I", data, pos + 4)[0]
            chunk = data[pos : pos + 8 + size]
            out.append((Col.from_bytes(chunk).models[0], chunk))
            pos += 8 + size
    return out


def test_stock_col3_assumptions(gta3: Any) -> None:
    models = stock_col_models(gta3, 9)
    assert len(models) > 100
    up = down = 0
    same_layout = with_faces = 0
    for model, chunk in models:
        for f in model.faces[:200]:
            n = face_normal(model.vertices[f.a], model.vertices[f.b], model.vertices[f.c])
            length = sum(x * x for x in n) ** 0.5
            if length > 1e-9 and abs(n[2] / length) > 0.9:
                up += n[2] > 0
                down += n[2] < 0
        if model.faces and not model.spheres and not model.boxes and not model.shadow_faces:
            # rwfury's COL3 layout (our writer's backend) must reproduce stock models,
            # apart from the uninitialised bytes after the name terminator.
            with_faces += 1
            ours = Col()
            ours.models = [model]
            nul = chunk.index(b"\x00", 8)
            normalised = chunk[:nul] + bytes(30 - nul) + chunk[30:]
            same_layout += ours.to_bytes() == normalised
    # Stock ground faces are stored with (b - a) x (c - a) pointing down; write_col
    # flips CCW input to match.
    assert down > 5 * up
    assert with_faces > 20
    assert same_layout > 0.7 * with_faces


def test_stock_col_survives_our_writer(gta3: Any, tmp_path: Path) -> None:
    checked = 0
    for model, _chunk in stock_col_models(gta3, 23):
        if not model.faces or len(model.faces) > 3000:
            continue
        # Undo the stock order to get CCW triangles, then let write_col redo it.
        mesh = TriMesh(model.vertices, [(f.a, f.c, f.b) for f in model.faces])
        materials = [f.material for f in model.faces]
        out = tmp_path / "x.col"
        write_col(mesh, out, model_name="sae_check", materials=materials)
        (back,) = Col.from_file(str(out)).models
        # Our writer leaves out zero-area faces (stock models have a few; their face
        # groups keep the game's plane for such a face local, ours would not).
        zero = set(degenerate_faces(mesh))
        kept = [f for k, f in enumerate(model.faces) if k not in zero]
        used = sorted({i for f in kept for i in (f.a, f.b, f.c)})
        remap = {old: new for new, old in enumerate(used)}
        # Models over 80 faces carry face groups, so their faces come out in group
        # order (docs/spikes/28-town-draw-calls.md): the same faces, as a set.
        assert sorted((f.a, f.b, f.c, f.material) for f in back.faces) == sorted(
            (remap[f.a], remap[f.b], remap[f.c], f.material) for f in kept
        )
        assert back.vertices == [model.vertices[i] for i in used]
        ours = build_col_model(mesh, model_name="sae_check", materials=materials).bounds
        for v in model.vertices:
            assert all(ours.min[k] <= v[k] <= ours.max[k] for k in range(3))
        checked += 1
        if checked >= 20:
            break
    assert checked >= 5
