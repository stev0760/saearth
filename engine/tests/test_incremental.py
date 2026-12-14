"""Rebuilding only what an edit touches, the parts outside the build pipeline: the
stored work of a moved library stays inside it, install copies only changed files,
the comparison gate, and what check_build says before a rebuild. Synthetic folders
only; no game files, no network, no long builds."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from saearth import _platform
from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.build import compare, manifest, rebuildplan, runner
from saearth.build import stages as gstages
from saearth.edits import EditLog
from saearth.library import Library, Recipe
from saearth.setup import profiles
from saearth.setup.workcopy import MARKER, WorkCopyError

# --------------------------------------------------------------------------------------
# Stored work in a moved or copied library
# --------------------------------------------------------------------------------------


def _write(folder: Path, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _map(library: Library) -> Any:
    doc = {"name": "Testville", "center": [41.1378, -77.4508], "ring_km": 0.0}
    return library.create_map(Recipe.from_dict(doc))


WORLD = {
    "models/sae_t000.dff": b"tile zero" * 50,
    "models/sae_t001.dff": b"tile one" * 50,
    "data/maps/saearth/terrain.col": b"col" * 100,
    "saearth-map.ini": b"[map]\n",
}


def _staged_run(tail: Any) -> Any:
    """A stand-in for ``pipeline.run`` that uses the real stage store the way the
    pipeline does: the world comes from the store when stored, else it is written and
    stored; then ``tail(out)`` runs, as the stages after the cut do."""
    from saearth.build.pipeline import BuildResult

    def run(
        opts: Any,
        inputs: Any,
        out: Path,
        *,
        log: Any,
        progress: Any,
        source: str,
        stages: gstages.StageStore | None = None,
        **_: Any,
    ) -> Any:
        resumed = stages is not None and stages.check(gstages.WORLD, {"k": 1}).usable
        if resumed:
            assert stages is not None
            state = stages.load(gstages.WORLD, out).state
        else:
            out.mkdir(parents=True)
            _write(out, WORLD)
            # As the pipeline keeps ``models`` and ``maps``: paths into the output.
            state = {"models": out / "models", "maps": out / "data" / "maps" / "saearth"}
            if stages is not None:
                stages.save(
                    gstages.WORLD,
                    {"k": 1},
                    state=state,
                    out=out,
                    opened=set(),
                    log_entries=[],
                    reads={},
                    extra={},
                )
                state = stages.load_state(gstages.WORLD)
        tail(out, state)
        result = BuildResult(out, ["spawn 0 0 ground"], "", {})
        result.resumed = resumed
        return result

    return run


def _tail_files(out: Path, state: dict[str, Any]) -> None:
    _write(out, {"data/script/main.scm": b"script", "saearth-places.txt": b"spawn\n"})
    (state["models"] / "tail.txd").write_bytes(b"tail")


def test_stored_paths_are_bound_to_the_folders_of_the_build(tmp_path: Path) -> None:
    old_out, new_out = tmp_path / "a" / "out.partial", tmp_path / "b" / "out.partial"
    lib_a, lib_b = tmp_path / "a" / "lib", tmp_path / "b" / "lib"
    elsewhere = tmp_path / "game" / "gta_sa.exe"
    for folder in (old_out, new_out, lib_a, lib_b):
        folder.mkdir(parents=True)
    state = {
        "models": old_out / "models",
        "out": old_out,
        "deep": {"list": [old_out / "data" / "maps" / "saearth", ("x", lib_a / "maps" / "m")]},
        "game": elsewhere,
        "relative": Path("models/x.dff"),
    }
    store_a = gstages.StageStore(tmp_path / "a", {"library": lib_a})
    store_a.save(
        "world",
        {"k": 1},
        state=state,
        out=old_out,
        opened=set(),
        log_entries=[],
        reads={},
        extra={},
    )
    raw = (tmp_path / "a" / "stages" / "world" / "state.pickle").read_bytes()
    assert str(tmp_path).encode() not in raw.replace(str(elsewhere).encode(), b"")
    shutil.copytree(tmp_path / "a" / "stages", tmp_path / "b" / "stages")
    shutil.rmtree(new_out)
    store_b = gstages.StageStore(tmp_path / "b", {"library": lib_b})
    assert store_b.check("world", {"k": 1}).usable
    back = store_b.load("world", new_out).state
    assert back["models"] == new_out / "models" and back["out"] == new_out
    assert back["deep"]["list"][0] == new_out / "data" / "maps" / "saearth"
    assert back["deep"]["list"][1] == ("x", lib_b / "maps" / "m")
    assert back["game"] == elsewhere and back["relative"] == Path("models/x.dff")
    # load_state after save binds to the folder the state was saved from.
    assert store_a.load_state("world")["models"] == old_out / "models"


def test_a_store_of_the_old_form_is_not_used(tmp_path: Path) -> None:
    store = gstages.StageStore(tmp_path, {})
    folder = store.path("world")
    folder.mkdir(parents=True)
    (folder / "key.json").write_text(json.dumps({"format": 1, "key": {"k": 1}}), "utf-8")
    (folder / "complete").write_text("", "utf-8")
    assert not store.check("world", {"k": 1}).usable


def test_a_moved_library_resumes_and_writes_only_inside_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A library copied elsewhere takes the stored world and the stages after it write
    into the copy; the original is not touched."""
    import sys

    from saearth.build import pipeline

    first = Library(tmp_path / "first" / "library")
    entry = _map(first)
    install = tmp_path / "game"
    install.mkdir()
    monkeypatch.setattr(pipeline, "run", _staged_run(_tail_files))
    assert runner.build(first, entry, install)["rebuilt"] == "full"
    shutil.copytree(tmp_path / "first", tmp_path / "second")
    before = {p: p.stat().st_mtime_ns for p in (tmp_path / "first").rglob("*")}
    second = Library(tmp_path / "second" / "library")
    writes: list[str] = []
    watching = [True]

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if watching[0] and event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
            mode, flags = args[1], args[2]
            if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
            ):
                writes.append(os.fsdecode(args[0]))

    sys.addaudithook(hook)
    try:
        done = runner.build(second, second.open_map(entry.map_id), install)
    finally:
        watching[0] = False
    assert done["rebuilt"] == "scripts"
    first_root = os.path.normcase(str((tmp_path / "first").resolve()))
    assert writes and not [
        w for w in writes if os.path.normcase(str(Path(w).resolve())).startswith(first_root)
    ]
    assert {p: p.stat().st_mtime_ns for p in (tmp_path / "first").rglob("*")} == before
    out = runner.out_dir(second.open_map(entry.map_id))
    assert (out / "models" / "tail.txd").read_bytes() == b"tail"


