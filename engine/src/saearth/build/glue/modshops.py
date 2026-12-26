"""The mod garages in the map build (``saearth.scm.modshops``).

A map whose mod-garage picks got a garage (a stock set, a bay or a box) carries a copy
of the user's own mod-shop script with those garages in it, as a loose
``carmod1.scm`` in the map's ModLoader folder (ModLoader loads loose streamed scripts in
place of the archive's; not tested in game), and our main.scm starts it as the stock
main does. The build report ``modshops.json`` lists every site, so the first test in
game can tell which copy ran. Nothing here was tested in game.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

__all__ = ["REPORT_FILE", "SCRIPT_FILE", "mod_shop_parts"]

REPORT_FILE = "modshops.json"
SCRIPT_FILE = "carmod1.scm"
"""In the map's ``data/script`` folder, beside main.scm: ModLoader's streamed-script
override takes a loose file by its name (``std.stream``)."""
FIX_TOLERANCE_DEG = 1.0
"""Own choice: a later TransFender whose heading differs from the first one's by more
than this gets its car turned by our thread."""
SOURCES = {
    "saes": "stock building",
    "saeb": "bay built onto the side of the business",
    "saeg": "bay built on the forecourt",
}


def _angle(a: float, b: float) -> float:
    d = (a - b) % 360.0
    return min(d, 360.0 - d)


def mod_shop_parts(
    install: str | Path,
    garages: Sequence[Any],
    pick_order: Sequence[str],
    script_dir: Path,
    stock_tables: Any,
    table: Any,
) -> tuple[Any, list[str], dict[str, Any] | None]:
    """(ModShopScript or None, notes, report or None) for the map's mod garages among
    ``garages`` (``shop_doors.GaragePlan``; a garage of a tuning type is one), in pick
    order (``pick_order``: pick IDs). Writes the patched script into ``script_dir``, or
    removes an old one when the map has none. ``stock_tables``: the user's main.scm
    tables (None: not the expected script, so no mod shops)."""
    from saearth.scm import modshops as ms

    target = Path(script_dir) / SCRIPT_FILE
    rank = {pid: k for k, pid in enumerate(pick_order)}
    mine = sorted(
        (g for g in garages if g.garage_type in ms.SITES_BY_TYPE),
        key=lambda g: (rank.get(g.pick_id, len(rank)), g.name),
    )
    if not mine:
        target.unlink(missing_ok=True)
        return None, [], None
    notes: list[str] = []
    labels = {
        r.garage_type: (r.label or r.variant or r.service)
        for r in table.garages
        if r.garage_type in ms.SITES_BY_TYPE
    }
    kept, used = [], {}
    for g in mine:
        cap = ms.SITES_BY_TYPE[g.garage_type]
        if used.get(g.garage_type, 0) >= cap:
            notes.append(
                f"mod garages: {g.pick_id} ({g.name}) left out, a map has at most {cap} "
                f"{labels.get(g.garage_type, g.garage_type)}"
            )
            continue
        used[g.garage_type] = used.get(g.garage_type, 0) + 1
        kept.append(g)
    if stock_tables is None:
        target.unlink(missing_ok=True)
        return (
            None,
            [*notes, "mod garages: not run, the user's main.scm is not the expected one"],
            None,
        )
    sites = []
    for g in kept:
        x, y, z = g.inside_point()
        sites.append(ms.Site(g.garage_type, x, y, z, g.inside_heading()))
    try:
        number, patched = ms.patch_installed(install, sites)
    except ms.ModShopError as exc:
        target.unlink(missing_ok=True)
        return None, [*notes, f"mod garages: left out, {exc}"], None
    if number >= len(stock_tables.streamed) or (
        stock_tables.streamed[number][0].upper() != ms.SCRIPT_NAME
    ):
        target.unlink(missing_ok=True)
        return (
            None,
            [*notes, f"mod garages: left out, script {number} is not {ms.SCRIPT_NAME}"],
            None,
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(patched.data)
    first = patched.headings.get(ms.TYPE_TRANSFENDER)
    fixes, rows = [], []
    slot = {t: 0 for t in ms.SITES_BY_TYPE}
    for g, site in zip(kept, sites, strict=True):
        k = slot[g.garage_type]
        slot[g.garage_type] += 1
        written = patched.headings[g.garage_type]
        fixed = (
            g.garage_type == ms.TYPE_TRANSFENDER
            and k > 0
            and first is not None
            and _angle(site.heading, first) > FIX_TOLERANCE_DEG
        )
        if fixed:
            fixes.append(ms.HeadingFix(site.x, site.y, site.z, site.heading))
        rows.append(
            {
                "kind": labels.get(g.garage_type, str(g.garage_type)),
                "garage_type": g.garage_type,
                "ipl_type": g.written_type,
                "site": k + 1,
                "garage": g.name,
                "pick": g.pick_id,
                "building": g.building,
                "made_as": SOURCES.get(g.name[:4], "garage"),
                "trigger": [round(v, 3) for v in (site.x, site.y, site.z)],
                "heading": round(site.heading, 3),
                "script_heading": written,
                "heading_set_by_our_thread": fixed,
                "box": {"corner": list(g.corner), "front": list(g.front), "back": list(g.back)},
            }
        )
    script = ms.ModShopScript(
        tuple(ms.ScriptGarage(g.name, g.garage_type, g.written_type) for g in kept),
        number,
        tuple(fixes),
    )
    unused = [
        f"{labels.get(t, t)} site {k + 1}"
        for t, n in ms.SITES_BY_TYPE.items()
        for k in range(slot[t], n)
    ]
    report = {
        "format": 1,
        "tested_in_game": False,
        "script": f"data/script/{SCRIPT_FILE}",
        "delivery": "a loose streamed script in the map's ModLoader folder (std.stream)",
        "script_number": number,
        "size": len(patched.data),
        "unused_sites_moved_to": list(ms.UNUSED_POINT),
        "unused_sites": unused,
        "instance_global": ms.G_INSTANCES,
        "sites": rows,
        "how_to_tell": [
            "1. The door opens for a car of the garage's kind (ordinary car: TransFender, "
            "lowrider: Loco Low Co, street racer: Wheel Arch Angels): the garage type and "
            "its activation work.",
            f"2. Global {ms.G_INSTANCES} reads 1 or more once the door is open: our start "
            "condition started the script.",
            "3. While the script runs and the player sits in a car, a marker sphere stands "
            "on each site's trigger point (the script's idle checks draw it every frame), "
            "visible before the car stops: the patched copy runs (the stock copy draws its "
            "spheres at the stock San Andreas points, none here). Stopping on it starts the "
            "shop and global 40328 goes to 1 or more.",
        ],
    }
    for row in rows:
        notes.append(
            f"mod garages: {row['kind']} site {row['site']} {row['garage']} ({row['made_as']}) "
            f"for {row['pick']} building {row['building']}, trigger "
            f"{tuple(row['trigger'])}, heading {row['heading']:g}"
            + (" (set by our thread)" if row["heading_set_by_our_thread"] else "")
        )
    notes.append(
        f"mod garages: {SCRIPT_FILE} written ({len(patched.data)} bytes, script {number}), "
        f"{len(unused)} unused sites moved out of reach; not tested in game"
    )
    return script, notes, report


def write_report(out: Path, report: dict[str, Any] | None) -> None:
    """``REPORT_FILE`` in the build folder (removed when the map has no mod garages)."""
    path = Path(out) / REPORT_FILE
    if report is None:
        path.unlink(missing_ok=True)
        return
    path.write_bytes((json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8"))
