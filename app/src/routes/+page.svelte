<script lang="ts">
  // The app's screens: the library (maps and a 2D view of the selected area), the
  // first-run setup checklist, the new map wizard and the world map of one map.
  import { onMount } from "svelte";
  import AreaMap from "$lib/AreaMap.svelte";
  import BuildPanel from "$lib/BuildPanel.svelte";
  import ErrorBox from "$lib/ErrorBox.svelte";
  import AssistantPanel from "$lib/AssistantPanel.svelte";
  import GangEditor from "$lib/GangEditor.svelte";
  import MoneyPanel from "$lib/MoneyPanel.svelte";
  import StoryPanel from "$lib/StoryPanel.svelte";
  import NewMapWizard from "$lib/NewMapWizard.svelte";
  import Setup from "$lib/Setup.svelte";
  import WorldMap from "$lib/WorldMap.svelte";
  import { EngineClient, resolveEngineUrl } from "$lib/engine";
  import { openLinksInBrowser } from "$lib/native";
  import type {
    Area,
    AreaOverlay,
    InstalledMaps,
    MapSummary,
    Ping,
    SetupStatus,
  } from "$lib/types";

  type Status = "connecting" | "ready" | "failed";
  type View = "library" | "setup" | "wizard" | "assistant";

  let status = $state<Status>("connecting");
  let statusError = $state<unknown>(null);
  // The connection dropped (the computer slept, the page reloaded its engine link) and
  // the app is connecting again; the engine and a build in it keep running meanwhile.
  let reconnecting = $state(false);
  const RECONNECT_TRIES = 20;
  const RECONNECT_MS = 1500;
  let engine = $state<EngineClient | null>(null);
  let info = $state<Ping | null>(null);
  let view = $state<View>("library");
  // A library map whose data the wizard downloads, or null for a new map.
  let resume = $state<MapSummary | null>(null);
  // The wizard step to reopen when its world map is closed, or null.
  let resumeStep = $state<"done" | "build" | null>(null);
  $effect(() => {
    if (view !== "wizard") resumeStep = null;
  });
  let setup = $state<SetupStatus | null>(null);

  let maps = $state<MapSummary[]>([]);
  let listError = $state<unknown>(null);
  let selectedId = $state<string | null>(null);
  let overlay = $state<AreaOverlay | null>(null);
  // The map whose outline `overlay` is.
  let overlayMap = $state<string | null>(null);
  // The map whose world map is open, or null.
  let worldMapId = $state<string | null>(null);
  let worldMapLayer = $state<string | null>(null);
  let worldMapFilter = $state<string | null>(null);

  let selected = $derived(maps.find((m) => m.map_id === selectedId) ?? null);
  let setupLeft = $derived(
    setup?.items.filter(
      (i) =>
        i.required &&
        !["ok", "info"].includes(i.state) &&
        !(i.state === "warning" && !i.action),
    ).length ?? 0,
  );

  let area = $derived.by<Area | null>(() => {
    if (!selected) return null;
    const { center, core_km, ring_km } = selected.recipe;
    return { lat: center[0], lon: center[1], core_km, ring_km };
  });

  // Rename and delete of the selected map: which one is open, and its error.
  let editing = $state<"rename" | "delete" | null>(null);
  let newName = $state("");
  let editError = $state<unknown>(null);
  let editBusy = $state(false);

  function startEdit(kind: "rename" | "delete") {
    editing = kind;
    editError = null;
    newName = selected?.recipe.name ?? "";
  }

  async function renameSelected(event: SubmitEvent) {
    event.preventDefault();
    if (!engine || !selected || !newName.trim()) return;
    editBusy = true;
    try {
      await engine.call("rename_map", { map_id: selected.map_id, name: newName.trim() });
      editing = null;
      await refresh();
    } catch (e) {
      editError = e;
    } finally {
      editBusy = false;
    }
  }

  async function deleteSelected() {
    if (!engine || !selected) return;
    editBusy = true;
    try {
      await engine.call("delete_map", { map_id: selected.map_id });
      editing = null;
      await refresh();
      selectedId = maps[0]?.map_id ?? null;
    } catch (e) {
      editError = e;
    } finally {
      editBusy = false;
    }
  }

  $effect(() => {
    // A different map was selected: close the rename or delete box.
    void selectedId;
    editing = null;
    moreOpen = false;
    removing = null;
  });

  onMount(() => openLinksInBrowser());

  // Changes made outside this window (an assistant through MCP, the command line)
  // show when the window is used again.
  onMount(() => {
    const onFocus = () => {
      if (!engine || status !== "ready" || view !== "library") return;
      void refresh();
      void refreshInstalled();
    };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  });

  let leaving = false;

  async function openEngine(): Promise<EngineClient> {
    const client = await EngineClient.connect(await resolveEngineUrl());
    client.onClose = () => {
      if (!leaving) void reconnect();
    };
    return client;
  }

  // The connection can drop while the engine keeps running (a computer that slept).
  // Connect again: a build that was running carries on, and its panel picks it up.
  async function reconnect() {
    engine = null;
    status = "connecting";
    reconnecting = true;
    for (let attempt = 0; attempt < RECONNECT_TRIES && !leaving; attempt++) {
      await new Promise((done) => setTimeout(done, RECONNECT_MS));
      try {
        const client = await openEngine();
        if (leaving) return client.close();
        info = await client.call<Ping>("ping");
        engine = client;
        status = "ready";
        reconnecting = false;
        await refresh();
        await refreshInstalled();
        return;
      } catch {
        // The engine may still be waking up: try again.
      }
    }
    reconnecting = false;
    status = "failed";
    statusError = new Error(
      "The connection to the engine was lost and could not be made again. Close and restart SAndbox Earth; your maps are kept.",
    );
  }

  onMount(() => {
    let closed = false;
    (async () => {
      try {
        const client = await openEngine();
        if (closed) return client.close();
        info = await client.call<Ping>("ping");
        engine = client;
        status = "ready";
        await refresh();
        selectedId = maps[0]?.map_id ?? null;
        setup = await client.call<SetupStatus>("get_setup_status").catch(() => null);
        // First run: no game folder chosen yet, so open the setup checklist first.
        if (setup?.items.some((i) => i.id === "game_folder" && i.state !== "ok")) view = "setup";
        await refreshInstalled();
      } catch (error) {
        status = "failed";
        statusError = error;
      }
    })();
    return () => {
      closed = true;
      leaving = true;
      engine?.close();
    };
  });

  async function refresh() {
    if (!engine) return;
    try {
      maps = (await engine.call<{ maps: MapSummary[] }>("list_maps")).maps;
      listError = null;
    } catch (error) {
      listError = error;
    }
  }

  let overlayRequest = 0;
  $effect(() => {
    const client = engine;
    const current = area;
    const request = ++overlayRequest;
    const forMap = selectedId;
    if (!client || !current) {
      overlay = null;
      return;
    }
    client
      .call<AreaOverlay>("area_overlay", { ...current })
      .then((result) => {
        if (request !== overlayRequest) return;
        overlay = result;
        // The view refits when this changes: set together with the outline it
        // belongs to, so it never fits the previous map's outline.
        overlayMap = forMap;
      })
      .catch(() => {
        if (request === overlayRequest) overlay = null;
      });
  });

  // Maps installed in the game copy: which one the game loads, switch, remove.
  let installedMaps = $state<InstalledMaps | null>(null);
  let installedError = $state<unknown>(null);
  let switchBusy = $state(false);
  let removing = $state<string | null>(null);
  let panelKey = $state(0);
  let storyStamp = $state(0);

  async function refreshInstalled() {
    if (!engine) return;
    try {
      installedMaps = await engine.call<InstalledMaps>("list_installed_maps");
      installedError = null;
    } catch {
      installedMaps = null; // no game copy yet: the section is hidden
    }
  }

  async function switchTo(mapId: string | null) {
    if (!engine) return;
    switchBusy = true;
    installedError = null;
    try {
      if (mapId) await engine.call("activate_map", { map_id: mapId });
      else await engine.call("deactivate_map");
      await refreshInstalled();
      panelKey += 1;
    } catch (e) {
      installedError = e;
    } finally {
      switchBusy = false;
    }
  }

  async function playInstalled(mapId: string) {
    if (!engine) return;
    switchBusy = true;
    installedError = null;
    try {
      if (installedMaps?.active !== mapId) await engine.call("activate_map", { map_id: mapId });
      await engine.call("launch_game");
      await refreshInstalled();
      panelKey += 1;
    } catch (e) {
      installedError = e;
    } finally {
      switchBusy = false;
    }
  }

  async function removeInstalled(mapId: string) {
    if (!engine) return;
    switchBusy = true;
    installedError = null;
    try {
      await engine.call("remove_installed_map", { map_id: mapId });
      removing = null;
      await refreshInstalled();
      panelKey += 1;
    } catch (e) {
      installedError = e;
    } finally {
      switchBusy = false;
    }
  }

  // Back in the Library: an install may have happened in the wizard, and Setup may have
  // pointed the app at another folder of maps. Read both lists again.
  $effect(() => {
    if (view === "library" && engine) {
      void refresh();
      void refreshInstalled();
    }
  });

  const gb = (bytes: number | null) => (bytes ? `${(bytes / 1e9).toFixed(1)} GB` : "");

  // What the game copy holds: the map the game loads now, each library map's place in
  // the game, and installed maps that are no longer in the library.
  let activeMap = $derived(installedMaps?.maps.find((m) => m.active) ?? null);
  const inGame = (mapId: string) => installedMaps?.maps.find((m) => m.map_id === mapId) ?? null;
  let selectedInGame = $derived(selected ? inGame(selected.map_id) : null);
  let strays = $derived(
    installedMaps?.maps.filter((m) => !maps.some((x) => x.map_id === m.map_id)) ?? [],
  );
  let moreOpen = $state(false);

  async function created(mapId: string) {
    await refresh();
    selectedId = mapId;
  }

  const coordinate = (value: number, positive: string, negative: string) =>
    `${Math.abs(value).toFixed(4)}° ${value >= 0 ? positive : negative}`;
