"""Who owns which global variables of our main.scm.

The game gives a main.scm one block of global variable space (43,800 bytes on our maps,
as stock). Our own threads, the stock streamed scripts we start (shops, wardrobes and
the like), the runtime plugin and the lifted stock side jobs all share it. This table is
the one place that says who owns what; ``check`` refuses overlaps, so a new block of
state cannot land on an old one by accident.

Stock offsets kept on purpose (interop facts, read from the user's own files):

- 8, 12: the player and the player's ped, as every stock script expects them. 16 is
  kept for the player's group, but stock keeps its player group at 44 (read from the
  game's scripts, ``main@56333``, in
  ``docs/research/gap-audits-2026-12-15/stock-features-verification.md`` section 2; not
  tested in game), so 16 is our own choice and not a stock offset;
- 1636: the mission flag. The user's stock streamed scripts (gyms, barber, shops and
  others) read it at that offset to stay out of the way during a mission, and our
  script declares it there (``DECLARE_MISSION_FLAG``) so the game's own "on a mission"
  checks use it too.

Everything else a lifted job used at a stock offset is moved into our mission block
(``saearth.scm.missions``), so its state sits in documented places the plugin can read.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from dataclasses import dataclass

from saearth.scm import houses as _houses
from saearth.scm import shops as _shops

__all__ = ["BASE_RESERVATIONS", "GLOBAL_SPACE", "Reservation", "check", "owner_of"]

GLOBAL_SPACE = 43800


@dataclass(frozen=True)
class Reservation:
    start: int
    end: int
    """Exclusive."""
    owner: str

    def overlaps(self, other: Reservation) -> bool:
        return self.start < other.end and other.start < self.end


BASE_RESERVATIONS: tuple[Reservation, ...] = (
    Reservation(8, 20, "player, player ped, player group (stock offsets)"),
    Reservation(20, 32, "handles: car generator, blip, pickup (minimal, pickups)"),
    Reservation(1636, 1640, "mission flag (stock offset, declared by our script)"),
    Reservation(2824, 2832, "shops: loaded shop text (stock offset)"),
    Reservation(_shops.G_SHOP_CLOSED, _shops.G_SHOP_RUNNING + 4, "shops: watcher state"),
    Reservation(_houses.G_BLOCK, _houses.G_BLOCK_END, "safe houses and save points"),
)


def check(reservations: Iterable[Reservation], space: int = GLOBAL_SPACE) -> None:
    """Raise ValueError when two reservations overlap or one leaves the space."""
    found = sorted(reservations, key=lambda r: (r.start, r.end))
    for r in found:
        if not 0 <= r.start < r.end <= space:
            raise ValueError(
                f"global reservation {r.owner} {r.start}..{r.end} is outside 0..{space}"
            )
        if r.start % 4:
            raise ValueError(
                f"global reservation {r.owner} starts at {r.start}, not a multiple of 4"
            )
    for a, b in itertools.pairwise(found):
        if a.overlaps(b):
            raise ValueError(
                f"globals {a.start}..{a.end} ({a.owner}) overlap {b.start}..{b.end} ({b.owner})"
            )


def owner_of(offset: int, reservations: Iterable[Reservation]) -> str | None:
    for r in reservations:
        if r.start <= offset < r.end:
            return r.owner
    return None
