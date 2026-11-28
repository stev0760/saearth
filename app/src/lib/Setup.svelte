<script lang="ts">
  // First-run setup: the checklist from get_setup_status. Every step is an engine
  // function named by the item ("action"); steps the user must do by hand come with
  // their instructions ("manual"). The UI writes nothing itself.
  import { onMount } from "svelte";
  import { EngineError, isCancelled, type EngineClient } from "./engine";
  import ErrorBox from "./ErrorBox.svelte";
  import { pickNative } from "./native";
  import PathPicker from "./PathPicker.svelte";
  import type { AddonOffer, SetupAction, SetupItem, SetupStatus } from "./types";

  interface Props {
    engine: EngineClient;
    onChange?: (status: SetupStatus) => void;
  }

  let { engine, onChange }: Props = $props();

  let status = $state<SetupStatus | null>(null);
  let loadError = $state<unknown>(null);
  let running = $state<{
    item: string;
    label: string;
    fraction: number;
    message: string;
    stop: AbortController | null;
  } | null>(null);
  // The add-on download whose details and consent question are open.
  let offering = $state<string | null>(null);
  let errors = $state<Record<string, unknown>>({});
  let done = $state<Record<string, string>>({});
  let picking = $state<{ item: SetupItem; action: SetupAction } | null>(null);
  let confirming = $state<{ item: SetupItem; action: SetupAction; path: string } | null>(null);
  let lastCall = $state<{
    item: SetupItem;
    action: SetupAction;
    path: string | null;
    params: Record<string, unknown> | null;
  } | null>(null);

  const STATE_LABEL: Record<SetupItem["state"], string> = {
    ok: "Done",
    todo: "To do",
    warning: "Check",
    problem: "Problem",
    blocked: "Waiting",
    info: "Note",
  };

  async function refresh() {
    try {
      status = await engine.call<SetupStatus>("get_setup_status");
      loadError = null;
      onChange?.(status);
    } catch (e) {
      loadError = e;
    }
  }

  onMount(() => {
    void refresh();
  });

  // Steps that can take long enough to want a Stop button.
  const STOPPABLE = new Set(["create_work_copy", "download_addon"]);
  const NEW_COPY_NAME = "SAndbox Earth work copy";

  async function start(item: SetupItem, action: SetupAction) {
    if (!action.needs) {
      if (action.confirm) confirming = { item, action, path: "" };
      else void run(item, action, null);
      return;
    }
    // The desktop app uses the system's own dialog; a browser uses the in-app picker.
    let native: string | null | undefined;
    try {
      native = await pickNative(
        action.needs,
        `${item.title}: ${action.label}`,
        action.suggest ?? item.path ?? null,
      );
    } catch {
      native = undefined;
    }
    if (native === undefined) {
      picking = { item, action };
      return;
    }
    if (native === null) return;
    let path = native;
    // A new work copy goes into a new folder inside the one chosen (the engine only
    // copies into a new or empty folder); the confirmation shows the full path.
    if (action.function === "create_work_copy" && !/[\\/]SAndbox Earth work copy$/.test(path)) {
      path = path.replace(/[\\/]+$/, "") + (path.includes("\\") ? "\\" : "/") + NEW_COPY_NAME;
    }
    pickedPath({ item, action }, path);
  }

  function pickedPath(current: { item: SetupItem; action: SetupAction }, path: string) {
    if (current.action.confirm) {
      confirming = { ...current, path };
    } else {
      void run(current.item, current.action, path);
    }
  }

  function picked(path: string) {
    const current = picking;
    picking = null;
    if (current) pickedPath(current, path);
  }

  async function run(
    item: SetupItem,
    action: SetupAction,
    path: string | null,
    params: Record<string, unknown> | null = null,
  ) {
    lastCall = { item, action, path, params };
    errors = { ...errors, [item.id]: null };
    stopped = { ...stopped, [item.id]: false };
    const stop = STOPPABLE.has(action.function) ? new AbortController() : null;
    running = { item: item.id, label: action.label, fraction: 0, message: "starting", stop };
    try {
      await engine.call(
        action.function,
        params ?? (path === null ? {} : { path }),
        (fraction, message) => {
          if (running) running = { ...running, fraction, message };
        },
        stop?.signal,
      );
      done = { ...done, [item.id]: "Done just now." };
    } catch (e) {
      if (isCancelled(e)) stopped = { ...stopped, [item.id]: true };
      else errors = { ...errors, [item.id]: e };
    } finally {
      running = null;
      await refresh();
    }
  }

  function skipStep(item: SetupItem) {
    const skip = item.skip;
    if (!skip) return;
    void run(item, { function: skip.function, label: skip.label }, null, {
      addon: skip.addon,
      skip: skip.skip,
    });
  }

  function download(item: SetupItem, offer: AddonOffer) {
    offering = null;
    void run(item, { function: offer.function, label: offer.label }, null, { addon: offer.id });
  }

  let stopped = $state<Record<string, boolean>>({});

  // Who made the map data, with licences and credit lines (data_credits), read on open.
  type Credit = {
    provider: string;
    licence: string;
    attribution: string;
    url: string;
    used_for: string;
  };
  let credits = $state<Credit[] | null>(null);
  let creditsError = $state<unknown>(null);
  async function loadCredits() {
    if (credits) return;
    try {
      credits = (await engine.call<{ credits: Credit[] }>("data_credits")).credits;
    } catch (e) {
      creditsError = e;
    }
  }
  const megabytes = (bytes: number) => `${(bytes / 1e6).toFixed(1)} MB`;

  // Offer "Try again" only where the engine says it can help (or the cause is unknown).
  const retryable = (e: unknown) => !(e instanceof EngineError) || e.data.retryable === true;

  async function setSearch(enabled: boolean) {
    try {
      await engine.call("set_place_search_online", { enabled });
    } finally {
      await refresh();
    }
  }

  let counts = $derived.by(() => {
    const required = status?.items.filter((i) => i.required) ?? [];
    // A warning that offers an action (an add-on to update) is not done yet.
    const finished = required.filter(
      (i) => i.state === "ok" || (i.state === "warning" && !i.action),
    );
    return { finished: finished.length, total: required.length };
  });
