"""The building atlas (docs/spikes/28-town-draw-calls.md): the ground-floor bays of the
facades (door, shopfront, shop door, garage and loading-dock bays at their band heights)
and the business fronts' textures share a few pages, so a tile draws them with one
material per page instead of one per look.

Only these looks: each is drawn in runs of a few bays one storey tall, so cutting them
at their repeats adds almost nothing (+0.4 % triangles on Lock Haven). Walls, upper
storeys and roofs stay on their own tiling textures: cutting them at every repeat would
multiply the buildings' triangles about five times (measured in this spike). Glue
between the build's layers and ``saearth.generate.atlas``.
"""

from __future__ import annotations

import numpy as np

from saearth.catalog.txdread import decode_rgba
from saearth.generate import atlas as gatlas
from saearth.generate.facades import BAND_KINDS
from saearth.writers.mesh import MeshArrays, TriMesh
from saearth.writers.txd import Texture

PREFIX = "sae_a"
MIN_PX = 1
"""Looks are not repeated inside their cells: each is used one band tall."""


def _has_alpha(t) -> bool:  # type: ignore[no-untyped-def]
    if isinstance(t, Texture):
        return bool(t.has_alpha)
    return bool(getattr(t, "flags", 0) & 0x01)


def _rgba(t):  # type: ignore[no-untyped-def]
    if isinstance(t, Texture):
        return np.frombuffer(bytes(t.pixels), dtype=np.uint8).reshape(t.height, t.width, 4)
    return decode_rgba(t, 0)


def candidates(looks, biz_textures) -> set[str]:  # type: ignore[no-untyped-def]
    """Texture names the atlas takes: the facades' ground-floor bay looks, the flat
    pane looks and the business fronts' textures, without alpha."""
    names = set()
    for key, spec in looks.specs.items():
        kind, _, rest = key.partition("/")
        if kind == "p":
            # The flat lit-pane and lit-window looks: on the pages beside the bays, so
            # they add no material of their own to a tile (docs/spikes/47).
            names.add(spec.texture)
            continue
        if kind != "f":
            continue
        band = rest.partition("/")[2].partition("@")[0]
        if band in BAND_KINDS:
            names.add(spec.texture)
    for t in biz_textures:
        if not _has_alpha(t):
            names.add(t.name)
    return names


def plan(facade_plan, building_meshes, biz_textures, biz_parts):  # type: ignore[no-untyped-def]
    """(the atlas plan or None, note). Changes ``facade_plan.textures``: the atlased
    looks leave it and the pages join it."""
    by_name = {t.name: t for t in facade_plan.textures}
    want = sorted(
        n
        for n in candidates(facade_plan.looks, biz_textures)
        if n in by_name and not _has_alpha(by_name[n])
    )
    if not want:
        return None, "building atlas: nothing to atlas"
    uses: dict[str, int] = {}
    names = building_meshes.look_names
    looks = facade_plan.looks
    for tile_mesh in building_meshes.tiles.values():
        used = {looks[names[int(i)]].texture for i in np.unique(np.asarray(tile_mesh.face_looks))}
        for n in used:
            uses[n] = uses.get(n, 0) + 1
    for faces in biz_parts.values():
        for n in set(faces.textures):
            uses[n] = uses.get(n, 0) + 1
    images = {n: _rgba(by_name[n]) for n in want}
    sizes = {n: (int(images[n].shape[1]), int(images[n].shape[0])) for n in want}
    atlas_plan = gatlas.plan_atlas(sizes, uses, prefix=PREFIX, min_px=MIN_PX)
    pages = []
    for i, name in enumerate(atlas_plan.pages):
        img = gatlas.compose_page(atlas_plan, i, images)
        pages.append(Texture(name, img.shape[1], img.shape[0], img.tobytes()))
    taken = set(want)
    facade_plan.textures[:] = [t for t in facade_plan.textures if t.name not in taken] + pages
    fill = ", ".join(
        f"{w}x{h} {f:.0%}"
        for (w, h), f in zip(atlas_plan.page_sizes, gatlas.page_fill(atlas_plan), strict=True)
    )
    note = (
        f"building atlas: {len(want)} looks (ground-floor bays, business fronts) on "
        f"{len(pages)} pages ({fill})"
    )
    return atlas_plan, note


def apply(mesh: TriMesh, atlas_plan) -> TriMesh:  # type: ignore[no-untyped-def]
    """``mesh`` with its atlased looks cut to their cells and mapped onto the pages."""
    if atlas_plan is None:
        return mesh
    src = MeshArrays.from_trimesh(mesh)
    arr = gatlas.apply_atlas(src, atlas_plan)
    if arr is src:
        return mesh
    assert arr.uvs is not None
    return TriMesh(
        positions=[tuple(p) for p in arr.positions.tolist()],
        triangles=[tuple(t) for t in arr.triangles.tolist()],
        uvs=[tuple(u) for u in arr.uvs.tolist()],
        colors=None if arr.colors is None else [tuple(c) for c in arr.colors.tolist()],
        materials=list(arr.materials),
        face_materials=arr.face_materials.tolist(),
    )


def check_unatlased(mesh, atlas_plan, name: str) -> None:  # type: ignore[no-untyped-def]
    """Raise when a written model still names a look that went into the atlas (that
    texture is no longer in the map's dictionary: it would draw white)."""
    if atlas_plan is None:
        return
    mats = mesh.materials if isinstance(mesh, MeshArrays) else mesh.material_list()
    left = sorted({m.texture for m in mats if m.texture in atlas_plan.cells})
    if left:
        raise ValueError(f"{name} still uses atlased textures {left[:5]}")
