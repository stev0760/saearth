"""Ground and road textures for the real-terrain spike (``realterrain.py --textures``).

Glue between the spike and the engine modules that do the work:

- ``saearth.catalog.looks``: which stock texture each look uses (names in
  ``data/textures/stock-looks.txt``) and reading them from the user's gta3.img;
- ``saearth.generate.groundlook``: look per terrain cell, tile mesh split by look,
  tints, stand-in colours;
- ``saearth.generate.roadlook``: road looks and the composed road textures.

Everything taken from the game goes only into the build folder (one map TXD,
``saeground.txd``, beside the tile models). Throwaway spike code.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from saearth.catalog.looks import gather_textures, load_look_table
from saearth.catalog.txdread import decode_rgba
from saearth.generate import groundlook as gl
from saearth.generate import roadlook as rl
from saearth.generate import surfaces as gsurfaces
from saearth.generate._roadmesh import NO_LOOK
from saearth.writers.mesh import Material, TriMesh
from saearth.writers.txd import EncodedTexture, Texture, write_txd

TXD_NAME = "saeground"
ROAD_NEUTRAL = 128
COMPOSED_SIZE = 512
PLAIN_SIZE = 256
AIRFIELD_LOOK = "concrete"
RAIL_LOOKS = ("ballast", "track")
"""Railway bed looks (``realterrain.py --rail``): drawn by ``area_mesh``."""


@dataclass
class Texturing:
    looks: gl.LookSet
    cell_looks: np.ndarray
    node_rgb: np.ndarray
    shade: np.ndarray
    cell_rgb: np.ndarray
    ground_names: dict[str, str]
    road_names: dict[str, str]
    """Road look -> texture name in the map TXD."""
    road_look_names: tuple[str, ...]
    textures: list = field(default_factory=list)
    note: str = ""
    spacing: float = 0.0
    origin: tuple[float, float] = (0.0, 0.0)
    """The ground grid, so verges can take the look of the ground under them."""

    def material(self, texture: str) -> Material:
        return Material(texture=texture)


def _tex_name(prefix: str, look: str) -> str:
    return (prefix + look)[:31]


def prepare(
    install,
    heights,
    spacing,
    origin,
    sun,
    prop_features,
    road_graph,
    building_set,
    water,
    surface_grid,
    road_meshes,
    paved_rings=(),
    rail_lines=(),
) -> Texturing:
    t0 = time.time()
    table = load_look_table()
    road_looks = tuple(road_meshes.look_names) if road_meshes is not None else ()
    base_needed = {rl.base_look(lk) for lk in road_looks}
    rail_lines = list(rail_lines)
    rail_looks = RAIL_LOOKS if rail_lines else ()
    wanted = (
        set(gl.GROUND_LOOK.values())
        | base_needed
        | {AIRFIELD_LOOK, rl.SKIRT_LOOK, rl.VERGE_BASE_LOOK}
        | set(rail_looks)
    )
    stock, problems = gather_textures(Path(install), table, wanted)
    missing = sorted(wanted - set(stock))
    if missing:
        raise SystemExit(f"stock textures missing for looks {missing}: {problems}")
    # Surface classes with and without the road layer (UNDER_ROAD cells take the latter).
    forest = None
    if prop_features is not None:
        from saearth.generate import props as gprops

        forest = gprops.forest_weight(prop_features, origin, spacing, heights.shape)
    rings = [] if building_set is None else [(b.outer, *b.holes) for b in building_set.buildings]
    bed = None if water is None else water.bed
    if surface_grid is None:
        layers = gsurfaces.ground_layers(
            heights.shape,
            origin,
            spacing,
            features=prop_features,
            forest=forest,
            graph=road_graph,
            building_rings=rings,
            bed=bed,
            paved_rings=paved_rings,
            yards=True,
            rail_lines=rail_lines,
        )
        surface_grid = gsurfaces.classify_surfaces(heights, spacing, layers)
    layers_nr = gsurfaces.ground_layers(
        heights.shape,
        origin,
        spacing,
        features=prop_features,
        forest=forest,
        graph=None,
        building_rings=rings,
        bed=bed,
        paved_rings=paved_rings,
        yards=True,
    )
    without_road = gsurfaces.classify_surfaces(heights, spacing, layers_nr).classes
    appearance = gl.appearance_classes(surface_grid.classes, without_road)
    ground_looks = sorted(
        {gl.GROUND_LOOK[gsurfaces.Surface(int(c))] for c in np.unique(appearance)}
    )
    means = {}
    periods = {}
    for look in ground_looks:
        rgba = decode_rgba(stock[look], 0).reshape(-1, 4).astype(np.float64)
        means[look] = rgba[:, :3].mean(axis=0)
        periods[look] = gl.snap_period(table[look].metres)
    tints = {lk: table[lk].tint for lk in ground_looks if table[lk].tint is not None}
    looks = gl.LookSet.build(means, periods, tints)  # type: ignore[arg-type]
    cell_looks = gl.look_indices(appearance, looks)
    cell_rgb = gl.cell_colours(cell_looks, looks)
    node_rgb = gl.node_colours(cell_rgb)
    shade = gl.hillshade(heights, spacing, sun)
    textures: list = []
    ground_names = {}
    extra = [rl.VERGE_BASE_LOOK] if rl.VERGE_BASE_LOOK not in ground_looks else []
    for look in [*ground_looks, AIRFIELD_LOOK, rl.SKIRT_LOOK, *extra, *rail_looks]:
        name = _tex_name("sae_g_", look)
        ground_names[look] = name
        textures.append(stock[look].renamed(name))
    # Road textures composed from the stock bases (in memory, written to the build only).
    road_names = {}
    widths = rl.nominal_widths(road_graph.edges) if road_graph is not None else {}
    composed = 0
    for look in road_looks:
        if look == rl.SKIRT_LOOK:
            road_names[look] = ground_names[rl.SKIRT_LOOK]
            continue
        if look == rl.VERGE_LOOK:
            road_names[look] = ground_names[rl.VERGE_BASE_LOOK]
            continue
        base = rl.base_look(look)
        rgba = decode_rgba(stock[base], 0)
        name = _tex_name("sae_r_", look)
        road_names[look] = name
        if look.startswith("track"):
            img = rl.across_texture(rgba)
            textures.append(Texture(name, img.shape[1], img.shape[0], img.tobytes()))
            continue
        width = widths.get(look, 10.0)
        lines = rl.look_lines(look, width)
        size = COMPOSED_SIZE if lines else PLAIN_SIZE
        img = rl.compose_road(
            rgba, table[base].metres, width, lines, size=size, dash_on=rl.MARKINGS["us"].dash_on
        )
        textures.append(Texture(name, size, size, img.tobytes()))
        composed += 1
    note = (
        f"textures: {len(ground_looks)} ground looks "
        + ", ".join(f"{lk}={table[lk].texture}" for lk in ground_looks)
        + f"; {composed} road textures composed on "
        + ", ".join(sorted(f"{b}={table[b].texture}" for b in base_needed if b in table))
        + f"; airfield {table[AIRFIELD_LOOK].texture}, sides {table[rl.SKIRT_LOOK].texture}"
        + "".join(f", {lk} {table[lk].texture}" for lk in rail_looks)
        + f"; {len(textures)} textures in {TXD_NAME}.txd"
        + (f"; problems {problems}" if problems else "")
        + f"; {time.time() - t0:.1f} s"
    )
    return Texturing(
        looks,
        cell_looks,
        node_rgb,
        shade,
        cell_rgb,
        ground_names,
        road_names,
        road_looks,
        textures,
        note,
        float(spacing),
        (float(origin[0]), float(origin[1])),
    )


def write(tex: Texturing, models: Path) -> int:
    path = models / f"{TXD_NAME}.txd"
    write_txd(tex.textures, path)
    return path.stat().st_size


def ground_mesh(tex: Texturing, heights, spacing, origin, row0, col0, steps, shift) -> TriMesh:
    g = gl.ground_tile(
        heights,
        spacing,
        origin,
        row0,
        col0,
        steps,
        tex.cell_looks,
        tex.node_rgb,
        tex.shade,
        tex.looks,
        shift,
    )
    mats = [Material(texture=tex.ground_names[n]) for n in tex.looks.names]
    used = sorted(set(int(i) for i in g.face_looks))
    remap = {old: new for new, old in enumerate(used)}
    return TriMesh(
        positions=[tuple(p) for p in g.positions.tolist()],
        triangles=[tuple(t) for t in g.triangles.tolist()],
        uvs=[tuple(u) for u in g.uvs.tolist()],
        colors=[tuple(c) for c in g.colors.tolist()],
        materials=[mats[i] for i in used],
        face_materials=[remap[int(i)] for i in g.face_looks],
    )


def area_mesh(tex: Texturing, part, shift, look: str) -> TriMesh:
    """A draped area (car park) part drawn with one ground look."""
    fields = part.trimesh_fields(shift)
    n = len(fields["positions"])
    return TriMesh(
        positions=fields["positions"],
        triangles=fields["triangles"],
        uvs=fields["uvs"],
        colors=[(ROAD_NEUTRAL, ROAD_NEUTRAL, ROAD_NEUTRAL, 255)] * n,
        material=Material(texture=tex.ground_names[look]),
    )


def road_mesh(tex: Texturing, part, shift, airfield: bool = False) -> TriMesh:
    """A road (or airfield) tile part with its looks as materials; neutral colours.
    Verge faces take the look, tint and shade of the ground cell under them."""
    fields = part.trimesh_fields(shift)
    faces = part.face_looks()
    n = len(fields["positions"])
    colors = [(ROAD_NEUTRAL, ROAD_NEUTRAL, ROAD_NEUTRAL, 255)] * n
    uvs = fields["uvs"]
    verge_names: dict[int, str] = {}
    if not airfield and tex.spacing > 0 and rl.VERGE_LOOK in tex.road_look_names:
        verge = tex.road_look_names.index(rl.VERGE_LOOK)
        sel = np.flatnonzero(faces == verge)
        if sel.size:
            tris = part.triangles[sel]
            look = gl.draped_look(
                part.positions[tris],
                tex.spacing,
                tex.origin,
                tex.cell_looks,
                tex.node_rgb,
                tex.shade,
                tex.looks,
            )
            colors = list(colors)
            uvs = list(uvs)
            for k, face in enumerate(sel.tolist()):
                verge_names[face] = tex.ground_names[tex.looks.names[int(look.face_looks[k])]]
                for j in range(3):
                    v = int(tris[k, j])
                    colors[v] = tuple(int(c) for c in look.colors[k, j])
                    uvs[v] = (float(look.uvs[k, j, 0]), float(look.uvs[k, j, 1]))
    names = []
    for i, f in enumerate(faces):
        f = int(f)
        if i in verge_names:
            names.append(verge_names[i])
        elif airfield or f == NO_LOOK or f >= len(tex.road_look_names):
            names.append(tex.ground_names[AIRFIELD_LOOK])
        else:
            names.append(tex.road_names[tex.road_look_names[f]])
    order = sorted(set(names))
    index = {n: i for i, n in enumerate(order)}
    return TriMesh(
        positions=fields["positions"],
        triangles=fields["triangles"],
        uvs=uvs,
        colors=colors,
        materials=[Material(texture=t) for t in order],
        face_materials=[index[t] for t in names],
    )


def lod_colours(tex: Texturing, stride: int, brightness: float) -> np.ndarray:
    """Full node-grid colour array whose every ``stride``-th node holds the stand-in
    colour (box-filtered look colours times shade, at vertex-colour brightness)."""
    lod = gl.lod_colours(tex.cell_rgb, stride)
    rows, cols = tex.shade.shape
    out = np.zeros((rows, cols, 3), dtype=np.uint8)
    sh = tex.shade[::stride, ::stride][..., None]
    vals = np.clip(np.rint(lod * sh * brightness), 0, 255).astype(np.uint8)
    out[::stride, ::stride] = vals
    return out


def ring_bases(tex: Texturing) -> dict[str, tuple[float, float, float]]:
    """Field and rock colours of the ring from the textures they stand for."""
    out = {}
    for key, look in (("field", "grass_field"), ("rock", "rock")):
        if look in tex.looks.names:
            out[key] = tuple(float(v) for v in tex.looks.means[tex.looks.index(look)])
    return out


def encoded(t) -> bool:
    return isinstance(t, EncodedTexture)