</script>

<section class="setup">
  <header>
    <h2>Set up the game</h2>
    {#if status}
      <span class="progress-text">{counts.finished} of {counts.total} steps done</span>
    {/if}
  </header>
  <p class="intro">
    You can look at maps without any of this. To play a map you make, SAndbox Earth needs your
    own copy of San Andreas (PC, version 1.0 US) and a few add-ons. Your game folder is only
    ever read; everything goes into a separate copy.
  </p>

  {#if loadError}
    <ErrorBox error={loadError} onRetry={refresh} />
  {/if}

  {#if status}
    <ol class="items">
      {#each status.items as item (item.id)}
        <li class="item {item.state}">
          <div class="row">
            <span class="badge {item.state}">{item.skipped ? "Skipped" : STATE_LABEL[item.state]}</span>
            <div class="text">
              <h3>{item.title}</h3>
              <p class="summary">{item.summary}</p>
            </div>
          </div>
          {#if item.path}<p class="path" title={item.path}>{item.path}</p>{/if}
          {#if item.explanation}<p class="explain">{item.explanation}</p>{/if}

          {#if item.download && item.state !== "ok"}
            {@const offer = item.download}
            <div class="offer">
              {#if offering === item.id}
                <h4>Download {offer.name} for you?</h4>
                <p>{offer.consent}</p>
                <dl>
                  <dt>File</dt>
                  <dd class="mono">{offer.file_name}, {megabytes(offer.size)}</dd>
                  <dt>Version</dt>
                  <dd>{offer.version}, by {offer.author}</dd>
                  <dt>From</dt>
                  <dd>
                    <a href={offer.release_page} target="_blank" rel="noreferrer noopener"
                      >{offer.release_page}</a
                    >
                  </dd>
                  <dt>License</dt>
                  <dd>
                    <a href={offer.licence_url} target="_blank" rel="noreferrer noopener"
                      >{offer.licence}</a
                    >
                  </dd>
                  <dt>Goes into</dt>
                  <dd>the work copy: {offer.installs}</dd>
                </dl>
                <details>
                  <summary>Checksum</summary>
                  <pre>SHA-256 {offer.sha256}</pre>
                </details>
                <div class="buttons">
                  <button class="primary" disabled={running !== null} onclick={() => download(item, offer)}>
                    Yes, download and install
                  </button>
                  <button onclick={() => (offering = null)}>No</button>
                </div>
              {:else}
                <p>
                  The tool can download {offer.name}
                  {offer.version} ({megabytes(offer.size)}, {offer.licence} licence) from its own
                  release page and install it{offer.cached ? " (already downloaded once)" : ""}.
                </p>
                <div class="buttons">
                  <button
                    class="primary"
                    disabled={running !== null}
                    onclick={() => (offering = item.id)}
                  >
                    Download it for me...
                  </button>
                </div>
              {/if}
            </div>
            {#if item.manual}
              <details class="by-hand">
                <summary>Or install a file you downloaded yourself</summary>
                <ol class="manual">
                  {#each item.manual.steps as step, k (k)}<li>{step}</li>{/each}
                </ol>
                {#each item.manual.links as link (link.url)}
                  <p class="link">
                    {link.label}:
                    <a href={link.url} target="_blank" rel="noreferrer noopener">{link.url}</a>
                  </p>
                {/each}
                {#if item.action && !(running && running.item === item.id)}
                  <div class="buttons">
                    <button disabled={running !== null} onclick={() => item.action && start(item, item.action)}>
                      {item.action.label}
                    </button>
                  </div>
                {/if}
              </details>
            {/if}
          {:else if item.manual && item.state !== "ok"}
            <ol class="manual">
              {#each item.manual.steps as step, k (k)}<li>{step}</li>{/each}
            </ol>
            {#each item.manual.links as link (link.url)}
              <p class="link">
                {link.label}:
                <a href={link.url} target="_blank" rel="noreferrer noopener">{link.url}</a>
              </p>
            {/each}
          {/if}

          {#if item.found && item.found.length > 0 && item.state === "todo"}
            <div class="found">
              <p>Found on this computer:</p>
              {#each item.found as folder (folder)}
                <button
                  class="primary"
                  disabled={running !== null}
                  onclick={() =>
                    run(item, { function: "set_game_folder", label: "Use this folder" }, folder)}
                >
                  Use {folder}
                </button>
              {/each}
            </div>
          {/if}

          {#if running && running.item === item.id}
            <div class="running">
              <div class="bar"><span style:width="{Math.round(running.fraction * 100)}%"></span></div>
              <p>{running.label}: {running.message}</p>
              {#if running.stop}
                <div class="buttons">
                  <button
                    disabled={running.stop.signal.aborted}
                    onclick={() => {
                      running?.stop?.abort();
                      if (running) running = { ...running, message: "stopping..." };
                    }}
                  >
                    {running.stop.signal.aborted ? "Stopping..." : "Stop"}
                  </button>
                </div>
              {/if}
            </div>
          {:else}
            <div class="buttons">
              {#if item.action && !(item.download && item.state !== "ok")}
                <button
                  class:primary={item.state !== "ok"}
                  disabled={running !== null}
                  onclick={() => item.action && start(item, item.action)}
                >
                  {item.action.label}
                </button>
              {/if}
              {#if item.alternative && item.state !== "ok"}
                <button
                  disabled={running !== null}
                  onclick={() => item.alternative && start(item, item.alternative)}
                >
                  {item.alternative.label}
                </button>
              {/if}
              {#if item.skip}
                <button class="skip" disabled={running !== null} onclick={() => skipStep(item)}>
                  {item.skip.label}
                </button>
              {/if}
            </div>
            {#if item.skip?.skip}
              <p class="explain">
                Recommended. If you skip it, the step counts as done, but the game may crash when a
                car explodes. You can undo the skip here at any time.
              </p>
            {/if}
          {/if}

          {#if confirming && confirming.item.id === item.id}
            <div class="confirm">
              <p>{confirming.action.confirm}</p>
              {#if confirming.path}<p class="path">{confirming.path}</p>{/if}
              <div class="buttons">
                <button
                  class="primary"
                  onclick={() => {
                    const c = confirming;
                    confirming = null;
                    if (c) void run(c.item, c.action, c.path || null);
                  }}>Start</button
                >
                <button onclick={() => (confirming = null)}>Cancel</button>
              </div>
            </div>
          {/if}

          {#if errors[item.id]}
            <ErrorBox
              error={errors[item.id]}
              onRetry={lastCall && lastCall.item.id === item.id && retryable(errors[item.id])
                ? () =>
                  lastCall && run(lastCall.item, lastCall.action, lastCall.path, lastCall.params)
                : null}
              onDismiss={() => (errors = { ...errors, [item.id]: null })}
            />
          {:else if stopped[item.id]}
            <p class="explain">
              Stopped. Start it again to go on; anything left unfinished is replaced then.
            </p>
          {:else if done[item.id] && item.state === "ok"}
            <p class="done">{done[item.id]}</p>
          {/if}

          {#if item.detail}
            <details><summary>Details</summary><pre>{item.detail}</pre></details>
          {/if}
        </li>
      {/each}
    </ol>

    <div class="prefs">
      <h3>Place search</h3>
      <label class="check">
        <input
          type="checkbox"
          checked={status.place_search_online}
          onchange={(event) => setSearch((event.currentTarget as HTMLInputElement).checked)}
        />
        Look up place names online (one search at the public OpenStreetMap search service each
        time you press Search)
      </label>
      <p class="explain">
        When this is off, type coordinates or pan the map and click instead.
      </p>
      <p class="explain">
        Your maps are kept in <span class="mono">{status.library}</span>{#if status.settings_file},
          your choices in <span class="mono">{status.settings_file}</span>{/if}.
      </p>
    </div>

    <details class="prefs credits" ontoggle={loadCredits}>
      <summary><h3>Map data and credits</h3></summary>
      <p class="explain">
        A map is built from open data downloaded on this computer. These are its makers, the
        license of each and the credit it asks for. Built maps are for your own play; share
        recipes, not built maps.
      </p>
      {#if creditsError}<ErrorBox error={creditsError} />{/if}
      {#if credits}
        <ul class="credit-list">
          {#each credits as c (c.provider + c.attribution)}
            <li>
              <strong>{c.provider}</strong>
              <span class="explain">For: {c.used_for}</span>
              <span>{c.attribution}</span>
              <span class="explain">
                Licence: {c.licence}.
                <a href={c.url} target="_blank" rel="noreferrer noopener">{c.url}</a>
              </span>
            </li>
          {/each}
        </ul>
      {/if}
    </details>
  {/if}
</section>

{#if picking}
  <PathPicker
    {engine}
    title={picking.action.label}
    mode={picking.action.needs ?? "folder"}
    start={picking.action.suggest ?? null}
    confirmLabel={picking.action.function === "create_work_copy"
      ? "Make the copy here"
      : "Use this folder"}
    newFolderName={picking.action.function === "create_work_copy" ? "SAndbox Earth work copy" : null}
    onPick={picked}
    onCancel={() => (picking = null)}
  />
{/if}

<style>
  .setup {
    display: flex;
    flex-direction: column;
    gap: 12px;
    max-width: 760px;
    margin: 0 auto;
    padding: 18px 16px 40px;
  }
  header {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
  }
  h2 {
    margin: 0;
    font-size: 18px;
  }
  .progress-text {
    color: var(--muted);
    font-size: 13px;
  }
  .intro {
    margin: 0;
    color: var(--muted);
  }
  .items {
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .item {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 12px 14px;
    border: 1px solid var(--line);
    border-radius: 8px;
    background: var(--panel);
  }
  .item.blocked {
    opacity: 0.65;
  }
  .row {
    display: flex;
    gap: 12px;
    align-items: flex-start;
  }
  .text {
    min-width: 0;
  }
  h3 {
    margin: 0;
    font-size: 14px;
  }
  .summary,
  .explain,
  .path,
  .done,
  .link {
    margin: 0;
    font-size: 13px;
  }
  .summary {
    color: var(--text);
  }
  .explain,
  .link {
    color: var(--muted);
  }
  .path,
  .mono {
    font: 12px var(--mono);
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  .done {
    color: var(--ok);
  }
  .badge {
    flex: none;
    min-width: 64px;
    padding: 2px 8px;
    border-radius: 10px;
    text-align: center;
    font-size: 12px;
    font-weight: 600;
    background: var(--bg);
    color: var(--muted);
    border: 1px solid var(--line);
  }
  .badge.ok {
    color: var(--ok);
    border-color: var(--ok);
  }
  .badge.todo {
    color: var(--accent);
    border-color: var(--accent);
  }
  .badge.warning {
    color: #d8b44a;
    border-color: #d8b44a;
  }
  .badge.problem {
    color: var(--bad);
    border-color: var(--bad);
  }
  .manual {
    margin: 0;
    padding-left: 20px;
    font-size: 13px;
  }
  .link a {
    color: var(--ring);
    overflow-wrap: anywhere;
  }
  .found {
    display: flex;
    flex-direction: column;
    gap: 6px;
    align-items: flex-start;
  }
  .found p {
    margin: 0;
    font-size: 13px;
    color: var(--muted);
  }
  .found button {
    max-width: 100%;
    overflow-wrap: anywhere;
    text-align: left;
  }
  .buttons {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .running p {
    margin: 4px 0 0;
    font-size: 13px;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  .bar {
    height: 6px;
    border-radius: 3px;
    background: var(--bg);
    overflow: hidden;
  }
  .bar span {
    display: block;
    height: 100%;
    background: var(--accent);
    transition: width 0.2s;
  }
  .offer {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 10px;
    border: 1px solid var(--line);
    border-radius: 6px;
    background: var(--bg);
    font-size: 13px;
  }
  .offer h4 {
    margin: 0;
    font-size: 13px;
  }
  .offer p {
    margin: 0;
  }
  .offer dl {
    display: grid;
    grid-template-columns: max-content minmax(0, 1fr);
    gap: 2px 10px;
    margin: 0;
  }
  .offer dt {
    color: var(--muted);
  }
  .offer dd {
    margin: 0;
    overflow-wrap: anywhere;
  }
  .offer a,
  .by-hand a {
    color: var(--ring);
  }
  .by-hand {
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 13px;
  }
  .by-hand[open] {
    gap: 6px;
  }
  .by-hand .buttons {
    margin-top: 6px;
  }
  .confirm {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 10px;
    border: 1px dashed var(--accent);
    border-radius: 6px;
  }
  .confirm p {
    margin: 0;
    font-size: 13px;
  }
  details summary {
    cursor: pointer;
    font-size: 12px;
    color: var(--muted);
  }
  pre {
    margin: 4px 0 0;
    white-space: pre-wrap;
    font: 12px var(--mono);
    color: var(--muted);
  }
  .prefs {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 12px 14px;
    border: 1px solid var(--line);
    border-radius: 8px;
  }
  .check {
    display: flex;
    gap: 8px;
    align-items: flex-start;
    font-size: 13px;
  }
  .check input {
    width: auto;
    margin-top: 3px;
  }
  .credits summary {
    cursor: pointer;
  }
  .credits summary h3 {
    display: inline;
  }
  .credit-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 10px;
    font-size: 13px;
  }
  .credit-list li {
    display: flex;
    flex-direction: column;
    gap: 2px;
    overflow-wrap: anywhere;
  }
</style>
