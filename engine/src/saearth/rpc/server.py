"""WebSocket JSON-RPC server (sidecar mode).

Every method is an engine function from the shared registry. While a call runs, the
server may send progress notifications for it:

    {"jsonrpc":"2.0","method":"progress","params":{"id":<request id>,"fraction":0.5,"message":".."}}

A client may ask a running call to stop with the notification

    {"jsonrpc":"2.0","method":"cancel","params":{"id":<request id>}}

The call then stops at its next progress report and answers with the error code
-32800 ("Stopped"). This is part of the transport, like progress, not an engine
function.

When the connection closes, the short calls still running on it are asked to stop. Long
work (engine functions registered with ``keeps_running``: a build, a data download, a
scan, an install) carries on: a computer that sleeps or an app page that reloads drops
the connection, and that must not throw away an hour of building. Such a call runs once
per function and parameters: the same request from any connection while it runs joins
it (progress and the answer go to every request that waits for it), and a ``cancel``
from a request that waits for it stops it. A client that connects again follows a build
through ``get_build_status``. When the server shuts down (the app exits), long work is
asked to stop too.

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
import os
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any, BinaryIO
from urllib.parse import parse_qs, urlsplit

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.api.registry import EngineFunction, Registry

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
        self._jobs: dict[tuple[str, str], _Job] = {}
        self._job_tasks: set[asyncio.Task[None]] = set()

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
        # The engine is shutting down: long work stops at its next check too.
        for job in list(self._jobs.values()):
            job.stop.set()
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
        joined: dict[Any, _Job] = {}
        try:
            async for raw in connection:
                task = asyncio.create_task(self._handle_message(connection, raw, stops, joined))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        except ConnectionClosed:
            pass
        finally:
            # Engine functions run in worker threads, which task.cancel() cannot stop:
            # ask the short calls to stop at their next progress report instead. Long
            # work (``joined``) carries on; cancelling its waiting task only stops
            # sending to this connection.
            for stop in stops.values():
                stop.set()
            for task in tasks:
                task.cancel()

    async def _handle_message(
        self,
        connection: ServerConnection,
        raw: str | bytes,
        stops: dict[Any, threading.Event] | None = None,
        joined: dict[Any, _Job] | None = None,
    ) -> None:
        stops = {} if stops is None else stops
        joined = {} if joined is None else joined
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
            target = params.get("id")
            stop = stops.get(target)
            job = joined.get(target)
            if job is not None:
                stop = job.stop
            if stop is not None:
                stop.set()
            if not is_notification:
                found = {"cancelled": stop is not None}
                await _send(connection, {"jsonrpc": "2.0", "id": request_id, "result": found})
            return

        try:
            function = self._registry.get(message["method"])
        except EngineError as exc:
            if not is_notification:
                await _send(connection, _error(request_id, exc.code, exc.message, exc.data()))
            return
        if function.keeps_running and not is_notification:
            await self._join(connection, request_id, function, params, joined)
            return

        loop = asyncio.get_running_loop()

        def progress(fraction: float, text: str) -> None:
            # Called from the worker thread running the engine function.
            if is_notification:
                return
            note = _progress_note(request_id, fraction, text)
            asyncio.run_coroutine_threadsafe(_send(connection, note), loop)

        stop = threading.Event()
        if not is_notification:
            stops[request_id] = stop
        try:
            outcome = await _outcome(self._ctx, function, params, progress, stop)
        finally:
            if stops.get(request_id) is stop:
                del stops[request_id]
        if not is_notification:
            await _send(connection, {"jsonrpc": "2.0", "id": request_id, **outcome})

    async def _join(
        self,
        connection: ServerConnection,
        request_id: Any,
        function: EngineFunction,
        params: dict[str, Any],
        joined: dict[Any, _Job],
    ) -> None:
        """Run long work, or join the same work already running, and answer this
        request when it ends. Closing this connection leaves the work running."""
        key = (function.name, json.dumps(params, sort_keys=True, default=str))
        job = self._jobs.get(key)
        if job is None:
            job = _Job(key, asyncio.get_running_loop().create_future())
            self._jobs[key] = job
            task = asyncio.create_task(self._run_job(job, function, params))
            self._job_tasks.add(task)
            task.add_done_callback(self._job_tasks.discard)
        waiter = (connection, request_id)
        job.waiters.append(waiter)
        joined[request_id] = job
        try:
            outcome = await asyncio.shield(job.done)
        finally:
            if joined.get(request_id) is job:
                del joined[request_id]
            if waiter in job.waiters:
                job.waiters.remove(waiter)
        await _send(connection, {"jsonrpc": "2.0", "id": request_id, **outcome})

    async def _run_job(self, job: _Job, function: EngineFunction, params: dict[str, Any]) -> None:
        loop = asyncio.get_running_loop()

        def progress(fraction: float, text: str) -> None:
            # Called from the worker thread: to every request waiting for this work.
            for connection, request_id in list(job.waiters):
                note = _progress_note(request_id, fraction, text)
                asyncio.run_coroutine_threadsafe(_send(connection, note), loop)

        try:
            outcome = await _outcome(self._ctx, function, params, progress, job.stop)
        finally:
            if self._jobs.get(job.key) is job:
                del self._jobs[job.key]
        job.done.set_result(outcome)


@dataclass
class _Job:
    """Long work running once for a function and its parameters."""

    key: tuple[str, str]
    done: asyncio.Future[dict[str, Any]]
    stop: threading.Event = field(default_factory=threading.Event)
    waiters: list[tuple[ServerConnection, Any]] = field(default_factory=list)


async def _outcome(
    ctx: EngineContext,
    function: EngineFunction,
    params: dict[str, Any],
    progress: Callable[[float, str], None],
    stop: threading.Event,
) -> dict[str, Any]:
    """Run an engine function in a worker thread: {"result": ..} or {"error": ..}."""
    try:
        result = await asyncio.to_thread(function.call, ctx.with_progress(progress, stop), params)
        return {"result": result}
    except EngineError as exc:
        return {"error": _error(None, exc.code, exc.message, exc.data())["error"]}
    except Exception as exc:
        log.exception("engine function %s failed", function.name)
        return {
            "error": _error(
                None,
                INTERNAL_ERROR,
                "internal engine error",
                {
                    "why": "Something unexpected went wrong inside the engine. This is a "
                    "fault in SAndbox Earth, not something you did.",
                    "fix": "Try again. If it happens again, report it and include the "
                    "details below.",
                    "detail": f"{function.name}: {type(exc).__name__}: {exc}",
                },
            )["error"]
        }


def _progress_note(request_id: Any, fraction: float, text: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "method": "progress",
        "params": {"id": request_id, "fraction": fraction, "message": text},
    }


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

    pipe = _private_stdin()

    def watch() -> None:
        with contextlib.suppress(OSError, ValueError):
            while pipe.read(4096):
                pass
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(stop.set)

    threading.Thread(target=watch, name="stdin-watch", daemon=True).start()


def _private_stdin() -> BinaryIO:
    """The parent's pipe as a handle of our own, with the standard input replaced by
    the null device. On Windows a process started while another thread waits in a read
    on the standard input does not get past its own start-up (it asks for the type of
    the handle it inherited, and that call waits for the read). The build's worker
    processes are started that way, so the read must not be on the standard input."""
    own = os.dup(sys.stdin.fileno())
    null = os.open(os.devnull, os.O_RDONLY)
    try:
        os.dup2(null, sys.stdin.fileno())
    finally:
        os.close(null)
    return os.fdopen(own, "rb", buffering=0)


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
