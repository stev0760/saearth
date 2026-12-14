"""Digests of a build's state by content, for the reuse audit (``SAEARTH_REUSE_AUDIT``):
the state a build took from a stored cut is compared with the state a fresh run of the
same stages makes, name by name.

A digest follows what an object holds, not how it is kept: arrays by dtype, shape and
bytes; lists and tuples in order; dicts and sets in any order (a set of strings is
ordered by the per-process string hash, so the order of a stored state and of a fresh
one differ); paths in the build's output folder or a root by their tag and relative
path; other objects by what they pickle as (``__reduce_ex__``). A duration in a text
("12.3 s", the stages' notes time themselves) counts as any duration, as in the build
log (``runner._without_durations``); the output files are compared in full anyway. An
object met twice has the same digest both times; a cycle is marked, not followed.

``shared_arrays`` lists arrays of the state that are views of each other: pickling keeps
an object that is referenced twice as one object, but a view becomes an array of its
own, so a write through one after a stored cut would no longer reach the other.
"""

from __future__ import annotations

import enum
import hashlib
import os
import re
import struct
import sys
import types
from collections.abc import Iterable, Mapping
from pathlib import PurePath
from typing import Any

import numpy as np

_ATOM_LIMIT = 64
_DURATION = re.compile(r"\b\d+(\.\d+)? s\b")


class _Walker:
    def __init__(self, places: Iterable[tuple[str, str]]) -> None:
        self.places = [(tag, os.path.normcase(base).rstrip("\\/")) for tag, base in places]
        self.done: dict[int, bytes] = {}
        self.active: set[int] = set()
        self.keep: list[Any] = []  # holds every walked object, so no id is reused
        self.arrays: list[tuple[str, np.ndarray[Any, Any]]] = []
        self.where = ""

    def of(self, obj: Any) -> bytes:
        t = type(obj)
        if obj is None or t is bool or t is int:
            return b"i" + repr(obj).encode()
        if t is float:
            return b"f" + struct.pack("<d", obj)
        if t is str:
            if " s" in obj:
                obj = _DURATION.sub("- s", obj)
            raw = obj.encode("utf-8", "surrogatepass")
            return b"s" + (raw if len(raw) <= _ATOM_LIMIT else hashlib.sha256(raw).digest())
        if t is bytes:
            return b"b" + (obj if len(obj) <= _ATOM_LIMIT else hashlib.sha256(obj).digest())
        key = id(obj)
        found = self.done.get(key)
        if found is not None:
            return found
        if key in self.active:
            return b"cycle:" + _name(t).encode()
        self.active.add(key)
        self.keep.append(obj)
        try:
            h = hashlib.sha256()
            self._compound(obj, h)
            out = h.digest()
        finally:
            self.active.discard(key)
        self.done[key] = out
        return out

    def _compound(self, obj: Any, h: Any) -> None:
        t = type(obj)
        h.update(_name(t).encode() + b"\0")
        if isinstance(obj, np.ndarray):
            self.arrays.append((self.where, obj))
            h.update(obj.dtype.str.encode() + repr(obj.shape).encode())
            if obj.dtype.hasobject:
                for item in obj.ravel(order="C"):
                    h.update(self.of(item))
            else:
                h.update(np.ascontiguousarray(obj).data)
            return
        if isinstance(obj, np.generic):
            h.update(obj.dtype.str.encode() + obj.tobytes())
            return
        if isinstance(obj, PurePath):
            h.update(self._path(obj).encode())
            return
        if isinstance(obj, (list, tuple)):
            for item in obj:
                h.update(self.of(item))
            h.update(b"\1" + str(len(obj)).encode())
            self._fields(obj, h)
            return
        if isinstance(obj, dict):
            pairs = sorted(self.of(k) + self.of(v) for k, v in obj.items())
            for pair in pairs:
                h.update(pair)
            self._fields(obj, h)
            return
        if isinstance(obj, (set, frozenset)):
            for item in sorted(self.of(x) for x in obj):
                h.update(item)
            return
        if isinstance(obj, bytearray | memoryview):
            h.update(bytes(obj))
            return
        if isinstance(obj, enum.Enum):
            h.update(repr(obj.value).encode() + obj.name.encode())
            return
        if isinstance(
            obj, type | types.FunctionType | types.BuiltinFunctionType | types.ModuleType
        ):
            h.update(_qualified(obj).encode())
            return
        if isinstance(obj, complex):
            h.update(struct.pack("<dd", obj.real, obj.imag))
            return
        try:
            reduced = obj.__reduce_ex__(4)
        except Exception:  # not picklable by reduce: what pickle writes, else the type
            h.update(_pickled(obj))
            return
        if isinstance(reduced, str):
            h.update(reduced.encode())
            return
        parts = list(reduced) + [None] * (6 - len(reduced))
        func, args, state, items, pairs = parts[:5]
        h.update(_qualified(func).encode())
        if args:
            # copyreg.__newobj__ takes the class first: its name is already hashed.
            h.update(self.of(tuple(a for a in args if not isinstance(a, type))))
        if state is not None:
            h.update(b"\2" + self.of(state))
        if items is not None:
            h.update(b"\3" + self.of(list(items)))
        if pairs is not None:
            h.update(b"\4" + self.of(dict(pairs)))

    def _fields(self, obj: Any, h: Any) -> None:
        """The attributes of a subclass of a list, tuple or dict (a named tuple has none
        beyond its items)."""
        extra = getattr(obj, "__dict__", None)
        if extra:
            h.update(b"\5" + self.of(dict(extra)))

    def _path(self, path: PurePath) -> str:
        if not path.is_absolute():
            return "rel:" + path.as_posix()
        text = os.path.abspath(path)  # noqa: PTH100 (normalises, does not follow links)
        folded = os.path.normcase(text)
        for tag, base in self.places:
            if folded == base or folded.startswith(base + os.sep):
                return f"{tag}:" + PurePath(text[len(base) :].lstrip("\\/")).as_posix()
        return "abs:" + PurePath(text).as_posix()


