"""Textured stand-ins (docs/spikes/27-performance-and-distance.md): the picture of the
core (``saearth.generate.lodlook``) drawn from this build's layers, the stand-in meshes
mapped onto it, and the stand-in texture dictionary.

Glue between the build's layers and the engine's look rules, like the rest of
``saearth.build.glue``.
"""

from __future__ import annotations

import numpy as np

from saearth.generate import lodlook
from saearth.writers.mesh import Material, MeshArrays, TriMesh
from saearth.writers.txd import Texture, write_txd

TXD_NAME = "saelod"
CANOPY_TEXTURE = "sael_canopy"
CANOPY_SIZE = 8
"""The crown texture is one flat colour (the trees' leaf textures' mean): a pattern
repeated over the crowns read as a plaid from the air (docs/spikes/28-town-draw-calls.md);
light and shade come from the crown's vertex colours and the game's light."""
TREE_LIGHT = 1.0
"""The crowns take the stand trees' material lighting (``treekit.TREE_LIGHT``), so the
game's ambient light changes them as it changes the trees, at noon and at dusk."""
ROAD_FALLBACK = (96, 96, 92)


def _mean(tex, look, fallback):  # type: ignore[no-untyped-def]
    if look in tex.looks.names:
        return tuple(int(v) for v in tex.looks.means[tex.looks.index(look)])
    return fallback


def picture(
    tex, road_graph, building_set, building_colours, paved_rings, rail_lines, far_water=None
):  # type: ignore[no-untyped-def]
    """The core's stand-in picture (north up, RGBA) in game colours. ``far_water``:
    ``channelbank.far_cells`` (narrow streams painted as water or bed, docs/spikes/110),
    or None."""
    # The ground colour at each height node: the mean of the cells around it, shaded,
    # as the stand-in's vertex colours have it (texturing.lod_colours) but at every node.
    cells = np.asarray(tex.cell_rgb, dtype=np.float64)
    pad = np.pad(cells, ((1, 1), (1, 1), (0, 0)), mode="edge")
    node = (pad[:-1, :-1] + pad[1:, :-1] + pad[:-1, 1:] + pad[1:, 1:]) / 4.0
    node = node * np.asarray(tex.shade, dtype=np.float64)[..., None]
    img = lodlook.ground_picture(node, tex.spacing)
    if far_water is not None:
        img = _paint_streams(img, far_water)
    road = _mean(tex, "tarmac_minor", ROAD_FALLBACK)
    roads = []
    if road_graph is not None:
        for e in road_graph.edges:
            if not e.for_vehicles or e.tunnel:
                continue
            roads.append((np.asarray(e.points, dtype=np.float64), e.width_m / 2.0, road))
    paved_c = _mean(tex, "paved", road)
    ballast = _mean(tex, "ballast", (110, 104, 96))
    buildings = []
    if building_set is not None:
        for b in building_set.buildings:
            colour = (150, 132, 120)
            if building_colours is not None and b.id in building_colours:
                colour = tuple(int(v) for v in building_colours[b.id][1])
            buildings.append(((b.outer, *b.holes), colour))
    overlay = lodlook.Overlay(
        roads=roads,
        paved=[(r, paved_c) for r in paved_rings],
        buildings=buildings,
        rails=[(pts, half, ballast) for pts, half in rail_lines],
    )
    return lodlook.draw_overlay(img, overlay)


def _paint_streams(img, far_water):  # type: ignore[no-untyped-def]
    """Narrow streams over the ground colour, before roads and buildings: each pixel
    whose middle lies in a channel's water or a dry bed (``channelbank.far_cells``)."""
    from saearth.generate import channelbank
    from saearth.model import coords

    lo, m, cells = far_water
    size = img.shape[0]
    step = 2 * coords.CORE_HALF_M / size
    xs = -coords.CORE_HALF_M + step * (np.arange(size) + 0.5)
    ys = coords.CORE_HALF_M - step * (np.arange(size) + 0.5)
    c = np.clip(np.floor((xs - lo) / m).astype(np.int64), 0, cells.shape[1] - 1)
    r = np.clip(np.floor((ys - lo) / m).astype(np.int64), 0, cells.shape[0] - 1)
    kind = cells[r[:, None], c[None, :]]
    out = img.copy()
    out[kind == 1, :3] = channelbank.FAR_WATER_RGB
    out[kind == 2, :3] = channelbank.FAR_BED_RGB
    return out


