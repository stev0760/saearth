"""The tile store (saearth.build.tilestore): tiles kept by the digest of their own
inputs, taken back only when nothing a tile reads has changed, audited on request. The
tile function here is a stand-in that writes files; the real tiles are checked by the
output hash of full builds and the incremental gate (docs/spikes/109-tile-store.md)."""

from __future__ import annotations

import dataclasses
import pickle
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from saearth.build import statedigest, tilestore, tilework
from saearth.build.options import BuildOptions
from saearth.generate import nightlook
from saearth.generate.buildings import BuildingMeshes

COUNT = 6
WHERE_CODE = "code-digest"


def context(models: Path, heights: Any = None) -> tilework.TileContext:
    return tilework.TileContext(
        opts=BuildOptions(),
        models=models,
        heights=np.zeros((2, 2)) if heights is None else heights,
        colours=None,
        lod_full=None,
        lod_heights=np.zeros((2, 2)),
        datum=0.0,
        core_origin=(0.0, 0.0),
        tex=None,
        shells={},
        stands=False,
        stand_kit=None,
        crown_prelit=None,
        crowns=False,
        surface_grid=None,
        plant_budget=None,
        looks=None,
        atlas_plan=None,
        night_rules=nightlook.NightRules(),
        lod_img=False,
        lod_tiles=frozenset(),
    )


def inputs_of(values: dict[int, str]) -> Any:
    def make(index: int) -> tilework.TileInputs:
        return tilework.TileInputs(
            index, {"v": {"x": {index: values.get(index, "")}}}, {}, {}, None, None
        )

    return make


def file_tile(ctx: tilework.TileContext, given: tilework.TileInputs) -> tilework.TileResult:
    """Stand-in for ``build_tile``: writes a part and its stand-in, named as the real
    tiles name them, from the tile's own value and the context's heights."""
    i = given.index
    value = given.slices["v"]["x"][i]  # type: ignore[index]
    body = f"{i}:{value}:{float(ctx.heights.sum())}".encode()
    (ctx.models / f"sae_t{i:03d}.dff").write_bytes(body)
    (ctx.models / f"LODsae{i:03d}.dff").write_bytes(body[::-1])
    result = tilework.TileResult(i)
    result.records.append({"name": f"sae_t{i:03d}", "lod": f"LODsae{i:03d}", "tile": i})
    result.col_models.append(f"col {i} {value}")
    result.notes.append(f"note {i}")
    result.flat["seconds"] = 0.25  # a duration: not part of the tile
    return result


def totals() -> tilework.TileTotals:
    return tilework.TileTotals(
        col_models=[],
        records=[],
        notes=[],
        largest=dict(tilework.LARGEST_START),
        night={"models": 0, "night": 0, "lights": 0},
        stand={"trees": 0, "dropped": 0, "boxes": 0, "tiles": 0},
        flat={"removed": 0, "before": 0, "after": 0, "seconds": 0.0},
    )


def build(
    tmp_path: Path,
    name: str,
    values: dict[int, str],
    *,
    heights: Any = None,
    workers: int = 1,
    audit: bool = False,
    store_dir: Path | None = None,
) -> tuple[tilework.TileRun, tilework.TileTotals, dict[str, bytes], tilestore.TileStore]:
    models = tmp_path / name / "models"
    models.mkdir(parents=True)
    ctx = context(models, heights)
    where = tilestore.Where(store_dir or tmp_path / "store", WHERE_CODE, {"numpy": "1"})
    store = tilestore.TileStore.open(where, ctx, audit=audit)
    merged = totals()
    run = tilework.run_tiles(
        ctx,
        inputs_of(values),
        COUNT,
        within=lambda done, total, detail: None,
        features_at=lambda x, y: [],
        fold=merged.fold,
        workers=workers,
        check_every=2,
        scratch=tmp_path / name,
        make=file_tile,
        store=store,
    )
    store.finish(run.keys)
    files = {p.name: p.read_bytes() for p in sorted(models.iterdir())}
    return run, merged, files, store


def without_seconds(merged: tilework.TileTotals) -> tilework.TileTotals:
    return dataclasses.replace(merged, flat={**merged.flat, "seconds": 0.0})


def test_strict_digest_frames_texts_keeps_durations_and_dict_order() -> None:
    strict = statedigest.strict_digest
    assert strict(["ab", "c"]) != strict(["a", "bc"])
    assert strict("took 1.0 s") != strict("took 2.0 s")
    assert strict({"a": 1, "b": 2}) != strict({"b": 2, "a": 1})
    assert strict({"x", "y"}) == strict({"y", "x"})
    assert strict(np.arange(3.0)) != strict(np.arange(3.0)[::-1].copy())


def test_strict_digest_sees_what_a_closure_holds() -> None:
    def closure(v: int) -> Any:
        return lambda: v

    assert statedigest.strict_digest(closure(1)) != statedigest.strict_digest(closure(2))
    assert statedigest.strict_digest(closure(1)) == statedigest.strict_digest(closure(1))


def test_a_rebuild_takes_unchanged_tiles_from_the_store_byte_for_byte(tmp_path: Path) -> None:
    first, merged_a, files_a, _ = build(tmp_path, "a", {})
    assert (first.made, first.reused) == (COUNT, 0)
    again, merged_b, files_b, _ = build(tmp_path, "b", {})
    assert (again.made, again.reused) == (0, COUNT)
    assert files_b == files_a
    # Stored results keep no seconds; the rest is as made.
    assert without_seconds(merged_b) == without_seconds(merged_a)
    assert merged_b.flat["seconds"] == 0.0


