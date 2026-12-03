"""Real-name shop boards whose name no bundled font draws (spike 40, task 6).
Invented names only."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace


@dataclass(frozen=True)
class Site:
    look: str | None
    rule: object


def test_name_textures_romanize_or_fall_back_to_the_service_board() -> None:
    from saearth.build.glue import shopnames
    from saearth.text import load_font_set

    rule = SimpleNamespace(awning=(40, 40, 44))
    names = ["Quill Barbers", "한빛", "提灯"]
    plan = SimpleNamespace(sites=[Site(f"name:{n}", rule) for n in names])
    textures: list[object] = []
    looks: dict[str, object] = {}
    drawn = shopnames.name_textures(plan, load_font_set(), textures, looks)
    assert drawn == 2
    assert plan.name_stand_ins == {"no font for the script": 1, "romanized": 1}
    # The Han name falls back to the service's own board (no look).
    assert [s.look for s in plan.sites] == ["name:Quill Barbers", "name:한빛", None]


@dataclass(frozen=True)
class PickSite:
    pick_id: str
    look: str | None
    rule: object


def test_an_undrawable_name_without_an_entrance_never_brings_back_the_game_sign() -> None:
    """The fallback to the service's own board is a game sign: a shop that cannot be
    entered gets no board instead (owner, 2026-12-02)."""
    from saearth.build.glue import shopnames
    from saearth.generate.shopnames import NO_BOARD
    from saearth.text import load_font_set

    chain = SimpleNamespace(awning=(40, 40, 44), sign="sign_b", names="stock")
    plan = SimpleNamespace(
        sites=[PickSite("a/1", "name:提灯", chain), PickSite("a/2", "name:提灯", chain)],
        unentered={"a/1"},
    )
    shopnames.name_textures(plan, load_font_set(), [], {})
    assert [s.look for s in plan.sites] == [NO_BOARD, None]
