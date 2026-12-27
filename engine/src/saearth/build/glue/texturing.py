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
    table: dict = field(default_factory=dict)
    """The stock look table (repeats of the structure looks)."""
    ground_look: dict = field(default_factory=dict)
    """Surface class -> ground look drawn (``groundlook.GROUND_LOOK``, or the biome's
    table, ``biome.Biome.ground_look_table``)."""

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
    structure_looks=(),
    ground_look=None,
    fields=None,
    markings=rl.DEFAULT_MARKINGS,
    right_hand=True,
    extra_ground=(),
    opaque_looks=(),
) -> Texturing:
    """``extra_ground``: ground looks drawn though no cell has them (the channels'
    bed and banks, ``channelbank``; the car parks' bay lines, ``baylines``);
    ``opaque_looks``: of those, the ones written without their alpha channel (the
    stock line decal of the bay lines, whose pieces cover only the line).
    ``ground_look``: surface class -> look (the biome's table; ``GROUND_LOOK`` when
    None); ``fields``: the farmland layer per cell (``farmland``), for the classes the
    ground is drawn as under roads; ``markings``: the road-marking style
    (``roadlook.MARKINGS``, from the locale); ``right_hand``: the driving side (the
    markings are mirrored on the left)."""
    t0 = time.time()
    table = load_look_table()
    ground_look = dict(gl.GROUND_LOOK if ground_look is None else ground_look)
    road_looks = tuple(road_meshes.look_names) if road_meshes is not None else ()
    base_needed = {rl.base_look(lk) for lk in road_looks}
    rail_lines = list(rail_lines)
    rail_looks = RAIL_LOOKS if rail_lines else ()
    wanted = (
        set(ground_look.values())
        | set(extra_ground)
        | base_needed
        | {AIRFIELD_LOOK, rl.SKIRT_LOOK, rl.VERGE_BASE_LOOK}
        | set(rail_looks)
        | set(structure_looks)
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
    bed = None if water is None else water.class_bed
    creek = None if water is None else water.creek_cells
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
            creek=creek,
            paved_rings=paved_rings,
            yards=True,
            rail_lines=rail_lines,
            fields=fields,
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
        creek=creek,
        paved_rings=paved_rings,
        yards=True,
        fields=fields,
    )
    without_road = gsurfaces.classify_surfaces(heights, spacing, layers_nr).classes
    appearance = gl.appearance_classes(surface_grid.classes, without_road, ground_look)
    ground_looks = sorted(
        {ground_look[gsurfaces.Surface(int(c))] for c in np.unique(appearance)} | set(extra_ground)
    )
    means = {}
    periods = {}
    for look in ground_looks:
        rgba = decode_rgba(stock[look], 0).reshape(-1, 4).astype(np.float64)
        means[look] = rgba[:, :3].mean(axis=0)
        periods[look] = gl.snap_period(table[look].metres)
    tints = {lk: table[lk].tint for lk in ground_looks if table[lk].tint is not None}
    looks = gl.LookSet.build(means, periods, tints)  # type: ignore[arg-type]
    cell_looks = gl.look_indices(appearance, looks, ground_look)
    cell_rgb = gl.cell_colours(cell_looks, looks)
    node_rgb = gl.node_colours(cell_rgb)
    shade = gl.hillshade(heights, spacing, sun)
    textures: list = []
    ground_names = {}
    extra = [rl.VERGE_BASE_LOOK] if rl.VERGE_BASE_LOOK not in ground_looks else []
    struct_extra = [lk for lk in sorted(set(structure_looks)) if lk not in ground_looks]
    for look in [*ground_looks, AIRFIELD_LOOK, rl.SKIRT_LOOK, *extra, *rail_looks, *struct_extra]:
        name = _tex_name("sae_g_", look)
        ground_names[look] = name
        if look in opaque_looks:
            textures.append(opaque_texture(stock[look], name))
            continue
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
        lines = rl.look_lines(look, width, markings, right_hand=right_hand)
        size = COMPOSED_SIZE if lines else PLAIN_SIZE
        img = rl.compose_road(
            rgba, table[base].metres, width, lines, size=size, dash_on=rl.MARKINGS[markings].dash_on
        )
        textures.append(Texture(name, size, size, img.tobytes()))
        composed += 1
    note = (
        f"textures: {len(ground_looks)} ground looks "
        + ", ".join(f"{lk}={table[lk].texture}" for lk in ground_looks)
        + f"; {composed} road textures composed ({markings} markings"
        + ("" if right_hand else ", mirrored for the left")
        + ") on "
        + ", ".join(sorted(f"{b}={table[b].texture}" for b in base_needed if b in table))
        + f"; airfield {table[AIRFIELD_LOOK].texture}, sides {table[rl.SKIRT_LOOK].texture}"
        + "".join(f", {lk} {table[lk].texture}" for lk in rail_looks)
        + "".join(f", {lk} {table[lk].texture}" for lk in struct_extra)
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
        dict(table),
        ground_look,
    )


