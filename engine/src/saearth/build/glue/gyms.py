"""The gyms' fighting styles in the map build (``saearth.scm.gyms``).

A map whose gym picks got doors carries the stock fighting-style mission of each gym
room a door leads into, lifted from the user's own main.scm, and our copy of the stock
thread that starts them. Which room a door leads into is read from the interior marker
of the same name in the stock placement files the map keeps (its interior area); a map
without a gym door carries none of it. The missions need the mission groundwork
(``saearth.scm.missions``), so a map without side jobs gets it for its gyms.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

__all__ = ["GYM_SERVICE", "add_gyms"]

GYM_SERVICE = "gym"


def add_gyms(
    install: str | Path,
    mission_script: Any,
    door_areas: Mapping[str, int],
    markers: Iterable[str],
) -> tuple[Any, list[str]]:
    """(MissionScript or None, notes): ``mission_script`` with the gym missions of the
    rooms the map's gym doors (``markers``) lead into. ``door_areas``: interior area by
    marker name (``services.kept_interior_areas``)."""
    from saearth.scm import gyms
    from saearth.scm.missions import MissionScript

    names = sorted({m.upper() for m in markers})
    if not names:
        return mission_script, []
    notes = [f"gyms: no stock interior for door {n}" for n in names if n not in door_areas]
    areas = sorted({door_areas[n] for n in names if n in door_areas})
    if not areas:
        return mission_script, notes
    entries, lift_notes = gyms.gyms_from_install(install, areas)
    notes += lift_notes
    if not entries:
        return mission_script, notes
    if mission_script is None:
        mission_script = MissionScript(tuple(entries))
    else:
        mission_script = dataclasses.replace(
            mission_script, entries=tuple(mission_script.entries) + tuple(entries)
        )
    mission_script.validate()
    for e in entries:
        assert e.room_trigger is not None
        notes.append(
            f"gyms: {e.id} (registry {e.number}) in interior area {e.room_trigger.area}, {e.source}"
        )
    return mission_script, notes
