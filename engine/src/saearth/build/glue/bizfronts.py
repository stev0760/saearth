"""Business fronts for the real-terrain spike (``realterrain.py``;
docs/spikes/26-businesses-and-signs.md): glue for ``saearth.generate.business``.

Throwaway spike code: map assembly moves into the engine later.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

AWNING_TEXTURE = "svc_awning"
LOW_DOOR_M = 1.5
"""A front door drawn this far or more under its building's floor was moved down its
wall to the ground (a building on a slope). The board and awning of a business then
hang over that door, where the player walks in, not over the floor above it."""
LABEL_PREFIX = "svcl_"
SIGN_PREFIX = "svc_"


class BusinessPlan:
    """What the business stage decided, carried through the spike build."""

    def __init__(self):
        self.resolved = []  # (pick, rule, found door)
        self.generated = []  # GeneratedBuilding
        self.failed = []  # (pick id, why)
        self.sites = []  # BusinessSite
        self.fuel = []  # FuelSite
        self.fuel_failed = []
        self.fuel_findings = []  # docs/spikes/75: stations not fully built, with why
        self.fuel_sign_missing = {}  # docs/spikes/75: station ID -> why it has no pole sign
        self.note = ""
        self.texture_note = ""
        self.front_note = ""
        self.table = None
        self.styles = {}
        # docs/spikes/35: real names, matched shops without a door, sign fronts.
        self.names = {}
        self.site_sources = {}
        self.extra_fronts = {}
        self.fascia = {}
        # docs/spikes/47: picks whose building is a roof on posts (no front).
        self.roof_only = []  # (pick id, why or building id)
        # Picks left without an entrance (pick id -> why): no game shop front.
        self.no_entrance = {}


def _preset_text(preset_name):
    from saearth.generate.building_preset import default_presets_dir

    base = default_presets_dir()
    return (Path(base) / f"{preset_name}.txt").read_text(encoding="utf-8")


def plan_business(map_entry, buildings, road_graph, preset_name, extent):
    """Resolve the business picks on the build's footprints; generate buildings for
    picks on empty lots. Returns (plan, buildings with the generated ones added)."""
    from saearth.build.glue import services
    from saearth.generate import business as gbiz
    from saearth.generate.restarts import DoorFinder

    plan = BusinessPlan()
    table = gbiz.load_front_table()
    styles = gbiz.parse_business_styles(_preset_text(preset_name))
    plan.table, plan.styles = table, styles
    from saearth.generate.buildings import roof_only

    found, note = services.picks(map_entry)
    # Every mapped fuel station, picked or not, is built as one (docs/spikes/75).
    from saearth.build.glue import fuelglue

    found = fuelglue.with_stations(found, map_entry)
    plan.map_key = getattr(map_entry, "map_id", "")
    note += "; " + fuelglue.stations(map_entry)[2]
    # A roof on posts (a fuel canopy, a carport) has no wall for a door or a front: picks
    # find their door on walled buildings only; a fuel pick under a mapped canopy keeps
    # its pumps there (``mapped_canopies``, docs/spikes/47).
    roofs = [b for b in buildings if roof_only(b)]
    finder = DoorFinder([b for b in buildings if not roof_only(b)], road_graph)
    kinds = {}
    for p in found:
        rule = table.front_for(p.service, p.variant)
        if rule is None:
            continue
        door, why = finder.find(p)
        if door is None:
            plan.failed.append((p.id, why or "no door"))
            continue
        plan.resolved.append((p, rule, door))
        kinds[p.service] = rule.kind
    # Empty lots: a building, unless a store pick stands within 40 m (a fuel pick
    # beside a 24/7: the shop is the 24/7, the fuel pick its forecourt).
    stores = [(p, r) for p, r, d in plan.resolved if r.kind == "store"]
    empty = []
    for p, r, d in plan.resolved:
        if d.building is not None:
            continue
        if r.kind == "fuel" and any(math.hypot(p2.x - p.x, p2.y - p.y) < 40.0 for p2, _ in stores):
            continue
        if r.kind == "fuel" and _near_canopy(p.x, p.y, roofs) is not None:
            continue  # the mapped canopy is the station; the shop is mapped or not
        if any(_ring_dist(p.x, p.y, b.outer) <= ROOF_ATTACH_M for b in roofs):
            # Mapped under a roof on posts: no front there and no new building beside.
            plan.roof_only.append((p.id, "under a roof on posts"))
            continue
        empty.append((p, r, d))
    sites = [
        (p.id, p.service, d.door.x, d.door.y, d.door.heading_deg, d.door.distance_m)
        for p, r, d in empty
    ]
    made, failed = gbiz.generate_buildings(
        sites, list(buildings), road_graph, styles, kinds, extent
    )
    plan.generated = made
    plan.failed += failed
    for g in made:
        services.PICK_BUILDINGS[g.pick_id] = g.building.id
    out = list(buildings) + [g.building for g in made]
    plan.note = (
        f"business: {note}; {len(plan.resolved)} picks with a front rule, "
        f"{len(empty)} on empty lots, {len(made)} buildings generated ("
        + ", ".join(
            f"{g.service} {g.building.area_m2:.0f} m2 setback {g.setback_m:g} shift {g.shift_m:g}"
            for g in made
        )
        + f"); not served: {plan.failed}; under a roof on posts (no front, no new "
        f"building): {plan.roof_only}"
    )
    return plan, out


def business_sites(plan, roofed):
    """BusinessSite per building (the earliest service in priority order wins a
    building two picks share). A roof on posts (a fuel canopy, a carport) has no walls
    and gets no front: a fuel pick there keeps its pumps under it (``plan_fuel``), the
    shop beside it keeps its own front (docs/spikes/47)."""
    import dataclasses

    from saearth.generate.buildings import roof_only
    from saearth.generate.business import BusinessSite
    from saearth.generate.shopnames import FRONT_ONLY_KINDS, is_matched

    by_id = {b.id: b for b in roofed}
    gen = {g.pick_id: g.building.id for g in plan.generated}
    out = []
    taken = set()
    for p, rule, door in plan.resolved:
        bid = door.building or gen.get(p.id)
        if bid is None or bid not in by_id or bid in taken:
            continue
        if roof_only(by_id[bid]):
            plan.roof_only.append((p.id, bid))
            continue
        style = plan.styles.get(rule.kind)
        if style is None:
            continue
        if p.id in getattr(plan, "no_entrance", {}):
            # No entrance: no game shop front. The business keeps its own front and
            # name, as a matched shop that is not a pick does (owner, 2026-12-02).
            c = p.candidate
            if rule.kind not in FRONT_ONLY_KINDS or (
                c is not None and not is_matched(c, rule.also)
            ):
                continue
            taken.add(bid)
            style = dataclasses.replace(style, roof="keep", tint_walls=False)
            out.append(BusinessSite(p.id, p.service, bid, rule, style, front_only=True))
            continue
        taken.add(bid)
        out.append(BusinessSite(p.id, p.service, bid, rule, style))
    plan.sites = out
    return out


def apply_entrances(plan, map_entry, roofed, road_graph, fronts=None):
    """The business stage's picks after ``services.settle_entrances``: a pick replaced
    for want of an entrance gives way to its replacement (whose door is found as
    ``plan_business`` finds doors, on the build's footprints with their entrances and
    the decided ``fronts``); a pick left without one is marked, so ``business_sites``
    gives it the business's own front. Returns a note."""
    from saearth.build.glue import services
    from saearth.generate.buildings import roof_only
    from saearth.generate.restarts import DoorFinder

    plan.no_entrance = dict(services.NO_ENTRANCE)
    if not services.PICK_SWAPS:
        return f"business: {len(plan.no_entrance)} picks keep their own front (no entrance)"
    found, _ = services.picks(map_entry)
    by_id = {p.id: p for p in found}
    finder = DoorFinder([b for b in roofed if not roof_only(b)], road_graph, fronts)
    swapped = {}
    dropped = []
    for old, (new_id, _why) in services.PICK_SWAPS.items():
        new = by_id.get(new_id)
        rule = plan.table.front_for(new.service, new.variant) if new is not None else None
        door = finder.find(new)[0] if rule is not None else None
        if door is None:
            dropped.append(new_id)
            swapped[old] = None
        else:
            swapped[old] = (new, rule, door)
    resolved = []
    for p, rule, door in plan.resolved:
        if p.id not in swapped:
            resolved.append((p, rule, door))
        elif swapped[p.id] is not None:
            resolved.append(swapped.pop(p.id))
        else:
            swapped.pop(p.id)
    # Replacements of picks the business stage could not place at all go last.
    resolved += [v for v in swapped.values() if v is not None]
    plan.resolved = resolved
    return (
        f"business: {len(services.PICK_SWAPS)} picks replaced for want of an entrance, "
        f"{len(plan.no_entrance)} keep their own front; replacements without a front "
        f"rule or door: {dropped}"
    )


