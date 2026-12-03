"""Rails, parapets and barriers standing in the carriageway, measured on a built map's
stored build state (PT-1, ``saearth.generate.railclear``).

    python tools/dev.py py tools/spikes/railaudit.py <library> <map id> [options]
    python tools/dev.py py tools/spikes/railaudit.py --state <state.pickle> [options]

Loads ``maps/<map id>/build/stages/world/state.pickle`` (the stored world a build keeps
for its quick stages) and tests every drawn and collision triangle of the bridge and
roadside structures (guardrails, parapets, their concrete ends and fascias) against the
drawn road surface (``railclear.audit``). Prints the pieces found, by kind and cause,
and the worst ones with their positions; ``--json`` writes them all.

``--replay`` builds the bridge and roadside structures again from the stored inputs
(road graph, ground, road surface, forecourts, railway) with the code in this checkout
and audits that instead: the before-and-after of a change to the rule without a full
build. ``--compare`` first checks that the replay with this checkout gives the stored
structures back (same triangles for the bridge looks), so a replay is trusted only when
the code it replays is the code that built the map.

An offline audit tool rather than a build check: it reads a whole map's meshes (on
Cork about a minute), and the build itself already keeps the rule
(``bridges.build_structures``); the audit is what proves it on a built map.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import pickle
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from saearth.generate import bridges as gbridges
from saearth.generate import railclear

BRIDGE_ROLES = gbridges.ROLES


def load_state(args: argparse.Namespace) -> dict[str, Any]:
    if args.state is not None:
        path = Path(args.state)
    else:
        path = (
            Path(args.library)
            / "maps"
            / args.map_id
            / "build"
            / "stages"
            / "world"
            / "state.pickle"
        )
    with path.open("rb") as handle:
        state: dict[str, Any] = pickle.load(handle)
    return state


def replay(
    state: dict[str, Any], *, right_hand: bool = True, rule: bool = True
) -> gbridges.Structures:
    """The bridge and roadside structures built again from the stored inputs, as the
    pipeline builds them (``build.pipeline``, road surface stage, with the forecourt
    openings of its second call). Without ``rule``, as before the PT-1 rule (the
    style's ``road_clear_m`` set to 0)."""
    rail_build = state.get("rail_build")
    beds = [] if rail_build is None else list(rail_build.beds or rail_build.plan.beds)
    forecourts = state.get("forecourts") or []
    style = gbridges.load_structure_style(state.get("preset_name") or "")
    if not rule:
        style = dataclasses.replace(style, road_clear_m=0.0)
    kwargs: dict[str, Any] = dict(
        style=style,
        rail_bridges=gbridges.rail_bridges_from_beds(
            [b for b in beds if rail_build is None or b.id not in rail_build.no_deck]
        ),
        rail_beds=[(b.id, b.points, b.width_m) for b in beds if not b.bridge],
        rail_portals=() if rail_build is None else rail_build.plan.portals,
        guardrails=True,
        right_hand=right_hand,
    )
    if forecourts:
        kwargs["openings"] = [r for f in forecourts for r in f.rings()]
    return gbridges.build_structures(
        state["road_graph"], state["graded"], state["road_meshes"], **kwargs
    )


def ground_of(state: dict[str, Any]) -> Any:
    """The ground the structures were built on (``graded``), as a function of x, y."""
    from saearth.generate._roadgrade import GridSpec

    g = state["graded"]
    h = np.asarray(g.heights, dtype=np.float64)
    spec = GridSpec(g.spacing, g.origin[0], g.origin[1], h.shape[0], h.shape[1])
    return gbridges._Ground(h, spec).at


def _bridge_part(s: Any, key: int) -> tuple[np.ndarray, np.ndarray]:
    """Triangles (as corner arrays) and looks of a tile's bridge-look faces."""
    t = s.tiles[key]
    names = s.look_names
    keep = np.array([names[int(k)] in BRIDGE_ROLES for k in t.face_looks], dtype=bool)
    looks = np.array([BRIDGE_ROLES.index(names[int(k)]) for k in t.face_looks[keep]])
    return t.positions[t.triangles[keep]], looks


def compare(stored: Any, again: Any) -> list[str]:
    """Differences between the bridge-look faces of two structure sets."""
    problems: list[str] = []
    keys = sorted(set(stored.tiles) | set(again.tiles))
    for key in keys:
        if key not in stored.tiles or key not in again.tiles:
            a = _bridge_part(stored, key)[0].shape[0] if key in stored.tiles else 0
            b = _bridge_part(again, key)[0].shape[0] if key in again.tiles else 0
            if a or b:
                problems.append(f"tile {key}: {a} stored, {b} replayed faces")
            continue
        ta, la = _bridge_part(stored, key)
        tb, lb = _bridge_part(again, key)
        if ta.shape != tb.shape or not np.array_equal(la, lb) or not np.allclose(ta, tb, atol=1e-6):
            problems.append(
                f"tile {key}: {ta.shape[0]} stored, {tb.shape[0]} replayed faces differ"
            )
    return problems


def summary(hits: list[railclear.RailHit], pieces: list[railclear.RailPiece]) -> dict[str, Any]:
    """Counts of pieces: the rule's own (rails, parapets and railings standing in or
    too near a carriageway at their level), the ones over a lower carriageway, and
    other structure faces (abutments, piers, walkway slabs) met on the way."""
    rails = [p for p in pieces if p.kind in railclear.RAIL_KINDS and p.cause != "over"]
    over = [p for p in pieces if p.kind in railclear.RAIL_KINDS and p.cause == "over"]
    other = [p for p in pieces if p.kind not in railclear.RAIL_KINDS]

    def count(sel: list[railclear.RailPiece]) -> dict[str, Any]:
        return {
            "pieces": len(sel),
            "by_kind": dict(sorted(Counter(p.kind for p in sel).items())),
            "by_cause": dict(sorted(Counter(p.cause for p in sel).items())),
            "by_kind_cause": dict(sorted(Counter(f"{p.kind}/{p.cause}" for p in sel).items())),
            "by_surface": dict(sorted(Counter(p.surface for p in sel).items())),
            "metres": round(sum(p.length_m for p in sel), 1),
        }

    return {
        "rule": count(rails),
        "over_lower_road": count(over),
        "other_structures": count(other),
        "triangles": len(hits),
        "triangles_by_mesh": dict(sorted(Counter(h.mesh for h in hits).items())),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("library", nargs="?")
    ap.add_argument("map_id", nargs="?")
    ap.add_argument("--state", help="a stored world state.pickle instead of library and map")
    ap.add_argument("--replay", action="store_true", help="audit structures built again")
    ap.add_argument(
        "--no-rule", action="store_true", help="replay as before the rule (road_clear 0)"
    )
    ap.add_argument("--compare", action="store_true", help="check the replay first")
    ap.add_argument("--left-hand", action="store_true", help="the map drives on the left")
    ap.add_argument("--clear", type=float, default=railclear.CLEAR_M)
    ap.add_argument("--no-collision", action="store_true")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument(
        "--near",
        type=float,
        nargs=3,
        metavar=("X", "Y", "R"),
        action="append",
        default=[],
        help="also list the pieces within R metres of X, Y",
    )
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    if args.state is None and (args.library is None or args.map_id is None):
        ap.error("give a library and a map id, or --state")
    t0 = time.time()
    state = load_state(args)
    out: dict[str, Any] = {}
    structures = state["structures"]
    if args.replay or args.compare:
        again = replay(state, right_hand=not args.left_hand, rule=not args.no_rule)
        out["replay"] = {
            "parapet_m": again.parapet_m,
            "guardrail_m": again.guardrail_m,
            "guardrail_by_rule": dict(again.guardrail_by_rule),
        }
        if args.compare:
            problems = compare(structures, again)
            out["replay"]["matches_stored"] = not problems
            out["replay"]["differences"] = problems[:20]
        if args.replay:
            structures = again
    extent = state.get("extent") or (-3000.0, 3000.0)
    half = min(abs(extent[0]), abs(extent[1]))
    hits = railclear.audit(
        structures,
        state["road_meshes"],
        clear_m=args.clear,
        half_map=half,
        collision=not args.no_collision,
        ground=ground_of(state),
    )
    found = railclear.pieces(hits)
    out["structures"] = {
        "parapet_m": getattr(structures, "parapet_m", None),
        "guardrail_m": getattr(structures, "guardrail_m", None),
        "guardrail_by_rule": dict(getattr(structures, "guardrail_by_rule", {})),
    }
    out["clear_m"] = args.clear
    out["summary"] = summary(hits, found)
    out["worst"] = [p.__dict__ for p in found[: args.top]]
    for x, y, r in args.near:
        out[f"near {x:g} {y:g} {r:g}"] = [
            p.__dict__ for p in found if (p.x - x) ** 2 + (p.y - y) ** 2 <= r * r
        ]
    out["seconds"] = round(time.time() - t0, 1)
    print(json.dumps(out, indent=1))
    if args.json is not None:
        args.json.write_text(
            json.dumps({**out, "all": [p.__dict__ for p in found]}, indent=1), encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
