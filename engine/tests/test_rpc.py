from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Any

import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import InvalidStatus

from saearth.api import EngineContext, EngineError
from saearth.api.registry import CANCELLED, INVALID_PARAMS, METHOD_NOT_FOUND, Registry
from saearth.api.registry import engine_function as register
from saearth.rpc.server import INVALID_REQUEST, PARSE_ERROR, RpcServer


async def call(ws: ClientConnection, method: str, params: Any = None, request_id: int = 1) -> Any:
    await ws.send(
        json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
    )
    return json.loads(await ws.recv())


async def test_ping_and_list_maps(ctx: EngineContext) -> None:
    async with RpcServer(ctx) as server, connect(f"ws://127.0.0.1:{server.port}") as ws:
        pong = await call(ws, "ping")
        assert pong["id"] == 1
        assert pong["result"]["pong"] is True
        assert (await call(ws, "list_maps", request_id=2))["result"] == {"maps": []}
        created = await call(
            ws, "create_map", {"name": "Pittsburgh, PA", "lat": 40.4406, "lon": -79.9959}, 3
        )
        assert created["result"]["map_id"] == "pittsburgh-pa"
        listed = await call(ws, "list_maps", request_id=4)
        assert [m["map_id"] for m in listed["result"]["maps"]] == ["pittsburgh-pa"]


async def test_errors(ctx: EngineContext) -> None:
    async with RpcServer(ctx) as server, connect(f"ws://127.0.0.1:{server.port}") as ws:
        assert (await call(ws, "nope"))["error"]["code"] == METHOD_NOT_FOUND
        assert (await call(ws, "open_map", {}))["error"]["code"] == INVALID_PARAMS
        assert (await call(ws, "ping", [1]))["error"]["code"] == INVALID_REQUEST
        await ws.send("{broken")
        assert json.loads(await ws.recv())["error"]["code"] == PARSE_ERROR
        await ws.send(json.dumps({"id": 9, "method": "ping"}))
        reply = json.loads(await ws.recv())
        assert reply["id"] == 9
        assert reply["error"]["code"] == INVALID_REQUEST


async def test_progress_events_precede_the_result(ctx: EngineContext) -> None:
    registry = Registry()

    @register(registry=registry)
    def slow(ctx: EngineContext, steps: int) -> str:
        """Report progress a few times."""
        for step in range(steps):
            ctx.progress((step + 1) / steps, f"step {step + 1}")
        return "done"

    async with (
        RpcServer(ctx, registry=registry) as server,
        connect(f"ws://127.0.0.1:{server.port}") as ws,
    ):
        await ws.send(
            json.dumps({"jsonrpc": "2.0", "id": "a", "method": "slow", "params": {"steps": 3}})
        )
        messages = []
        while True:
            messages.append(json.loads(await ws.recv()))
            if "result" in messages[-1]:
                break
        assert messages[-1] == {"jsonrpc": "2.0", "id": "a", "result": "done"}
        assert [m["method"] for m in messages[:-1]] == ["progress"] * 3
        assert [m["params"]["fraction"] for m in messages[:-1]] == [
            pytest.approx(1 / 3),
            pytest.approx(2 / 3),
            1.0,
        ]
        assert all(m["params"]["id"] == "a" for m in messages[:-1])


async def test_token_is_enforced(ctx: EngineContext) -> None:
    async with RpcServer(ctx, token="s3cret") as server:
        url = f"ws://127.0.0.1:{server.port}"
        for bad in (url, f"{url}/?token=wrong"):
            with pytest.raises(InvalidStatus) as raised:
                async with connect(bad):
                    pass
            assert raised.value.response.status_code == 401
        async with connect(f"{url}/?token=s3cret") as ws:
            assert (await call(ws, "ping"))["result"]["pong"] is True


async def test_errors_carry_plain_words(ctx: EngineContext) -> None:
    registry = Registry()

    @register(registry=registry)
    def explained(ctx: EngineContext) -> str:
        """Fail with an explanation."""
        raise EngineError(
            INVALID_PARAMS, "it broke", why="because", fix="do this", detail="x", retryable=True
        )

    @register(registry=registry)
    def crashes(ctx: EngineContext) -> str:
        """Fail unexpectedly."""
        raise ZeroDivisionError("boom")

    async with (
        RpcServer(ctx, registry=registry) as server,
        connect(f"ws://127.0.0.1:{server.port}") as ws,
    ):
        error = (await call(ws, "explained"))["error"]
        assert error["message"] == "it broke"
        assert error["data"] == {
            "why": "because",
            "fix": "do this",
            "detail": "x",
            "retryable": True,
        }
        crash = (await call(ws, "crashes", request_id=2))["error"]
        assert crash["message"] == "internal engine error"
        assert "ZeroDivisionError: boom" in crash["data"]["detail"]
        assert crash["data"]["why"] and crash["data"]["fix"]


