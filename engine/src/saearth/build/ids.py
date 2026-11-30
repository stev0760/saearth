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

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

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
