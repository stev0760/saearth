"""Consented add-on downloads (ModLoader, ASI loader), zip safety, cancellation and
the library's rename and delete.

The pinned table is replaced by pins of hand-made zips; the real release files are
never in the repo (rule 1). The one test that downloads the real pinned files runs
only when SAEARTH_NETWORK_TESTS is set.
"""

from __future__ import annotations

import hashlib
import io
import os
import threading
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.api import setup as setup_api
from saearth.api.registry import CANCELLED, NOT_FOUND
from saearth.config import Config
from saearth.setup import addons
from saearth.setup import workcopy as wc


def call(ctx: EngineContext, function: str, **arguments: Any) -> Any:
    return REGISTRY.call(ctx, function, arguments)


def zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buffer.getvalue()


MODLOADER_ZIP = zip_bytes(
    {
        "modloader.asi": b"ml-asi",
        "modloader/.data/plugins/gta3/std.asi.dll": b"plugin",
        "Readme.txt": b"readme",
    }
)
UAL_ZIP = zip_bytes({"dinput8.dll": b"ual-dll"})
SILENTPATCH_ZIP = zip_bytes(
    {"SilentPatchSA.asi": b"sp-asi", "SilentPatchSA.ini": b"[SilentPatch]", "ReadMe.txt": b"r"}
)


def pin_for(addon_id: str, data: bytes) -> addons.Addon:
    return replace(
        addons.ADDONS[addon_id],
        url=f"https://example.invalid/{addon_id}.zip",
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )


