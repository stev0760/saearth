<script lang="ts">
  // The generated story of a map: make it, read it, clear it. Every action is an engine
  // call (generate_story, list_story, clear_story). Generated missions are ordinary
  // mission documents, so hand edits to them are kept when the story is made again.
  import ErrorBox from "./ErrorBox.svelte";
  import type { EngineClient } from "./engine";

  interface Mission {
    id: string;
    number: number;
    title: string;
    template: string;
    origin: string;
    contact_name: string | null;
    place_name: string | null;
    unlocks_after: string[] | string | null;
    reward: number | { money?: number } | null;
    time_limit_s: number | null;
    compiles: boolean;
    problems: string[];
  }
  interface Story {
    map_id: string;
    generated: boolean;
    size: string | null;
    missions: Mission[];
    skipped: { template: string; contact: string | null; reason: string }[];
  }

  interface Props {
    engine: EngineClient;
    mapId: string;
  }
  let { engine, mapId }: Props = $props();

  let open = $state(false);
  let story = $state<Story | null>(null);
  let error = $state<unknown>(null);
  let busy = $state(false);
  let size = $state<"short" | "medium" | "long">("medium");
  let confirmClear = $state(false);
  // What the next build carries: the four stock side jobs, gang districts and the
  // map's missions (the build setting side_jobs), or none of them.
  const EVERYTHING = "firefighter,vigilante,paramedic,taxi,gangs,missions";
  let inBuild = $state<boolean | null>(null);

  const KINDS: Record<string, string> = {
    delivery: "Timed delivery",
    heat: "Collect and lose the heat",
    chase: "Chase",
    defend: "Defend",
    takeover: "Take over a district",
    race: "Street race",
    dealing: "Dealing run",
  };
  const kind = (t: string) => KINDS[t] ?? "Hand-written";
  const money = (r: Mission["reward"]) => (typeof r === "number" ? r : (r?.money ?? 0));
  const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;

  async function load() {
    error = null;
    try {
      story = await engine.call<Story>("list_story", { map_id: mapId });
      const now = await engine.call<{ side_jobs: string }>("set_build_switches", {
        map_id: mapId,
      });
      inBuild = now.side_jobs.split(",").includes("missions");
    } catch (e) {
      error = e;
    }
  }

  $effect(() => {
    void mapId;
    story = null;
    confirmClear = false;
    void load();
  });

  async function generate() {
    busy = true;
    error = null;
    try {
      await engine.call("generate_story", { map_id: mapId, size });
      // A story that was just made is meant to be played: put it in the next build.
      if (!inBuild) {
        await engine.call("set_build_switches", { map_id: mapId, side_jobs: EVERYTHING });
      }
      await load();
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  async function setInBuild(on: boolean) {
    busy = true;
    error = null;
    try {
      const out = await engine.call<{ side_jobs: string }>("set_build_switches", {
        map_id: mapId,
        side_jobs: on ? EVERYTHING : "",
      });
      inBuild = out.side_jobs.split(",").includes("missions");
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  async function clear() {
    busy = true;
    error = null;
    confirmClear = false;
    try {
      await engine.call("clear_story", { map_id: mapId });
      await load();
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  let broken = $derived(story?.missions.filter((m) => !m.compiles).length ?? 0);
</script>

<details
  class="fold story"
  bind:open
  ontoggle={() => {
    if (open && !story) void load();
  }}
>
  <summary>
    Story and missions
    {#if story && story.missions.length > 0}
      <span class="state" class:off={inBuild === false}>
        {story.missions.length} made, {inBuild ? "in the next build" : "NOT in the next build"}
      </span>
    {:else if story}
      <span class="state">none yet</span>
    {/if}
  </summary>
  {#if error}
    <ErrorBox {error} onDismiss={() => (error = null)} />
  {/if}
  {#if !story}
    {#if !error}<p class="sub">Reading the story...</p>{/if}
  {:else}
    <p class="sub">
      A chain of missions made from this map's own places, contacts and districts. Each one
      can be changed or removed afterwards, by hand or through an assistant; making the story
      again keeps those changes. Missions reach the game when they are switched on for the
      next build.
    </p>
    <div class="row">
      <label>
        Length
        <select bind:value={size} disabled={busy}>
          <option value="short">Short</option>
          <option value="medium">Medium</option>
          <option value="long">Long</option>
        </select>
      </label>
      <button class="primary" disabled={busy} onclick={generate}>
        {busy ? "Working..." : story.missions.length ? "Make the story again" : "Make a story"}
      </button>
      {#if story.missions.length > 0}
        <button disabled={busy} onclick={() => (confirmClear = true)}>Clear</button>
      {/if}
    </div>
    {#if inBuild !== null}
      <label class="inbuild">
        <input
          type="checkbox"
          checked={inBuild}
          disabled={busy}
          onchange={(e) => setInBuild(e.currentTarget.checked)}
        />
        Put the missions, gang districts and the four side jobs (taxi, paramedic,
        firefighter, vigilante) in the next build
      </label>
      {#if inBuild && story.missions.length > 0}
        <p class="sub">
          They reach the game when the map is built and installed again. Start a new game to
          see the opening.
        </p>
      {:else if story.missions.length > 0}
        <p class="warn">These missions are switched off: a build now leaves them out.</p>
      {/if}
    {/if}
    {#if confirmClear}
      <div class="confirm" role="alertdialog" aria-label="Clear the story">
        <p>
          <strong>Remove the generated missions?</strong> Missions you wrote yourself are kept.
        </p>
        <div class="row">
          <button class="danger" onclick={clear}>Remove them</button>
          <button onclick={() => (confirmClear = false)}>Keep them</button>
        </div>
      </div>
    {/if}

    {#if story.missions.length === 0}
      <p class="sub">This map has no missions yet.</p>
    {:else}
      <p class="count">
        {story.missions.length} mission{story.missions.length === 1 ? "" : "s"}{#if broken > 0}, {broken}
          with a problem{/if}.
      </p>
      <ol class="missions">
        {#each story.missions as m (m.id)}
          <li class:bad={!m.compiles}>
            <div class="head">
              <strong>{m.title || kind(m.template)}</strong>
              <span class="kind">{kind(m.template)}</span>
            </div>
            <div class="meta">
              {[
                [m.contact_name, m.place_name].filter(Boolean).join(" at "),
                money(m.reward) ? "$" + money(m.reward).toLocaleString() : "",
                m.time_limit_s ? mmss(m.time_limit_s) : "",
              ]
                .filter(Boolean)
                .join(" · ")}
              {#if m.origin !== "generated"}
                · <span class="edited">{m.origin === "hand" ? "written by hand" : "edited"}</span>
              {/if}
            </div>
            {#if !m.compiles}
              <ul class="problems">
                {#each m.problems as p, i (i)}<li>{p}</li>{/each}
              </ul>
            {/if}
          </li>
        {/each}
      </ol>
    {/if}
    {#if story.skipped.length > 0}
      <details class="fold">
        <summary>Kinds of mission this map could not get ({story.skipped.length})</summary>
        <ul class="skipped">
          {#each story.skipped as s, i (i)}
            <li><strong>{kind(s.template)}</strong>: {s.reason}</li>
          {/each}
        </ul>
      </details>
    {/if}
  {/if}
</details>

<style>
  .story {
    font-size: 13px;
  }
  .story > summary {
    cursor: pointer;
    font-weight: 600;
  }
  .sub {
    margin: 6px 0;
    color: var(--muted);
  }
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    margin: 6px 0;
  }
  label {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    color: var(--muted);
  }
  select {
    padding: 2px 4px;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: var(--bg);
    color: var(--text);
    font: inherit;
  }
  .inbuild {
    display: flex;
    align-items: flex-start;
    gap: 6px;
    margin: 4px 0 8px;
    color: var(--text);
  }
  .inbuild input {
    flex: none;
    width: auto;
    margin: 3px 0 0;
  }
  .state {
    margin-left: 8px;
    font-weight: 400;
    font-size: 12px;
    color: var(--muted);
  }
  .state.off,
  .warn {
    color: var(--bad);
  }
  .warn {
    margin: 0 0 8px;
  }
  .confirm {
    padding: 8px 10px;
    border: 1px solid var(--bad);
    border-radius: 6px;
  }
  .confirm p {
    margin: 0 0 6px;
  }
  .count {
    margin: 6px 0 4px;
  }
  .missions {
    display: flex;
    flex-direction: column;
    gap: 4px;
    margin: 0;
    padding: 0 0 0 22px;
  }
  .missions > li {
    padding: 4px 8px;
    border: 1px solid var(--line);
    border-radius: 6px;
    background: var(--bg);
    overflow-wrap: break-word;
  }
  .missions > li.bad {
    border-color: var(--bad);
  }
  .head {
    display: flex;
    justify-content: space-between;
    gap: 8px;
  }
  .kind {
    flex: none;
    font-size: 12px;
    color: var(--muted);
  }
  .meta {
    font-size: 12px;
    color: var(--muted);
  }
  .edited {
    color: var(--accent);
  }
  .problems,
  .skipped {
    margin: 4px 0 0;
    padding-left: 18px;
    font-size: 12px;
  }
  .problems {
    color: var(--bad);
  }
</style>
