"""Model ids for the map's own models, checked free in the user's install at build time
(docs/spikes/27-performance-and-distance.md; docs/research/stock-streaming-and-standins.md,
R4).

The game has 20,000 model ids. A map built on the slim base drops the stock exterior
IDE files, which frees the ids they define (about 11,000 in the 1.0 US files). An id is
free for the map when:

- a dropped stock IDE file defines it (so no kept placement file can use it), and
- no IDE file the map's ``gta.dat`` (and the game's ``default.dat``) loads defines it,
  stock or the map's own (``sae_vegepart.ide`` redefines stock trees at their stock
  ids, for example), and
- it is not in 0 .. 614 (peds, vehicles, weapons and other ids the executable names).

Above the highest stock id the map's own block starts at ``terrain.FIRST_ID``; ids
there not taken by the map are free as well. ``IdPool`` hands ids out in ascending
order, so the same build allocates the same ids.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAX_ID = 19999
RESERVED_BELOW = 615


def ide_ids(text: str) -> set[int]:
    """Ids defined in an IDE file's ``objs``, ``tobj``, ``anim``, ``weap``, ``cars``,
    ``peds`` and ``hier`` sections."""
    out: set[int] = set()
    section = ""
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        low = line.lower()
        if low in ("objs", "tobj", "anim", "weap", "cars", "peds", "hier", "txdp", "2dfx", "path"):
            section = low
            continue
        if low == "end":
            section = ""
            continue
        if section in ("", "txdp", "2dfx", "path"):
            continue
        first = line.split(",", 1)[0].strip()
        if first.isdigit():
            out.add(int(first))
    return out


def ide_definitions(text: str) -> list[tuple[int, str]]:
    """(id, model name in lower case) of every definition in the same sections as
    ``ide_ids``, in file order."""
    out: list[tuple[int, str]] = []
    section = ""
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        low = line.lower()
        if low in ("objs", "tobj", "anim", "weap", "cars", "peds", "hier", "txdp", "2dfx", "path"):
            section = low
            continue
        if low == "end":
            section = ""
            continue
        if section in ("", "txdp", "2dfx", "path"):
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0].isdigit():
            out.append((int(parts[0]), parts[1].lower()))
    return out


class DefinedTwice(ValueError):
    """Two stages copied the same stock model with different definitions."""


def merge_definitions(
    lines: Sequence[str], groups: Sequence[Sequence[Any]]
) -> tuple[list[str], list[list[Any]], list[str]]:
    """One definition per model name among the ``objs`` lines the build's stages add for
    the stock models they copy (stand-ins, fuel canopies, spray sets): a later line for
    a name already defined is dropped, and the placements in ``groups`` (objects with
    ``id`` and ``model``) take the first line's id. The game binds a model's file to one
    id per name, so a second id for the same name has no file, and streaming it retries
    the read forever: the game freezes (docs/spikes/80). Raises ``DefinedTwice`` when
    the two lines differ in more than the id. Returns (lines, groups, merged names)."""
    first: dict[str, tuple[int, str]] = {}
    remap: dict[str, int] = {}
    kept: list[str] = []
    for line in lines:
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2 or not parts[0].isdigit():
            kept.append(line)
            continue
        name, rest = parts[1].lower(), ", ".join(parts[2:]).lower()
        if name not in first:
            first[name] = (int(parts[0]), rest)
            kept.append(line)
            continue
        first_id, first_rest = first[name]
        if rest != first_rest:
            raise DefinedTwice(
                f"the model {parts[1]} is copied twice with different definitions: "
                f"id {first_id} ({first_rest}) and id {parts[0]} ({rest})"
            )
        if int(parts[0]) != first_id:
            remap[name] = first_id
    if not remap:
        return kept, [list(g) for g in groups], []
    out_groups = [
        [
            dataclasses.replace(p, id=remap[p.model.lower()]) if p.model.lower() in remap else p
            for p in g
        ]
        for g in groups
    ]
    return kept, out_groups, sorted(remap)


def defined_twice(texts: Sequence[tuple[str, str, bool]]) -> list[str]:
    """What the game would get wrong in the IDE files a map loads, as plain lines:
    ``texts`` is (file name, file text, the map's own) for every IDE file of
    ``default.dat`` and the map's ``gta.dat``. A model name with more than one id, or an
    id with more than one name, is reported when one of the definitions is the map's
    own; repeats inside the stock files alone (the clothing slots of ``default.ide``)
    are the game's and are left alone. The game binds a model file to one id per name:
    a name with two ids freezes it when the other id streams (docs/spikes/80)."""
    names: dict[str, list[tuple[int, str, bool]]] = {}
    by_id: dict[int, list[tuple[str, str, bool]]] = {}
    for fname, text, own in texts:
        for mid, name in ide_definitions(text):
            names.setdefault(name, []).append((mid, fname, own))
            by_id.setdefault(mid, []).append((name, fname, own))
    out = []
    for name, defs in sorted(names.items()):
        if len({d[0] for d in defs}) > 1 and any(d[2] for d in defs):
            out.append(f"{name}: " + ", ".join(f"id {d[0]} in {d[1]}" for d in defs))
    for mid, uses in sorted(by_id.items()):
        if len({u[0] for u in uses}) > 1 and any(u[2] for u in uses):
            out.append(f"id {mid}: " + ", ".join(f"{u[0]} in {u[1]}" for u in uses))
    return out


def find_file(root: Path, rel: str) -> Path | None:
    """The file ``rel`` under ``root``, whatever the case of its folders and name: the
    game's own lists (gta.dat) name files in another case than they have on disk,
    which only a case-sensitive file system notices. None when there is none."""
    return _find(root, rel)


def _find(root: Path, rel: str) -> Path | None:
    """Case-insensitive path under ``root`` (the game's paths are not case-exact)."""
    current = root
    for part in rel.replace("\\", "/").split("/"):
        if not part:
            continue
        if not current.is_dir():
            return None
        nxt = current / part
        if not nxt.exists():
            match = [p for p in current.iterdir() if p.name.lower() == part.lower()]
            if not match:
                return None
            nxt = match[0]
        current = nxt
    return current if current.is_file() else None


def ide_paths(dat_text: str) -> list[str]:
    """The IDE file paths a ``gta.dat`` or ``default.dat`` lists, in order."""
    out = []
    for raw in dat_text.splitlines():
        line = raw.strip()
        if line.lower().startswith("ide "):
            out.append(line.split(None, 1)[1].strip())
    return out


def defined_ids(paths: Iterable[str], roots: Sequence[Path]) -> set[int]:
    """Ids defined by the IDE files ``paths`` (each looked up under the roots in order:
    the map folder first, then the game folder)."""
    out: set[int] = set()
    for rel in paths:
        for root in roots:
            found = _find(root, rel)
            if found is not None:
                out |= ide_ids(found.read_text(encoding="latin-1"))
                break
    return out


@dataclass
class IdPool:
    """Free ids, handed out in ascending order."""

    free: list[int]
    taken: set[int] = field(default_factory=set)
    used: list[int] = field(default_factory=list)

    def take(self, n: int = 1) -> list[int]:
        """``n`` free ids. Raises ``IdsShort`` when the pool runs out (the build turns
        that into a finding with the counts)."""
        out: list[int] = []
        while len(out) < n:
            if not self.free:
                raise IdsShort(len(self.used) + len(out), n - len(out))
            i = self.free.pop(0)
            if i in self.taken:
                continue
            out.append(i)
        self.used += out
        self.taken |= set(out)
        return out

    @property
    def left(self) -> int:
        return len([i for i in self.free if i not in self.taken])


class IdsShort(ValueError):
    def __init__(self, used: int, missing: int) -> None:
        super().__init__(
            f"model ids ran out: {used} handed out, {missing} more needed; the map has more "
            "models than the free ids of this install allow"
        )
        self.used = used
        self.missing = missing


def free_pool(
    dropped_ids: set[int],
    loaded_ids: set[int],
    own_block: range,
    own_taken: set[int],
) -> IdPool:
    """The pool: ids the dropped stock IDE files define that nothing loaded defines and
    that are not reserved, then the map's own block above the stock ids, minus what the
    map takes there."""
    stock = sorted(i for i in dropped_ids - loaded_ids - own_taken if RESERVED_BELOW <= i <= MAX_ID)
    top = [i for i in own_block if i not in own_taken and i not in loaded_ids and i <= MAX_ID]
    return IdPool(free=stock + [i for i in top if i not in set(stock)], taken=set(own_taken))
