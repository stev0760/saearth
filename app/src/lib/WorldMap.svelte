<script lang="ts">
  // World map: the map picture drawn by the engine (get_world_map) with the marker
  // layers (list_map_markers) on top. Pan with a drag, zoom with the wheel. Service
  // spots can be chosen, rejected, reset, dragged to a new place and turned (a door
  // arrow per spot; the selected one has a rotate handle and a heading field); every
  // change is an engine call that lands in the map's override log. The UI writes no
  // files. Headings are game headings: 0 faces north, counter-clockwise (poi_doors).
  // The map is drawn on a canvas (lib/mapcanvas.ts): the picture when zoomed out, the
  // vector shapes (get_map_shapes, loaded per 500 m tile) when zoomed in.
  import { onMount } from "svelte";
  import type { EngineClient } from "$lib/engine";
  import {
    drawMap,
    prepareTile,
    shapeMix,
    visibleTiles,
    type PreparedTile,
  } from "$lib/mapcanvas";
  import type {
    MapMarker,
    MapMarkers,
    MapShapes,
    MarkerLayer,
    ShapeStyle,
    WorldMapPicture,
  } from "$lib/types";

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
  const SNAP_DEG = 15;
  const STREET_SNAP_DEG = 8;
  const ARROW_MIN_PX = 20;
  const ARROW_MAX_PX = 34;
  const HANDLE_PX = 52;
  const FINEST_M_PER_PX = 0.05; // the closest zoom: one screen pixel is 5 cm

  let picture = $state<WorldMapPicture | null>(null);
  let fullImage = $state<HTMLImageElement | null>(null);
  let groundImage = $state<HTMLImageElement | null>(null);
  // Vector shapes: prepared tiles by "col_row", and the ones being fetched.
  let shapeStyle = $state<ShapeStyle | null>(null);
  let tileM = 500;
  const tiles = new Map<string, PreparedTile>();
  const pendingTiles = new Set<string>();
  let tilesVersion = $state(0);
  let canvas = $state<HTMLCanvasElement | null>(null);
  let drawMs = $state(0);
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
  // A door being turned with the rotate handle: its id and the heading so far.
  let turning = $state<{ id: string; heading: number } | null>(null);
  let headingInput = $state("");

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

  // The heading field follows the selected spot (and the handle while turning).
  $effect(() => {
    const h = selected ? headingOf(selected) : null;
    headingInput = h === null ? "" : String(Math.round(h * 10) / 10);
  });

  const urls: string[] = [];

  onMount(() => {
    load();
    return () => {
      for (const url of urls) URL.revokeObjectURL(url);
    };
  });

  async function fetchPicture(kind: "full" | "ground"): Promise<[WorldMapPicture, HTMLImageElement]> {
    const pic = await engine.call<WorldMapPicture>(
      "get_world_map",
      { map_id: mapId, size: PICTURE_SIZE, include_data: true, kind },
      (_fraction, message) => (loading = `Drawing the map: ${message}`),
    );
    const bytes = Uint8Array.from(atob(pic.data_base64 ?? ""), (c) => c.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: pic.format }));
    urls.push(url);
    const image = new Image();
    image.src = url;
    await image.decode();
    return [{ ...pic, data_base64: undefined }, image];
  }

  async function load() {
    error = "";
    try {
      const [pic, image] = await fetchPicture("full");
      picture = pic;
      fullImage = image;
      fit();
      loading = "";
      await refreshMarkers();
      groundImage = (await fetchPicture("ground"))[1];
    } catch (e) {
      loading = "";
      error = e instanceof Error ? e.message : String(e);
    }
  }

  // Fetch the shape tiles the view needs once the shapes start to show. One call per
  // tile (the engine returns at most 9 per call); the box is the tile shrunk by 1 m.
  function loadTiles(wanted: Array<[number, number]>) {
    if (!picture) return;
    const { west, south } = picture.extent;
    for (const [c, r] of wanted) {
      const key = `${c}_${r}`;
      if (tiles.has(key) || pendingTiles.has(key)) continue;
      pendingTiles.add(key);
      const w = west + c * tileM;
      const s = south + r * tileM;
      engine
        .call<MapShapes>("get_map_shapes", {
          map_id: mapId,
          west: w + 1,
          south: s + 1,
          east: w + tileM - 1,
          north: s + tileM - 1,
        })
        .then((result) => {
          shapeStyle = result.style;
          tileM = result.tile_m;
          for (const tile of result.tiles) tiles.set(`${tile.col}_${tile.row}`, prepareTile(tile));
          tilesVersion++;
        })
        .catch((e) => (error = e instanceof Error ? e.message : String(e)))
        .finally(() => pendingTiles.delete(key));
    }
  }

  // Redraw on the next frame whenever the view or what it shows changes.
  let frameRequest = 0;
  $effect(() => {
    const view = { tx, ty, scale, width, height, dpr: window.devicePixelRatio || 1 };
    const pic = picture;
    const full = fullImage;
    const groundImg = groundImage;
    void tilesVersion;
    const style = shapeStyle;
    if (!canvas || !pic || !view.width || !view.height) return;
    const frame = {
      west: pic.extent.west,
      north: pic.extent.north,
      metresPerPx: pic.extent.metres_per_px,
      pictureSize: pic.size,
    };
    const showing = shapeMix(view.scale) > 0;
    const side = Math.ceil((pic.extent.east - pic.extent.west) / tileM - 1e-9);
    const wanted = showing ? visibleTiles(view, frame, tileM, side) : [];
    if (showing) loadTiles(wanted);
    cancelAnimationFrame(frameRequest);
    frameRequest = requestAnimationFrame(() => {
      const target = canvas;
      if (!target) return;
      const w = Math.round(view.width * view.dpr);
      const h = Math.round(view.height * view.dpr);
      if (target.width !== w) target.width = w;
      if (target.height !== h) target.height = h;
      const ctx = target.getContext("2d");
      if (!ctx) return;
      const started = performance.now();
      const ready = wanted.map(([c, r]) => tiles.get(`${c}_${r}`)).filter((t) => t !== undefined);
      // Until the first tile arrives the shapes have no style: the picture is drawn.
      drawMap(ctx, view, frame, full, groundImg, ready, style ?? null);
      drawMs = performance.now() - started;
      target.dataset.drawMs = drawMs.toFixed(2);
      target.dataset.tiles = String(ready.length);
    });
  });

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
    const next = Math.min(Math.max(scale * Math.exp(-event.deltaY * 0.0015), minScale), maxScale());
    tx = cx - ((cx - tx) * next) / scale;
    ty = cy - ((cy - ty) * next) / scale;
    scale = next;
  }

  /** The closest zoom: one screen pixel is FINEST_M_PER_PX of world. */
  function maxScale(): number {
    return picture ? picture.extent.metres_per_px / FINEST_M_PER_PX : 8;
  }

  /** Metres of world per screen pixel at the current zoom. */
  let metresPerScreenPx = $derived(picture ? picture.extent.metres_per_px / scale : 0);

  /** Door arrows grow a little with zoom, up to a cap. */
  let arrowPx = $derived.by(() => {
    if (!picture || !width || !height) return ARROW_MIN_PX;
    const fitScale = Math.min(width, height) / picture.size;
    const grow = 4 * Math.log2(Math.max(scale / fitScale, 1));
    return Math.min(ARROW_MIN_PX + grow, ARROW_MAX_PX);
  });

  /** The rotate handle sits past the selected door arrow's tip. */
  let handlePx = $derived(Math.max(HANDLE_PX, arrowPx + 26));

  function zoomBy(factor: number) {
    const cx = width / 2;
    const cy = height / 2;
    const next = Math.min(Math.max(scale * factor, 0.05), maxScale());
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

  // A move keeps the door's heading; a turn keeps the position (move_service_spot
  // leaves out what it is not given).
  const move = (marker: MapMarker, x: number, y: number) =>
    act(() =>
      engine.call("move_service_spot", {
        map_id: mapId,
        candidate_id: candidateId(marker),
        x: Math.round(x * 100) / 100,
        y: Math.round(y * 100) / 100,
        ...(marker.heading_deg === null ? {} : { heading_deg: marker.heading_deg }),
      }),
    );

  const turn = (marker: MapMarker, heading: number) =>
    act(() =>
      engine.call("move_service_spot", {
        map_id: mapId,
        candidate_id: candidateId(marker),
        heading_deg: Math.round(norm(heading) * 10) / 10,
      }),
    );

  const norm = (a: number) => ((a % 360) + 360) % 360;
  const angleGap = (a: number, b: number) => {
    const d = Math.abs(norm(a) - norm(b));
    return Math.min(d, 360 - d);
  };

  /** Snap a turned heading: to the street the scan found (facing it, or along it)
   *  when close, else to 15 degrees; free with Shift held. */
  function snapHeading(raw: number, street: number | null, free: boolean): number {
    if (free) return Math.round(norm(raw) * 10) / 10;
    if (street !== null) {
      for (let k = 0; k < 4; k++) {
        const along = norm(street + 90 * k);
        if (angleGap(raw, along) <= STREET_SNAP_DEG) return Math.round(along * 10) / 10;
      }
    }
    return norm(Math.round(raw / SNAP_DEG) * SNAP_DEG);
  }

  function headingOf(marker: MapMarker): number | null {
    return turning?.id === marker.id ? turning.heading : marker.heading_deg;
  }

  function streetHeading(marker: MapMarker): number | null {
    const h = marker.data.street_heading_deg;
    return typeof h === "number" ? h : null;
  }

  /** Screen direction (dx, dy) of a game heading: 0 up, 90 left. */
  function screenDir(heading: number): [number, number] {
    const r = (heading * Math.PI) / 180;
    return [-Math.sin(r), -Math.cos(r)];
  }

  function arrowPoints(sx: number, sy: number, heading: number, length: number): string {
    const [dx, dy] = screenDir(heading);
    const [nx, ny] = [-dy, dx];
    const head = Math.max(9, length * 0.45);
    const half = Math.max(6, length * 0.3);
    const shaft = 2.5;
    const tip = [sx + dx * length, sy + dy * length];
    const base = [sx + dx * (length - head), sy + dy * (length - head)];
    return [
      `${sx + nx * shaft},${sy + ny * shaft}`,
      `${base[0] + nx * shaft},${base[1] + ny * shaft}`,
      `${base[0] + nx * half},${base[1] + ny * half}`,
      `${tip[0]},${tip[1]}`,
      `${base[0] - nx * half},${base[1] - ny * half}`,
      `${base[0] - nx * shaft},${base[1] - ny * shaft}`,
      `${sx - nx * shaft},${sy - ny * shaft}`,
    ].join(" ");
  }

  // The rotate handle of the selected spot.
  function onHandleDown(event: PointerEvent, marker: MapMarker) {
    if (event.button !== 0 || busy) return;
    event.stopPropagation();
    turning = { id: marker.id, heading: headingOf(marker) ?? 0 };
    (event.currentTarget as Element).setPointerCapture(event.pointerId);
  }

  function onHandleMove(event: PointerEvent, marker: MapMarker) {
    if (turning?.id !== marker.id || !viewport) return;
    const rect = viewport.getBoundingClientRect();
    const [mx, my] = toScreen(marker.x, marker.y);
    const dx = event.clientX - rect.left - mx;
    const dy = event.clientY - rect.top - my;
    if (Math.hypot(dx, dy) < 6) return;
    const raw = (Math.atan2(-dx, -dy) * 180) / Math.PI;
    turning = { id: marker.id, heading: snapHeading(raw, streetHeading(marker), event.shiftKey) };
  }

  async function onHandleUp(event: PointerEvent, marker: MapMarker) {
    event.stopPropagation();
    const done = turning;
    if (done?.id === marker.id && done.heading !== marker.heading_deg) {
      await turn(marker, done.heading);
    }
    turning = null;
  }

  function onHeadingField(event: Event, marker: MapMarker) {
    event.preventDefault();
    const raw = String(headingInput ?? "").trim();
    const value = Number(raw);
    if (raw === "" || !Number.isFinite(value)) {
      error = "The heading must be a number of degrees.";
      return;
    }
    if (norm(value) !== marker.heading_deg) turn(marker, value);
  }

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
    <canvas
      bind:this={canvas}
      class="map"
      style:width="{width}px"
      style:height="{height}px"
      aria-label="Map of {mapName}"
    ></canvas>
    {#if picture}
      <svg class="doors" width={width} height={height} aria-hidden="true">
        {#each shown as marker (marker.id)}
          {@const h = isService(marker) ? headingOf(marker) : null}
          {#if h !== null}
            {@const [x, y] = position(marker)}
            {@const [sx, sy] = toScreen(x, y)}
            {@const points = arrowPoints(
              sx,
              sy,
              h,
              marker.id === selectedId ? arrowPx + 10 : arrowPx,
            )}
            <polygon class="door-halo" {points} />
            <polygon
              class="door {marker.layer}"
              class:selected={marker.id === selectedId}
              {points}
            />
          {/if}
        {/each}
      </svg>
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
      {#if selected && isService(selected) && selected.movable && visible[selected.layer]}
        {@const [x, y] = position(selected)}
        {@const [sx, sy] = toScreen(x, y)}
        {@const [dx, dy] = screenDir(headingOf(selected) ?? 0)}
        <svg class="handle-line" width={width} height={height} aria-hidden="true">
          <line x1={sx} y1={sy} x2={sx + dx * handlePx} y2={sy + dy * handlePx} />
        </svg>
        <button
          class="handle"
          style:left="{sx + dx * handlePx}px"
          style:top="{sy + dy * handlePx}px"
          title="Turn the door: drag (snaps to 15 degrees and to the street; Shift turns freely)"
          aria-label="Turn the door"
          onpointerdown={(e) => onHandleDown(e, selected)}
          onpointermove={(e) => onHandleMove(e, selected)}
          onpointerup={(e) => onHandleUp(e, selected)}
        ></button>
      {/if}
      {#if selected && visible[selected.layer]}
        {@const [x, y] = position(selected)}
        {@const [sx, sy] = toScreen(x, y)}
        <span class="tag" style:left="{sx + 16}px" style:top="{sy - 36}px">{selected.label}</span>
      {/if}
      <span class="scale">
        {metresPerScreenPx >= 1
          ? `${metresPerScreenPx.toFixed(1)} m`
          : `${(metresPerScreenPx * 100).toFixed(0)} cm`} per pixel
      </span>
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
          {#if isService(selected) && selected.movable}
            <dt>Door faces</dt>
            <dd>
              <form class="heading" onsubmit={(e) => onHeadingField(e, selected)}>
                <input
                  type="number"
                  step="any"
                  min="0"
                  max="360"
                  bind:value={headingInput}
                  placeholder="none"
                  disabled={busy}
                  aria-label="Door heading in degrees"
                />
                <span>deg</span>
                <button type="submit" disabled={busy}>Set</button>
              </form>
              {#if streetHeading(selected) !== null}
                <span class="hint small">street at {streetHeading(selected)} deg</span>
              {/if}
            </dd>
          {:else if selected.heading_deg !== null}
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
              {#if selected.data.user_choice}
                <button
                  disabled={busy}
                  onclick={() => reset(selected)}
                  title="Back to the default: position, heading and choice"
                >
                  Reset
                </button>
              {/if}
            {:else}
              <button disabled={busy} onclick={() => reset(selected)}>Remove spot</button>
            {/if}
          </div>
          {#if selected.movable}
            <p class="hint small">
              Drag the marker to move this spot; drag the round handle to turn its door
              (snaps to 15 degrees and to the street; hold Shift to turn freely).
            </p>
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
  .map {
    position: absolute;
    left: 0;
    top: 0;
    pointer-events: none;
  }
  .tag {
    position: absolute;
    z-index: 6;
    max-width: 260px;
    padding: 3px 8px;
    border-radius: 4px;
    background: rgb(17 21 26 / 0.88);
    color: #fff;
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    pointer-events: none;
  }
  .scale {
    position: absolute;
    right: 8px;
    bottom: 8px;
    padding: 2px 8px;
    border-radius: 4px;
    background: rgb(17 21 26 / 0.75);
    font: 12px var(--mono);
    pointer-events: none;
  }
  .doors,
  .handle-line {
    position: absolute;
    left: 0;
    top: 0;
    pointer-events: none;
  }
  .door-halo {
    fill: none;
    stroke: #fff;
    stroke-width: 5;
    stroke-linejoin: round;
  }
  .door {
    fill: var(--accent);
    stroke: #111;
    stroke-width: 2;
    stroke-linejoin: round;
  }
  .door.service_candidates {
    fill: #c9ced6;
  }
  .door.selected {
    stroke-width: 2.5;
  }
  .handle-line {
    z-index: 4;
  }
  .handle-line line {
    stroke: #fff;
    stroke-width: 1.5;
    stroke-dasharray: 3 3;
  }
  .handle {
    position: absolute;
    z-index: 5;
    width: 16px;
    height: 16px;
    margin: -8px 0 0 -8px;
    padding: 0;
    border: 2px solid #1b1f24;
    border-radius: 50%;
    background: #fff;
    cursor: grab;
  }
  .heading {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .heading input {
    width: 80px;
    padding: 2px 6px;
  }
  .heading button {
    padding: 2px 8px;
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
    width: 16px;
    height: 16px;
    margin: -8px 0 0 -8px;
    padding: 0;
    border: 2.5px solid #111;
    border-radius: 50%;
    background: var(--accent);
    box-shadow: 0 0 0 1.5px #fff;
    cursor: pointer;
  }
  .marker:hover:not(:disabled) {
    border-color: #fff;
  }
  .marker.selected {
    width: 22px;
    height: 22px;
    margin: -11px 0 0 -11px;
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
    width: 11px;
    height: 11px;
    margin: -5.5px 0 0 -5.5px;
    border-width: 1.5px;
    box-shadow: none;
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
    width: 11px;
    height: 11px;
    margin: -5.5px 0 0 -5.5px;
    border-width: 1.5px;
    box-shadow: none;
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
    gap: 3px 10px;
    margin: 6px 0 0;
    font-size: 13px;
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
    padding: 5px 8px;
    border-color: transparent;
    text-align: left;
    font-size: 13px;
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
  @media (max-width: 760px) {
    .world {
      grid-template: "header" auto "map" 58vh "aside" minmax(0, 1fr) / minmax(0, 1fr);
    }
    header {
      flex-wrap: wrap;
      gap: 8px;
    }
    h2 {
      flex: 1 1 100%;
      order: 3;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    aside {
      border-left: none;
      border-top: 1px solid var(--line);
    }
    .marker {
      width: 20px;
      height: 20px;
      margin: -10px 0 0 -10px;
    }
    .handle {
      width: 24px;
      height: 24px;
      margin: -12px 0 0 -12px;
    }
  }
</style>
