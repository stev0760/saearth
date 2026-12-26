<script lang="ts">
  import type { EngineClient } from "./engine";
  import ErrorBox from "./ErrorBox.svelte";

  let { engine, mapId, changed }: {
    engine: EngineClient; mapId: string; changed: () => Promise<void>;
  } = $props();
  type List = { slots: string[]; ready: boolean; active: boolean };
  type Preview = {
    review: string;
    cash_only: boolean;
    seed: { cash: number; missions: string[]; houses: string[]; zones: Record<string, number[]>; respect: number };
    unmatched_missions: string[];
    unmatched_houses: string[];
    /** Territory boxes left behind that hold a gang or that play changed. */
    unmatched_zones: number;
    /** Territory boxes carried over that hold a gang or that play changed. */
    zones_carried: number;
    /** Why only cash can be carried over, in plain words. */
    reason?: string;
    /** Said when the source build did not record its starting territory. */
    zones_note?: string;
  };
  let list = $state<List | null>(null);
  let preview = $state<Preview | null>(null);
  let selected = $state("");
  let busy = $state(false);
  let error = $state<unknown>(null);
  let notice = $state("");

  async function run(action: "list" | "preview" | "apply" | "clear") {
    if (busy) return;
    busy = true;
    error = null;
    notice = "";
    try {
      if (action === "preview") {
        preview = await engine.call<Preview>("preview_progress", { map_id: mapId, slot: selected });
        return;
      }
      if (action !== "list") {
        if (action === "apply" && !preview) return;
        await engine.call("set_progress_transfer", {
          map_id: mapId, slot: action === "clear" ? "" : selected,
          review: action === "clear" ? "" : preview!.review,
        });
        notice = "Rebuild and install for this change to take effect.";
        await changed();
      }
      preview = null;
      selected = "";
      list = await engine.call<List>("preview_progress", { map_id: mapId });
    } catch (e) {
      error = e;
      preview = null;
    } finally {
      busy = false;
    }
  }
</script>

<details class="fold" ontoggle={(e) => { if (e.currentTarget.open) void run("list"); }}>
  <summary>Transfer progress from another build (experimental)</summary>
  <p class="sub">This sets the starting progress for every New Game on this map until cleared and rebuilt.
    It leaves the original saves untouched. Vehicles, weapons, clothing, other stats, pickups and side job records stay behind.</p>
  <p class="sub">A build with transferred progress keeps its saves in a folder of its own, so the
    game does not list the saves of this map's build without it. Clearing the starting progress
    and building again brings those saves back (if nothing else changed) and puts the saves made
    with the transfer aside; no save is deleted.</p>
  {#if error}<ErrorBox {error} onDismiss={() => (error = null)} />{/if}
  {#if notice}<p class="note">{notice}</p>{/if}
  {#if list?.active}
    <button disabled={busy} onclick={() => run("clear")}>Clear starting progress</button>
  {/if}
  {#if list && !list.ready}
    <p>Build the map with this version first so its missions and properties can be matched.</p>
  {:else if list?.slots.length}
    <label>Build and save slot
      <select disabled={busy} value={selected} onchange={(e) => { selected = e.currentTarget.value; preview = null; }}>
        <option value="">Select a save</option>
        {#each list.slots as slot}<option value={slot}>{slot}</option>{/each}
      </select>
    </label>
    <button disabled={busy || !selected} onclick={() => run("preview")}>Preview transfer</button>
  {:else if list}
    <p>No saves found for this map.</p>
  {/if}
  {#if preview}
    <p>${preview.seed.cash.toLocaleString("en-US")} cash, {preview.seed.missions.length} missions,
      {preview.seed.respect} mission respect, {preview.seed.houses.length} houses and
      gang territory in {preview.zones_carried} boxes.</p>
    {#if preview.cash_only}
      <p class="warn">{preview.reason ?? "The source build has no saved index. Only cash can be carried over."}</p>
    {:else}
      <p class="sub">The transfer excludes {preview.unmatched_missions.length} missions,
        {preview.unmatched_houses.length} houses and {preview.unmatched_zones} territory boxes.</p>
      {#if preview.zones_note}<p class="sub">{preview.zones_note}</p>{/if}
    {/if}
    <button disabled={busy} onclick={() => run("apply")}>Use this progress for New Game</button>
  {/if}
</details>