def opaque_texture(t: EncodedTexture, name: str) -> Texture:
    """A stock texture under ``name`` with its alpha channel dropped (every pixel
    opaque, its colour kept): for a decal drawn on pieces that cover only its painted
    part (the bay lines)."""
    rgba = np.array(decode_rgba(t, 0), dtype=np.uint8).reshape(t.height, t.width, 4)
    rgba[..., 3] = 255
    return Texture(name, t.width, t.height, rgba.tobytes())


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
        positions=g.positions,
        triangles=[tuple(t) for t in g.triangles.tolist()],
        uvs=g.uvs,
        colors=[tuple(c) for c in g.colors.tolist()],
        materials=[mats[i] for i in used],
        face_materials=[remap[int(i)] for i in g.face_looks],
    )


def channel_mesh(tex: Texturing, part, shift) -> TriMesh:
    """The channels' finer ground of one tile (``channelbank.ChannelTile``): each face
    drawn as the ground under it (``groundlook.draped_look``), banks too, so a lawn or
    a wood floor runs down to the water; the faces under the water and dry beds as
    ``river_bed`` (plain stones: a dry bed reads as a stony line, not a dark one) and the
    wet strip along the waterline as ``creek_bed`` (the stones tinted dark), in their own
    colour and the hill shading."""
    tris = part.positions[part.triangles]
    look = gl.draped_look(
        tris, tex.spacing, tex.origin, tex.cell_looks, tex.node_rgb, tex.shade, tex.looks
    )
    face_looks = look.face_looks.copy()
    colors = look.colors.copy()
    uvs = look.uvs.copy()
    table = tex.ground_look or gl.GROUND_LOOK
    for kinds, surface in (
        ((2, 4), gsurfaces.Surface.RIVER_BED),
        ((3,), gsurfaces.Surface.CREEK_BED),
    ):
        name = table.get(surface, gl.GROUND_LOOK[surface])
        sel = np.flatnonzero(np.isin(part.kinds, kinds))
        if sel.size == 0 or name not in tex.looks.names:
            continue
        li = tex.looks.index(name)
        own = gl.draped_look(
            tris[sel],
            tex.spacing,
            tex.origin,
            np.full_like(tex.cell_looks, li),
            np.broadcast_to(tex.looks.target_colours()[li], tex.node_rgb.shape),
            tex.shade,
            tex.looks,
        )
        face_looks[sel] = li
        colors[sel] = own.colors
        uvs[sel] = own.uvs
    used = sorted({int(i) for i in face_looks})
    remap = {old: new for new, old in enumerate(used)}
    n = len(face_looks)
    s = np.asarray(shift, dtype=np.float64)
    pos = (tris - s).reshape(-1, 3)
    return TriMesh(
        positions=[tuple(p) for p in pos.tolist()],
        triangles=[(3 * i, 3 * i + 1, 3 * i + 2) for i in range(n)],
        uvs=[tuple(u) for u in uvs.reshape(-1, 2).tolist()],
        colors=[tuple(int(v) for v in c) for c in colors.reshape(-1, 4).tolist()],
        materials=[Material(texture=tex.ground_names[tex.looks.names[i]]) for i in used],
        face_materials=[remap[int(i)] for i in face_looks],
    )


def area_mesh(tex: Texturing, part, shift, look: str, *, own_colours: bool = False) -> TriMesh:
    """A draped area (car park) part drawn with one ground look; neutral vertex colours,
    or the part's own with ``own_colours`` (a tinted look: an old railway's rust)."""
    fields = part.trimesh_fields(shift)
    n = len(fields["positions"])
    return TriMesh(
        positions=fields["positions"],
        triangles=fields["triangles"],
        uvs=fields["uvs"],
        colors=fields["colors"]
        if own_colours
        else [(ROAD_NEUTRAL, ROAD_NEUTRAL, ROAD_NEUTRAL, 255)] * n,
        material=Material(texture=tex.ground_names[look]),
    )


