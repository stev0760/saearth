"""One build of a map at a time across engine processes (a lock file in the map's
folder, held by the OS, so a crashed build never leaves it stuck), and the plain
message for a box smaller than 6 x 6 km."""

from __future__ import annotations

import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from saearth._platform import FileLock
from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.api.build import LOCK_FILE
from saearth.library import Library, Recipe

HOLD = textwrap.dedent(
    """
    import sys, time
    from pathlib import Path
    from saearth._platform import FileLock
    lock = FileLock(Path(sys.argv[1]))
    assert lock.acquire()
    print("held", flush=True)
    sys.stdin.readline()  # hold until the test closes stdin, or is killed
    """
)


def _holder(path: Path) -> subprocess.Popen[str]:
    proc = subprocess.Popen(
        [sys.executable, "-c", HOLD, str(path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None and proc.stdout.readline().strip() == "held"
    return proc


def test_lock_is_exclusive_between_processes_and_freed_when_one_dies(tmp_path: Path) -> None:
    path = tmp_path / "map" / LOCK_FILE
    proc = _holder(path)
    try:
        mine = FileLock(path)
        assert not mine.acquire()
        assert mine.held_elsewhere()
    finally:
        proc.kill()  # no clean release: the OS must drop the lock
        proc.wait()
    assert path.exists()  # the file stays behind ...
    mine = FileLock(path)
    # The OS drops the lock when the holder is gone, which is a moment after kill()
    # returns: on Windows the environment's python.exe is a launcher, and the
    # interpreter that held the lock is its child and dies just after it.
    deadline = time.monotonic() + 15.0
    while mine.held_elsewhere() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not mine.held_elsewhere()
    assert mine.acquire()  # ... and does not block anyone
    mine.release()
    again = FileLock(path)
    assert again.acquire()
    again.release()


def test_build_map_refuses_while_another_process_builds(
    ctx: EngineContext, library: Library
) -> None:
    entry = library.create_map(Recipe.from_dict({"name": "Busy", "center": [41.0, -77.0]}))
    proc = _holder(entry.path / LOCK_FILE)
    try:
        with pytest.raises(EngineError, match="being built already") as caught:
            REGISTRY.call(ctx, "build_map", {"map_id": entry.map_id})
        assert "Another SAndbox Earth" in caught.value.why
        assert REGISTRY.call(ctx, "get_build_status", {"map_id": entry.map_id})["building"]
    finally:
        assert proc.stdin is not None
        proc.stdin.close()
        proc.wait()
    # Released: the build now gets as far as its own checks.
    with pytest.raises(EngineError, match="cannot be built yet"):
        REGISTRY.call(ctx, "build_map", {"map_id": entry.map_id})
    assert "building" not in REGISTRY.call(ctx, "get_build_status", {"map_id": entry.map_id})


def test_a_small_box_is_refused_in_plain_words(ctx: EngineContext, library: Library) -> None:
    entry = library.create_map(
        Recipe.from_dict({"name": "Small", "center": [41.0, -77.0], "core_km": 4.0})
    )
    out = REGISTRY.call(ctx, "check_build", {"map_id": entry.map_id})
    item = next(i for i in out["items"] if i["id"] == "map_size")
    assert item["state"] == "problem" and "6 x 6 km only" in item["summary"]
    assert "new maps are always 6 x 6 km" in item["explanation"]
