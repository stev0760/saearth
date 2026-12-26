"""The game's placement pools: a map never asks for more than they hold.

The 1.0 exe keeps every static placement of the map (an IPL instance whose model has no
object.dat row) in the Buildings pool of 13,000, and every placement whose model has a
row in the Dummys pool (5,000 with the runtime plugin). York, the first city, came to
11,767 and 3,804 (docs/spikes/59). This is the build's last placement step: after the
placement files are written, it counts both pools as the build always did and, when a
count passes its budget (headroom kept below the pool), thins optional placements by rule
in a fixed order until it fits:

-1. gravestones of the cemetery fill (``graves*.ipl``, docs/spikes/103), from the end of
   their files: the build writes every cemetery's first stones first (those by its roads
   and walks), so the last of each cemetery go first;
0. field fence pieces (the knock-over ranch fence along fields, ``fieldfence*.ipl``,
   docs/spikes/63), from the end of their files: the build writes them nearest roads,
   tracks and farm buildings first, so the far ones go first;
1. lived-in kit objects (bags, crates, drums, dumpsters, pallets, yard fences,
   billboards), utility poles last within them;
2. generic street props: bins, benches, bollards, post boxes, hydrants, small bushes;
3. hay bales and field clutter;
4. street-name posts, those at the junctions with the fewest street names first.

Never buildings, roads, terrain, shop fronts, safe houses, pickups, lamps, traffic
lights or trees. Within a class the order is a fixed hash of the placement, so thinning
spreads evenly over the map. When even that does not fit, the build stops with a plain
error. Only placement files the build wrote are touched (rule 5: this is the writers'
step); every removal is counted and logged, and the caller adds a finding.

Deterministic: files in name order, a stable hash per line.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

BUILDING_POOL = 13000
BUILDING_BUDGET = 12400
"""Own choice: 600 slots of headroom below the pool for what the game adds at run time."""
BUILDING_OUTSIDE_MAP = 279
"""Static placements of the kept stock files and the game itself (logged in d41c,
docs/spikes/41)."""
DUMMY_BUDGET = 4850
"""Own choice: below the map's 5,000 of the plugin's pool of 8,000
(``roadsignglue.DUMMY_MAP_SHARE``), less its margin. The other 3,000 slots are for the
stock interiors' props, which stream in when the player enters a shop."""
DUMMY_OUTSIDE_MAP = 53

SECTIONS = ("inst", "end", "cull", "pick", "path", "grge", "enex", "jump", "occl")


def _low(name: str) -> str:
    return name.strip().lower()


KIT_LAST = ("telgrphpole", "pole")
GENERIC_PROPS = (
    "wastebin",
    "bin",
    "bench",
    "bollard",
    "postbox",
    "fire_hydrant",
    "hydrant",
    "bush",
    "blackbag",
)
FIELD_CLUTTER = ("bale", "hay", "haystack")


@dataclass(frozen=True)
class Placement:
    file: str
    line: int
    model: str
    x: float
    y: float


@dataclass
class PoolReport:
    buildings_before: int
    dummies_before: int
    buildings: int = 0
    dummies: int = 0
    removed: dict[str, int] = field(default_factory=dict)

    def note(self) -> str:
        thinned = ", ".join(f"{k} {v}" for k, v in self.removed.items() if v) or "nothing"
        return (
            f"placement pools: buildings {self.buildings_before} -> {self.buildings} "
            f"(budget {BUILDING_BUDGET} of {BUILDING_POOL}), dummies {self.dummies_before} -> "
            f"{self.dummies} (budget {DUMMY_BUDGET}); thinned {thinned}"
        )


def read_placements(maps: Path) -> list[Placement]:
    """Every ``inst`` line of the text IPL files in ``maps`` (name order)."""
    out: list[Placement] = []
    for path in sorted(Path(maps).glob("*.ipl")):
        section = ""
        for k, raw in enumerate(path.read_text(encoding="latin-1").splitlines()):
            line = raw.strip()
            low = line.lower()
            if low in SECTIONS:
                section = low
                continue
            if section != "inst" or not line or line.startswith("#"):
                continue
            parts = [t.strip() for t in line.split(",")]
            if len(parts) < 6:
                continue
            try:
                x, y = float(parts[3]), float(parts[4])
            except ValueError:
                continue
            out.append(Placement(path.name, k, parts[1], x, y))
    return out


def _rank(p: Placement) -> str:
    return hashlib.sha1(f"{p.file}|{p.model}|{p.x:.2f}|{p.y:.2f}".encode()).hexdigest()


def classify(p: Placement, name_posts: frozenset[tuple[float, float]]) -> int | None:
    """Thinning class -1..4 (module notes), or None for placements never thinned."""
    f = p.file.lower()
    m = _low(p.model)
    if f.startswith("graves"):
        return -1
    if f.startswith("fieldfence"):
        return 0
    if any(k in m for k in FIELD_CLUTTER):
        return 3
    if f.startswith("kit"):
        return 1
    if f.startswith("props") and any(k in m for k in GENERIC_PROPS):
        return 2
    if f.startswith(("farm", "field")):
        return 3
    if f.startswith("roadsigns") and (round(p.x, 1), round(p.y, 1)) in name_posts:
        return 4
    return None