def test_only_the_tile_whose_inputs_changed_is_made_again(tmp_path: Path) -> None:
    build(tmp_path, "a", {})
    run, _, files, _ = build(tmp_path, "b", {3: "edited"})
    assert (run.made, run.reused) == (1, COUNT - 1)
    _, _, fresh, _ = build(tmp_path, "c", {3: "edited"}, store_dir=tmp_path / "empty")
    assert files == fresh


def test_a_change_in_the_shared_context_makes_every_tile_again(tmp_path: Path) -> None:
    build(tmp_path, "a", {})
    run, _, files, _ = build(tmp_path, "b", {}, heights=np.ones((2, 2)))
    assert (run.made, run.reused) == (COUNT, 0)
    assert all(b"4.0" in body or b"0.4" in body for body in files.values())


def test_the_output_folder_is_not_part_of_the_key(tmp_path: Path) -> None:
    a = tilestore.TileStore.open(tilestore.Where(tmp_path, "c", {}), context(tmp_path / "x"))
    b = tilestore.TileStore.open(tilestore.Where(tmp_path, "c", {}), context(tmp_path / "y"))
    c = tilestore.TileStore.open(tilestore.Where(tmp_path, "other", {}), context(tmp_path / "y"))
    assert a.shared == b.shared != c.shared


def test_the_pool_takes_stored_tiles_and_makes_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tilework, "IN_PROCESS_MAX", 0)  # always the pool here
    build(tmp_path, "a", {})
    values = {i: "new" for i in range(COUNT) if i != 1}
    pooled, merged, files, _ = build(tmp_path, "b", values, workers=2)
    assert (pooled.made, pooled.reused) == (COUNT - 1, 1)
    _, merged_s, files_s, _ = build(tmp_path, "c", values, store_dir=tmp_path / "s")
    assert files == files_s
    assert without_seconds(merged) == without_seconds(merged_s)


@pytest.mark.parametrize("workers", [1, 2])
def test_the_audit_passes_on_a_true_entry_and_fails_on_a_wrong_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    monkeypatch.setattr(tilework, "IN_PROCESS_MAX", 0)
    build(tmp_path, "a", {})
    run, _, _, store = build(tmp_path, "b", {}, audit=True, workers=workers)
    assert (run.reused, run.audited, run.made) == (COUNT, COUNT, 0)
    # An entry that no longer matches what its inputs make (a key missing an input).
    key = run.keys[2]
    doc = pickle.loads(store.entry(key).read_bytes())
    doc["files"] = [(n, b"stale") for n, _ in doc["files"]]
    store.entry(key).write_bytes(pickle.dumps(doc))
    with pytest.raises(tilestore.TileAuditError, match="tile 2"):
        build(tmp_path, "c", {}, audit=True, workers=workers)
    # Without the audit the stored tile is taken as it is.
    _, _, files, _ = build(tmp_path, "d", {})
    assert files["sae_t002.dff"] == b"stale"


def test_an_unreadable_entry_is_made_again(tmp_path: Path) -> None:
    first, _, files_a, store = build(tmp_path, "a", {})
    store.entry(first.keys[4]).write_bytes(b"cut short")
    _, _, files_b, _ = build(tmp_path, "b", {})
    assert files_b == files_a


def test_the_store_keeps_this_build_and_the_one_before(tmp_path: Path) -> None:
    a, _, _, store = build(tmp_path, "a", {})
    b, _, _, _ = build(tmp_path, "b", {0: "one"})
    c, _, _, _ = build(tmp_path, "c", {0: "two"})
    kept = {p.name for p in (tmp_path / "store").rglob("*" + tilestore.SUFFIX)}
    names = {k: store.entry(k).name for k in a.keys + b.keys + c.keys}
    assert names[b.keys[0]] in kept and names[c.keys[0]] in kept
    assert names[a.keys[0]] not in kept  # neither this build's nor the one before's
    assert len(kept) == COUNT + 1


def test_the_building_meshes_shell_keeps_only_what_tiles_read() -> None:
    meshes = BuildingMeshes(
        tiles={1: "mesh"},  # type: ignore[dict-item]
        collision={1: "c"},  # type: ignore[dict-item]
        lod={1: "l"},  # type: ignore[dict-item]
        standing=("s",),  # type: ignore[arg-type]
        skipped=(("b", "why"),),
        collision_excluded=(),
        squared=(("b", 1.0),),
        look_names=("brick",),
        colours={"b": ((1, 2, 3), (4, 5, 6))},
        extras={"walls": 3},
    )
    shell = tilework.shell(meshes, "building_meshes")
    assert shell.look_names == ("brick",) and shell.textured
    assert (shell.tiles, shell.collision, shell.lod) == ({}, {}, {})
    assert (shell.standing, shell.skipped, shell.squared, shell.colours, shell.extras) == (
        (),
        (),
        (),
        {},
        {},
    )


def test_the_audit_variable_is_the_pipelines() -> None:
    from saearth.build import pipeline

    assert pipeline.AUDIT_ENV == tilestore.AUDIT_ENV


def test_the_tiles_texturing_has_no_images_and_no_timed_note() -> None:
    from saearth.build.glue.texturing import Texturing

    tex = Texturing(
        looks=None,  # type: ignore[arg-type]
        cell_looks=np.zeros((1, 1)),
        node_rgb=np.zeros((1, 1)),
        shade=np.zeros((1, 1)),
        cell_rgb=np.zeros((1, 1)),
        ground_names={},
        road_names={},
        road_look_names=(),
        textures=["image"],
        note="textures: 3 ground looks; 2.4 s",
    )
    bare = tilework.without_textures(tex)
    assert bare.textures == [] and bare.note == ""
    assert statedigest.strict_digest(bare) == statedigest.strict_digest(
        tilework.without_textures(dataclasses.replace(tex, note="textures: 3 ground looks; 0.9 s"))
    )
