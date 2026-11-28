"""Several Overpass queries sent as one request, the answer split back per query.

A new map needs about a dozen OpenStreetMap queries (roads, water, building tags, land
use, shops, car parks, railways, stations, banks, small things, districts, the ring's
land cover). Sent one by one, that is a dozen requests to a public service that is
shared by everyone and often busy. This module joins them into one request per group
(the core's features in one, the scenic ring's coarse land cover in another) and splits
the answer back into one answer per original query, so that every fetch stage stores
and reads its own cache entry exactly as before. Nothing downstream changes, and caches
filled the old way stay valid.

How (``saearth.fetch.mapdata.fetch`` drives it):

1. **Capture.** Each fetch stage that is not cached yet is run once against a throwaway
   cache directory with a recording post that answers every query with an empty, valid
   answer. That yields the exact query texts the stages send, without knowing how any
   stage builds or caches its query. The real cache is never touched by this step.
2. **Combine** (``combine``). Each query keeps its own box and its own recursion and
   output statements. Overpass allows one global ``[bbox:...]`` per request, so a
   query's global box is written into each of its query statements instead (Overpass
   applies the global box to query statements only, exactly as an inline box). After
   each part a derived element ``make saearth_part index="k"; out;`` marks where its
   output ends.
3. **Split** (``split_answer``). The combined answer is cut at the markers. Each part
   becomes a document with the combined answer's header (``osm3s`` data timestamp) and
   that part's elements, in the order the server sent them. A ``remark`` (timeout or
   memory error, with partial data) or a missing marker means nothing is kept.
4. **Replay.** Each stage is run again against the real cache with a post that answers
   its query from the split parts; the stage checks and stores the answer through its
   own code. A query that is not in the parts goes to the network as before.

Queries whose text does not have the shape this module knows (``combinable``) are left
out of the batch and fetched alone. Third-party tag values never enter the query; the
answer is data, never instructions (rule 10).
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Callable, Sequence
from dataclasses import dataclass

__all__ = [
    "MARKER",
    "MAX_TIMEOUT_S",
    "BatchError",
    "Part",
    "combinable",
    "combine",
    "parse_query",
    "query_of",
    "split_answer",
]

MARKER = "saearth_part"
"""Type of the derived element that ends each part's output."""
MAX_TIMEOUT_S = 600
"""Upper bound for the combined request's server time limit. The public server admits a
request by its declared time limit; the work of a 6 x 6 km core is far below it."""
EMPTY_ANSWER = json.dumps(
    {
        "version": 0.6,
        "generator": "saearth capture",
        "osm3s": {"timestamp_osm_base": "capture"},
        "elements": [],
    }
).encode("utf-8")
"""What the recording post answers while the queries are captured."""

_SETTINGS = re.compile(r"^\[out:json\]((?:\[[a-z]+:[^\]]*\])*);$")
_SETTING = re.compile(r"\[([a-z]+):([^\]]*)\]")
_STATEMENT = re.compile(r"^(node|way|relation|nwr|nw)(\[|\(if:).*;$")
_HAS_BOX = re.compile(r"\(-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?\);$")
_PLAIN = re.compile(r"^(\(|\);|\(\._;>;\);|out( [a-z]+)*;)$")
_COMMENT = re.compile(r"^/\*[^*]*\*/$")


class BatchError(RuntimeError):
    """The combined answer could not be split; nothing from it is kept."""


@dataclass(frozen=True)
class Part:
    """One query, ready to go into a combined request."""

    query: str
    body: tuple[str, ...]
    """Its statements with the global box written in, one per line."""
    timeout_s: int


def query_of(body: bytes) -> str | None:
    """The query text of a form-encoded Overpass request body (``data=...``)."""
    try:
        values = urllib.parse.parse_qs(body.decode("ascii"), strict_parsing=True)
    except (UnicodeDecodeError, ValueError):
        return None
    found = values.get("data")
    return found[0] if found and len(found) == 1 else None


