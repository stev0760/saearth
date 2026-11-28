<script lang="ts">
  // Which gang holds which district of a map. Every change is an engine call
  // (set_zone_gang, clear_zone_gang): an entry in the map's override log, so it survives
  // a rebuild and shows in the game at the next build.
  import ErrorBox from "./ErrorBox.svelte";
  import type { EngineClient } from "./engine";

  interface Gang {
    id: number;
    key: string;
    name: string;
    colour: [number, number, number];
    wars: boolean;
    role?: string;
  }
  interface GangList {
    gangs: Gang[];
    player_gang: string;
  }
  interface District {
    district: string;
    name: string;
    boxes: number;
    gangs: Record<string, number>;
  }
  interface ZoneBox {
    zone: string;
    district: string;
    gang: string;
    strength: number;
    source: "rule" | "start" | "hand" | "district";
  }
  interface GangZones {
    map_id: string;
    source: "build" | "preview";
    zones: ZoneBox[];
    districts: District[];
    notes?: string[];
  }

  interface Props {
    engine: EngineClient;
    mapId: string;
  }
  let { engine, mapId }: Props = $props();

  let open = $state(false);
  let gangs = $state<GangList | null>(null);
  let zones = $state<GangZones | null>(null);
  let error = $state<unknown>(null);
  let busy = $state<string | null>(null);
  let onlyHeld = $state(false);

  async function load() {
    error = null;
    try {
      const [g, z] = await Promise.all([
        gangs ? Promise.resolve(gangs) : engine.call<GangList>("list_gangs"),
        engine.call<GangZones>("list_gang_zones", { map_id: mapId }),
      ]);
      gangs = g;
      zones = z;
    } catch (e) {
      error = e;
    }
  }

  $effect(() => {
    void mapId;
    zones = null;
    if (open) void load();
  });

  // A district's holder: the gang with the most of its boxes ("none" when none holds
  // a box), whether a hand edit is behind it, and its strength.
  function holder(d: District) {
    const mine = zones?.zones.filter((z) => z.district === d.district) ?? [];
    let best = "none";
    let count = 0;
    for (const [key, n] of Object.entries(d.gangs)) {
      if (key !== "none" && n > count) {
        best = key;
        count = n;
      }
    }
    const held = mine.filter((z) => z.gang === best);
    const strength = held.length ? Math.round(held.reduce((s, z) => s + z.strength, 0) / held.length) : 0;
    const edited = mine.some((z) => z.source === "hand" || z.source === "district");
    const start = mine.some((z) => z.source === "start");
    return { gang: best, boxes: count, of: mine.length || d.boxes, strength, edited, start };
  }

  const gangOf = (key: string) => gangs?.gangs.find((g) => g.key === key) ?? null;
  const css = (key: string) => {
    const g = gangOf(key);
    return g ? `rgb(${g.colour[0]}, ${g.colour[1]}, ${g.colour[2]})` : "transparent";
  };

  let rows = $derived(
    (zones?.districts ?? [])
      .map((d) => ({ d, h: holder(d) }))
      .filter((r) => !onlyHeld || r.h.gang !== "none")
      .sort((a, b) => a.d.name.localeCompare(b.d.name)),
  );
  let totals = $derived.by(() => {
    const out: Record<string, number> = {};
    for (const z of zones?.zones ?? []) out[z.gang] = (out[z.gang] ?? 0) + 1;
    return out;
  });

  async function setGang(district: string, gang: string) {
    busy = district;
    error = null;
    try {
      await engine.call("set_zone_gang", { map_id: mapId, zone: district, gang });
      await load();
    } catch (e) {
      error = e;
    } finally {
      busy = null;
    }
  }

  async function setStrength(district: string, gang: string, strength: number) {
    if (!Number.isFinite(strength)) return;
    busy = district;
    error = null;
    try {
      await engine.call("set_zone_gang", {
        map_id: mapId,
        zone: district,
        gang,
        strength: Math.max(0, Math.min(255, Math.round(strength))),
      });
      await load();
    } catch (e) {
      error = e;
    } finally {
      busy = null;
    }
  }

  async function reset(district: string) {
    busy = district;
    error = null;
    try {
      await engine.call("clear_zone_gang", { map_id: mapId, zone: district });
      await load();
    } catch (e) {
      error = e;
    } finally {
      busy = null;
    }
  }
</script>

<details
  class="fold gangs"
  bind:open
  ontoggle={() => {
    if (open && !zones) void load();
  }}
