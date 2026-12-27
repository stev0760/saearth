"""The parachute and camera scripts in the map build (``saearth.scm.carried``).

A map whose pickups include a parachute or a camera gets our start condition for the
stock script of that item, as the stock main loop has it; a map without either gets
nothing, and its main.scm is byte for byte what it was. The scripts themselves run from
the user's own script.img, unchanged. Every fact the start relies on is checked against
the user's files first (script numbers and globals, no jump into the stock main part, the
parachute's models in the model table and in a kept IDE file, its tuning in the stock
start-up); a check that fails leaves that item out with a note. Not tested in game.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from saearth.scm.carried import CarriedScripts
    from saearth.scm.minimal import StockTables

__all__ = ["carried_scripts", "item_models", "pickup_models"]


def item_models() -> tuple[int, int]:
    """(parachute pickup model, camera pickup model) from the pickup item table
    (``data/pickups/stock-items.txt``)."""
    from saearth.generate.pickup_items import load_pickup_items

    items = load_pickup_items()
    camera = [i.model_id for i in items.variants.get("gift", ()) if i.name == "camera"]
    return items.items["parachute"].model_id, camera[0] if camera else -1


def _check_script(install: Path, name: str, number: int) -> str | None:
    """Why the stock script ``name`` cannot be started as read, or None."""
    from saearth.scm import layout, reader
    from saearth.scm import walk as _w

    try:
        script = reader.read_installed_streamed(install, name)
    except (OSError, KeyError, _w.WalkError) as exc:
        return f"{name} is not readable ({exc})"
    if script.number != number:
        return f"{name} is script {script.number} in script.img's table, not {number}"
    if script.main_jumps:
        return f"{name} jumps into the stock main part"
    expected = next((s.ranges for s in layout.STOCK_SCRIPTS if s.name == name), None)
    if script.global_ranges() != expected:
        return f"{name} uses other globals than the 1.0 script"
    return None


def carried_scripts(
    install: str | Path,
    pickup_models: set[int],
    stock_tables: StockTables | None,
) -> tuple[StockTables | None, CarriedScripts | None, list[str]]:
    """(StockTables or None, CarriedScripts or None, notes) for a map whose pickups have
    the models ``pickup_models``. ``stock_tables``: the tables already taken over from
    the user's main.scm (None: read here when an item needs them)."""
    from saearth.build.glue import stock as stockglue
    from saearth.generate.shop_doors import load_door_table
    from saearth.scm import carried as sc
    from saearth.scm.minimal import StockTables
    from saearth.scm.stock import read_header

    parachute_model, camera_model = item_models()
    wanted = []
    if parachute_model in pickup_models:
        wanted.append(sc.PARACHUTE_SCRIPT)
    if camera_model in pickup_models:
        wanted.append(sc.CAMERA_SCRIPT)
    if not wanted:
        return stock_tables, None, []
    install = Path(install)
    main_scm = install / "data" / "script" / "main.scm"
    try:
        data = main_scm.read_bytes()
        header = read_header(main_scm)
    except (OSError, ValueError) as exc:
        return stock_tables, None, [f"item scripts: off, main.scm is not readable ({exc})"]
    if load_door_table().expect.check(
        [n for n, _ in header.streamed], len(header.model_names), header.global_space
    ):
        return stock_tables, None, ["item scripts: off, main.scm is not the expected stock script"]
    tables = stock_tables or StockTables(tuple(header.model_names), tuple(header.streamed))
    numbers = {n.upper(): k for k, (n, _) in enumerate(tables.streamed)}
    notes: list[str] = []
    found: dict[str, int] = {}
    for name in wanted:
        number = numbers.get(name)
        why = (
            f"{name} is not in main.scm's streamed table"
            if number is None
            else _check_script(install, name, number)
        )
        if why is not None:
            notes.append(f"item scripts: {name} left out, {why}")
        else:
            assert number is not None
            found[name] = number
    tuning = None
    if sc.PARACHUTE_SCRIPT in found:
        why = None
        for entry, model in sc.PARACHUTE_MODELS.items():
            if entry >= len(tables.model_names) or tables.model_names[entry].upper() != model:
                why = f"model table entry {entry} is not {model}"
        if why is None:
            try:
                defined = stockglue.kept_model_names(install)
            except (OSError, ValueError) as exc:
                defined, why = set(), f"the game's IDE files are not readable ({exc})"
            missing = [m for m in sc.PARACHUTE_MODELS.values() if m.lower() not in defined]
            if why is None and missing:
                why = f"{', '.join(missing)} not defined by a kept IDE file"
        if why is None:
            try:
                tuning = sc.read_tuning(data)
            except ValueError as exc:
                tuning, why = {}, f"the stock start-up is not readable ({exc})"
            if why is None and sorted(tuning) != sorted(sc.TUNING):
                why = "the stock start-up does not set its tuning once each"
        if why is not None:
            notes.append(f"item scripts: {sc.PARACHUTE_SCRIPT} left out, {why}")
            del found[sc.PARACHUTE_SCRIPT]
            tuning = None
    if not found:
        return stock_tables, None, notes
    script = sc.CarriedScripts(
        parachute=found.get(sc.PARACHUTE_SCRIPT),
        camera=found.get(sc.CAMERA_SCRIPT),
        tuning=tuning,
    )
    script.validate(len(tables.streamed))
    notes.append(
        "item scripts: started as the stock main loop starts them: "
        + ", ".join(f"{n} (script {k})" for n, k in found.items())
    )
    return tables, script, notes


def pickup_models(script: Any) -> set[int]:
    """The model ids of a ``saearth.scm.pickups.PickupScript`` (None: none)."""
    return {p.model_id for p in script.pickups} if script is not None else set()
