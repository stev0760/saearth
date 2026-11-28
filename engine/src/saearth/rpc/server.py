"""WebSocket JSON-RPC server (sidecar mode).

Every method is an engine function from the shared registry. While a call runs, the
server may send progress notifications for it:

    {"jsonrpc":"2.0","method":"progress","params":{"id":<request id>,"fraction":0.5,"message":".."}}

A client may ask a running call to stop with the notification

    {"jsonrpc":"2.0","method":"cancel","params":{"id":<request id>}}

The call then stops at its next progress report and answers with the error code
-32800 ("Stopped"). This is part of the transport, like progress, not an engine
function. When the connection closes, every call still running on it is asked to stop.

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
CANCEL_METHOD = "cancel"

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
        stops: dict[Any, threading.Event] = {}
        try:
            async for raw in connection:
                task = asyncio.create_task(self._handle_message(connection, raw, stops))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        except ConnectionClosed:
            pass
        finally:
            # Engine functions run in worker threads, which task.cancel() cannot stop:
            # ask them to stop at their next progress report instead.
            for stop in stops.values():
                stop.set()
            for task in tasks:
                task.cancel()

    async def _handle_message(
        self,
        connection: ServerConnection,
        raw: str | bytes,
        stops: dict[Any, threading.Event] | None = None,
    ) -> None:
        stops = {} if stops is None else stops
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

        if message["method"] == CANCEL_METHOD:
            stop = stops.get(params.get("id"))
            if stop is not None:
                stop.set()
            if not is_notification:
                found = {"cancelled": stop is not None}
                await _send(connection, {"jsonrpc": "2.0", "id": request_id, "result": found})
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

        stop = threading.Event()
        if not is_notification:
            stops[request_id] = stop
        try:
            function = self._registry.get(message["method"])
            result = await asyncio.to_thread(
                function.call, self._ctx.with_progress(progress, stop), params
            )
            response = {"jsonrpc": "2.0", "id": request_id, "result": result}
        except EngineError as exc:
            response = _error(request_id, exc.code, exc.message, exc.data())
        except Exception as exc:
            log.exception("engine function %s failed", message["method"])
            response = _error(
                request_id,
                INTERNAL_ERROR,
                "internal engine error",
                {
                    "why": "Something unexpected went wrong inside the engine. This is a "
                    "fault in SAndbox Earth, not something you did.",
                    "fix": "Try again. If it happens again, report it and include the "
                    "details below.",
                    "detail": f"{message['method']}: {type(exc).__name__}: {exc}",
                },
            )
        finally:
            if stops.get(request_id) is stop:
                del stops[request_id]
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


def _error(
    request_id: Any, code: int, message: str, data: dict[str, Any] | None = None
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


async def _send(connection: ServerConnection, message: dict[str, Any]) -> None:
    with contextlib.suppress(ConnectionClosed):
        await connection.send(json.dumps(message, ensure_ascii=False))
