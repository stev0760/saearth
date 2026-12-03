"""List function and global addresses named in a gta-reversed checkout, for labeling a
copy of the 1.0 US exe in Ghidra (docs/research/left-hand-traffic.md).

gta-reversed is used as documentation only. This reads its hook registrations
(``RH_ScopedInstall(Name, 0x...)`` and friends under ``RH_ScopedClass(Cls)``) and its
``StaticRef`` globals, and writes ``address,kind,name`` lines: kind ``func`` or ``data``,
name ``Class::Member`` where a class is known. Nothing from the game is read or written.

    python tools/re/gta_reversed_names.py <gta-reversed checkout> <out.csv>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

CLASS = re.compile(
    r"RH_Scoped(?:Virtual)?Class\(\s*([A-Za-z_][A-Za-z0-9_:<>]*)"
    r"|RH_ScopedNamespaceName\(\s*\"([^\"]+)\"\s*\)"
    r"|RH_ScopedNamespace\(\s*([A-Za-z_][A-Za-z0-9_:]*)"
)
INSTALL = re.compile(
    r"RH_Scoped(Global)?(?:Overloaded)?Install\(\s*([A-Za-z_][A-Za-z0-9_:<>, *]*?)\s*,"
    r"\s*(?:\"([^\"]*)\"\s*,\s*)?(0x[0-9A-Fa-f]{5,8})"
)
CTOR = re.compile(r"RH_Scoped(Constructor|Destructor)Install\(([^;]*?)(0x[0-9A-Fa-f]{5,8})")
STATICREF = re.compile(
    r"(?:auto|[A-Za-z_][\w:<>\*\s,]*?)\s*&?\s*([A-Za-z_]\w*)\s*=\s*"
    r"StaticRef<[^;]*?(0x[0-9A-Fa-f]{5,8})"
)
TYPE_SCOPE = re.compile(r"^\s*(?:class|struct)\s+(?:alignas\(\d+\)\s+)?([A-Za-z_]\w*)\b[^;]*$")


def _clean(name: str) -> str:
    name = re.sub(r"<.*>", "", name)  # template arguments
    return re.sub(r"[^A-Za-z0-9_:]", "", name)


def scan(root: Path) -> dict[int, tuple[str, str]]:
    found: dict[int, tuple[str, str]] = {}
    for path in sorted(root.rglob("*")):
        if path.suffix not in {".cpp", ".h", ".hpp"} or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        cls = ""
        for line in text.splitlines():
            m = CLASS.search(line)
            if m:
                cls = _clean(next(g for g in m.groups() if g))
            for m in INSTALL.finditer(line):
                is_global, name, suffix, addr = m.groups()
                name = _clean(name.split(",")[0])
                if suffix:
                    name = f"{name}_{_clean(suffix)}"
                full = name if (is_global or not cls or "::" in name) else f"{cls}::{name}"
                found.setdefault(int(addr, 16), ("func", full))
            for m in CTOR.finditer(line):
                kind, _, addr = m.groups()
                if cls:
                    name = cls.split("::")[-1]
                    member = name if kind == "Constructor" else f"~{name}"
                    found.setdefault(
                        int(addr, 16), ("func", f"{cls}::{member}".replace("~", "dtor_"))
                    )
        scope = ""
        for line in text.splitlines():
            t = TYPE_SCOPE.match(line)
            if t:
                scope = t.group(1)
            for m in STATICREF.finditer(line):
                name, addr = m.groups()
                full = f"{scope}::{name}" if scope and "static" in line else name
                found.setdefault(int(addr, 16), ("data", full))
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    found = scan(Path(argv[1]) / "source")
    lines = [
        f"0x{a:08X},{k},{n}" for a, (k, n) in sorted(found.items()) if 0x400000 <= a < 0x1000000
    ]
    Path(argv[2]).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    funcs = sum(1 for line in lines if ",func," in line)
    print(f"{len(lines)} names ({funcs} functions, {len(lines) - funcs} globals) -> {argv[2]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
