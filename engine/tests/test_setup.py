"""First-run setup: settings, game version, work copy, add-ons, base archive.

Everything runs on hand-made folders under tmp_path; no game file is read except by
the tests marked with the ``sa_install`` fixture, which skip without one.
"""

from __future__ import annotations

import hashlib
import json
import struct
import zipfile
from pathlib import Path
from typing import Any

import pytest

from saearth import settings
from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.config import Config
from saearth.setup import baseimg, gameinfo
from saearth.setup import workcopy as wc
from saearth.writers.img_subset import ImgEntry, read_directory, read_entry, write_subset

SECTOR = 2048


def fake_exe(words: dict[int, int], base: int = 0x400000) -> bytes:
    """A minimal 32-bit PE whose one section maps every address the version check
    reads, holding ``words`` at their addresses."""
    section_va = 0x1000
    section_raw = 0x400
    size = 0x860000 - section_va  # covers 0x401000 .. 0x85FFFF
    data = bytearray(section_raw + size)
    data[:2] = b"MZ"
    pe = 0x80
    struct.pack_into("<I", data, 0x3C, pe)
    data[pe : pe + 4] = b"PE\x00\x00"
    struct.pack_into("<HH", data, pe + 4, 0x14C, 1)  # machine, one section
    struct.pack_into("<H", data, pe + 20, 224)  # optional header size
    struct.pack_into("<H", data, pe + 24, 0x10B)  # PE32
    struct.pack_into("<I", data, pe + 24 + 28, base)
    table = pe + 24 + 224
    data[table : table + 8] = b".text\x00\x00\x00"
    struct.pack_into("<IIII", data, table + 8, size, section_va, size, section_raw)
    for address, word in words.items():
        struct.pack_into("<I", data, section_raw + address - base - section_va, word)
    return bytes(data)