def style_hook(plan, preset):
    """For facades.plan_facades: the business fronts over the chosen styles."""
    from saearth.generate.business import front_styles

    def hook(styles):
        can_shop = {name: f.shop is not None for name, f in preset.facades.items()}
        fronts = {g.building.id: g.front for g in plan.generated}
        for bid, direction in getattr(plan, "extra_fronts", {}).items():
            fronts.setdefault(bid, direction)
        # The region's retail wall sets (then commercial) for shops in buildings whose
        # own wall set has no shopfront (docs/spikes/38).
        shop_facades = list(
            dict.fromkeys(
                name
                for cls in ("retail", "commercial")
                if cls in preset.classes
                for name, _w in preset.classes[cls].facades
            )
        )
        return front_styles(styles, plan.sites, can_shop, fronts, shop_facades)

    return hook


def _awning_rgba():
    """White and light grey stripes; the vertex colour paints them."""
    img = np.full((64, 64, 4), 255, dtype=np.uint8)
    for x in range(64):
        if (x // 8) % 2:
            img[:, x, :3] = 205
    return img


def front_textures(plan, install, fonts):
    """(textures for saeground, sign looks {key: (texture name, width / height)})."""
    from saearth.catalog.looks import gather_textures, load_look_table
    from saearth.generate.signboards import BoardStyle, draw_board, fit_name
    from saearth.writers.txd import Texture

    table = load_look_table()
    wanted = sorted({s.rule.sign for s in plan.sites if s.rule.sign})
    stock, problems = gather_textures(Path(install), table, wanted)
    textures = []
    looks = {}
    for look in wanted:
        if look in stock:
            name = SIGN_PREFIX + look
            textures.append(stock[look].renamed(name))
            spec = table[look]
            looks[look] = (name, spec.metres / spec.height_m)
    labels = sorted({s.rule.label for s in plan.sites if s.rule.label and not s.rule.sign})
    for k, label in enumerate(labels):
        rule = next(s.rule for s in plan.sites if s.rule.label == label)
        bg = rule.awning or (40, 40, 44)
        style = BoardStyle("label", bg, (250, 248, 240), (235, 235, 230))
        fit = fit_name(label, fonts, 4.0)
        if fit is None:
            continue
        name = f"{LABEL_PREFIX}{k}"
        img = draw_board(fit, style, fonts, 256, 64)
        textures.append(Texture(name, 256, 64, img.tobytes()))
        looks["label:" + label] = (name, 4.0)
    textures.append(Texture(AWNING_TEXTURE, 64, 64, _awning_rgba().tobytes()))
    plan.texture_note = (
        f"business textures: {len(textures)} ({', '.join(t.name for t in textures)}); "
        f"problems {problems}"
    )
    return textures, looks


def front_parts(plan, roofed, meshes, fronts, looks, styles=None, pick_doors=None):
    """Per tile BoardFaces: the fascia board and the awning of each business site.
    ``styles`` (the facades' styles): a business at a shopping centre's door, where a
    raised entrance section stands proud of the wall, shows its board on that section's
    face above the roof (a plaza), or on the wall beside it (a big store, whose own name
    is on the section); its awning stays at the door (docs/spikes/99).

    ``pick_doors`` (pick id -> the drawn door bay of a pick in a row of shop units,
    ``services.pick_unit_doors``): the board hangs over the pick's own unit door, where
    its marker stands. On a stretch of wall with a canopy the board goes above the slab
    (``signs.above_canopy``) and no awning is hung under it (docs/spikes/102)."""
    from saearth.generate import buildings as gbuildings
    from saearth.generate._facademesh import PORTAL_OUT_M, PORTAL_W_M
    from saearth.generate.shopnames import NO_BOARD
    from saearth.generate.signs import (
        Board,
        BoardFaces,
        above_canopy,
        board_faces,
        canopy_over,
        wall_at,
        wall_front,
    )

    canopies = {}
    for run in getattr(meshes, "canopies", ()):
        canopies.setdefault(run.building, []).append(run)
    by_id = {b.id: b for b in roofed}
    standing = {s.id: s for s in meshes.standing}
    doors = {}
    for d in meshes.doors:
        doors.setdefault(d.building, d)
    parts = {}
    made = []
    skipped = []
    replaced = {e.building for e in getattr(plan, "exteriors", ())}
    gen_front = {g.building.id: g.front for g in plan.generated}
    awnings = {}
    plan.awning_collision = awnings
    for s in plan.sites:
        if s.building in replaced:
            continue  # the stock exterior carries its own sign
        b = by_id.get(s.building)
        st = standing.get(s.building)
        f = fronts.get(s.building)
        direction = gen_front.get(s.building) or (f.direction if f is not None else None)
        if b is None or st is None or direction is None:
            skipped.append((s.pick_id, "not drawn or no street front"))
            continue
        main = doors.get(s.building)
        unit = (pick_doors or {}).get(s.pick_id)
        d = unit if unit is not None else main
        style = (styles or {}).get(s.building)
        # The raised section stands over the building's main door only.
        at_main = unit is None or (
            main is not None and math.hypot(unit.x - main.x, unit.y - main.y) < 0.5
        )
        portal = (
            style is not None and style.store and style.portal_m > 0 and d is not None and at_main
        )
        wall = (
            wall_at(b.outer, (d.x, d.y))
            if portal or unit is not None
            else wall_front(b.outer, direction)
        )
        if wall is None:
            skipped.append((s.pick_id, "no wall faces the street"))
            continue
        a, along, normal, length = wall
        t = float((np.array([d.x, d.y]) - a) @ along) if d is not None else length / 2
        key = s.look or s.rule.sign or ("label:" + s.rule.label if s.rule.label else None)
        if key == NO_BOARD:
            # No entrance and no name: no game sign (shopnames.board_look).
            skipped.append((s.pick_id, "no entrance and no name, no board"))
            continue
        if key is None or key not in looks:
            skipped.append((s.pick_id, "no sign texture"))
            continue
        tex, aspect = looks[key]
        width = min(s.style.sign_w, 0.8 * length)
        height = min(width / aspect, 1.8)
        width = min(width, height * aspect)
        if length > width + 0.4:
            t = min(max(t, width / 2 + 0.2), length - width / 2 - 0.2)
        else:
            t = length / 2
        floor = st.floor_z
        if (
            d is not None
            and floor - d.floor >= LOW_DOOR_M
            and abs(float((np.array([d.x, d.y]) - a) @ normal)) < 0.6
            and 0.0 <= float((np.array([d.x, d.y]) - a) @ along) <= length
        ):
            floor = float(d.floor)  # the door on this wall, moved down to the ground
        band_top = floor + gbuildings.ground_band_m(b)
        top = min(band_top, st.eave_z) - 0.2
        room = top - (floor + 2.6)
        if height > room >= 0.6:
            # Smaller rather than on the roof while it still reads.
            height = room
            width = min(width, height * aspect)
        bottom = top - height
        on_roof = False
        if bottom < floor + 2.6 - 1e-6:
            # A low wall: the board stands on the roof edge (over the parapet).
            bottom = st.eave_z - 0.3
            on_roof = True
        z = bottom + height / 2
        proud = 0.0
        runs = canopies.get(s.building, ())
        if portal and style is not None and style.front_kind == "shop":
            # A plaza: on the raised section's face above the roof, over its door.
            p_low = st.eave_z + 0.2
            p_top = st.eave_z + (style.parapet_m if b.roof == "flat" else 0.0) + style.portal_m
            if p_top - p_low >= 0.6:
                height = min(height, p_top - p_low - 0.2)
                width = min(width, height * aspect, PORTAL_SIGN_MAX_M)
                height = width / aspect
                z = (p_low + p_top) / 2.0
            base = a + along * t + normal * PORTAL_OUT_M
        elif portal:
            # A big store: beside the raised section over its main door.
            side = PORTAL_W_M[1] / 2.0 + width / 2.0 + 1.0
            t = t + side if t + side + width / 2 <= length else max(t - side, width / 2 + 0.2)
            base = a + along * t
        else:
            base = a + along * t
        if runs and not (portal and style is not None and style.front_kind == "shop"):
            # Above a canopy on this stretch of the wall (docs/spikes/102).
            over = canopy_over(runs, a, along, normal, t, width)
            moved = (
                above_canopy(over[0], over[1], height, z - height / 2, 0.6)
                if over is not None
                else None
            )
            if over is not None and moved is not None:
                z, new_h = moved
                if new_h < height:
                    height = new_h
                    width = min(width, height * aspect)
                proud = over[2]
        c = base + normal * (0.26 + proud)
        plan.fascia[s.building] = (float(t), float(width))
        board = Board(
            (float(c[0]), float(c[1]), float(z)),
            (float(normal[0]), float(normal[1])),
            float(width),
            float(height),
            tex,
            (0.002, 0.002, 0.998, 0.998),
            (0.01, 0.01),
        )
        faces = parts.setdefault(st.tile, BoardFaces())
        board_faces([board], faces)
        if s.style.awning and s.rule.awning is not None:
            aw = min(max(width + 1.5, 4.0), 0.92 * length)
            if length > aw + 0.2:
                ta = min(max(t, aw / 2 + 0.1), length - aw / 2 - 0.1)
            else:
                ta = length / 2
            z_top = (bottom - 0.15) if not on_roof else min(st.eave_z - 0.4, floor + 3.3)
            z_top = max(z_top, floor + 2.6)
            if not runs or canopy_over(runs, a, along, normal, ta, aw) is None:
                # A door under a covered walk needs no awning (it hung inside or under
                # the slab, docs/spikes/102).
                slope = _awning(faces, a + along * ta, along, normal, aw, z_top, s.rule.awning)
                # Every roof is walkable (docs/spikes/30): the awning's slope collides.
                awnings.setdefault(st.tile, []).append(slope)
        made.append((s.pick_id, s.service, tex, round(width, 1), on_roof))
    plan.front_note = (
        f"business fronts: {len(made)} boards ("
        + ", ".join(f"{p} {t} {w} m" + (" on roof" if r else "") for p, _, t, w, r in made)
        + f"); skipped {skipped}"
    )
    return parts


def _awning(faces, centre, along, normal, width, z_top, colour, depth=1.1, drop=0.5, valance=0.3):
    """A sloped awning on the wall: the slope (both sides), a front valance and the
    two side triangles; white and grey stripes painted by the vertex colour."""
    c = np.asarray(centre, dtype=float)
    hw = width / 2
    p0 = np.r_[c - along * hw + normal * 0.05, z_top]
    p1 = np.r_[c + along * hw + normal * 0.05, z_top]
    p2 = np.r_[c + along * hw + normal * depth, z_top - drop]
    p3 = np.r_[c - along * hw + normal * depth, z_top - drop]
    v2 = p2 - np.r_[0, 0, valance]
    v3 = p3 - np.r_[0, 0, valance]
    k = [colour[i] / 255.0 * 128.0 * 1.6 for i in range(3)]
    reps = max(round(width / 0.5), 1) / 8.0
    tri = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)

    def add(pts, uv, shade):
        faces.add(
            np.asarray(pts, dtype=float), tri, np.asarray(uv, dtype=float), shade, AWNING_TEXTURE
        )
        col = faces.colours[-1]
        for i in range(3):
            col[:, i] = min(max(round(k[i] * shade), 0), 255)

    add([p0, p1, p2, p3], [[0, 0], [reps, 0], [reps, 1], [0, 1]], 1.0)
    slope = np.array([p0, p1, p2, p3])
    add([p3, p2, p1, p0], [[0, 1], [reps, 1], [reps, 0], [0, 0]], 0.6)
    add([p3, p2, v2, v3], [[0, 0], [reps, 0], [reps, 0.3], [0, 0.3]], 0.9)
    add([v3, v2, p2, p3], [[0, 0.3], [reps, 0.3], [reps, 0], [0, 0]], 0.6)
    add([p0, p3, v3, p0], [[0, 0], [0, 1], [0.1, 1], [0, 0]], 0.8)
    add([p1, v2, p2, p1], [[0, 0], [0.1, 1], [0, 1], [0, 0]], 0.8)
    return slope


