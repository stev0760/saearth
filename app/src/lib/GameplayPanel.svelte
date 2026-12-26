<script lang="ts">
  // The gameplay setup of a map in the wizard's build step: Story, Free Roam or Custom.
  // What each setup switches on and which one was chosen are the engine's
  // (get_gameplay, set_gameplay); this panel shows them and passes the choice on.
  import { onMount, type ComponentProps } from "svelte";
  import BuildPanel from "./BuildPanel.svelte";
  import StoryPanel from "./StoryPanel.svelte";
  import ErrorBox from "./ErrorBox.svelte";

  let { fresh, onReady, ...build }: ComponentProps<typeof BuildPanel> & {
    /** A map new in this wizard: with no setup chosen yet, Story is chosen for it. */
    fresh: boolean;
    onReady: () => void;
  } = $props();

  type Setup = "story" | "roam" | "custom";
  type Gameplay = {
    setup: Setup | null;
    chosen: boolean;
    side_jobs: string[];
    spots: { safe_house: number; betting_shop: number };
    notes: string[];
  };
  type Work = { work: { jobs: unknown[]; prepared: boolean } };
  const SETUPS: [Setup, string][] = [
    ["story", "Story (recommended)"],
    ["roam", "Free Roam"],
    ["custom", "Custom"],
  ];
  const labels: Record<string, string> = {
    missions: "Story missions", gangs: "Gang territory",
    firefighter: "Firefighter", paramedic: "Paramedic", taxi: "Taxi", vigilante: "Vigilante",
    work: "Repeatable paid jobs", income: "House and territory income", betting: "Horse-race betting",
  };
  let panel: BuildPanel | undefined = $state();
  let gameplay = $state<Gameplay | null>(null);
  let work = $state<Work["work"] | null>(null);
  let busy = $state(false);
  let error = $state<unknown>(null);
  // Null for a map that never had a setup chosen (resumed, made elsewhere): no setup is
  // shown as chosen then, unlike a Custom setup with everything off.
  let mode = $derived<Setup | null>(gameplay?.setup ?? null);
  let selected = $derived(gameplay?.side_jobs ?? []);

  /** Read what depends on the map's story and switches again: the paid jobs and the
   * build panel's plan (whether the next build keeps the saves). */
  async function refresh() {
    try {
      work = (await build.engine.call<Work>("get_economy", { map_id: build.mapId })).work;
      await panel?.refreshGameplay();
    } catch (e) {
      error = e;
    }
  }

  async function choose(setup: Setup, jobs?: string[]) {
    busy = true;
    error = null;
    try {
      gameplay = await build.engine.call<Gameplay>("set_gameplay", {
        map_id: build.mapId, setup, ...(jobs ? { side_jobs: jobs.join(",") } : {}),
      });
      onReady();
      await refresh();
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  async function load() {
    error = null;
    try {
      const found = await build.engine.call<Gameplay>("get_gameplay", { map_id: build.mapId });
      work = (await build.engine.call<Work>("get_economy", { map_id: build.mapId })).work;
      // Chosen before the build panel is shown, so its first plan is already for Story.
      if (fresh && !found.chosen) await choose("story");
      else {
        gameplay = found;
        onReady();
      }
    } catch (e) {
      error = e;
    }
  }
  onMount(() => { void load(); });

  function toggle(key: string, on: boolean) {
    return choose("custom", on ? [...selected, key] : selected.filter((k) => k !== key));
  }
</script>

{#if error}
  <ErrorBox {error} onRetry={load} />
{/if}
{#if gameplay}
  <fieldset disabled={busy}>
    <legend>Gameplay</legend>
    <div class="actions">
      {#each SETUPS as [key, name] (key)}
        <button class:primary={mode === key} aria-pressed={mode === key}
          onclick={() => choose(key)}>{name}</button>
      {/each}
    </div>
    {#if mode === "custom"}
      <div class="options">
        {#each Object.entries(labels) as [key, label] (key)}
          <label><input type="checkbox" checked={selected.includes(key)}
            disabled={key === "gangs" && selected.includes("missions")}
            onchange={(e) => toggle(key, e.currentTarget.checked)} />
            {label}</label>
        {/each}
      </div>
      {#if selected.includes("missions")}
        <p class="sub">Story missions include gang territory.</p>
      {/if}
    {:else if mode === "story"}
      <p>Take your town back from the Ballas. Earn money from jobs, houses and territory.
        Includes all four vehicle jobs, and horse-race betting where the map has a betting shop.</p>
    {:else if mode === "roam"}
      <p>Explore with the four vehicle jobs: taxi, firefighter, paramedic and vigilante. No
        story missions or gang territory.</p>
    {:else}
      <p>No gameplay setup has been chosen for this map yet: the next build has no missions
        or side jobs. Choose one above.</p>
    {/if}
    {#if mode !== "story" && mode !== null && !selected.includes("missions")}
      <p class="sub">If you made a story, it is kept and comes back when story missions are switched on again.</p>
    {/if}
    <p class="sub">
      {gameplay.spots.safe_house} safe house{gameplay.spots.safe_house === 1 ? "" : "s"} found.
      {#if selected.includes("income")}Collect cash at houses you buy, and district earnings at home.{/if}
      {#if selected.includes("work") && work}
        {work.jobs.length ? `${work.jobs.length} paid jobs ready.` : work.prepared ? "No paid jobs could be placed. Try making them again in the Library." : "The build will look for a job board near the start."}
      {/if}
      {#if selected.includes("missions")}If you have not made a story, the build makes a medium one.{/if}
    </p>
    {#each gameplay.notes as note (note)}
      <p class="note">{note}</p>
    {/each}
  </fieldset>
  {#if selected.includes("missions")}
    <StoryPanel engine={build.engine} mapId={build.mapId} managed onChanged={refresh} />
  {/if}
  <fieldset class="build" disabled={busy}>
    <BuildPanel bind:this={panel} {...build} />
  </fieldset>
{:else if !error}
  <p>Checking gameplay options...</p>
{/if}

<style>
  fieldset { min-width: 0; margin: 0 0 1rem; border: 1px solid currentColor; border-radius: 6px; }
  .build { border: 0; margin: 0; padding: 0; }
  .options { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: .5rem; margin: .8rem 0; }
</style>
