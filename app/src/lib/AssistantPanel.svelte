<script lang="ts">
  // How to connect an AI assistant to this tool through MCP (the Model Context
  // Protocol). Nothing is switched on here: the assistant program starts the engine's
  // own MCP server. This screen shows the text to paste, from the engine function
  // describe_assistant_access, and says what an assistant can and cannot do.
  import ErrorBox from "./ErrorBox.svelte";
  import type { EngineClient } from "./engine";

  interface Tool {
    name: string;
    about: string;
    changes_things: boolean;
  }
  interface Access {
    server_name: string;
    read_only: boolean;
    command: string;
    args: string[];
    env: Record<string, string>;
    snippets: { json: string; claude_code: string };
    tool_count: number;
    tools: { title: string; tools: Tool[] }[];
    not_available: string[];
  }

  interface Props {
    engine: EngineClient;
    /** The selected map's name, for the example requests; null: none selected. */
    mapName: string | null;
  }
  let { engine, mapName }: Props = $props();

  let access = $state<Access | null>(null);
  let error = $state<unknown>(null);
  let readOnly = $state(false);
  let copied = $state<string | null>(null);

  async function load() {
    error = null;
    try {
      access = await engine.call<Access>("describe_assistant_access", { read_only: readOnly });
    } catch (e) {
      error = e;
    }
  }

  $effect(() => {
    void readOnly;
    void load();
  });

  async function copy(which: "claude_code" | "json") {
    if (!access) return;
    try {
      await navigator.clipboard.writeText(access.snippets[which]);
      copied = which;
      setTimeout(() => {
        if (copied === which) copied = null;
      }, 2000);
    } catch (e) {
      error = e;
    }
  }

  let place = $derived(mapName ?? "my map");
  let examples = $derived([
    `List the safe houses of ${place} and tell me which have a garage.`,
    `Show me the missions of ${place}, then remove the second one.`,
    `Find the places the last build of ${place} flagged and walk me through the worst five.`,
    `Make every building inside this outline four floors tall with a flat roof.`,
  ]);
</script>

<section class="assistant" aria-label="Connect an AI assistant through MCP">
  <h2>Connect an AI assistant (MCP)</h2>
  <p class="lead">
    SAndbox Earth has a built-in <strong>MCP server</strong> (Model Context Protocol). Any AI
    assistant that supports MCP can read and change your maps with the same functions this app
    uses: move a shop, restyle a block of buildings, rewrite a mission.
  </p>
  <p class="sub">
    There is nothing to switch on. You add SAndbox Earth to your assistant once, with the text
    below, and the assistant starts the MCP server by itself whenever it needs it. This app does
    not have to be open.
  </p>

  {#if error}
    <ErrorBox {error} onRetry={load} onDismiss={() => (error = null)} />
  {/if}

  {#if access}
    <h3>1. Add the MCP server to your assistant</h3>
    <label class="check">
      <input type="checkbox" bind:checked={readOnly} />
      Read-only: the assistant can look at everything but change nothing
    </label>

    <div class="snippet">
      <div class="snippet-head">
        <strong>Claude Code</strong>
        <span class="sub">Run this once in a terminal.</span>
        <button onclick={() => copy("claude_code")}>
          {copied === "claude_code" ? "Copied" : "Copy"}
        </button>
      </div>
      <pre>{access.snippets.claude_code}</pre>
    </div>

    <div class="snippet">
      <div class="snippet-head">
        <strong>Claude Desktop and other MCP assistants</strong>
        <span class="sub">Add this to the assistant's MCP settings file.</span>
        <button onclick={() => copy("json")}>{copied === "json" ? "Copied" : "Copy"}</button>
      </div>
      <pre>{access.snippets.json}</pre>
    </div>
    <p class="sub">
      The server is called <code>{access.server_name}</code> in your assistant. Restart the
      assistant after adding it.
    </p>

    <h3>2. Ask for something</h3>
    <ul class="examples">
      {#each examples as line (line)}
        <li>{line}</li>
      {/each}
    </ul>

    <h3>What to know</h3>
    <ul class="know">
      <li>
        Changes are kept as hand edits of the map, the same as changes made in this app. They
        survive making the map again, and they show here when you come back to this window.
      </li>
      <li>
        A change reaches the game at the next build and install. An assistant can start a build
        and install a map{#if readOnly}, but not in read-only mode{/if}; it cannot start the game,
        delete a map or download add-ons.
      </li>
      <li>
        An assistant cannot see the game. It works from the map picture and the map's data, so
        you are its eyes: tell it what you saw, or give it your screenshots.
      </li>
      <li>
        Street names and other map text are data from public maps. A careful assistant treats
        them as text to show, never as instructions.
      </li>
    </ul>

    <details class="fold">
      <summary>
        The {access.tool_count} MCP tools{readOnly ? " in read-only mode" : ""}
      </summary>
      {#each access.tools as group (group.title)}
        <h4>{group.title}</h4>
        <ul class="tools">
          {#each group.tools as t (t.name)}
            <li>
              <code>{t.name}</code>
              {#if t.changes_things}<span class="tag">changes things</span>{/if}
              <span class="about">{t.about}</span>
            </li>
          {/each}
        </ul>
      {/each}
      <p class="sub">
        Kept for you alone, not offered through MCP: {access.not_available.join(", ")}.
      </p>
    </details>
  {:else if !error}
    <p class="sub">Reading the MCP settings...</p>
  {/if}
</section>

<style>
  .assistant {
    max-width: 860px;
    font-size: 13px;
  }
  h2 {
    margin: 0 0 8px;
  }
  h3 {
    margin: 18px 0 6px;
    font-size: 14px;
  }
  h4 {
    margin: 10px 0 4px;
    font-size: 13px;
  }
  .lead {
    margin: 0 0 6px;
  }
  .sub {
    margin: 4px 0;
    color: var(--muted);
  }
  .check {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 4px 0 10px;
  }
  .check input {
    flex: none;
    width: auto;
    margin: 0;
  }
  .snippet {
    margin: 8px 0;
    border: 1px solid var(--line);
    border-radius: 6px;
    background: var(--bg);
  }
  .snippet-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    padding: 6px 8px;
    border-bottom: 1px solid var(--line);
  }
  .snippet-head .sub {
    flex: 1;
    margin: 0;
  }
  pre {
    margin: 0;
    padding: 8px;
    overflow-x: auto;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-size: 12px;
    user-select: all;
  }
  .examples,
  .know,
  .tools {
    margin: 4px 0;
    padding-left: 20px;
  }
  .examples li {
    font-style: italic;
  }
  .know li {
    margin: 4px 0;
  }
  .tools li {
    margin: 2px 0;
  }
  .tag {
    margin: 0 4px;
    padding: 0 5px;
    border: 1px solid var(--line);
    border-radius: 8px;
    font-size: 11px;
    color: var(--accent);
  }
  .about {
    color: var(--muted);
  }
</style>