def texture_name(index: int) -> str:
    return f"sael{index}"


def textured_ground(mesh: TriMesh, index: int) -> MeshArrays:
    """The stand-in's ground (grid and skirts) on its square of the picture, in neutral
    vertex colour."""
    pos = np.asarray(mesh.positions, dtype=np.float64)
    n = len(pos)
    return MeshArrays(
        positions=pos,
        triangles=np.asarray(mesh.triangles, dtype=np.int64),
        face_materials=np.zeros(len(mesh.triangles), dtype=np.int64),
        materials=(Material(texture=texture_name(index)),),
        uvs=lodlook.tile_uvs(pos[:, :2]),
        colors=np.tile(np.array([lodlook.NEUTRAL] * 3 + [255], dtype=np.uint8), (n, 1)),
    )


def textured_crowns(mesh: TriMesh) -> MeshArrays:
    """Crowns on the flat crown texture with the trees' lighting; their vertex colours
    are the trees' prelit colours (``saearth.generate.stands.crown_look``)."""
    pos = np.asarray(mesh.positions, dtype=np.float64)
    cols = np.asarray(mesh.colors, dtype=np.uint8)
    return MeshArrays(
        positions=pos,
        triangles=np.asarray(mesh.triangles, dtype=np.int64),
        face_materials=np.zeros(len(mesh.triangles), dtype=np.int64),
        materials=(Material(texture=CANOPY_TEXTURE, ambient=TREE_LIGHT, diffuse=TREE_LIGHT),),
        uvs=np.full((len(pos), 2), 0.5),
        colors=cols,
    )


def canopy_texture(colour: tuple[float, float, float] = (96.0, 110.0, 70.0)) -> Texture:
    """The crown texture: one flat colour, the leaf textures' mean (``crown_look``)."""
    c = [int(np.clip(round(v), 0, 255)) for v in colour]
    rgba = np.tile(np.array([c[0], c[1], c[2], 255], dtype=np.uint8), (CANOPY_SIZE, CANOPY_SIZE, 1))
    return Texture(CANOPY_TEXTURE, CANOPY_SIZE, CANOPY_SIZE, rgba.tobytes())


def leaf_mean(rgba) -> tuple[float, float, float]:  # type: ignore[no-untyped-def]
    """Mean colour of a leaf texture's opaque pixels (alpha at least 128, as the game's
    alpha test draws them); the whole texture's mean when none is opaque."""
    a = np.asarray(rgba, dtype=np.float64).reshape(-1, 4)
    keep = a[:, 3] >= 128
    pick = a[keep] if keep.any() else a
    m = pick[:, :3].mean(axis=0)
    return (float(m[0]), float(m[1]), float(m[2]))


def write(img, indices, models, canopy=None, extra=()) -> int:  # type: ignore[no-untyped-def]
    """The stand-in dictionary: one square per tile that has a stand-in, and the crown
    texture (``canopy``: its colour), and ``extra`` textures (the far land's canopy,
    docs/spikes/31). Returns its size in bytes."""
    textures = [
        Texture(
            texture_name(i),
            lodlook.PX_PER_TILE,
            lodlook.PX_PER_TILE,
            lodlook.tile_square(img, i).tobytes(),
            address_u="clamp",
            address_v="clamp",
        )
        for i in sorted(indices)
    ]
    textures.append(canopy_texture() if canopy is None else canopy_texture(canopy))
    textures.append(bays_texture())
    textures.extend(extra)
    path = models / f"{TXD_NAME}.txd"
    write_txd(textures, path)
    return path.stat().st_size


BAYS_TEXTURE = "sael_bays"
BAY_M = 3.0
"""One repeat of the stand-in wall texture: a bay of one storey with its window."""
BAYS_PX = 32
WINDOW = (slice(9, 24), slice(11, 22))
"""Rows and columns of the window in the bay texture."""
WINDOW_SHADE = 0.35
PLAIN_UV = (0.12, 0.12)
"""A point of the bay texture with no window: roofs and bridge parts take it."""


