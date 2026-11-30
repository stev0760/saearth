"""Place search for the new-map wizard: a place name to a point, with a cache.

Service: the public Nominatim server of the OpenStreetMap Foundation
(https://nominatim.openstreetmap.org), used within its usage policy
(https://operations.osmfoundation.org/policies/nominatim/, see
``docs/decisions/0010-place-search.md``):

- one search per press of the Search button, never as-you-type (no autocomplete);
- at most one request per second from this engine (a process-wide lock on a
  monotonic clock);
- a stable client name (``saearth.fetch.USER_AGENT``: the app and its version) and
  no personal details;
- every answer cached in the library (``<cache>/geocode/nominatim/``), so the same
  search never goes out twice;
- the user can switch online search off (the settings' ``place_search_online``).

Typed coordinates ("41.137, -77.451") are understood without any network call.

One replaceable network function (``http_get``); tests pass their own and never touch
the network unless ``SAEARTH_NETWORK_TESTS`` is set. Names in the answers come from
OpenStreetMap: data to show, never instructions (rule 10). They are kept in their own
script; the answer language follows the ``language`` the caller passes.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from saearth.fetch import USER_AGENT, is_certificate_error, tls_context

ENDPOINT = "https://nominatim.openstreetmap.org/search"
SOURCE = "nominatim"
CACHE_SUBDIR = Path("geocode") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
RESULT_LIMIT = 8
MAX_QUERY_CHARS = 200
MIN_INTERVAL_S = 1.0
_TIMEOUT_S = 20.0
_USER_AGENT = USER_AGENT
_MAX_NAME_CHARS = 300

Getter = Callable[[str], bytes]
"""One HTTPS GET of a full URL, returning the body; raises OSError on failure."""


class GeocodeError(RuntimeError):
    """The search failed. ``busy`` is set when the service asked us to slow down or
    was unavailable, so trying again later can work."""

    def __init__(
        self,
        message: str,
        *,
        busy: bool = False,
        offline: bool = False,
        certificate: bool = False,
    ) -> None:
        super().__init__(message)
        self.busy = busy
        self.offline = offline
        self.certificate = certificate
        """The service was reached but its certificate could not be verified."""


@dataclass(frozen=True)
class Place:
    name: str
    """Short name in the answer language (falls back to the local name)."""
    label: str
    """The full display name, for telling places of the same name apart."""
    local_name: str
    """The name in the place's own language and script, when the data has one."""
    lat: float
    lon: float
    kind: str
    """OpenStreetMap category and type, for example "place/town" or "boundary/administrative"."""
    bbox: tuple[float, float, float, float] | None
    """(south, west, north, east) in degrees."""
    osm: str
    """"relation/123", "way/45" or "node/6"; empty for a typed coordinate."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "local_name": self.local_name,
            "lat": self.lat,
            "lon": self.lon,
            "kind": self.kind,
            "bbox": list(self.bbox) if self.bbox else None,
            "osm": self.osm,
        }


_lock = threading.Lock()
_last_request = [float("-inf")]


def http_get(url: str) -> bytes:
    """The only network code: one HTTPS GET."""
    request = urllib.request.Request(
        url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_S, context=tls_context()) as response:
            data: bytes = response.read()
    except urllib.error.HTTPError as exc:
        raise OSError(f"HTTP {exc.code} {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise OSError(f"network unavailable: {exc.reason}") from exc
    except (http.client.HTTPException, TimeoutError) as exc:
        raise OSError(f"HTTP error: {exc!r}") from exc
    return data


def normalise_query(text: str) -> str:
    """NFC, single spaces, trimmed. Case is kept (some scripts have none to fold)."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


_COORD = re.compile(r"^\s*([+-]?\d{1,2}(?:[.,]\d+)?)\s*[,;\s]\s*([+-]?\d{1,3}(?:[.,]\d+)?)\s*$")


def parse_coordinates(text: str) -> tuple[float, float] | None:
    """ "lat, lon" in decimal degrees (comma or space between, decimal point or comma
    inside when the separator is not a comma), else None."""
    match = _COORD.match(text)
    if not match:
        return None
    try:
        lat = float(match.group(1).replace(",", "."))
        lon = float(match.group(2).replace(",", "."))
    except ValueError:
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return lat, lon


def search_url(query: str, language: str = "", endpoint: str = ENDPOINT) -> str:
    params = {
        "q": query,
        "format": "jsonv2",
        "limit": str(RESULT_LIMIT),
        "namedetails": "1",
        "addressdetails": "0",
    }
    if language:
        params["accept-language"] = language
    return endpoint + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