async def test_a_running_call_can_be_cancelled(ctx: EngineContext) -> None:
    registry = Registry()
    started = threading.Event()
    finished: list[str] = []

    @register(registry=registry)
    def endless(ctx: EngineContext) -> str:
        """Report progress until stopped."""
        started.set()
        for step in range(2000):
            ctx.progress(0.0, f"step {step}")
            time.sleep(0.005)
        finished.append("ran to the end")
        return "done"

    async with (
        RpcServer(ctx, registry=registry) as server,
        connect(f"ws://127.0.0.1:{server.port}") as ws,
    ):
        await ws.send(json.dumps({"jsonrpc": "2.0", "id": 7, "method": "endless"}))
        await asyncio.to_thread(started.wait, 5)
        await ws.send(json.dumps({"jsonrpc": "2.0", "method": "cancel", "params": {"id": 7}}))
        while True:
            message = json.loads(await ws.recv())
            if message.get("id") == 7:
                break
        assert message["error"]["code"] == CANCELLED
        assert message["error"]["message"] == "Stopped"
        assert "kept" in message["error"]["data"]["fix"]
        # Cancelling a call that is not running is answered, not an error.
        reply = await call(ws, "cancel", {"id": 99}, request_id=8)
        assert reply["result"] == {"cancelled": False}
    assert finished == []


async def test_closing_the_connection_stops_short_calls(ctx: EngineContext) -> None:
    registry = Registry()
    started = threading.Event()
    stopped = threading.Event()

    @register(registry=registry)
    def endless(ctx: EngineContext) -> str:
        """Report progress until stopped."""
        started.set()
        try:
            for _ in range(2000):
                ctx.progress(0.0, "working")
                time.sleep(0.005)
        except EngineError:
            stopped.set()
            raise
        return "done"

    async with RpcServer(ctx, registry=registry) as server:
        async with connect(f"ws://127.0.0.1:{server.port}") as ws:
            await ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "endless"}))
            await asyncio.to_thread(started.wait, 5)
        assert await asyncio.to_thread(stopped.wait, 5)


async def test_long_work_carries_on_when_the_connection_closes(ctx: EngineContext) -> None:
    """A sleeping computer or a reloaded page drops the connection: a build must not
    stop for that. A connection opened later joins the same work, follows its
    progress, gets its answer and can stop it."""
    registry = Registry()
    started = threading.Event()
    release = threading.Event()
    runs: list[str] = []

    @register(registry=registry, keeps_running=True)
    def long_build(ctx: EngineContext, map_id: str) -> str:
        """Report progress until released or stopped."""
        runs.append(map_id)
        started.set()
        for _ in range(4000):
            ctx.progress(0.5, "working")
            if release.is_set():
                return f"built {map_id}"
            time.sleep(0.005)
        return "timed out"

    async with RpcServer(ctx, registry=registry) as server:
        url = f"ws://127.0.0.1:{server.port}"
        async with connect(url) as ws:
            await ws.send(
                json.dumps(
                    {"jsonrpc": "2.0", "id": 1, "method": "long_build", "params": {"map_id": "a"}}
                )
            )
            await asyncio.to_thread(started.wait, 5)
        # The first connection is gone; the work still runs. A new connection asks for
        # the same work and joins it instead of starting it twice.
        async with connect(url) as ws:
            await ws.send(
                json.dumps(
                    {"jsonrpc": "2.0", "id": 5, "method": "long_build", "params": {"map_id": "a"}}
                )
            )
            note = json.loads(await ws.recv())
            assert note["method"] == "progress" and note["params"]["id"] == 5
            release.set()
            while True:
                message = json.loads(await ws.recv())
                if message.get("id") == 5:
                    break
        assert message["result"] == "built a"
        assert runs == ["a"]

        # An explicit stop from a connection that joined stops the work.
        release.clear()
        started.clear()
        async with connect(url) as ws:
            await ws.send(
                json.dumps(
                    {"jsonrpc": "2.0", "id": 1, "method": "long_build", "params": {"map_id": "b"}}
                )
            )
            await asyncio.to_thread(started.wait, 5)
        async with connect(url) as ws:
            await ws.send(
                json.dumps(
                    {"jsonrpc": "2.0", "id": 2, "method": "long_build", "params": {"map_id": "b"}}
                )
            )
            json.loads(await ws.recv())  # its first progress report: it has joined
            reply = await call(ws, "cancel", {"id": 2}, request_id=3)
            while reply.get("id") != 3:
                reply = json.loads(await ws.recv())
            assert reply["result"] == {"cancelled": True}
            while True:
                message = json.loads(await ws.recv())
                if message.get("id") == 2:
                    break
        assert message["error"]["code"] == CANCELLED
        assert runs == ["a", "b"]


async def test_shutting_down_stops_long_work(ctx: EngineContext) -> None:
    registry = Registry()
    started = threading.Event()
    stopped = threading.Event()

    @register(registry=registry, keeps_running=True)
    def long_build(ctx: EngineContext) -> str:
        """Report progress until stopped."""
        started.set()
        try:
            for _ in range(4000):
                ctx.progress(0.0, "working")
                time.sleep(0.005)
        except EngineError:
            stopped.set()
            raise
        return "done"

    async with RpcServer(ctx, registry=registry) as server:
        async with connect(f"ws://127.0.0.1:{server.port}") as ws:
            await ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "long_build"}))
            await asyncio.to_thread(started.wait, 5)
        await asyncio.sleep(0.1)
        assert not stopped.is_set()
    assert await asyncio.to_thread(stopped.wait, 5)
