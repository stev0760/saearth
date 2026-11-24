from __future__ import annotations

import json
from typing import Any

import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import InvalidStatus

from saearth.api import EngineContext
from saearth.api.registry import INVALID_PARAMS, METHOD_NOT_FOUND, Registry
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
