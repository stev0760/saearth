"""The mod garages in the map build (``saearth.scm.modshops``).

A map whose mod-garage picks got a garage (a stock set, a bay or a box) carries a copy
of the user's own mod-shop script with those garages in it, inside its main.scm, run as
an ordinary thread that our own start condition starts (``saearth.scm.modshops``); the
stock streamed CARMOD1 is never started. The build report ``modshops.json`` lists every
site, so the next test in game can tell which copy ran. The carried copy was not tested
in game; the earlier delivery as a loose ``carmod1.scm`` was, and did not work (the game
ran the stock script), so a build removes a file of that name it finds.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

__all__ = ["LEGACY_SCRIPT_FILE", "REPORT_FILE", "mod_shop_parts"]

REPORT_FILE = "modshops.json"
LEGACY_SCRIPT_FILE = "carmod1.scm"
"""What earlier builds wrote into the map's ``data/script`` folder (ModLoader handed it to
its main-script handler and the game never used it): removed by every build."""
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
    order (``pick_order``: pick IDs). The ModShopScript carries the patched script for
    our main.scm. Removes a loose script an earlier build left in ``script_dir``.
    ``stock_tables``: the user's main.scm tables (None: not the expected script, so no
    mod shops)."""
    from saearth.scm import modshops as ms

    (Path(script_dir) / LEGACY_SCRIPT_FILE).unlink(missing_ok=True)
    rank = {pid: k for k, pid in enumerate(pick_order)}
    mine = sorted(
        (g for g in garages if g.garage_type in ms.SITES_BY_TYPE),
        key=lambda g: (rank.get(g.pick_id, len(rank)), g.name),
    )
    if not mine:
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
        carried = ms.carry(patched.data)
    except ms.ModShopError as exc:
        return None, [*notes, f"mod garages: left out, {exc}"], None
    if number >= len(stock_tables.streamed) or (
        stock_tables.streamed[number][0].upper() != ms.SCRIPT_NAME
    ):
        return (
            None,
            [*notes, f"mod garages: left out, script {number} is not {ms.SCRIPT_NAME}"],
            None,
        )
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
        carried,
        tuple(fixes),
    )
    unused = [
        f"{labels.get(t, t)} site {k + 1}"
        for t, n in ms.SITES_BY_TYPE.items()
        for k in range(slot[t], n)
    ]
    report = {
        "format": 2,
        "tested_in_game": False,
        "script": "data/script/main.scm",
        "delivery": (
            f"carried in main.scm: the user's {ms.SCRIPT_NAME} (streamed script {number}) "
            "patched, its jumps made absolute, run as an ordinary thread that our thread "
            f"{ms.THREAD} starts; the stock streamed script is never started"
        ),
        "script_number": number,
        "size": len(patched.data),
        "carried_size": len(carried.code),
        "unused_sites_moved_to": list(ms.UNUSED_POINT),
        "unused_sites": unused,
        "instance_global": ms.G_INSTANCES,
        "sites": rows,
        "how_to_tell": [
            "1. The door opens for a car of the garage's kind (ordinary car: TransFender, "
            "lowrider: Loco Low Co, street racer: Wheel Arch Angels): the garage type and "
            "its activation work.",
            f"2. Once the door is open, global {ms.G_INSTANCES} reads 1 and a thread named "
            "carmod runs: our thread started the copy in main.scm.",
            "3. With the player in a car near the garage, the shop's marker stands on the "
            "garage's trigger point (the copy's idle checks draw it every frame). Stopping "
            "on it starts the shop: global 40328 goes to 1 or more and the screen fades into "
            "the shop.",
            "4. After the visit the car stands back at the trigger point. The copy ends when "
            "the player's car leaves the 4 m box around that point (global 40328 goes from "
            f"3 to 0 and global {ms.G_INSTANCES} to 0 in the same frame); while the door is "
            f"still open, {ms.THREAD} starts a fresh copy at once, so {ms.G_INSTANCES} reads "
            "1 again, as the stock game restarts its own. A copy then runs, idle, until the "
            "next visit ends or the player dies or is arrested; driving away, leaving the "
            "car or the door closing does not end it, in the stock game either.",
            "5. Where the map's ground passes through a stock mod-shop point (such as the "
            "stock Idlewood TransFender at 1042.0, -1019.9), a car stopped there starts "
            "nothing: the stock script is not running.",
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
        f"mod garages: {ms.SCRIPT_NAME} (script {number}, {len(patched.data)} bytes) carried "
        f"in main.scm ({len(carried.code)} bytes), {len(unused)} unused sites moved out of "
        "reach; not tested in game"
    )
    return script, notes, report


def write_report(out: Path, report: dict[str, Any] | None) -> None:
    """``REPORT_FILE`` in the build folder (removed when the map has no mod garages)."""
    path = Path(out) / REPORT_FILE
    if report is None:
        path.unlink(missing_ok=True)
        return
    path.write_bytes((json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8"))
