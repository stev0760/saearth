"""WebSocket JSON-RPC server (sidecar mode).

Every method is an engine function from the shared registry. While a call runs, the
server may send progress notifications for it:

    {"jsonrpc":"2.0","method":"progress","params":{"id":<request id>,"fraction":0.5,"message":".."}}

The server listens on the loopback interface only. When a token is configured, a
client must pass it as the "token" query parameter of the WebSocket URL.

On start the server prints one JSON line to stdout so the parent process can find it:

    {"event":"listening","host":"127.0.0.1","port":49152}
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import sys
import threading
from http import HTTPStatus
from typing import Any
from urllib.parse import parse_qs, urlsplit

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.api.registry import Registry

LOOPBACK = "127.0.0.1"
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
INTERNAL_ERROR = -32603

log = logging.getLogger(__name__)


class RpcServer:
    def __init__(
        self,
        ctx: EngineContext,
        *,
        port: int = 0,
        token: str | None = None,
        registry: Registry = REGISTRY,
    ) -> None:
        self._ctx = ctx
        self._requested_port = port
        self._token = token
        self._registry = registry
        self._server: Server | None = None

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("server is not running")
        return int(next(iter(self._server.sockets)).getsockname()[1])

    async def __aenter__(self) -> RpcServer:
        self._server = await serve(
            self._handle_connection,
            LOOPBACK,
            self._requested_port,
            process_request=self._check_token,
        )
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    def _check_token(self, connection: ServerConnection, request: Request) -> Response | None:
        if self._token is None:
            return None
        supplied = parse_qs(urlsplit(request.path).query).get("token", [""])[0]
        if hmac.compare_digest(supplied.encode(), self._token.encode()):
            return None
        return connection.respond(HTTPStatus.UNAUTHORIZED, "missing or wrong token\n")

    async def _handle_connection(self, connection: ServerConnection) -> None:
        tasks: set[asyncio.Task[None]] = set()
        try:
            async for raw in connection:
                task = asyncio.create_task(self._handle_message(connection, raw))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        except ConnectionClosed:
            pass
        finally:
            for task in tasks:
                task.cancel()

    async def _handle_message(self, connection: ServerConnection, raw: str | bytes) -> None:
        try:
            message = json.loads(raw)
        except ValueError:
            await _send(connection, _error(None, PARSE_ERROR, "invalid JSON"))
            return
        if not _is_request(message):
            request_id = message.get("id") if isinstance(message, dict) else None
            await _send(connection, _error(request_id, INVALID_REQUEST, "not a JSON-RPC request"))
            return
        request_id = message.get("id")
        is_notification = "id" not in message
        params = message.get("params") or {}
        if not isinstance(params, dict):
            await _send(connection, _error(request_id, INVALID_REQUEST, "params must be an object"))
            return

        loop = asyncio.get_running_loop()

        def progress(fraction: float, text: str) -> None:
            # Called from the worker thread running the engine function.
            if is_notification:
                return
            note = {
                "jsonrpc": "2.0",
                "method": "progress",
                "params": {"id": request_id, "fraction": fraction, "message": text},
            }
            asyncio.run_coroutine_threadsafe(_send(connection, note), loop)

        try:
            function = self._registry.get(message["method"])
            result = await asyncio.to_thread(
                function.call, self._ctx.with_progress(progress), params
            )
            response = {"jsonrpc": "2.0", "id": request_id, "result": result}
        except EngineError as exc:
            response = _error(request_id, exc.code, exc.message)
        except Exception:
            log.exception("engine function %s failed", message["method"])
            response = _error(request_id, INTERNAL_ERROR, "internal engine error")
        if not is_notification:
            await _send(connection, response)


async def run(
    ctx: EngineContext,
    *,
    port: int = 0,
    token: str | None = None,
    exit_with_parent: bool = False,
) -> None:
    """Serve until cancelled, or until stdin closes when exit_with_parent is set."""
    stop = asyncio.Event()
    if exit_with_parent:
        _watch_stdin(asyncio.get_running_loop(), stop)
    async with RpcServer(ctx, port=port, token=token) as server:
        announcement = {"event": "listening", "host": LOOPBACK, "port": server.port}
        sys.stdout.write(json.dumps(announcement) + "\n")
        sys.stdout.flush()
        await stop.wait()


def _watch_stdin(loop: asyncio.AbstractEventLoop, stop: asyncio.Event) -> None:
    """The app keeps our stdin open; when it exits or crashes the pipe closes."""

    def watch() -> None:
        with contextlib.suppress(OSError, ValueError):
            while sys.stdin.buffer.read(4096):
                pass
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(stop.set)

    threading.Thread(target=watch, name="stdin-watch", daemon=True).start()


def _is_request(message: Any) -> bool:
    return (
        isinstance(message, dict)
        and message.get("jsonrpc") == "2.0"
        and isinstance(message.get("method"), str)
    )


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


async def _send(connection: ServerConnection, message: dict[str, Any]) -> None:
    with contextlib.suppress(ConnectionClosed):
        await connection.send(json.dumps(message, ensure_ascii=False))
