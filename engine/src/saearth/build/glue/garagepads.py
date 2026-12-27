"""Write the safe-house garage pads (``saearth.generate.garagepads``) into the map.

One model per pad (``saegp_<garage>.dff``), one TXD with the pad picture composed on
the stock car-park tarmac of the user's own install (``saegpad.txd``, build folder
only), ``garagepads.ide``, ``garagepads.col`` (bounds only: cars stand on the ground
under the pad) and ``garagepads.ipl``. The model ids come after the tiles' (run after
``pipeline.write_tile_files``, before the road signs, whose pool skips them).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from saearth.generate.garage_signs import GarageSign
from saearth.generate.garagepads import (
    DRIVE_TEXTURE,
    DRIVE_TILE_M,
    TEXTURE,
    WALL_LOOK,
    WALL_TEXTURE,
    Driveway,
    GarageDoor,
    GaragePad,
    GarageShell,
    night_colours,
    pad_picture,
    pad_size,
)

TXD = "saegpad"
IDE_FILE = "garagepads.ide"
COL_FILE = "garagepads.col"
IPL_FILE = "garagepads.ipl"
TARMAC_LOOK = "tarmac_service"
"""The stock look of car parks and service roads (``data/textures/stock-looks.txt``)."""
DRAW_M = 150.0
HOUSE_DOOR = "burbdoor2"
"""The door of a garage that belongs to a house: a stock safe house garage door (the
4.8 m sectional door of the stock countryside safe house garage ``burbdo2``). The game
ties a door object standing at a garage's front to that garage and moves it with the
garage: nothing else is needed."""
BAY_DOOR = "CE_safedoor01"
"""The door of a service bay: the stock 4.5 m shed door with the picture of the stock
Pay 'n' Spray's own door (``sw_sheddoor2``). Not ``CE_spraydoor1`` itself: the stock
spray garage the tool places already defines that model in the map, and a model name
may be defined only once."""
DOOR_IDE = "garagedoors.ide"
"""The door models' definitions: their own file, listed in gta.dat before the first
IPL line. The game reads object.dat there, and only a model defined by then gets its
object.dat row, which is what makes a placed door a moving object and not a wall
(docs/spikes/44, docs/spikes/77)."""
DOOR_FLAG = 0x800
"""The model flag of a garage door (IDE): only such a model is moved by its garage."""
DOOR_TURN_DEG = -90.0
"""A door model is a slab across its own Y axis, and the game swings its top towards
its own +X when it opens (0x4479F0). The stock game stands every garage door with +X
into the garage (measured on eight stock garages), so the door is turned this far
from the direction out of the garage (docs/spikes/77)."""


def door_from_record(rec) -> GarageDoor | None:  # type: ignore[no-untyped-def]
    """A catalogue record as a door: its collision box gives its size, how far its
    origin is above its bottom edge, and (kept whole) where the door goes as it opens
    (``garage_signs.DoorSweep``). None when the model is no garage door, has no
    collision box, or is not a slab across its own Y axis."""
    rec = rec or {}
    col = rec.get("col") or {}
    box = col.get("bbox")
    flags = int(rec.get("flags") or 0)
    model = (rec.get("dff") or {}).get("entry")
    if not box or not flags & DOOR_FLAG or not model or not col.get("entry"):
        return None
    x0, y0, z0, x1, y1, z1 = (float(v) for v in box)
    if x1 - x0 >= y1 - y0:
        return None
    return GarageDoor(
        str(rec["name"]),
        int(rec["id"]),
        round(y1 - y0, 3),
        round(z1 - z0, 3),
        round(x1 - x0, 3),
        round(-z0, 3),
        str(rec.get("txd") or ""),
        str(model),
        str(col["entry"]),
        float(rec.get("draw_distance") or 100.0),
        flags,
        (x0, y0, z0, x1, y1, z1),
    )


def door_specs(install, library, names: Sequence[str]) -> dict[str, GarageDoor]:  # type: ignore[no-untyped-def]
    """The named stock door models, measured on the user's own files (the model
    catalogue of the library): lower-case name -> door. A name that is no usable door
    is left out."""
    from saearth.catalog.build import ensure_index
    from saearth.catalog.index import Catalog

    catalog_dir = Path(library) / "catalog"
    ensure_index(Path(install), catalog_dir)
    cat = Catalog.load(catalog_dir)
    out: dict[str, GarageDoor] = {}
    for name in sorted({n.lower() for n in names}):
        door = door_from_record(cat.get(name))
        if door is not None:
            out[name] = door
    return out


def defined_names(maps: Path) -> set[str]:
    """Lower-case names of the models the map's own IDE files define (all but the
    garage files): a door model one of them already defines is not defined again."""
    out: set[str] = set()
    for path in sorted(Path(maps).glob("*.ide")):
        if path.name.lower() in (DOOR_IDE, IDE_FILE):
            continue
        for raw in path.read_text(encoding="latin-1").splitlines():
            parts = [t.strip() for t in raw.split(",")]
            if len(parts) >= 3 and parts[0].isdigit():
                out.add(parts[1].lower())
    return out


def bare_placements(maps: Path) -> list[tuple[int, str]]:
    """(id, model) of every placement of the garage placement file whose model the
    garage IDE files define and the garage collision file does not hold. Each of
    these models gets its collision from that file and nowhere else; placed without
    one, the game reads a null collision model when the placement file loads and
    crashes (0.7.5, docs/spikes/77)."""
    from rwfury import Col

    from saearth.writers.ipl import IplInst, parse_ipl

    own: set[int] = set()
    for name in (IDE_FILE, DOOR_IDE):
        path = Path(maps) / name
        if path.is_file():
            for raw in path.read_text(encoding="latin-1").splitlines():
                parts = [t.strip() for t in raw.split(",")]
                if len(parts) >= 3 and parts[0].isdigit():
                    own.add(int(parts[0]))
    solid = {m.name.lower() for m in Col.from_bytes((Path(maps) / COL_FILE).read_bytes()).models}
    out: list[tuple[int, str]] = []
    for e in parse_ipl(Path(maps) / IPL_FILE):
        if not isinstance(e, IplInst) or e.id not in own or e.model.lower() in solid:
            continue
        if (e.id, e.model) not in out:
            out.append((e.id, e.model))
    return out


def _door_files(install, doors: Sequence[GarageDoor]):  # type: ignore[no-untyped-def]
    """Model name -> (the model file's bytes, its collision entry) of each door, read
    from the user's own gta3.img."""
    from rwfury import Col

    from saearth.catalog.sources import ImgArchive

    out = {}
    with ImgArchive(Path(install) / "models" / "gta3.img") as img:
        for door in doors:
            archive = Col.from_bytes(img.read(img.by_name[door.col.lower()]))
            entry = next(e for e in archive.models if e.name.lower() == door.model.lower())
            entry.model_id = 0
            out[door.model] = (img.read(img.by_name[door.dff.lower()]), entry)
    return out


def write(  # type: ignore[no-untyped-def]
    pads: Sequence[GaragePad],
    install,
    out: Path,
    maps: Path,
    models: Path,
    stock_lines,
    shells: Sequence[GarageShell] = (),
    doors: bool = True,
    driveways: Sequence[Driveway] = (),
    signs: Sequence[GarageSign] = (),
) -> tuple[list[tuple[str, str]], str]:
    """Write the pad, drive-in garage and driveway files. Returns (gta.dat lines as
    (kind, path under the map folder), note); the kind ``IDE_EARLY`` is the door
    models' IDE, which must be listed before the first IPL line (``DOOR_IDE``).
    ``signs``: signs of garages that are no shell (the stock sets'), written as the
    shells' own signs are: drawn only, their pictures in the garage texture file."""
    if not pads and not shells and not driveways and not signs:
        return [], "garage pads: none (no safe-house garage)"
    from saearth.build.glue.roadsignglue import _pool
    from saearth.catalog.looks import gather_textures, load_look_table
    from saearth.catalog.txdread import decode_rgba
    from saearth.writers.col import Col, build_col_model
    from saearth.writers.dff import write_dff
    from saearth.writers.ipl import IplInst, quaternion_from_heading, write_ipl
    from saearth.writers.txd import Texture, write_txd

    table = load_look_table()
    # The garages' signs: the game's own picture of each service and kind (a stock
    # look), and each business's name board (drawn by the build).
    every = [b for sh in shells for b in sh.signs] + list(signs)
    boards = sorted({(b.look, b.texture) for b in every if b.look is not None})
    stock, problems = gather_textures(
        Path(install), table, {TARMAC_LOOK, WALL_LOOK} | {look for look, _ in boards}
    )
    if TARMAC_LOOK not in stock or (shells and WALL_LOOK not in stock):
        return [], f"garage pads: none (stock textures not found: {problems})"
    textures = []
    width = depth = 0.0
    if pads:
        width, depth = pad_size(pads)
        img = pad_picture(
            decode_rgba(stock[TARMAC_LOOK], 0), width, depth, tarmac_m=table[TARMAC_LOOK].metres
        )
        textures.append(Texture(TEXTURE, img.shape[1], img.shape[0], img.tobytes()))
    if driveways:
        drive = pad_picture(
            decode_rgba(stock[TARMAC_LOOK], 0),
            DRIVE_TILE_M,
            DRIVE_TILE_M,
            tarmac_m=table[TARMAC_LOOK].metres,
            line=False,
        )
        textures.append(Texture(DRIVE_TEXTURE, drive.shape[1], drive.shape[0], drive.tobytes()))
    if shells:
        wall = decode_rgba(stock[WALL_LOOK], 0)
        textures.append(Texture(WALL_TEXTURE, wall.shape[1], wall.shape[0], wall.tobytes()))
    signed: set[str] = set()
    for look, name in boards:
        if look not in stock:
            continue  # named in the problems; the garage then stands without its sign
        pic = decode_rgba(stock[look], 0)
        textures.append(Texture(name, pic.shape[1], pic.shape[0], pic.tobytes()))
        signed.add(name)
    for b in every:
        if b.picture is not None and b.texture not in signed:
            pic = b.picture
            textures.append(Texture(b.texture, pic.shape[1], pic.shape[0], pic.tobytes()))
            signed.add(b.texture)
    write_txd(textures, models / f"{TXD}.txd")
    pool = _pool(Path(install), out, maps, stock_lines)
    # The door models: defined by the map under its own ids (the stock exterior
    # model lists are not loaded), from the user's own files.
    used = sorted(
        {sh.door_model for sh in shells if doors and sh.door and sh.door_model},
        key=lambda d: d.model.lower(),
    )
    door_ids: dict[str, int] = {}
    door_ide = ["objs"]
    door_cols = []
    if used:
        files = _door_files(install, used)
        for d in used:
            data, entry = files[d.model]
            door_ids[d.model] = pool.take(1)[0]
            (models / f"{d.model}.dff").write_bytes(data)
            door_cols.append(entry)
            door_ide.append(
                f"{door_ids[d.model]}, {d.model}, {d.txd}, {max(d.draw, 150.0):g}, {d.flags}"
            )
        door_ide.append("end")
        (maps / DOOR_IDE).write_text("\n".join(door_ide) + "\n", encoding="ascii", newline="\n")
    else:
        (maps / DOOR_IDE).unlink(missing_ok=True)
    ide = ["objs"]
    col = Col()
    # The doors' own collision first: a placed model with no collision crashes the
    # game when its placement file loads (docs/spikes/77).
    col.models = list(door_cols)
    insts = []
    for pad in pads:
        mid = pool.take(1)[0]
        write_dff(
            pad.mesh,
            models / f"{pad.name}.dff",
            model_name=pad.name,
            ambient=0.0,
            diffuse=0.0,
            night_colors=night_colours(pad.mesh),
        )
        col.models.append(build_col_model(None, model_name=pad.name, cover=pad.mesh.positions))
        ide.append(f"{mid}, {pad.name}, {TXD}, {DRAW_M:g}, 0")
        insts.append(IplInst(mid, pad.name, 0, *pad.origin, 0.0, 0.0, 0.0, 1.0))
    for dw in driveways:
        mid = pool.take(1)[0]
        write_dff(
            dw.mesh,
            models / f"{dw.name}.dff",
            model_name=dw.name,
            ambient=0.0,
            diffuse=0.0,
            night_colors=night_colours(dw.mesh),
        )
        col.models.append(build_col_model(None, model_name=dw.name, cover=dw.mesh.positions))
        ide.append(f"{mid}, {dw.name}, {TXD}, {DRAW_M:g}, 0")
        insts.append(IplInst(mid, dw.name, 0, *dw.origin, 0.0, 0.0, 0.0, 1.0))
    for sh in shells:
        mid = pool.take(1)[0]
        write_dff(
            sh.mesh,
            models / f"{sh.name}.dff",
            model_name=sh.name,
            ambient=0.0,
            diffuse=0.0,
            night_colors=night_colours(sh.mesh),
        )
        col.models.append(build_col_model(sh.mesh, model_name=sh.name))
        ide.append(f"{mid}, {sh.name}, {TXD}, {DRAW_M:g}, 0")
        insts.append(IplInst(mid, sh.name, 0, *sh.origin, 0.0, 0.0, 0.0, 1.0))
        if doors and sh.door is not None and sh.door_model is not None:
            x, y, z, heading = sh.door
            door = sh.door_model
            q = quaternion_from_heading((heading + DOOR_TURN_DEG) % 360.0)
            insts.append(
                IplInst(door_ids[door.model], door.model, 0, x, y, round(z + door.origin_up, 3), *q)
            )
    written: list[GarageSign] = []
    for b in every:
        if b.texture not in signed:
            continue  # its stock picture is not in the install (named in the problems)
        # A sign or name board: drawn only (bounds for the collision file).
        mid = pool.take(1)[0]
        write_dff(
            b.mesh,
            models / f"{b.name}.dff",
            model_name=b.name,
            ambient=0.0,
            diffuse=0.0,
            night_colors=night_colours(b.mesh),
        )
        col.models.append(build_col_model(None, model_name=b.name, cover=b.mesh.positions))
        ide.append(f"{mid}, {b.name}, {TXD}, {DRAW_M:g}, 0")
        insts.append(IplInst(mid, b.name, 0, *b.origin, 0.0, 0.0, 0.0, 1.0))
        written.append(b)
    ide.append("end")
    (maps / IDE_FILE).write_text("\n".join(ide) + "\n", encoding="ascii", newline="\n")
    (maps / COL_FILE).write_bytes(col.to_bytes())
    write_ipl(insts, maps / IPL_FILE)
    bare = bare_placements(maps)
    if bare:
        raise ValueError(
            "garage models placed without collision: "
            + ", ".join(f"{name} (id {mid})" for mid, name in bare)
        )
    note = (
        f"garage pads: {len(pads)} pads"
        + (f" of {width:.1f} x {depth:.1f} m with a painted edge line" if pads else "")
        + f"; drive-in garages: {len(shells)} (walls and roof on {table[WALL_LOOK].texture}), "
        + (
            f"{sum(sh.door_model is not None for sh in shells)} stock doors ("
            + ", ".join(sorted({sh.door_model.model for sh in shells if sh.door_model}))
            + ")"
            if doors and any(sh.door_model is not None for sh in shells)
            else "no doors"
        )
        + f"; driveways: {len(driveways)}"
        + "; service bays with the stock sign: "
        + f"{sum(any(b.what == 'brand' and b in written for b in sh.signs) for sh in shells)}"
        + f"; garage signs written: {sum(b.what == 'brand' for b in written)} stock signs, "
        + f"{sum(b.what == 'name' for b in written)} name boards"
        + (f" (stock pictures not found: {problems})" if len(written) < len(every) else "")
    )
    lines = [("COLFILE", COL_FILE), ("IDE", IDE_FILE), ("IPL", IPL_FILE)]
    if used:
        # Not a gta.dat kind: the caller lists this IDE before the first IPL line.
        lines.append(("IDE_EARLY", DOOR_IDE))
    return lines, note
