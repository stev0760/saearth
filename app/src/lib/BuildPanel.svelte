<script lang="ts">
  // Build, install and play one map. Every step is an engine call (check_build,
  // set_build_switches, build_map, stop_build, install_map, launch_game,
  // read_runtime_log); the UI writes nothing itself. Install and Play each ask first.
  //
  // Layout: the map's state comes first (one headline, the bar while it builds, the
  // buttons), then what blocks a build, then the places that need a look; the settings
  // for the next build and the explanations are folded away below.
  import { onDestroy, onMount } from "svelte";
  import { isCancelled, type EngineClient } from "./engine";
  import ProgressTransfer from "./ProgressTransfer.svelte";
  import ErrorBox from "./ErrorBox.svelte";
  import WeatherPicker from "./WeatherPicker.svelte";
  import type {
    BuildCheck,
    BuildResult,
    BuildStatus,
    BuildSwitches,
    LiveBuild,
    MapBiomeLocale,
    RuntimeLog,
    MapWeather,
    SafeHouses,
    SetupItem,
    WeatherChoice,
  } from "./types";

  interface Props {
    engine: EngineClient;
    mapId: string;
    mapName: string;
    /** layer: a marker layer to switch on when the map opens ("findings"); filter: a
     *  kind to show only. */
    onOpenWorldMap?: ((mapId: string, layer?: string, filter?: string) => void) | null;
    onOpenSetup?: (() => void) | null;
    /** Called after an install or a switch, so a list of installed maps can refresh. */
    onInstalled?: (() => void) | null;
    /** Opens the download step for this map's data. */
    onDownloadData?: (() => void) | null;
  }

  let {
    engine,
    mapId,
    mapName,
    onOpenWorldMap = null,
    onOpenSetup = null,
    onInstalled = null,
    onDownloadData = null,
  }: Props = $props();

  let check = $state<BuildCheck | null>(null);
  let status = $state<BuildStatus | null>(null);
  let loadError = $state<unknown>(null);
  let switches = $state<BuildSwitches | null>(null);
  let switchError = $state<unknown>(null);

  let progress = $state<{ fraction: number; message: string; what: string } | null>(null);
  let stopper = $state<AbortController | null>(null);
  let stopping = $state(false);
  let stopped = $state(false);
  let actionError = $state<unknown>(null);
  let built = $state<BuildResult | null>(null);
  let installed = $state(false);
  // Set by an install from this panel (the line saying so shows only then).
  let justInstalled = $state(false);
  let allGroups = $state(false);
  const GROUPS_SHOWN = 4;
  let launched = $state(false);
  let confirm = $state<"install" | "play" | null>(null);
  let runLog = $state<RuntimeLog | null>(null);
  let weather = $state<MapWeather | null>(null);
  let weatherError = $state<unknown>(null);
  let weatherBusy = $state(false);
  // The map's biome and locale: the choices come from the engine's data files.
  let style = $state<MapBiomeLocale | null>(null);
  let styleError = $state<unknown>(null);

  // While a build of this map runs (started here, in another window, or before this
  // panel was opened), the engine's status carries its stage, times and estimate.
  let live = $state<LiveBuild | null>(null);
  // When `live` arrived, so its elapsed time keeps counting between reports.
  let liveAt = $state(Date.now());
  let startedAt = $state<number | null>(null);
  let now = $state(Date.now());
  const ticker = setInterval(() => (now = Date.now()), 1000);
  let watching: ReturnType<typeof setInterval> | null = null;

  function watchBuild() {
    if (watching !== null) return;
    watching = setInterval(async () => {
      try {
        const s = await engine.call<BuildStatus>("get_build_status", { map_id: mapId });
        setLive(s.live ?? null);
        if (!s.building && progress === null) {
          if (stopping) {
            stopping = false;
            stopped = true;
          }
          stopWatching();
          await load();
        }
      } catch {
        // The next look will tell.
      }
    }, 3000);
  }
  function setLive(next: LiveBuild | null) {
    if (next && (!live || next.elapsed_s !== live.elapsed_s)) liveAt = Date.now();
    live = next;
  }
  function stopWatching() {
    if (watching !== null) clearInterval(watching);
    watching = null;
    live = null;
  }
  onDestroy(() => {
    clearInterval(ticker);
    stopWatching();
  });

  const minutes = (seconds: number) => {
    if (seconds < 60) return `${Math.max(1, Math.round(seconds))} s`;
    const m = Math.round(seconds / 60);
    return `${m} minute${m === 1 ? "" : "s"}`;
  };
  const clock = (seconds: number) => {
    const s = Math.max(0, Math.floor(seconds));
    const m = Math.floor(s / 60);
    return m > 0 ? `${m} min ${s % 60} s` : `${s} s`;
  };

  const FOREST = [
    ["dense", "Dense"],
    ["normal", "Normal"],
    ["sparse", "Sparse"],
    ["off", "Off (the game's own trees only)"],
  ] as const;
  const TOGGLES: [keyof BuildSwitches, string, string][] = [
    ["shops", "Shops and garages", "Doors into the game's shops, Pay 'n' Spray garages."],
    ["pickups", "Pickups and collectibles", "Weapons, armor, oysters, stunt jumps, hidden cars."],
    ["parked_vehicles", "Parked vehicles", "Cars in parking lots, planes on the airfield."],
    ["trains", "Trains", "Freight trains on the mapped railway."],
    ["name_signs", "Name signs", "Shop and place names on boards."],
    [
      "land_cover",
      "Woods from satellite land cover",
      "Trees where satellite images show woods the map data does not have.",
    ],
    ["farmland", "Farmland", "Fields with fences and hedges where the land is farmed."],
    [
      "power_lines",
      "Power lines",
      "Wires between the utility poles, towers and wires along mapped high-voltage lines.",
    ],
  ];
  const SEVERITY_WORD: Record<string, string> = {
    high: "important",
    medium: "worth a look",
    low: "minor",
    info: "note",
  };

  const gb = (bytes: number) => `${(bytes / 1e9).toFixed(1)} GB`;

  async function load() {
    loadError = null;
    try {
      [check, status] = await Promise.all([
        engine.call<BuildCheck>("check_build", { map_id: mapId }),
        engine.call<BuildStatus>("get_build_status", { map_id: mapId }),
      ]);
      switches = { ...check.switches };
      installed = status.active === true && status.installed_current === true;
      setLive(status.live ?? null);
      if (status.building && progress === null) watchBuild();
    } catch (e) {
      loadError = e;
    }
    try {
      weather = await engine.call<MapWeather>("get_map_weather", { map_id: mapId });
    } catch (e) {
      weatherError = e;
    }
    await loadStyle();
  }

  async function loadStyle() {
    try {
      style = await engine.call<MapBiomeLocale>("get_map_biome_and_locale", { map_id: mapId });
      styleError = null;
    } catch (e) {
      styleError = e;
    }
  }

  // "Automatic: boreal, from the climate (Dfc)"; a reason that is not a source goes in
  // brackets ("Automatic: default (the country is not downloaded)").
  const automatic = (auto: { name: string; why: string }) =>
    auto.why.startsWith("from ")
      ? `Automatic: ${auto.name}, ${auto.why}`
      : `Automatic: ${auto.name} (${auto.why})`;

  // Biome and locale are kept in the recipe like the other switches; the next build
  // uses them. "" goes back to automatic.
  async function setStyle(key: "biome" | "locale", value: string) {
    await setSwitch(key, value);
    await loadStyle();
  }

  // How much the next build makes again changes with every setting: ask again.
  async function refreshPlan() {
    try {
      check = await engine.call<BuildCheck>("check_build", { map_id: mapId });
    } catch {
      // The checklist stays as it was; the next load tells.
    }
  }

  // The weather is kept in the map's recipe; it takes effect at the next build.
  async function setWeather(choice: WeatherChoice | null) {
    weatherError = null;
    weatherBusy = true;
    try {
      weather = await engine.call<MapWeather>(
        "set_map_weather",
        choice
          ? { map_id: mapId, profile: choice.profile, mix: choice.mix }
          : { map_id: mapId, use_default: true },
      );
      status = await engine.call<BuildStatus>("get_build_status", { map_id: mapId });
      await refreshPlan();
    } catch (e) {
      weatherError = e;
    } finally {
      weatherBusy = false;
    }
  }

  onMount(load);

  /** Counts story and setup changes made beside this panel: an open transfer preview
   * was made against the story before them, so it is closed. */
  let gameplayStamp = $state(0);

  export async function refreshGameplay() {
    gameplayStamp += 1;
    status = await engine.call<BuildStatus>("get_build_status", { map_id: mapId });
    await refreshPlan();
  }

  async function setSwitch(key: keyof BuildSwitches, value: unknown) {
    switchError = null;
    try {
      const out = await engine.call<{ switches: BuildSwitches }>("set_build_switches", {
        map_id: mapId,
        [key]: value,
      });
      switches = { ...out.switches };
      status = await engine.call<BuildStatus>("get_build_status", { map_id: mapId });
      await refreshPlan();
    } catch (e) {
      switchError = e;
      await load();
    }
  }

  // A long call with progress and Stop: build, data download, scans, install.
  async function run<T>(what: string, method: string, params: Record<string, unknown>) {
    actionError = null;
    stopped = false;
    stopping = false;
    const stop = new AbortController();
    stopper = stop;
    progress = { fraction: 0, message: "starting", what };
    startedAt = Date.now();
    try {
      return await engine.call<T>(
        method,
        params,
        (fraction, message) => (progress = { fraction, message, what }),
        stop.signal,
      );
    } catch (e) {
      if (isCancelled(e)) stopped = true;
      else actionError = e;
      return null;
    } finally {
      progress = null;
      stopper = null;
      stopping = false;
      startedAt = null;
    }
  }

  async function doItem(item: SetupItem) {
    const action = item.action as unknown as
      | { function: string; map_id?: string; only?: string[] }
      | undefined;
    if (!action) return;
    if (action.function === "set_game_folder") {
      onOpenSetup?.();
      return;
    }
    const params: Record<string, unknown> = { map_id: mapId };
    if (action.only) params.only = action.only;
    await run(item.title, action.function, params);
    await load();
  }

  async function build() {
    built = null;
    installed = false;
    launched = false;
    watchBuild(); // for the estimate and the last messages
    const result = await run<BuildResult>("Building", "build_map", { map_id: mapId });
    stopWatching();
    if (result) built = result;
    await load();
  }

  // Stop a build this panel did not start (another window, or before a reload).
  async function stopOther() {
    stopping = true;
    try {
      await engine.call("stop_build", { map_id: mapId });
    } catch (e) {
      actionError = e;
      stopping = false;
    }
  }

  async function install() {
    confirm = null;
    const result = await run<{ active: boolean }>("Installing", "install_map", {
      map_id: mapId,
    });
    if (result) {
      installed = true;
      justInstalled = true;
      onInstalled?.();
    }
    await load();
  }

  async function play() {
    confirm = null;
    actionError = null;
    try {
      if (status && !status.active) {
        await engine.call("activate_map", { map_id: mapId });
        onInstalled?.();
        await load();
      }
      await engine.call("launch_game");
      launched = true;
    } catch (e) {
      actionError = e;
    }
  }

  async function readLog() {
    try {
      runLog = await engine.call<RuntimeLog>("read_runtime_log");
    } catch (e) {
      actionError = e;
    }
  }

  let openItems = $derived(
    check?.items.filter((i) => i.state !== "ok" && i.state !== "info") ?? [],
  );
  let findings = $derived(built?.findings ?? status?.findings ?? null);
  let hasBuild = $derived(status?.built === true);

  // Safe houses of the last build, read when their fold is opened.
  let houses = $state<SafeHouses | null>(null);
  let housesError = $state<unknown>(null);
  let houseBusy = $state<string | null>(null);
  async function loadHouses() {
    housesError = null;
    try {
      houses = await engine.call<SafeHouses>("list_safe_houses", { map_id: mapId });
    } catch (e) {
      housesError = e;
    }
  }
  async function setStarter(pick: string) {
    houseBusy = pick || "starter";
    housesError = null;
    try {
      houses = await engine.call<SafeHouses>("set_starter_house", {
        map_id: mapId,
        house: pick,
      });
      status = await engine.call<BuildStatus>("get_build_status", { map_id: mapId });
      await refreshPlan();
    } catch (e) {
      housesError = e;
    } finally {
      houseBusy = null;
    }
  }
  async function setGarage(pick: string, garage: boolean) {
    houseBusy = pick;
    housesError = null;
    try {
      houses = await engine.call<SafeHouses>("set_house_garage", {
        map_id: mapId,
        house: pick,
        garage,
      });
      status = await engine.call<BuildStatus>("get_build_status", { map_id: mapId });
      await refreshPlan();
    } catch (e) {
      housesError = e;
    } finally {
      houseBusy = null;
    }
  }
  // A build that ended without finishing while nobody watched it (or before a reload).
  let unfinishedRun = $derived(
    status?.last_run && ["stopped", "failed", "cut_off"].includes(status.last_run.state)
      ? status.last_run
      : null,
  );
  let anyPad = $derived(houses?.houses.some((h) => h.garage.pad_warning) ?? false);
  let building = $derived(
    progress?.what === "Building" || (progress === null && status?.building === true),
  );
  // The bar and words while building: this panel's own call, else the engine's status.
  let barFraction = $derived(live?.fraction ?? progress?.fraction ?? 0);
  let barMessage = $derived(
    progress && progress.what === "Building" ? progress.message : (live?.message ?? ""),
  );
  let elapsedS = $derived(
    startedAt !== null
      ? (now - startedAt) / 1000
      : live
        ? live.elapsed_s + (now - liveAt) / 1000
        : null,
  );

  let headline = $derived.by(() => {
    if (!status || !check) return { text: "", tone: "" };
    if (building) return { text: "Building", tone: "busy" };
    if (!hasBuild) return { text: "Not built yet", tone: "todo" };
    if (!status.current) return { text: "Built, but out of date", tone: "todo" };
    if (status.active && status.installed_current) return { text: "Ready to play", tone: "ok" };
    if (status.installed && status.installed_current)
      return { text: "Installed, switched off", tone: "todo" };
    if (status.installed) return { text: "Built; the game has an older build", tone: "todo" };
    return { text: "Built, not in the game yet", tone: "todo" };
  });

  // The four steps of a map, and the one button that does the next of them.
  type StepState = "done" | "now" | "todo" | "stale";
  let steps = $derived.by<{ id: string; label: string; state: StepState }[]>(() => {
    if (!status || !check) return [];
    const data = check.ready || hasBuild;
    const buildDone = hasBuild && status.current === true;
    const inGame = status.installed === true && status.installed_current === true;
    const on = inGame && status.active === true;
    // A build that is out of date comes first: the game would get the old one.
    const first = !data ? "data" : !buildDone ? "build" : !inGame ? "install" : "play";
    const st = (id: string, done: boolean, stale = false): StepState =>
      first === id ? "now" : stale ? "stale" : done ? "done" : "todo";
    return [
      { id: "data", label: "Map data", state: st("data", data) },
      { id: "build", label: "Build", state: st("build", buildDone, hasBuild && !buildDone) },
      { id: "install", label: "Install", state: st("install", inGame && buildDone) },
      { id: "play", label: on ? "In the game" : "Play", state: st("play", on && buildDone) },
    ];
  });

  type NextId = "data" | "build" | "rebuild" | "install" | "play";
  let next = $derived.by<{ id: NextId; label: string; disabled: boolean }>(() => {
    if (!status || !check) return { id: "build", label: "Build", disabled: true };
    const busy = status.building === true;
    if (!hasBuild) {
      if (!check.ready && onDownloadData)
        return { id: "data", label: "Download map data", disabled: false };
      return { id: "build", label: "Build", disabled: !check.ready || busy };
    }
    // Changes since the last build (a story switched on, an edit): build before play,
    // or the game runs the old build without them.
    if (!status.current)
      return { id: "rebuild", label: "Build again", disabled: !check.ready || busy };
    if (status.installed && status.installed_current)
      return {
        id: "play",
        label: status.active ? "Play" : "Switch on and play",
        disabled: false,
      };
    return { id: "install", label: "Install in the game", disabled: !check.install_ready };
  });

  function doNext() {
    if (next.id === "data") onDownloadData?.();
    else if (next.id === "build" || next.id === "rebuild") void build();
    else confirm = next.id;
  }
