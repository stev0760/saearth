# 0004: Engine API registry and the three front doors

Date: 2026-11-23. Status: accepted.

## Decision

**Registry.** An engine function is a plain Python function whose first parameter is
an `EngineContext` (config, library, client tag, progress callback) and whose other
parameters and return value are JSON-compatible. `@engine_function(read_only=...,
destructive=..., idempotent=...)` registers it under its own name; the docstring is the
description every front door shows. Arguments are validated against the type hints in
one place (`EngineFunction.call`), so all three doors reject the same bad input the
same way. Errors meant for the caller are `EngineError(code, message)` with JSON-RPC
style codes.

**JSON-RPC (app sidecar).** `saearth serve` runs JSON-RPC 2.0 over a WebSocket bound to
127.0.0.1 only. Method names are registry names; params are an object.

- Port 0 by default; the engine prints one line on stdout for its parent:
  `{"event":"listening","host":"127.0.0.1","port":N}`.
- Optional token from `SAEARTH_RPC_TOKEN`; the client passes it as `?token=` on the
  WebSocket URL. The app generates a fresh token per launch.
- Progress is a notification sent before the result of the call it belongs to:
  `{"jsonrpc":"2.0","method":"progress","params":{"id":<request id>,"fraction":0..1,"message":".."}}`.
- `--exit-with-parent` stops the engine when its stdin closes, so it cannot outlive
  the app.
- Engine functions run in worker threads; several calls may be in flight at once.

**CLI.** `saearth <command>` parses arguments and calls registry functions.

**MCP.** `saearth mcp` serves over stdio using the official SDK. Each tool is a
registry function bound to a context, with the context parameter hidden from the tool
schema. Tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`,
`openWorldHint: false`) come from the registration flags. `--read-only` leaves out
every tool that is not read-only. Streamable HTTP on localhost comes later, with the
app.

## Override log format

`edits.jsonl`, one JSON object per line, never rewritten:

    {"v":1,"seq":0,"op":"add|set|delete","layer":"..","feature":"<stable id>","props":{..},"client":".."}
    {"v":1,"seq":1,"op":"undo|redo","client":".."}

Undo and redo are entries too. Replaying walks the log to find the edits in effect and
applies them to a copy of the generated base. An edit whose feature has disappeared
after regeneration is reported as an orphan, not an error. `set` merges properties; a
null value removes a key. Entries carry no timestamp (rule 8).

## Stable IDs

`gers:<id>`, else `osm:<node|way|relation>/<id>`, else `geom:<first 20 hex of sha256>`
over the GeoJSON type and coordinates rounded to 7 decimal places. A test pins one
known hash so the scheme cannot change by accident.
