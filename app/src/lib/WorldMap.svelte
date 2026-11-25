<script lang="ts">
  // World map: the map picture drawn by the engine (get_world_map) with the marker
  // layers (list_map_markers) on top. Pan with a drag, zoom with the wheel. Service
  // spots can be chosen, rejected, reset and dragged to a new place; every change is an
  // engine call that lands in the map's override log. The UI writes no files.
  import { onMount } from "svelte";
  import type { EngineClient } from "$lib/engine";
  import type { MapMarker, MapMarkers, MarkerLayer, WorldMapPicture } from "$lib/types";

  interface Props {
    engine: EngineClient;
    mapId: string;
    mapName: string;
    onBack: () => void;
  }

  let { engine, mapId, mapName, onBack }: Props = $props();

  const PICTURE_SIZE = 2048;
  const LIST_LIMIT = 300;
  const DRAG_THRESHOLD_PX = 4;

  let picture = $state<WorldMapPicture | null>(null);
  let pictureUrl = $state<string | null>(null);
  let layers = $state<MarkerLayer[]>([]);
  let visible = $state<Record<string, boolean>>({});
  let selectedId = $state<string | null>(null);
  let filter = $state("");
  let loading = $state("Drawing the map...");
  let error = $state("");
  let busy = $state(false);

  // View: screen = translate + picture pixel * scale.
  let viewport = $state<HTMLDivElement | null>(null);
  let width = $state(0);
  let height = $state(0);
  let scale = $state(1);
  let tx = $state(0);
  let ty = $state(0);

  // A marker being dragged: its id and where it is now, in map metres.
  let dragging = $state<{ id: string; x: number; y: number } | null>(null);

  let allMarkers = $derived(layers.flatMap((layer) => layer.markers));
  let selected = $derived(allMarkers.find((m) => m.id === selectedId) ?? null);
  let shown = $derived(
    layers.filter((layer) => visible[layer.id]).flatMap((layer) => layer.markers),
  );
  let listed = $derived.by(() => {
    const needle = filter.trim().toLowerCase();
    if (!needle) return shown;
    return shown.filter(
      (m) => m.label.toLowerCase().includes(needle) || m.kind.toLowerCase().includes(needle),
    );
  });

  onMount(() => {
    load();
    return () => {
      if (pictureUrl) URL.revokeObjectURL(pictureUrl);
    };
  });

  async function load() {
    error = "";
    try {
      const pic = await engine.call<WorldMapPicture>(
        "get_world_map",
        { map_id: mapId, size: PICTURE_SIZE, include_data: true },
        (_fraction, message) => (loading = `Drawing the map: ${message}`),
      );
      const bytes = Uint8Array.from(atob(pic.data_base64 ?? ""), (c) => c.charCodeAt(0));
      pictureUrl = URL.createObjectURL(new Blob([bytes], { type: pic.format }));
      picture = { ...pic, data_base64: undefined };
      await refreshMarkers();
      fit();
      loading = "";
    } catch (e) {
      loading = "";
      error = e instanceof Error ? e.message : String(e);
    }
  }

  async function refreshMarkers() {
    const result = await engine.call<MapMarkers>("list_map_markers", { map_id: mapId });
    for (const layer of result.layers) {
      if (!(layer.id in visible)) visible[layer.id] = layer.available && layer.default_visible;
    }
    layers = result.layers;
  }

  function fit() {
    if (!picture || !width || !height) return;
    scale = Math.min(width, height) / picture.size;
    tx = (width - picture.size * scale) / 2;
    ty = (height - picture.size * scale) / 2;
  }

  // Map metres <-> screen pixels in the viewport.
  function toScreen(x: number, y: number): [number, number] {
    if (!picture) return [0, 0];
    const { west, north, metres_per_px } = picture.extent;
    return [tx + ((x - west) / metres_per_px) * scale, ty + ((north - y) / metres_per_px) * scale];
  }

  function toWorld(sx: number, sy: number): [number, number] {
    if (!picture) return [0, 0];
    const { west, east, south, north, metres_per_px } = picture.extent;
    const x = west + ((sx - tx) / scale) * metres_per_px;
    const y = north - ((sy - ty) / scale) * metres_per_px;
    return [Math.min(Math.max(x, west), east), Math.min(Math.max(y, south), north)];
  }

  function onWheel(event: WheelEvent) {
    event.preventDefault();
    if (!viewport || !picture) return;
    const rect = viewport.getBoundingClientRect();
    const cx = event.clientX - rect.left;
    const cy = event.clientY - rect.top;
    const minScale = (Math.min(width, height) / picture.size) * 0.5;
    const next = Math.min(Math.max(scale * Math.exp(-event.deltaY * 0.0015), minScale), 8);
    tx = cx - ((cx - tx) * next) / scale;
    ty = cy - ((cy - ty) * next) / scale;
    scale = next;
  }

  function zoomBy(factor: number) {
    const cx = width / 2;
    const cy = height / 2;
    const next = Math.min(Math.max(scale * factor, 0.05), 8);
    tx = cx - ((cx - tx) * next) / scale;
    ty = cy - ((cy - ty) * next) / scale;
    scale = next;
  }

  // Pan: a drag on the picture. A click without movement clears the selection.
  let pan: { x: number; y: number; tx: number; ty: number; moved: boolean } | null = null;

  function onPanStart(event: PointerEvent) {
    if (event.button !== 0) return;
    pan = { x: event.clientX, y: event.clientY, tx, ty, moved: false };
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
  }

  function onPanMove(event: PointerEvent) {
    if (!pan) return;
    const dx = event.clientX - pan.x;
    const dy = event.clientY - pan.y;
    if (Math.abs(dx) + Math.abs(dy) > DRAG_THRESHOLD_PX) pan.moved = true;
    tx = pan.tx + dx;
    ty = pan.ty + dy;
  }

  function onPanEnd() {
    if (pan && !pan.moved) selectedId = null;
    pan = null;
  }

  // Markers: a click selects; a drag of a movable marker moves it.
  let press: { id: string; x: number; y: number; moved: boolean } | null = null;

  function onMarkerDown(event: PointerEvent, marker: MapMarker) {
    if (event.button !== 0) return;
    event.stopPropagation();
    press = { id: marker.id, x: event.clientX, y: event.clientY, moved: false };
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
  }

  function onMarkerMove(event: PointerEvent, marker: MapMarker) {
    if (!press || press.id !== marker.id || !viewport) return;
    const far =
      Math.abs(event.clientX - press.x) + Math.abs(event.clientY - press.y) > DRAG_THRESHOLD_PX;
    if (!press.moved && !far) return;
    // Only a selected marker moves, so a stray drag never moves a spot.
    if (!marker.movable || busy || selectedId !== marker.id) return;
    press.moved = true;
    const rect = viewport.getBoundingClientRect();
    const [x, y] = toWorld(event.clientX - rect.left, event.clientY - rect.top);
    dragging = { id: marker.id, x, y };
  }

  async function onMarkerUp(event: PointerEvent, marker: MapMarker) {
    event.stopPropagation();
    const wasDrag = press?.moved && dragging?.id === marker.id;
    const target = dragging;
    press = null;
    selectedId = marker.id;
    if (wasDrag && target) {
      await move(marker, target.x, target.y);
    }
    dragging = null;
  }

  function candidateId(marker: MapMarker): string {
    return marker.id.replace(/^service:/, "");
  }

  async function act(run: () => Promise<unknown>) {
    busy = true;
    error = "";
    try {
      await run();
      await refreshMarkers();
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      busy = false;
    }
  }

  const choose = (marker: MapMarker, chosen: boolean) =>
    act(() =>
      engine.call("choose_service_spot", {
        map_id: mapId,
        candidate_id: candidateId(marker),
        chosen,
      }),
    );

  const move = (marker: MapMarker, x: number, y: number) =>
    act(() =>
      engine.call("move_service_spot", {
        map_id: mapId,
        candidate_id: candidateId(marker),
        x: Math.round(x * 100) / 100,
        y: Math.round(y * 100) / 100,
      }),
    );

  const reset = (marker: MapMarker) =>
    act(() => engine.call("clear_service_choice", { map_id: mapId, spot_id: candidateId(marker) }));

  function focus(marker: MapMarker) {
    selectedId = marker.id;
    if (!visible[marker.layer]) visible[marker.layer] = true;
    const [sx, sy] = toScreen(marker.x, marker.y);
    tx += width / 2 - sx;
    ty += height / 2 - sy;
  }

  function position(marker: MapMarker): [number, number] {
    return dragging?.id === marker.id ? [dragging.x, dragging.y] : [marker.x, marker.y];
  }

  const text = (value: unknown) => (value === null || value === undefined ? "" : String(value));
  const metres = (value: number) => `${value.toFixed(1)} m`;

  function candidateOf(marker: MapMarker): Record<string, unknown> | null {
    const c = marker.data.candidate;
    return c && typeof c === "object" ? (c as Record<string, unknown>) : null;
  }

  function doorStreet(marker: MapMarker): string {
    const door = candidateOf(marker)?.door as Record<string, unknown> | null | undefined;
    return door ? text(door.street) : "";
  }

  function reasons(marker: MapMarker): string[] {
    const list = candidateOf(marker)?.reasons;
    return Array.isArray(list) ? list.map(String) : [];
  }

  const isService = (marker: MapMarker) =>
    marker.layer === "service_picks" || marker.layer === "service_candidates";