</script>

<section class="build" aria-label="Build and play">
  {#if loadError}
    <ErrorBox error={loadError} onRetry={load} />
  {:else if !check || !switches || !status}
    <p class="note">Checking what the build needs...</p>
  {:else}
    <div class="state {headline.tone}">
      <p class="headline">{headline.text}</p>
      <ol class="steps" aria-label="Steps to play this map">
        {#each steps as step (step.id)}
          <li class={step.state} aria-current={step.state === "now" ? "step" : undefined}>
            {step.label}
          </li>
        {/each}
      </ol>

      {#if building}
        <div class="bar"><span style:width="{Math.round(barFraction * 100)}%"></span></div>
        <p class="now">{barMessage || "starting"}</p>
        <p class="times">
          {#if elapsedS !== null}Running for {clock(elapsedS)}.{/if}
          {#if live?.left_s != null && live.left_s > 0}
            {live.slower_than_expected ? "Slower than last time;" : "About"}
            {minutes(live.left_s)} left.
          {/if}
        </p>
        <div class="actions">
          {#if stopper}
            <button
              disabled={stopping}
              onclick={() => {
                stopper?.abort();
                stopping = true;
              }}>{stopping ? "Stopping..." : "Stop"}</button
            >
          {:else if live}
            <button disabled={stopping} onclick={stopOther}
              >{stopping ? "Stopping..." : "Stop"}</button
            >
          {/if}
        </div>
        {#if stopping}
          <p class="sub">
            It stops at the builder's next check; inside a long step that can take a few minutes.
            What was built before is kept.
          </p>
        {/if}
        <details class="fold">
          <summary>More about this build</summary>
          {#if live?.recent?.length}
            <ol class="recent">
              {#each live.recent as line, i (i)}
                <li><span class="t">{clock(line.elapsed_s)}</span> {line.message}</li>
              {/each}
            </ol>
          {/if}
          <p class="sub">
            {#if live}The estimate comes from {live.estimate_from}.{/if}
            Keep SAndbox Earth open until it finishes; you can look at other maps meanwhile and come
            back here. If the computer sleeps or the connection drops, the build carries on and
            this page picks it up again. The bar moves by how long each step took last time.
            {#if !stopper && !live}
              This map is being built by another SAndbox Earth window or program on this
              computer; this page updates when it ends.
            {/if}
          </p>
        </details>
      {:else if progress}
        <div class="bar"><span style:width="{Math.round(progress.fraction * 100)}%"></span></div>
        <p class="now">{progress.what}: {progress.message}</p>
        {#if stopper}
          <div class="actions">
            <button
              disabled={stopping}
              onclick={() => {
                stopper?.abort();
                stopping = true;
              }}>{stopping ? "Stopping..." : "Stop"}</button
            >
          </div>
        {/if}
      {:else}
        <p class="sub">
          {#if !hasBuild}
            A build takes about {minutes(status.estimate_s ?? 900)} and needs about {gb(
              check.space_needed_bytes,
            )} of space.
          {:else}
            {gb(status.bytes ?? 0)}.
            {#if status.active && status.installed_current}
              Installed and switched on. Press Play to start or resume.
            {:else if status.installed && status.installed_current}
              Installed; another map is switched on.
            {:else if status.installed}
              Install again to put this build in the game.
            {:else}
              Install it to play it.
            {/if}
          {/if}
        </p>
        {#if status.transfer_active}
          <p class="note">Progress transfer is set for New Game. Clear it below to build a fresh start.</p>
        {/if}
        {#if hasBuild && check.rebuild && !status.current}
          <p class="sub">
            {#if check.rebuild.mode === "scripts"}
              The next build makes only the game script and the small files again (missions,
              gangs, pins, weather, the starter house): about {minutes(check.rebuild.estimate_s)}.
              The rest of the map is taken from the last build.
            {:else if check.rebuild.mode !== "full"}
              The next build keeps part of the last build: about {minutes(
                check.rebuild.estimate_s,
              )}. {check.rebuild.why.join(" ")}
            {:else}
              The next build makes the whole map again: about {minutes(
                check.rebuild.estimate_s,
              )}. {check.rebuild.why.join(" ")}
            {/if}
            <strong>{check.rebuild.saves?.summary ?? "Save compatibility will be checked after building."}</strong>
          </p>
        {/if}
        {#if hasBuild && !status.current && status.outdated_because?.length}
          <details class="fold">
            <summary>Why out of date?</summary>
            <p class="sub">
              {status.outdated_because.join(" ")} Build again to get the changes; until then the
              map plays as it was built.
            </p>
          </details>
        {/if}
        {#if stopped}
          <p class="note">
            Stopped. Nothing was changed; the previous build, if any, is kept. If the ground,
            roads and buildings were done before you stopped, the next build carries on from
            there.
          </p>
        {:else if unfinishedRun && !actionError}
          <p class="note">{unfinishedRun.summary}</p>
          {#if unfinishedRun.state === "failed" && (unfinishedRun.message || unfinishedRun.fix)}
            <details class="fold">
              <summary>What went wrong</summary>
              <p class="sub">
                {unfinishedRun.message ?? ""}
                {unfinishedRun.fix ?? ""}
              </p>
              {#if unfinishedRun.detail}<pre class="detail">{unfinishedRun.detail}</pre>{/if}
            </details>
          {/if}
        {/if}
        {#if built}
          <p class="ok">
            Built: {built.files} files, {gb(built.bytes)}.{built.rebuilt === "scripts"
              ? " Only the script and the small files were made again."
              : built.rebuilt_note
                ? ` ${built.rebuilt_note}`
                : ""}
          </p>
          {#if built.previous_build}
            <p class="note">{built.saves_carry_over
              ? "Saves from the previous build will still load."
              : "This build uses a different save folder. Previous saves stay on disk."}</p>
          {/if}
          {#each built.gameplay_notes ?? [] as note}
            <p class="note">{note}</p>
          {/each}
          {#if built.story_note}
            <p class="note">{built.story_note}</p>
          {/if}
        {/if}
        <div class="actions">
          <button class="primary" disabled={next.disabled} onclick={doNext}>{next.label}</button>
          {#if hasBuild && next.id !== "rebuild"}
            <button disabled={!check.ready || status.building === true} onclick={build}>
              Build again
            </button>
          {/if}
          {#if hasBuild && next.id !== "install" && !status.installed_current}
            <button disabled={!check.install_ready} onclick={() => (confirm = "install")}>
              Install as built
            </button>
          {/if}
        </div>
        {#if next.id === "play" && !status.active}
          <p class="sub">
            Another map is switched on in the game. Play switches this one on first; nothing is
            copied and the other map stays installed.
          </p>
        {:else if next.id === "data"}
          <p class="sub">The map data for this place is not all downloaded yet.</p>
        {/if}
      {/if}
    </div>

    {#if hasBuild && !status.building && !progress && !confirm}
      {#key `${mapId}|${status.output_sha256}|${gameplayStamp}`}
        <ProgressTransfer {engine} {mapId} changed={load} />
      {/key}
    {/if}

    {#if actionError && !progress}
      <ErrorBox error={actionError} onDismiss={() => (actionError = null)} />
    {/if}

    {#if !progress && !building}
      {#if confirm === "install"}
        <div class="confirm" role="alertdialog" aria-label="Install the map">
          <p><strong>Install "{mapName}" in the game copy?</strong></p>
          <p class="sub">
            It becomes the map the game loads and replaces the one switched on before, which stays
            installed: you can switch back in the Library. About {gb(
              status.bytes ?? check.install_space_needed_bytes,
            )} is copied into the game copy. Your game folder is not touched.
          </p>
          {#if (status.older_saves ?? 0) > 0}
            <p class="sub">
              {status.older_saves} save{status.older_saves ===
              1
                ? ""
                : "s"} from its older builds stay on disk in the game copy (saearth-saves) but cannot
              be loaded into this build.
            </p>
          {/if}
          <div class="actions">
            <button class="primary" onclick={install}>Install</button>
            <button onclick={() => (confirm = null)}>Cancel</button>
          </div>
        </div>
      {:else if confirm === "play"}
        <div class="confirm" role="alertdialog" aria-label="Start the game">
          <p><strong>Start the game with "{mapName}"?</strong></p>
          <p class="sub">
            {#if !status.active}This map is switched on first, in place of the one the game loads
              now.{/if}
            The game starts from the game copy. Choose New Game or load a save listed for this build.
          </p>
          <div class="actions">
            <button class="primary" onclick={play}>Start the game</button>
            <button onclick={() => (confirm = null)}>Cancel</button>
          </div>
        </div>
      {/if}
      {#if justInstalled && !launched && !confirm}
        <p class="ok">Installed and switched on. Press Play to start the game.</p>
      {/if}
      {#if launched}
        <p class="ok">The game is starting.</p>
      {/if}
      {#if !check.install_ready && hasBuild}
        <p class="note">
          The game copy is not ready for this map yet: {check.install_items
            .map((i) => i.title)
            .join(", ")}.
          {#if onOpenSetup}<button class="linkish" onclick={onOpenSetup}>Open setup</button>{/if}
        </p>
      {/if}
    {/if}

    {#if openItems.length > 0}
      <ul class="items">
        {#each openItems as item (item.id)}
          <li class={item.state}>
            <strong>{item.title}</strong>
            <span>{item.summary}</span>
            {#if item.action && !progress}
              <button onclick={() => doItem(item)}>{item.action.label}</button>
            {/if}
            {#if item.explanation}
              <details class="fold">
                <summary>Why?</summary>
                <span class="sub">{item.explanation}</span>
              </details>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}

    {#if hasBuild && findings && findings.total > 0 && !building}
      <div class="findings">
        <p class="note">
          <strong
            >{findings.on_map ?? findings.total} place{(findings.on_map ?? findings.total) === 1
              ? ""
              : "s"} may need a look</strong
          >{#if findings.by_severity.high}, {findings.by_severity.high} important{/if}.
          {#if findings.notes}Plus {findings.notes} note{findings.notes === 1 ? "" : "s"} from the
            build.{/if}
        </p>
        {#if findings.groups?.length}
          <ul class="groups">
            {#each allGroups ? findings.groups : findings.groups.slice(0, GROUPS_SHOWN) as g (g.kind)}
              <li class={g.severity}>
                {#if g.on_map > 0 && onOpenWorldMap}
                  <button
                    class="group"
                    title={g.explain || null}
                    onclick={() => onOpenWorldMap?.(mapId, "findings", g.title)}
                  >
                    <span class="n">{g.count}</span>
                    <span class="title">{g.title}</span>
                    <span class="sev">{SEVERITY_WORD[g.severity] ?? g.severity}</span>
                  </button>
                {:else}
                  <span class="group static" title={g.explain || null}>
                    <span class="n">{g.count}</span>
                    <span class="title">{g.title}</span>
                    <span class="sev">{SEVERITY_WORD[g.severity] ?? g.severity}</span>
                  </span>
                {/if}
                {#if g.explain && g.severity === "high"}
                  <span class="sub">{g.explain}</span>
                {/if}
              </li>
            {/each}
          </ul>
          {#if findings.groups.length > GROUPS_SHOWN}
            <button class="linkish" onclick={() => (allGroups = !allGroups)}>
              {allGroups ? "Show fewer" : `Show all ${findings.groups.length} kinds`}
            </button>
          {/if}
        {/if}
        <details class="fold">
          <summary>What are these?</summary>
          <p class="sub">
            Spots where the map data did not fit the game well, or where the builder had to guess.
            The map plays without fixing them. Click a line to see those places on the world map.
          </p>
        </details>
      </div>
    {/if}

    {#if hasBuild && !building}
      <details
        class="fold houses"
        ontoggle={(e) => (e.currentTarget as HTMLDetailsElement).open && loadHouses()}
      >
        <summary>Safe houses{houses ? ` (${houses.houses.length})` : ""}</summary>
        {#if housesError}<ErrorBox error={housesError} onDismiss={() => (housesError = null)} />{/if}
        {#if houses}
          {#if houses.houses.length === 0}
            <p class="sub">The last build has no safe houses.</p>
          {:else}
            {#if anyPad}
              <p class="note warn">{houses.pad_warning}</p>
            {/if}
            <table class="house-table">
              <thead>
                <tr><th>House</th><th>Garage</th><th>Use</th></tr>
              </thead>
              <tbody>
                {#each houses.houses as h (h.pick_id)}
                  <tr>
                    <td>
                      {h.name ?? (h.size ? `${h.size} house` : "House")}{h.starter
                        ? " (starter)"
                        : ""}
                      {#if h.price}<span class="sub">${h.price.toLocaleString("en-US")}</span>{/if}
                      {#if h.place_words}<span class="sub">{h.place_words}</span>{/if}
                      {#if h.in_next_build === false}
                        <span class="sub">Left out at the next build.</span>
                      {:else if h.in_last_build === false}
                        <span class="sub"
                          >{h.user_added ? "Added by you" : "New"}: made at the next build.</span
                        >
                      {/if}
                      {#if h.in_next_build === false}
                        <!-- removed: nothing to choose -->
                      {:else if h.starter_wanted && !h.starter}
                        <span class="sub">Starter from the next build.</span>
                      {:else if !h.starter && !h.starter_wanted}
                        <button
                          class="linkish"
                          disabled={houseBusy !== null}
                          onclick={() => setStarter(h.pick_id)}>Make this the starter</button
                        >
                      {/if}
                    </td>
                    <td>
                      {h.garage.words}
                      {#if h.garage.reason && h.garage.kind !== "tagged"}
                        <span class="sub">{h.garage.reason}</span>
                      {/if}
                      {#if h.garage.changes_next_build}
                        <span class="sub">Changes at the next build.</span>
                      {/if}
                    </td>
                    <td>
                      {#if h.garage.built || !h.garage.built_on}
                        <input
                          type="checkbox"
                          aria-label="Garage of this house"
                          checked={h.garage.wanted}
                          disabled={houseBusy !== null}
                          onchange={(e) =>
                            setGarage(h.pick_id, (e.currentTarget as HTMLInputElement).checked)}
                        />
                      {/if}
                    </td>
                  </tr>
                {/each}
              </tbody>
            </table>
            <p class="sub">
              Untick a garage to leave it out. Add your own safe house, or remove one, on the
              world map (Safe houses).
              {houses.next_build ??
                "Takes effect when the map is built again. The new build starts from a new game: saves of the current build cannot be loaded into it."}
              The starter is the house you own and wake up at in a new game.
              {#if houses.starter_choice}
                <button class="linkish" disabled={houseBusy !== null} onclick={() => setStarter("")}
                  >Let the tool choose the starter</button
                >
              {/if}
            </p>
          {/if}
        {/if}
      </details>
    {/if}

    <details class="fold settings">
      <summary>Settings for the next build</summary>
      <label class="row">
        <span>Forest in mapped woods</span>
        <select
          value={switches.forest}
          disabled={progress !== null || building}
          onchange={(e) => setSwitch("forest", (e.currentTarget as HTMLSelectElement).value)}
        >
          {#each FOREST as [value, label] (value)}<option {value}>{label}</option>{/each}
        </select>
      </label>
      <label class="row">
        <span>Traffic drives on the</span>
        <select
          value={switches.driving_side ?? "right"}
          disabled={progress !== null || building}
          onchange={(e) =>
            setSwitch("driving_side", (e.currentTarget as HTMLSelectElement).value)}
        >
          <option value="right">Right</option>
          <option value="left">Left</option>
        </select>
      </label>
      {#if switches.driving_side === "left"}
        <p class="sub">
          Traffic, signs, signals and street furniture move to the left, and the lane lines
          move to match. The game's traffic is kept on the left by the runtime plugin: if
          Setup offers to update it, do that before you play.
        </p>
      {/if}
      {#if style}
        <label class="row stack">
          <span>Biome</span>
          <select
            value={style.biome.setting}
            disabled={progress !== null || building}
            onchange={(e) => setStyle("biome", (e.currentTarget as HTMLSelectElement).value)}
          >
            <option value="">{automatic(style.biome.automatic)}</option>
            {#each style.biome.choices as b (b.name)}
              <option value={b.name}>{b.name}{b.tested ? "" : " (not tested in game yet)"}</option>
            {/each}
            {#if style.biome.problem}
              <option value={style.biome.setting}>{style.biome.setting} (not available)</option>
            {/if}
          </select>
        </label>
        <label class="row stack">
          <span>Locale</span>
          <select
            value={style.locale.setting}
            disabled={progress !== null || building}
            onchange={(e) => setStyle("locale", (e.currentTarget as HTMLSelectElement).value)}
          >
            <option value="">{automatic(style.locale.automatic)}</option>
            {#each style.locale.choices as loc (loc.name)}
              <option value={loc.name}
                >{loc.name}{loc.default ? " (for countries no other locale names)" : ""}</option
              >
            {/each}
            {#if style.locale.problem}
              <option value={style.locale.setting}>{style.locale.setting} (not available)</option>
            {/if}
          </select>
        </label>
        <p class="sub">
          The biome sets the ground, plants and farmland; the locale sets the building style and
          road markings.
          {#if style.building_preset.name}
            The next build uses the {style.biome.next_build} biome and the {style.locale
              .next_build} locale: buildings in the {style.building_preset.name} style.
          {/if}
          {#if style.biome.setting}
            Automatic would be the {style.biome.automatic.name} biome ({style.biome.automatic
              .why}).
          {/if}
          {#if style.locale.setting}
            Automatic would be the {style.locale.automatic.name} locale ({style.locale.automatic
              .why}).
          {/if}
          {#if style.locale.automatic.build_downloads}
            The map's country is not downloaded yet; the next build downloads it first (it needs
            a connection then), or choose the locale and the driving side here.
          {:else if !style.locale.automatic.downloaded}
            The map's country is not downloaded yet, so the automatic locale would be the default
            one; download the map's data to read it.
          {/if}
        </p>
        {#if style.biome.problem}<p class="note warn">{style.biome.problem}</p>{/if}
        {#if style.locale.problem}<p class="note warn">{style.locale.problem}</p>{/if}
      {/if}
      {#if styleError}<ErrorBox error={styleError} onDismiss={() => (styleError = null)} />{/if}
      {#each TOGGLES as [key, label, hint] (key)}
        <label class="row check" title={hint}>
          <input
            type="checkbox"
            checked={switches[key] as boolean}
            disabled={progress !== null || building}
            onchange={(e) => setSwitch(key, (e.currentTarget as HTMLInputElement).checked)}
          />
          <span>{label}<span class="sub">{hint}</span></span>
        </label>
      {/each}
      <p class="sub">
        The scenic ring reaches {switches.ring_km} km from the center. Everything else uses the
        standard settings.
      </p>
      {#if switchError}<ErrorBox error={switchError} onDismiss={() => (switchError = null)} />{/if}
      <details class="fold weather">
        <summary>
          Weather{#if weather}: {weather.weather.label}
            {weather.weather.source === "default" ? "(suggested for the place)" : ""}{/if}
        </summary>
        {#if weather}
          {#if weather.problem}<p class="note">{weather.problem}</p>{/if}
          {#key mapId}
            <WeatherPicker
              {engine}
              lat={weather.center[0]}
              lon={weather.center[1]}
              value={weather.setting
                ? { profile: weather.setting.profile, mix: weather.setting.mix }
                : null}
              onChange={setWeather}
              disabled={progress !== null || building || weatherBusy}
            />
          {/key}
        {/if}
        {#if weatherError}
          <ErrorBox error={weatherError} onDismiss={() => (weatherError = null)} />
        {/if}
      </details>
    </details>

    <details class="fold">
      <summary>Space, the last build and the last game</summary>
      <p class="sub">
        Building needs about {gb(check.space_needed_bytes)} of space in the library. Installing puts
        a copy of about {gb(check.install_space_needed_bytes)} into the game copy; your game folder
        is never changed.
        {#if hasBuild && check.requires_note}{check.requires_note}{/if}
      </p>
      {#if status.log?.length}
        <details class="fold">
          <summary>What the last build did ({status.log.length} notes)</summary>
          <pre class="log">{status.log.map((l) => l.message).join("\n")}</pre>
        </details>
      {/if}
      {#if launched || status.active}
        <button class="linkish" onclick={readLog}>What happened in the last game run?</button>
      {/if}
      {#if runLog}
        <div class={`runlog ${runLog.state}`}>
          <p>{runLog.summary}</p>
          {#if runLog.runtime_log.length > 0}
            <details>
              <summary>Details</summary>
              <pre>{runLog.runtime_log.join("\n")}</pre>
            </details>
          {/if}
        </div>
      {/if}
    </details>
  {/if}
</section>

<style>
  .build {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .state {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 10px 12px;
    border: 1px solid var(--line);
    border-left: 4px solid var(--muted);
    border-radius: 6px;
    background: var(--panel);
  }
  .state.ok {
    border-left-color: var(--ok);
  }
  .state.busy {
    border-left-color: var(--accent);
  }
  .state.todo {
    border-left-color: var(--accent);
  }
  .headline {
    margin: 0;
    font-size: 16px;
    font-weight: 600;
  }
  .steps {
    display: flex;
    gap: 4px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .steps li {
    flex: 1;
    padding: 3px 0 0;
    border-top: 3px solid var(--line);
    font-size: 12px;
    color: var(--muted);
    white-space: nowrap;
  }
  .steps li.done {
    border-top-color: var(--ok);
  }
  .steps li.stale {
    border-top-color: var(--muted);
  }
  .steps li.now {
    border-top-color: var(--accent);
    color: var(--text);
    font-weight: 600;
  }
  .now {
    margin: 0;
    font-size: 13px;
  }
  .times {
    margin: 0;
    font-size: 13px;
    color: var(--muted);
  }
  .items {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .items li {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 6px 8px;
    border-left: 3px solid var(--accent);
    background: var(--panel);
    font-size: 13px;
  }
  .items li.problem {
    border-left-color: var(--bad);
  }
  .items li.warning {
    border-left-color: var(--muted);
  }
  .items li button {
    align-self: flex-start;
    margin-top: 4px;
  }
  .sub {
    display: block;
    margin: 0;
    color: var(--muted);
    font-size: 12px;
  }
  .note,
  .ok {
    margin: 0;
    font-size: 13px;
  }
  .ok {
    color: var(--ok);
  }
  .fold {
    font-size: 13px;
  }
  .fold summary {
    cursor: pointer;
    color: var(--muted);
    font-size: 12px;
  }
  .fold[open] summary {
    margin-bottom: 6px;
  }
  .settings > summary,
  .build > .fold > summary {
    font-size: 13px;
    color: var(--text);
  }
  .row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin: 4px 0;
  }
  .row.check {
    justify-content: flex-start;
    align-items: flex-start;
  }
  /* A label over a long list (Biome, Locale): the list takes the panel's width. */
  .row.stack {
    flex-direction: column;
    align-items: stretch;
    gap: 2px;
  }
  .row.stack select {
    width: 100%;
    min-width: 0;
  }
  .row.check input {
    width: auto;
    margin-top: 3px;
  }
  select {
    font: inherit;
    color: inherit;
    background: var(--bg);
    border: 1px solid var(--line);
    border-radius: 6px;
    padding: 4px 6px;
  }
  .actions {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
  }
  .bar {
    height: 8px;
    border-radius: 4px;
    background: var(--bg);
    overflow: hidden;
  }
  .bar span {
    display: block;
    height: 100%;
    background: var(--accent);
    transition: width 0.6s ease;
  }
  .house-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
  }
  .house-table th {
    text-align: left;
    color: var(--muted);
    font-weight: 500;
  }
  .house-table td,
  .house-table th {
    padding: 3px 4px;
    vertical-align: top;
    border-bottom: 1px solid var(--line);
  }
  .house-table input {
    width: auto;
  }
  .note.warn {
    color: var(--accent);
  }
  .recent {
    margin: 0 0 6px;
    padding: 0;
    list-style: none;
    font-size: 12px;
    color: var(--muted);
  }
  .recent .t {
    display: inline-block;
    min-width: 72px;
    font-family: var(--mono);
  }
  .findings {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .groups {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .group {
    display: grid;
    grid-template-columns: 36px 1fr auto;
    gap: 6px;
    width: 100%;
    padding: 4px 6px;
    text-align: left;
    font-size: 12px;
    border-radius: 4px;
    border-left: 3px solid var(--line);
  }
  .groups li.high .group {
    border-left-color: var(--bad);
  }
  .groups li.medium .group {
    border-left-color: var(--accent);
  }
  .group.static {
    color: var(--muted);
  }
  .group .n {
    font-family: var(--mono);
    text-align: right;
  }
  .group .sev {
    color: var(--muted);
  }
  .confirm {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 8px;
    border: 1px solid var(--accent);
    border-radius: 6px;
  }
  .confirm p {
    margin: 0;
    font-size: 13px;
  }
  .linkish {
    border: none;
    background: none;
    padding: 0;
    color: var(--ring);
    text-decoration: underline;
    align-self: flex-start;
  }
  .log,
  .detail,
  .runlog pre {
    max-height: 220px;
    overflow: auto;
    white-space: pre-wrap;
    font-family: var(--mono);
    font-size: 11px;
  }
  .runlog {
    font-size: 13px;
    padding: 6px 8px;
    border-left: 3px solid var(--muted);
  }
  .runlog.crashed {
    border-left-color: var(--bad);
  }
  .runlog.ok {
    border-left-color: var(--ok);
  }
</style>
