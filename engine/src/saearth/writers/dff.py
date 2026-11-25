"""Static single-atomic DFF writer (RenderWare 3.6.0.3, San Andreas PC).

The RenderWare chunk serialisation is rwfury's (``Dff.to_file``); this module builds
the object it serialises and fills in everything rwfury leaves to the caller: geometry
flags, the bounding sphere, the bin mesh, atomic flags and the frame name. See
``docs/spikes/rwfury-audit.md`` for what rwfury does and does not do.

Output layout: Clump > FrameList (one identity frame named after the model) >
GeometryList (one geometry, one or more materials, BinMesh triangle list with one
split per material) > Atomic (flags 5).

Not written (stock SA static models carry them; assumed not required for a static
object, unverified in game, spike 5): the breakable plugin (0x253F2FD), night vertex
colours (0x253F2F9), 2dfx, material effects, pipeline set and right-to-render plugins.
"""

from __future__ import annotations

from pathlib import Path

from rwfury import (
    BinMeshPLG,
    BinMeshSplit,
    Dff,
    DffAtomic,
    DffFrame,
    DffGeometry,
    DffMaterial,
)

from ._rwnames import check_model_name, check_texture_name
from .mesh import TriMesh, bounding_sphere

RW_VERSION_3_6_0_3 = 0x1803FFFF  # library-stamped 3.6.0.3, build 0xFFFF, as in stock files

GEO_POSITIONS = 0x02
GEO_TEXTURED = 0x04
GEO_PRELIT = 0x08
GEO_NORMALS = 0x10
GEO_LIGHT = 0x20
GEO_MODULATE_COLOR = 0x40

ATOMIC_COLLISION_TEST = 0x01
ATOMIC_RENDER = 0x04

BIN_MESH_TRIANGLE_LIST = 0
MAX_VERTICES = 0xFFFF  # triangle indices are u16


def geometry_flags(mesh: TriMesh) -> int:
    """RpGeometry flags for a mesh. LIGHT is always set, as on every stock static model."""
    flags = GEO_POSITIONS | GEO_LIGHT
    if mesh.uvs is not None:
        flags |= GEO_TEXTURED
    if mesh.colors is not None:
        flags |= GEO_PRELIT
    if mesh.normals is not None:
        flags |= GEO_NORMALS
    if any(m.color != (255, 255, 255, 255) for m in mesh.material_list()):
        flags |= GEO_MODULATE_COLOR
    return flags


def build_dff(
    mesh: TriMesh,
    *,
    model_name: str,
    ambient: float = 1.0,
    diffuse: float = 1.0,
    max_bounding_radius: float | None = None,
) -> Dff:
    """The rwfury object ``write_dff`` serialises. Exposed for tests and inspection."""
    check_model_name(model_name)
    materials = mesh.material_list()
    for material in materials:
        if material.texture is not None:
            check_texture_name(material.texture)
            if mesh.uvs is None:
                raise ValueError("a textured material needs UVs")
    if mesh.vertex_count > MAX_VERTICES:
        raise ValueError(f"{mesh.vertex_count} vertices; a DFF geometry holds at most 65535")

    centre, radius = bounding_sphere(mesh.positions)
    if max_bounding_radius is not None:
        radius = min(radius, max_bounding_radius)
    face_mats = mesh.face_material_list()
    # One bin-mesh split per material in material order; triangles keep their order
    # inside a split (and in the geometry, where collision materials follow them).
    splits = []
    for index in range(len(materials)):
        indices = [
            i for tri, m in zip(mesh.triangles, face_mats, strict=True) if m == index for i in tri
        ]
        if indices:
            splits.append(BinMeshSplit(material_index=index, indices=indices))
    geometry = DffGeometry(
        flags=geometry_flags(mesh),
        num_uv_sets=1 if mesh.uvs is not None else 0,
        vertices=list(mesh.positions),
        normals=list(mesh.normals) if mesh.normals is not None else [],
        # rwfury's (v1, v2, v3) order is the front-face order: on stock SA models the
        # face normal of (v1, v2, v3) agrees with the stored vertex normals (CCW).
        triangles=[(a, b, c, m) for (a, b, c), m in zip(mesh.triangles, face_mats, strict=True)],
        texcoord_sets=[list(mesh.uvs)] if mesh.uvs is not None else [],
        vertex_colors=list(mesh.colors) if mesh.colors is not None else [],
        materials=[
            DffMaterial(
                color=material.color,
                texture_name=material.texture or "",
                ambient=ambient,
                specular=0.0,
                diffuse=diffuse,
            )
            for material in materials
        ],
        bounding_sphere=(*centre, radius),
        bin_mesh=BinMeshPLG(
            flags=BIN_MESH_TRIANGLE_LIST,
            splits=splits,
        ),
    )
    dff = Dff()
    dff.rw_version = RW_VERSION_3_6_0_3
    dff.frames = [
        DffFrame(
            name=model_name,
            rotation_matrix=(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0),
            position=(0.0, 0.0, 0.0),
            parent=-1,
        )
    ]
    dff.geometries = [geometry]
    dff.atomics = [
        DffAtomic(frame_index=0, geometry_index=0, flags=ATOMIC_COLLISION_TEST | ATOMIC_RENDER)
    ]
    return dff


def write_dff(
    mesh: TriMesh,
    path: Path,
    *,
    model_name: str,
    ambient: float = 1.0,
    diffuse: float = 1.0,
    max_bounding_radius: float | None = None,
) -> None:
    """Write ``mesh`` as a static San Andreas DFF.

    Vertex colours become prelit colours; a mesh with colours and no texture renders
    as plain vertex colour (times the material colour, if that is not white).

    ``ambient`` and ``diffuse`` are the material's surface lighting coefficients: how
    much of the scene's ambient and directional light is added on top of the vertex
    colours.

    ``max_bounding_radius`` caps the bounding sphere stored in the file. The game
    files a long-range object into its grid by that sphere, so one at the edge of the
    world box must not reach past it.
    """
    build_dff(
        mesh,
        model_name=model_name,
        ambient=ambient,
        diffuse=diffuse,
        max_bounding_radius=max_bounding_radius,
    ).to_file(str(Path(path)))
