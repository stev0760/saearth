"""Stock shops behind generated doors: what our own main.scm adds so the user's stock
streamed scripts (script.img) run the shops.

When the player walks through a door marker (IPL ``enex``) into a stock interior, the
game loads the matching section of shopping.dat; the shop itself (shopkeeper, menu,
prices taken, item given) is a stock streamed script that the story script starts. Our
script does the starting with its own interior watcher thread, written here from the
documented opcodes (docs/spikes/20-shop-doors.md):

- every frame it reads the player's area (interior) and, on arrival in an interior,
  the name of the door marker used (``GET_NAME_OF_ENTRY_EXIT_CHAR_USED``);
- for a marker name in its table it streams the listed scripts, requests the
  animation blocks and models, and once everything is loaded starts the listed
  scripts (with their start arguments);
- on leaving the interior it releases them again;
- every frame, as the stock main loop does, it clears the fast-food meal count three
  minutes of game time after the first meal of a run. The stock food script (JUNKFUD)
  counts meals and refuses to sell more after 11 (the player throws up); only the stock
  main part ever sets the count back (read from the user's main.scm: main@60102..60183,
  ``G_MEAL_WINDOW`` and the names after it). Without this a player who overate could
  never eat in a food shop again.

Our main thread also keeps the game's current language in its stock global
(``G_LANGUAGE``), as the stock main loop does, for the menus of the shop, mod-shop and
gym machine scripts.

The stock streamed scripts share the main script's global variables. The ones they
read that the starting script is expected to keep (the player, the shop loaded by the
game, the area, two decision makers, two state flags) are named below; the offsets are
the stock script's (an interop fact read from the user's own files, like an opcode
number). Script numbers are positions in the streamed script table, which must be the
user's own table (``saearth.scm.stock``) because stock scripts start each other by
those numbers.

Nothing here contains game data: the table that drives the watcher (marker names,
script numbers, model numbers) is resolved at build time from names in
``data/services/stock-doors.txt`` and the user's install.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

__all__ = [
    "DECISION_MAKER_TEMPLATE",
    "FOOD_RESET_GLOBALS",
    "G_AREA",
    "G_AREA_ENTERED",
    "G_DECISION_CUSTOMERS",
    "G_DECISION_STAFF",
    "G_DOOR_NAME",
    "G_FOOD_REFUSED",
    "G_LANGUAGE",
    "G_LOADED_SHOP",
    "G_MEALS",
    "G_MEAL_WINDOW",
    "G_MEAL_WINDOW_START",
    "G_SHOP_CLOSED",
    "G_SHOP_RUNNING",
    "G_WANTED_AT_ENTRY",
    "MEAL_WINDOW_MS",
    "Blip",
    "ShopEntry",
    "ShopTable",
]

# Global variables (byte offsets) shared with the stock shop scripts.
G_LOADED_SHOP = 2824
"""8-byte text: the shop section the game has loaded (GET_LOADED_SHOP); the shop
scripts end when it no longer names their shop."""
G_SHOP_CLOSED = 4996
"""Read by the shopkeeper and customer scripts; cleared on every arrival and leave."""
G_AREA = 5000
"""The player's area (interior) as last read; shopkeeper scripts read it too."""
G_AREA_ENTERED = 5004
"""The area the watcher started scripts for (own use, at the stock place)."""
G_DOOR_NAME = 5008
"""16-byte text: the name of the door marker used (own use, at the stock place)."""
G_DECISION_CUSTOMERS = 5024
G_DECISION_STAFF = 5028
"""Decision makers the customer and staff scripts give their peds."""
G_WANTED_AT_ENTRY = 5036
"""The wanted level the player came in with (stock: the interior manager stores it on
arrival); the betting shop's staff panic when it rises (docs/spikes/72)."""
G_SHOP_RUNNING = 5044
"""1 while the watcher has scripts running for the current interior."""
G_MEAL_WINDOW = 2688
"""1 while a run of meals is being counted. The stock fast-food script (JUNKFUD) sets it
on the first meal of a run and takes the game timer into ``G_MEAL_WINDOW_START``."""
G_MEALS = 2696
"""Meals eaten in the current run. JUNKFUD adds one per meal; at 11 the player throws
up, and from then on the shop refuses to sell food while it stays at 11 or more."""
G_MEAL_WINDOW_START = 21140
"""Game timer (ms) at the first meal of the run (written by JUNKFUD)."""
G_FOOD_REFUSED = 40180
"""JUNKFUD's own flag: it has shown the "too full" message this visit."""
MEAL_WINDOW_MS = 180_000
"""How long after the first meal of a run the stock main loop clears the count."""
FOOD_RESET_GLOBALS = (G_MEAL_WINDOW, G_MEALS, G_MEAL_WINDOW_START, G_FOOD_REFUSED)
"""The stock offsets the meal reset reads or writes (shared with JUNKFUD)."""
G_LANGUAGE = 616
"""The game's current language (0 English, 1 French, 2 German, 3 Italian, 4 Spanish).
The stock main loop writes it every frame (``GET_CURRENT_LANGUAGE``, main@60089, read
from the user's main.scm); the shop scripts (AMMU, TATTOO, BARBER, WARDROBE, CLOTHES,
JUNKFUD), the mod-shop script (CARMOD1) and the gym machines (GYMBIKE, GYMBENCH,
GYMTREAD, GYMDUMB) read it to lay out their menus for the language. The shop and
mod-shop scripts write it themselves only after ``HAS_LANGUAGE_CHANGED`` (a change while
they run); the gym machines never do. Our main thread writes it as stock main does
(``saearth.scm.minimal``)."""
DECISION_MAKER_TEMPLATE = 65543
"""The decision-maker template the stock script copies for both (a game constant)."""
CUSTOMER_EVENTS_CLEARED = (27, 48)
STAFF_EVENTS_CLEARED = (27, 48, 9)
"""Event responses removed from the two decision makers (game event numbers)."""


