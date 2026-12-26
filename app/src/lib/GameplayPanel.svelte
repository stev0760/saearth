<script lang="ts">
  import { onMount, type ComponentProps } from "svelte";
  import BuildPanel from "./BuildPanel.svelte";
  import StoryPanel from "./StoryPanel.svelte";
  import ErrorBox from "./ErrorBox.svelte";

  let { fresh, onReady, ...build }: ComponentProps<typeof BuildPanel> & {
    fresh: boolean;
    onReady: () => void;
  } = $props();

  type Summary = {
    side_jobs: string[];
    spots: { safe_house: number; betting_shop: number };
    presets: { story: string[]; roam: string[] };
    work: { jobs: unknown[]; prepared: boolean };
  };
  const labels: Record<string, string> = {
    missions: "Story missions", gangs: "Gang territory",
    firefighter: "Firefighter", paramedic: "Paramedic", taxi: "Taxi", vigilante: "Vigilante",
    work: "Repeatable paid jobs", income: "House and territory income", betting: "Horse-race betting",
  };
  let panel: BuildPanel | undefined = $state();
  let summary = $state<Summary | null>(null);
  let selected = $state<string[]>([]);
  let mode = $state("Custom");
  let busy = $state(false);
  let error = $state<unknown>(null);

  async function apply(next: string, jobs: string[]) {
    busy = true;
    error = null;
    try {
      const saved = await build.engine.call<{ side_jobs: string }>("set_build_switches", {
        map_id: build.mapId, side_jobs: jobs.join(","),
      });
      selected = saved.side_jobs.split(",").filter(Boolean);
      mode = next;
      onReady();
      await panel?.refreshGameplay();
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  function preset(name: string) {
    if (!summary) return;
    const { story, roam } = summary.presets;
    return apply(name, name === "Story" ? story : name === "Free Roam" ? roam : selected);
  }

  async function load() {
    error = null;
    try {
      summary = await build.engine.call<Summary>("get_economy", { map_id: build.mapId });
      selected = summary.side_jobs;
      if (fresh && !selected.length) await preset("Story");
      else {
        const same = (jobs: string[]) => selected.length === jobs.length && jobs.every(k => selected.includes(k));
        mode = same(summary.presets.story) ? "Story" : same(summary.presets.roam) ? "Free Roam" : "Custom";
        onReady();
      }
    } catch (e) {
      error = e;
    }
  }
  onMount(() => { void load(); });
</script>

{#if error}
  <ErrorBox {error} onRetry={load} />
{/if}
{#if summary}
  <fieldset disabled={busy}>
    <legend>Gameplay</legend>
    <div class="actions">
      {#each ["Story", "Free Roam", "Custom"] as name}
        <button class:primary={mode === name} aria-pressed={mode === name}
          onclick={() => preset(name)}>{name}{name === "Story" ? " (recommended)" : ""}</button>
      {/each}
    </div>
    {#if mode === "Custom"}
      <div class="options">
        {#each Object.entries(labels) as [key, label]}
          <label><input type="checkbox" checked={selected.includes(key) || (key === "gangs" && selected.includes("missions"))}
            disabled={key === "gangs" && selected.includes("missions")}
            onchange={(e) => apply("Custom", e.currentTarget.checked ? [...selected, key] : selected.filter(k => k !== key))} />
            {label}</label>
        {/each}
      </div>
    {:else if mode === "Story"}
      <p>Take your town back from the Ballas. Earn money from jobs, houses and territory.
        Includes all four vehicle jobs and betting where a shop is available.</p>
    {:else}
      <p>Explore with the four vehicle jobs. No campaign or gang districts.</p>
    {/if}
    <p class="sub">{summary.spots.safe_house} potential safe houses.
      {#if !summary.spots.safe_house}Saving at home requires a usable house.{/if}
      {#if !summary.spots.betting_shop}No betting shop found. Rescan or add one on the map.{/if}
      {#if selected.includes("income")}Collect cash at purchased houses and district earnings at home.{/if}
      {#if selected.includes("work")}
        {summary.work.jobs.length ? summary.work.jobs.length + " paid jobs prepared." : summary.work.prepared ? "No jobs could be placed. Try making paid jobs again in the Library." : "The build will look for a job board near the start."}
      {/if}
      {#if selected.includes("missions")}A medium story is generated at build time if you haven't made one.{/if}
    </p>
  </fieldset>
  {#if selected.includes("missions")}
    <StoryPanel engine={build.engine} mapId={build.mapId} managed />
  {/if}
  <fieldset class="build" disabled={busy}>
    <BuildPanel bind:this={panel} {...build} />
  </fieldset>
{:else if error}
  <button onclick={load}>Retry gameplay settings</button>
{:else}
  <p>Checking gameplay options...</p>
{/if}

<style>
  fieldset { min-width: 0; margin: 0 0 1rem; border: 1px solid currentColor; border-radius: 6px; }
  .build { border: 0; margin: 0; padding: 0; }
  .options { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: .5rem; margin: .8rem 0; }
</style>