>
  <summary>Gangs and their districts</summary>
  {#if error}
    <ErrorBox {error} onDismiss={() => (error = null)} />
  {/if}
  {#if !zones || !gangs}
    {#if !error}<p class="sub">Reading the districts...</p>{/if}
  {:else}
    <p class="sub">
      Who holds each district when a new game starts. Three gangs can fight over districts
      in the game: the others only appear on the streets.
      {#if zones.source === "preview"}
        This is a preview from the map data; the districts can shift a little when the map
        is built.
      {/if}
      Changes show in the game at the next build.
    </p>
    <p class="totals">
      {#each gangs.gangs.filter((g) => totals[g.key]) as g (g.key)}
        <span class="chip"><span class="dot" style:background={css(g.key)}></span>{g.name}: {totals[g.key]}</span>
      {/each}
      <span class="chip">No gang: {totals["none"] ?? 0}</span>
    </p>
    <label class="only">
      <input type="checkbox" bind:checked={onlyHeld} /> Only districts a gang holds
    </label>
    <table>
      <thead>
        <tr><th>District</th><th>Gang</th><th title="How strongly it is held, 0 to 255">Hold</th><th></th></tr>
      </thead>
      <tbody>
        {#each rows as { d, h } (d.district)}
          <tr class:edited={h.edited}>
            <td>
              <span class="dot" style:background={css(h.gang)}></span>
              {d.name}
              {#if h.start}<span class="note">start</span>{/if}
            </td>
            <td>
              <select
                value={h.gang}
                disabled={busy !== null}
                aria-label="Gang for {d.name}"
                onchange={(e) => setGang(d.district, e.currentTarget.value)}
              >
                <option value="none">No gang</option>
                {#each gangs.gangs as g (g.key)}
                  <option value={g.key}>{g.name}{g.wars ? "" : " (no wars)"}</option>
                {/each}
              </select>
            </td>
            <td>
              {#if h.gang !== "none"}
                <input
                  type="number"
                  min="0"
                  max="255"
                  value={h.strength}
                  disabled={busy !== null}
                  aria-label="Hold on {d.name}"
                  onchange={(e) => setStrength(d.district, h.gang, e.currentTarget.valueAsNumber)}
                />
              {/if}
            </td>
            <td>
              {#if h.edited}
                <button
                  class="linkish"
                  disabled={busy !== null}
                  title="Back to what the rule gives this district"
                  onclick={() => reset(d.district)}>Reset</button
                >
              {/if}
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
    {#if rows.length === 0}
      <p class="sub">No district to show.</p>
    {/if}
  {/if}
</details>

<style>
  .gangs {
    font-size: 13px;
  }
  .gangs summary {
    cursor: pointer;
    font-weight: 600;
  }
  .sub {
    margin: 6px 0;
    color: var(--muted);
  }
  .totals {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin: 6px 0;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 0 7px;
    border: 1px solid var(--line);
    border-radius: 9px;
    font-size: 12px;
  }
  .dot {
    display: inline-block;
    flex: none;
    width: 9px;
    height: 9px;
    border: 1px solid var(--line);
    border-radius: 50%;
  }
  .only {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 4px 0 6px;
    color: var(--muted);
  }
  .only input {
    flex: none;
    width: auto;
    margin: 0;
  }
  table {
    width: 100%;
    table-layout: fixed;
    border-collapse: collapse;
  }
  th:nth-child(1) {
    width: 36%;
  }
  th:nth-child(3) {
    width: 58px;
  }
  th:nth-child(4) {
    width: 38px;
  }
  th {
    padding: 2px 4px;
    text-align: left;
    font-weight: 500;
    color: var(--muted);
    border-bottom: 1px solid var(--line);
  }
  td {
    padding: 3px 4px;
    border-bottom: 1px solid var(--line);
    vertical-align: middle;
    overflow-wrap: break-word;
  }
  tr.edited td:first-child {
    font-weight: 600;
  }
  .note {
    margin-left: 4px;
    font-size: 11px;
    color: var(--muted);
  }
  select,
  input[type="number"] {
    width: 100%;
    max-width: 100%;
    padding: 2px 4px;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: var(--bg);
    color: var(--text);
    font: inherit;
  }
  input[type="number"] {
    width: 50px;
  }
  .linkish {
    padding: 0 2px;
    border: 0;
    background: none;
    color: var(--ring);
    text-decoration: underline;
    font: inherit;
    cursor: pointer;
  }
</style>
