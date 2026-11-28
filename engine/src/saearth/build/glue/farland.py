"""The far land of a build: the scenic ring's two bands, the floor under the core, and
the far forest (docs/spikes/31-night-ground-ring.md).

Joins the build's layers (ring and core heights, the mapped woods, the stand trees'
crown colours and sizes) to the engine's rules (``saearth.ring.far`` for the no-gap
rule, ``saearth.ring.cover`` for the inferred cover and the canopy) and returns the
models to write. Glue like the rest of ``saearth.build.glue``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from rwfury import ColBounds, ColModel

from saearth.build import models as gmodels
from saearth.build.glue import lodtex
from saearth.generate import canopy as gcanopy
from saearth.generate import props as gprops
from saearth.model import coords
from saearth.ring import cover as rcover
from saearth.ring import far
from saearth.ring import landcover as rlandcover
from saearth.writers.mesh import Material, MeshArrays, join_arrays, weld
from saearth.writers.txd import Texture

SPECKLE_TEXTURE = "sael_canopyfar"
BELT_M = 600.0
"""The belt of crowns outside the core edge."""
BELT_NEAR_M = 200.0
"""Within this of the core edge the belt's crowns are the forest stand-ins' own
(the near stands' draw distance at factor 1)."""
BELT_SEGMENT_M = 750.0
"""Belt crowns are cut into models of this length along the edge."""
BELT_DISTANCE = 1500.0
"""Draw distance of a belt model: the forest stand-ins' (``forest_lod_distance``)."""
BELT_ANCHOR_INSET_M = 10.0
"""A belt model is placed this far inside the core edge, its bounds stretched to cover
its own position: the game draws nothing whose bounds lie wholly outside the world box
(docs/spikes/01-scenic-ring.md)."""
RIDGE_RISE_M = 4.0
RIDGE_PER_NODE = 6
RIDGE_SPREAD_M = 70.0
MODEL_VERTEX_CAP = 60000
FALLBACK_TREE_HEIGHT_M = sum(gcanopy.HEIGHT_M) / 2
FALLBACK_SPACING_M = 6.0
CROWN_EVERY = 7
"""As ``forest.CROWN_EVERY``: a forest stand-in crown stands for this many trees."""
BELT_TONE = 0.10
"""Belt crowns' tone spread (1 +- this): the forest stand-ins' 0.25 reads as near-black
crowns where the belt is seen close by, from the core's edge (docs/spikes/39)."""
BELT_CLUMP_RADIUS = 1.4
"""Radius of the outer belt's clump crowns over the stand-in crown's (was 1.6: blocky)."""
BELT_SHADES = (0.75, 0.92, 1.1)
BELT_LUMPY_SHADES = (0.92, 1.0)
"""The belt crowns' bottom, waist and top shades and their two lumpy rings' shades:
softer than the stand-ins' (0.55, 0.85, 1.15) and (0.85, 1.0), which are only seen
from beyond the stands' draw distance."""
CANOPY_DRAWN_GAIN = (1.05, 1.10, 0.80)
"""The near canopy as the game draws it at noon over the crown texture's mean colour
(measured on the stand trees, belt crowns and ring canopy in the spike 31 pictures,
before fog: about (50, 59, 26) over a texture of (48, 54, 34))."""
WATER_DRAWN = (72.0, 96.0, 88.0)
"""Water in the ring as drawn (the river surface in the spike 31 pictures)."""
BUILT_DRAWN = (105.0, 104.0, 96.0)
BUILT_TINT = 0.6
"""Built-up ring ground goes this far toward ``BUILT_DRAWN`` (roofs, streets, yards)."""
CANOPY_TONE = 0.12
"""Canopy vertex tone jitter (1 +- this, a hash per ring sample): breaks the canopy
texture's repeat at the ring's 250 m spacing."""
INFERRED_SOFTEN = 1
"""Tent-blur passes over the inferred (noise) cover: woods and clearings with soft
edges instead of single-sample steps."""


@dataclass
class FarModel:
    name: str
    mesh: MeshArrays
    origin: tuple[float, float, float]
    distance: float
    txd: str
    col: ColModel
    kind: str
    """``ring`` (placed by ring.ipl, fixed ids) or ``farforest`` (a tile record)."""


@dataclass
class FarLand:
    models: list[FarModel] = field(default_factory=list)
    textures: list[Texture] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    seam: far.SeamReport | None = None


def _bounds(name: str, pos: np.ndarray, include_origin: bool) -> ColModel:
    pts = np.vstack([pos, np.zeros((1, 3))]) if include_origin else pos
    lo = pts.min(axis=0)
    hi = pts.max(axis=0)
    centre = (lo + hi) / 2
    radius = float(np.sqrt(((pts - centre) ** 2).sum(axis=1)).max()) + 1.0
    return ColModel(
        name=name,
        model_id=0,
        version=3,
        bounds=ColBounds(
            center=tuple(float(v) for v in centre),
            radius=radius,
            min=tuple(float(v) for v in lo),
            max=tuple(float(v) for v in hi),
        ),
        vertices=[],
        faces=[],
    )


def _far_arrays(mesh: far.FarMesh, textured: bool) -> MeshArrays:
    ground = Material()
    canopy = Material(
        texture=SPECKLE_TEXTURE if textured else None,
        ambient=lodtex.TREE_LIGHT,
        diffuse=lodtex.TREE_LIGHT,
    )
    return MeshArrays(
        positions=mesh.positions,
        triangles=mesh.triangles,
        face_materials=mesh.canopy.astype(np.int64),
        materials=(ground, canopy),
        uvs=mesh.uvs,
        colors=mesh.colors,
    )


def crown_size(stands, kit) -> rcover.CrownSize:  # type: ignore[no-untyped-def]
    """The forest stand-ins' crowns (``forest.tile_crowns``): radius and spacing from
    the stand spacing, height the stand trees' mean."""
    spacing = FALLBACK_SPACING_M
    height = FALLBACK_TREE_HEIGHT_M
    if stands is not None and kit is not None and len(stands) > 0:
        spacing = float(kit.style.stand.spacing_m)
        h = np.array(
            [
                kit.templates[(int(k), int(v))].height_m
                for k, v in zip(stands.kind, stands.variant, strict=True)
            ]
        )
        height = float((h * stands.scale).mean())
    return rcover.CrownSize(
        radius_m=0.62 * spacing * math.sqrt(CROWN_EVERY),
        height_m=height,
        spacing_m=spacing * math.sqrt(CROWN_EVERY),
    )


def crown_colour(stands, prelit) -> tuple[float, float, float]:  # type: ignore[no-untyped-def]
    """The stand crowns' prelit colour, weighted by how many trees of each kind stand
    (``stands.crown_look``); the old far canopy colour without stands."""
    if stands is None or prelit is None or len(stands) == 0:
        b = 0.5
        return tuple(float(v) * b * 2 for v in (50, 90, 50))  # type: ignore[return-value]
    counts = np.bincount(stands.kind, minlength=len(stands.kinds)).astype(np.float64)
    table = np.array([prelit[k] for k in stands.kinds], dtype=np.float64)
    mean = (table * counts[:, None]).sum(axis=0) / max(counts.sum(), 1.0)
    return (float(mean[0]), float(mean[1]), float(mean[2]))


def build(
    *,
    ring_heights: np.ndarray,
    ring_colours: np.ndarray,
    ring_spacing: float,
    ring_half: float,
    inner_reach: float,
    outer_stride: int,
    heights: np.ndarray,
    spacing: float,
    lod_sink: float,
    floor_colours: np.ndarray,
    prop_features: Any,
    stands: Any,
    kit: Any,
    crown_prelit: Any,
    crown_shared: Any,
    textured: bool,
    sun: tuple[float, float, float],
    forest_on: bool = True,
    floor_on: bool = True,
    land_cover: rlandcover.CoverShares | None = None,
    land_cover_note: str = "",
    ring_bases: dict[str, tuple[float, float, float]] | None = None,
) -> FarLand:
    """The far land's models (see the module docstring). ``land_cover``: the ring's
    cover shares from map data (``load_land_cover``), None to infer every sample;
    ``ring_bases``: the field and rock colours of the ring's ground (``ring_colours``
    is then redrawn by cover, not by slope)."""
    out = FarLand()
    half = coords.CORE_HALF_M
    n = ring_heights.shape[0]
    axis = -ring_half + np.arange(n) * ring_spacing
    rx, ry = np.meshgrid(axis, axis)
    rz = np.asarray(ring_heights, dtype=np.float64)

    # Core forest weight per core node and per ring sample inside the core.
    weight = None
    if prop_features is not None:
        weight = np.asarray(
            gprops.forest_weight(prop_features, (-half, -half), spacing, heights.shape),
            dtype=np.float64,
        )
    size = crown_size(stands, kit)
    lift_m = rcover.LIFT_SHARE * size.height_m

    # Ring cover inferred from the core (cover.py).
    slope = rcover.slope_deg(rz, ring_spacing)
    tpi = rcover.relative_height(rz, ring_spacing)
    in_core = (np.abs(rx) <= half + 1e-6) & (np.abs(ry) <= half + 1e-6)
    ring_cover = np.zeros_like(rz)
    if forest_on and weight is not None:
        r = round(ring_spacing / 2 / spacing)
        # Mean weight over each ring cell around a core-ring sample.
        cs = np.cumsum(np.cumsum(np.pad(weight, ((1, 0), (1, 0))), axis=0), axis=1)
        ci = np.flatnonzero(in_core.ravel())
        rr, cc = np.unravel_index(ci, rz.shape)
        nr = np.rint((ry.ravel()[ci] + half) / spacing).astype(int)
        nc = np.rint((rx.ravel()[ci] + half) / spacing).astype(int)
        r0, r1 = np.clip(nr - r, 0, weight.shape[0]), np.clip(nr + r + 1, 0, weight.shape[0])
        c0, c1 = np.clip(nc - r, 0, weight.shape[1]), np.clip(nc + r + 1, 0, weight.shape[1])
        tot = cs[r1, c1] - cs[r0, c1] - cs[r1, c0] + cs[r0, c0]
        mean_w = np.zeros_like(rz)
        mean_w[rr, cc] = tot / np.maximum((r1 - r0) * (c1 - c0), 1)
        table = rcover.fit_cover(slope, tpi, mean_w, in_core)
        share = rcover.predict_cover(table, slope, tpi)
        inferred = rcover.patch_cover(share, rx, ry)
        for _ in range(INFERRED_SOFTEN):
            inferred = _tent(inferred)
        if land_cover is not None:
            ring_cover = rlandcover.blend_cover(land_cover, inferred)
            out.notes.append(land_cover_note or rlandcover.summary(land_cover, ~in_core))
        else:
            ring_cover = inferred
            if land_cover_note:
                out.notes.append(land_cover_note)
        ring_cover = rlandcover.fill_holes(ring_cover)
        ring_cover[in_core] = 0.0
        out.notes.append(
            f"ring cover: core share {table.overall:.2f} (fit for unmapped ground), ring "
            f"wooded {ring_cover[~in_core].mean() * 100:.0f} % "
            + ("(map data, inferred where unmapped)" if land_cover is not None else "(inferred)")
        )
    else:
        out.notes.append("ring cover: no mapped woods, no far forest")

    # The floor under the core (far.py).
    floor = None
    if floor_on:
        fz = far.lower_envelope(heights, spacing, far.FLOOR_STEP_M, far.LOD_PAD_M, lod_sink)
        fz = fz - far.floor_margin(fz.shape[0], far.FLOOR_STEP_M, half)
        k = round(far.FLOOR_STEP_M / spacing)
        frgb = np.asarray(floor_colours[::k, ::k, :3], dtype=np.uint8)
        fcover = np.zeros(fz.shape)
        if forest_on and weight is not None:
            fcover = (weight[::k, ::k] >= 0.5).astype(np.float64)
        floor = far.Grid(fz, far.FLOOR_STEP_M, half, frgb, fcover)
        # Ring samples on the core edge take the floor's cover (rim vertices).
        edge = in_core & ((np.abs(rx) >= half - 1e-6) | (np.abs(ry) >= half - 1e-6))
        er, ec = np.nonzero(edge)
        fr = np.rint((ry[edge] + half) / far.FLOOR_STEP_M).astype(int)
        fc = np.rint((rx[edge] + half) / far.FLOOR_STEP_M).astype(int)
        ring_cover[er, ec] = fcover[fr, fc]

    lift = lift_m * ring_cover * (~in_core)

    # The canopy's vertex colour: the crowns' prelit colour lit by the baked sun, the
    # shade scaled so its mean over the wooded samples is 1 (on average the canopy is
    # the crowns' colour), a tone jitter per sample against the texture's repeat.
    crown_rgb = np.asarray(crown_colour(stands, crown_prelit), dtype=np.float64)
    dz_dy, dz_dx = np.gradient(rz, ring_spacing)
    nrm = np.stack([-dz_dx, -dz_dy, np.ones_like(rz)], axis=-1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    light = np.clip(nrm @ np.asarray(sun), 0.0, 1.0)
    shade = 0.75 + 0.35 * light
    wooded = (ring_cover >= 0.5) & ~in_core
    shade = shade / (float(shade[wooded].mean()) if wooded.any() else float(shade.mean()))
    gi, gj = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    tone = 1.0 + CANOPY_TONE * (2.0 * gcanopy.hash01("ring/canopy-tone", gi, gj) - 1.0)
    canopy_grid = np.clip(np.rint(crown_rgb[None, None, :] * (shade * tone)[..., None]), 0, 255)

    ground_rgb = np.asarray(ring_colours, dtype=np.float64)[..., :3]
    if forest_on and ring_bases is not None:
        ground_rgb = ring_ground(
            rz,
            ring_spacing,
            light,
            ring_cover * (~in_core),
            land_cover,
            ring_bases,
            crown_shared,
        )
    ring = far.Grid(
        rz,
        ring_spacing,
        ring_half,
        np.clip(np.rint(ground_rgb), 0, 255).astype(np.uint8),
        ring_cover,
    )

    def canopy_rgb(x: float, y: float) -> tuple[int, int, int]:
        c = min(max(round((x + ring_half) / ring_spacing), 0), n - 1)
        r_ = min(max(round((y + ring_half) / ring_spacing), 0), n - 1)
        v = canopy_grid[r_, c]
        return (int(v[0]), int(v[1]), int(v[2]))

    z_origin = float(rz.mean())
    a = far.band_a(
        ring, floor, half, inner_reach, lift, canopy_rgb, z_origin, uv_tile=rcover.SPECKLE_TILE_M
    )
    arr_a = _far_arrays(a, textured)
    out.models.append(
        FarModel(
            "LODsaeringa",
            arr_a,
            (0.0, 0.0, z_origin),
            40000.0,
            "",
            _bounds("LODsaeringa", arr_a.positions, False),
            "ring",
        )
    )
    bands = [("a", a)]
    if ring_half > inner_reach:
        b = far.band_b(
            ring,
            outer_stride,
            inner_reach,
            ring_half,
            lift,
            canopy_rgb,
            z_origin,
            uv_tile=rcover.SPECKLE_TILE_M,
        )
        arr_b = _far_arrays(b, textured)
        out.models.append(
            FarModel(
                "LODsaeringb",
                arr_b,
                (0.0, 0.0, z_origin),
                40000.0,
                "",
                _bounds("LODsaeringb", arr_b.positions, False),
                "ring",
            )
        )
        bands.append(("b", b))

    # The seam check of the rule, on the build's own meshes and ground.
    wp = a.positions + np.array([0.0, 0.0, z_origin])
    out.seam = far.seam_report(wp, a.triangles, heights - lod_sink, spacing, half)

    # Far crowns: the belt next to the core and the ridge tops beyond it.
    if forest_on and weight is not None and float(ring_cover.max()) > 0:
        lift_grid = far.Grid(lift, ring_spacing, ring_half, ring.rgb, ring_cover)

        def cover_at(x: np.ndarray, y: np.ndarray) -> np.ndarray:
            return np.array(
                [
                    far._bilinear(ring, ring_cover, float(p), float(q))
                    for p, q in zip(x, y, strict=True)
                ]
            )

        def ground_at(x: np.ndarray, y: np.ndarray) -> np.ndarray:
            drawn = far.surface_z(a.positions, a.triangles, x, y) + z_origin
            lifts = np.array(
                [
                    far._bilinear(lift_grid, lift, float(p), float(q))
                    for p, q in zip(x, y, strict=True)
                ]
            )
            g = drawn - lifts
            bad = ~np.isfinite(g)
            if bad.any():
                g[bad] = np.array(
                    [
                        far._bilinear(ring, rz, float(p), float(q))
                        for p, q in zip(x[bad], y[bad], strict=True)
                    ]
                )
            return g

        belt = rcover.belt_points(
            cover_at,
            half,
            BELT_M,
            BELT_NEAR_M,
            size,
            tone_spread=BELT_TONE,
            clump_radius=BELT_CLUMP_RADIUS,
        )
        crown_flat = tuple(int(v) for v in np.clip(np.rint(crown_rgb), 0, 255))
        belt_models = _belt_models(belt, ground_at, crown_flat, textured)
        out.models.extend(belt_models)
        # Ridge tops in the inner band beyond the belt.
        ridge = rcover.ridge_nodes(rz, ring_cover, RIDGE_RISE_M)
        d = np.maximum(np.abs(rx), np.abs(ry))
        ridge &= (d > half + BELT_M + ring_spacing / 2) & (d < inner_reach - ring_spacing / 2)
        pts = rcover.ridge_points(rx[ridge], ry[ridge], RIDGE_PER_NODE, RIDGE_SPREAD_M, size)
        ridge_models = _crown_models(pts, ground_at, crown_flat, textured, "LODsaeridge")
        out.models.extend(ridge_models)
        out.notes.append(
            f"far crowns: belt {len(belt)} in {len(belt_models)} models "
            f"({sum(m.mesh.vertex_count for m in belt_models)} vertices), ridges "
            f"{int(ridge.sum())} samples, {len(pts)} crowns in {len(ridge_models)} models "
            f"({sum(m.mesh.vertex_count for m in ridge_models)} vertices); "
            f"crown radius {size.radius_m:.1f} m, height {size.height_m:.1f} m, "
            f"canopy lift {lift_m:.1f} m"
        )
    if textured:
        speckle = rcover.canopy_speckle(
            tuple(float(v) for v in (crown_shared or (96.0, 110.0, 70.0)))  # type: ignore[arg-type]
        )
        out.textures.append(
            Texture(SPECKLE_TEXTURE, speckle.shape[1], speckle.shape[0], speckle.tobytes())
        )
    out.notes.append(
        "far land: band a "
        f"{a.vertex_count} vertices ({int(a.canopy.sum())} canopy triangles of "
        f"{a.triangle_count})"
        + (f", band b {bands[1][1].vertex_count} vertices" if len(bands) > 1 else "")
        + ("; floor under the core" if floor is not None else "; no floor")
    )
    out.notes.extend(out.seam.lines())
    return out


def _tent(a: np.ndarray) -> np.ndarray:
    """One 3 x 3 tent blur (weights 1-2-1 each way), edges repeated."""
    p = np.pad(np.asarray(a, dtype=np.float64), 1, mode="edge")
    rows = (p[:-2, :] + 2 * p[1:-1, :] + p[2:, :]) / 4.0
    out: np.ndarray = (rows[:, :-2] + 2 * rows[:, 1:-1] + rows[:, 2:]) / 4.0
    return out


def ring_ground(  # type: ignore[no-untyped-def]
    z, spacing, light, cover, land_cover, bases, crown_shared
) -> np.ndarray:
    """The ring's ground colour per sample, by cover rather than by slope: field (rock
    on steep slopes) shaded by the baked sun as ``terrain.shade_colours`` does, going
    toward the canopy as the game draws it where the sample is wooded (so a ground
    face beside the canopy shades into it instead of standing out pale), toward water
    and built-up ground by their shares."""
    from saearth.build import terrain

    field = np.asarray(bases.get("field", terrain.FIELD), dtype=np.float64)
    rock = np.asarray(bases.get("rock", terrain.ROCK), dtype=np.float64)
    dz_dy, dz_dx = np.gradient(np.asarray(z, dtype=np.float64), spacing)
    slope = np.degrees(np.arctan(np.hypot(dz_dx, dz_dy)))
    rocky = np.clip((slope - 32.0) / 8.0, 0.0, 1.0)[..., None]
    base = field * (1 - rocky) + rock * rocky
    sun = (0.45 + 0.75 * np.asarray(light))[..., None]
    out = base * sun * terrain.BRIGHTNESS
    tex = np.asarray(crown_shared or (96.0, 110.0, 70.0), dtype=np.float64)
    canopy = tex * np.asarray(CANOPY_DRAWN_GAIN) * terrain.BRIGHTNESS
    c = np.clip(np.asarray(cover, dtype=np.float64), 0.0, 1.0)[..., None]
    out = out * (1 - c) + canopy * (0.85 + 0.3 * np.asarray(light))[..., None] * c
    if land_cover is not None:
        w = np.clip(land_cover.water, 0.0, 1.0)[..., None]
        b = BUILT_TINT * np.clip(land_cover.built, 0.0, 1.0)[..., None]
        out = out * (1 - b) + np.asarray(BUILT_DRAWN) * terrain.BRIGHTNESS * b
        out = out * (1 - w) + np.asarray(WATER_DRAWN) * terrain.BRIGHTNESS * w
    return np.asarray(out, dtype=np.float64)


def land_cover_args(cache, frame, opts, ring_spacing, bases):  # type: ignore[no-untyped-def]
    """The land-cover keywords of ``build`` for a build's options (none of it without the
    far forest; no map data with ``ring_land_cover`` off)."""
    if not (opts.far_forest and opts.tree_lods):
        return {}
    if not opts.ring_land_cover:
        return {
            "ring_bases": bases,
            "land_cover_note": "ring land cover: off (--no-ring-land-cover); inferred",
        }
    shares, note = load_land_cover(cache, frame, opts.ring_km, ring_spacing)
    return {"land_cover": shares, "land_cover_note": note, "ring_bases": bases}


def load_land_cover(cache, frame, ring_km, ring_spacing):  # type: ignore[no-untyped-def]
    """(the ring's cover shares from the cached map data or None, note). A miss is not an
    error: the ring's cover is then inferred from the core, as before."""
    from saearth.build import cached
    from saearth.fetch.landcover import LandCoverFetchError

    try:
        fetched = cached.ring_land_cover(cache, frame, ring_km)
    except LandCoverFetchError:
        return None, (
            "ring land cover: not downloaded for this ring (data source "
            "'ring_land_cover'); the ring's woods are inferred from the core"
        )
    half = ring_km * 1000.0
    ratio = round(ring_spacing / rlandcover.SUB_STEP_M)
    areas = rlandcover.cover_areas(fetched.raw, frame)
    classes = rlandcover.paint(areas, half, ring_spacing / ratio)
    n = round(2 * half / ring_spacing) + 1
    shares = rlandcover.ring_shares(classes, n, ratio)
    axis = -half + np.arange(n) * ring_spacing
    rx, ry = np.meshgrid(axis, axis)
    outside = np.maximum(np.abs(rx), np.abs(ry)) > coords.CORE_HALF_M + 1e-6
    note = f"{rlandcover.summary(shares, outside)}; {len(areas)} areas"
    return shares, note


def _crown_arrays(points, ground_at, colour, textured, soft=False) -> MeshArrays | None:  # type: ignore[no-untyped-def]
    if len(points) == 0:
        return None
    extra = {"shades": BELT_SHADES, "lumpy_shades": BELT_LUMPY_SHADES} if soft else {}
    mesh = gcanopy.canopy_mesh(points, ground_at, (0.0, 0.0, 0.0), colour, shape="lumpy", **extra)
    if mesh is None:
        return None
    if textured:
        return weld(lodtex.textured_crowns(mesh))
    arr = MeshArrays.from_trimesh(mesh)
    return weld(
        MeshArrays(
            positions=arr.positions,
            triangles=arr.triangles,
            face_materials=arr.face_materials,
            materials=(Material(ambient=lodtex.TREE_LIGHT, diffuse=lodtex.TREE_LIGHT),),
            uvs=None,
            colors=arr.colors,
        )
    )


def _crown_models(points, ground_at, colour, textured, prefix) -> list[FarModel]:  # type: ignore[no-untyped-def]
    """Crowns as ring-like models anchored at the map centre (always drawn), cut into
    quadrants and further until each is under ``MODEL_VERTEX_CAP`` vertices."""
    out: list[FarModel] = []
    if len(points) == 0:
        return out
    per = 14  # lumpy crown vertices
    groups = [np.ones(len(points), dtype=bool)]
    while any(int(g.sum()) * per > MODEL_VERTEX_CAP for g in groups):
        nxt = []
        for g in groups:
            if int(g.sum()) * per <= MODEL_VERTEX_CAP:
                nxt.append(g)
                continue
            xs, ys = points.x[g], points.y[g]
            cut_x = float(np.median(xs)) if np.ptp(xs) >= np.ptp(ys) else None
            cut_y = None if cut_x is not None else float(np.median(ys))
            lo = g.copy()
            hi = g.copy()
            if cut_x is not None:
                lo &= points.x < cut_x
                hi &= points.x >= cut_x
            else:
                lo &= points.y < cut_y
                hi &= points.y >= cut_y
            nxt.extend([lo, hi])
        groups = nxt
    for i, g in enumerate(groups):
        arr = _crown_arrays(points.select(g), ground_at, colour, textured)
        if arr is None:
            continue
        name = f"{prefix}{i:02d}"
        out.append(
            FarModel(
                name,
                arr,
                (0.0, 0.0, 0.0),
                40000.0,
                "",
                _bounds(name, arr.positions, True),
                "farforest",
            )
        )
    return out


def _belt_models(points, ground_at, colour, textured) -> list[FarModel]:  # type: ignore[no-untyped-def]
    """Belt crowns cut into ``BELT_SEGMENT_M`` pieces along each side, each a model
    placed just inside the core edge with the forest stand-ins' draw distance."""
    out: list[FarModel] = []
    half = coords.CORE_HALF_M
    if len(points) == 0:
        return out
    x, y = points.x, points.y
    east = x >= np.abs(y)
    west = (-x >= np.abs(y)) & ~east
    north = (y > np.abs(x)) & ~east & ~west
    south = ~(east | west | north)
    sides = (
        ("e", east, y, 1, 0),
        ("w", west, y, -1, 0),
        ("n", north, x, 0, 1),
        ("s", south, x, 0, -1),
    )
    count = 0
    for _tag, mask, along, sx, sy in sides:
        seg = np.floor((along + half + BELT_M) / BELT_SEGMENT_M).astype(np.int64)
        for s in sorted(set(seg[mask].tolist())):
            sel = mask & (seg == s)
            mid = -half - BELT_M + (s + 0.5) * BELT_SEGMENT_M
            mid = float(np.clip(mid, -half + BELT_ANCHOR_INSET_M, half - BELT_ANCHOR_INSET_M))
            ax = sx * (half - BELT_ANCHOR_INSET_M) if sx else mid
            ay = sy * (half - BELT_ANCHOR_INSET_M) if sy else mid
            sub = points.select(sel)
            gz = ground_at(sub.x, sub.y)
            az = float(np.median(gz))

            def local_ground(xx, yy, _gz=gz, _az=az):  # type: ignore[no-untyped-def]
                # canopy_mesh asks once, for these points in this order.
                return _gz - _az

            moved = gcanopy.CanopyPoints(
                sub.x - ax, sub.y - ay, sub.radius, sub.height, sub.tone, sub.angle
            )
            arr = _crown_arrays(moved, local_ground, colour, textured, soft=True)
            if arr is None:
                continue
            name = f"LODsaebelt{count:02d}"
            count += 1
            out.append(
                FarModel(
                    name,
                    arr,
                    (ax, ay, az),
                    BELT_DISTANCE,
                    "",
                    _bounds(name, arr.positions, True),
                    "farforest",
                )
            )
    return out


def join(models: list[FarModel]) -> MeshArrays:
    return join_arrays([m.mesh for m in models])


def emit(land: FarLand, *, models, col, ide_lines, first_id: int, txd: str, night: bool):  # type: ignore[no-untyped-def]
    """Write the far land's models: the two bands at the map's fixed ring ids (placed
    by ``ring.ipl``), every other far model as a record for ``write_tile_files`` (ids
    from the free pool, placed in the terrain placement files). Returns (notes, ring
    placements, records, textures for the stand-in dictionary)."""
    from saearth.generate import nightlook
    from saearth.writers.dff import write_dff
    from saearth.writers.ipl import IplInst

    rules = nightlook.NightRules()
    insts = []
    records = []
    ring_id = first_id
    for m in land.models:
        night_set = nightlook.night_colours(m.mesh, rules, "ring") if night else None
        write_dff(
            m.mesh,
            models / f"{m.name}.dff",
            model_name=m.name,
            ambient=0.0,
            diffuse=0.0,
            night_colors=night_set,
        )
        col.models.append(m.col)
        if m.kind == "ring":
            ide_lines.append(f"{ring_id}, {m.name}, {txd}, {m.distance:g}, 0")
            # Placed at the map centre: its bounds surround the box, which is what
            # makes the game draw it (docs/spikes/01-scenic-ring.md).
            insts.append(IplInst(ring_id, m.name, 0, *m.origin, 0.0, 0.0, 0.0, 1.0))
            ring_id += 1
            continue
        lo = np.asarray(m.col.bounds.min) + np.asarray(m.origin)
        hi = np.asarray(m.col.bounds.max) + np.asarray(m.origin)
        records.append(
            {
                "name": m.name,
                "kind": m.kind,
                "tile": -1,
                "origin": m.origin,
                "txd": txd,
                "distance": m.distance,
                "lod": None,
                "vertices": m.mesh.vertex_count,
                "triangles": m.mesh.triangle_count,
                # Long-range: filed into the 200 m stand-in cells.
                "cells": gmodels.cells_touched(lo[:2], hi[:2], 200.0),
            }
        )
    vertices = {
        k: sum(m.mesh.vertex_count for m in land.models if m.name.startswith(k))
        for k in ("LODsaering", "LODsaebelt", "LODsaeridge")
    }
    head = (
        f"ring to {max(m.col.bounds.max[0] for m in land.models if m.kind == 'ring') / 1000:.0f}"
        " km: "
        f"{len(land.models)} far models ({vertices['LODsaering']} ring, "
        f"{vertices['LODsaebelt']} belt, {vertices['LODsaeridge']} ridge vertices)"
    )
    return [head, *land.notes], insts, records, list(land.textures)
