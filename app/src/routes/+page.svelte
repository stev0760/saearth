<script lang="ts">
  // Library screen: the maps in the library, a form to add one, and a 2D view of
  // the selected (or drafted) area.
  import { onMount } from "svelte";
  import AreaMap from "$lib/AreaMap.svelte";
  import WorldMap from "$lib/WorldMap.svelte";
  import { EngineClient, resolveEngineUrl } from "$lib/engine";
  import type { Area, AreaOverlay, MapSummary, Ping } from "$lib/types";

  type Status = "connecting" | "ready" | "failed";

  let status = $state<Status>("connecting");
  let statusDetail = $state("");
  let engine = $state<EngineClient | null>(null);
  let info = $state<Ping | null>(null);

  let maps = $state<MapSummary[]>([]);
  let selectedId = $state<string | null>(null);
  let drafting = $state(false);
  let draft = $state({ name: "", lat: "", lon: "", core_km: "6", ring_km: "25" });
  let formError = $state("");
  let creating = $state(false);

  let overlay = $state<AreaOverlay | null>(null);
  // The map whose world map is open, or null for the library screen.
  let worldMapId = $state<string | null>(null);

  let selected = $derived(maps.find((m) => m.map_id === selectedId) ?? null);

  // The area on screen: the draft while one is being written, else the selection.
  let area = $derived.by<Area | null>(() => {
    if (drafting) {
      const numbers = [draft.lat, draft.lon, draft.core_km, draft.ring_km].map((v) =>
        String(v).trim() === "" ? NaN : Number(v),
      );
      if (numbers.some((n) => !Number.isFinite(n))) return null;
      const [lat, lon, core_km, ring_km] = numbers;
      return { lat, lon, core_km, ring_km };
    }
    if (!selected) return null;
    const { center, core_km, ring_km } = selected.recipe;
    return { lat: center[0], lon: center[1], core_km, ring_km };
  });

  onMount(() => {
    let closed = false;
    (async () => {
      try {
        const client = await EngineClient.connect(await resolveEngineUrl());
        if (closed) return client.close();
        client.onClose = () => {
          status = "failed";
          statusDetail = "The engine stopped.";
          engine = null;
        };
        info = await client.call<Ping>("ping");
        engine = client;
        status = "ready";
        await refresh();
        selectedId = maps[0]?.map_id ?? null;
        drafting = maps.length === 0;
      } catch (error) {
        status = "failed";
        statusDetail = error instanceof Error ? error.message : String(error);
      }
    })();
    return () => {
      closed = true;
      engine?.close();
    };
  });

  async function refresh() {
    if (!engine) return;
    maps = (await engine.call<{ maps: MapSummary[] }>("list_maps")).maps;
  }

  // Ask the engine for the outline whenever the area changes. A stale answer (the
  // area changed again while waiting) is dropped.
  let overlayRequest = 0;
  $effect(() => {
    const client = engine;
    const current = area;
    const request = ++overlayRequest;
    if (!client || !current) {
      overlay = null;
      return;
    }
    client
      .call<AreaOverlay>("area_overlay", { ...current })
      .then((result) => {
        if (request === overlayRequest) overlay = result;
      })
      .catch(() => {
        if (request === overlayRequest) overlay = null;
      });
  });

  function startDraft() {
    drafting = true;
    formError = "";
  }

  function select(mapId: string) {
    selectedId = mapId;
    drafting = false;
    formError = "";
  }

  function pick(lat: number, lon: number) {
    draft.lat = lat.toFixed(5);
    draft.lon = lon.toFixed(5);
  }

  async function create(event: SubmitEvent) {
    event.preventDefault();
    if (!engine || !area) {
      formError = "Enter a latitude and longitude, or click the map.";
      return;
    }
    creating = true;
    formError = "";
    try {
      const created = await engine.call<MapSummary>("create_map", {
        name: draft.name,
        ...area,
      });
      await refresh();
      draft = { name: "", lat: "", lon: "", core_km: "6", ring_km: "25" };
      select(created.map_id);
    } catch (error) {
      formError = error instanceof Error ? error.message : String(error);
    } finally {
      creating = false;
    }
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
      onBack={() => (worldMapId = null)}
    />
  </div>
{:else}
<div class="shell">
  <header>
    <h1>SAndbox Earth</h1>
    <span class="status {status}">
      {#if status === "ready" && info}
        Engine {info.version}
      {:else if status === "connecting"}
        Starting engine...
      {:else}
        Engine unavailable
      {/if}
    </span>
    {#if info}<span class="library" title="Library folder">{info.library}</span>{/if}
  </header>

  <aside>
    <div class="heading">
      <h2>Library</h2>
      <button class="primary" disabled={status !== "ready" || drafting} onclick={startDraft}>
        New map
      </button>
    </div>

    {#if status === "failed"}
      <p class="notice error">{statusDetail}</p>
    {:else if status === "connecting"}
      <p class="notice">Waiting for the engine.</p>
    {:else if maps.length === 0}
      <p class="notice">No maps yet. Pick a place to make the first one.</p>
    {:else}
      <ul class="maps">
        {#each maps as map (map.map_id)}
          <li>
            <button
              class="map-row"
              class:selected={!drafting && map.map_id === selectedId}
              onclick={() => select(map.map_id)}
            >
              <strong>{map.recipe.name}</strong>
              <span>
                {coordinate(map.recipe.center[0], "N", "S")},
                {coordinate(map.recipe.center[1], "E", "W")}
              </span>
              <span>{map.recipe.core_km} km box, {map.recipe.ring_km} km ring</span>
            </button>
          </li>
        {/each}
      </ul>
    {/if}

    {#if selected && !drafting && status === "ready"}
      <button onclick={() => (worldMapId = selected.map_id)}>Open world map</button>
    {/if}

    {#if drafting && status === "ready"}
      <form onsubmit={create}>
        <h3>New map</h3>
        <label>
          Name
          <input bind:value={draft.name} required maxlength="120" placeholder="Lock Haven, PA" />
        </label>
        <div class="pair">
          <label>
            Latitude
            <input bind:value={draft.lat} inputmode="decimal" placeholder="41.1378" />
          </label>
          <label>
            Longitude
            <input bind:value={draft.lon} inputmode="decimal" placeholder="-77.4508" />
          </label>
        </div>
        <p class="hint">Or click the map to set the centre.</p>
        <div class="pair">
          <label>
            Box (km)
            <input bind:value={draft.core_km} inputmode="decimal" />
          </label>
          <label>
            Ring (km)
            <input bind:value={draft.ring_km} inputmode="decimal" />
          </label>
        </div>
        {#if formError}<p class="notice error">{formError}</p>{/if}
        <div class="actions">
          <button class="primary" type="submit" disabled={creating}>Create map</button>
          {#if maps.length > 0}
            <button type="button" onclick={() => (drafting = false)}>Cancel</button>
          {/if}
        </div>
      </form>
    {/if}
  </aside>

  <main>
    <AreaMap {overlay} onPick={drafting ? pick : null} />
  </main>
</div>
{/if}

<style>
  .full {
    height: 100vh;
  }
  .shell {
    display: grid;
    grid-template: "header header" auto "aside main" minmax(0, 1fr) / 320px minmax(0, 1fr);
    height: 100vh;
  }
  header {
    grid-area: header;
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 8px 14px;
    border-bottom: 1px solid var(--line);
    background: var(--panel);
  }
  h1 {
    margin: 0;
    font-size: 15px;
    font-weight: 650;
    letter-spacing: 0.02em;
  }
  .status {
    display: inline-flex;
    align-items: center;
    gap: 6px;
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
  .library {
    margin-left: auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    direction: rtl;
    font: 12px var(--mono);
    color: var(--muted);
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
  .maps {
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .map-row {
    display: flex;
    flex-direction: column;
    gap: 2px;
    width: 100%;
    padding: 9px 11px;
    text-align: left;
    background: var(--bg);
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
  form {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding-top: 12px;
    border-top: 1px solid var(--line);
  }
  label {
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
    font-size: 12px;
    color: var(--muted);
  }
  .pair {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }
  .hint {
    margin: -4px 0 0;
    font-size: 12px;
    color: var(--muted);
  }
  .actions {
    display: flex;
    gap: 8px;
  }
  .notice {
    margin: 0;
    font-size: 13px;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  .notice.error {
    color: var(--bad);
  }
</style>
