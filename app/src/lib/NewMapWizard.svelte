<script lang="ts">
  // New map wizard: choose a place (search by name, or pan and click, then drag the
  // box), name the map, choose its weather (the climate rule's pick preselected), see
  // what will be downloaded and from where, download it with
  // progress, scan it for service and pickup spots, then open it on the world map.
  // Every step is an engine call; the UI writes nothing. Place names come from map
  // data: shown as text, never interpreted.
  import { onDestroy, onMount } from "svelte";
  import AreaMap from "./AreaMap.svelte";
  import BuildPanel from "./BuildPanel.svelte";
  import StoryPanel from "./StoryPanel.svelte";
  import { isCancelled, type EngineClient } from "./engine";
  import ErrorBox from "./ErrorBox.svelte";
  import WeatherPicker from "./WeatherPicker.svelte";
  import type {
    AreaOverlay,
    DataSources,
    FetchOutcome,
    FetchResult,
    MapSummary,
    PlaceResult,
    PlaceSearch,
    WeatherChoice,
  } from "./types";

  interface Props {
    engine: EngineClient;
    setupReady: boolean;
    onCancel: () => void;
    onCreated: (mapId: string) => void;
    /** step: the wizard step to come back to when the world map is closed. */
    onOpenWorldMap: (
      mapId: string,
      step: "done" | "build",
      layer?: string | null,
      filter?: string | null,
    ) => void;
    onOpenSetup: () => void;
    /** An existing map whose data is to be downloaded: the wizard starts at "Data". */
    resume?: MapSummary | null;
    /** With resume: the step to open at (back from the world map), not "Data". */
    resumeStep?: "done" | "build" | null;
  }

  let {
    engine,
    setupReady,
    onCancel,
    onCreated,
    onOpenWorldMap,
    onOpenSetup,
    resume = null,
    resumeStep = null,
  }: Props = $props();

  type Step = "place" | "name" | "weather" | "data" | "fetch" | "scan" | "done" | "build";
  const STEPS: { id: Step; label: string }[] = [
    { id: "place", label: "Place" },
    { id: "name", label: "Name" },
    { id: "weather", label: "Weather" },
    { id: "data", label: "Data" },
    { id: "fetch", label: "Download" },
    { id: "scan", label: "Scan" },
    { id: "done", label: "Look" },
    { id: "build", label: "Build" },
  ];

  let step = $state<Step>("place");
  let center = $state<[number, number] | null>(null);
  // Box sizes the builder makes: 6 x 6 km only for now (a smaller box is not a real
  // case; a larger one needs more than the stock world bounds). A later "larger" choice
  // is one more entry here.
  const CORE_CHOICES = [6] as const;
  let coreKm = $state<number>(CORE_CHOICES[0]);
  let ringKm = $state(20);
  // The weather: null until the user picks (the suggested profile is used then).
  let weather = $state<WeatherChoice | null>(null);
  let suggestedWeather = $state<string | null>(null);
  let fitKey = $state(0);
  let overlay = $state<AreaOverlay | null>(null);

  let query = $state("");
  let searching = $state(false);
  let searchError = $state<unknown>(null);
  let results = $state<PlaceResult[] | null>(null);
  let service = $state<PlaceSearch["service"] | null>(null);
  let chosenName = $state("");

  let name = $state("");
  let sources = $state<DataSources | null>(null);
  let sourcesError = $state<unknown>(null);

  let mapId = $state<string | null>(null);
  let createError = $state<unknown>(null);
  let progress = $state<{ fraction: number; message: string } | null>(null);
  let outcomes = $state<Record<string, FetchOutcome>>({});
  let fetchResult = $state<FetchResult | null>(null);
  let fetchError = $state<unknown>(null);

  let scanError = $state<unknown>(null);
  let scanSummary = $state<{ services: number; pickups: number; notes: string[] } | null>(null);

  const language = typeof navigator !== "undefined" ? navigator.language : "";

  onMount(() => {
    if (resume) {
      mapId = resume.map_id;
      name = resume.recipe.name;
      center = [resume.recipe.center[0], resume.recipe.center[1]];
      coreKm = resume.recipe.core_km;
      ringKm = resume.recipe.ring_km;
      if (resumeStep) step = resumeStep;
      else void toData();
    }
  });
  let stepIndex = $derived(STEPS.findIndex((s) => s.id === step));
  let busy = $derived(searching || progress !== null);

  // The box outline comes from the engine; a stale answer is dropped.
  let overlayRequest = 0;
  $effect(() => {
    const current = center;
    const core = coreKm;
    const ring = ringKm;
    const request = ++overlayRequest;
    if (!current) {
      overlay = null;
      return;
    }
    engine
      .call<AreaOverlay>("area_overlay", {
        lat: current[0],
        lon: current[1],
        core_km: core,
        ring_km: ring,
      })
      .then((result) => {
        if (request === overlayRequest) overlay = result;
      })
      .catch(() => {
        if (request === overlayRequest) overlay = null;
      });
  });

  async function search(event: SubmitEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    searching = true;
    searchError = null;
    try {
      const found = await engine.call<PlaceSearch>("search_places", { query, language });
      results = found.places;
      service = found.service;
      if (found.places.length === 1) choose(found.places[0]);
    } catch (e) {
      searchError = e;
    } finally {
      searching = false;
    }
  }

  function choose(place: PlaceResult) {
    center = [place.lat, place.lon];
    chosenName = place.kind === "coordinates" ? "" : place.name;
    fitKey += 1;
  }

  function pick(lat: number, lon: number) {
    if (step !== "place") return;
    center = [lat, lon];
  }

  function move(lat: number, lon: number) {
    if (step !== "place") return;
    center = [Math.max(-85, Math.min(85, lat)), ((lon + 540) % 360) - 180];
  }

  function toName() {
    if (!name.trim()) name = chosenName;
    step = "name";
  }

  async function toData() {
    step = "data";
    if (!center) return;
    sources = null;
    sourcesError = null;
    try {
      sources = await engine.call<DataSources>("describe_data_sources", {
        lat: center[0],
        lon: center[1],
        core_km: coreKm,
        ring_km: ringKm,
      });
    } catch (e) {
      sourcesError = e;
    }
  }

  async function createAndFetch() {
    if (!center) return;
    createError = null;
    if (!mapId) {
      try {
        const created = await engine.call<MapSummary>("create_map", {
          name: name.trim(),
          lat: center[0],
          lon: center[1],
          core_km: coreKm,
          ring_km: ringKm,
          // Always stored explicitly, so the map keeps what the user saw here.
          ...(weather
            ? { weather_profile: weather.profile, weather_mix: weather.mix }
            : suggestedWeather
              ? { weather_profile: suggestedWeather }
              : {}),
        });
        mapId = created.map_id;
        onCreated(created.map_id);
      } catch (e) {
        createError = e;
        return;
      }
    }
    step = "fetch";
    await fetchData(null);
  }

  // Set while a download runs: aborting it asks the engine to stop after the source
  // it is downloading now.
  let fetchStop = $state<AbortController | null>(null);
  let fetchStopped = $state(false);
  let fetchStopping = $state(false);

  // A busy public map service often answers a minute later: when every failed source
  // can be tried again, the wizard tries them once more by itself after a short wait.
  const AUTO_RETRY_S = 60;
  let autoRetried = false;
  let autoRetryLeft = $state<number | null>(null);
  let autoRetryTimer: ReturnType<typeof setInterval> | null = null;

  function cancelAutoRetry() {
    if (autoRetryTimer !== null) clearInterval(autoRetryTimer);
    autoRetryTimer = null;
    autoRetryLeft = null;
  }

  function scheduleAutoRetry(ids: string[]) {
    autoRetried = true;
    autoRetryLeft = AUTO_RETRY_S;
    autoRetryTimer = setInterval(() => {
      if (autoRetryLeft === null) return;
      autoRetryLeft -= 1;
      if (autoRetryLeft <= 0) {
        cancelAutoRetry();
        fetchData(ids);
      }
    }, 1000);
  }

  onDestroy(cancelAutoRetry);

  async function fetchData(only: string[] | null) {
    if (!mapId) return;
    cancelAutoRetry();
    fetchError = null;
    fetchStopped = false;
    if (only) {
      const kept = { ...outcomes };
      for (const id of only) delete kept[id];
      outcomes = kept;
    }
    progress = { fraction: 0, message: "starting" };
    const stop = new AbortController();
    fetchStop = stop;
    try {
      const result = await engine.call<FetchResult>(
        "fetch_map_data",
        only ? { map_id: mapId, only } : { map_id: mapId },
        (fraction, message) => (progress = { fraction, message }),
        stop.signal,
      );
      const merged = { ...outcomes };
      for (const outcome of result.results) merged[outcome.id] = outcome;
      outcomes = merged;
      const failed = Object.values(merged).filter((o) => o.state === "failed");
      fetchResult = {
        ...result,
        complete: failed.length === 0,
        usable: !failed.some((o) => isRequired(o.id)),
      };
      if (failed.length > 0 && !autoRetried && failed.every((o) => o.retryable)) {
        scheduleAutoRetry(failed.map((o) => o.id));
      }
    } catch (e) {
      if (isCancelled(e)) {
        fetchStopped = true;
        await refreshCached();
      } else {
        fetchError = e;
      }
    } finally {
      progress = null;
      fetchStop = null;
      fetchStopping = false;
    }
  }

  // After a stop: which sources did arrive (the cache knows).
  async function refreshCached() {
    if (!center) return;
    try {
      sources = await engine.call<DataSources>("describe_data_sources", {
        lat: center[0],
        lon: center[1],
        core_km: coreKm,
        ring_km: ringKm,
      });
    } catch {
      // Keep the old list; the next download will skip what is cached anyway.
    }
  }

  function isRequired(id: string) {
    return sources?.sources.find((s) => s.id === id)?.required ?? false;
  }

  let failedIds = $derived(
    Object.values(outcomes)
      .filter((o) => o.state === "failed")
      .map((o) => o.id),
  );

  async function scan() {
    if (!mapId) return;
    step = "scan";
    scanError = null;
    try {
      progress = { fraction: 0, message: "looking for service spots" };
      const services = await engine.call<{ summary: { picks: number } }>(
        "scan_service_spots",
        { map_id: mapId },
        (fraction, message) => (progress = { fraction: fraction * 0.45, message }),
      );
      progress = { fraction: 0.45, message: "looking for pickup spots" };
      const pickups = await engine.call<{ summary: { picks: number }; notes: string[] }>(
        "scan_pickup_spots",
        { map_id: mapId },
        (fraction, message) => (progress = { fraction: 0.45 + fraction * 0.45, message }),
      );
      progress = { fraction: 0.9, message: "drawing the map picture" };
      await engine.call("get_world_map", { map_id: mapId, size: 2048 });
      scanSummary = {
        services: services.summary.picks,
        pickups: pickups.summary.picks,
        notes: pickups.notes,
      };
      step = "done";
    } catch (e) {
      scanError = e;
    } finally {
      progress = null;
    }
  }

  // The source being downloaded now: the engine's progress message starts with its label.
  let currentLabel = $derived(
    step === "fetch" && progress ? (progress.message.split(":")[0] ?? "") : "",
  );

  // Sources are fetched in the table's order, so a row above the one downloading now
  // has had its turn; whether it arrived is known when the whole download ends.
  let currentIndex = $derived(
    sources && currentLabel ? sources.sources.findIndex((s) => s.label === currentLabel) : -1,
  );

  // "OpenStreetMap data (core, 11 sources): one request ...": every source of that
  // combined request is being fetched at once.
  let combined = $derived(
    step === "fetch" && progress
      ? (/^OpenStreetMap data \((core|ring)/.exec(progress.message)?.[1] ?? null)
      : null,
  );

  function stateLabel(
    o: FetchOutcome | undefined,
    cached: boolean,
    label: string,
    index: number,
    osmRequest: string | null = null,
  ) {
    if (o) return { cached: "Already here", fetched: "Downloaded", failed: "Failed" }[o.state];
    if (cached) return "Already here";
    if (label === currentLabel) return "Downloading...";
    if (combined && osmRequest === combined) return "Downloading (one request for all these)...";
    if (step === "fetch" && progress && currentIndex >= 0 && index < currentIndex) return "Tried; result at the end";
    return step === "fetch" && progress ? "Waiting" : "To download";
  }

  // "Source 4 of 9": counted over what this download asks for (not the cached ones).
  let fetchCount = $derived.by(() => {
    if (!sources || currentIndex < 0) return "";
    const todo = sources.sources.filter((s) => !s.cached && !outcomes[s.id]);
    const at = todo.findIndex((s) => s.label === currentLabel);
    return at >= 0 ? ` (${at + 1} of ${todo.length})` : "";
  });

  let missingRequired = $derived(
    (sources?.sources ?? [])
      .filter((s) => s.required && outcomes[s.id]?.state === "failed")
      .map((s) => s.label),
  );
</script>

<div class="wizard">
  <aside>
    <div class="heading">
      <h2>{resume ? resume.recipe.name : "New map"}</h2>
      <button onclick={onCancel} disabled={busy}>Close</button>
    </div>
    <ol class="steps" aria-label="Steps">
      {#each STEPS as s, k (s.id)}
        <li class:current={s.id === step} class:past={k < stepIndex}>
          {s.label}
        </li>
      {/each}
    </ol>

    {#if step === "place"}
      <p class="lead">Where should the map be? Search for a town, or pan the map and click.</p>
      <form class="search" onsubmit={search}>
        <input
          bind:value={query}
          placeholder="Town or place, in any language, or lat, lon"
          aria-label="Place name"
        />
        <button class="primary" type="submit" disabled={searching || !query.trim()}>
          {searching ? "Searching" : "Search"}
        </button>
      </form>
      {#if searchError}<ErrorBox error={searchError} onDismiss={() => (searchError = null)} />{/if}
      {#if results}
        {#if results.length === 0}
          <p class="note">Nothing found. Try the town and country, or click the map.</p>
        {:else}
          <ul class="results">
            {#each results as place, k (k)}
              <li>
                <button
                  class="result"
                  class:selected={center?.[0] === place.lat && center?.[1] === place.lon}
                  onclick={() => choose(place)}
                >
                  <strong>{place.name}</strong>
                  {#if place.local_name && place.local_name !== place.name}
                    <span lang="">{place.local_name}</span>
                  {/if}
                  <span class="label">{place.label}</span>
                </button>
              </li>
            {/each}
          </ul>
          {#if service}
            <p class="attribution">
              Search by {service.provider}. {service.attribution}.
            </p>
          {/if}
        {/if}
      {/if}
      {#if center}
        <p class="note">
          Centre {center[0].toFixed(5)}, {center[1].toFixed(5)}. Drag the orange box to move
          it; the dashed blue square is the scenic ring seen in the distance.
        </p>
      {:else}
        <p class="note">No place chosen yet.</p>
      {/if}
      <details class="advanced">
        <summary>Box and ring size</summary>
        {#if CORE_CHOICES.length > 1}
          <label>
            Playable box
            <select bind:value={coreKm}>
              {#each CORE_CHOICES as km (km)}<option value={km}>{km} x {km} km</option>{/each}
            </select>
          </label>
        {:else}
          <p class="note">Playable box: {coreKm} x {coreKm} km, the size the game's map limits allow.</p>
        {/if}
        <label>
          Scenic ring reaches: {ringKm} km from the centre
          <input type="range" min="0" max="30" step="1" bind:value={ringKm} />
        </label>
        <p class="note">
          The scenic ring is the land seen in the distance, beyond the playable box. 20 km
          suits most places.
        </p>
      </details>
      <div class="actions">
        <button class="primary" disabled={!center} onclick={toName}>Next</button>
      </div>
    {:else if step === "name"}
      <p class="lead">What should the map be called? Any language and script is fine.</p>
      <label>
        Name
        <input bind:value={name} maxlength="120" placeholder="My town" />
      </label>
      <div class="actions">
        <button onclick={() => (step = "place")}>Back</button>
        <button class="primary" disabled={!name.trim()} onclick={() => (step = "weather")}>
          Next
        </button>
      </div>
    {:else if step === "weather" && center}
      <p class="lead">
        What weather should the map have? The profile picked for this place's climate is
        preselected; change it, or set the shares yourself. You can change it later in the Library.
      </p>
      <WeatherPicker
        {engine}
        lat={center[0]}
        lon={center[1]}
        value={weather}
        onChange={(choice) => (weather = choice)}
        onSuggest={(id) => (suggestedWeather = id)}
      />
      <div class="actions">
        <button onclick={() => (step = "name")}>Back</button>
        <button class="primary" onclick={toData}>Next</button>
      </div>
    {:else if step === "data"}
      <p class="lead">
        To draw the map, these are downloaded once and kept on this computer. Nothing about you
        is sent; only the area's box.
      </p>
      {#if sourcesError}<ErrorBox error={sourcesError} onRetry={toData} />{/if}
      {#if sources}
        <p class="total">
          {#if sources.all_cached}
            Everything is already on this computer.
          {:else}
            About {Math.max(1, Math.round(sources.download_mb))} MB to download.
          {/if}
        </p>
        {#each sources.notes as note (note)}<p class="note">{note}</p>{/each}
      {:else if !sourcesError}
        <p class="note">Checking what is already on this computer...</p>
      {/if}
      {#if createError}<ErrorBox error={createError} />{/if}
      <div class="actions">
        <button onclick={() => (step = "weather")} disabled={mapId !== null}>Back</button>
        <button class="primary" disabled={!sources} onclick={createAndFetch}>
          {mapId ? "Download" : "Create map and download"}
        </button>
      </div>
    {:else if step === "fetch"}
      <p class="lead">
        {progress ? "Downloading the map data, one source at a time." : "Map data"}
      </p>
      {#if progress}
        <div class="bar"><span style:width="{Math.round(progress.fraction * 100)}%"></span></div>
        <p class="note">{progress.message}{fetchCount}</p>
        {#if fetchStop}
          <div class="actions">
            <button
              disabled={fetchStopping}
              onclick={() => {
                fetchStop?.abort();
                fetchStopping = true;
              }}
            >
              {fetchStopping ? "Stopping after this source..." : "Stop"}
            </button>
          </div>
        {/if}
      {/if}
      {#if fetchError}<ErrorBox error={fetchError} onRetry={() => fetchData(null)} />{/if}
      {#if fetchStopped && !progress}
        <p class="note">
          Stopped. What arrived is kept; "Download" goes on with the rest. The map stays in your
          library, so you can also come back later with "Download data".
        </p>
        <div class="actions">
          <button class="primary" onclick={() => fetchData(null)}>Download</button>
          <button onclick={onCancel}>Close</button>
        </div>
      {/if}
      {#if fetchResult && !progress}
        {#if failedIds.length === 0}
          <p class="ok">Everything arrived.</p>
        {:else}
          <p class="note">
            {failedIds.length} source{failedIds.length === 1 ? "" : "s"} did not arrive. What did
            arrive is kept, so trying again only asks for the rest.
          </p>
          {#if autoRetryLeft !== null}
            <p class="note">
              The map service is often busy for a minute or two. Trying the missing sources once
              more by itself in {autoRetryLeft} s.
            </p>
          {/if}
        {/if}
        <div class="actions">
          {#if failedIds.length > 0}
            <button class="primary" onclick={() => fetchData(failedIds)}>
              {autoRetryLeft !== null ? "Try now" : "Try again"}
            </button>
            {#if autoRetryLeft !== null}
              <button onclick={cancelAutoRetry}>Don't try by itself</button>
            {/if}
          {/if}
          <button
            class:primary={failedIds.length === 0}
            disabled={!fetchResult.usable}
            onclick={scan}
          >
            {failedIds.length === 0 ? "Next" : "Continue without them"}
          </button>
        </div>
        {#if !fetchResult.usable}
          <p class="note">
            Needed before going on: {missingRequired.join(", ")}. Each row in the list says what
            went wrong and what to do; then press Try again.
          </p>
        {/if}
      {/if}
    {:else if step === "scan"}
      <p class="lead">Looking for spots for shops, services and pickups.</p>
      {#if progress}
        <div class="bar"><span style:width="{Math.round(progress.fraction * 100)}%"></span></div>
        <p class="note">{progress.message}</p>
      {/if}
      {#if scanError}<ErrorBox error={scanError} onRetry={scan} />{/if}
    {:else if step === "done"}
      <p class="lead">The map is ready to look at.</p>
      {#if scanSummary}
        <p class="note">
          {scanSummary.services} service spots and {scanSummary.pickups} pickup spots picked. You
          can choose, move or remove each one on the world map.
        </p>
      {/if}
      <div class="actions">
        <button class="primary" onclick={() => mapId && onOpenWorldMap(mapId, "done")}>
          Open world map
        </button>
      </div>
      <div class="later">
        <h3>Build and install in the game</h3>
        <p>
          When the map looks right, build it into game files and install it in your game copy.
          You can also do this later from the Library.
        </p>
        <button class="primary" onclick={() => (step = "build")}>Next: build</button>
      </div>
    {:else if step === "build" && mapId}
      <p class="lead">Build the map into game files, install it in the game copy and play.</p>
      <p class="note">
        Want missions, gangs and side jobs? Make a story first, below; it goes into the build.
      </p>
      <StoryPanel {engine} {mapId} />
      <BuildPanel
        {engine}
        {mapId}
        mapName={name}
        onOpenWorldMap={(id, layer, filter) => onOpenWorldMap(id, "build", layer, filter)}
        onOpenSetup={onOpenSetup}
      />
      {#if !setupReady}
        <p class="note">
          Installing needs the game set up.
          <button class="linkish" onclick={onOpenSetup}>Open setup</button>
        </p>
      {/if}
      <div class="actions">
        <button onclick={() => (step = "done")}>Back</button>
        <button onclick={onCancel}>Close</button>
      </div>
    {/if}
  </aside>

  <main class:mapview={!(step === "data" || step === "fetch")}>
    {#if step === "data" || step === "fetch"}
      <div class="sources">
        {#if sources}
          <table>
            <thead>
              <tr><th>What</th><th>From</th><th>Licence and credit</th><th>Size</th><th>State</th></tr>
            </thead>
            <tbody>
              {#each sources.sources as s, index (s.id)}
                {@const o = outcomes[s.id]}
                <tr class={o?.state ?? (s.cached ? "cached" : "")}>
                  <td>
                    <strong>{s.label}</strong>{s.required ? "" : " (optional)"}
                    <span class="sub">{s.what}</span>
                  </td>
                  <td><a href={s.url} target="_blank" rel="noreferrer noopener">{s.provider}</a></td>
                  <td>{s.licence}<span class="sub">{s.attribution}</span></td>
                  <td class="num">{s.cached || o?.state === "cached" ? "-" : `${s.estimate_mb} MB`}</td>
                  <td>
                    <span
                      class="state"
                      class:now={(s.label === currentLabel ||
                        (combined !== null && s.osm_request === combined)) &&
                        !o &&
                        !s.cached}
                      >{stateLabel(o, s.cached, s.label, index, s.osm_request ?? null)}</span
                    >
                    {#if o?.state === "failed"}
                      <span class="sub">{o.why}</span>
                      <span class="sub"><strong>What you can do:</strong> {o.fix}</span>
                      {#if o.detail}
                        <details><summary>Details</summary><pre>{o.detail}</pre></details>
                      {/if}
                    {/if}
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        {/if}
      </div>
    {:else}
      <AreaMap
        {overlay}
        {center}
        {fitKey}
        onPick={step === "place" ? pick : null}
        onMove={step === "place" ? move : null}
      />
    {/if}
  </main>
</div>

<style>
  .wizard {
    display: grid;
    grid-template: "aside main" minmax(0, 1fr) / 340px minmax(0, 1fr);
    height: 100%;
    min-height: 0;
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
    overflow: auto;
  }
  .heading {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  h2 {
    margin: 0;
    font-size: 16px;
  }
  h3 {
    margin: 0;
    font-size: 14px;
  }
  .steps {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin: 0;
    padding: 0;
    list-style: none;
    counter-reset: step;
  }
  .steps li {
    white-space: nowrap;
    counter-increment: step;
    padding: 2px 8px;
    border: 1px solid var(--line);
    border-radius: 10px;
    font-size: 12px;
    color: var(--muted);
  }
  .steps li::before {
    content: counter(step) ". ";
  }
  .steps li.past {
    color: var(--ok);
    border-color: var(--ok);
  }
  .steps li.current {
    color: #1b1f24;
    background: var(--accent);
    border-color: var(--accent);
    font-weight: 600;
  }
  .lead {
    margin: 0;
  }
  .note,
  .attribution,
  .total,
  .ok {
    margin: 0;
    font-size: 13px;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  .total {
    color: var(--text);
    font-weight: 600;
  }
  .ok {
    color: var(--ok);
  }
  .attribution {
    font-size: 12px;
  }
  .search {
    display: flex;
    gap: 8px;
  }
  .results {
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .result {
    display: flex;
    flex-direction: column;
    gap: 2px;
    width: 100%;
    text-align: left;
    overflow-wrap: anywhere;
  }
  .result span {
    font-size: 12px;
    color: var(--muted);
  }
  .result.selected {
    border-color: var(--accent);
    box-shadow: inset 3px 0 0 var(--accent);
  }
  label {
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 12px;
    color: var(--muted);
  }
  .advanced summary {
    cursor: pointer;
    font-size: 13px;
    color: var(--muted);
  }
  .advanced label {
    margin-top: 8px;
  }
  input[type="range"] {
    padding: 0;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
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
  .later {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 10px;
    border: 1px dashed var(--line);
    border-radius: 6px;
  }
  .later p {
    margin: 0;
    font-size: 13px;
    color: var(--muted);
  }
  .linkish {
    padding: 0 4px;
    border: 0;
    background: none;
    color: var(--ring);
    text-decoration: underline;
  }
  .sources {
    padding: 14px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }
  th,
  td {
    padding: 8px;
    border-bottom: 1px solid var(--line);
    text-align: left;
    vertical-align: top;
  }
  th {
    font-size: 12px;
    color: var(--muted);
    font-weight: 600;
  }
  td a {
    color: var(--ring);
  }
  .sub {
    display: block;
    margin-top: 2px;
    font-size: 12px;
    color: var(--muted);
  }
  .num {
    white-space: nowrap;
  }
  tr.fetched .state,
  tr.cached .state {
    color: var(--ok);
  }
  .state.now {
    color: var(--accent);
    font-weight: 600;
  }
  tr.failed .state {
    color: var(--bad);
    font-weight: 600;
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
  @media (max-width: 760px) {
    .wizard {
      grid-template: "aside" auto "main" auto / minmax(0, 1fr);
      align-content: start;
      height: auto;
      min-height: 100%;
    }
    aside {
      border-right: 0;
      border-bottom: 1px solid var(--line);
      overflow: visible;
    }
    main {
      overflow: visible;
    }
    main.mapview {
      height: 60vh;
    }
    .sources {
      padding: 8px;
    }
    thead {
      display: none;
    }
    table,
    tbody,
    tr,
    td {
      display: block;
      width: 100%;
    }
    tr {
      padding: 6px 0;
      border-bottom: 1px solid var(--line);
    }
    td {
      padding: 2px 4px;
      border: 0;
    }
  }
</style>
