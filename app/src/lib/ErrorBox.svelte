<script lang="ts">
  // Shows an engine error the way a person needs it: what went wrong, why, and what
  // to do, with the technical text behind a "Details" disclosure. All wording comes
  // from the engine (EngineError.data); this only lays it out.
  import { EngineError } from "./engine";

  interface Props {
    error: unknown;
    onRetry?: (() => void) | null;
    onDismiss?: (() => void) | null;
  }

  let { error, onRetry = null, onDismiss = null }: Props = $props();

  let parts = $derived.by(() => {
    if (error instanceof EngineError) {
      return {
        what: error.message,
        why: error.data.why ?? "",
        fix: error.data.fix ?? "",
        detail: error.data.detail ?? "",
        retryable: error.data.retryable ?? false,
        code: error.code,
      };
    }
    const text = error instanceof Error ? error.message : String(error);
    return { what: text, why: "", fix: "", detail: "", retryable: false, code: null };
  });

  // A report needs the whole error, not a screenshot of it: copy it as plain text.
  let copied = $state<"no" | "yes" | "failed">("no");
  async function copyDetails() {
    const text = [
      parts.what,
      parts.why,
      parts.detail,
      parts.code !== null ? `(engine error ${parts.code})` : "",
    ]
      .filter((line) => line)
      .join("\n\n");
    try {
      await navigator.clipboard.writeText(text);
      copied = "yes";
      setTimeout(() => (copied = "no"), 2000);
    } catch {
      copied = "failed";
    }
  }
</script>

<div class="error" role="alert">
  <p class="what">{parts.what}</p>
  {#if parts.why}<p>{parts.why}</p>{/if}
  {#if parts.fix}<p class="fix"><strong>What you can do:</strong> {parts.fix}</p>{/if}
  {#if parts.detail || parts.code !== null}
    <details>
      <summary>Details</summary>
      <pre>{parts.detail}{parts.code !== null ? `\n(engine error ${parts.code})` : ""}</pre>
      <button class="copy" onclick={copyDetails}>{copied === "yes" ? "Copied" : "Copy details"}</button>
      {#if copied === "failed"}
        <p class="copy-failed">Could not copy: select the text above and copy it by hand.</p>
      {/if}
    </details>
  {/if}
  {#if onRetry || onDismiss}
    <div class="buttons">
      {#if onRetry}<button onclick={onRetry}>Try again</button>{/if}
      {#if onDismiss}<button onclick={onDismiss}>Close</button>{/if}
    </div>
  {/if}
</div>

<style>
  .error {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 10px 12px;
    border: 1px solid color-mix(in srgb, var(--bad) 60%, var(--line));
    border-radius: 6px;
    background: color-mix(in srgb, var(--bad) 10%, var(--panel));
    font-size: 13px;
    overflow-wrap: anywhere;
  }
  p {
    margin: 0;
  }
  .what {
    font-weight: 600;
    color: var(--text);
  }
  .fix strong {
    font-weight: 600;
  }
  details {
    color: var(--muted);
  }
  summary {
    cursor: pointer;
    font-size: 12px;
  }
  pre {
    margin: 6px 0 0;
    white-space: pre-wrap;
    font: 12px var(--mono);
  }
  .copy {
    margin-top: 6px;
    font-size: 12px;
  }
  .buttons {
    display: flex;
    gap: 8px;
  }
</style>
