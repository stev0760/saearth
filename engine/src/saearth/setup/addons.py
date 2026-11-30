"""Add-ons the app may download for the user, with their consent: ModLoader, an ASI
loader and SilentPatch. See ``docs/decisions/0011-addon-downloads.md`` and
``docs/decisions/0016-silentpatch-add-on.md``.

Each add-on is pinned: one exact release file at the project's own release page, its
size and its SHA-256. A file that does not match is deleted and refused. Nothing is
looked up at run time (no "latest", no release API): the table below is the whole
truth, and a new upstream release means a reviewed change to this table.

The download is kept in the library's cache (``<cache>/addons/<id>/<sha256>/``), so a
second work copy, or a retry, does not download again; a cached file is hashed again
before every use. Installing reads only the expected files from the zip and writes
them into the work copy only (``saearth.setup.workcopy``), never into the game folder.

One replaceable network function (``http_download``); tests pass their own and never
touch the network unless ``SAEARTH_NETWORK_TESTS`` is set. The client identifies
itself as the engine's other requests do (``saearth.fetch.USER_AGENT``) and sends
nothing else about the user.
"""

from __future__ import annotations

import hashlib
import http.client
import os
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from saearth.fetch import USER_AGENT, tls_context

CACHE_SUBDIR = Path("addons")
_USER_AGENT = USER_AGENT
_TIMEOUT_S = 30.0
_CHUNK = 64 << 10