class FakeNet:
    """Serves bytes by URL; records every request."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.requests: list[str] = []

    def __call__(self, url: str, dest: Path, on_bytes: Callable[[int], None]) -> None:
        self.requests.append(url)
        if url not in self.files:
            raise OSError("network unavailable: offline")
        data = self.files[url]
        with dest.open("wb") as f:
            for start in range(0, len(data), 4):
                f.write(data[start : start + 4])
                on_bytes(min(start + 4, len(data)))


@pytest.fixture
def pins(monkeypatch: pytest.MonkeyPatch) -> dict[str, addons.Addon]:
    table = {
        "modloader": pin_for("modloader", MODLOADER_ZIP),
        "asi_loader": pin_for("asi_loader", UAL_ZIP),
        "silentpatch": pin_for("silentpatch", SILENTPATCH_ZIP),
    }
    monkeypatch.setattr(addons, "ADDONS", table)
    return table


@pytest.fixture
def net(monkeypatch: pytest.MonkeyPatch, pins: dict[str, addons.Addon]) -> FakeNet:
    fake = FakeNet(
        {
            pins["modloader"].url: MODLOADER_ZIP,
            pins["asi_loader"].url: UAL_ZIP,
            pins["silentpatch"].url: SILENTPATCH_ZIP,
        }
    )
    monkeypatch.setattr(setup_api, "ADDON_DOWNLOAD", [fake])
    return fake


@pytest.fixture
def copy_ctx(tmp_path: Path) -> Iterator[EngineContext]:
    """A work copy that is only its marker (all the add-on steps need), in settings."""
    copy = tmp_path / "work"
    copy.mkdir()
    (copy / wc.MARKER).write_text("test", encoding="utf-8")
    config = Config(
        library=tmp_path / "library",
        sa_install=None,
        work_copy=None,
        settings_path=tmp_path / "user" / "settings.json",
    )
    ctx = EngineContext(config, "test")
    call(ctx, "set_work_copy", path=str(copy))
    yield ctx


def work(ctx: EngineContext) -> Path:
    return Path(status_items(ctx)["work_copy"]["path"])


def status_items(ctx: EngineContext) -> dict[str, dict[str, Any]]:
    return {i["id"]: i for i in call(ctx, "get_setup_status")["items"]}


# --- the pinned table --------------------------------------------------------------


def test_pins_are_exact_and_from_the_projects_own_pages() -> None:
    for addon in addons.ADDONS.values():
        assert addon.url.startswith("https://github.com/")
        assert addon.release_page.startswith(addon.project_page + "/releases/tag/")
        tag = addon.release_page.rsplit("/releases/tag/", 1)[1]
        assert addon.url == f"{addon.project_page}/releases/download/{tag}/{addon.file_name}"
        assert addon.url.endswith("/" + addon.file_name)
        assert len(addon.sha256) == 64
        assert int(addon.sha256, 16) >= 0
        assert addon.size > 0
        assert addon.licence == "MIT"
    assert "x64" not in addons.ADDONS["asi_loader"].file_name


def test_offer_says_what_from_where_licence_and_size(copy_ctx: EngineContext) -> None:
    found = status_items(copy_ctx)
    for step in ("asi_loader", "modloader"):
        item = found[step]
        assert item["state"] == "todo"
        offer = item["download"]
        assert offer["function"] == "download_addon"
        assert offer["id"] == step
        assert offer["host"] == "github.com"
        assert offer["cached"] is False
        for word in (offer["file_name"], offer["licence"], offer["version"], "MB", "SHA-256"):
            assert word in offer["consent"]
        # The manual path stays.
        assert item["action"]["function"] in ("install_asi_loader", "install_modloader")
        assert item["action"]["needs"] == "file-or-folder"


# --- download, check, install ------------------------------------------------------


def test_download_checks_installs_and_caches(
    copy_ctx: EngineContext, net: FakeNet, pins: dict[str, addons.Addon]
) -> None:
    copy = work(copy_ctx)
    seen: list[tuple[float, str]] = []
    ctx = copy_ctx.with_progress(lambda f, m: seen.append((f, m)))
    result = call(ctx, "download_addon", addon="modloader")
    assert result["installed"] == "modloader"
    assert result["cached"] is False
    assert (copy / "modloader.asi").read_bytes() == b"ml-asi"
    assert (copy / "modloader" / ".data" / "plugins" / "gta3" / "std.asi.dll").is_file()
    assert not (copy / "Readme.txt").exists()  # only the expected files
    assert [f for f, _ in seen] == sorted(f for f, _ in seen)
    assert any("MB from example.invalid" in m for _, m in seen)
    cached = addons.cache_path(copy_ctx.library.cache_dir, pins["modloader"])
    assert cached.read_bytes() == MODLOADER_ZIP
    assert [p.name for p in cached.parent.iterdir()] == ["modloader.zip"]  # no leftovers

    # Second time: from the cache, no request.
    (copy / "modloader.asi").unlink()
    again = call(copy_ctx, "download_addon", addon="modloader")
    assert again["cached"] is True
    assert net.requests == [pins["modloader"].url]
    assert (copy / "modloader.asi").is_file()
    assert status_items(copy_ctx)["modloader"]["state"] == "ok"

    loader = call(copy_ctx, "download_addon", addon="asi_loader")
    assert loader["installed"] == "asi-loader:ultimate"
    assert (copy / "dinput8.dll").read_bytes() == b"ual-dll"
    assert status_items(copy_ctx)["asi_loader"]["state"] == "ok"


def test_a_file_that_differs_is_refused_and_deleted(
    copy_ctx: EngineContext, net: FakeNet, pins: dict[str, addons.Addon]
) -> None:
    net.files[pins["modloader"].url] = MODLOADER_ZIP[:-1] + b"X"  # same size, other bytes
    with pytest.raises(EngineError) as caught:
        call(copy_ctx, "download_addon", addon="modloader")
    assert "not the expected file" in caught.value.message
    assert "SHA-256" in caught.value.detail
    assert pins["modloader"].release_page in caught.value.fix
    assert not caught.value.retryable
    folder = addons.cache_path(copy_ctx.library.cache_dir, pins["modloader"]).parent
    assert list(folder.iterdir()) == []
    assert not (work(copy_ctx) / "modloader.asi").exists()


def test_a_larger_file_is_stopped_while_it_arrives(
    copy_ctx: EngineContext, net: FakeNet, pins: dict[str, addons.Addon]
) -> None:
    net.files[pins["asi_loader"].url] = UAL_ZIP + b"\0" * 4096
    with pytest.raises(EngineError) as caught:
        call(copy_ctx, "download_addon", addon="asi_loader")
    assert "larger than the pinned release" in caught.value.detail
    assert not (work(copy_ctx) / "dinput8.dll").exists()


def test_a_damaged_cache_file_is_downloaded_again(
    copy_ctx: EngineContext, net: FakeNet, pins: dict[str, addons.Addon]
) -> None:
    path = addons.cache_path(copy_ctx.library.cache_dir, pins["asi_loader"])
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x" * len(UAL_ZIP))
    assert addons.cached(copy_ctx.library.cache_dir, pins["asi_loader"]) is None
    assert call(copy_ctx, "download_addon", addon="asi_loader")["cached"] is False
    assert path.read_bytes() == UAL_ZIP


def test_offline_is_retryable_and_the_manual_path_still_works(
    copy_ctx: EngineContext, net: FakeNet, tmp_path: Path
) -> None:
    net.files.clear()
    with pytest.raises(EngineError) as caught:
        call(copy_ctx, "download_addon", addon="modloader")
    assert caught.value.retryable
    assert "Install from a file" in caught.value.fix
    # The user downloaded the zip by hand: works without any network.
    download = tmp_path / "modloader.zip"
    download.write_bytes(MODLOADER_ZIP)
    call(copy_ctx, "install_modloader", path=str(download))
    assert (work(copy_ctx) / "modloader.asi").is_file()


def test_download_needs_a_work_copy_and_a_known_addon(
    tmp_path: Path, net: FakeNet, copy_ctx: EngineContext
) -> None:
    with pytest.raises(EngineError) as unknown:
        call(copy_ctx, "download_addon", addon="cleo")
    assert "Unknown add-on" in unknown.value.message
    bare = EngineContext(Config(library=tmp_path / "lib2", sa_install=None, work_copy=None), "test")
    with pytest.raises(EngineError) as no_copy:
        call(bare, "download_addon", addon="modloader")
    assert no_copy.value.code == NOT_FOUND
    assert net.requests == []


def test_a_download_can_be_stopped(
    copy_ctx: EngineContext, net: FakeNet, pins: dict[str, addons.Addon]
) -> None:
    stop = threading.Event()
    reports: list[str] = []

    def progress(fraction: float, message: str) -> None:
        reports.append(message)
        if len(reports) == 3:
            stop.set()

    ctx = copy_ctx.with_progress(progress, stop)
    with pytest.raises(EngineError) as caught:
        call(ctx, "download_addon", addon="modloader")
    assert caught.value.code == CANCELLED
    folder = addons.cache_path(copy_ctx.library.cache_dir, pins["modloader"]).parent
    assert list(folder.iterdir()) == []  # the unfinished file is gone
    assert not (work(copy_ctx) / "modloader.asi").exists()


# --- zip safety --------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "../evil.dll",
        "modloader/../../evil.dll",
        "/abs/modloader.asi",
        "C:/evil.dll",
        "modloader/evil.dll:stream",
        "modloader/CON",
        "modloader/nul.txt",
        "modloader/trailing.",
        "modloader/trailing ",
        "modloader/./x",
        "modloader//x",
        "modloader/bad\x01name",
    ],
)
def test_unsafe_member_names_are_never_written(tmp_path: Path, name: str) -> None:
    assert not wc._safe_member(name)
    copy = tmp_path / "work"
    copy.mkdir()
    (copy / wc.MARKER).write_text("", encoding="utf-8")
    download = tmp_path / "dl.zip"
    download.write_bytes(zip_bytes({"modloader.asi": b"ml", name: b"evil"}))
    wc.install_modloader(copy, download)
    written = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    assert written == ["dl.zip", "work", "work/.saearth-work-copy", "work/modloader",
                       "work/modloader.asi"]  # fmt: skip


def test_symlink_members_are_skipped(tmp_path: Path) -> None:
    copy = tmp_path / "work"
    copy.mkdir()
    (copy / wc.MARKER).write_text("", encoding="utf-8")
    download = tmp_path / "dl.zip"
    with zipfile.ZipFile(download, "w") as z:
        z.writestr("modloader.asi", b"ml")
        link = zipfile.ZipInfo("modloader/link")
        link.external_attr = 0o120777 << 16
        z.writestr(link, "../../outside")
    wc.install_modloader(copy, download)
    assert not (copy / "modloader" / "link").exists()


def test_an_archive_that_unpacks_too_large_is_refused(tmp_path: Path) -> None:
    copy = tmp_path / "work"
    copy.mkdir()
    (copy / wc.MARKER).write_text("", encoding="utf-8")
    download = tmp_path / "bomb.zip"
    with zipfile.ZipFile(download, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("modloader.asi", b"\0" * (65 << 20))
    with pytest.raises(wc.WorkCopyError):
        wc.install_modloader(copy, download)
    assert not (copy / "modloader.asi").exists()


# --- rename and delete through the registry ----------------------------------------


def test_rename_and_delete_maps(ctx: EngineContext) -> None:
    made = call(ctx, "create_map", name="白川村", lat=36.27, lon=136.9)
    assert made["map_id"] == "baichuancun"
    other = call(ctx, "create_map", name="Ogimachi", lat=36.26, lon=136.9)
    renamed = call(ctx, "rename_map", map_id=made["map_id"], name="白川郷")
    assert renamed["map_id"] == "baichuancun"
    assert renamed["recipe"]["name"] == "白川郷"
    gone = call(ctx, "delete_map", map_id=made["map_id"])
    assert gone["name"] == "白川郷"
    assert [m["map_id"] for m in call(ctx, "list_maps")["maps"]] == [other["map_id"]]
    with pytest.raises(EngineError) as missing:
        call(ctx, "delete_map", map_id=made["map_id"])
    assert missing.value.code == NOT_FOUND
    assert REGISTRY.get("delete_map").destructive
    assert not REGISTRY.get("rename_map").destructive


# --- the real pinned files (network) -----------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)
@pytest.mark.parametrize("addon_id", sorted(addons.ADDONS))
def test_real_pinned_release_matches(tmp_path: Path, addon_id: str) -> None:
    addon = addons.ADDONS[addon_id]
    path, was_cached = addons.fetch(tmp_path, addon, lambda f, m: None)
    assert not was_cached
    assert path.stat().st_size == addon.size
    with zipfile.ZipFile(path) as z:
        names = {n.lower().rsplit("/", 1)[-1] for n in z.namelist()}
    expected = {
        "modloader": "modloader.asi",
        "asi_loader": "dinput8.dll",
        "silentpatch": "silentpatchsa.asi",
    }
    assert expected[addon_id] in names


def test_a_map_data_download_stops_between_sources(ctx: EngineContext) -> None:
    made = call(ctx, "create_map", name="Lock Haven", lat=41.1378, lon=-77.4508)
    stop = threading.Event()
    stop.set()
    with pytest.raises(EngineError) as caught:
        call(ctx.with_progress(lambda f, m: None, stop), "fetch_map_data", map_id=made["map_id"])
    assert caught.value.code == CANCELLED


# --- SilentPatch: installed by default, can be skipped -----------------------------


def version_resource(text: str) -> bytes:
    """Bytes holding a FileVersion entry the way a Windows version resource stores it."""
    key = "FileVersion".encode("utf-16-le") + b"\0\0"
    head = b"MZ" + b"\0" * 30 + key
    pad = b"\0" * ((-len(head)) % 4)
    return head + pad + text.encode("utf-16-le") + b"\0\0" + b"\0" * 16


def test_silentpatch_needs_a_loader_and_can_be_skipped(copy_ctx: EngineContext) -> None:
    copy = work(copy_ctx)
    item = status_items(copy_ctx)["silentpatch"]
    assert item["state"] == "blocked" and item["required"]
    (copy / "dinput8.dll").write_bytes(b"loader")
    item = status_items(copy_ctx)["silentpatch"]
    assert item["state"] == "todo"
    assert item["download"]["id"] == "silentpatch"
    assert "MIT" in item["download"]["consent"] and "work copy only" in item["download"]["consent"]
    assert item["skip"] == {
        "function": "skip_addon",
        "label": "Skip this",
        "addon": "silentpatch",
        "skip": True,
    }

    call(copy_ctx, "skip_addon", addon="silentpatch", skip=True)
    skipped = status_items(copy_ctx)["silentpatch"]
    assert skipped["state"] == "ok" and skipped["skipped"] is True
    assert "car explodes" in skipped["summary"]
    assert skipped["skip"]["skip"] is False and skipped["skip"]["label"] == "Undo skip"
    call(copy_ctx, "skip_addon", addon="silentpatch", skip=False)
    assert status_items(copy_ctx)["silentpatch"]["state"] == "todo"
    with pytest.raises(EngineError, match="cannot be skipped"):
        call(copy_ctx, "skip_addon", addon="modloader")


def test_silentpatch_download_installs_into_the_copy_only(
    copy_ctx: EngineContext, net: FakeNet, pins: dict[str, addons.Addon]
) -> None:
    copy = work(copy_ctx)
    (copy / "dinput8.dll").write_bytes(b"loader")
    call(copy_ctx, "skip_addon", addon="silentpatch", skip=True)
    (copy / "SilentPatchSA.ini").write_bytes(b"[my own settings]")
    result = call(copy_ctx, "download_addon", addon="silentpatch")
    assert result["installed"] == "silentpatch"
    assert (copy / "SilentPatchSA.asi").read_bytes() == b"sp-asi"
    assert (copy / "SilentPatchSA.ini").read_bytes() == b"[my own settings]"  # kept
    assert not (copy / "ReadMe.txt").exists()
    assert not (copy / wc.SILENTPATCH_SKIPPED).exists()  # installing takes the skip back
    item = status_items(copy_ctx)["silentpatch"]
    assert item["state"] == "ok" and "Installed" in item["summary"]
    assert net.requests == [pins["silentpatch"].url]


def test_installed_silentpatch_is_recognised_with_its_version(copy_ctx: EngineContext) -> None:
    copy = work(copy_ctx)
    (copy / "dinput8.dll").write_bytes(b"loader")
    (copy / "scripts").mkdir()
    (copy / "scripts" / "silentpatchsa.asi").write_bytes(version_resource("1.1.34.1"))
    item = status_items(copy_ctx)["silentpatch"]
    assert item["state"] == "ok"
    assert item["summary"] == "Installed: version 1.1.34.1 (in scripts)."
    (copy / "scripts" / "silentpatchsa.asi").write_bytes(b"no resource here")
    assert "could not be read" in status_items(copy_ctx)["silentpatch"]["summary"]


def test_file_version_reads_only_a_plain_version() -> None:
    assert addons.file_version(version_resource("1.1.34.1")) == "1.1.34.1"
    assert addons.file_version(b"nothing") is None
    assert addons.file_version(version_resource("<script>")) is None


def test_silentpatch_from_a_file_and_a_wrong_file(copy_ctx: EngineContext, tmp_path: Path) -> None:
    copy = work(copy_ctx)
    good = tmp_path / "SilentPatchSA.zip"
    good.write_bytes(SILENTPATCH_ZIP)
    call(copy_ctx, "install_silentpatch", path=str(good))
    assert (copy / "SilentPatchSA.asi").read_bytes() == b"sp-asi"
    assert (copy / "SilentPatchSA.ini").read_bytes() == b"[SilentPatch]"
    wrong = tmp_path / "other.zip"
    wrong.write_bytes(MODLOADER_ZIP)
    with pytest.raises(EngineError, match=r"SilentPatchSA\.asi"):
        call(copy_ctx, "install_silentpatch", path=str(wrong))
