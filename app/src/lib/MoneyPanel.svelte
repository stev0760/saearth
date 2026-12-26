<script lang="ts">
  // A map's money without cheats (docs/spikes/72): what the story pays against the
  // house prices, what owned houses and held districts pay, the job board's paid work,
  // and the horse-race betting. Every action is an engine call (get_economy,
  // generate_work, set_build_switches). Where the betting shop stands is a service
  // spot like the others: move it or switch it on the world map.
  import ErrorBox from "./ErrorBox.svelte";
  import type { EngineClient } from "./engine";

  interface Economy {
    map_id: string;
    prices: number[];
    prices_from: string;
    story: {
      missions: number; pays: number; objective_pay: number; first_third_pays: number; cheapest_house: number;
      /** True when every mission document is counted (no up-to-date build says which it made). */
      estimate: boolean;
      /** Titles of missions the up-to-date last build left out (not counted). */
      left_out: string[];
      /** Where the count comes from, in plain words. */
      counted_from: string;
    };
    house_income: { price: number; per_day: number; limit: number }[];
    district_income: { per_day: number; limit: number };
    work: {
      board: { name: string; place: string } | null;
      jobs: { id: string; template: string; title: string; pay: number }[];
    };
    switched_on: { income: boolean; work: boolean; betting: boolean };
    game_day_minutes: number;
  }

  interface Props {
    engine: EngineClient;
    mapId: string;
    /** Changes when something the money depends on (the story) changed elsewhere. */
    stamp?: number;
    /** Called after a money part was switched or paid jobs were made. */
    onChanged?: () => void;
  }
  let { engine, mapId, stamp = 0, onChanged }: Props = $props();

  type Part = "income" | "work" | "betting";
  const PARTS: { key: Part; label: string; note: string }[] = [
    {
      key: "income",
      label: "Income from what you hold",
      note: "a cash pickup at each house you buy, and one at the starter house for the districts your gang holds",
    },
    {
      key: "work",
      label: "Paid work at the job board",
      note: "repeatable jobs, a different one each time you step into the board's marker",
    },
    {
      key: "betting",
      label: "Horse-race betting",
      note: "requires a betting shop with a usable entrance",
    },
  ];
  const KINDS: Record<string, string> = {
    delivery: "Timed delivery",
    heat: "Smash and grab",
    sabotage: "Sabotage",
    ambush: "Ambush",
    tour: "Cross-town shakedown",
    chase: "Chase",
    defend: "Defend",
    race: "Street race",
    dealing: "Dealing run",
  };

  let open = $state(false);
  let econ = $state<Economy | null>(null);
  let error = $state<unknown>(null);
  let busy = $state(false);
  let done = $state("");

  const dollars = (n: number) => `$${n.toLocaleString("en-US")}`;

  async function load() {
    error = null;
    try {
      econ = await engine.call<Economy>("get_economy", { map_id: mapId });
    } catch (e) {
      error = e;
    }
  }

  $effect(() => {
    void mapId;
    void stamp;
    econ = null;
    done = "";
    if (open) void load();
  });

  async function act(what: () => Promise<unknown>, said = "") {
    busy = true;
    error = null;
    done = "";
    try {
      await what();
      await load();
      done = said;
      onChanged?.();
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  /** Switch one money part on or off, keeping every other side job as it is. */
  const setPart = (part: Part, on: boolean) =>
    act(async () => {
      const now = await engine.call<{ side_jobs: string }>("set_build_switches", {
        map_id: mapId,
      });
      const keep = now.side_jobs.split(",").filter((v) => v && v !== part);
      if (on) keep.push(part);
      await engine.call("set_build_switches", { map_id: mapId, side_jobs: keep.join(",") });
    }, "Changed: it takes effect at the next build.");

  const makeWork = () =>
    act(() => engine.call("generate_work", { map_id: mapId }), "Paid jobs were made.");
</script>

<details
  class="fold money"
  bind:open
  ontoggle={() => {
    if (open && !econ) void load();
  }}
>
  <summary>Money: rewards, income and paid work</summary>
  {#if error}
    <ErrorBox {error} onDismiss={() => (error = null)} />
  {/if}
  {#if !econ}
    {#if !error}<p class="sub">Reading the map's money...</p>{/if}
  {:else}
    <p class="sub">
      Prices from {econ.prices_from}: {econ.prices.length
        ? `${dollars(Math.min(...econ.prices))} to ${dollars(Math.max(...econ.prices))}`
        : "none"}. A game day is {econ.game_day_minutes} minutes of play.
    </p>
    {#if econ.story.missions > 0}
      <p class="sub">
        Completing all {econ.story.missions} missions pays {dollars(econ.story.pays)} in final rewards,
        {dollars(econ.story.first_third_pays)} in the first third (the cheapest house is
        {dollars(econ.story.cheapest_house)}).
        Objectives add another {dollars(econ.story.objective_pay)}, paid with each mission's
        reward when it is passed, so a failed try pays nothing.
      </p>
      <p class="sub">
        {econ.story.counted_from}{#if econ.story.left_out.length}
          Left out of the build and not counted: {econ.story.left_out.join(", ")}.{/if}
      </p>
    {/if}
    {#each PARTS as p (p.key)}
      <label class="part">
        <input
          type="checkbox"
          checked={econ.switched_on[p.key]}
          disabled={busy}
          onchange={(e) => setPart(p.key, e.currentTarget.checked)}
        />
        <span><strong>{p.label}</strong>: {p.note}</span>
      </label>
    {/each}
    {#if econ.switched_on.income}
      <p class="sub">
        Each house pays about 4% of its price a game day once bought (for example
        {econ.house_income.length
          ? `${dollars(econ.house_income[0].per_day)} for the ${dollars(econ.house_income[0].price)} one`
          : "none here"}); the districts pay up to {dollars(econ.district_income.per_day)} a
        game day when your gang holds all of them.
      </p>
    {/if}
    {#if econ.switched_on.work}
      {#if econ.work.board}
        <p class="sub">
          Job board at {econ.work.board.name || "a place near the start"}, {econ.work.jobs.length}
          jobs:
        </p>
        <ul class="jobs">
          {#each econ.work.jobs as j (j.id)}
            <li>{KINDS[j.template] ?? j.template}: {j.title}, {dollars(j.pay)}</li>
          {/each}
        </ul>
      {:else}
        <p class="warn">No paid jobs yet: the next build makes them, or make them now.</p>
      {/if}
      <div class="row">
        <button disabled={busy} onclick={makeWork}>
          {econ.work.board ? "Make the paid jobs again" : "Make paid jobs"}
        </button>
      </div>
    {/if}
    {#if econ.switched_on.betting}
      <p class="sub">
        The betting shop is a service spot like the shops: see it, move it or add one on
        the world map. A map whose services were scanned before needs them scanned again.
      </p>
    {/if}
    {#if done}<p class="ok">{done}</p>{/if}
  {/if}
</details>

<style>
  .money {
    font-size: 13px;
  }
  .money > summary {
    cursor: pointer;
    font-weight: 600;
  }
  .sub {
    margin: 6px 0;
    color: var(--muted);
  }
  .ok {
    margin: 6px 0;
    color: var(--accent);
  }
  .warn {
    margin: 6px 0;
    color: var(--bad);
  }
  .row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin: 6px 0;
  }
  .part {
    display: flex;
    align-items: flex-start;
    gap: 6px;
    margin: 4px 0;
    color: var(--text);
  }
  .part input {
    flex: none;
    width: auto;
    margin: 3px 0 0;
  }
  .jobs {
    margin: 0 0 6px;
    padding-left: 18px;
    color: var(--muted);
  }
</style>