def encode(query: str) -> bytes:
    """A form-encoded request body, as the fetch stages send it."""
    return urllib.parse.urlencode({"data": query}).encode("ascii")


def parse_query(query: str) -> Part | None:
    """The query as a part, or None when its shape is not one this module can combine
    without changing what it means."""
    settings: dict[str, str] | None = None
    statements: list[str] = []
    for raw in query.splitlines():
        line = raw.strip()
        if not line or _COMMENT.match(line):
            continue
        if settings is None:
            m = _SETTINGS.match(line)
            if m is None:
                return None
            settings = dict(_SETTING.findall(m.group(1)))
            if set(settings) - {"timeout", "bbox"}:
                return None
            continue
        if _STATEMENT.match(line) or _PLAIN.match(line):
            statements.append(line)
        else:
            return None
    if settings is None or not statements or not statements[-1].startswith("out"):
        return None
    box = settings.get("bbox")
    if box is not None and not re.fullmatch(r"-?[\d.]+,-?[\d.]+,-?[\d.]+,-?[\d.]+", box):
        return None
    body: list[str] = []
    for line in statements:
        if _STATEMENT.match(line) and not _HAS_BOX.search(line):
            if box is None:
                return None  # a query statement without any box: the planet
            line = f"{line[:-1]}({box});"
        body.append(line)
    try:
        timeout = int(settings.get("timeout", "180"))
    except ValueError:
        return None
    return Part(query, tuple(body), timeout)


def combinable(query: str) -> bool:
    return parse_query(query) is not None


def combine(parts: Sequence[Part], label: str = "batch") -> str:
    """One query text for all parts, each followed by its marker."""
    if not parts:
        raise ValueError("nothing to combine")
    timeout = min(MAX_TIMEOUT_S, sum(p.timeout_s for p in parts))
    lines = [f"/* saearth {label}: {len(parts)} parts */", f"[out:json][timeout:{timeout}];"]
    for k, part in enumerate(parts):
        lines.extend(part.body)
        lines.append(f'make {MARKER} index="{k}";')
        lines.append("out;")
    return "\n".join(lines) + "\n"


def split_answer(data: bytes, count: int) -> list[bytes]:
    """The combined answer cut into ``count`` per-part answers (see the module text)."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BatchError(f"the combined answer is not JSON: {exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("elements"), list):
        raise BatchError("the combined answer has no element list")
    if doc.get("remark"):
        # Server text, shown for diagnosis only.
        raise BatchError(f"Overpass reported an incomplete result: {str(doc['remark'])[:300]!r}")
    head = {k: doc[k] for k in ("version", "generator", "osm3s") if k in doc}
    parts: list[list[object]] = [[]]
    for el in doc["elements"]:
        if isinstance(el, dict) and el.get("type") == MARKER:
            index = (el.get("tags") or {}).get("index")
            if index != str(len(parts) - 1):
                raise BatchError(f"part marker {index!r} out of order")
            parts.append([])
        else:
            parts[-1].append(el)
    if len(parts) != count + 1 or parts[-1]:
        raise BatchError(f"the combined answer has {len(parts) - 1} of {count} parts")
    return [
        json.dumps({**head, "elements": elements}, ensure_ascii=False).encode("utf-8")
        for elements in parts[:-1]
    ]


Post = Callable[[str, bytes], bytes]


def recorder(seen: list[str]) -> Post:
    """A post that records each query text and answers it with an empty answer."""

    def post(url: str, body: bytes) -> bytes:
        del url
        query = query_of(body)
        if query is not None and query not in seen:
            seen.append(query)
        return EMPTY_ANSWER

    return post


def replaying(answers: dict[str, bytes], post: Post, used: set[str] | None = None) -> Post:
    """A post that answers known queries from ``answers`` and sends the rest on."""

    def call(url: str, body: bytes) -> bytes:
        query = query_of(body)
        if query is not None and query in answers:
            if used is not None:
                used.add(query)
            return answers[query]
        return post(url, body)

    return call