@dataclass(frozen=True)
class Addon:
    id: str
    """The setup step it completes: "modloader", "asi_loader" or "silentpatch"."""
    name: str
    version: str
    author: str
    url: str
    """The exact file, on the project's own release page."""
    release_page: str
    project_page: str
    licence: str
    licence_url: str
    file_name: str
    size: int
    """Bytes, exactly."""
    sha256: str
    installs: str
    """What goes into the work copy, in plain words."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "author": self.author,
            "url": self.url,
            "host": self.url.split("/")[2],
            "release_page": self.release_page,
            "project_page": self.project_page,
            "licence": self.licence,
            "licence_url": self.licence_url,
            "file_name": self.file_name,
            "size": self.size,
            "sha256": self.sha256,
            "installs": self.installs,
        }


ADDONS: dict[str, Addon] = {
    "modloader": Addon(
        id="modloader",
        name="ModLoader",
        version="0.3.10",
        author="Denilson das Mercês Amorim (LINK/2012)",
        url="https://github.com/thelink2012/modloader/releases/download/v0.3.10/modloader.zip",
        release_page="https://github.com/thelink2012/modloader/releases/tag/v0.3.10",
        project_page="https://github.com/thelink2012/modloader",
        licence="MIT",
        licence_url="https://github.com/thelink2012/modloader/blob/master/LICENSE",
        file_name="modloader.zip",
        size=2_691_555,
        sha256="3bb0e3d656a55d8c0a7ce98876033e2b9b672e8b7b5596f8044ccaa8f38dc403",
        installs="modloader.asi and the modloader folder",
    ),
    "asi_loader": Addon(
        id="asi_loader",
        name="Ultimate ASI Loader",
        version="9.7.4",
        author="ThirteenAG",
        url="https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases/download/v9.7.4/"
        "Ultimate-ASI-Loader-NoPDB.zip",
        release_page="https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases/tag/v9.7.4",
        project_page="https://github.com/ThirteenAG/Ultimate-ASI-Loader",
        licence="MIT",
        licence_url="https://github.com/ThirteenAG/Ultimate-ASI-Loader/blob/master/license",
        file_name="Ultimate-ASI-Loader-NoPDB.zip",
        size=928_310,
        sha256="14b3a1ad018899571ac9aa01482977f3c6d49e6cba99f552d01c5acacd1315e1",
        installs="dinput8.dll (32-bit)",
    ),
    "silentpatch": Addon(
        id="silentpatch",
        name="SilentPatch",
        version="1.1 build 34.1",
        author="Adrian Zdanowicz (Silent, CookiePLMonster)",
        url="https://github.com/CookiePLMonster/SilentPatch/releases/download/1.1-BUILD34.1-SA/"
        "SilentPatchSA.zip",
        release_page="https://github.com/CookiePLMonster/SilentPatch/releases/tag/1.1-BUILD34.1-SA",
        project_page="https://github.com/CookiePLMonster/SilentPatch",
        licence="MIT",
        licence_url="https://github.com/CookiePLMonster/SilentPatch/blob/dev/LICENSE",
        file_name="SilentPatchSA.zip",
        size=229_397,
        sha256="0837bbdc0548a4a952f924adefd2bb6eacc866407f153844fe1f56995668c42c",
        installs="SilentPatchSA.asi and SilentPatchSA.ini (next to gta_sa.exe)",
    ),
}

SILENTPATCH_ASI_SHA256 = "908e1d12e36ba809a8ce584be0bd29239349968259a5de593f9b0cc71dbb352b"
"""SilentPatchSA.asi inside the pinned release, so an installed copy can be named by
its release even where its version resource cannot be read."""


def file_version(data: bytes) -> str | None:
    """The FileVersion string of a Windows program or ASI (its version resource), or
    None. Reads the UTF-16 key and value only; nothing in the file is run."""
    key = "FileVersion".encode("utf-16-le") + b"\0\0"
    at = data.find(key)
    if at < 0:
        return None
    start = at + len(key)
    start += (-start) % 4  # the value is aligned to 4 bytes
    end = start
    while end + 1 < len(data) and data[end : end + 2] != b"\0\0":
        end += 2
    try:
        text = data[start:end].decode("utf-16-le").strip()
    except UnicodeDecodeError:
        return None
    ok = text and len(text) <= 40 and all(c.isalnum() or c in ".-, " for c in text)
    return text if ok else None


Downloader = Callable[[str, Path, Callable[[int], None]], None]
"""Stream ``url`` into the file ``dest``, calling ``on_bytes(received_so_far)`` after
each chunk (which may raise to stop). Raises OSError on a network failure."""


class AddonError(RuntimeError):
    """The add-on could not be downloaded. ``mismatch`` is set when a file arrived but
    is not the pinned one; ``offline`` when the network could not be used."""

    def __init__(self, message: str, *, mismatch: bool = False, offline: bool = False) -> None:
        super().__init__(message)
        self.mismatch = mismatch
        self.offline = offline


def http_download(url: str, dest: Path, on_bytes: Callable[[int], None]) -> None:
    """The only network code: stream one HTTPS file into ``dest``."""
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with (
            urllib.request.urlopen(request, timeout=_TIMEOUT_S, context=tls_context()) as response,
            dest.open("wb") as f,
        ):
            length = response.headers.get("Content-Length")
            got = 0
            while chunk := response.read(_CHUNK):
                f.write(chunk)
                got += len(chunk)
                on_bytes(got)
    except urllib.error.HTTPError as exc:
        raise OSError(f"HTTP {exc.code} {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise OSError(f"network unavailable: {exc.reason}") from exc
    except (http.client.HTTPException, TimeoutError) as exc:
        raise OSError(f"HTTP error: {exc!r}") from exc
    if length is not None and got != int(length):
        raise OSError(f"incomplete download: {got} of {length} bytes")


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def cache_path(cache_dir: Path, addon: Addon) -> Path:
    return cache_dir / CACHE_SUBDIR / addon.id / addon.sha256 / addon.file_name


def cached(cache_dir: Path, addon: Addon) -> Path | None:
    """The cached download when it is there and still the pinned file."""
    path = cache_path(cache_dir, addon)
    try:
        if path.stat().st_size == addon.size and _digest(path) == addon.sha256:
            return path
    except OSError:
        return None
    return None


def fetch(
    cache_dir: Path,
    addon: Addon,
    progress: Callable[[float, str], None],
    *,
    download: Downloader = http_download,
) -> tuple[Path, bool]:
    """The pinned file, from the cache or downloaded and checked. Returns the path and
    whether it was already cached. ``progress`` may raise to stop; the unfinished
    file is then removed."""
    found = cached(cache_dir, addon)
    if found is not None:
        progress(1.0, f"{addon.file_name}: already downloaded")
        return found, True
    final = cache_path(cache_dir, addon)
    final.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".part-", dir=final.parent)
    os.close(handle)
    part = Path(name)
    host = addon.url.split("/")[2]

    def on_bytes(got: int) -> None:
        if got > addon.size:
            raise AddonError(
                f"{addon.file_name} is larger than the pinned release "
                f"({got} bytes so far, expected {addon.size})",
                mismatch=True,
            )
        progress(
            0.98 * got / addon.size,
            f"{addon.file_name}: {got / 1e6:.1f} of {addon.size / 1e6:.1f} MB from {host}",
        )

    try:
        progress(0.0, f"{addon.file_name}: connecting to {host}")
        try:
            download(addon.url, part, on_bytes)
        except OSError as exc:
            raise AddonError(str(exc), offline=True) from exc
        size = part.stat().st_size
        digest = _digest(part)
        if size != addon.size or digest != addon.sha256:
            raise AddonError(
                f"{addon.file_name} is not the pinned release: got {size} bytes with SHA-256 "
                f"{digest}, expected {addon.size} bytes with SHA-256 {addon.sha256}",
                mismatch=True,
            )
        part.replace(final)
    finally:
        part.unlink(missing_ok=True)
    progress(0.99, f"{addon.file_name}: checked")
    return final, False