# --------------------------------------------------------------------------------------
# Installing only what changed
# --------------------------------------------------------------------------------------


def _work_copy(path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (path / "modloader" / "saearth-base").mkdir(parents=True)
    (path / MARKER).write_text("test\n", encoding="utf-8")
    (path / "gta_sa.exe").write_bytes(b"")
    monkeypatch.setattr(_platform, "process_running", lambda name: False)
    monkeypatch.setattr(_platform, "running_images", lambda name: [])
    return path


BUILD_A = {
    "data/gta.dat": b"gta a",
    "data/maps/saearth/terrain.ide": b"objs\nend\n",
    "models/sae_t000.dff": b"0" * 70_000,
    "models/sae_t001.dff": b"1" * 70_000,
    "models/old/gone.dff": b"gone",
    "saearth-places.txt": b"spawn a\n",
    "saearth-map.ini": b"[saves]\nbuild=a\n",
}
BUILD_B = {
    "data/gta.dat": b"gta b",
    "data/maps/saearth/terrain.ide": b"objs\nend\n",
    "models/sae_t000.dff": b"0" * 70_000,
    "models/sae_t001.dff": b"2" * 70_000,
    "models/sae_t002.dff": b"new",
    "saearth-places.txt": b"spawn b\n",
    "saearth-map.ini": b"[saves]\nbuild=b\n",
}


def _built(tmp_path: Path, name: str, files: dict[str, bytes]) -> tuple[Path, dict[str, Any]]:
    out = tmp_path / f"built-{name}"
    _write(out, files)
    return out, manifest.output_files(out)


def _tree(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def _install(copy: Path, built: Path, files: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return profiles.install(
        copy,
        "town",
        built,
        name="Town",
        output_sha256=manifest.files_hash(files),
        files=files,
        **kw,
    )


@pytest.mark.parametrize("active", [True, False])
def test_a_changed_build_installs_by_delta_to_the_same_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, active: bool
) -> None:
    a, files_a = _built(tmp_path, "a", BUILD_A)
    b, files_b = _built(tmp_path, "b", BUILD_B)
    one = _work_copy(tmp_path / "one", monkeypatch)
    first = _install(one, a, files_a, activate_now=active)
    assert first["copy"]["mode"] == "full" and first["copy"]["copied_files"] == 7
    delta = _install(one, b, files_b, activate_now=active)
    assert delta["copy"]["mode"] == "changed"
    # gta.dat, sae_t001, sae_t002 (new), the places and the settings: 5; one removed.
    assert delta["copy"]["copied_files"] == 5 and delta["copy"]["removed_files"] == 1
    fresh = _work_copy(tmp_path / "fresh", monkeypatch)
    assert _install(fresh, b, files_b, activate_now=active)["copy"]["mode"] == "full"
    assert _tree(one) == _tree(fresh)  # every file, every byte, the records included
    assert not (one / "saearth-maps" / "town" / "map" / "models" / "old").exists()
    assert profiles.active_map(one) == ("town" if active else None)
    if active:
        assert (one / "saearth-places.txt").read_bytes() == b"spawn b\n"
    # Installing the same build again copies nothing.
    same = _install(one, b, files_b, activate_now=active)
    assert same["copy"]["mode"] == "changed" and same["copy"]["copied_files"] == 0
    assert _tree(one) == _tree(fresh)


def _spoil(store: Path, how: str) -> None:
    if how == "no record":
        (store / profiles.RECORD_FILE).unlink()
    elif how == "unreadable record":
        (store / profiles.RECORD_FILE).write_text("{", encoding="utf-8")
    elif how == "record edited":
        doc = json.loads((store / profiles.RECORD_FILE).read_text(encoding="utf-8"))
        doc["files"]["data/gta.dat"][1] = "0" * 64
        (store / profiles.RECORD_FILE).write_text(json.dumps(doc), encoding="utf-8")
    elif how == "missing file":
        (store / "map" / "models" / "sae_t000.dff").unlink()
    elif how == "extra file":
        (store / "map" / "models" / "stray.dff").write_bytes(b"x")
    elif how == "other size":
        (store / "map" / "models" / "sae_t000.dff").write_bytes(b"0" * 10)
    elif how == "small file changed":
        (store / "map" / "data" / "maps" / "saearth" / "terrain.ide").write_bytes(b"objs\nEND\n")
    elif how == "not installed":
        (store / profiles.INSTALLED_FILE).unlink()
    else:
        raise AssertionError(how)


@pytest.mark.parametrize(
    "how",
    [
        "no record",
        "unreadable record",
        "record edited",
        "missing file",
        "extra file",
        "other size",
        "small file changed",
        "not installed",
    ],
)
def test_a_spoiled_install_gets_a_full_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    a, files_a = _built(tmp_path, "a", BUILD_A)
    b, files_b = _built(tmp_path, "b", BUILD_B)
    one = _work_copy(tmp_path / "one", monkeypatch)
    _install(one, a, files_a, activate_now=False)
    _spoil(one / "saearth-maps" / "town", how)
    again = _install(one, b, files_b, activate_now=False)
    assert again["copy"]["mode"] == "full", again["copy"]
    fresh = _work_copy(tmp_path / "fresh", monkeypatch)
    _install(fresh, b, files_b, activate_now=False)
    assert _tree(one) == _tree(fresh)


def test_a_large_file_changed_in_place_is_found_by_the_sample(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Large files are checked by a fixed sample; with every one sampled, a large file
    changed in the game copy (same size) leads to a full copy."""
    monkeypatch.setattr(profiles, "SAMPLE_EVERY", 1)
    a, files_a = _built(tmp_path, "a", BUILD_A)
    b, files_b = _built(tmp_path, "b", BUILD_B)
    one = _work_copy(tmp_path / "one", monkeypatch)
    _install(one, a, files_a, activate_now=False)
    (one / "saearth-maps" / "town" / "map" / "models" / "sae_t000.dff").write_bytes(b"9" * 70_000)
    assert _install(one, b, files_b, activate_now=False)["copy"]["mode"] == "full"
    assert (one / "saearth-maps" / "town" / "map" / "models" / "sae_t000.dff").read_bytes() == (
        b"0" * 70_000
    )


def test_an_interrupted_install_never_looks_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, files_a = _built(tmp_path, "a", BUILD_A)
    b, files_b = _built(tmp_path, "b", BUILD_B)
    one = _work_copy(tmp_path / "one", monkeypatch)
    _install(one, a, files_a)
    real_copy = shutil.copyfile
    calls = {"n": 0}

    def failing(src: Any, dst: Any, **kw: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("disk full")
        return real_copy(src, dst, **kw)

    monkeypatch.setattr(shutil, "copyfile", failing)
    with pytest.raises(OSError, match="disk full"):
        _install(one, b, files_b)
    monkeypatch.setattr(shutil, "copyfile", real_copy)
    store = one / "saearth-maps" / "town"
    assert not (store / profiles.INSTALLED_FILE).exists()
    assert profiles.list_installed(one)["maps"] == []
    with pytest.raises(WorkCopyError):
        profiles.activate(one, "town")
    again = _install(one, b, files_b)
    assert again["copy"]["mode"] == "full"
    fresh = _work_copy(tmp_path / "fresh", monkeypatch)
    _install(fresh, b, files_b)
    assert _tree(one) == _tree(fresh)


def test_install_hashes_the_folder_when_the_list_does_not_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, files_a = _built(tmp_path, "a", BUILD_A)
    wrong = dict(files_a)
    wrong["data/gta.dat"] = [999, "0" * 64]
    one = _work_copy(tmp_path / "one", monkeypatch)
    _install(one, a, wrong)
    record = json.loads((one / "saearth-maps" / "town" / profiles.RECORD_FILE).read_bytes())
    assert record["files"] == files_a


# --------------------------------------------------------------------------------------
# The comparison gate
# --------------------------------------------------------------------------------------


def test_compare_lists_what_differs(tmp_path: Path) -> None:
    a, files_a = _built(tmp_path, "a", BUILD_A)
    b, _ = _built(tmp_path, "b", BUILD_B)
    same = compare.compare_paths(a, a)
    assert same["equal"] and same["differ"] == [] and same["a"]["kind"] == "folder"
    found = compare.compare_paths(a, b)
    assert not found["equal"]
    assert found["only_in_a"] == ["models/old/gone.dff"]
    assert found["only_in_b"] == ["models/sae_t002.dff"]
    assert [d["path"] for d in found["differ"]] == [
        "data/gta.dat",
        "models/sae_t001.dff",
        "saearth-map.ini",
        "saearth-places.txt",
    ]
    first = found["differ"][0]
    assert first["a_size"] == 5 and first["a_sha256"] == files_a["data/gta.dat"][1]
    assert found["a"]["output_sha256"] == manifest.files_hash(files_a)
    # A manifest stands for a folder.
    doc = tmp_path / "manifest.json"
    manifest.write_manifest(doc, {"files": files_a})
    assert compare.compare_paths(a, doc)["equal"]
    capped = compare.compare_files(files_a, {}, limit=2)
    assert capped["only_in_a_count"] == 7 and len(capped["only_in_a"]) == 2
    with pytest.raises(compare.CompareError):
        compare.compare_paths(a, tmp_path / "nothing")


def test_compare_builds_checks_a_map_against_its_manifest(
    ctx: EngineContext, library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from saearth.build import pipeline

    entry = _map(library)
    monkeypatch.setattr(pipeline, "run", _staged_run(_tail_files))
    install = tmp_path / "game"
    install.mkdir()
    runner.build(library, entry, install)
    found = REGISTRY.call(ctx, "compare_builds", {"map_id": entry.map_id})
    assert found["equal"] and found["b"]["kind"] == "manifest"
    (runner.out_dir(entry) / "models" / "sae_t000.dff").write_bytes(b"x")
    found = REGISTRY.call(ctx, "compare_builds", {"map_id": entry.map_id})
    assert not found["equal"] and found["differ"][0]["path"] == "models/sae_t000.dff"
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "compare_builds", {})


# --------------------------------------------------------------------------------------
# What check_build says before a rebuild
# --------------------------------------------------------------------------------------


def test_save_outlook_follows_the_fingerprint_rule() -> None:
    assert rebuildplan.save_outlook("scripts", [], False)["carry_over"] == "yes"
    pins = rebuildplan.save_outlook("scripts", ["edits:pinned_places", "setting:weather"], False)
    assert pins["carry_over"] == "yes" and "pinned places" in pins["summary"]
    story = rebuildplan.save_outlook("scripts", ["edits:story_missions"], False)
    assert story["carry_over"] == "no" and "new save folder" in story["summary"]
    assert rebuildplan.save_outlook("full", ["edits:buildings"], False)["carry_over"] == "maybe"
    assert rebuildplan.save_outlook("full", [], True)["carry_over"] == "maybe"
    assert rebuildplan.save_outlook("full", None, False)["carry_over"] == "maybe"
    # Nothing changed, but the world is not taken from the store (downloaded data or
    # game files changed, or nothing stored): placements may move.
    assert rebuildplan.save_outlook("full", [], False)["carry_over"] == "maybe"
    # The game copy holds an older build than the last one: its saves do not load.
    older = rebuildplan.save_outlook("scripts", [], False, installed_differs=True)
    assert older["carry_over"] == "no" and "older build" in older["summary"]


def test_the_plan_names_what_changed_in_words(
    library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from saearth.build import pipeline

    entry = _map(library)
    assert rebuildplan.changed_inputs(entry) is None  # never built
    monkeypatch.setattr(pipeline, "run", _staged_run(_tail_files))
    install = tmp_path / "game"
    install.mkdir()
    runner.build(library, entry, install)
    assert rebuildplan.changed_inputs(entry) == []
    log = EditLog(entry.edits_path)
    log.append("set", "story_missions", "m1", {"title": "A"}, client="test")
    log.append("add", "pinned_places", "home", {"x": 1}, client="test")
    assert rebuildplan.changed_inputs(entry) == ["edits:pinned_places", "edits:story_missions"]
    found = runner.plan(library, entry, install)
    assert found["changed"] == ["pinned places", "missions"]
    assert found["saves"]["carry_over"] in ("no", "maybe")
    assert not any(w == "nothing stored yet" for w in found["why"])
    assert runner.plan(library, entry, install, "0123456789abcdef")["saves"]["carry_over"] == "no"
    assert rebuildplan.plain_why(["nothing stored yet"]) == [
        "No work from an earlier build of this map is stored, so everything is built."
    ]


def test_check_build_reports_the_save_outlook(ctx: EngineContext, library: Library) -> None:
    entry = _map(library)
    rebuild = REGISTRY.call(ctx, "check_build", {"map_id": entry.map_id})["rebuild"]
    assert {"mode", "why", "estimate_s", "saves", "changed"} <= set(rebuild)
    assert rebuild["saves"]["carry_over"] in ("yes", "no", "maybe")


def test_the_plan_says_what_each_cut_keeps_in_words() -> None:
    words = rebuildplan.resume_words("buildings", ["buildings"])
    assert words.startswith("The ground, water and roads of the last build are stored")
    assert "(what changed: buildings)" in words and "the buildings and everything" in words
    same = rebuildplan.resume_words("placements", [])
    assert same.startswith("Nothing has changed since the last build")
    assert rebuildplan.rebuilt_words("full") == ""
    assert rebuildplan.rebuilt_words("placements").startswith(
        "The ground, water, roads, buildings and streets were taken from the last build"
    )
    assert set(rebuildplan.CUT_MODE) == set(gstages.CUTS)
    assert rebuildplan.plain_why(["Hand edits that shape the stored work have changed."]) == [
        "Hand edits of roads, road junctions, railways or river banks, or which buildings are "
        "removed, have changed: they shape the ground, so everything is built again."
    ]
