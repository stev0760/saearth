// JSON-RPC 2.0 client for the engine's local WebSocket (see docs/decisions/0004).
// The UI holds no engine logic: it calls engine functions by name.

import { invoke, isTauri } from "@tauri-apps/api/core";

export type ProgressHandler = (fraction: number, message: string) => void;

/** The people-facing parts of an engine error (JSON-RPC error.data): why it
 *  happened, what the user can do, the technical text, and whether trying again can
 *  work. The wording comes from the engine; the UI only shows it. */
export interface ErrorData {
  why?: string;
  fix?: string;
  detail?: string;
  retryable?: boolean;
}

export class EngineError extends Error {
  constructor(
    readonly code: number,
    message: string,
    readonly data: ErrorData = {},
  ) {
    super(message);
    this.name = "EngineError";
  }
}

interface Pending {
  resolve: (value: unknown) => void;
  reject: (reason: Error) => void;
  onProgress?: ProgressHandler;
}

interface EngineEndpoint {
  state: "starting" | "ready" | "failed";
  url: string | null;
  error: string | null;
}

/** The error code of a call the user stopped (see the engine's rpc/server.py). */
export const CANCELLED = -32800;

export const isCancelled = (e: unknown) => e instanceof EngineError && e.code === CANCELLED;

const POLL_MS = 150;
const START_TIMEOUT_MS = 30_000;

/** Where the engine listens. The desktop shell starts it and tells us; in a plain
 *  browser (dev only) the address comes from VITE_ENGINE_URL. */
export async function resolveEngineUrl(): Promise<string> {
  if (!isTauri()) {
    const url = import.meta.env.VITE_ENGINE_URL as string | undefined;
    if (!url) {
      throw new Error("No engine address. Start the UI with: python tools/dev.py app web");
    }
    return url;
  }
  const deadline = Date.now() + START_TIMEOUT_MS;
  while (Date.now() < deadline) {
    const endpoint = await invoke<EngineEndpoint>("engine_endpoint");
    if (endpoint.state === "ready" && endpoint.url) return endpoint.url;
    if (endpoint.state === "failed") {
      throw new Error(endpoint.error ?? "The engine failed to start.");
    }
    await new Promise((done) => setTimeout(done, POLL_MS));
  }
  throw new Error("The engine did not start in time.");
}

export class EngineClient {
  private nextId = 1;
  private readonly pending = new Map<number, Pending>();
  onClose: (() => void) | null = null;

  private constructor(private readonly socket: WebSocket) {
    socket.addEventListener("message", (event) => this.receive(String(event.data)));
    socket.addEventListener("close", () => {
      for (const call of this.pending.values()) {
        call.reject(new Error("The connection to the engine was closed."));
      }
      this.pending.clear();
      this.onClose?.();
    });
  }

  static connect(url: string): Promise<EngineClient> {
    return new Promise((resolve, reject) => {
      const socket = new WebSocket(url);
      socket.addEventListener("open", () => resolve(new EngineClient(socket)), { once: true });
      socket.addEventListener(
        "error",
        () => reject(new Error("Could not connect to the engine.")),
        { once: true },
      );
    });
  }

  /** Call an engine function. When ``signal`` is aborted, the engine is asked to stop
   *  the call; it then stops at its next progress report and the promise rejects with
   *  an EngineError whose code is CANCELLED. */
  call<T>(
    method: string,
    params: Record<string, unknown> = {},
    onProgress?: ProgressHandler,
    signal?: AbortSignal,
  ) {
    return new Promise<T>((resolve, reject) => {
      const id = this.nextId++;
      this.pending.set(id, { resolve: resolve as (value: unknown) => void, reject, onProgress });
      this.socket.send(JSON.stringify({ jsonrpc: "2.0", id, method, params }));
      signal?.addEventListener(
        "abort",
        () => {
          if (this.pending.has(id)) {
            this.socket.send(JSON.stringify({ jsonrpc: "2.0", method: "cancel", params: { id } }));
          }
        },
        { once: true },
      );
    });
  }

  close() {
    this.socket.close();
  }

  private receive(raw: string) {
    const message = JSON.parse(raw);
    if (message.method === "progress") {
      const { id, fraction, message: text } = message.params;
      this.pending.get(id)?.onProgress?.(fraction, text);
      return;
    }
    const call = this.pending.get(message.id);
    if (!call) return;
    this.pending.delete(message.id);
    if (message.error) {
      call.reject(
        new EngineError(message.error.code, message.error.message, message.error.data ?? {}),
      );
    } else {
      call.resolve(message.result);
    }
  }
}