def road_mesh(tex: Texturing, part, shift, airfield: bool = False, deck: bool = False) -> TriMesh:
    """A road (or airfield) tile part with its looks as materials; neutral colours.
    Verge faces take the look, tint and shade of the ground cell under them, and so do
    the retaining faces of a road on the ground (not a ``deck``) on a rock cell."""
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
    rock_look = (tex.ground_look or gl.GROUND_LOOK).get(gsurfaces.Surface.ROCK, "rock")
    if (
        not airfield
        and not deck
        and tex.spacing > 0
        and rl.SKIRT_LOOK in tex.road_look_names
        and rock_look in tex.looks.names
    ):
        # A retaining face of a road on the ground that stands on a rock cut is drawn
        # as that rock: in concrete its triangles stood out of the cut as pale shapes
        # (docs/spikes/116). Deck sides and faces on other ground stay concrete.
        skirt = tex.road_look_names.index(rl.SKIRT_LOOK)
        sel = np.flatnonzero(faces == skirt)
        if sel.size:
            tris = part.triangles[sel]
            pos = part.positions[tris]
            look = gl.draped_look(
                pos, tex.spacing, tex.origin, tex.cell_looks, tex.node_rgb, tex.shade, tex.looks
            )
            rock = tex.looks.index(rock_look)
            period = float(tex.looks.periods[rock])
            colors = list(colors)
            uvs = list(uvs)
            for k, face in enumerate(sel.tolist()):
                if int(look.face_looks[k]) != rock:
                    continue
                verge_names[face] = tex.ground_names[rock_look]
                # A wall: u along it, v up it (world metres over the look's repeat).
                d = pos[k, :, :2].max(axis=0) - pos[k, :, :2].min(axis=0)
                ax = 0 if d[0] >= d[1] else 1
                for j in range(3):
                    v = int(tris[k, j])
                    colors[v] = tuple(int(c) for c in look.colors[k, j])
                    uvs[v] = (float(pos[k, j, ax]) / period, float(pos[k, j, 2]) / period)
    names = []
    for i, f in enumerate(faces):
        f = int(f)
        if i in verge_names:
            names.append(verge_names[i])
        elif airfield or f == NO_LOOK or f >= len(tex.road_look_names):
            names.append(tex.ground_names[AIRFIELD_LOOK])
        else:
            names.append(tex.road_names[tex.road_look_names[f]])
    triangles = list(fields["triangles"])
    if not airfield and rl.SKIRT_LOOK in tex.road_look_names:
        # Retaining faces and deck sides are walls: drawn from both sides, so one seen
        # from behind (a wing wall beside a deck end, a face under a raised edge) is
        # not see-through. Collision is unchanged (built from the plain road mesh).
        skirt = tex.road_look_names.index(rl.SKIRT_LOOK)
        back = [k for k, f in enumerate(faces) if int(f) == skirt]
        triangles += [tuple(fields["triangles"][k][::-1]) for k in back]
        names += [names[k] for k in back]
    order = sorted(set(names))
    index = {n: i for i, n in enumerate(order)}
    return TriMesh(
        positions=fields["positions"],
        triangles=triangles,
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
    """Field and rock colours of the ring from the textures they stand for: the
    map's open-ground and rock looks (the biome's, docs/spikes/63)."""
    out = {}
    table = tex.ground_look or gl.GROUND_LOOK
    field = table.get(gsurfaces.Surface.FIELD, "grass_field")
    rock = table.get(gsurfaces.Surface.ROCK, "rock")
    for key, look in (("field", field), ("rock", rock)):
        if look in tex.looks.names:
            out[key] = tuple(float(v) for v in tex.looks.means[tex.looks.index(look)])
    return out


def encoded(t) -> bool:
    return isinstance(t, EncodedTexture)


STRUCTURE_SUN = np.array([0.45, -0.55, 0.70])
"""Fixed light for the structures' vertex shading (faces are not shared)."""
STRUCTURE_RGB = {
    "concrete": (150, 148, 140),
    "barrier": (170, 168, 160),
    "guardrail": (176, 178, 182),
    "steel": (96, 100, 104),
}
"""Vertex colours of the structure roles when the map is not textured."""


def _structure_shade(pos):
    tri = pos.reshape(-1, 3, 3)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None]
    sun = STRUCTURE_SUN / np.linalg.norm(STRUCTURE_SUN)
    return 0.72 + 0.28 * np.clip(n @ sun, 0.0, 1.0)


