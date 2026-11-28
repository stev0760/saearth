"""Buildings the build left out or replaced, as findings (docs/spikes/54, fault 6).

Rural Test lost 376 footprints and a 21,653 m2 strip of shops (replaced by a stock body
shop, docs/spikes/50) and the log said neither why nor which. Every footprint that is
not drawn as itself becomes a finding with its reason, area and position:

- ``building_dropped``: left out by the building model (outline unreadable, under
  ``building=no``, underground, crossing the map edge, too small) or by the clean-up of
  machine-derived footprints (small, duplicate, on a road, in water).
- ``building_replaced``: drawn as a stock model instead (a stand-in church or barn, a
  service's stock exterior, a stock Pay 'n' Spray, a safe house's drive-in garage).

Severity by size and source: a mapped (not machine-derived) footprint of
``LARGE_M2`` or more is **high** (a landmark-sized hole in the town); other mapped
footprints are medium when dropped and low when replaced; machine-derived detections
are low. One summary note lists the largest first, so the list a person reads starts
with what matters.

Pure: findings in a fixed order (by area, then ID); IDs from kind and feature.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from saearth.generate.analysis import Finding, make
from saearth.model.buildings import DroppedShape

LARGE_M2 = 1000.0
"""Own choice: a mapped footprint this big or bigger that is left out or replaced is a
high finding (a supermarket, a school wing, a factory hall; the stock stand-ins and
garages fit lots of 165 to 700 m2)."""
PLAIN = {"not wholly inside the extent": "it crosses the edge of the map"}
"""Plain words for the model's terse reasons (the reason itself stays in the data)."""
SUMMARY_COUNT = 8
"""Largest losses named in the summary note."""


@dataclass(frozen=True)
class Loss:
    id: str
    kind: str
    """``building_dropped`` or ``building_replaced``."""
    why: str
    x: float | None
    y: float | None
    area_m2: float
    machine: bool


def losses(
    dropped: Iterable[tuple[str, str]],
    where: Mapping[str, DroppedShape],
    replaced: Iterable[tuple[str, str, tuple[float, float], float, bool]] = (),
) -> list[Loss]:
    """Dropped (ID, reason) with their shapes, and replaced (ID, by what, centroid,
    area, machine), largest first, then by ID."""
    out: list[Loss] = []
    for fid, why in dropped:
        sh = where.get(fid)
        out.append(
            Loss(
                fid,
                "building_dropped",
                why,
                sh.x if sh is not None else None,
                sh.y if sh is not None else None,
                sh.area_m2 if sh is not None else 0.0,
                sh.machine if sh is not None else False,
            )
        )
    seen: set[str] = set()
    for fid, by, (cx, cy), area, machine in replaced:
        if fid in seen:
            continue
        seen.add(fid)
        out.append(Loss(fid, "building_replaced", by, float(cx), float(cy), float(area), machine))
    out.sort(key=lambda lo: (-lo.area_m2, lo.kind, lo.id))
    return out


def severity(loss: Loss) -> str:
    if loss.machine:
        return "low"
    if loss.area_m2 >= LARGE_M2:
        return "high"
    return "medium" if loss.kind == "building_dropped" else "low"


def detect_building_losses(items: Sequence[Loss]) -> tuple[Finding, ...]:
    out: list[Finding] = []
    for lo in items:
        source = "machine-detected" if lo.machine else "mapped"
        size = f"{lo.area_m2:.0f} m2" if lo.area_m2 > 0 else "no area"
        if lo.kind == "building_dropped":
            why = PLAIN.get(lo.why, lo.why)
            statement = (
                f"The {source} building {lo.id} ({size}) is not in the map: {why}. "
                "Check the spot; add or redraw it by hand if it matters."
            )
        else:
            statement = (
                f"The {source} building {lo.id} ({size}) is drawn as {lo.why} instead of "
                "its own walls. Check that the stand-in fills the lot."
            )
        pos = (round(lo.x, 1), round(lo.y, 1)) if lo.x is not None and lo.y is not None else None
        out.append(
            make(
                lo.kind,
                severity(lo),  # type: ignore[arg-type]
                pos,
                (lo.id,),
                statement,
                data={"area_m2": round(lo.area_m2, 1), "reason": lo.why, "machine": lo.machine},
            )
        )
    return tuple(out)


def summary_note(items: Sequence[Loss]) -> str:
    """One line for the build log and the stage notes, largest first."""
    dropped = [lo for lo in items if lo.kind == "building_dropped"]
    replaced = [lo for lo in items if lo.kind == "building_replaced"]
    big = [lo for lo in items if not lo.machine and lo.area_m2 >= LARGE_M2]
    head = "; ".join(
        f"{lo.id} {lo.area_m2:.0f} m2 ({'replaced by ' if lo.kind == 'building_replaced' else ''}"
        f"{lo.why})"
        for lo in items[:SUMMARY_COUNT]
    )
    return (
        f"buildings not drawn as themselves: {len(dropped)} left out "
        f"({sum(lo.area_m2 for lo in dropped):.0f} m2), {len(replaced)} replaced by stock "
        f"models ({sum(lo.area_m2 for lo in replaced):.0f} m2), {len(big)} mapped ones of "
        f"{LARGE_M2:.0f} m2 or more; largest: {head or 'none'}"
    )