def add_awning_collision(plan, meshes):
    """The awnings' slopes (one quad each) into the buildings' tile collision, so a
    player who jumps onto an awning stands on it (docs/spikes/30). Returns the number of
    collision triangles added."""
    from saearth.generate.buildings import BuildingTileMesh

    added = 0
    for tile, quads in sorted(getattr(plan, "awning_collision", {}).items()):
        pos = np.vstack(quads)
        tri = np.vstack(
            [np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64) + 4 * k for k in range(len(quads))]
        )
        old = meshes.collision.get(tile)
        if old is not None:
            tri = np.vstack([old.triangles, tri + old.positions.shape[0]])
            pos = np.vstack([old.positions, pos])
        meshes.collision[tile] = BuildingTileMesh(tile, pos, tri, None, None)
        added += 2 * len(quads)
    return added


def faces_mesh(faces, shift):
    """A BoardFaces as a TriMesh at the tile origin."""
    from saearth.writers.mesh import Material, TriMesh

    pos = np.vstack(faces.positions) - np.asarray(shift, dtype=float)
    tri = np.vstack(faces.triangles)
    uv = np.vstack(faces.uvs)
    col = np.vstack(faces.colours)
    ft = np.concatenate(faces.face_textures)
    return TriMesh(
        positions=[tuple(p) for p in pos.tolist()],
        triangles=[tuple(t) for t in tri.tolist()],
        uvs=[tuple(u) for u in uv.tolist()],
        colors=[tuple(c) for c in col.tolist()],
        materials=[Material(texture=t) for t in faces.textures],
        face_materials=ft.tolist(),
    )


# --------------------------------------------------------------------------------------
# Name signs (saearth.generate.signs)
# --------------------------------------------------------------------------------------

SIGN_TEXTURE = "saesign"
PORTAL_SIGN_MAX_M = 7.0
"""The widest business board on a plaza's raised section (8 m wide over its door)."""