def _order(
    cands: list[Placement], cls: int, junction_names: Callable[[Placement], int] | None
) -> list[Placement]:
    if cls in (-1, 0):
        return sorted(cands, key=lambda p: (p.file, p.line), reverse=True)
    if cls == 1:
        return sorted(cands, key=lambda p: (any(k in _low(p.model) for k in KIT_LAST), _rank(p)))
    if cls == 4 and junction_names is not None:
        return sorted(cands, key=lambda p: (junction_names(p), _rank(p)))
    return sorted(cands, key=_rank)


def plan_thinning(
    placements: Sequence[Placement],
    dynamic: frozenset[str],
    *,
    name_posts: frozenset[tuple[float, float]] = frozenset(),
    junction_names: Callable[[Placement], int] | None = None,
    extra_dummies: int = 0,
    building_budget: int = BUILDING_BUDGET,
    dummy_budget: int = DUMMY_BUDGET,
) -> tuple[set[tuple[str, int]], PoolReport]:
    """Which (file, line) to drop so both pools fit, and the report. ``dynamic``: model
    names (lower case) with an object.dat row. ``extra_dummies``: dummies not in the
    files (knock-over signs counted elsewhere). Raises ValueError when even thinning
    every optional placement does not fit."""
    is_dyn = [_low(p.model) in dynamic for p in placements]
    b = sum(1 for d in is_dyn if not d) + BUILDING_OUTSIDE_MAP
    d = sum(1 for x in is_dyn if x) + DUMMY_OUTSIDE_MAP + extra_dummies
    report = PoolReport(b, d)
    drop: set[tuple[str, int]] = set()
    names = {
        -1: "gravestones",
        0: "field fences",
        1: "kit objects",
        2: "generic props",
        3: "field clutter",
        4: "street-name posts",
    }
    by_cls: dict[int, list[tuple[Placement, bool]]] = {}
    for p, dyn in zip(placements, is_dyn, strict=True):
        c = classify(p, name_posts)
        if c is not None:
            by_cls.setdefault(c, []).append((p, dyn))
    for pool in ("buildings", "dummies"):
        for c in (-1, 0, 1, 2, 3, 4):
            over = (b - building_budget) if pool == "buildings" else (d - dummy_budget)
            if over <= 0:
                break
            want_dyn = pool == "dummies"
            cands = [
                p
                for p, dyn in by_cls.get(c, [])
                if dyn == want_dyn and (p.file, p.line) not in drop
            ]
            for p in _order(cands, c, junction_names)[:over]:
                drop.add((p.file, p.line))
                report.removed[names[c]] = report.removed.get(names[c], 0) + 1
                if want_dyn:
                    d -= 1
                else:
                    b -= 1
    report.buildings, report.dummies = b, d
    if b > building_budget or d > dummy_budget:
        raise ValueError(
            f"This map places too much for the game: about {b} static objects (the game holds "
            f"{BUILDING_POOL}, the build keeps {building_budget}) and {d} movable ones (holds "
            f"{dummy_budget}), even with every optional object (gravestones, field fences, yard "
            "clutter, street props, field clutter, street-name posts) thinned. Make the map "
            "smaller or turn off parts of it in its build switches."
        )
    return drop, report


def apply_thinning(maps: Path, drop: Iterable[tuple[str, int]]) -> None:
    """Remove the given lines from the placement files (other lines untouched)."""
    by_file: dict[str, set[int]] = {}
    for f, k in drop:
        by_file.setdefault(f, set()).add(k)
    for name, lines in sorted(by_file.items()):
        path = Path(maps) / name
        raw = path.read_text(encoding="latin-1").splitlines()
        kept = [line for k, line in enumerate(raw) if k not in lines]
        path.write_bytes(("\n".join(kept) + "\n").encode("latin-1"))


def junction_counter(
    posts: Sequence[Mapping[str, object]], radius_m: float = 30.0
) -> Callable[[Placement], int]:
    """For street-name posts: how many distinct street names stand within ``radius_m``
    (a busy junction has many); a post at a junction with fewer names goes first."""
    pts: list[tuple[float, float, tuple[object, ...]]] = []
    for p in posts:
        if p.get("kind") != "name":
            continue
        names = p.get("names") or ()
        pts.append(
            (
                float(p["x"]),  # type: ignore[arg-type]
                float(p["y"]),  # type: ignore[arg-type]
                tuple(names) if isinstance(names, (list, tuple)) else (),
            )
        )

    def count(pl: Placement) -> int:
        seen: set[str] = set()
        for x, y, names in pts:
            if math.hypot(x - pl.x, y - pl.y) <= radius_m:
                seen.update(str(n) for n in names)
        return len(seen)

    return count


def guard(
    maps: Path, object_dat_text: str, posts: Sequence[Mapping[str, object]] = ()
) -> PoolReport:
    """Count, thin if needed and rewrite the placement files in ``maps`` (module notes).
    ``object_dat_text``: the object.dat the map runs with (the user's plus the map's own
    rows); ``posts``: the road-sign posts (``roadsigns.json``) to find street-name posts."""
    from saearth.writers.objectdat import row_names

    dynamic = frozenset(_low(n) for n in row_names(object_dat_text))
    placements = read_placements(maps)
    name_posts = frozenset(
        (round(float(p["x"]), 1), round(float(p["y"]), 1))  # type: ignore[arg-type]
        for p in posts
        if p.get("kind") == "name"
    )
    drop, report = plan_thinning(
        placements, dynamic, name_posts=name_posts, junction_names=junction_counter(posts)
    )
    if drop:
        apply_thinning(maps, drop)
    return report