def img_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    header = 8 + 32 * len(entries)
    first = -(-header // SECTOR)
    directory = bytearray(b"VER2" + struct.pack("<I", len(entries)))
    body = bytearray()
    offset = first
    for name, data in entries:
        sectors = -(-len(data) // SECTOR)
        directory += struct.pack("<IHH", offset, sectors, 0) + name.encode().ljust(24, b"\0")
        body += data.ljust(sectors * SECTOR, b"\0")
        offset += sectors
    return bytes(directory).ljust(first * SECTOR, b"\0") + bytes(body)


def make_game(root: Path, exe: bytes | None = None) -> Path:
    game = root / "game"
    (game / "models").mkdir(parents=True)
    (game / "data" / "maps" / "LA").mkdir(parents=True)
    (game / "data" / "maps" / "generic").mkdir(parents=True)
    (game / "gta_sa.exe").write_bytes(exe if exe is not None else fake_exe({0x401000: 0x16197BE9}))
    (game / "vorbisFile.dll").write_bytes(b"loader")
    (game / "vorbisHooked.dll").write_bytes(b"original")
    (game / "GInputSA.asi").write_bytes(b"mod")
    (game / "data" / "gta.dat").write_text(
        "IDE DATA\\MAPS\\LA\\LAn.IDE\nIDE DATA\\MAPS\\generic\\barriers.IDE\n", "latin-1"
    )
    (game / "data" / "default.dat").write_text("", "latin-1")
    (game / "data" / "maps" / "LA" / "LAn.IDE").write_text(
        "objs\n100, lahouse, lahouse, 100, 0\nend\n", "latin-1"
    )
    (game / "data" / "maps" / "generic" / "barriers.IDE").write_text(
        "objs\n200, barrier, barrier, 100, 0\nend\n", "latin-1"
    )
    (game / "models" / "gta3.img").write_bytes(
        img_bytes(
            [
                ("lahouse.dff", b"D" * 3000),
                ("barrier.dff", b"B" * 100),
                ("la_town.ipl", b"I" * 10),
                ("generic.txd", b"T" * 5000),
            ]
        )
    )
    return game


@pytest.fixture
def setup_ctx(tmp_path: Path) -> EngineContext:
    config = Config(
        library=tmp_path / "library",
        sa_install=None,
        work_copy=None,
        settings_path=tmp_path / "user" / "settings.json",
    )
    return EngineContext(config, "test")


def call(ctx: EngineContext, name: str, **arguments: Any) -> Any:
    return REGISTRY.call(ctx, name, arguments)


def items(ctx: EngineContext) -> dict[str, dict[str, Any]]:
    return {i["id"]: i for i in call(ctx, "get_setup_status")["items"]}


# --- version detection ------------------------------------------------------------


@pytest.mark.parametrize(
    ("words", "ident", "supported"),
    [
        ({0x401000: 0x16197BE9}, "1.0-us-hoodlum", True),
        ({0x401000: 0x53EC8B55}, "1.0-us-compact", True),
        ({0x82457C: 0x94BF}, "1.0-us", True),
        ({0x8245BC: 0x94BF}, "1.0-eu", False),
        ({0x8252FC: 0x94BF}, "1.01-us", False),
        ({0x858D51: 0x3539F633}, "steam", False),
        ({}, "unknown", False),
    ],
)
def test_exe_versions(words: dict[int, int], ident: str, supported: bool) -> None:
    version = gameinfo.identify_exe(fake_exe(words))
    assert (version.id, version.supported) == (ident, supported)


def test_not_an_exe_is_unknown() -> None:
    assert gameinfo.identify_exe(b"hello").id == "unknown"
    assert gameinfo.identify_exe(b"MZ" + b"\0" * 100).id == "unknown"


def test_real_exe_is_recognised(sa_install: Path) -> None:
    version = gameinfo.exe_version(sa_install)
    assert version.id != "missing"
    assert version.supported, version


def test_real_main_scm_check_runs(sa_install: Path) -> None:
    assert gameinfo.main_scm_check(sa_install).state in ("stock", "modified")


def test_missing_main_scm(tmp_path: Path) -> None:
    assert gameinfo.main_scm_check(make_game(tmp_path)).state == "missing"


def test_loader_and_mods(tmp_path: Path) -> None:
    game = make_game(tmp_path)
    assert gameinfo.asi_loader(game) == "silent"
    assert gameinfo.other_mods(game) == ["ginputsa.asi"]


# --- settings ------------------------------------------------------------------------


def test_settings_round_trip_and_precedence(tmp_path: Path) -> None:
    path = tmp_path / "s" / "settings.json"
    assert settings.load(path) == {}
    settings.update(path, game_folder="X:/game", place_search_online=False)
    assert settings.load(path) == {"game_folder": "X:/game", "place_search_online": False}
    doc = json.loads(path.read_text("utf-8"))
    assert doc["version"] == settings.SETTINGS_VERSION
    resolved = settings.resolve(Config(tmp_path, None, None, path))
    assert (resolved.game_folder, resolved.game_folder_source) == (Path("X:/game"), "settings")
    assert resolved.place_search_online is False
    env = settings.resolve(Config(tmp_path, Path("Y:/env"), None, path))
    assert (env.game_folder, env.game_folder_source) == (Path("Y:/env"), "environment")
    settings.update(path, game_folder=None)
    assert "game_folder" not in settings.load(path)


def test_damaged_settings_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("{not json", "utf-8")
    assert settings.load(path) == {}
    path.write_text(json.dumps({"game_folder": 5, "other": 1}), "utf-8")
    assert settings.load(path) == {}


def test_without_a_settings_file_nothing_is_written(ctx: EngineContext, tmp_path: Path) -> None:
    game = make_game(tmp_path)
    with pytest.raises(EngineError) as raised:
        call(ctx, "set_game_folder", path=str(game))
    assert raised.value.why


# --- the checklist and the steps -----------------------------------------------------


def test_fresh_status_asks_for_the_game(setup_ctx: EngineContext) -> None:
    status = call(setup_ctx, "get_setup_status")
    first = status["items"][0]
    assert first["id"] == "game_folder"
    assert first["state"] == "todo"
    assert first["action"]["function"] == "set_game_folder"
    assert status["ready_to_build"] is False
    assert items(setup_ctx)["work_copy"]["state"] == "blocked"


def test_set_game_folder_checks_it(setup_ctx: EngineContext, tmp_path: Path) -> None:
    with pytest.raises(EngineError) as raised:
        call(setup_ctx, "set_game_folder", path=str(tmp_path))
    assert raised.value.fix
    game = make_game(tmp_path)
    result = call(setup_ctx, "set_game_folder", path=str(game / "gta_sa.exe"))
    assert result == {"path": str(game), "version": "1.0 US", "supported": True}
    found = items(setup_ctx)
    assert found["game_folder"]["state"] == "ok"
    assert found["game_version"]["state"] == "ok"
    assert found["main_scm"]["state"] == "warning"
    assert "ginputsa.asi" in found["read_only"]["explanation"]
    assert found["work_copy"]["state"] == "todo"


def test_wrong_version_is_a_problem(setup_ctx: EngineContext, tmp_path: Path) -> None:
    game = make_game(tmp_path, fake_exe({0x858D51: 0x3539F633}))
    call(setup_ctx, "set_game_folder", path=str(game))
    item = items(setup_ctx)["game_version"]
    assert item["state"] == "problem"
    assert "1.0 US" in item["summary"]


def test_environment_wins_and_is_said(tmp_path: Path) -> None:
    game = make_game(tmp_path)
    config = Config(tmp_path / "lib", game, None, tmp_path / "settings.json")
    ctx = EngineContext(config, "test")
    assert "SAEARTH_SA_INSTALL" in items(ctx)["game_folder"]["explanation"]
    with pytest.raises(EngineError):
        call(ctx, "set_game_folder", path=str(game))


def test_work_copy_full_flow(setup_ctx: EngineContext, tmp_path: Path) -> None:
    game = make_game(tmp_path)
    before = {p.relative_to(game): p.read_bytes() for p in game.rglob("*") if p.is_file()}
    call(setup_ctx, "set_game_folder", path=str(game))
    target = tmp_path / "copies" / "work"
    seen: list[float] = []
    ctx = setup_ctx.with_progress(lambda f, m: seen.append(f))
    result = call(ctx, "create_work_copy", path=str(target))
    assert result["files"] == len(before)
    assert seen[-1] == 1.0
    assert (target / wc.MARKER).is_file()
    assert not target.with_name("work.partial").exists()
    assert (target / "models" / "gta3.img").read_bytes() == (
        game / "models" / "gta3.img"
    ).read_bytes()
    found = items(setup_ctx)
    assert found["work_copy"]["state"] == "ok"
    assert found["asi_loader"]["state"] == "ok"  # copied from the game folder
    assert found["modloader"]["state"] == "todo"
    assert found["base_archive"]["state"] == "blocked"

    # ModLoader from a zip with a top folder, and a hostile entry that must be skipped.
    download = tmp_path / "modloader.zip"
    with zipfile.ZipFile(download, "w") as z:
        z.writestr("modloader-0.3.10/modloader.asi", b"ml")
        z.writestr("modloader-0.3.10/modloader/.data/plugins/std.asi.dll", b"p")
        z.writestr("modloader-0.3.10/readme.txt", b"r")
        z.writestr("../evil.txt", b"x")
    call(setup_ctx, "install_modloader", path=str(download))
    assert (target / "modloader.asi").read_bytes() == b"ml"
    assert (target / "modloader" / ".data" / "plugins" / "std.asi.dll").is_file()
    assert not (target / "readme.txt").exists()
    assert not (tmp_path / "copies" / "evil.txt").exists()
    assert items(setup_ctx)["base_archive"]["state"] == "todo"

    built = call(setup_ctx, "build_base_archive")
    assert built["dropped"] == {"dff": 1, "col": 0, "ipl": 1}
    names = [e.name for e in read_directory(baseimg.archive_path(target))]
    assert names == ["barrier.dff", "generic.txd"]
    assert items(setup_ctx)["base_archive"]["state"] == "ok"
    assert baseimg.status(game, target) == "current"

    # The game folder is exactly as before.
    after = {p.relative_to(game): p.read_bytes() for p in game.rglob("*") if p.is_file()}
    assert after == before


def test_work_copy_refusals(setup_ctx: EngineContext, tmp_path: Path) -> None:
    game = make_game(tmp_path)
    call(setup_ctx, "set_game_folder", path=str(game))
    for bad in (game / "inside", game):
        with pytest.raises(EngineError):
            call(setup_ctx, "create_work_copy", path=str(bad))
    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "x.txt").write_text("keep", "utf-8")
    with pytest.raises(EngineError) as raised:
        call(setup_ctx, "create_work_copy", path=str(busy))
    assert "not empty" in raised.value.message
    assert (busy / "x.txt").read_text("utf-8") == "keep"
    with pytest.raises(EngineError):
        call(setup_ctx, "set_work_copy", path=str(busy))


def test_unfinished_copy_is_replaced(setup_ctx: EngineContext, tmp_path: Path) -> None:
    game = make_game(tmp_path)
    call(setup_ctx, "set_game_folder", path=str(game))
    target = tmp_path / "work"
    partial = tmp_path / "work.partial"
    partial.mkdir()
    (partial / wc.PARTIAL_MARKER).write_text("", "utf-8")
    (partial / "half.bin").write_bytes(b"x")
    call(setup_ctx, "create_work_copy", path=str(target))
    assert not (target / "half.bin").exists()
    # A ".partial" folder the tool did not make is never removed.
    other = tmp_path / "second.partial"
    other.mkdir()
    (other / "mine.txt").write_text("keep", "utf-8")
    with pytest.raises(wc.WorkCopyError):
        wc.create(game, tmp_path / "second", lambda f, m: None)
    assert (other / "mine.txt").is_file()


def test_add_ons_need_a_marked_work_copy(setup_ctx: EngineContext, tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(wc.WorkCopyError):
        wc.install_modloader(plain, plain)
    with pytest.raises(EngineError) as raised:
        call(setup_ctx, "install_modloader", path=str(plain))
    assert raised.value.fix


def test_asi_loader_and_plugin(tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    copy.mkdir()
    (copy / wc.MARKER).write_text("", "utf-8")
    download = tmp_path / "Ultimate-ASI-Loader.zip"
    with zipfile.ZipFile(download, "w") as z:
        z.writestr("dinput8.dll", b"ual")
    assert wc.install_asi_loader(copy, download)["installed"] == "asi-loader:ultimate"
    assert gameinfo.asi_loader(copy) == "ultimate"
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(wc.WorkCopyError):
        wc.install_asi_loader(copy, empty)  # no loader files there
    plugin = tmp_path / "saearth.asi"
    plugin.write_bytes(b"plugin")
    config = Config(tmp_path, None, copy, tmp_path / "s.json", plugin_asi=plugin)
    ctx = EngineContext(config, "test")
    assert items(ctx)["plugin"]["state"] == "todo"
    call(ctx, "install_runtime_plugin")
    assert (copy / wc.PLUGIN_ASI).read_bytes() == b"plugin"
    assert items(ctx)["plugin"]["state"] == "ok"
    plugin.write_bytes(b"newer")
    assert items(ctx)["plugin"]["state"] == "warning"


def test_browse_folders(setup_ctx: EngineContext, tmp_path: Path) -> None:
    (tmp_path / "b").mkdir()
    (tmp_path / "a").mkdir()
    (tmp_path / "x.zip").write_bytes(b"")
    (tmp_path / "y.txt").write_bytes(b"")
    listed = call(setup_ctx, "browse_folders", path=str(tmp_path), file_suffix=".zip")
    assert listed["folders"][:2] == ["a", "b"]
    assert listed["files"] == ["x.zip"]
    assert call(setup_ctx, "browse_folders")["folders"]
    with pytest.raises(EngineError):
        call(setup_ctx, "browse_folders", path=str(tmp_path / "missing"))


# --- the IMG subset writer: write, read back, compare --------------------------------


def test_img_subset_round_trip(tmp_path: Path) -> None:
    source = tmp_path / "src.img"
    contents = {"one.dff": b"1" * 10, "two(x).txd": b"2" * 5000, "three.col": b"3" * 2048}
    source.write_bytes(img_bytes(list(contents.items())))
    entries = read_directory(source)
    assert [e.name for e in entries] == list(contents)
    keep = [entries[2], entries[0]]
    target = tmp_path / "out" / "sub.img"
    written = write_subset(source, keep, target)
    assert written == target.stat().st_size
    back = read_directory(target)
    assert [e.name for e in back] == ["three.col", "one.dff"]
    for entry in back:
        data = read_entry(target, entry)
        assert data.rstrip(b"\0") == contents[entry.name]
        assert len(data) % SECTOR == 0
    # Same input, same bytes (rule 8).
    again = tmp_path / "again.img"
    write_subset(source, keep, again)
    assert (
        hashlib.sha256(again.read_bytes()).digest() == hashlib.sha256(target.read_bytes()).digest()
    )


def test_img_subset_rejects_long_names(tmp_path: Path) -> None:
    source = tmp_path / "src.img"
    source.write_bytes(img_bytes([("a.dff", b"x")]))
    with pytest.raises(ValueError):
        write_subset(source, [ImgEntry("n" * 24, 1, 1)], tmp_path / "o.img")


def test_work_copy_suggestion_is_visible_and_follows_a_roomier_game_drive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from saearth import _platform
    from saearth.api import setup as setup_api
    from saearth.setup import workcopy as wc

    home = Path("C:/Users/someone") / _platform.WORK_COPY_NAME
    monkeypatch.setattr(_platform, "default_work_copy_dir", lambda env: home)
    games = Path("F:/Games/GTA San Andreas")
    room = {"C:": 30 * 10**9, "F:": 400 * 10**9}
    monkeypatch.setattr(wc, "free_bytes", lambda p: room.get(Path(p).drive or "C:", 0))
    if Path("F:/x").drive != "F:":
        pytest.skip("drive letters only exist on Windows")
    assert setup_api.suggest_work_copy(games, 5 * 10**9) == Path("F:/") / _platform.WORK_COPY_NAME
    room["F:"] = 1 * 10**9
    assert setup_api.suggest_work_copy(games, 5 * 10**9) == home
    assert setup_api.suggest_work_copy(Path("C:/Games/GTA"), 5 * 10**9) == home
    assert ".saearth" not in str(
        _platform.default_work_copy_dir({"USERPROFILE": "C:/u", "HOME": "/u"})
    )
