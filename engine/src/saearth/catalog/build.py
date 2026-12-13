"""Build the catalogue index from a San Andreas install.

    build_index(install, out_dir, progress) -> BuildReport

Reads (never writes) the install: ``data/default.dat`` and ``data/gta.dat`` for the
IDE and IPL lists, every listed IDE file, ``models/gta3.img`` and
``models/gta_int.img`` (model files, collision archives, texture archive names and
the binary placement files), the text IPL files and ``data/surfinfo.dat``.

Writes into ``out_dir`` only: ``index.json.gz`` and ``manifest.json`` (format in
``store.py``). The output is deterministic: inputs are visited in a fixed order,
floats are rounded, keys are sorted and the gzip header carries no time or name, so
the same install gives a byte-identical index.

Which atomics make up a model: every atomic of the clump, with its frame's transform
applied, except atomics on frames whose name ends in ``_dam`` (the damaged state of a
breakable model) when the model has other atomics too. Geometries that no atomic uses
are ignored; a clump with no atomics uses all its geometries untransformed.
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.catalog import rules, store
from saearth.catalog.colread import ColError, ColSummary, read_col_archive
from saearth.catalog.dffread import DffData, DffError, read_dff
from saearth.catalog.footprint import Footprint, Outline, compute_footprint
from saearth.catalog.placements import (
    PlacementStats,
    PlacementSummary,
    add_file,
    parse_binary_insts,
    parse_text_insts,
)
from saearth.catalog.sources import (
    DAT_FILES,
    IMG_FILES,
    STATIC_SECTIONS,
    SURFINFO,
    IdeDef,
    ImgArchive,
    SourceError,
    parse_ide_lenient,
    read_dat_lines,
    read_surface_names,
    resolve,
)

#: Bump when the index content changes for the same install (new fields, new
#: footprint rules). Together with the rules version it forces a rebuild.
BUILDER_VERSION = 1

Progress = Callable[[float, str], None]


def _no_progress(fraction: float, message: str) -> None:
    del fraction, message


@dataclass(slots=True)
class BuildReport:
    models: int = 0
    with_dff: int = 0
    with_col: int = 0
    placed: int = 0
    duplicate_ids: int = 0
    duplicate_names: int = 0
    skipped_ide_lines: int = 0
    skipped_ipl_lines: int = 0
    dff_errors: list[str] = field(default_factory=list)
    col_errors: list[str] = field(default_factory=list)
    ipl_errors: list[str] = field(default_factory=list)
    names_in_both_imgs: int = 0
    lod_links: int = 0
    lod_links_unresolved: int = 0
    stream_links_checked: int = 0
    stream_links_lod_named: int = 0
    rebuilt: bool = True
    inputs_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "models": self.models,
            "with_dff": self.with_dff,
            "with_col": self.with_col,
            "placed": self.placed,
            "duplicate_ids": self.duplicate_ids,
            "duplicate_names": self.duplicate_names,
            "skipped_ide_lines": self.skipped_ide_lines,
            "skipped_ipl_lines": self.skipped_ipl_lines,
            "dff_errors": self.dff_errors,
            "col_errors": self.col_errors,
            "ipl_errors": self.ipl_errors,
            "names_in_both_imgs": self.names_in_both_imgs,
            "lod_links": self.lod_links,
            "lod_links_unresolved": self.lod_links_unresolved,
            "stream_links_checked": self.stream_links_checked,
            "stream_links_lod_named": self.stream_links_lod_named,
            "rebuilt": self.rebuilt,
            "inputs_hash": self.inputs_hash,
        }


# --- inputs and the rebuild decision ------------------------------------------------


@dataclass(frozen=True, slots=True)
class InputFile:
    relative: str  # forward slashes, as found on disk
    size: int
    sha256: str


def _relative(install: Path, path: Path) -> str:
    return path.relative_to(install).as_posix()


def input_paths(install: Path) -> list[Path]:
    """Every file the build reads, in a fixed order (sorted, de-duplicated)."""
    paths: set[Path] = set()
    for dat in DAT_FILES:
        paths.add(resolve(install, dat))
    for line in read_dat_lines(install):
        path = resolve(install, line.path)
        if path.is_file():
            paths.add(path)
    for img in IMG_FILES:
        path = resolve(install, img)
        if path.is_file():
            paths.add(path)
    surf = resolve(install, SURFINFO)
    if surf.is_file():
        paths.add(surf)
    return sorted(paths, key=lambda p: _relative(install, p).lower())


_HASH_MEMO: contextvars.ContextVar[dict[str, tuple[list[InputFile], str]] | None] = (
    contextvars.ContextVar("saearth_catalog_hash_memo", default=None)
)


@contextlib.contextmanager
def hash_once() -> Iterator[None]:
    """Within this block (one build), the install is hashed once and that answer is
    reused by every ``hash_inputs`` call for the same install folder. Outside it, and
    in the next build, the install is hashed again, so a changed install is still seen
    at the start of every build. Threads started inside the block do not share it
    (they hash as before)."""
    token = _HASH_MEMO.set({})
    try:
        yield
    finally:
        _HASH_MEMO.reset(token)


def hash_inputs(install: Path) -> tuple[list[InputFile], str]:
    """(per-file hashes, combined hash). The combined hash also covers the builder and
    rules versions and the store format, so a code change triggers a rebuild. Inside
    ``hash_once`` the answer for an install folder is computed once."""
    memo = _HASH_MEMO.get()
    if memo is None:
        return _hash_inputs(install)
    key = str(Path(install).resolve())
    if key not in memo:
        memo[key] = _hash_inputs(install)
    files, combined = memo[key]
    return list(files), combined


def _hash_inputs(install: Path) -> tuple[list[InputFile], str]:
    files = []
    for path in input_paths(install):
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(8 << 20):
                digest.update(chunk)
        files.append(InputFile(_relative(install, path), path.stat().st_size, digest.hexdigest()))
    combined = hashlib.sha256()
    combined.update(
        f"format={store.FORMAT_VERSION};builder={BUILDER_VERSION};rules={rules.RULES_VERSION}\n".encode()
    )
    for item in files:
        combined.update(f"{item.relative.lower()}\t{item.size}\t{item.sha256}\n".encode())
    return files, combined.hexdigest()


def needs_rebuild(install: Path, out_dir: Path) -> tuple[bool, str]:
    """(rebuild?, inputs hash). True when there is no readable manifest or index, or the
    manifest's inputs hash differs from the install's current one."""
    _files, current = hash_inputs(install)
    manifest = store.read_manifest(out_dir)
    if manifest is None or not (out_dir / store.INDEX_FILE).is_file():
        return True, current
    return manifest.get("inputs_hash") != current, current


# --- helpers ---------------------------------------------------------------------------


def _r(value: float, places: int = 3) -> float:
    out = round(float(value), places)
    return 0.0 if out == 0 else out


def region_of(ide_path: str) -> tuple[str, str | None]:
    """(region, city style) from an IDE path as written in gta.dat. Region is the
    folder under data/maps (la, sf, vegas, country, generic, interior, leveldes,
    veh_mods), else the file stem (default, txdcut). The city style is la, sf, vegas or
    country when the folder or file name says so (interior files int_LA, int_SF,
    int_veg, int_cont), else None."""
    parts = [p.lower() for p in ide_path.replace("\\", "/").split("/") if p]
    stem = parts[-1].rsplit(".", 1)[0]
    if "maps" in parts and parts.index("maps") + 2 < len(parts):
        region = parts[parts.index("maps") + 1]
    else:
        region = stem
    city: str | None = None
    if region in ("la", "sf", "vegas", "country"):
        city = region
    elif region == "interior":
        city = {"int_la": "la", "int_sf": "sf", "int_veg": "vegas", "int_cont": "country"}.get(stem)
    return region, city


def model_geometry(dff: DffData) -> tuple[NDArray[np.float64], NDArray[np.int32]]:
    """(positions, triangles) of a model's drawn atomics in the model's own frame, as
    the catalogue measures it (damaged states left out)."""
    positions, triangles, _ = _model_geometry(dff)
    return positions, triangles


def _model_geometry(dff: DffData) -> tuple[NDArray[np.float64], NDArray[np.int32], list[int]]:
    """(positions, triangles, geometry indices used); see the module docstring."""
    atomics = list(dff.atomics)
    if atomics:

        def is_dam(index: int) -> bool:
            frame = atomics[index].frame
            name = dff.frames[frame].name.lower() if 0 <= frame < len(dff.frames) else ""
            return name.endswith("_dam")

        keep = [i for i in range(len(atomics)) if not is_dam(i)] or list(range(len(atomics)))
        parts = []
        for i in keep:
            atomic = atomics[i]
            if not 0 <= atomic.geometry < len(dff.geometries):
                continue
            rot, pos = dff.frame_matrix(atomic.frame)
            parts.append((atomic.geometry, rot, pos))
    else:
        parts = [(g, np.eye(3), np.zeros(3)) for g in range(len(dff.geometries))]
    positions = []
    triangles = []
    used = []
    base = 0
    for g, rot, pos in parts:
        geometry = dff.geometries[g]
        p = geometry.positions.astype(np.float64) @ rot + pos
        positions.append(p)
        triangles.append(geometry.triangles + base)
        used.append(g)
        base += len(p)
    if not positions:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int32), []
    return np.vstack(positions), np.vstack(triangles).astype(np.int32), used


def _outline_dict(outline: Outline) -> dict[str, Any]:
    rect = outline.rect
    return {
        "outline": [[_r(x, 2), _r(y, 2)] for x, y in outline.outline],
        "hull_area": _r(outline.hull_area, 2),
        "area": _r(outline.area, 2),
        "fill_hull": _r(outline.fill_hull, 4),
        "fill_rect": _r(outline.fill_rect, 4),
        "rect": {
            "cx": _r(rect.cx),
            "cy": _r(rect.cy),
            "width": _r(rect.width),
            "depth": _r(rect.depth),
            "angle": _r(rect.angle, 2),
        },
        "mask": outline.mask,
    }


def _footprint_dict(fp: Footprint) -> dict[str, Any]:
    return {
        "lot": _outline_dict(fp.lot),
        "structure": _outline_dict(fp.structure) if fp.structure is not None else None,
        "z_min": _r(fp.z_min),
        "z_max": _r(fp.z_max),
        "ground_z": _r(fp.ground_z),
        "ground_from": fp.ground_from,
    }


def _dff_dict(dff: DffData, used: list[int], img: str, entry: str) -> dict[str, Any]:
    geometries = [dff.geometries[g] for g in used] or dff.geometries
    textures: list[str] = []
    seen: set[str] = set()
    materials = 0
    for geometry in geometries:
        materials += len(geometry.materials)
        for _rgba, texture in geometry.materials:
            key = texture.lower()
            if key and key not in seen:
                seen.add(key)
                textures.append(key)
    spheres = [g.sphere for g in geometries]
    sphere = max(spheres, key=lambda s: s[3]) if spheres else (0.0, 0.0, 0.0, 0.0)
    return {
        "img": img,
        "entry": entry,
        "geometries": len(dff.geometries),
        "atomics": len(dff.atomics),
        "vertices": sum(g.vertex_count for g in geometries),
        "triangles": sum(g.triangle_count for g in geometries),
        "sphere": [_r(v) for v in sphere],
        "materials": materials,
        "textures": textures,
        "prelit": any(g.has_prelit for g in geometries),
        "night": any(g.has_night_colours for g in geometries),
        "effects": any(g.has_2dfx for g in geometries),
    }


def _col_dict(summary: ColSummary, img: str, entry: str, surfaces: list[str]) -> dict[str, Any]:
    def name(material: int) -> str:
        return surfaces[material] if material < len(surfaces) else str(material)

    mix = sorted(summary.materials.items(), key=lambda kv: (-kv[1], kv[0]))
    return {
        "img": img,
        "entry": entry,
        "version": summary.version,
        "bbox": [_r(v) for v in (*summary.bounds_min, *summary.bounds_max)],
        "sphere": [_r(v) for v in (*summary.centre, summary.radius)],
        "spheres": summary.spheres,
        "boxes": summary.boxes,
        "faces": summary.faces,
        "shadow_faces": summary.shadow_faces,
        "bounds_only": summary.spheres == 0 and summary.boxes == 0 and summary.faces == 0,
        "surfaces": [[name(m), c] for m, c in mix],
    }


def _placed_dict(stats: PlacementStats | None, names: dict[int, str]) -> dict[str, Any]:
    if stats is None:
        stats = PlacementStats()

    def top(counter: Counter[int]) -> list[str]:
        ordered = sorted(counter.items(), key=lambda kv: (-kv[1], names.get(kv[0], ""), kv[0]))
        return [names.get(k, str(k)) for k, _ in ordered]

    lods = top(stats.lod_partners)
    return {
        "count": stats.count,
        "interior": stats.interior_count,
        "files": len(stats.files),
        "tilted": stats.tilted,
        "tilt_max": _r(stats.tilt_max, 1),
        "z": [_r(stats.z_min, 1), _r(stats.z_max, 1)] if stats.count else None,
        "lod": lods[0] if lods else None,
        "lod_alternatives": lods[1:4],
        "lod_links": sum(stats.lod_partners.values()),
        "lod_of": top(stats.lod_children)[:8],
        "lod_of_count": sum(stats.lod_children.values()),
        "cities": {k: v for k, v in sorted(stats.cities.items())},
    }


# --- the build -------------------------------------------------------------------------


def build_index(install: Path, out_dir: Path, progress: Progress = _no_progress) -> BuildReport:
    """Read the install and write the index and manifest into ``out_dir``."""
    install = Path(install)
    out_dir = Path(out_dir)
    if not resolve(install, "models/gta3.img").is_file():
        raise SourceError(f"{install} does not look like an SA install (no models/gta3.img)")
    report = BuildReport()
    progress(0.0, "hashing inputs")
    files, inputs_hash = hash_inputs(install)
    report.inputs_hash = inputs_hash

    progress(0.05, "reading definition files")
    dat_lines = read_dat_lines(install)
    defs: list[tuple[IdeDef, str]] = []
    txd_parents: dict[str, str] = {}
    for line in dat_lines:
        if line.kind != "ide":
            continue
        path = resolve(install, line.path)
        if not path.is_file():
            continue
        parsed = parse_ide_lenient(path.read_bytes().decode("latin-1"))
        report.skipped_ide_lines += parsed.skipped_lines
        ide_label = _relative(install, path)
        for model in parsed.models:
            if model.section in STATIC_SECTIONS:
                defs.append((model, ide_label))
        for child, parent in parsed.txd_parents:
            txd_parents.setdefault(child.lower(), parent.lower())

    by_id: dict[int, tuple[IdeDef, str]] = {}
    names_seen: set[str] = set()
    for model, label in defs:
        if model.id in by_id:
            report.duplicate_ids += 1
            continue
        if model.name.lower() in names_seen:
            report.duplicate_names += 1
        names_seen.add(model.name.lower())
        by_id[model.id] = (model, label)
    names = {mid: m.name for mid, (m, _label) in by_id.items()}
    surfaces = read_surface_names(install)

    archives: list[tuple[str, ImgArchive]] = []
    try:
        for img in IMG_FILES:
            path = resolve(install, img)
            if path.is_file():
                archives.append((path.name.lower(), ImgArchive(path)))
        return _build_with_archives(
            install,
            out_dir,
            progress,
            report,
            files,
            dat_lines,
            by_id,
            names,
            txd_parents,
            surfaces,
            archives,
        )
    finally:
        for _name, archive in archives:
            archive.close()


def _build_with_archives(
    install: Path,
    out_dir: Path,
    progress: Progress,
    report: BuildReport,
    files: list[InputFile],
    dat_lines: list[Any],
    by_id: dict[int, tuple[IdeDef, str]],
    names: dict[int, str],
    txd_parents: dict[str, str],
    surfaces: list[str],
    archives: list[tuple[str, ImgArchive]],
) -> BuildReport:
    # Where each file lives. First archive in IMG_FILES order wins for lookups.
    locations: dict[str, list[str]] = {}
    for img_name, archive in archives:
        for entry in archive.entries:
            locations.setdefault(entry.name.lower(), []).append(img_name)
    report.names_in_both_imgs = sum(
        1 for key, where in locations.items() if len(set(where)) > 1 and "." in key
    )

    progress(0.1, "reading collision archives")
    collisions: dict[str, tuple[ColSummary, str, str]] = {}
    for img_name, archive in archives:
        for entry in archive.iter_extension("col"):
            try:
                models = read_col_archive(archive.read(entry))
            except (ColError, ValueError) as exc:
                report.col_errors.append(f"{img_name}/{entry.name}: {exc}")
                continue
            for col_model in models:
                collisions.setdefault(col_model.name.lower(), (col_model, img_name, entry.name))

    progress(0.15, "reading placements")
    placements = PlacementSummary()
    text_ipls: dict[str, list[Any]] = {}
    for line in dat_lines:
        if line.kind != "ipl":
            continue
        path = resolve(install, line.path)
        if not path.is_file() or path.suffix.lower() != ".ipl":
            continue
        insts, skipped = parse_text_insts(path.read_bytes().decode("latin-1"))
        report.skipped_ipl_lines += skipped
        text_ipls[path.stem.lower()] = insts
        add_file(placements, _relative(install, path), insts, insts, names, is_stream=False)
    for img_name, archive in archives:
        for entry in sorted(archive.iter_extension("ipl"), key=lambda e: e.name.lower()):
            try:
                insts = parse_binary_insts(archive.read(entry))
            except ValueError as exc:
                report.ipl_errors.append(f"{img_name}/{entry.name}: {exc}")
                continue
            stem = entry.name.lower().rsplit(".", 1)[0]
            parent = stem.split("_stream")[0] if "_stream" in stem else None
            targets = text_ipls.get(parent) if parent is not None else None
            label = f"{img_name}/{entry.name.lower()}"
            add_file(placements, label, insts, targets, names, is_stream=parent is not None)
    report.lod_links = placements.lod_links
    report.lod_links_unresolved = placements.lod_links_unresolved
    report.stream_links_checked = placements.stream_links_checked
    report.stream_links_lod_named = placements.stream_links_lod_named

    progress(0.2, "reading models")
    records: list[dict[str, Any]] = []
    ids = sorted(by_id)
    lookup = {name: archive for name, archive in archives}
    for n, model_id in enumerate(ids):
        if n % 500 == 0:
            progress(0.2 + 0.7 * n / max(1, len(ids)), f"models {n} / {len(ids)}")
        model, ide_label = by_id[model_id]
        key = model.name.lower()
        region, city = region_of(ide_label)
        record: dict[str, Any] = {
            "id": model.id,
            "name": model.name,
            "ide": ide_label,
            "region": region,
            "city": city,
            "section": model.section,
            "txd": model.txd.lower(),
            "draw_distance": _r(model.draw_distance, 2),
            "flags": model.flags,
            "time": [model.time_on, model.time_off] if model.time_on is not None else None,
            "anim": model.anim,
            "dff": None,
            "col": None,
            "footprint": None,
        }
        txd_where = locations.get(record["txd"] + ".txd")
        record["txd_entry"] = (
            {"img": txd_where[0], "entry": record["txd"] + ".txd"} if txd_where else None
        )
        chain: list[str] = []
        parent = txd_parents.get(record["txd"])
        while parent is not None and parent not in chain and len(chain) < 8:
            chain.append(parent)
            parent = txd_parents.get(parent)
        parents_out: list[dict[str, Any]] = []
        for name in chain:
            where = locations.get(name + ".txd")
            parents_out.append(
                {"name": name, "img": where[0] if where else None, "entry": name + ".txd"}
            )
        record["txd_parents"] = parents_out

        dff_where = locations.get(key + ".dff")
        if dff_where:
            img_name = dff_where[0]
            archive = lookup[img_name]
            entry = archive.by_name[key + ".dff"]
            try:
                dff = read_dff(archive.read(entry))
                positions, triangles, used = _model_geometry(dff)
                record["dff"] = _dff_dict(dff, used, img_name, entry.name)
                record["dff"]["in_imgs"] = sorted(set(dff_where))
                if len(positions):
                    lo = positions.min(axis=0)
                    hi = positions.max(axis=0)
                    record["dff"]["bbox"] = [_r(v) for v in (*lo, *hi)]
                    record["footprint"] = _footprint_dict(compute_footprint(positions, triangles))
                else:
                    record["dff"]["bbox"] = None
                report.with_dff += 1
            except (DffError, ValueError, IndexError) as exc:
                report.dff_errors.append(f"{img_name}/{entry.name}: {exc}")

        col = collisions.get(key)
        if col is not None:
            record["col"] = _col_dict(col[0], col[1], col[2], surfaces)
            report.with_col += 1
        stats = placements.stats.get(model_id)
        record["placed"] = _placed_dict(stats, names)
        if stats is not None and stats.count:
            report.placed += 1
        records.append(record)

    progress(0.9, "classifying")
    rules.classify_all(records)
    report.models = len(records)

    progress(0.95, "writing the index")
    store.write_index(
        out_dir,
        records,
        surfaces=surfaces,
        manifest={
            "inputs_hash": report.inputs_hash,
            "inputs": [{"path": f.relative, "size": f.size, "sha256": f.sha256} for f in files],
            "builder_version": BUILDER_VERSION,
            "rules_version": rules.RULES_VERSION,
            "report": {k: v for k, v in report.to_dict().items() if k != "rebuilt"},
        },
    )
    progress(1.0, f"catalogue built: {len(records)} models")
    return report


def ensure_index(
    install: Path, out_dir: Path, progress: Progress = _no_progress, force: bool = False
) -> BuildReport:
    """Build only when the inputs, the builder or the rules changed (or ``force``)."""
    if not force:
        progress(0.0, "checking whether the catalogue is current")
        stale, current = needs_rebuild(install, out_dir)
        if not stale:
            manifest = store.read_manifest(out_dir) or {}
            report = BuildReport(rebuilt=False, inputs_hash=current)
            saved = manifest.get("report", {})
            for key, value in saved.items():
                if hasattr(report, key) and key != "rebuilt":
                    setattr(report, key, value)
            progress(1.0, "catalogue is current")
            return report
    return build_index(install, out_dir, progress)