class DrawnModel:
    """What is drawn in the place of a building a stock model stands in for, for its
    name boards (docs/spikes/102): the model's footprint ``ring``, its ``floor_z``, the
    way it faces the street (``front``, a unit vector), its door (``door_xy`` or None),
    its flat wall ``faces`` (``saearth.generate.model_walls``, world coordinates, in
    the order the boards try them) and the most boards it takes."""

    def __init__(self, ring, floor_z, front, door_xy, faces, max_boards=1):
        self.ring = np.asarray(ring, dtype=np.float64)
        self.floor_z = float(floor_z)
        self.front = (float(front[0]), float(front[1]))
        self.door_xy = door_xy
        self.faces = tuple(faces)
        self.max_boards = int(max_boards)


SET_BOARDS_MAX = 2
"""The most name boards on a stock garage set (a second one only where it fits clear of
the first); other stock stand-ins take one."""


def _stock_mesh(img, cat, model):
    """(positions, triangles) of a stock model's render geometry in its own frame, read
    from the user's own archive; None when it cannot be read."""
    from saearth.catalog.build import model_geometry
    from saearth.catalog.dffread import DffError, read_dff

    rec = cat.get(model.lower()) if cat is not None else None
    if rec is None or not rec.get("dff"):
        return None
    entry = img.by_name.get(rec["dff"]["entry"].lower())
    if entry is None:
        return None
    try:
        pos, tri = model_geometry(read_dff(img.read(entry)))
    except (DffError, ValueError, IndexError):
        return None
    return (pos, tri) if len(tri) else None


def _street_faces(faces, front, sides):
    """The faces a board may hang on, in the order they are tried: those that look at
    the street (largest first), then, with ``sides``, those that look along it; never
    the back."""
    scored = []
    for k, f in enumerate(faces):
        dot = f.normal[0] * front[0] + f.normal[1] * front[1]
        if dot >= 0.5:
            scored.append((0, -f.area_m2, k, f))
        elif sides and dot > -0.5:
            scored.append((1, -f.area_m2, k, f))
    return [f for _, _, _, f in sorted(scored, key=lambda q: q[:3])]


def drawn_models(
    install,
    spray_set,
    spray_cat,
    spray_rule,
    spray_placed,
    standin_plan,
    standin_cat,
    standin_floors,
    fronts,
    gone=(),
    meshes=None,
):
    """({building ID: DrawnModel or None}, note) for the buildings a stock model is
    drawn in the place of: the stock garage sets (``spray_placed``), the stock stand-ins
    and exteriors (``standin_plan``) and the outbuildings a garage replaced (``gone``).
    Their name boards hang on the model's own walls, measured from its triangles in the
    user's own archive; None (no board) where nothing with a known wall is drawn: a
    removed outbuilding, a stand-in with no street front or no floor. ``meshes``: model
    name (lower case) -> (positions, triangles), instead of reading the archive."""
    from saearth.catalog.query import model_dimensions
    from saearth.catalog.sources import ImgArchive
    from saearth.generate import standin_pad
    from saearth.generate.garage_signs import EYE_M, face_clear_of_door, model_door_sweep
    from saearth.generate.model_walls import merge_parts, placed_face, wall_faces

    out = {str(b): None for b in gone}
    sprays = [g for g in spray_placed or () if g.building]
    standins = list(standin_plan.placements) if standin_plan is not None else []
    if not sprays and not standins:
        return out, f"boards on stock buildings: none placed; {len(out)} removed outbuildings"
    img = None
    if meshes is None and install is not None:
        try:
            img = ImgArchive(Path(install) / "models" / "gta3.img")
        except OSError:
            img = None
    cache = {}

    def mesh(cat, model):
        key = model.lower()
        if key not in cache:
            if meshes is not None:
                cache[key] = meshes.get(key)
            else:
                cache[key] = _stock_mesh(img, cat, model) if img is not None else None
        return cache[key]

    unknown = []
    try:
        faces_of: dict = {}

        def set_faces_for(st, rule):  # type: ignore[no-untyped-def]
            # The walls of one stock set (each kind of garage has its own set).
            if st is None:
                return ()
            if st not in faces_of:
                parts = []
                moving = None
                door = (
                    (getattr(rule, "placed_door", None) or rule.door) if rule is not None else None
                )
                for k, sm in enumerate(st.models):
                    got = mesh(spray_cat, sm.name)
                    if got is None:
                        parts = None
                        break
                    parts.append((got[0], got[1], sm.x, sm.y, sm.z, sm.heading_deg))
                    if door is not None and sm.name.lower() == door.lower():
                        moving = k
                faces_of[st] = ()
                if parts:
                    pos, tri, of = merge_parts(parts)
                    faces = wall_faces(pos, tri, moving=(of == moving))
                    if moving is not None:
                        # No board where the set's own door covers the wall at any
                        # point of its travel (the open door is a canopy over the
                        # apron): measured on its collision box, else its drawn one.
                        sm = st.models[moving]
                        rec = spray_cat.get(sm.name.lower()) if spray_cat is not None else None
                        box = ((rec or {}).get("col") or {}).get("bbox")
                        if box is None:
                            p = np.asarray(mesh(spray_cat, sm.name)[0], dtype=np.float64)
                            box = [*p.min(axis=0), *p.max(axis=0)]
                        sweep = model_door_sweep(sm.x, sm.y, sm.z, sm.heading_deg, box)
                        faces = [face_clear_of_door(f, sweep, EYE_M) for f in faces]
                    faces_of[st] = tuple(faces)
            return faces_of[st]

        for g in sprays:
            set_faces = set_faces_for(
                getattr(g, "stock", None) or spray_set, getattr(g, "rule", None) or spray_rule
            )
            h = math.radians(g.heading_deg)
            out_dir = (-math.sin(h), math.cos(h))
            # The set frame is turned by heading + 180 (``SprayPlacement.model_heading``).
            faces = [placed_face(f, g.x, g.y, g.floor_z, g.heading_deg + 180.0) for f in set_faces]
            if not faces:
                unknown.append(g.building)
            out[g.building] = DrawnModel(
                g.footprint,
                g.floor_z,
                out_dir,
                (g.x, g.y),
                _street_faces(faces, out_dir, True),
                SET_BOARDS_MAX,
            )
        model_faces = {}
        for q in standins:
            rec = standin_cat.get(q.model.lower()) if standin_cat is not None else None
            dims = model_dimensions(rec) if rec is not None else None
            f = fronts.get(q.building_id) if fronts else None
            floor = (standin_floors or {}).get(q.building_id)
            if dims is None or f is None or floor is None or f.setback_m > 40.0:
                out.setdefault(q.building_id, None)
                continue
            key = q.model.lower()
            if key not in model_faces:
                got = mesh(standin_cat, q.model)
                model_faces[key] = wall_faces(got[0], got[1]) if got is not None else ()
            z = float(floor) - float(dims["ground_z"])
            faces = [placed_face(fc, q.x, q.y, z, q.heading_deg) for fc in model_faces[key]]
            if not faces:
                unknown.append(q.building_id)
            out.setdefault(
                q.building_id,
                DrawnModel(
                    standin_pad.footprint_ring(q.x, q.y, q.heading_deg, dims),
                    floor,
                    f.direction,
                    None,
                    _street_faces(faces, f.direction, False),
                ),
            )
    finally:
        if img is not None:
            img.close()
    with_faces = sum(1 for m in out.values() if m is not None and m.faces)
    return out, (
        f"boards on stock buildings: {len(sprays)} garage sets and {len(standins)} stand-ins "
        f"measured, {with_faces} with a wall that takes a board; no board where nothing "
        f"with a known wall is drawn: {sum(1 for m in out.values() if m is None)} "
        f"(models that could not be read: {sorted(unknown)})"
    )