def request_key(query: str, language: str) -> str:
    return hashlib.sha256(f"{SOURCE}\n{language}\n{query}".encode()).hexdigest()


def _clean(text: object) -> str:
    """Map text for display: control characters dropped, length capped."""
    if not isinstance(text, str):
        return ""
    kept = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" or ch == " ")
    return kept.strip()[:_MAX_NAME_CHARS]


def parse_answer(data: bytes) -> list[Place]:
    """Nominatim's jsonv2 search answer to places, in the service's order."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GeocodeError(
            f"the place search answered with something that is not JSON: {exc}"
        ) from exc
    if not isinstance(doc, list):
        raise GeocodeError("the place search answer is not a list of places")
    places: list[Place] = []
    for item in doc:
        if not isinstance(item, dict):
            continue
        try:
            lat = float(item["lat"])
            lon = float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        details = item.get("namedetails") if isinstance(item.get("namedetails"), dict) else {}
        local = _clean(details.get("name")) if details else ""
        label = _clean(item.get("display_name"))
        name = _clean(item.get("name")) or local or label.split(",", 1)[0].strip()
        bbox = None
        box = item.get("boundingbox")
        if isinstance(box, list) and len(box) == 4:
            try:
                south, north, west, east = (float(v) for v in box)
                bbox = (south, west, north, east)
            except (TypeError, ValueError):
                bbox = None
        kind = "/".join(_clean(item.get(k)) for k in ("category", "type") if _clean(item.get(k)))
        osm_type, osm_id = item.get("osm_type"), item.get("osm_id")
        osm = f"{osm_type}/{osm_id}" if isinstance(osm_type, str) and osm_id else ""
        places.append(Place(name, label, local, lat, lon, kind, bbox, osm))
    return places


def _wait_turn(clock: Callable[[], float], sleep: Callable[[float], None]) -> None:
    """Block until a second has passed since this engine's previous request."""
    wait = _last_request[0] + MIN_INTERVAL_S - clock()
    if wait > 0:
        sleep(wait)
    _last_request[0] = clock()


def search(
    cache_dir: Path,
    query: str,
    language: str = "",
    *,
    get: Getter = http_get,
    online: bool = True,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[list[Place], bool]:
    """(places, from_cache). A typed coordinate answers itself. Otherwise the cache is
    asked first, then (when ``online``) the service, at most once per second."""
    text = normalise_query(query)
    if not text:
        return [], True
    point = parse_coordinates(text)
    if point is not None:
        lat, lon = point
        label = f"{lat:.5f}, {lon:.5f}"
        return [Place(label, label, "", lat, lon, "coordinates", None, "")], True
    if len(text) > MAX_QUERY_CHARS:
        raise GeocodeError(f"the search text is longer than {MAX_QUERY_CHARS} characters")
    language = language.strip()[:35]
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]
    key = request_key(text, language)
    entry = entries.get(key)
    if entry is not None:
        path = objects / f"{entry.get('sha256')}.json"
        if path.is_file():
            return parse_answer(path.read_bytes()), True
    if not online:
        raise GeocodeError("online place search is switched off", offline=True)
    with _lock:
        _wait_turn(clock, sleep)
        try:
            data = get(search_url(text, language))
        except OSError as exc:
            message = str(exc)
            busy = any(code in message for code in ("HTTP 429", "HTTP 503", "HTTP 502", "HTTP 504"))
            certificate = is_certificate_error(message)
            offline = not certificate and (
                "network unavailable" in message or "timed out" in message.lower()
            )
            raise GeocodeError(
                f"place search failed: {message}",
                busy=busy,
                offline=offline,
                certificate=certificate,
            ) from exc
    places = parse_answer(data)
    digest = hashlib.sha256(data).hexdigest()
    objects.mkdir(parents=True, exist_ok=True)
    _write_atomic(objects / f"{digest}.json", data)
    entries[key] = {"sha256": digest, "query": text, "language": language}
    _write_atomic(
        manifest_path, (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    )
    return places, False


def _load_manifest(path: Path) -> dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict) and isinstance(doc.get("requests"), dict):
            return doc
    except (OSError, ValueError):
        pass
    return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=path.suffix)
    with os.fdopen(handle, "wb") as out:
        out.write(data)
    Path(tmp).replace(path)
