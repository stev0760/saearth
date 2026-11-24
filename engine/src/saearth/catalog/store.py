"""On-disk format of the catalogue (in the library's ``catalog/`` folder, never the repo).

Two files:

``index.json.gz``
    gzip (level 9, header mtime 0, no file name, OS byte 255) of UTF-8 JSON, keys
    sorted, compact separators, floats rounded at write time. The decoded JSON is the
    same on every platform for the same install; the compressed bytes are identical for
    the same zlib version (the deflate stream may differ between zlib versions)::

        {"format": "saearth-catalog", "format_version": 1,
         "builder_version": N, "rules_version": N,
         "surfaces": ["DEFAULT", "TARMAC", ...],      # collision surface names by id
         "models": [ {record}, ... ]}                 # sorted by model id

    One record per static model definition (IDE sections objs, tobj, anim). Fields:

    - ``id``, ``name``, ``ide`` (path inside the install), ``region`` (la, sf, vegas,
      country, generic, interior, leveldes, veh_mods, default, ...), ``city`` (la, sf,
      vegas, country or null), ``section``, ``txd``, ``draw_distance``, ``flags``,
      ``time`` ([on, off] hours for tobj, else null), ``anim`` (anim file or null).
    - ``txd_entry``: {img, entry} of the texture archive, or null when missing;
      ``txd_parents``: parent texture archives from ``txdp`` lines, nearest first, as
      {name, img (null when missing), entry}.
    - ``dff``: null when the model file is missing, else {img, entry, in_imgs,
      geometries, atomics, vertices, triangles, bbox [x0, y0, z0, x1, y1, z1], sphere
      [x, y, z, r] (as stored in the file), materials, textures (lower-case, first-use
      order), prelit, night (night vertex colours), effects (2dfx)}.
    - ``col``: null when no collision model has this name, else {img, entry (the .col
      archive holding it), version, bbox, sphere, spheres, boxes, faces, shadow_faces,
      bounds_only, surfaces [[name, count], ...] most used first}.
    - ``placed``: {count, interior, files, tilted, tilt_max (degrees), z [min, max] of
      the placement positions or null, lod (most common LOD partner name or null),
      lod_alternatives, lod_links, lod_of (up to 8 models that use this one as their
      LOD), lod_of_count}.
    - ``footprint``: null without geometry, else {lot, structure, z_min, z_max,
      ground_z, ground_from}; ``lot`` and ``structure`` are {outline [[x, y], ...],
      hull_area, area, fill_hull, fill_rect, rect {cx, cy, width, depth, angle}, mask}
      (structure may be null). Definitions in ``footprint.py``.
    - ``auto``: the automatic classification {kind, subtype, attrs, confidence,
      reasons} from ``rules.py``.

``manifest.json``
    Plain JSON, keys sorted, indented: {format, format_version, builder_version,
    rules_version, inputs_hash, inputs [{path, size, sha256}], models, report}. No
    timestamps or timings, so it is deterministic too. The index is rebuilt when
    ``inputs_hash`` (which also covers the three versions) differs from the install's.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

FORMAT = "saearth-catalog"
FORMAT_VERSION = 1
INDEX_FILE = "index.json.gz"
MANIFEST_FILE = "manifest.json"


class CatalogFormatError(ValueError):
    pass


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def encode_index(
    records: list[dict[str, Any]], surfaces: list[str], versions: dict[str, int]
) -> bytes:
    document = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "builder_version": versions["builder_version"],
        "rules_version": versions["rules_version"],
        "surfaces": surfaces,
        "models": sorted(records, key=lambda r: int(r["id"])),
    }
    text = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    data = bytearray(gzip.compress(text.encode("utf-8"), compresslevel=9, mtime=0))
    data[9] = 0xFF  # gzip "OS" byte: zlib stamps the build platform; 255 = unknown
    return bytes(data)


def write_index(
    out_dir: Path,
    records: list[dict[str, Any]],
    *,
    surfaces: list[str],
    manifest: dict[str, Any],
) -> None:
    """Write index then manifest (the manifest last, so a crash leaves no manifest
    that vouches for a half-written index)."""
    versions = {
        "builder_version": int(manifest["builder_version"]),
        "rules_version": int(manifest["rules_version"]),
    }
    _atomic_write(out_dir / INDEX_FILE, encode_index(records, surfaces, versions))
    full = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "models": len(records),
        **manifest,
    }
    text = json.dumps(full, sort_keys=True, indent=1, ensure_ascii=True) + "\n"
    _atomic_write(out_dir / MANIFEST_FILE, text.encode("utf-8"))


def read_manifest(out_dir: Path) -> dict[str, Any] | None:
    path = Path(out_dir) / MANIFEST_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        return None
    if data.get("format_version") != FORMAT_VERSION:
        return None
    return data


def read_index(out_dir: Path) -> dict[str, Any]:
    path = Path(out_dir) / INDEX_FILE
    try:
        raw = gzip.decompress(path.read_bytes())
    except OSError as exc:
        raise CatalogFormatError(f"cannot read the catalogue index {path}: {exc}") from exc
    document = json.loads(raw)
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise CatalogFormatError(f"{path} is not a catalogue index")
    if document.get("format_version") != FORMAT_VERSION:
        raise CatalogFormatError(
            f"{path} has format version {document.get('format_version')}, "
            f"this engine reads {FORMAT_VERSION}; rebuild the catalogue"
        )
    return document