def bays_texture() -> Texture:
    """The stand-in buildings' wall texture (docs/spikes/28-town-draw-calls.md): white
    wall with one dark window per bay and storey, so a building mass reads as a building
    at 600 m; its colour comes from the vertex colours."""
    img = np.full((BAYS_PX, BAYS_PX), 255.0)
    img[WINDOW] = 255.0 * WINDOW_SHADE
    g = np.rint(img).astype(np.uint8)
    rgba = np.stack([g, g, g, np.full_like(g, 255)], axis=-1)
    return Texture(BAYS_TEXTURE, BAYS_PX, BAYS_PX, rgba.tobytes())


def bays_mean() -> float:
    rows = WINDOW[0].stop - WINDOW[0].start
    cols = WINDOW[1].stop - WINDOW[1].start
    return 1.0 - rows * cols * (1.0 - WINDOW_SHADE) / float(BAYS_PX * BAYS_PX)


def stand_in_masses(mesh: TriMesh, *, plain: bool = False) -> TriMesh:
    """Building masses (and bridge parts) of a stand-in on the bay texture: walls get a
    bay every ``BAY_M`` along and up, their colour raised by the texture's mean so they
    keep their colour on average; roofs and other near-flat faces take the plain wall
    point (their colour as it was). One material, the stand-in's second. ``plain``:
    every face on the plain point (bridge piers and parapets: no windows)."""
    pos = np.asarray(mesh.positions, dtype=np.float64)
    tri = np.asarray(mesh.triangles, dtype=np.int64)
    cols = (
        np.asarray(mesh.colors, dtype=np.float64)
        if mesh.colors is not None
        else np.full((len(pos), 4), 255.0)
    )
    p = pos[tri]  # (k, 3, 3)
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    length = np.linalg.norm(n, axis=1)
    n = n / np.maximum(length, 1e-12)[:, None]
    wall = (np.abs(n[:, 2]) < 0.5) & (not plain)
    d = np.stack([n[:, 1], -n[:, 0]], axis=1)
    d = d / np.maximum(np.linalg.norm(d, axis=1), 1e-12)[:, None]
    u = (p[:, :, 0] * d[:, None, 0] + p[:, :, 1] * d[:, None, 1]) / BAY_M
    v = -p[:, :, 2] / BAY_M
    uv = np.stack([u, v], axis=2)
    uv[~wall] = PLAIN_UV
    # Keep the numbers small: shift each triangle's UVs by whole repeats.
    uv[wall] -= np.floor(uv[wall].min(axis=1))[:, None, :]
    c = cols[tri].copy()
    c[wall, :, :3] = np.clip(np.rint(c[wall, :, :3] / bays_mean()), 0, 255)
    flat_pos = p.reshape(-1, 3)
    return TriMesh(
        positions=[tuple(x) for x in flat_pos.tolist()],
        triangles=[(3 * k, 3 * k + 1, 3 * k + 2) for k in range(len(tri))],
        uvs=[tuple(x) for x in uv.reshape(-1, 2).tolist()],
        colors=[tuple(int(v_) for v_ in x) for x in c.reshape(-1, 4).tolist()],
        materials=[Material(texture=BAYS_TEXTURE)],
        face_materials=[0] * len(tri),
    )


def plain_on_bays(arr: MeshArrays) -> MeshArrays:
    """``arr`` with every untextured material moved onto the bay texture's plain point
    (white there, so the colours read as before): the stand-in then draws its building
    masses, bridge parts and street-tree crowns as one material."""
    untextured = [m.texture is None for m in arr.materials]
    if not any(untextured):
        return arr
    bays = Material(texture=BAYS_TEXTURE)
    mats: list[Material] = []
    remap = []
    for m, plain in zip(arr.materials, untextured, strict=True):
        target = bays if plain else m
        if target not in mats:
            mats.append(target)
        remap.append(mats.index(target))
    faces = np.asarray(remap, dtype=np.int64)[arr.face_materials]
    n = arr.vertex_count
    uvs = np.zeros((n, 2)) + np.asarray(PLAIN_UV) if arr.uvs is None else arr.uvs.copy()
    plain_faces = np.asarray(untextured, dtype=bool)[arr.face_materials]
    # Vertices of untextured faces take the plain point (vertices are not shared
    # between pieces of different materials before the weld).
    uvs[np.unique(arr.triangles[plain_faces])] = PLAIN_UV
    return MeshArrays(
        positions=arr.positions,
        triangles=arr.triangles,
        face_materials=faces,
        materials=tuple(mats),
        uvs=uvs,
        colors=arr.colors,
        normals=arr.normals,
    )
