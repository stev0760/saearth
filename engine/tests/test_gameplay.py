"""A map's gameplay setup (saearth.api.gameplay): Story, Free Roam or Custom."""

from __future__ import annotations

from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError, gameplay
from saearth.build import rebuildplan
from saearth.build.manifest import recipe_digest
from saearth.library import Library, Recipe

STORY = ["firefighter", "vigilante", "paramedic", "taxi", "missions", "gangs", "income", "work"]
ROAM = ["firefighter", "vigilante", "paramedic", "taxi"]


def _map(library: Library) -> Any:
    doc = {"name": "Testville", "center": [41.1378, -77.4508], "ring_km": 0.0}
    return library.create_map(Recipe.from_dict(doc))


@pytest.fixture
def shops(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """The map's safe houses and betting shops, set by the test."""
    spots = {"safe_house": 1, "betting_shop": 0}
    monkeypatch.setattr(gameplay, "_spots", lambda entry: dict(spots))
    return spots


def _get(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    out: dict[str, Any] = REGISTRY.call(ctx, "get_gameplay", {"map_id": map_id})
    return out


def _set(ctx: EngineContext, map_id: str, setup: str, **more: Any) -> dict[str, Any]:
    out: dict[str, Any] = REGISTRY.call(
        ctx, "set_gameplay", {"map_id": map_id, "setup": setup, **more}
    )
    return out


def _switch(ctx: EngineContext, map_id: str, jobs: str) -> None:
    REGISTRY.call(ctx, "set_build_switches", {"map_id": map_id, "side_jobs": jobs})


def test_a_new_map_has_no_setup_yet(ctx: EngineContext, library: Library, shops: Any) -> None:
    entry = _map(library)
    out = _get(ctx, entry.map_id)
    assert out["setup"] is None and out["chosen"] is False and out["side_jobs"] == []
    assert out["presets"] == {"story": STORY, "roam": ROAM}


def test_custom_with_everything_off_is_kept(
    ctx: EngineContext, library: Library, shops: Any
) -> None:
    """The case the inferred mode could not tell from a new map."""
    entry = _map(library)
    _set(ctx, entry.map_id, "story")
    out = _set(ctx, entry.map_id, "custom", side_jobs="")
    assert out["setup"] == "custom" and out["chosen"] is True and out["side_jobs"] == []
    again = _get(ctx, entry.map_id)
    assert (again["setup"], again["chosen"]) == ("custom", True)
    assert library.open_map(entry.map_id).recipe.settings["side_jobs"] == ""


def test_story_then_roam_then_story(ctx: EngineContext, library: Library, shops: Any) -> None:
    entry = _map(library)
    assert _set(ctx, entry.map_id, "story")["side_jobs"] == STORY
    assert _set(ctx, entry.map_id, "roam")["side_jobs"] == ROAM
    out = _set(ctx, entry.map_id, "story")
    assert (out["setup"], out["side_jobs"]) == ("story", STORY)
    assert library.open_map(entry.map_id).recipe.settings["side_jobs"] == ",".join(STORY)


def test_custom_equal_to_a_preset_stays_custom(
    ctx: EngineContext, library: Library, shops: Any
) -> None:
    entry = _map(library)
    _set(ctx, entry.map_id, "custom", side_jobs=",".join(ROAM))
    assert _get(ctx, entry.map_id)["setup"] == "custom"
    _set(ctx, entry.map_id, "story")
    assert _set(ctx, entry.map_id, "custom")["side_jobs"] == STORY  # keeps the jobs
    assert _get(ctx, entry.map_id)["setup"] == "custom"


def test_story_takes_betting_only_with_a_shop(
    ctx: EngineContext, library: Library, shops: dict[str, int]
) -> None:
    entry = _map(library)
    out = _set(ctx, entry.map_id, "story")
    assert "betting" not in out["side_jobs"]
    assert any("betting shop" in n for n in out["notes"])
    # A shop added later: still Story, and choosing Story again takes betting.
    shops["betting_shop"] = 1
    out = _get(ctx, entry.map_id)
    assert out["setup"] == "story" and "betting" in out["presets"]["story"]
    assert not any("betting shop" in n for n in out["notes"])
    assert "betting" in _set(ctx, entry.map_id, "story")["side_jobs"]


def test_missing_safe_house_is_said(
    ctx: EngineContext, library: Library, shops: dict[str, int]
) -> None:
    entry = _map(library)
    shops["safe_house"] = 0
    notes = _set(ctx, entry.map_id, "story")["notes"]
    assert any("safe house" in n for n in notes)
    assert not any("betting" in n for n in _set(ctx, entry.map_id, "roam")["notes"])


def test_missions_bring_gangs_in_custom(ctx: EngineContext, library: Library, shops: Any) -> None:
    entry = _map(library)
    out = _set(ctx, entry.map_id, "custom", side_jobs="missions")
    assert out["side_jobs"] == ["missions", "gangs"]
    # Taking missions out leaves the gang territory that was shown switched on.
    assert _set(ctx, entry.map_id, "custom", side_jobs="gangs")["side_jobs"] == ["gangs"]


def test_a_change_through_the_build_switches_reads_as_custom(
    ctx: EngineContext, library: Library, shops: Any
) -> None:
    """The CLI or an assistant changed side_jobs after Story was chosen."""
    entry = _map(library)
    _set(ctx, entry.map_id, "story")
    _switch(ctx, entry.map_id, "taxi,missions")
    assert _get(ctx, entry.map_id)["setup"] == "custom"
    # Set back to exactly Story's jobs: Story again.
    _switch(ctx, entry.map_id, ",".join(STORY))
    assert _get(ctx, entry.map_id)["setup"] == "story"


def test_an_older_map_reads_its_setup_from_its_switches(
    ctx: EngineContext, library: Library, shops: Any
) -> None:
    """No stored setup: made by an older version, or only ever switched by CLI."""
    entry = _map(library)
    _switch(ctx, entry.map_id, "firefighter,vigilante,paramedic,taxi,gangs,missions")
    assert _get(ctx, entry.map_id)["setup"] == "custom"
    _switch(ctx, entry.map_id, "taxi,paramedic,firefighter,vigilante")
    assert _get(ctx, entry.map_id)["setup"] == "roam"
    _switch(ctx, entry.map_id, "firefighter,vigilante,paramedic,taxi,missions,income,work")
    assert _get(ctx, entry.map_id)["setup"] == "story"  # gangs come with missions
    _switch(ctx, entry.map_id, "")
    out = _get(ctx, entry.map_id)
    assert (out["setup"], out["chosen"]) == ("custom", True)


def test_a_broken_setup_file_is_ignored(ctx: EngineContext, library: Library, shops: Any) -> None:
    entry = _map(library)
    _set(ctx, entry.map_id, "roam")
    (entry.path / gameplay.SETUP_FILE).write_bytes(b"{not json")
    assert _get(ctx, entry.map_id)["setup"] == "roam"  # read from the switches


def test_the_setup_is_not_a_build_input(ctx: EngineContext, library: Library, shops: Any) -> None:
    """Choosing Custom over Story with the same jobs leaves the recipe, the inputs of
    the rebuild plan and so the save outlook as they were."""
    entry = _map(library)
    _set(ctx, entry.map_id, "story")
    before = library.open_map(entry.map_id)
    digests = rebuildplan.input_digests(before)
    recipe = recipe_digest(before.recipe.to_dict())
    _set(ctx, entry.map_id, "custom")
    after = library.open_map(entry.map_id)
    assert rebuildplan.input_digests(after) == digests
    assert recipe_digest(after.recipe.to_dict()) == recipe


def test_refusals_in_plain_words(ctx: EngineContext, library: Library, shops: Any) -> None:
    entry = _map(library)
    with pytest.raises(EngineError, match='no gameplay setup "campaign"'):
        _set(ctx, entry.map_id, "campaign")
    with pytest.raises(EngineError, match="only be given with the custom setup"):
        _set(ctx, entry.map_id, "story", side_jobs="taxi")
    with pytest.raises(EngineError, match="not known"):
        _set(ctx, entry.map_id, "custom", side_jobs="taxi,jetpack")
    assert _get(ctx, entry.map_id)["chosen"] is False


def test_spots_on_a_map_without_scans(ctx: EngineContext, library: Library) -> None:
    entry = _map(library)
    out = _get(ctx, entry.map_id)
    assert out["spots"] == {"safe_house": 0, "betting_shop": 0}
    assert "betting" not in out["presets"]["story"]
