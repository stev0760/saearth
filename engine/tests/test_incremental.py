"""Rebuilding only what an edit touches, the parts outside the build pipeline: the
manifest hashes only files that may have changed, install copies only changed files,
the comparison gate, and what check_build says before a rebuild. Synthetic folders
only; no game files, no network, no long builds."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from saearth import _platform
from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.build import compare, manifest, runner
from saearth.build import stages as gstages
from saearth.edits import EditLog
from saearth.library import Library, Recipe
from saearth.setup import profiles
from saearth.setup.workcopy import MARKER, WorkCopyError

# --------------------------------------------------------------------------------------
# Hashing only what may have changed
# --------------------------------------------------------------------------------------


def _write(folder: Path, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def test_hints_are_used_only_while_size_and_time_hold(tmp_path: Path) -> None:
    _write(tmp_path, {"a.dff": b"aaaa", "b/c.ipl": b"cc", "d.txt": b""})
    full = manifest.output_files(tmp_path)
    files, hints, hashed = manifest.hashed_outputs(tmp_path)
    assert files == full and hashed == 3
    # A wrong hint whose size and time still match is believed: the caller must hand in
    # only hints of files the build did not write (the runner does).
    wrong = {rel: (h[0], h[1], "0" * 64) for rel, h in hints.items()}
    assert manifest.hashed_outputs(tmp_path, wrong)[2] == 0
    # Another time or size: hashed.
    os.utime(tmp_path / "a.dff", ns=(hints["a.dff"][1], hints["a.dff"][1] + 1000))
    files, _, hashed = manifest.hashed_outputs(tmp_path, wrong)
    assert hashed == 1 and files["a.dff"] == full["a.dff"]
    hint_file = tmp_path.parent / "hints.json"
    manifest.write_hints(hint_file, hints)
    assert manifest.read_hints(hint_file) == hints
    hint_file.write_text("{not json", encoding="utf-8")
    assert manifest.read_hints(hint_file) == {}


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
        resumed = stages is not None and (stages.path(gstages.WORLD) / "complete").is_file()
        if resumed:
            assert stages is not None
            stages.load(gstages.WORLD, out)
        else:
            out.mkdir(parents=True)
            _write(out, WORLD)
            if stages is not None:
                stages.save(
                    gstages.WORLD,
                    {"k": 1},
                    state={},
                    out=out,
                    opened=set(),
                    log_entries=[],
                    reads={},
                    extra={},
                )
        tail(out)
        result = BuildResult(out, ["spawn 0 0 ground"], "", {})
        result.resumed = resumed
        return result

    return run


def _tail_files(out: Path) -> None:
    _write(out, {"data/script/main.scm": b"script", "saearth-places.txt": b"spawn\n"})


def test_the_manifest_hashes_only_what_the_build_may_have_written(
    library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from saearth.build import pipeline

    entry = _map(library)
    install = tmp_path / "game"
    install.mkdir()

    def build(tail: Any) -> dict[str, Any]:
        monkeypatch.setattr(pipeline, "run", _staged_run(tail))
        done = runner.build(library, entry, install)
        # The stored hash is always the hash of every file, hashed now.
        assert done["output_sha256"] == manifest.files_hash(
            manifest.output_files(runner.out_dir(entry))
        )
        return done

    first = build(_tail_files)
    assert first["rebuilt"] == "full" and first["hashed_files"] == first["files"] == 6
    # Nothing changed: only what the stages after the cut wrote is hashed.
    again = build(_tail_files)
    assert again["rebuilt"] == "scripts" and again["hashed_files"] == 2
    assert again["output_sha256"] == first["output_sha256"]

    # The tail rewrites a stored file with the same bytes: hashed, same result.
    def same_bytes(out: Path) -> None:
        _tail_files(out)
        (out / "saearth-map.ini").write_bytes(WORLD["saearth-map.ini"])

    same = build(same_bytes)
    assert same["hashed_files"] == 3 and same["output_sha256"] == first["output_sha256"]

    # The tail changes one stored file to other bytes of the same size and puts its old
    # time back: still hashed, because the build saw it opened for writing.
    def changed_same_size(out: Path) -> None:
        _tail_files(out)
        path = out / "models" / "sae_t000.dff"
        st = path.stat()
        path.write_bytes(b"TILE ZERO" * 50)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))

    changed = build(changed_same_size)
    # The tail's two, the tile, and saearth-map.ini: the last build rewrote it, so its
    # hint no longer matches the copy from the store.
    assert changed["hashed_files"] == 4
    assert changed["output_sha256"] != first["output_sha256"]

    # A writer the build does not see (as a native library) is caught by the new time.
    @contextlib.contextmanager
    def blind(folder: Path) -> Any:
        yield {}

    monkeypatch.setattr(gstages, "watching_writes", blind)

    def unseen_write(out: Path) -> None:
        _tail_files(out)
        (out / "models" / "sae_t001.dff").write_bytes(b"TILE ONE" * 50)

    unseen = build(unseen_write)
    # The tail's two, the rewritten tile, and the tile the last build changed.
    assert unseen["hashed_files"] == 4
    # A full build hashes everything again.
    monkeypatch.setattr(pipeline, "run", _staged_run(_tail_files))
    full = runner.build(library, entry, install, full=True)
    assert full["hashed_files"] == 6 and full["output_sha256"] == first["output_sha256"]
    # No time and no path in the manifest; the hints live beside it, not in the output.
    text = (entry.build_dir / manifest.MANIFEST_FILE).read_text(encoding="utf-8")
    assert "mtime" not in text and "hash-hints" not in text
    assert (entry.build_dir / manifest.HINTS_FILE).is_file()
    assert not (runner.out_dir(entry) / manifest.HINTS_FILE).exists()


def test_watching_writes_sees_other_threads(tmp_path: Path) -> None:
    import threading

    inside = tmp_path / "out"
    inside.mkdir()
    with gstages.watching_writes(inside) as written:
        worker = threading.Thread(target=lambda: (inside / "a.bin").write_bytes(b"x"))
        worker.start()
        worker.join()
        (tmp_path / "elsewhere.bin").write_bytes(b"y")
        (inside / "a.bin").read_bytes()
    assert set(written) == {gstages.write_key(inside / "a.bin")}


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
    assert runner.save_outlook("scripts", [], False)["carry_over"] == "yes"
    pins = runner.save_outlook("scripts", ["edits:pinned_places", "setting:weather"], False)
    assert pins["carry_over"] == "yes" and "pinned places" in pins["summary"]
    story = runner.save_outlook("scripts", ["edits:story_missions"], False)
    assert story["carry_over"] == "no" and "new save folder" in story["summary"]
    assert runner.save_outlook("full", ["edits:buildings"], False)["carry_over"] == "maybe"
    assert runner.save_outlook("full", [], True)["carry_over"] == "maybe"
    assert runner.save_outlook("full", None, False)["carry_over"] == "maybe"
    # Nothing changed, but the world is not taken from the store (downloaded data or
    # game files changed, or nothing stored): placements may move.
    assert runner.save_outlook("full", [], False)["carry_over"] == "maybe"
    # The game copy holds an older build than the last one: its saves do not load.
    older = runner.save_outlook("scripts", [], False, installed_differs=True)
    assert older["carry_over"] == "no" and "older build" in older["summary"]


def test_the_plan_names_what_changed_in_words(
    library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from saearth.build import pipeline

    entry = _map(library)
    assert runner.changed_inputs(library, entry) is None  # never built
    monkeypatch.setattr(pipeline, "run", _staged_run(_tail_files))
    install = tmp_path / "game"
    install.mkdir()
    runner.build(library, entry, install)
    assert runner.changed_inputs(library, entry) == []
    log = EditLog(entry.edits_path)
    log.append("set", "story_missions", "m1", {"title": "A"}, client="test")
    log.append("add", "pinned_places", "home", {"x": 1}, client="test")
    assert runner.changed_inputs(library, entry) == ["edits:pinned_places", "edits:story_missions"]
    found = runner.plan(library, entry, install)
    assert found["changed"] == ["pinned places", "missions"]
    assert found["saves"]["carry_over"] in ("no", "maybe")
    assert not any(w == "nothing stored yet" for w in found["why"])
    assert runner.plan(library, entry, install, "0123456789abcdef")["saves"]["carry_over"] == "no"
    assert runner.plain_why(["nothing stored yet"]) == [
        "No work from an earlier build of this map is stored, so everything is built."
    ]


def test_check_build_reports_the_save_outlook(ctx: EngineContext, library: Library) -> None:
    entry = _map(library)
    rebuild = REGISTRY.call(ctx, "check_build", {"map_id": entry.map_id})["rebuild"]
    assert {"mode", "why", "estimate_s", "saves", "changed"} <= set(rebuild)
    assert rebuild["saves"]["carry_over"] in ("yes", "no", "maybe")
