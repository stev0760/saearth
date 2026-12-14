#!/usr/bin/env python3
"""The incremental-build gate: does a plain rebuild after an edit give the same files
as a full build of the same inputs? (Decision 0018; the plan's "rebuilding only what an
edit touches".)

    SAEARTH_LIBRARY=<a private library> python tools/dev.py py \\
        tools/spikes/incremental_gate.py <map id> "<edit command>" [--skip-a] [--report F]

For the map in the library named by ``SAEARTH_LIBRARY``:

1. A: a full build (``--full``), so the stored work is this library's own;
2. the edit command is run (a shell command, for example
   ``python tools/dev.py engine story edit <map> <mission> fields.json``; "" for none;
   on Windows the shell is cmd.exe, so give programs with backslashes or on the PATH);
3. B: a plain build, which reuses what it may; its output is then hashed again and
   checked against its own manifest;
4. C: a full build of the same inputs;
5. B and C are compared file by file (``compare_builds``), with the time of each build.

Builds only into ``SAEARTH_LIBRARY`` and refuses the development library
``local/library`` (or no library set: dev tasks default to it), since the builds replace
the map's build and stored work. Never starts the game. Exit code 0 when B equals C.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from saearth.api import REGISTRY, EngineContext
from saearth.build import compare, runner
from saearth.build.manifest import MANIFEST_FILE, read_manifest
from saearth.config import Config

ROOT = Path(__file__).resolve().parents[2]


def refuse_dev_library(value: str | None) -> Path:
    """The library to build in; exits when it is unset or a development library."""
    if not value:
        sys.exit("incremental_gate: set SAEARTH_LIBRARY to a private copy of a library")
    library = Path(value).resolve()
    dev_libraries = {(ROOT / "local" / "library").resolve()}
    # A worktree's main checkout keeps the owner's development library too.
    common = ROOT.parent.parent.parent / "local" / "library"
    if ROOT.parent.name == "worktrees":
        dev_libraries.add(common.resolve())
    key = os.path.normcase(str(library))
    if any(key == os.path.normcase(str(d)) for d in dev_libraries):
        sys.exit(f"incremental_gate: refusing to build in the development library {library}")
    return library


def build(ctx: EngineContext, map_id: str, full: bool) -> tuple[dict[str, object], float]:
    start = time.perf_counter()
    done = REGISTRY.call(ctx, "build_map", {"map_id": map_id, "full": full})
    return done, round(time.perf_counter() - start, 1)


def tile_note(build_dir: Path) -> str:
    """The last build's tile store line from its log ("" when it made no tiles)."""
    try:
        lines = (build_dir / "build-log.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in lines:
        try:
            message = str(json.loads(line).get("message", ""))
        except ValueError:
            continue
        if message.startswith("tile store:"):
            return message
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("map_id")
    parser.add_argument("edit", help='shell command that makes the edit ("" for none)')
    parser.add_argument("--skip-a", action="store_true", help="the full build A is done")
    parser.add_argument("--report", type=Path, help="write the result here as JSON")
    args = parser.parse_args()
    library = refuse_dev_library(os.environ.get("SAEARTH_LIBRARY"))
    ctx = EngineContext(Config.from_env(), "incremental-gate")
    entry = ctx.library.open_map(args.map_id)
    if entry.path.resolve().parents[1] != library:
        sys.exit(f"incremental_gate: {args.map_id} is not in {library}")
    out_dir = runner.out_dir(entry)
    report: dict[str, object] = {"map_id": args.map_id, "library": str(library)}
    if not args.skip_a:
        done, seconds = build(ctx, args.map_id, True)
        report["a"] = {"seconds": seconds, "output_sha256": done["output_sha256"]}
        print(f"A (full): {seconds} s, {done['output_sha256']}", flush=True)
    if args.edit:
        start = time.perf_counter()
        subprocess.run(args.edit, shell=True, check=True, cwd=ROOT)
        report["edit"] = {
            "command": args.edit,
            "seconds": round(time.perf_counter() - start, 1),
        }
    plan = REGISTRY.call(ctx, "check_build", {"map_id": args.map_id})["rebuild"]
    report["plan"] = plan
    done, seconds = build(ctx, args.map_id, False)
    files_b, _ = compare.side_files(out_dir)
    listed = (read_manifest(entry.build_dir / MANIFEST_FILE) or {}).get("files") or {}
    own = compare.compare_files(listed, files_b)
    report["b"] = {
        "seconds": seconds,
        "timings": done.get("timings"),
        "tile_store": tile_note(entry.build_dir),
        "rebuilt": done.get("rebuilt"),
        "saves_carry_over": done.get("saves_carry_over"),
        "output_sha256": done["output_sha256"],
        "manifest_matches_files": own["equal"],
    }
    print(
        f"B (plain, {done.get('rebuilt')}): {seconds} s, "
        f"manifest matches the files: {own['equal']}; {report['b']['tile_store']}",
        flush=True,
    )
    done, seconds = build(ctx, args.map_id, True)
    files_c, _ = compare.side_files(out_dir)
    result = compare.compare_files(files_b, files_c)
    report["c"] = {
        "seconds": seconds,
        "timings": done.get("timings"),
        "output_sha256": done["output_sha256"],
    }
    report["b_equals_c"] = result
    print(f"C (full): {seconds} s, {done['output_sha256']}", flush=True)
    equal = bool(result["equal"]) and bool(own["equal"])
    print(
        "B equals C file by file"
        if result["equal"]
        else f"B differs from C: {result['only_in_a_count']} only in B, "
        f"{result['only_in_b_count']} only in C, {result['differ_count']} differ",
        flush=True,
    )
    if args.report:
        args.report.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0 if equal else 1


if __name__ == "__main__":
    sys.exit(main())