def _name(t: type) -> str:
    return f"{t.__module__}.{t.__qualname__}"


def _qualified(obj: Any) -> str:
    if obj is None:
        return "None"
    module = getattr(obj, "__module__", None) or ""
    name = getattr(obj, "__qualname__", None) or getattr(obj, "__name__", None) or repr(obj)
    return f"{module}.{name}"


def _pickled(obj: Any) -> bytes:
    import pickle

    try:
        return hashlib.sha256(pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)).digest()
    except Exception:
        return _name(type(obj)).encode()


def digests(
    state: Mapping[str, Any], places: Iterable[tuple[str, str]]
) -> tuple[dict[str, str], list[str]]:
    """(name -> hex digest of its value, the arrays that are views of each other in
    words: ``shared_arrays``). ``places``: (tag, folder) of the output folder and the
    roots (``StageStore.places``)."""
    walker = _Walker(places)
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, 20000))
    try:
        out = {}
        for name in sorted(state):
            walker.where = name
            out[name] = walker.of(state[name]).hex()
    finally:
        sys.setrecursionlimit(limit)
    return out, shared_arrays(walker.arrays)


def shared_arrays(arrays: list[tuple[str, np.ndarray[Any, Any]]]) -> list[str]:
    """Groups of distinct arrays over the same memory (a view and its base, or two
    views), each as "name shape, name shape"."""
    groups: dict[int, dict[int, tuple[str, np.ndarray[Any, Any]]]] = {}
    for where, arr in arrays:
        root: Any = arr
        while isinstance(root, np.ndarray) and root.base is not None:
            root = root.base
        groups.setdefault(id(root), {})[id(arr)] = (where, arr)
    out = []
    for members in groups.values():
        if len(members) > 1:
            out.append(", ".join(f"{w} {a.shape}" for w, a in members.values()))
    return sorted(out)


def differing(a: Mapping[str, str], b: Mapping[str, str]) -> list[str]:
    """The names whose digests differ, or that only one side has."""
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
