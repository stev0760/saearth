"""Night look of the map's own models: night vertex colours and lights
(docs/spikes/31-night-ground-ring.md).

The game keeps a model's prelit colours as its day set and blends every vertex towards
a second, night set (chunk 0x253F2F9) by the clock: night before 06:00, day from 07:00
to 20:00, night again from 21:00 (read in gta-reversed, ``CustomBuildingRenderer``).
A model without the set keeps its day colours all night; on our models, which are drawn
by their prelit colours alone (material lighting 0), that is the bright green of the
night pictures in report 90. Stock exterior models nearly all carry it (96 %).

**Rule.** Each vertex's night colour is its day colour times the factor of its
surface kind, in a tint (``KIND_RULES``). The factors are the stock map's own
vertex-weighted night-to-day luminance by kind (docs/research/stock-world-dressing.md,
4.2, measured): terrain 26/89, roads 30/80, street furniture 28/74, trees 31/69,
buildings 34/67. Ground and plants turn a little blue (moonlight); only glass and
signs are lit:

- **pane**: the lit shop-window panes (``saearth.generate.facades.PANE_KEY``): quads
  over the glass of a seeded ``PANE_LIT_SHARE`` of the shopfront bays, drawn by
  ``saearth.generate._facademesh``. By day they show the glass's own dark colour; at
  night the flat warm ``PANE_NIGHT``, whatever the day colour;
- **shop**, **door**, **door_lit**: the shopfront, shop-door and front-door bays take
  the building factor like any wall (spike 47: lighting whole bays lit the wall, the
  frame and the door panel as one flat orange band, reports 100-103). ``door_lit`` (a
  seeded ``DOOR_LIT_SHARE`` of the doors, a hash of the bay's place) and ``shop`` still
  get their coronas (``lights_for``);
- **sign**: business signs, fascias and name boards: they keep their day colour
  (emissive);
- every other building piece, roofs, garages and docks: the building factor.

The kind of a vertex is the kind of the first triangle that uses it, from its
material's texture name (``texture_kind``): the facades' looks and the business
textures by name, atlas pages through the atlas plan (the face's texture coordinates
name its cell), the build's own ground, road and tree textures by prefix.

**Lights.** ``lights_for`` puts a corona (``saearth.writers.twodfx.Light``) over each
lit shopfront and porch and in front of each sign, night only, no point light (the
game has 32 point-light slots and 64 coronas for the whole scene; a corona beyond its
far clip, or when the table is full, is simply not drawn: read, ``CCoronas``), at most
``MAX_LIGHTS_PER_MODEL`` a model and none within ``MIN_LIGHT_GAP_M`` of another,
signs first. Stock lamp posts and traffic lights
bring their own lights and get none here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate.canopy import hash01
from saearth.writers.mesh import MeshArrays
from saearth.writers.twodfx import LIGHT_AT_NIGHT, Light

F64 = NDArray[np.float64]
U8 = NDArray[np.uint8]

COOL = (0.85, 0.95, 1.2)
WARM = (1.25, 0.95, 0.6)
NEUTRAL = (1.0, 1.0, 1.0)

KIND_RULES: Mapping[str, tuple[float, tuple[float, float, float]]] = {
    "terrain": (26 / 89, COOL),
    "road": (30 / 80, NEUTRAL),
    "street": (28 / 74, NEUTRAL),
    "tree": (31 / 69, COOL),
    "building": (34 / 67, NEUTRAL),
    "shop": (34 / 67, NEUTRAL),
    "door": (34 / 67, NEUTRAL),
    "door_lit": (34 / 67, NEUTRAL),
    "sign": (1.0, NEUTRAL),
}
"""Night factor (of the day luminance) and tint by surface kind; ``pane`` is set
apart (``PANE_NIGHT``)."""

PANE_LIT_SHARE = 0.5
"""Shopfront bays with lit panes at night (seeded per bay, rule 8); the others stay
dark glass."""
PANE_NIGHT = (200, 165, 110)
"""Night colour of a lit pane (the pane texture is a flat 128 grey, so it shows as this):
a warm interior light of luminance about 170, under the signs' full day colour."""
WINDOW_NIGHT = (178, 142, 92)
"""Night colour of a lit window of a house or an upper storey: warm, a little dimmer
than a shop pane (luminance about 148)."""
WINDOW_DARK_SHARE = 0.5
"""Buildings with every window dark at night (seeded per building). High because every
lit pane is a quad of its own: with it Lock Haven's lit windows stay under 2 % of the
building triangles (docs/spikes/47)."""
WINDOW_COUNTS = ((1, 0.5), (2, 0.3), (3, 0.2))
"""How many panes a building with lights shows (count, weight), seeded per building."""
WINDOW_UNLIT_CLASSES = frozenset({"church", "industrial", "barn", "shed", "garage", "canopy"})
"""Classes whose windows stay dark at night."""