@dataclass(frozen=True)
class ShopEntry:
    """What to run behind the door markers named ``names``."""

    names: tuple[str, ...]
    """Stock door marker names (up to 15 characters, as the game compares them)."""
    stream: tuple[int, ...]
    """Script numbers to load (positions in the streamed script table)."""
    start: tuple[tuple[int, tuple[int, ...]], ...]
    """(script number, start arguments) in start order; each must also be streamed."""
    anims: tuple[str, ...] = ()
    """Animation blocks to load first."""
    models: tuple[int, ...] = ()
    """Models to load first: ids, or -n for entry n of the main script's model table."""
    sets: tuple[tuple[int, int], ...] = ()
    """(global offset, value) set just before the scripts start."""
    area: int | None = None
    """Only on arrival in this area (interior number): the wardrobe's closet marker
    has the same name on both sides, so the way back into the house must not match."""
    load_shop: bool = True
    """Load the shop section named by the door when the game did not."""

    def validate(self) -> None:
        if not self.names:
            raise ValueError("a shop entry needs at least one marker name")
        for n in self.names:
            if not 1 <= len(n) <= 15 or not n.isascii():
                raise ValueError(f"marker name {n!r} must be 1..15 ASCII characters")
        for s, args in self.start:
            if s not in self.stream:
                raise ValueError(f"script {s} is started but not streamed")
            if len(args) > 8:
                raise ValueError("at most 8 start arguments")
        for s in self.stream:
            if not 0 <= s < 82:
                raise ValueError(f"script number {s} is not 0..81")
        for a in self.anims:
            if not 1 <= len(a) <= 15:
                raise ValueError(f"animation block {a!r} must be 1..15 characters")


@dataclass(frozen=True)
class Blip:
    """A short-range radar icon (shown near the player and on the pause map)."""

    x: float
    y: float
    z: float
    sprite: int
    """The game's radar sprite number (for example 6 a gun, 10 a burger)."""


@dataclass(frozen=True)
class ShopTable:
    entries: tuple[ShopEntry, ...] = ()
    global_ints: tuple[tuple[int, int], ...] = ()
    """(offset, value) set once at start-up (for example the stock weapon tiers)."""
    blips: tuple[Blip, ...] = field(default_factory=tuple)

    def validate(self, global_space: int, streamed_count: int) -> None:
        names: set[str] = set()
        for e in self.entries:
            e.validate()
            for n in e.names:
                if n.upper() in names:
                    raise ValueError(f"marker name {n} is in two shop entries")
                names.add(n.upper())
            for s in e.stream:
                if s >= streamed_count:
                    raise ValueError(
                        f"script {s} is not in the streamed script table ({streamed_count})"
                    )
            for off, _ in e.sets:
                _check_global(off, global_space)
        for off, _ in self.global_ints:
            _check_global(off, global_space)


def _check_global(offset: int, space: int) -> None:
    if offset % 4 or not 8 <= offset < space or offset > 0xFFFF:
        raise ValueError(f"global offset {offset} is not a 4-byte slot in the global space")


def chunks(items: Sequence[object], size: int = 8) -> list[Sequence[object]]:
    """Condition lists of at most 8, the most one IF takes."""
    return [items[k : k + size] for k in range(0, len(items), size)]