</script>

{#if engine && worldMapId}
  <div class="full">
    <WorldMap
      {engine}
      mapId={worldMapId}
      mapName={maps.find((m) => m.map_id === worldMapId)?.recipe.name ?? worldMapId}
      showLayer={worldMapLayer}
      showFilter={worldMapFilter}
      onBack={() => {
        worldMapId = null;
        worldMapLayer = null;
        worldMapFilter = null;
      }}
    />
  </div>
{:else}
  <div class="page">
    <header>
      <h1>SAndbox Earth</h1>
      <nav>
        <button class:active={view === "library"} onclick={() => (view = "library")}>
          Library
        </button>
        <button
          class:active={view === "setup"}
          disabled={status !== "ready"}
          onclick={() => (view = "setup")}
        >
          Setup{#if setupLeft > 0}<span class="count">{setupLeft}</span>{/if}
        </button>
        <button
          class:active={view === "assistant"}
          disabled={status !== "ready"}
          title="Connect an AI assistant to your maps through the built-in MCP server"
          onclick={() => (view = "assistant")}
        >
          Assistant (MCP)
        </button>
      </nav>
      {#if status === "ready" && installedMaps}
        <button
          class="nowplaying"
          title="The map the game loads when it starts. Select it to play or change it."
          disabled={!activeMap || !maps.some((m) => m.map_id === activeMap?.map_id)}
          onclick={() => {
            if (activeMap) selectedId = activeMap.map_id;
            view = "library";
          }}
        >
          <span class="dot" class:on={!!activeMap}></span>
          {activeMap ? `In the game: ${activeMap.name}` : "No map switched on in the game"}
        </button>
      {/if}
      <span class="status {status}">
        {#if status === "ready" && info}
          <span
            title="SAndbox Earth {info.version}, map builder {info.generator_version}: a map built by an older builder shows as out of date in the Library"
            >Version {info.version}</span
          >
        {:else if status === "connecting" && reconnecting}
          Connection lost; connecting again...
        {:else if status === "connecting"}
          Starting engine...
        {:else}
          Engine unavailable
        {/if}
      </span>
    </header>

    {#if status === "failed"}
      <div class="center">
        <ErrorBox error={statusError} />
      </div>
    {:else if engine && view === "setup"}
      <div class="scroll">
        <Setup {engine} onChange={(s) => (setup = s)} />
      </div>
    {:else if engine && view === "assistant"}
      <div class="scroll">
        <AssistantPanel {engine} mapName={selected?.recipe.name ?? null} />
      </div>
    {:else if engine && view === "wizard"}
      <div class="body">
        <NewMapWizard
          {engine}
          {resume}
          {resumeStep}
          setupReady={setup?.ready_to_build ?? false}
          onCancel={() => (view = "library")}
          onCreated={created}
          onOpenWorldMap={(id, at, layer, filter) => {
            // Closing the world map comes back to the wizard at the same step.
            const map = maps.find((m) => m.map_id === id) ?? null;
            if (map) {
              resume = map;
              resumeStep = at;
            } else {
              view = "library";
            }
            worldMapLayer = layer ?? null;
            worldMapFilter = filter ?? null;
            worldMapId = id;
          }}
          onOpenSetup={() => (view = "setup")}
        />
      </div>
    {:else}
      <div class="shell">
        <aside>
          <div class="heading">
            <h2>Library</h2>
            <button
              class="primary"
              disabled={status !== "ready"}
              onclick={() => {
                resume = null;
                view = "wizard";
              }}
            >
              New map
            </button>
          </div>

          {#if installedError}
            <ErrorBox error={installedError} onDismiss={() => (installedError = null)} />
          {/if}
          {#if installedMaps && status === "ready" && strays.length > 0}
            <section class="ingame found" aria-label="Maps found in your game copy">
              <h3>Found in your game copy</h3>
              <p class="small">
                {strays.length === 1 ? "This map is" : "These maps are"} installed in the game copy
                but not kept in this library. You can play {strays.length === 1 ? "it" : "them"} as
                {strays.length === 1 ? "it is" : "they are"}. To change or build
                {strays.length === 1 ? "it" : "them"} again, point the app at the folder
                {strays.length === 1 ? "it was" : "they were"} made in:
                <button class="linkish" onclick={() => (view = "setup")}
                  >Setup, "Where your maps are kept"</button
                >.
              </p>
              <ul>
                {#each strays as m (m.map_id)}
                  <li class:active={m.active}>
                    <span>
                      <strong>{m.name}</strong>
                      <span class="small"
                        >{m.active ? "the game loads this map" : "switched off"}, {gb(m.bytes)}</span
                      >
                    </span>
                    <span class="row-actions">
                      <button class="primary" disabled={switchBusy} onclick={() => playInstalled(m.map_id)}>
                        Play
                      </button>
                      {#if m.active}
                        <button disabled={switchBusy} onclick={() => switchTo(null)}>Switch off</button>
                      {:else}
                        <button disabled={switchBusy} onclick={() => switchTo(m.map_id)}>Switch on</button>
                      {/if}
                      <button class="danger" disabled={switchBusy} onclick={() => removeInstalled(m.map_id)}>
                        Remove
                      </button>
                    </span>
                  </li>
                {/each}
              </ul>
            </section>
          {/if}
          {#if status === "connecting"}
            <p class="notice">Waiting for the engine.</p>
          {:else if listError}
            <ErrorBox error={listError} onRetry={refresh} />
          {:else if maps.length === 0}
            <div class="welcome">
              <h3>Welcome</h3>
              <p>
                SAndbox Earth turns a real place, up to 6 x 6 km, into a sandbox map for San
                Andreas.
              </p>
              <ol>
                <li>
                  <button
                    class="primary"
                    onclick={() => {
                      resume = null;
                      view = "wizard";
                    }}>Make a map</button
                  >
                  Pick a place, download its map data and look at it. No game needed for this.
                </li>
                <li>
                  <button onclick={() => (view = "setup")}>Set up the game</button>
                  Needed later, to play your maps.
                </li>
              </ol>
            </div>
          {:else}
            <ul class="maps">
              {#each maps as map (map.map_id)}
                <li>
                  <button
                    class="map-row"
                    class:selected={map.map_id === selectedId}
                    title="{coordinate(map.recipe.center[0], 'N', 'S')}, {coordinate(
                      map.recipe.center[1],
                      'E',
                      'W',
                    )}"
                    onclick={() => (selectedId = map.map_id)}
                  >
                    <strong>{map.recipe.name}</strong>
                    {#if inGame(map.map_id)?.active}
                      <span class="chip on">In the game now</span>
                    {:else if inGame(map.map_id)}
                      <span class="chip">Installed</span>
                    {:else}
                      <span>{map.recipe.core_km} km box, {map.recipe.ring_km} km ring</span>
                    {/if}
                  </button>
                </li>
              {/each}
            </ul>
          {/if}

          {#if selected && engine && status === "ready"}
            <h3 class="selname">{selected.recipe.name}</h3>
            {#key `${selected.map_id}-${panelKey}`}
              <BuildPanel
                {engine}
                mapId={selected.map_id}
                mapName={selected.recipe.name}
                onOpenWorldMap={(id, layer, filter) => {
                  worldMapLayer = layer ?? null;
                  worldMapFilter = filter ?? null;
                  worldMapId = id;
                }}
                onOpenSetup={() => (view = "setup")}
                onInstalled={refreshInstalled}
                onDownloadData={() => {
                  resume = selected;
                  view = "wizard";
                }}
              />
            {/key}
            <GangEditor {engine} mapId={selected.map_id} />
            <!-- A story or money change changes the build plan (and whether saves carry
              over) and what the story pays: read both panels again. -->
            <StoryPanel
              {engine}
              mapId={selected.map_id}
              onChanged={() => {
                panelKey += 1;
                storyStamp += 1;
              }}
            />
            <MoneyPanel
              {engine}
              mapId={selected.map_id}
              stamp={storyStamp}
              onChanged={() => (panelKey += 1)}
            />
            <p class="mcp-hint">
              An AI assistant can make these changes too, through MCP.
              <button class="linkish" onclick={() => (view = "assistant")}>How to connect one</button>
            </p>
            <div class="row-actions">
              <button onclick={() => (worldMapId = selected.map_id)}>Open world map</button>
              <button onclick={() => (moreOpen = !moreOpen)} aria-expanded={moreOpen}>
                {moreOpen ? "Less" : "More"}
              </button>
            </div>
            {#if moreOpen}
              <div class="row-actions more">
                <button
                  onclick={() => {
                    resume = selected;
                    view = "wizard";
                  }}
                >
                  Download data
                </button>
                <button onclick={() => startEdit("rename")} disabled={editBusy}>Rename</button>
                {#if selectedInGame?.active}
                  <button disabled={switchBusy} onclick={() => switchTo(null)}>
                    Switch off in the game
                  </button>
                {/if}
                {#if selectedInGame}
                  <button
                    class="danger"
                    disabled={switchBusy}
                    onclick={() => (removing = selected.map_id)}
                  >
                    Remove from the game
                  </button>
                {/if}
                <button class="danger" onclick={() => startEdit("delete")} disabled={editBusy}>
                  Delete map
                </button>
              </div>
              {#if selectedInGame && removing === selected.map_id}
                <div class="edit-box warn" role="alertdialog" aria-label="Remove from the game copy">
                  <p><strong>Remove "{selected.recipe.name}" from the game copy?</strong></p>
                  <p class="small">
                    This frees {gb(selectedInGame.bytes)}. The map and its build stay in the
                    library; you can install it again.
                  </p>
                  <div class="row-actions">
                    <button
                      class="danger"
                      disabled={switchBusy}
                      onclick={() => removeInstalled(selected.map_id)}
                    >
                      Remove
                    </button>
                    <button onclick={() => (removing = null)}>Keep it</button>
                  </div>
                </div>
              {/if}
            {/if}
            {#if editing === "rename"}
              <form class="edit-box" onsubmit={renameSelected}>
                <label for="rename-input">New name (any language)</label>
                <input id="rename-input" bind:value={newName} maxlength="120" />
                <p class="small">
                  Only the name changes. The map keeps its folder ({selected.map_id}), its edits
                  and its downloaded data.
                </p>
                <div class="row-actions">
                  <button class="primary" type="submit" disabled={editBusy || !newName.trim()}>
                    Save name
                  </button>
                  <button type="button" onclick={() => (editing = null)}>Cancel</button>
                </div>
              </form>
            {:else if editing === "delete"}
              <div class="edit-box warn" role="alertdialog" aria-label="Delete map">
                <p><strong>Delete "{selected.recipe.name}" from the library?</strong></p>
                <p class="small">
                  This removes the map's folder with its settings, hand edits and build output. It
                  cannot be undone. Downloaded map data stays (other maps of the same place use
                  it). Your game folder and the work copy are not touched.
                </p>
                <div class="row-actions">
                  <button class="danger" onclick={deleteSelected} disabled={editBusy}>
                    Delete the map
                  </button>
                  <button onclick={() => (editing = null)}>Keep it</button>
                </div>
              </div>
            {/if}
            {#if editError}
              <ErrorBox error={editError} onDismiss={() => (editError = null)} />
            {/if}
          {/if}
          {#if installedMaps && status === "ready" && installedMaps.spikes.length > 0}
            <section class="ingame" aria-label="Also in the game copy">
              <h3>Also in the game copy</h3>
              {#if installedMaps.spikes.length > 0}
                <p class="small">
                  Development test folders: {installedMaps.spikes.join(", ")} (switching a map on
                  removes them).
                </p>
              {/if}
            </section>
          {/if}
          {#if setup && setupLeft > 0 && maps.length > 0}
            <p class="notice">
              The game is not set up yet ({setupLeft} step{setupLeft === 1 ? "" : "s"} left). You can
              look at maps meanwhile.
              <button class="linkish" onclick={() => (view = "setup")}>Open setup</button>
            </p>
          {/if}
        </aside>

        <main>
          <AreaMap {overlay} fitKey={overlayMap} />
        </main>
      </div>
    {/if}
  </div>
{/if}

<style>
  .chip {
    flex: none;
    padding: 0 6px;
    border: 1px solid var(--line);
    border-radius: 9px;
    font-size: 11px;
    color: var(--muted);
  }
  .chip.on {
    border-color: var(--ok);
    color: var(--ok);
  }
  .nowplaying {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    margin-left: auto;
    padding: 3px 10px;
    border: 1px solid var(--line);
    border-radius: 12px;
    background: transparent;
    color: var(--text);
    font-size: 12px;
    max-width: 40vw;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .nowplaying:disabled {
    color: var(--muted);
    cursor: default;
  }
  .nowplaying .dot {
    flex: none;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--muted);
  }
  .nowplaying .dot.on {
    background: var(--ok);
  }
  .more {
    padding-top: 2px;
  }
  .ingame {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 10px;
    border: 1px solid var(--line);
    border-radius: 6px;
  }
  .ingame.found {
    margin: 0 0 12px;
    padding: 8px 10px;
    border: 1px solid var(--accent);
    border-radius: 6px;
  }
  .ingame h3 {
    margin: 0;
    font-size: 14px;
  }
  .ingame ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .ingame li {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 6px 8px;
    background: var(--panel);
    border-left: 3px solid var(--line);
  }
  .ingame li.active {
    border-left-color: var(--ok);
  }
  .ingame .small {
    display: block;
    color: var(--muted);
    font-size: 12px;
  }
  .edit-box {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 10px;
    border: 1px solid var(--line);
    border-radius: 6px;
    background: var(--panel);
  }
  .edit-box.warn {
    border-color: var(--bad);
  }
  .edit-box p,
  .edit-box label {
    margin: 0;
    font-size: 13px;
  }
  .edit-box .small {
    color: var(--muted);
    font-size: 12px;
    overflow-wrap: anywhere;
  }
  button.danger {
    color: var(--bad);
    border-color: var(--bad);
  }
  .full {
    height: 100vh;
  }
  .page {
    display: flex;
    flex-direction: column;
    height: 100vh;
  }
  header {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 8px 14px;
    border-bottom: 1px solid var(--line);
    background: var(--panel);
    flex-wrap: wrap;
  }
  h1 {
    margin: 0;
    font-size: 15px;
    font-weight: 650;
    letter-spacing: 0.02em;
  }
  nav {
    display: flex;
    gap: 4px;
  }
  nav button {
    border-color: transparent;
    background: transparent;
    color: var(--muted);
  }
  nav button.active {
    color: var(--text);
    border-color: var(--line);
    background: var(--bg);
  }
  .count {
    display: inline-block;
    min-width: 18px;
    margin-left: 6px;
    padding: 0 5px;
    border-radius: 9px;
    background: var(--accent);
    color: #1b1f24;
    font-size: 11px;
    font-weight: 700;
    text-align: center;
  }
  .status {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    margin-left: auto;
    font-size: 12px;
    color: var(--muted);
  }
  .status::before {
    content: "";
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--muted);
  }
  .status.ready::before {
    background: var(--ok);
  }
  .status.failed::before {
    background: var(--bad);
  }
  .center {
    max-width: 640px;
    margin: 40px auto;
    padding: 0 16px;
  }
  .scroll {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
  }
  .body {
    flex: 1 1 auto;
    min-height: 0;
  }
  .shell {
    flex: 1 1 auto;
    min-height: 0;
    display: grid;
    grid-template: "aside main" minmax(0, 1fr) / clamp(320px, 26vw, 440px) minmax(0, 1fr);
  }
  aside {
    grid-area: aside;
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 14px;
    overflow-y: auto;
    border-right: 1px solid var(--line);
    background: var(--panel);
  }
  main {
    grid-area: main;
    min-height: 0;
  }
  .heading {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  h2,
  h3 {
    margin: 0;
    font-size: 13px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
  }
  .welcome {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .welcome p {
    margin: 0;
  }
  .welcome ol {
    display: flex;
    flex-direction: column;
    gap: 12px;
    margin: 0;
    padding: 0;
    list-style: none;
    font-size: 13px;
    color: var(--muted);
  }
  .welcome li button {
    display: block;
    margin-bottom: 4px;
  }
  .maps {
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin: 0;
    padding: 0;
    list-style: none;
    /* A long library scrolls on its own, so the selected map's state stays in view. */
    max-height: 40vh;
    overflow-y: auto;
    flex: none;
  }
  .selname {
    margin: 6px 0 0;
    font-size: 15px;
  }
  .map-row {
    display: flex;
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    width: 100%;
    padding: 6px 10px;
    text-align: left;
    background: var(--bg);
    overflow-wrap: anywhere;
  }
  .map-row strong {
    font-weight: 600;
    color: var(--text);
  }
  .map-row span {
    font-size: 12px;
    color: var(--muted);
  }
  .map-row.selected {
    border-color: var(--accent);
    box-shadow: inset 3px 0 0 var(--accent);
  }
  .notice {
    margin: 0;
    font-size: 13px;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  .row-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .linkish {
    padding: 0 4px;
    border: 0;
    background: none;
    color: var(--ring);
    text-decoration: underline;
  }
  @media (max-width: 760px) {
    .page {
      height: auto;
      min-height: 100vh;
    }
    .shell {
      grid-template: "aside" auto "main" 60vh / minmax(0, 1fr);
      align-content: start;
    }
    aside {
      border-right: 0;
      border-bottom: 1px solid var(--line);
      overflow: visible;
    }
    .scroll,
    .body {
      overflow: visible;
    }
  }
  .mcp-hint {
    margin: 6px 0;
    font-size: 12px;
    color: var(--muted);
  }
</style>