def far_boards(plan, drawn, limit_m=0.5):
    """(place ID, building ID, distance) of the boards on stock-model buildings whose
    anchor is further than ``limit_m`` from the model's drawn footprint: none, by the
    rule (a self-check for the build note and the tests)."""
    from saearth.generate.signs import _ring_distance

    out = []
    for s in plan.signs:
        m = (drawn or {}).get(s.building)
        if s.building not in (drawn or {}):
            continue
        d = math.inf if m is None else _ring_distance(m.ring, s.board.centre[0], s.board.centre[1])
        if d > limit_m:
            out.append((s.place, s.building, round(d, 2)))
    return out


_NEAR_MARGIN_M = 1e-6
"""Rounding margin of the box tests that leave out outlines no test could pass for."""


class _CentroidGrid:
    """``np.nonzero(np.hypot(cents[:, 0] - x, cents[:, 1] - y) < radius)[0]`` for a
    point, from the centroids in the grid cells within reach of it (cells of the radius;
    a centroid outside them is at least the radius away): the same test on those, the
    same indices in the same order."""

    def __init__(self, cents, radius):
        self.cents = np.asarray(cents, dtype=np.float64).reshape(-1, 2)
        self.radius = radius
        self.cells = {}
        finite = np.isfinite(self.cents).all(axis=1)
        keys = np.zeros((self.cents.shape[0], 2), dtype=np.int64)
        keys[finite] = np.floor(self.cents[finite] / radius).astype(np.int64)
        for i in np.flatnonzero(finite).tolist():
            self.cells.setdefault((int(keys[i, 0]), int(keys[i, 1])), []).append(i)

    def __call__(self, x, y):
        if not (math.isfinite(x) and math.isfinite(y)):
            return np.zeros(0, dtype=np.int64)
        r = self.radius
        reach = r + 1.0
        c0, c1 = math.floor((x - reach) / r), math.floor((x + reach) / r)
        r0, r1 = math.floor((y - reach) / r), math.floor((y + reach) / r)
        found = []
        for cx in range(c0, c1 + 1):
            for cy in range(r0, r1 + 1):
                found.extend(self.cells.get((cx, cy), ()))
        if not found:
            return np.zeros(0, dtype=np.int64)
        cand = np.array(sorted(found), dtype=np.int64)
        c = self.cents[cand]
        return cand[np.hypot(c[:, 0] - x, c[:, 1] - y) < r]


def place_buildings(places, roofed):
    """{place ID: building ID} for the named places: the building a place stands in,
    else the nearest outline within 3 m of it."""
    from saearth.model.buildings import point_in_ring

    building_of = {}
    if not len(roofed):
        return building_of
    cents = np.array([b.centroid for b in roofed])
    # An outline's lowest and highest y: a point at or above the top, or below the
    # bottom, crosses none of its edges, so point_in_ring is False there (the test
    # itself decides everything in between).
    y_lo = np.array([float(b.outer[:, 1].min()) for b in roofed])
    y_hi = np.array([float(b.outer[:, 1].max()) for b in roofed])
    x_lo = np.array([float(b.outer[:, 0].min()) for b in roofed])
    x_hi = np.array([float(b.outer[:, 0].max()) for b in roofed])
    near_of = _CentroidGrid(cents, 150.0)
    for p in places:
        r = p.record
        near = near_of(p.x, p.y)
        hit = None
        for i in near:
            if not y_lo[i] <= p.y < y_hi[i]:
                continue
            if point_in_ring(p.x, p.y, roofed[i].outer):
                hit = roofed[i].id
                break
        if hit is None:
            best = None
            # A point further than 3 m (with a margin for rounding) outside an
            # outline's box is further than 3 m from every one of its edges: the
            # distance test below cannot pass there.
            reach = 3.0 + _NEAR_MARGIN_M
            for i in near:
                if (
                    p.x < x_lo[i] - reach
                    or p.x > x_hi[i] + reach
                    or p.y < y_lo[i] - reach
                    or p.y > y_hi[i] + reach
                ):
                    continue
                ring = roofed[i].outer
                q = np.roll(ring, -1, axis=0)
                ab = q - ring
                t = np.clip(
                    ((p.x - ring[:, 0]) * ab[:, 0] + (p.y - ring[:, 1]) * ab[:, 1])
                    / np.maximum((ab * ab).sum(axis=1), 1e-9),
                    0,
                    1,
                )
                dd = np.hypot(ring[:, 0] + ab[:, 0] * t - p.x, ring[:, 1] + ab[:, 1] * t - p.y)
                dm = float(dd.min())
                if dm <= 3.0 and (best is None or dm < best[0]):
                    best = (dm, roofed[i].id)
            if best is not None:
                hit = best[1]
        if hit is not None:
            building_of[r.id] = hit
    return building_of


def plan_name_signs(
    places,
    roofed,
    meshes,
    typing,
    preset_name,
    fonts,
    skip,
    fronts=None,
    skip_places=(),
    reserved=None,
    edits=(),
    styles=None,
    drawn=None,
):
    """The sign plan for the named places (``business.load_places``) on the build's
    drawn buildings. ``fronts``: street fronts to use instead of the facades' own (with
    the sign fronts of ``shopnames``); ``skip_places`` and ``reserved``: the places a
    business front shows and the wall it takes in a large building (docs/spikes/35);
    ``styles``: the facades' styles (a big store's board goes on the raised section over
    its main entrance, docs/spikes/99); ``drawn``: the buildings a stock model is drawn
    in the place of (``drawn_models``): their boards hang on the model's walls, or
    there are none (docs/spikes/102)."""
    from saearth.generate._facademesh import PORTAL_OUT_M, PORTAL_W_M

    if fronts is None:
        fronts = typing.fronts
    from saearth.generate import buildings as gbuildings
    from saearth.generate.sign_edits import sign_edits
    from saearth.generate.signs import NamedPlace, SignSite, parse_sign_rules, plan_signs
    from saearth.model.buildings import signed_area

    rules = parse_sign_rules(_preset_text(preset_name))
    standing = {s.id: s for s in meshes.standing}
    doors = {}
    for d in meshes.doors:
        doors.setdefault(d.building, d)
    canopies = {}
    for run in getattr(meshes, "canopies", ()):
        canopies.setdefault(run.building, []).append(run)
    sites = []
    for b in roofed:
        st = standing.get(b.id)
        f = fronts.get(b.id)
        if drawn and b.id in drawn:
            # Not drawn on its outline: the boards go on the stock model that is, or
            # there are none.
            m = drawn[b.id]
            if m is None or st is None:
                continue
            sites.append(
                SignSite(
                    b.id,
                    m.ring,
                    gbuildings.rule_class(b),
                    abs(float(signed_area(m.ring))),
                    float(b.levels) if b.levels is not None else 1.0,
                    st.tile,
                    m.floor_z,
                    m.floor_z + gbuildings.STOREY_M,
                    m.floor_z + gbuildings.STOREY_M,
                    m.front,
                    f.highway if f is not None else "",
                    m.door_xy,
                    b.name,
                    None,
                    faces=m.faces,
                    max_boards=m.max_boards,
                )
            )
            continue
        if st is None or f is None or f.setback_m > 40.0:
            continue
        if gbuildings.roof_only(b):
            continue  # a roof on posts has no wall for a board (docs/spikes/47)
        if b.eave_m is None or b.levels is None:
            continue
        d = doors.get(b.id)
        style = (styles or {}).get(b.id)
        portal = None
        if (
            style is not None
            and style.front_kind == "entrance"
            and style.portal_m > 0
            and d is not None
        ):
            parapet = style.parapet_m if b.roof == "flat" else 0.0
            portal = (
                float(st.eave_z),
                float(st.eave_z + parapet + style.portal_m),
                PORTAL_OUT_M,
                PORTAL_W_M[0],
            )
        sites.append(
            SignSite(
                b.id,
                b.outer,
                gbuildings.rule_class(b),
                float(b.area_m2),
                float(b.levels),
                st.tile,
                float(st.floor_z),
                float(st.floor_z + gbuildings.ground_band_m(b)),
                float(st.eave_z),
                f.direction,
                f.highway,
                (float(d.x), float(d.y)) if d is not None else None,
                b.name,
                portal,
                tuple(canopies.get(b.id, ())),
            )
        )
    # Place -> building: inside the outline, else within 3 m of it.
    building_of = place_buildings(places, roofed)
    named = [
        NamedPlace(p.record.id, p.record.name, p.x, p.y, tuple(p.record.tags), p.record.confidence)
        for p in places
    ]
    return plan_signs(
        named,
        sites,
        building_of,
        rules,
        fonts,
        skip_buildings=frozenset(skip),
        texture=SIGN_TEXTURE,
        skip_places=frozenset(skip_places),
        reserved=reserved or {},
        edits=sign_edits(edits) if edits else None,
    )


