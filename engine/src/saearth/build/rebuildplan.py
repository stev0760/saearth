"""What the next build of a map will redo, in words a user reads, and whether saved
games carry over to it (``runner.plan``, ``check_build``'s ``rebuild`` answer).

A build records what it was made from (``build/inputs.json``: one digest per hand-edit
layer, recipe setting and scan, no timestamps and no paths), so the next plan can say
what has changed since.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from saearth.build.manifest import layer_digests, text_digest
from saearth.build.options import BuildOptions
from saearth.edits import EditLog
from saearth.library import MapEntry

INPUTS_FILE = "inputs.json"
"""In the library map's build folder: digests of what the last build was made from, one
per hand-edit layer, recipe setting and scan, so the next ``plan`` can say in words what
has changed (no timestamps, no paths)."""

LAYER_WORDS = {
    "buildings": "buildings",
    "roads": "roads",
    "railways": "railways",
    "banks": "river banks",
    "junctions": "road junctions",
    "props": "props",
    "kit": "street furniture",
    "name_signs": "name boards",
    "service_spots": "shop and service spots",
    "pickups": "pickups",
    "story_missions": "missions",
    "story_contacts": "mission contacts",
    "gang_zones": "gang areas",
    "pinned_places": "pinned places",
    "findings": "reviewed findings",
}
SETTING_WORDS = {
    "weather": "the weather",
    "safe_houses": "safe houses",
    "side_jobs": "side jobs",
    "pinned_places": "pinned places",
    "start_money": "start money",
    "weapon_tiers": "weapons",
    "story": "the story",
    "ring_km": "the scenic ring",
    "driving_side": "the driving side",
}
SAVE_NEUTRAL = frozenset(
    {"edits:pinned_places", "edits:findings", "setting:pinned_places", "setting:weather"}
)
"""Inputs that reach no file a saved game depends on (``houses.FINGERPRINT_SUFFIXES``):
pins go only to saearth-places.txt, the weather mix only to saearth-map.ini (whose own
text the fingerprint leaves out; the script starts the weather the same way for every
mix), reviewed findings only to findings.json."""


def input_digests(entry: MapEntry) -> dict[str, str]:
    """``kind:name`` -> SHA-256 of each thing a build is made from that a user changes:
    every hand-edit layer (its effective edits), every recipe setting, the recipe's other
    fields, the scans, and the build options."""
    out: dict[str, str] = {}
    layers: dict[str, list[dict[str, Any]]] = {}
    for e in EditLog(entry.edits_path).effective():
        layers.setdefault(e.layer, []).append({"op": e.op, "feature": e.feature, "props": e.props})
    for layer, items in layers.items():
        out[f"edits:{layer}"] = _json_digest(items)
    recipe = entry.recipe.to_dict()
    for key, value in recipe.items():
        if key in ("generator_version", "snapshot_id", "settings"):
            continue
        out[f"recipe:{key}"] = _json_digest(value)
    for key, value in (recipe.get("settings") or {}).items():
        out[f"setting:{key}"] = _json_digest(value)
    for name, digest in layer_digests(entry.model_dir).items():
        out[f"scan:{name}"] = digest
    out["options"] = _json_digest(
        BuildOptions.from_recipe(entry.recipe.ring_km, entry.recipe.settings).normalised().to_json()
    )
    return dict(sorted(out.items()))


def _json_digest(value: Any) -> str:
    return text_digest(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str))


def changed_inputs(entry: MapEntry) -> list[str] | None:
    """The ``input_digests`` keys that differ from the last build's, sorted; None when
    the last build did not record them."""
    try:
        doc = json.loads((entry.build_dir / INPUTS_FILE).read_text(encoding="utf-8"))
        before = doc["inputs"]
        if not isinstance(before, dict):
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    now = input_digests(entry)
    return sorted(k for k in set(before) | set(now) if before.get(k) != now.get(k))


def write_inputs(build_dir: Path, inputs: dict[str, str]) -> None:
    """Record what a build was made from (``input_digests`` taken when it started)."""
    (build_dir / INPUTS_FILE).write_text(
        json.dumps({"inputs": inputs}, indent=1) + "\n", encoding="utf-8", newline="\n"
    )


def changed_words(changed: list[str] | None) -> list[str] | None:
    """``changed_inputs`` in words, each once, in order."""
    if changed is None:
        return None
    return list(dict.fromkeys(_input_words(k) for k in changed))


def _input_words(key: str) -> str:
    kind, _, name = key.partition(":")
    if kind == "edits":
        return LAYER_WORDS.get(name, name.replace("_", " "))
    if kind in ("setting", "recipe"):
        return SETTING_WORDS.get(name, name.replace("_", " "))
    if kind == "scan":
        return "the shop and pickup scans"
    return "the build switches"


_PLAIN_WHY = {
    "nothing stored yet": "No work from an earlier build of this map is stored, so "
    "everything is built.",
    "The way stored work is kept has changed.": "This version of SAndbox Earth keeps its "
    "stored work in a new way, so everything is built once.",
    "The map builder has changed.": "SAndbox Earth's map builder has changed since the "
    "last build, so everything is built again.",
    "Build switches that shape the world have changed.": "Build switches that change the "
    "ground, roads or buildings have changed, so everything is built again.",
    "Map settings that shape the world have changed.": "Map settings that change the "
    "ground, roads or buildings have changed, so everything is built again.",
    "Hand edits of the world (buildings, roads, signs, shops) have changed.": "Hand edits "
    "of buildings, roads, signs, shops or other things on the ground have changed, so "
    "everything is built again.",
}


def plain_why(why: list[str]) -> list[str]:
    """The stored-work reasons as a user reads them."""
    out = []
    for item in why:
        text = _PLAIN_WHY.get(item)
        if text is None and item.startswith("Changed since the world was built: "):
            text = (
                "Files the ground, roads and buildings were made from have changed ("
                + item.removeprefix("Changed since the world was built: ").rstrip(".")
                + "), so everything is built again."
            )
        text = text or item
        if text not in out:
            out.append(text)
    return out


def save_outlook(
    mode: str,
    changed: list[str] | None,
    builder_changed: bool,
    installed_differs: bool = False,
) -> dict[str, Any]:
    """Whether the saved games of the installed build will load in the next build.
    ``installed_differs``: the game copy holds another build of the map than the last
    one (built again since the last install).

    The runtime plugin keeps saves per map and build (``saearth-saves/<map>/<build>/``);
    the build id is a fingerprint over the script, data, placement and zone files of the
    build (``houses.fingerprint``: .scm .dat .ipl .ide .zon .fxt, without
    saearth-map.ini). Same files, same id: the saves carry over. Models, collision and
    textures are not in it. "yes" only when the stored world is used (so the ground,
    roads, buildings and their placements come out as before) and nothing a save
    depends on has changed since the build that is installed."""
    if installed_differs:
        return {
            "carry_over": "no",
            "summary": "The game copy holds an older build of this map than the last one, "
            "so the saved games you play now are from that older build and will not load "
            "in the next one; it starts a new save folder. The older saves stay in the "
            "game copy.",
        }
    if (
        mode == "scripts"
        and changed is not None
        and not builder_changed
        and set(changed) <= SAVE_NEUTRAL
    ):
        return {
            "carry_over": "yes",
            "summary": "Your saved games carry over: "
            + (
                "nothing has changed since the last build."
                if not changed
                else "what changed ("
                + ", ".join(dict.fromkeys(_input_words(k) for k in changed))
                + ") is not part of what a saved game depends on."
            ),
        }
    if mode == "scripts" and changed and not builder_changed:
        return {
            "carry_over": "no",
            "summary": "The next build starts a new save folder: the game script or the "
            "placed shops and pickups change, and a saved game from the last build would "
            "not fit them. Saves of the last build stay in the game copy and load again "
            "if you go back to it.",
        }
    return {
        "carry_over": "maybe",
        "summary": "Your saved games carry over only if the build changes nothing but how "
        "things look (models, collision, textures). If it moves, adds or removes placed "
        "things or changes the game script, the build starts a new save folder; the build "
        "result says which (saves_carry_over). Saves of the last build stay in the game "
        "copy either way.",
    }


def save_id(out: Path) -> str | None:
    """The build id a built folder's saves are kept under ([saves] build= of its
    saearth-map.ini), or None."""
    from saearth.writers.mapsettings import MapSettingsError, read_settings

    try:
        text = (out / "saearth-map.ini").read_text(encoding="ascii")
        return read_settings(text).saves.build or None
    except (OSError, ValueError, MapSettingsError):
        return None
