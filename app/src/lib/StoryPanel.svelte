<script lang="ts">
  // The generated story of a map: make it, read it, change it. Every action is an engine
  // call (generate_story, make_different_story, list_story, clear_story, edit_mission,
  // remove_mission, remake_mission, move_mission). Generated missions are ordinary
  // mission documents, so changes to them are kept when the story is made again.
  import ErrorBox from "./ErrorBox.svelte";
  import type { EngineClient } from "./engine";

  interface Mission {
    id: string;
    number: number;
    title: string;
    template: string;
    origin: string;
    contact: string | null;
    contact_name: string | null;
    place_name: string | null;
    unlocks_after: string[] | string | null;
    reward: number | { money?: number; respect?: number } | null;
    time_limit_s: number | null;
    fail: string[];
    compiles: boolean;
    problems: string[];
    shop: string | null;
  }
  interface Story {
    map_id: string;
    generated: boolean;
    size: string | null;
    generator: number | null;
    generator_now: number;
    number: number;
    generated_number: number | null;
    missions: Mission[];
    skipped: { template: string; contact: string | null; reason: string }[];
  }

  interface Props {
    engine: EngineClient;
    mapId: string;
    managed?: boolean;
    /** Called after the story or its switch changed, for panels that show what depends on it. */
    onChanged?: () => void | Promise<void>;
  }
  let { engine, mapId, managed = false, onChanged }: Props = $props();

  let open = $state(false);
  let story = $state<Story | null>(null);
  let error = $state<unknown>(null);
  let busy = $state(false);
  let size = $state<"short" | "medium" | "long">("medium");
  let confirmClear = $state(false);
  let confirmDifferent = $state(false);
  // The mission whose changes are open, and what is typed there.
  let editing = $state<string | null>(null);
  let draftTitle = $state("");
  let draftMoney = $state(0);
  let draftMinutes = $state(0);
  let draftSeconds = $state(0);
  let confirmRemove = $state<string | null>(null);
  let done = $state("");
  // Whether the next build carries the map's missions (the build setting side_jobs).
  // Switching them on brings gang territory; the other side jobs stay as they are.
  let inBuild = $state<boolean | null>(null);

  const KINDS: Record<string, string> = {
    delivery: "Timed delivery",
    heat: "Smash and grab",
    sabotage: "Sabotage",
    ambush: "Ambush",
    tour: "Cross-town shakedown",
    chase: "Chase",
    defend: "Defend",
    takeover: "Take over a district",
    race: "Street race",
    dealing: "Dealing run",
    finale: "Finale",
    errand: "Errand",
  };
  const SHOPS: Record<string, string> = {
    burger_shot: "eat at Burger Shot",
    cluckin_bell: "eat at Cluckin' Bell",
    well_stacked_pizza: "eat at the pizza place",
    barber: "haircut",
    clothes_shop: "buy clothes",
    tattoo: "tattoo",
    ammu_nation: "buy a gun",
  };
  const kind = (m: Mission) =>
    m.template === "errand" && m.shop
      ? `Errand: ${SHOPS[m.shop] ?? m.shop}`
      : (KINDS[m.template] ?? "Hand-written");
  const money = (r: Mission["reward"]) => (typeof r === "number" ? r : (r?.money ?? 0));
  const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;

  async function load() {
    error = null;
    try {
      story = await engine.call<Story>("list_story", { map_id: mapId });
      if (story.size === "short" || story.size === "medium" || story.size === "long") {
        size = story.size;
      }
      // Managed by the gameplay setup, the panel is shown only while missions are on.
      // Not asked then: reading the switches saves the recipe again, which could cross
      // a setup change made at the same time.
      if (managed) inBuild = true;
      else {
        const now = await engine.call<{ side_jobs: string }>("set_build_switches", {
          map_id: mapId,
        });
        inBuild = now.side_jobs.split(",").includes("missions");
      }
    } catch (e) {
      error = e;
    }
  }

  $effect(() => {
    void mapId;
    story = null;
    confirmClear = false;
    confirmDifferent = false;
    editing = null;
    confirmRemove = null;
    done = "";
    void load();
  });

  /** Run one engine call, then read the story again. */
  async function act(what: () => Promise<unknown>, said = "") {
    busy = true;
    error = null;
    done = "";
    try {
      await what();
      await load();
      done = said;
      await onChanged?.();
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  /** The side jobs with the missions (and gang territory) switched on or off; off
   * takes out only the missions, so gang territory and the other jobs stay. */
  async function withMissions(on: boolean): Promise<string> {
    const now = await engine.call<{ side_jobs: string }>("set_build_switches", { map_id: mapId });
    const kept = now.side_jobs.split(",").filter((v) => v && v !== "missions");
    if (on) kept.push("missions", ...(kept.includes("gangs") ? [] : ["gangs"]));
    return kept.join(",");
  }

  async function putInBuild() {
    // A story that was just made is meant to be played: put it in the next build.
    if (!managed && !inBuild) {
      await engine.call("set_build_switches", { map_id: mapId, side_jobs: await withMissions(true) });
    }
  }

  const generate = () =>
    act(async () => {
      await engine.call("generate_story", { map_id: mapId, size });
      await putInBuild();
    });

  const different = () => {
    confirmDifferent = false;
    return act(async () => {
      await engine.call("make_different_story", { map_id: mapId, size });
      await putInBuild();
    }, "A different story was made.");
  };

  const clear = () => {
    confirmClear = false;
    return act(() => engine.call("clear_story", { map_id: mapId }));
  };

  async function setInBuild(on: boolean) {
    busy = true;
    error = null;
    try {
      const out = await engine.call<{ side_jobs: string }>("set_build_switches", {
        map_id: mapId,
        side_jobs: await withMissions(on),
      });
      inBuild = out.side_jobs.split(",").includes("missions");
      await onChanged?.();
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  function startEdit(m: Mission) {
    editing = m.id;
    confirmRemove = null;
    draftTitle = m.title ?? "";
    draftMoney = money(m.reward);
    const t = m.time_limit_s ?? 0;
    draftMinutes = Math.floor(t / 60);
    draftSeconds = t % 60;
  }

  function saveEdit(m: Mission) {
    const seconds = Math.max(0, Math.round(draftMinutes) * 60 + Math.round(draftSeconds));
    // A time limit fails the mission when it runs out; no time limit, no such failure.
    const fail = (m.fail ?? []).filter((f) => f !== "time_out");
    if (seconds > 0) fail.push("time_out");
    // Keep the reward's other parts (its respect opens recruiting); only the money changes.
    const kept = typeof m.reward === "object" && m.reward !== null ? m.reward : {};
    const changes = {
      title: draftTitle.trim(),
      reward: { ...kept, money: Math.max(0, Math.round(draftMoney)) },
      time_limit_s: seconds,
      fail,
    };
    return act(async () => {
      await engine.call("edit_mission", { map_id: mapId, mission_id: m.id, changes });
      editing = null;
    }, `"${changes.title}" changed.`);
  }

  const remake = (m: Mission, what: "place" | "kind" | "contact") =>
    act(
      () => engine.call("remake_mission", { map_id: mapId, mission_id: m.id, what }),
      what === "place"
        ? "Made again with other places."
        : what === "kind"
          ? "Made again as another kind of mission."
          : "Made again for another contact.",
    );

  const move = (m: Mission, direction: "earlier" | "later") =>
    act(() => engine.call("move_mission", { map_id: mapId, mission_id: m.id, direction }));

  const remove = (m: Mission) => {
    confirmRemove = null;
    return act(
      () => engine.call("remove_mission", { map_id: mapId, mission_id: m.id }),
      `"${m.title}" removed. Missions that waited for it now wait for what it waited for.`,
    );
  };

  let broken = $derived(story?.missions.filter((m) => !m.compiles).length ?? 0);
  let contacts = $derived(
    new Set(story?.missions.map((m) => m.contact).filter((c) => c) ?? []).size,
  );
  // The first mission of each contact starts a new group in the list.
  function newContact(i: number): boolean {
    if (!story) return false;
    const c = story.missions[i].contact;
    return !!c && story.missions.slice(0, i).every((m) => m.contact !== c);
  }
  const waits = (m: Mission) =>
    Array.isArray(m.unlocks_after) ? m.unlocks_after.length > 0 : !!m.unlocks_after;
  const waitsFor = (m: Mission) => (Array.isArray(m.unlocks_after) ? m.unlocks_after : []);
  const isLast = (m: Mission) =>
    !story?.missions.some((o) => waitsFor(o).includes(m.id));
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
      A few contacts, each with a chain of missions made from this map's own places and
      districts. Return to a contact for their next mission. Another contact can open up
      while earlier missions are still available. You can change, make again, move or remove any
      mission below; making the story again keeps those changes. Missions reach the game when
      they are switched on for the next build.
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
      {#if story.generated}
        <button disabled={busy} onclick={() => (confirmDifferent = true)}>
          Make a different story
        </button>
      {/if}
      {#if story.missions.length > 0}
        <button disabled={busy} onclick={() => (confirmClear = true)}>Clear</button>
      {/if}
    </div>
    {#if story.generated && (story.generator ?? 0) < story.generator_now}
      <p class="warn">
        This story was made by an older version of the tool. Press "Make the story again"
        to update the Ballas finale and put recruiting on the required path.
        Changes you made to its missions are kept.
      </p>
    {/if}
    {#if story.generated}
      <p class="sub">
        Story number {story.number}. The same number always gives the same story;
        "Make a different story" moves to the next number.
      </p>
    {/if}
    {#if inBuild !== null && !managed}
      <label class="inbuild">
        <input
          type="checkbox"
          checked={inBuild}
          disabled={busy}
          onchange={(e) => setInBuild(e.currentTarget.checked)}
        />
        Put the story missions, with gang territory, in the next build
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
    {#if confirmDifferent}
      <div class="confirm" role="alertdialog" aria-label="Make a different story">
        <p>
          <strong>Make a different story?</strong> The missions below are replaced by new ones.
          Changes you made to these missions do not carry over; missions you wrote yourself
          are kept.
        </p>
        <div class="row">
          <button class="danger" onclick={different}>Make a different story</button>
          <button onclick={() => (confirmDifferent = false)}>Keep this one</button>
        </div>
      </div>
    {/if}
    {#if done}<p class="ok">{done}</p>{/if}

    {#if story.missions.length === 0}
      <p class="sub">This map has no missions yet.</p>
    {:else}
      <p class="count">
        {story.missions.length} mission{story.missions.length === 1 ? "" : "s"} from {contacts}
        contact{contacts === 1 ? "" : "s"}, in the order they can be played{#if broken > 0}, {broken}
          with a problem{/if}.
      </p>
      <ol class="missions">
        {#each story.missions as m, i (m.id)}
          {#if newContact(i)}
            <li class="contact">
              {m.contact_name ?? "A contact"}{m.place_name ? ` at ${m.place_name}` : ""}
            </li>
          {/if}
          <li class="mission" class:bad={!m.compiles}>
            <div class="head">
              <strong>{m.title || kind(m)}</strong>
              <span class="kind">{kind(m)}</span>
            </div>
            <div class="meta">
              {[
                money(m.reward) ? "$" + money(m.reward).toLocaleString("en-US") : "no reward",
                m.time_limit_s ? "time limit " + mmss(m.time_limit_s) : "",
              ]
                .filter(Boolean)
                .join(" · ")}
              {#if m.origin !== "generated"}
                · <span class="edited">{m.origin === "hand" ? "written by hand" : "changed"}</span>
              {/if}
            </div>
            {#if !m.compiles}
              <ul class="problems">
                {#each m.problems as p, j (j)}<li>{p}</li>{/each}
              </ul>
            {/if}
            {#if editing === m.id}
              <div class="edit">
                <label>
                  Title
                  <input type="text" maxlength="100" bind:value={draftTitle} disabled={busy} />
                </label>
                <label>
                  Reward $
                  <input type="number" min="0" step="50" bind:value={draftMoney} disabled={busy} />
                </label>
                <label>
                  Time limit
                  <input type="number" min="0" max="60" bind:value={draftMinutes} disabled={busy} />
                  min
                  <input type="number" min="0" max="59" bind:value={draftSeconds} disabled={busy} />
                  s
                </label>
                <p class="sub">A time limit of 0:00 means none.</p>
                <div class="row">
                  <button
                    class="primary"
                    disabled={busy || !draftTitle.trim()}
                    onclick={() => saveEdit(m)}>Save</button
                  >
                  <button disabled={busy} onclick={() => (editing = null)}>Cancel</button>
                </div>
              </div>
            {:else if confirmRemove === m.id}
              <div class="confirm" role="alertdialog" aria-label="Remove this mission">
                <p><strong>Remove "{m.title}"?</strong> The chain carries on without it.</p>
                <div class="row">
                  <button class="danger" disabled={busy} onclick={() => remove(m)}>Remove it</button>
                  <button onclick={() => (confirmRemove = null)}>Keep it</button>
                </div>
              </div>
            {:else}
              <div class="tools">
                <button class="small" disabled={busy} onclick={() => startEdit(m)}>Change</button>
                {#if m.origin !== "hand"}
                  <span class="again">
                    Make again:
                    <button class="small" disabled={busy} onclick={() => remake(m, "place")}
                      >other place</button
                    >
                    <button class="small" disabled={busy} onclick={() => remake(m, "kind")}
                      >other kind</button
                    >
                    <button class="small" disabled={busy} onclick={() => remake(m, "contact")}
                      >other contact</button
                    >
                  </span>
                {/if}
                <button
                  class="small"
                  disabled={busy || !waits(m)}
                  title="Swap places with the mission before it"
                  onclick={() => move(m, "earlier")}>Earlier</button
                >
                <button
                  class="small"
                  disabled={busy || isLast(m)}
                  title="Swap places with the mission after it"
                  onclick={() => move(m, "later")}>Later</button
                >
                <button class="small" disabled={busy} onclick={() => (confirmRemove = m.id)}
                  >Remove</button
                >
              </div>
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
            <li><strong>{KINDS[s.template] ?? s.template}</strong>: {s.reason}</li>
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
  .ok {
    margin: 6px 0;
    color: var(--accent);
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
  select,
  .edit input {
    padding: 2px 4px;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: var(--bg);
    color: var(--text);
    font: inherit;
  }
  .edit {
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin-top: 6px;
  }
  .edit input[type="text"] {
    flex: 1;
    min-width: 0;
  }
  .edit input[type="number"] {
    width: 70px;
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
    margin-top: 6px;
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
    padding: 0;
    list-style: none;
  }
  .missions > li.contact {
    margin-top: 6px;
    font-weight: 600;
  }
  .missions > li.mission {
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
  .tools {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px;
    margin-top: 4px;
  }
  .again {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px;
    font-size: 12px;
    color: var(--muted);
  }
  button.small {
    padding: 1px 6px;
    font-size: 12px;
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