def sign_parts(plan):
    """Per tile BoardFaces of the name signs."""
    from saearth.generate.signs import BoardFaces, board_faces

    out = {}
    for tile, st in plan.tiles.items():
        faces = BoardFaces()
        board_faces([s.board for s in st.signs], faces)
        out[tile] = faces
    return out


def write_sign_txds(plan, models):
    """One TXD per tile with signs (``saes<tile>``, the atlas as DXT1). Returns
    {tile: txd name} and the bytes written."""
    from saearth.writers.txd import Texture, write_txd

    names = {}
    total = 0
    for tile, st in sorted(plan.tiles.items()):
        name = f"saes{tile}"
        atlas = st.atlas
        tex = Texture(SIGN_TEXTURE, atlas.shape[1], atlas.shape[0], atlas.tobytes())
        path = models / f"{name}.txd"
        write_txd([tex], path)
        total += path.stat().st_size
        names[tile] = name
    return names, total


# --------------------------------------------------------------------------------------
# Fuel canopies and pumps (saearth.generate.business.fuel_sites)
# --------------------------------------------------------------------------------------


def plan_fuel(
    plan,
    buildings,
    road_graph,
    cat,
    standin_plan,
    canopy_models=(),
    forecourts=(),
    on_carriage=None,
    keep=None,
    layouts=None,
):
    """Canopy and pump sites for the fuel picks; a pick with a stock canopy stand-in
    within 40 m already has one; everything stands on the pick's paved forecourt, the
    canopy where it fits, else the pumps alone, off every walk (``keep``, docs/spikes/30
    and 38)."""
    from saearth.generate.business import fuel_sites

    canopy = plan.table.canopy_for("fuel_station") if plan.table is not None else None
    if canopy is None:
        plan.fuel_note = "fuel: no canopy rule"
        return []
    rec = cat.get(canopy.model.lower())
    if rec is None or not rec.get("col"):
        plan.fuel_note = f"fuel: canopy model {canopy.model} not in the catalogue"
        return []
    bbox = rec["col"]["bbox"]
    size = (float(bbox[0]), float(bbox[3]), float(bbox[1]), float(bbox[4]))
    # Smaller stock canopies for shallower pads (docs/spikes/38), from the catalogue.
    smaller = []
    for name in canopy.smaller:
        r2 = cat.get(name.lower())
        if r2 is None or not r2.get("col"):
            continue
        b2 = r2["col"]["bbox"]
        smaller.append((name, (float(b2[0]), float(b2[3]), float(b2[1]), float(b2[4]))))
    # A stock canopy standing in for a mapped one (the stand-in stage) is that
    # station's canopy: its pumps stand under it as the stock game places them
    # (docs/spikes/75; before, such a station was dropped with no pumps).
    standins = {}
    if standin_plan is not None:
        wanted = {m.lower() for m in canopy_models}
        standins = {
            q.building_id: (q.model, q.x, q.y, q.heading_deg)
            for q in standin_plan.placements
            if q.model.lower() in wanted
        }
    picks = []
    roofs = mapped_canopies(plan, buildings)
    for p, r, d in plan.resolved:
        if r.kind != "fuel":
            continue
        picks.append((p.id, d.door.x, d.door.y, d.door.heading_deg, d.door.distance_m))
    taken = [g.building.outer for g in plan.generated]
    sites, failed = fuel_sites(
        picks,
        canopy,
        size,
        buildings,
        road_graph,
        taken,
        forecourts={f.pick_id: f for f in forecourts},
        on_carriage=on_carriage,
        keep=keep,
        smaller=smaller,
        canopies=roofs,
        standins=standins,
        layouts=layouts,
    )
    plan.fuel_rule = canopy
    sign_note = "signs: no forecourts"
    plan.fuel_sign_missing = {}
    if forecourts and on_carriage is not None:
        from saearth.build.glue import fuelglue

        # The pole sign by the road edge of each forecourt (docs/spikes/75).
        sites, sign_note = fuelglue.plan_signs(
            plan, sites, forecourts, buildings, cat, on_carriage, keep
        )
    plan.fuel = sites
    plan.fuel_standins = standins
    plan.fuel_failed = list(failed)
    plan.fuel_rule = canopy
    plan.fuel_note = (
        fuel_summary(plan, sites, picks, standins, canopy)
        + "; "
        + sign_note
        + "; "
        + fuel_measure(sites, forecourts, keep)
    )
    return sites


def fuel_summary(plan, sites, picks, standins, canopy):
    """The fuel note, and ``plan.fuel_findings``: one line per station that is not
    built with a canopy, pumps and a pole sign (pumps alone, no sign, or nothing),
    naming why (docs/spikes/75: nothing is dropped silently)."""
    from saearth.build.glue import fuelglue

    picked = {p.id for p, _r, _d in plan.resolved if getattr(p, "origin", "") != "mapped"}
    kinds = {"mapped roof": 0, "stand-in": 0, "stock canopy": 0, "pumps alone": 0}
    for x in sites:
        if x.standin is not None:
            kinds["stand-in"] += 1
        elif x.mapped is not None:
            kinds["mapped roof"] += 1
        elif x.model is not None:
            kinds["stock canopy"] += 1
        else:
            kinds["pumps alone"] += 1
    done = {x.pick_id for x in sites}
    used = {x.standin for x in sites if x.standin}
    idle = sorted(b for b in standins if b not in used)
    findings = []
    for x in sites:
        if x.model is None and x.mapped is None:
            findings.append(
                f"fuel station {x.pick_id}: no room for a canopy on its forecourt; "
                "pumps alone on the pad"
            )
    for pid, why in plan.fuel_failed:
        findings.append(f"fuel station {pid}: not built ({why})")
    for x in sites:
        if getattr(x, "sign", None) is None:
            why = getattr(plan, "fuel_sign_missing", {}).get(x.pick_id, "no forecourt")
            findings.append(f"fuel station {x.pick_id}: built without a pole sign ({why})")
    # Stations the business stage could not place at all (no door, no building).
    in_plan = {p.id for p, _r, _d in plan.resolved}
    for pid, why in plan.failed:
        if pid.startswith(fuelglue.FUEL_SERVICE + "/") and pid not in in_plan:
            findings.append(f"fuel station {pid}: not built ({why})")
    plan.fuel_findings = findings
    pumps = sum(len(x.pumps) for x in sites)
    return (
        f"fuel: {len(picks)} stations ({sum(1 for p in picks if p[0] in picked)} picks); "
        f"built {len(done)}: under their mapped roof {kinds['mapped roof']}, under the stock "
        f"canopy standing in for their mapped one {kinds['stand-in']}, a stock canopy on the "
        f"forecourt {kinds['stock canopy']} "
        f"({', '.join(sorted(x.model for x in sites if x.model)) or canopy.model}), pumps alone "
        f"{kinds['pumps alone']}; {pumps} pumps ({canopy.pumps}); stand-in canopies with no "
        f"station {idle}; not built {len(plan.fuel_failed)}: {plan.fuel_failed}"
    )