def window_count(building_id: str, cls: str) -> int:
    """About how many window panes of a building are lit at night (0: all dark), seeded
    by the building ID (rule 8); they go on its street walls."""
    if cls in WINDOW_UNLIT_CLASSES:
        return 0
    if float(hash01("night/windows/dark/" + building_id)) < WINDOW_DARK_SHARE:
        return 0
    x = float(hash01("night/windows/count/" + building_id)) * sum(w for _, w in WINDOW_COUNTS)
    for n, w in WINDOW_COUNTS:
        if x < w:
            return n
        x -= w
    return WINDOW_COUNTS[-1][0]


DOOR_LIT_SHARE = 0.35
"""Front doors with a porch light at night."""
DOOR_CELL_M = 6.0
"""Doors are seeded per cell of this size (a door bay is about 3 m wide)."""
MAX_LIGHTS_PER_MODEL = 48
MIN_LIGHT_GAP_M = 12.0
"""No light within this of a light already kept (signs first, then shops, then porches).
With it and the far clips below, at most 15 of our coronas reach any point of the Lock
Haven town and 42 with the stock lamps and traffic lights, under the game's 64
(measured offline on the spike 31 build; without it 43 and 59)."""
SIGN_LIGHT = dict(colour=(255, 244, 214, 180), corona_size=1.2, corona_far_clip=60.0)
SHOP_LIGHT = dict(colour=(255, 214, 150, 160), corona_size=0.9, corona_far_clip=40.0)
PORCH_LIGHT = dict(colour=(255, 170, 80, 200), corona_size=0.6, corona_far_clip=30.0)

STREET_PARTS = (
    "walk",
    "kerb",
    "paved",
    "concrete",
    "step",
    "stair",
    "handrail",
    "ballast",
    "track",
    "bridge",
    "guardrail",
    "deck",
    "rail",
    "parapet",
    "pier",
    "steel",
    "barrier",
)


