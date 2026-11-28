<script lang="ts">
  // The weather of a map: named profiles (the one the climate rule picks for the place
  // is preselected and marked), sliders for the shares underneath, and one plain line
  // of what the player will see. The profiles, the suggestion and the description all
  // come from the engine (list_weather_profiles, suggest_weather,
  // describe_weather_mix); this only shows them and hands the choice back.
  import { onMount } from "svelte";
  import type { EngineClient } from "./engine";
  import ErrorBox from "./ErrorBox.svelte";
  import type {
    WeatherChoice,
    WeatherKind,
    WeatherMix,
    WeatherProfiles,
    WeatherSuggestion,
  } from "./types";

  interface Props {
    engine: EngineClient;
    lat: number;
    lon: number;
    /** The current choice; null: the suggested profile (nothing set yet). */
    value: WeatherChoice | null;
    /** A choice was made (null: back to the suggested profile). */
    onChange: (choice: WeatherChoice | null) => void;
    disabled?: boolean;
    /** Shown under the description, for example that builds do not use it yet. */
    note?: string;
    /** Told the suggested profile's id once it is known. */
    onSuggest?: ((profileId: string) => void) | null;
  }

  let {
    engine,
    lat,
    lon,
    value,
    onChange,
    disabled = false,
    note = "",
    onSuggest = null,
  }: Props = $props();

  let table = $state<WeatherProfiles | null>(null);
  let suggestion = $state<WeatherSuggestion | null>(null);
  let loadError = $state<unknown>(null);
  // The shares on the sliders while one is dragged (percent, not yet handed back).
  let draft = $state<WeatherMix | null>(null);
  let description = $state("");

  async function load() {
    loadError = null;
    try {
      [table, suggestion] = await Promise.all([
        engine.call<WeatherProfiles>("list_weather_profiles"),
        engine.call<WeatherSuggestion>("suggest_weather", { lat, lon }),
      ]);
      onSuggest?.(suggestion.suggested.profile);
    } catch (e) {
      loadError = e;
    }
  }
  onMount(load);

  let suggestedId = $derived(suggestion?.suggested.profile ?? null);
  let selectedId = $derived(value?.profile ?? suggestedId);
  const percent = (mix: WeatherMix): WeatherMix => {
    const out = { ...mix };
    const total = Object.values(mix).reduce((a, b) => a + b, 0) || 1;
    for (const k of Object.keys(out) as WeatherKind[]) out[k] = Math.round((mix[k] / total) * 1000) / 10;
    return out;
  };
  let shown = $derived.by<WeatherMix | null>(() => {
    if (draft) return draft;
    if (value) return value.mix;
    const p = table?.profiles.find((x) => x.id === suggestedId);
    return p ? percent(p.mix) : null;
  });
  let total = $derived(shown ? Object.values(shown).reduce((a, b) => a + b, 0) : 0);

  // The description of what is on the sliders; a stale answer is dropped.
  let describeRequest = 0;
  $effect(() => {
    const mix = shown;
    const request = ++describeRequest;
    if (!mix || total <= 0) {
      description = total <= 0 && mix ? "Give at least one kind of weather a share." : "";
      return;
    }
    engine
      .call<{ description: string }>("describe_weather_mix", { mix: { ...mix } })
      .then((r) => {
        if (request === describeRequest) description = r.description;
      })
      .catch(() => {
        if (request === describeRequest) description = "";
      });
  });

  function pick(id: string) {
    draft = null;
    if (id === suggestedId && (value === null || value.profile === id)) {
      onChange(value === null ? null : { profile: id, mix: value.mix });
      return;
    }
    const p = table?.profiles.find((x) => x.id === id);
    if (p) onChange({ profile: id, mix: percent(p.mix) });
  }

  function slide(kind: WeatherKind, raw: string, done: boolean) {
    if (!shown) return;
    const next = { ...shown, [kind]: Number(raw) };
    if (!done) {
      draft = next;
      return;
    }
    draft = null;
    if (Object.values(next).reduce((a, b) => a + b, 0) <= 0) return;
    onChange({ profile: "custom", mix: next });
  }

  let selectedLabel = $derived(
    selectedId === "custom"
      ? "Custom"
      : (table?.profiles.find((p) => p.id === selectedId)?.label ?? ""),
  );
</script>

<div class="weather">
  {#if loadError}
    <ErrorBox error={loadError} onRetry={load} />
  {:else if !table || !suggestion}
    <p class="note">Looking up the climate of the place...</p>
  {:else}
    <div class="profiles" role="radiogroup" aria-label="Weather profile">
      {#each table.profiles as p (p.id)}
        <button
          type="button"
          role="radio"
          aria-checked={p.id === selectedId}
          class="profile"
          class:selected={p.id === selectedId}
          disabled={disabled}
          title={p.note}
          onclick={() => pick(p.id)}
        >
          <span>{p.label}</span>
          {#if p.id === suggestedId}<span class="badge">suggested</span>{/if}
        </button>
      {/each}
      {#if selectedId === "custom"}
        <span class="profile selected custom" role="radio" aria-checked="true">Custom</span>
      {/if}
    </div>
    <p class="why">
      Suggested for this place: {table.profiles.find((p) => p.id === suggestedId)?.label}
      ({suggestion.suggested.reason}).
    </p>

    {#if shown}
      <div class="sliders">
        {#each table.kinds as kind (kind)}
          {@const share = total > 0 ? Math.round((shown[kind] / total) * 100) : 0}
          <label class="slider">
            <span class="kind">{table.kind_labels[kind]}</span>
            <input
              type="range"
              min="0"
              max="100"
              step="1"
              value={shown[kind]}
              {disabled}
              aria-label="{table.kind_labels[kind]} share"
              oninput={(e) => slide(kind, (e.currentTarget as HTMLInputElement).value, false)}
              onchange={(e) => slide(kind, (e.currentTarget as HTMLInputElement).value, true)}
            />
            <span class="pct">{share}%</span>
          </label>
        {/each}
      </div>
    {/if}
    <p class="describe" aria-live="polite">
      <strong>{selectedLabel}:</strong>
      {description}
    </p>
    {#if table.build_note}<p class="note warn">{table.build_note}</p>{/if}
    {#if note}<p class="note warn">{note}</p>{/if}
    <p class="credit">{table.credit}</p>
  {/if}
</div>

<style>
  .weather {
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-width: 0;
  }
  .profiles {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .profile {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border-radius: 14px;
    font-size: 13px;
  }
  .profile.selected {
    border-color: var(--accent);
    box-shadow: inset 0 0 0 1px var(--accent);
    color: var(--text);
  }
  .profile.custom {
    border: 1px solid var(--accent);
  }
  .badge {
    padding: 0 6px;
    border-radius: 8px;
    background: var(--ring);
    color: #1b1f24;
    font-size: 11px;
    font-weight: 600;
  }
  .why,
  .note,
  .credit {
    margin: 0;
    font-size: 12px;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  .warn {
    color: var(--accent);
  }
  .credit {
    font-size: 11px;
  }
  .sliders {
    display: grid;
    gap: 4px;
  }
  .slider {
    display: grid;
    grid-template-columns: 7.5em minmax(0, 1fr) 3em;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    color: var(--text);
  }
  .slider input {
    width: 100%;
    padding: 0;
  }
  .pct {
    text-align: right;
    font-variant-numeric: tabular-nums;
    color: var(--muted);
  }
  .describe {
    margin: 0;
    font-size: 13px;
  }
</style>