MAPPED_CANOPY_REACH_M = 40.0
"""A fuel pick's mapped canopy is the roof on posts its door is on, else the nearest one
within this of the pick (the 40 m of a fuel pick beside its shop)."""
MAPPED_CANOPY_MIN_M2 = 60.0
"""Own choice: a roof on posts smaller than this beside a fuel pick is a carport or a
shelter, not the pump canopy (one island with a car either side is about 8 x 8 m)."""


def mapped_canopies(plan, buildings):
    """Fuel pick ID -> its mapped canopy (a roof on posts, ``buildings.roof_only``):
    the one the pick's door was found on, else the nearest one of at least
    ``MAPPED_CANOPY_MIN_M2`` within ``MAPPED_CANOPY_REACH_M`` of the pick; each canopy
    serves one pick (docs/spikes/47)."""
    from saearth.generate.buildings import roof_only

    roofs = [b for b in buildings if roof_only(b)]
    by_id = {b.id: b for b in roofs}
    out = {}
    used = set()
    for p, r, d in plan.resolved:
        if r.kind != "fuel":
            continue
        hit = by_id.get(d.building) if d.building is not None else None
        if hit is None:
            hit = _near_canopy(p.x, p.y, [b for b in roofs if b.id not in used])
        if hit is not None and hit.id not in used:
            used.add(hit.id)
            out[p.id] = hit
    return out


ROOF_ATTACH_M = 3.0
"""A pick this near a roof on posts (the door finder's attach distance) is mapped under
it (docs/spikes/47)."""


def _ring_dist(x, y, outer):
    """Distance from (x, y) to a ring, 0 inside it."""
    from saearth.model.buildings import point_in_ring

    ring = np.asarray(outer, dtype=np.float64)
    if point_in_ring(x, y, ring):
        return 0.0
    q = np.roll(ring, -1, axis=0)
    ab = q - ring
    t = np.clip(
        ((x - ring[:, 0]) * ab[:, 0] + (y - ring[:, 1]) * ab[:, 1])
        / np.maximum((ab * ab).sum(axis=1), 1e-9),
        0.0,
        1.0,
    )
    return float(np.hypot(ring[:, 0] + ab[:, 0] * t - x, ring[:, 1] + ab[:, 1] * t - y).min())


def _near_canopy(x, y, roofs):
    """The roof on posts of at least ``MAPPED_CANOPY_MIN_M2`` nearest to (x, y) within
    ``MAPPED_CANOPY_REACH_M`` (0 inside it; ties by ID), or None."""
    best = None
    for b in roofs:
        if b.area_m2 < MAPPED_CANOPY_MIN_M2:
            continue
        dist = _ring_dist(x, y, b.outer)
        if dist <= MAPPED_CANOPY_REACH_M and (best is None or (dist, b.id) < best[:2]):
            best = (dist, b.id, b)
    return best[2] if best is not None else None


def fuel_measure(sites, forecourts, keep=None):
    """The offline measure of the fuel sites (docs/spikes/38) as a note: pumps off their
    own pad, in front of the shop door (within 1 m of the door's line straight out), on
    a walk, sidewalk or stair (``keep``), and canopies whose outline leaves the pad by
    more than the overhang."""
    from saearth.generate.forecourts import CANOPY_OVERHANG_M

    courts = {f.pick_id: f for f in forecourts}
    pumps = off_pad = at_door = on_walk = 0
    canopies = canopy_off = 0
    for s in sites:
        f = courts.get(s.pick_id)
        for px, py, _h in s.pumps:
            pumps += 1
            if s.mapped is None and (
                f is None or not bool(f.contains(np.array([px]), np.array([py]))[0])
            ):
                off_pad += 1  # under a mapped canopy the canopy is the pad
            if f is not None and f.door and s.mapped is None:
                u = np.asarray(f.out)
                rel = np.array([px, py]) - np.asarray(f.origin)
                if float(rel @ u) > 0 and abs(float(rel @ np.array([-u[1], u[0]]))) < 1.0:
                    at_door += 1
            if keep is not None and bool(np.asarray(keep(np.array([px]), np.array([py])))[0]):
                on_walk += 1
        if s.footprint and s.mapped is None:
            canopies += 1
            ring = np.asarray(s.footprint, dtype=np.float64)
            if f is None or not bool(
                np.asarray(f.contains(ring[:, 0], ring[:, 1], CANOPY_OVERHANG_M + 0.01)).all()
            ):
                canopy_off += 1
    return (
        f"fuel measure: {pumps} pumps, {off_pad} off their pad, {at_door} in front of the "
        f"door, {on_walk} on a walk or sidewalk; {canopies} canopies, {canopy_off} off "
        "their pad"
    )


def write_fuel(
    plan, cat, install, models, col, first_id, ground, datum, standin_floors=None, named_signs=True
):
    """IDE lines and placements: the canopy as a stand-in model (copied from the
    user's gta3.img into the build folder), the pumps as stock objects by their stock
    id (their IDE is kept in the empty world). Pumps with a stock layout height
    (``FuelSite.pump_dz``) stand that high above their canopy's origin, on its islands
    (docs/spikes/75); ``standin_floors``: the floor of each stand-in building, for the
    pumps under a stock canopy the stand-in stage placed."""
    from saearth.build.glue import services
    from saearth.build.glue.facades import write_standins
    from saearth.catalog.query import model_dimensions
    from saearth.generate.standins import Standin, StandinPlan
    from saearth.writers.ipl import IplInst, quaternion_from_heading

    if not plan.fuel:
        return [], []
    placements = []
    floors = {}
    for f in plan.fuel:
        bid = f"fuel:{f.pick_id}"
        zs = [ground(px, py) for px, py, _ in f.pumps] + [ground(f.x, f.y)]
        floors[bid] = max(zs) + datum
        if f.model is None:
            continue  # pumps alone on the forecourt (docs/spikes/30)
        placements.append(
            Standin(bid, f.model, f.x, f.y, f.heading_deg, 0.0, 0.0, 1.0, (f.x, f.y, 0.0))
        )
    ide, insts = [], []
    if placements:
        ide, insts = write_standins(
            StandinPlan(tuple(placements)), cat, install, models, col, first_id, floors, datum
        )
    pump = plan.fuel_rule.pumps
    names = sorted(
        {m.lower() for f in plan.fuel for m in f.pump_models} | ({pump.lower()} if pump else set())
    )
    ids = services._stock_ids(install, names)
    for f in plan.fuel:
        floor = floors[f"fuel:{f.pick_id}"]
        if f.standin is not None:
            floor = (standin_floors or {}).get(f.standin, floor)
        for k, (px, py, ph) in enumerate(f.pumps):
            name = (f.pump_models[k] if k < len(f.pump_models) else pump) or ""
            rec = cat.get(name.lower())
            mid = ids.get(name.lower())
            if rec is None or mid is None:
                continue
            gz = float(model_dimensions(rec)["ground_z"])
            # On the canopy's own islands (the stock layout's height above its floor,
            # docs/spikes/75), else on the ground.
            dz = f.pump_dz[k] if k < len(f.pump_dz) else 0.0
            z = floor - datum + dz - gz
            insts.append(IplInst(mid, rec["name"], 0, px, py, z, *quaternion_from_heading(ph)))
    # The pole signs by the road (docs/spikes/75), after the canopy models' ids.
    from saearth.build.glue import fuelglue

    sign_ide, sign_insts, plan.sign_write_note = fuelglue.write_signs(
        plan,
        cat,
        install,
        models,
        col,
        first_id + len(ide),
        lambda x, y: ground(x, y) + datum,
        datum,
        getattr(plan, "map_key", ""),
        named=named_signs,
    )
    ide = list(ide) + sign_ide
    insts = list(insts) + sign_insts
    return ide, insts