def _lum(rgb: tuple[float, float, float]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


@dataclass(frozen=True)
class NightRules:
    texture_kind: Mapping[str, str] = field(default_factory=dict)
    """Texture name -> kind for the facades' looks and the business textures."""
    atlas: Any = None
    """The building atlas plan (``saearth.generate.atlas.AtlasPlan``) or None."""
    atlas_kind: Mapping[str, str] = field(default_factory=dict)
    """Atlased texture name -> kind (the same names as ``texture_kind``)."""


def facade_kinds(looks: Any, biz_textures: Any = ()) -> dict[str, str]:
    """Texture name -> kind for the facades' looks (``FacadeLooks``) and the business
    textures: ground-floor bands by their band, the lit-pane look ``pane``, other looks
    ``building``, business textures ``sign``."""
    out: dict[str, str] = {}
    specs = getattr(looks, "specs", {})
    for key, spec in specs.items():
        kind, _, rest = key.partition("/")
        name = getattr(spec, "texture", None)
        if not name:
            continue
        band = rest.partition("/")[2].partition("@")[0] if kind == "f" else ""
        if key == "p/window":
            out[name] = "window"
        elif kind == "p":
            out[name] = "pane"
        elif band in ("shop", "shopdoor"):
            out[name] = "shop"
        elif band == "door":
            out[name] = "door"
        else:
            out[name] = "building"
    for t in biz_textures:
        out[getattr(t, "name", str(t))] = "sign"
    return out


def texture_kind(name: str | None, rules: NightRules, model_kind: str) -> str:
    if not name:
        return "terrain"
    if name in rules.texture_kind:
        return rules.texture_kind[name]
    low = name.lower()
    if low.startswith(("svc", "saesign", "saes")):
        return "sign"
    if low.startswith("sae_g_tree") or low.startswith("sael_canopy"):
        return "tree"
    if low.startswith("sael_bays"):
        return "building"
    if low.startswith("sael"):
        return "terrain"
    if low.startswith("sae_g_"):
        return "street" if any(p in low for p in STREET_PARTS) else "terrain"
    if low.startswith("sae_r_"):
        return "road"
    if low.startswith(("sae_f_", "sae_l_", "sae_x_")):
        return "building"
    if model_kind == "street":
        return "street"
    return "building" if model_kind == "standin" else "terrain"


def _atlas_kind(rules: NightRules, page: str, uv: F64) -> NDArray[np.object_]:
    """Kind of each face (by its UV centroid) on an atlas page."""
    plan = rules.atlas
    out = np.full(len(uv), "building", dtype=object)
    if plan is None or page not in plan.pages:
        return out
    p = plan.pages.index(page)
    w, h = plan.page_sizes[p]
    px = (uv[:, 0] % 1.0) * w
    py = (uv[:, 1] % 1.0) * h
    for name, cell in plan.cells.items():
        if cell.page != p:
            continue
        ow, oh = cell.outer
        inside = (px >= cell.x) & (px < cell.x + ow) & (py >= cell.y) & (py < cell.y + oh)
        if inside.any():
            out[inside] = rules.atlas_kind.get(name, rules.texture_kind.get(name, "building"))
    return out


def face_kinds(arr: MeshArrays, rules: NightRules, model_kind: str) -> NDArray[np.object_]:
    """The surface kind of every triangle (see the module docstring)."""
    kinds = np.empty(arr.triangle_count, dtype=object)
    fm = np.asarray(arr.face_materials)
    for i, m in enumerate(arr.materials):
        sel = np.flatnonzero(fm == i)
        if sel.size == 0:
            continue
        name = m.texture
        if name and rules.atlas is not None and name in rules.atlas.pages and arr.uvs is not None:
            centre = arr.uvs[arr.triangles[sel]].mean(axis=1)
            kinds[sel] = _atlas_kind(rules, name, centre)
            continue
        k = texture_kind(name, rules, model_kind)
        if k == "terrain" and m.ambient is not None and m.ambient >= 0.999 and not name:
            k = "tree"  # untextured crowns and canopy carry the trees' lighting
        kinds[sel] = k
    # Front doors: a seeded share keep a porch light.
    doors = np.flatnonzero(kinds == "door")
    if doors.size:
        c = arr.positions[arr.triangles[doors]].mean(axis=1)
        ci = np.floor(c[:, 0] / DOOR_CELL_M).astype(np.int64)
        cj = np.floor(c[:, 1] / DOOR_CELL_M).astype(np.int64)
        lit = hash01("night/door", ci, cj) < DOOR_LIT_SHARE
        kinds[doors[lit]] = "door_lit"
    return kinds


def vertex_kinds(arr: MeshArrays, faces: NDArray[np.object_]) -> NDArray[np.object_]:
    """Each vertex's kind: that of the first triangle using it."""
    n = arr.vertex_count
    first = np.full(n, arr.triangle_count, dtype=np.int64)
    idx = np.repeat(np.arange(arr.triangle_count), 3)
    np.minimum.at(first, arr.triangles.reshape(-1), idx)
    out = np.full(n, "terrain", dtype=object)
    used = first < arr.triangle_count
    out[used] = faces[first[used]]
    return out


def night_colours(arr: MeshArrays, rules: NightRules, model_kind: str) -> U8 | None:
    """The night set of ``arr`` (n, 4), or None when it has no vertex colours."""
    if arr.colors is None:
        return None
    day = np.asarray(arr.colors, dtype=np.float64)
    kinds = vertex_kinds(arr, face_kinds(arr, rules, model_kind))
    out = np.empty_like(day)
    out[:, 3] = day[:, 3]
    for kind, (factor, tint) in KIND_RULES.items():
        sel = kinds == kind
        if not sel.any():
            continue
        t = np.asarray(tint) / _lum(tint)
        out[sel, :3] = day[sel, :3] * factor * t
    pane = kinds == "pane"
    if pane.any():
        out[pane, :3] = np.asarray(PANE_NIGHT, dtype=np.float64)
    window = kinds == "window"
    if window.any():
        out[window, :3] = np.asarray(WINDOW_NIGHT, dtype=np.float64)
    other = ~np.isin(kinds, [*KIND_RULES, "pane", "window"])
    if other.any():
        f, tint = KIND_RULES["terrain"]
        out[other, :3] = day[other, :3] * f * (np.asarray(tint) / _lum(tint))
    res: U8 = np.clip(np.rint(out), 0, 255).astype(np.uint8)
    return res


def lights_for(arr: MeshArrays, rules: NightRules, model_kind: str) -> list[Light]:
    """Coronas over the model's signs, lit shopfronts and porch-lit doors (see the
    module docstring), in the model's frame, at most ``MAX_LIGHTS_PER_MODEL``."""
    faces = face_kinds(arr, rules, model_kind)
    out: list[tuple[int, float, float, Light]] = []
    for prio, (kind, style, cell) in enumerate(
        (("sign", SIGN_LIGHT, 6.0), ("shop", SHOP_LIGHT, 6.0), ("door_lit", PORCH_LIGHT, 4.0))
    ):
        sel = np.flatnonzero(faces == kind)
        if sel.size == 0:
            continue
        tri = arr.positions[arr.triangles[sel]]
        centre = tri.mean(axis=1)
        normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        top = tri[:, :, 2].max(axis=1)
        key = np.floor(centre[:, :2] / cell).astype(np.int64)
        order = np.lexsort((key[:, 1], key[:, 0]))
        key, centre, normal, top = key[order], centre[order], normal[order], top[order]
        change = np.flatnonzero(np.any(np.diff(key, axis=0) != 0, axis=1)) + 1
        for s, e in zip(np.r_[0, change], np.r_[change, len(key)], strict=True):
            c = centre[s:e].mean(axis=0)
            nv = normal[s:e].sum(axis=0)
            nv[2] = 0.0
            ln = float(np.hypot(nv[0], nv[1]))
            nx, ny = (nv[0] / ln, nv[1] / ln) if ln > 1e-9 else (0.0, 0.0)
            z = float(top[s:e].max()) + (0.1 if kind != "sign" else -0.2)
            pos = (float(c[0] + 0.35 * nx), float(c[1] + 0.35 * ny), z)
            light = Light(pos, flags1=LIGHT_AT_NIGHT, **style)  # type: ignore[arg-type]
            out.append((prio, round(pos[0], 2), round(pos[1], 2), light))
    out.sort(key=lambda t: (t[0], t[1], t[2]))
    kept: list[Light] = []
    for _, _, _, light in out:
        x, y = light.position[0], light.position[1]
        if all(
            (x - k.position[0]) ** 2 + (y - k.position[1]) ** 2 >= MIN_LIGHT_GAP_M**2 for k in kept
        ):
            kept.append(light)
        if len(kept) == MAX_LIGHTS_PER_MODEL:
            break
    return kept


def summary(counts: Mapping[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