STAND_IN_ROLES = ("concrete", "barrier", "steel")
"""Structure looks the stand-ins keep (piers, abutments, parapets, girders; not the
thin guardrails), docs/spikes/28-town-draw-calls.md."""


def stand_in_structures(structures, part, shift, brightness: float = 1.0):  # type: ignore[no-untyped-def]
    """The tile's piers, parapets and girders in vertex colours for its stand-in (None
    when it has none)."""
    from dataclasses import replace as _replace

    roles = np.array([structures.look_names[int(k)] for k in part.face_looks], dtype=object)
    sel = np.isin(roles, STAND_IN_ROLES)
    if not sel.any():
        return None
    corners = np.repeat(sel, 3)
    keep = _replace(
        part,
        positions=part.positions[corners],
        triangles=np.arange(3 * int(sel.sum()), dtype=np.int64).reshape(-1, 3),
        uvs=part.uvs[corners],
        face_looks=part.face_looks[sel],
    )
    return structure_mesh(None, structures, keep, shift, brightness)


def structure_mesh(tex, structures, part, shift, brightness: float = 1.0) -> TriMesh:
    """A tile's bridge and roadside structures (``saearth.generate.bridges``) as a
    textured mesh (``tex``) or, without textures, in vertex colours."""
    pos = part.positions - np.asarray(shift, dtype=np.float64)
    shade = np.repeat(_structure_shade(part.positions), 3)
    roles = [structures.look_names[int(k)] for k in part.face_looks]
    if tex is None:
        cols = []
        for k, role in enumerate(roles):
            r, g, b = STRUCTURE_RGB[role]
            for j in range(3):
                s_ = shade[k * 3 + j] * brightness
                cols.append((int(r * s_), int(g * s_), int(b * s_), 255))
        return TriMesh(
            positions=pos,
            triangles=[tuple(t) for t in part.triangles.tolist()],
            colors=cols,
        )
    uvs = part.uvs.copy()
    looks = [structures.looks[role] for role in roles]
    names = [tex.ground_names[look] for look in looks]
    corners = 3 * len(roles)
    if uvs.dtype == np.float64 and corners <= len(uvs):
        # Each corner's UV over its look's repeat: the same divisions, all at once.
        metres = np.repeat(np.array([float(tex.table[look].metres) for look in looks]), 3)
        height = np.repeat(np.array([float(tex.table[look].height_m) for look in looks]), 3)
        uvs[:corners, 0] = part.uvs[:corners, 0] / metres
        uvs[:corners, 1] = part.uvs[:corners, 1] / height
    else:
        for k, look in enumerate(looks):
            spec = tex.table[look]
            sl = slice(k * 3, k * 3 + 3)
            uvs[sl, 0] = part.uvs[sl, 0] / spec.metres
            uvs[sl, 1] = part.uvs[sl, 1] / spec.height_m
    # Keep UVs small: shift by whole repeats, one shift per texture in the tile so the
    # corners neighbouring triangles share stay equal (they are welded into one vertex
    # when the model is written, ``writers.mesh.weld``).
    tri_uv = uvs.reshape(-1, 3, 2)
    name_arr = np.asarray(names, dtype=object)
    for name in sorted(set(names)):
        sel = name_arr == name
        tri_uv[sel] -= np.floor(tri_uv[sel].reshape(-1, 2).min(axis=0))
    uvs = tri_uv.reshape(-1, 2)
    v = np.clip(np.rint(ROAD_NEUTRAL * shade), 0, 255).astype(int)
    order = sorted(set(names))
    index = {n: i for i, n in enumerate(order)}
    return TriMesh(
        positions=pos,
        triangles=[tuple(t) for t in part.triangles.tolist()],
        uvs=uvs,
        colors=[(int(c), int(c), int(c), 255) for c in v.tolist()],
        materials=[Material(texture=t) for t in order],
        face_materials=[index[t] for t in names],
    )


def structure_collision(part, shift) -> TriMesh:
    pos = part.positions - np.asarray(shift, dtype=np.float64)
    return TriMesh(
        positions=pos,
        triangles=[tuple(t) for t in part.triangles.tolist()],
        colors=[(128, 128, 128, 255)] * pos.shape[0],
    )