# --------------------------------------------------------------------------------------
# Stock exteriors (saearth.generate.business.place_exteriors)
# --------------------------------------------------------------------------------------


def _stock_enex(install):
    """(x, y, name) of every stock door marker in the install's text IPLs."""
    out = []
    for path in sorted((Path(install) / "data" / "maps").rglob("*")):
        if path.suffix.lower() != ".ipl":
            continue
        section = None
        for raw in path.read_text(encoding="latin-1").splitlines():
            line = raw.strip()
            low = line.lower()
            if low in ("enex", "end"):
                section = low if low != "end" else None
                continue
            if section == "enex":
                f = [v.strip() for v in line.split(",")]
                names = [v for v in f if v.startswith('"')]
                if len(f) >= 14 and names:
                    out.append((float(f[0]), float(f[1]), names[0].strip('"')))
    return out


def load_exteriors(plan, install, cat):
    """{service: [StockExterior]} read from the user's install (names only in the repo)."""
    from saearth.build.glue import services
    from saearth.catalog.placements import parse_binary_insts
    from saearth.catalog.query import model_dimensions
    from saearth.catalog.sources import ImgArchive
    from saearth.generate.business import StockExterior
    from saearth.writers.ipl import heading_from_quaternion

    rules = plan.table.exteriors if plan.table is not None else ()
    if not rules:
        return {}, "exteriors: none listed"
    ids = services._stock_ids(install, [r.model for r in rules])
    by_id = {v: k for k, v in ids.items()}
    placed = {}
    with ImgArchive(Path(install) / "models" / "gta3.img") as img:
        for name in sorted(img.by_name):
            if not name.endswith(".ipl"):
                continue
            data = img.read(img.by_name[name])
            if data[:4] != b"bnry":
                continue
            for i in parse_binary_insts(data):
                if i.model_id in by_id and by_id[i.model_id] not in placed:
                    placed[by_id[i.model_id]] = (
                        i.x,
                        i.y,
                        heading_from_quaternion(i.qx, i.qy, i.qz, i.qw),
                    )
    enex = _stock_enex(install)
    out = {}
    notes = []
    for r in rules:
        key = r.model.lower()
        rec = cat.get(key)
        if key not in placed or rec is None or not rec.get("col"):
            notes.append(f"{r.model}: no stock placement or collision")
            continue
        x, y, h = placed[key]
        near = [
            (math.hypot(ex - x, ey - y), ex, ey)
            for ex, ey, n in enex
            if n.upper() == r.marker.upper()
        ]
        if not near or min(near)[0] > 30.0:
            notes.append(f"{r.model}: no {r.marker} marker within 30 m")
            continue
        _, ex, ey = min(near)
        dims = model_dimensions(rec)
        out.setdefault(r.service, []).append(
            StockExterior.from_stock(
                r.service,
                rec["name"],
                (x, y, h),
                (ex, ey),
                rec["col"]["bbox"],
                float(dims["area"]) if dims is not None else None,
            )
        )
    return out, "exteriors: " + ", ".join(
        f"{s}: {[e.model for e in v]}" for s, v in sorted(out.items())
    ) + (f"; problems {notes}" if notes else "")


def _same_business(a, b):
    """Whether two names are one business under two spellings
    (``saearth.generate.signs.same_business``, which the name boards use too)."""
    from saearth.generate.signs import same_business

    return same_business(a, b)


def other_businesses(plan, places, roofed, preset_name=None):
    """{pick ID: how many other businesses stand in the pick's building} for the picks
    with a business front (``plan.sites``): the other fronts in the building (picks and
    matched shops) and the named places there (``business.load_places``) that are none
    of the fronts' own places, do not bear the pick's own name and would get a name
    board (the preset's ``sign`` lines, with ``preset_name``; else any named place)."""
    from saearth.generate.signs import parse_sign_rules

    rules = parse_sign_rules(_preset_text(preset_name)) if preset_name else None
    sources = getattr(plan, "site_sources", {})
    names = getattr(plan, "names", {})
    sites_in = {}
    for s in plan.sites:
        sites_in.setdefault(s.building, []).append(s)
    counted = []
    for p in places or ():
        r = p.record
        if not r.name:
            continue
        if rules is not None:
            if rules.kind_of(tuple(r.tags)) is None:
                continue
            if r.confidence is not None and r.confidence < rules.min_confidence:
                continue
        counted.append(p)
    records = {p.record.id: p.record for p in counted}
    by_building = {}
    for rid, bid in sorted(place_buildings(counted, roofed).items()):
        by_building.setdefault(bid, []).append(records[rid])
    out = {}
    for bid, sites in sorted(sites_in.items()):
        own = {src for s in sites for src in sources.get(s.pick_id, ())}
        site_names = [names[s.pick_id] for s in sites if names.get(s.pick_id)]
        extra = []
        for r in by_building.get(bid, ()):
            if r.id in own or any(_same_business(r.name, n) for n in site_names):
                continue
            if any(_same_business(r.name, e) for e in extra):
                continue
            extra.append(r.name)
        for s in sites:
            out[s.pick_id] = len(sites) - 1 + len(extra)
    return out


def plan_exteriors(
    plan,
    install,
    cat,
    roofed,
    road_graph,
    extent,
    heights=None,
    spacing=None,
    origin=None,
    fronts=None,
    places=None,
    preset_name=None,
):
    """Stand-in placements (saearth.generate.standins.Standin) for the picks whose lot
    takes a stock exterior, and a note. With ``heights`` (grid, ``spacing``, ``origin``)
    a lot too steep for a level pad keeps the generated front (docs/spikes/54).
    ``fronts``: the build's decided fronts (the door a stock exterior is set at is on
    the front the facade is drawn with).
    ``places``: the map's named places: a pick whose building holds another business
    keeps its building and its generated front (``other_businesses``,
    docs/spikes/102)."""
    from saearth.generate.business import place_exteriors
    from saearth.generate.restarts import DoorFinder
    from saearth.generate.standins import Standin

    sets, note = load_exteriors(plan, install, cat)
    if not sets:
        plan.exterior_note = note
        return []
    finder = DoorFinder(list(roofed), road_graph, fronts)
    picks = []
    site_of = {s.pick_id: s for s in plan.sites}
    for p, _rule, _ in plan.resolved:
        s = site_of.get(p.id)
        if s is None or s.front_only or p.service not in sets:
            # A shop without an entrance never gets the game's own shop building.
            continue
        found, _ = finder.find(p)
        if found is None or found.building != s.building:
            continue
        d = found.door
        picks.append((p.id, p.service, s.building, d.x, d.y, d.heading_deg))
    ground = None
    if heights is not None:
        from saearth.build.glue.facades import standin_ground_check

        ground = standin_ground_check(heights, spacing, origin, cat)
    placed, failed = place_exteriors(
        picks,
        sets,
        roofed,
        road_graph,
        extent,
        ground=ground,
        others=other_businesses(plan, places, roofed, preset_name),
    )
    plan.exteriors = placed
    plan.exterior_note = (
        note
        + f"; placed {len(placed)} ("
        + ", ".join(f"{e.pick_id} {e.model} shift {e.shift_m:g}" for e in placed)
        + "); kept the building and the generated front: "
        + ("; ".join(f"{pid}: {why}" for pid, why in failed) or "none")
    )
    by_id = {b.id: b for b in roofed}
    out = []
    for e in placed:
        b = by_id[e.building]
        out.append(
            Standin(
                e.building,
                e.model,
                e.x,
                e.y,
                e.heading_deg,
                0.0,
                0.0,
                1.0,
                (b.centroid[0], b.centroid[1], b.area_m2),
            )
        )
    return out
