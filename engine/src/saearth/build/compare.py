"""Comparing two builds file by file: the gate for rebuilding only what an edit touches
(an incremental build must equal a full build of the same inputs, decision 0018).

A side is a built folder (every file is hashed now) or a build manifest
(``manifest.json``: the sizes and SHA-256 it lists). Only reads.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from saearth.build.manifest import files_hash, output_files, read_manifest


class CompareError(ValueError):
    """A side is neither a folder nor a readable manifest."""


def side_files(path: Path) -> tuple[dict[str, list[Any]], str]:
    """(relative path -> [size, SHA-256], what it was: "folder" or "manifest")."""
    if path.is_dir():
        return output_files(path), "folder"
    if path.is_file():
        doc = read_manifest(path)
        files = doc.get("files") if doc is not None else None
        if isinstance(files, dict):
            try:
                return {str(k): [int(v[0]), str(v[1])] for k, v in files.items()}, "manifest"
            except (TypeError, ValueError, IndexError) as exc:
                raise CompareError(f"{path} does not list files as a build manifest") from exc
        raise CompareError(f"{path} is not a build manifest")
    raise CompareError(f"{path} does not exist")


def compare_files(
    a: Mapping[str, list[Any]], b: Mapping[str, list[Any]], limit: int = 200
) -> dict[str, Any]:
    """Files only in one side, files that differ (sizes and hashes), and whether the two
    are equal. Each list is sorted and holds at most ``limit`` entries; the counts are
    always whole."""
    only_a = sorted(set(a) - set(b))
    only_b = sorted(set(b) - set(a))
    differ = [
        {
            "path": rel,
            "a_size": a[rel][0],
            "a_sha256": a[rel][1],
            "b_size": b[rel][0],
            "b_sha256": b[rel][1],
        }
        for rel in sorted(set(a) & set(b))
        if list(a[rel]) != list(b[rel])
    ]
    return {
        "equal": not only_a and not only_b and not differ,
        "a": _summary(a),
        "b": _summary(b),
        "only_in_a_count": len(only_a),
        "only_in_b_count": len(only_b),
        "differ_count": len(differ),
        "only_in_a": only_a[:limit],
        "only_in_b": only_b[:limit],
        "differ": differ[:limit],
    }


def _summary(files: Mapping[str, list[Any]]) -> dict[str, Any]:
    return {
        "files": len(files),
        "bytes": sum(int(v[0]) for v in files.values()),
        "output_sha256": files_hash(files),
    }


def compare_paths(a: Path, b: Path, limit: int = 200) -> dict[str, Any]:
    files_a, kind_a = side_files(a)
    files_b, kind_b = side_files(b)
    out = compare_files(files_a, files_b, limit)
    out["a"]["kind"] = kind_a
    out["b"]["kind"] = kind_b
    return out