</script>

<div class="world">
  <header>
    <button onclick={onBack}>Library</button>
    <h2>{mapName}: world map</h2>
    <div class="zoom">
      <button onclick={() => zoomBy(1.25)} title="Zoom in">+</button>
      <button onclick={() => zoomBy(0.8)} title="Zoom out">-</button>
      <button onclick={fit}>Fit</button>
    </div>
    {#if busy}<span class="hint">Saving...</span>{/if}
  </header>

  <div
    class="viewport"
    bind:this={viewport}
    bind:clientWidth={width}
    bind:clientHeight={height}
    onwheel={onWheel}
    onpointerdown={onPanStart}
    onpointermove={onPanMove}
    onpointerup={onPanEnd}
    role="application"
    aria-label="World map"
  >
    {#if picture && pictureUrl}
      <img
        src={pictureUrl}
        alt="Map of {mapName}"
        draggable="false"
        style:width="{picture.size}px"
        style:height="{picture.size}px"
        style:transform="translate({tx}px, {ty}px) scale({scale})"
      />
      {#each shown as marker (marker.id)}
        {@const [x, y] = position(marker)}
        {@const [sx, sy] = toScreen(x, y)}
        <button
          class="marker {marker.layer} state-{marker.state}"
          class:selected={marker.id === selectedId}
          class:movable={marker.movable && marker.id === selectedId}
          style:left="{sx}px"
          style:top="{sy}px"
          title={marker.label}
          aria-label={marker.label}
          onpointerdown={(e) => onMarkerDown(e, marker)}
          onpointermove={(e) => onMarkerMove(e, marker)}
          onpointerup={(e) => onMarkerUp(e, marker)}
        ></button>
      {/each}
    {/if}
    {#if loading}<p class="overlay">{loading}</p>{/if}
  </div>

  <aside>
    {#if error}<p class="notice error">{error}</p>{/if}

    <section>
      <h3>Layers</h3>
      {#each layers as layer (layer.id)}
        <label class="layer" title={layer.note}>
          <input
            type="checkbox"
            bind:checked={visible[layer.id]}
            disabled={!layer.available}
          />
          <span class="swatch {layer.id}"></span>
          <span class="name">{layer.label}</span>
          <span class="count">{layer.available ? layer.count : "none"}</span>
        </label>
        {#if !layer.available && layer.note}<p class="hint small">{layer.note}</p>{/if}
      {/each}
      {#if picture?.notes.length}
        <p class="hint small">{picture.notes.join("; ")}</p>
      {/if}
    </section>

    {#if selected}
      {@const [sx, sy] = position(selected)}
      <section class="details">
        <h3>Selected</h3>
        <strong class="label">{selected.label}</strong>
        <dl>
          <dt>Layer</dt>
          <dd>{layers.find((l) => l.id === selected.layer)?.label ?? selected.layer}</dd>
          <dt>Kind</dt>
          <dd>{selected.kind}</dd>
          <dt>State</dt>
          <dd>{selected.state}</dd>
          <dt>Position</dt>
          <dd>x {metres(sx)}, y {metres(sy)}</dd>
          {#if selected.heading_deg !== null}
            <dt>Heading</dt>
            <dd>{selected.heading_deg} deg</dd>
          {/if}
          {#if isService(selected)}
            <dt>Service</dt>
            <dd>{text(selected.data.service_label)}</dd>
            <dt>Match</dt>
            <dd>
              {selected.data.match === "real"
                ? "real"
                : selected.data.match === "substitute"
                  ? "substitute"
                  : text(selected.data.match)}
              {#if selected.data.variant}({text(selected.data.variant)}){/if}
            </dd>
            <dt>Score</dt>
            <dd>{text(selected.data.score)}</dd>
            {#if candidateOf(selected)?.name}
              <dt>Name</dt>
              <dd>{text(candidateOf(selected)?.name)}</dd>
            {/if}
            {#if doorStreet(selected)}
              <dt>Street</dt>
              <dd>{doorStreet(selected)}</dd>
            {/if}
            {#if candidateOf(selected)?.building}
              <dt>Building</dt>
              <dd class="mono">{text(candidateOf(selected)?.building)}</dd>
            {/if}
            <dt>Picked by</dt>
            <dd>{text(selected.data.origin)}</dd>
          {:else if selected.layer === "findings"}
            <dt>Severity</dt>
            <dd>{text(selected.data.severity)}</dd>
          {:else}
            {#if selected.data.z !== undefined}
              <dt>Height</dt>
              <dd>{text(selected.data.z)}</dd>
            {/if}
          {/if}
        </dl>
        {#if isService(selected) && reasons(selected).length}
          <ul class="reasons">
            {#each reasons(selected) as reason, i (i)}<li>{reason}</li>{/each}
          </ul>
        {/if}
        {#if selected.layer === "findings" && selected.data.statement}
          <p class="statement">{text(selected.data.statement)}</p>
        {/if}
        <p class="mono small id">{selected.id}</p>
        {#if isService(selected)}
          <div class="actions">
            {#if selected.data.origin !== "added"}
              <button class="primary" disabled={busy} onclick={() => choose(selected, true)}>
                Choose
              </button>
              <button disabled={busy} onclick={() => choose(selected, false)}>Reject</button>
            {/if}
            {#if selected.data.user_choice}
              <button disabled={busy} onclick={() => reset(selected)}>Reset</button>
            {/if}
          </div>
          {#if selected.movable}
            <p class="hint small">Drag the marker on the map to move this spot.</p>
          {/if}
        {/if}
      </section>
    {/if}

    <section class="list">
      <h3>Markers</h3>
      <input bind:value={filter} placeholder="Filter by name or kind" />
      <ul>
        {#each listed.slice(0, LIST_LIMIT) as marker (marker.id)}
          <li>
            <button
              class="row"
              class:selected={marker.id === selectedId}
              onclick={() => focus(marker)}
            >
              <span class="swatch {marker.layer} state-{marker.state}"></span>
              <span class="row-label">{marker.label}</span>
              <span class="row-state">{marker.state}</span>
            </button>
          </li>
        {/each}
      </ul>
      {#if listed.length > LIST_LIMIT}
        <p class="hint small">Showing {LIST_LIMIT} of {listed.length}. Filter to narrow.</p>
      {/if}
    </section>
  </aside>
</div>

<style>
  .world {
    display: grid;
    grid-template: "header header" auto "map aside" minmax(0, 1fr) / minmax(0, 1fr) 340px;
    height: 100%;
  }
  header {
    grid-area: header;
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 8px 14px;
    border-bottom: 1px solid var(--line);
    background: var(--panel);
  }
  h2 {
    margin: 0;
    font-size: 14px;
    font-weight: 600;
  }
  h3 {
    margin: 0 0 6px;
    font-size: 13px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
  }
  .zoom {
    display: flex;
    gap: 4px;
    margin-left: auto;
  }
  .zoom button {
    min-width: 34px;
  }
  .viewport {
    grid-area: map;
    position: relative;
    overflow: hidden;
    background: #11151a;
    cursor: grab;
    touch-action: none;
    user-select: none;
  }
  .viewport img {
    position: absolute;
    left: 0;
    top: 0;
    transform-origin: 0 0;
    image-rendering: auto;
    pointer-events: none;
  }
  .overlay {
    position: absolute;
    inset: auto 0 0 0;
    margin: 0;
    padding: 10px 14px;
    background: rgb(0 0 0 / 0.55);
    font-size: 13px;
  }
  .marker {
    position: absolute;
    width: 12px;
    height: 12px;
    margin: -6px 0 0 -6px;
    padding: 0;
    border: 2px solid #1b1f24;
    border-radius: 50%;
    background: var(--accent);
    cursor: pointer;
  }
  .marker:hover:not(:disabled) {
    border-color: #fff;
  }
  .marker.selected {
    width: 18px;
    height: 18px;
    margin: -9px 0 0 -9px;
    border-color: #fff;
    box-shadow: 0 0 0 3px rgb(242 163 58 / 0.45);
    z-index: 2;
  }
  .marker.movable {
    cursor: move;
  }
  .swatch {
    flex: none;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--accent);
  }
  .service_candidates {
    background: #c9ced6;
  }
  .marker.service_candidates {
    width: 9px;
    height: 9px;
    margin: -4.5px 0 0 -4.5px;
    border-width: 1px;
    opacity: 0.85;
  }
  /* Picked spots and places draw above the many candidates and findings. */
  .marker.service_picks,
  .marker.places,
  .marker.respawns {
    z-index: 1;
  }
  .marker.selected {
    z-index: 3;
  }
  .state-rejected {
    background: var(--bad);
  }
  .state-chosen,
  .state-moved {
    background: #57d38c;
  }
  .places {
    background: var(--ring);
  }
  .marker.places {
    border-radius: 2px;
    transform: rotate(45deg);
  }
  .respawns {
    background: #f06bd0;
  }
  .marker.respawns {
    border-radius: 2px;
  }
  .findings {
    background: #a98bf5;
  }
  .marker.findings {
    width: 8px;
    height: 8px;
    margin: -4px 0 0 -4px;
  }
  aside {
    grid-area: aside;
    display: flex;
    flex-direction: column;
    gap: 14px;
    min-height: 0;
    padding: 14px;
    overflow-y: auto;
    border-left: 1px solid var(--line);
    background: var(--panel);
  }
  section {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .layer {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
  }
  .layer input {
    width: auto;
  }
  .layer .count {
    margin-left: auto;
    font: 12px var(--mono);
    color: var(--muted);
  }
  .details {
    padding: 10px;
    border: 1px solid var(--line);
    border-radius: 6px;
    background: var(--bg);
  }
  .details .label {
    overflow-wrap: anywhere;
  }
  dl {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: 2px 10px;
    margin: 6px 0 0;
    font-size: 12px;
  }
  dt {
    color: var(--muted);
  }
  dd {
    margin: 0;
    overflow-wrap: anywhere;
  }
  .reasons {
    margin: 6px 0 0;
    padding-left: 18px;
    font-size: 12px;
    color: var(--muted);
  }
  .statement {
    margin: 6px 0 0;
    font-size: 12px;
  }
  .actions {
    display: flex;
    gap: 8px;
    margin-top: 8px;
  }
  .list {
    min-height: 0;
  }
  .list ul {
    display: flex;
    flex-direction: column;
    gap: 2px;
    margin: 6px 0 0;
    padding: 0;
    list-style: none;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 4px 8px;
    border-color: transparent;
    text-align: left;
    font-size: 12px;
  }
  .row.selected {
    border-color: var(--accent);
  }
  .row-label {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .row-state {
    margin-left: auto;
    color: var(--muted);
  }
  .hint {
    margin: 0;
    font-size: 12px;
    color: var(--muted);
  }
  .small {
    font-size: 11px;
  }
  .mono {
    font-family: var(--mono);
  }
  .id {
    margin: 6px 0 0;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  .notice {
    margin: 0;
    font-size: 13px;
    overflow-wrap: anywhere;
  }
  .notice.error {
    color: var(--bad);
  }
</style>
