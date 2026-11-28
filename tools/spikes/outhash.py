"""Hash every file of a built map folder, or compare a folder with a saved manifest.

    python tools/dev.py py tools/spikes/outhash.py save <folder> <manifest.json>
    python tools/dev.py py tools/spikes/outhash.py compare <folder> <manifest.json>

The golden check for moving map assembly into the engine: a refactoring step must
reproduce the saved bytes exactly (docs/research/app-first-run.md, "build in the app").
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def digest(folder: Path) -> dict[str, list[object]]:
    out: dict[str, list[object]] = {}
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        h = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(8 << 20):
                h.update(chunk)
        out[path.relative_to(folder).as_posix()] = [path.stat().st_size, h.hexdigest()]
    return out


def compare(now: dict[str, list[object]], saved: dict[str, list[object]]) -> list[str]:
    problems = [f"missing {k}" for k in sorted(set(saved) - set(now))]
    problems += [f"extra {k}" for k in sorted(set(now) - set(saved))]
    problems += [
        f"differs {k} ({saved[k][0]} -> {now[k][0]} bytes)"
        for k in sorted(set(now) & set(saved))
        if now[k] != saved[k]
    ]
    return problems


def main() -> int:
    if len(sys.argv) != 4 or sys.argv[1] not in ("save", "compare"):
        print(__doc__)
        return 2
    mode, folder, manifest = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    now = digest(folder)
    if mode == "save":
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        total = sum(int(v[0]) for v in now.values())  # type: ignore[call-overload]
        print(f"{len(now)} files, {total / 1e6:.1f} MB -> {manifest}")
        return 0
    problems = compare(now, json.loads(manifest.read_text(encoding="utf-8")))
    for line in problems:
        print(line)
    print("SAME" if not problems else f"DIFFERENT: {len(problems)} files")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
