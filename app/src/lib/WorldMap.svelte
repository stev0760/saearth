<script lang="ts">
  // World map: the map picture drawn by the engine (get_world_map) with the marker
  // layers (list_map_markers) on top. Pan with a drag, zoom with the wheel. Editable
  // markers (service spots, pickups; each says how in its `edit` field) can be chosen,
  // rejected, reset, dragged to a new place and, when they have a heading, turned (an
  // arrow per marker; the selected one has a rotate handle and a heading field); every
  // change is an engine call that lands in the map's override log. "Add spot" places
  // a new service spot or pickup of any kind (zero-count kinds included) with a click
  // on the map (add_service_spot / add_pickup_spot). "Pin this spot" pins the user's
  // own teleport spot (add_pinned_place, named, with an optional facing turned by the
  // same rotate handle); the pins have their own layer and list (rename, move, remove).
  // Safe houses are a layer of their own (on by default, the starter marked apart, a
  // short price and garage tag beside each); "Add a safe house" takes the next click on
  // a building (add_safe_house), and a selected house can be made the starter, removed
  // or brought back (set_starter_house, remove_safe_house, clear_service_choice).
  // The UI writes no files. Headings are game headings: 0 faces north, counter-clockwise (poi_doors).
  // The map is drawn on a canvas (lib/mapcanvas.ts): the picture when zoomed out, the
  // vector shapes (get_map_shapes, loaded per 500 m tile) when zoomed in.
  import { onMount, tick } from "svelte";
  import type { EngineClient } from "$lib/engine";
  import ErrorBox from "$lib/ErrorBox.svelte";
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
    PinNameCheck,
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
    /** A marker layer to switch on when the map opens, e.g. "findings". */
    showLayer?: string | null;
    /** Text to filter the markers by when the map opens, e.g. a kind of finding. */
    showFilter?: string | null;
  }

  let { engine, mapId, mapName, onBack, showLayer = null, showFilter = null }: Props = $props();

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
  // svelte-ignore state_referenced_locally
  let filter = $state(showFilter ?? "");
  let loading = $state("Drawing the map...");
  let error = $state<unknown>(null);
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

  // Adding a spot by hand: the kinds each layer offers, the choice, and whether the
  // next click on the map places it.
  type AddLayer = "service" | "pickup";
  const ADD = {
    service: {
      list: "list_services",
      key: "services",
      add: "add_service_spot",
      arg: "service",
      layer: "service_picks",
    },
    pickup: {
      list: "list_pickup_kinds",
      key: "kinds",
      add: "add_pickup_spot",
      arg: "kind",
      layer: "pickup_picks",
    },
  } as const;
  let addKinds = $state<Record<AddLayer, { id: string; label: string }[]>>({
    service: [],
    pickup: [],
  });
  let addLayer = $state<AddLayer>("pickup");
  let addKind = $state("");
  let placing = $state(false);

  // Pinning a teleport spot: "pick" waits for a click on the map, then the name form
  // shows for the clicked point; "move" waits for a click that moves the selected pin.
  const PIN_LAYER = "pinned_places";
  let pinMode = $state<"pick" | "move" | null>(null);
  let pendingPin = $state<{ x: number; y: number } | null>(null);
  let pinName = $state("");
  let pinCheck = $state<PinNameCheck | null>(null);
  let renameInput = $state("");
  let renameCheck = $state<PinNameCheck | null>(null);
  let pinInput = $state<HTMLInputElement | null>(null);
  let pinMarkers = $derived(layers.find((l) => l.id === PIN_LAYER)?.markers ?? []);

  // Safe houses: "add" waits for a click on a building of the map.
  const HOUSE_LAYER = "safe_houses";
  const NEXT_BUILD =
    "Takes effect when the map is built again. The new build starts from a new game: " +
    "saves of the current build cannot be loaded into it.";
  let houseMode = $state(false);
  let houseMarkers = $derived(layers.find((l) => l.id === HOUSE_LAYER)?.markers ?? []);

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

  async function loadKinds() {
    for (const which of ["service", "pickup"] as AddLayer[]) {
      const spec = ADD[which];
      try {
        const result = await engine.call<Record<string, { id: string; label: string }[]>>(
          spec.list,
        );
        addKinds[which] = (result[spec.key] ?? []).map((k) => ({ id: k.id, label: k.label }));
      } catch {
        addKinds[which] = [];
      }
    }
    if (!addKind) addKind = addKinds[addLayer][0]?.id ?? "";
  }

  function onAddLayer() {
    addKind = addKinds[addLayer][0]?.id ?? "";
    placing = false;
  }

  async function place(x: number, y: number) {
    const spec = ADD[addLayer];
    placing = false;
    busy = true;
    error = null;
    try {
      const result = await engine.call<{ spot_id: string }>(spec.add, {
        map_id: mapId,
        [spec.arg]: addKind,
        x: Math.round(x * 100) / 100,
        y: Math.round(y * 100) / 100,
      });
      await refreshMarkers();
      visible[spec.layer] = true;
      selectedId = `${addLayer}:${result.spot_id}`;
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  onMount(() => {
    load();
    loadKinds();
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
    error = null;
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
      error = e;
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
        .catch((e) => (error = e))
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
      if (!(layer.id in visible)) {
        visible[layer.id] =
          layer.available && (layer.default_visible || layer.id === showLayer);
      }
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

  function onPanEnd(event: PointerEvent) {
    if (pan && !pan.moved && houseMode && viewport) {
      const rect = viewport.getBoundingClientRect();
      const [x, y] = toWorld(event.clientX - rect.left, event.clientY - rect.top);
      pan = null;
      addHouse(x, y);
      return;
    }
    if (pan && !pan.moved && pinMode && viewport) {
      const rect = viewport.getBoundingClientRect();
      const [x, y] = toWorld(event.clientX - rect.left, event.clientY - rect.top);
      pan = null;
      const mode = pinMode;
      pinMode = null;
      if (mode === "pick") {
        pendingPin = { x, y };
        // The name field: in view (below the map on a phone) and ready to type in.
        tick().then(() => {
          pinInput?.scrollIntoView({ block: "nearest" });
          pinInput?.focus({ preventScroll: true });
        });
      } else if (selected && selected.layer === PIN_LAYER) {
        move(selected, x, y);
      }
      return;
    }
    if (pan && !pan.moved && placing && addKind && viewport) {
      const rect = viewport.getBoundingClientRect();
      const [x, y] = toWorld(event.clientX - rect.left, event.clientY - rect.top);
      pan = null;
      place(x, y);
      return;
    }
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

  /** The engine functions and id that change an editable marker. */
  function editOf(marker: MapMarker) {
    if (!marker.edit) throw new Error(`marker ${marker.id} cannot be edited`);
    return marker.edit;
  }

  async function act(run: () => Promise<unknown>) {
    busy = true;
    error = null;
    try {
      await run();
      await refreshMarkers();
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  const choose = (marker: MapMarker, chosen: boolean) =>
    act(() =>
      engine.call(editOf(marker).choose ?? "", {
        map_id: mapId,
        candidate_id: editOf(marker).target,
        chosen,
      }),
    );

  // A move keeps the heading; a turn keeps the position (the move functions leave
  // out what they are not given).
  const move = (marker: MapMarker, x: number, y: number) =>
    act(() =>
      engine.call(editOf(marker).move, {
        map_id: mapId,
        [editOf(marker).target_arg ?? "candidate_id"]: editOf(marker).target,
        x: Math.round(x * 100) / 100,
        y: Math.round(y * 100) / 100,
        ...(marker.heading_deg === null ? {} : { heading_deg: marker.heading_deg }),
      }),
    );

  const turn = (marker: MapMarker, heading: number) =>
    act(() =>
      engine.call(editOf(marker).move, {
        map_id: mapId,
        [editOf(marker).target_arg ?? "candidate_id"]: editOf(marker).target,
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
      error = new Error("The heading must be a number of degrees.");
      return;
    }
    if (norm(value) !== marker.heading_deg) turn(marker, value);
  }

  const reset = (marker: MapMarker) =>
    act(() =>
      engine.call(editOf(marker).clear, {
        map_id: mapId,
        [editOf(marker).target_arg ?? "spot_id"]: editOf(marker).target,
      }),
    );

  // --- pinned places ---------------------------------------------------------------
  // Names are checked by the engine as they are typed (check_pin_name): the rule, a
  // name already used on the map, and a cleaned-up name to offer.
  let checkRequest = 0;
  async function checkName(name: string, pinId: string | null): Promise<PinNameCheck | null> {
    const request = ++checkRequest;
    if (!name.trim()) return null;
    try {
      const out = await engine.call<PinNameCheck>("check_pin_name", {
        map_id: mapId,
        name: name.trim(),
        ...(pinId ? { pin_id: pinId } : {}),
      });
      return request === checkRequest ? out : null;
    } catch {
      return null;
    }
  }

  // --- safe houses -----------------------------------------------------------------
  function startHouse() {
    placing = false;
    pinMode = null;
    pendingPin = null;
    houseMode = !houseMode;
    if (houseMode) {
      visible[HOUSE_LAYER] = true;
      viewport?.scrollIntoView({ block: "nearest" });
    }
  }

  async function addHouse(x: number, y: number) {
    houseMode = false;
    busy = true;
    error = null;
    try {
      const out = await engine.call<{ pick_id: string }>("add_safe_house", {
        map_id: mapId,
        x: Math.round(x * 100) / 100,
        y: Math.round(y * 100) / 100,
      });
      await refreshMarkers();
      visible[HOUSE_LAYER] = true;
      selectedId = `house:${out.pick_id}`;
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  const houseCall = (fn: string | undefined, args: Record<string, unknown>) =>
    act(() => engine.call(fn ?? "", { map_id: mapId, ...args }));
  const makeStarter = (m: MapMarker) => houseCall(m.edit?.starter, { house: m.edit?.target });
  const toolStarter = (m: MapMarker) => houseCall(m.edit?.starter, { house: "" });
  const removeHouse = (m: MapMarker) => houseCall(m.edit?.remove, { house: m.edit?.target });
  const restoreHouse = (m: MapMarker) =>
    houseCall(m.edit?.restore, { spot_id: m.edit?.target });
  const setGarage = (m: MapMarker, kind: string) =>
    houseCall(m.edit?.garage, { house: m.edit?.target, kind });
  /** What the user can ask for as a house's garage (set_house_garage kind). */
  const GARAGE_CHOICES: Array<[string, string]> = [
    ["auto", "Best the lot allows"],
    ["mapped", "Only a mapped garage or shed"],
    ["built", "A garage built onto or beside the house"],
    ["pad", "The open pad"],
    ["none", "No garage"],
  ];

  const isHouse = (marker: MapMarker) => marker.layer === HOUSE_LAYER;
  type HouseData = {
    price?: number | null;
    starter?: boolean;
    starter_wanted?: boolean;
    in_last_build?: boolean;
    in_next_build?: boolean;
    user_added?: boolean;
    place_words?: string;
    place_reason?: string;
    room?: string | null;
    size?: string | null;
    garage?: {
      kind?: string;
      words?: string;
      reason?: string;
      built?: boolean;
      built_on?: boolean;
      wanted?: boolean;
      changes_next_build?: boolean;
      pad_warning?: string;
      choice?: string;
    };
  };
  const houseOf = (marker: MapMarker) => marker.data as HouseData;

  /** The short tag beside a house on the map: its price (or that it is the free
   *  starter) and what kind of garage it has. */
  function houseTag(marker: MapMarker): string {
    const h = houseOf(marker);
    if (!h.in_next_build) return "removed";
    const price =
      marker.kind === "starter_house"
        ? "Starter"
        : typeof h.price === "number"
          ? `$${Math.round(h.price / 1000)}k`
          : "new";
    if (!h.in_last_build) return price;
    const g = h.garage ?? {};
    const garage = !g.built
      ? "no garage"
      : g.kind === "pad"
        ? "open pad"
        : g.kind === "built_on" || g.kind === "built_beside"
          ? "built garage"
          : "garage";
    return `${price}, ${garage}`;
  }

  function startPin() {
    houseMode = false;
    placing = false;
    pendingPin = null;
    pinName = "";
    pinCheck = null;
    pinMode = pinMode === "pick" ? null : "pick";
    // On a phone the map is above this panel: bring it into view for the click.
    if (pinMode) viewport?.scrollIntoView({ block: "nearest" });
  }

  async function savePin(event: SubmitEvent) {
    event.preventDefault();
    if (!pendingPin) return;
    const at = pendingPin;
    busy = true;
    error = null;
    try {
      const out = await engine.call<{ pin: { id: string } }>("add_pinned_place", {
        map_id: mapId,
        name: pinName.trim(),
        x: Math.round(at.x * 100) / 100,
        y: Math.round(at.y * 100) / 100,
      });
      pendingPin = null;
      pinName = "";
      pinCheck = null;
      await refreshMarkers();
      visible[PIN_LAYER] = true;
      selectedId = `pin:${out.pin.id}`;
    } catch (e) {
      error = e;
    } finally {
      busy = false;
    }
  }

  // The rename field follows the selected pin.
  $effect(() => {
    renameInput = selected?.layer === PIN_LAYER ? String(selected.data.name ?? "") : "";
    renameCheck = null;
  });

  async function renamePin(event: SubmitEvent, marker: MapMarker) {
    event.preventDefault();
    const name = renameInput.trim();
    const rename = marker.edit?.rename;
    if (!name || name === marker.data.name || !rename) return;
    await act(() => engine.call(rename, { map_id: mapId, pin_id: editOf(marker).target, name }));
  }

  const clearFacing = (marker: MapMarker) =>
    act(() =>
      engine.call(editOf(marker).move, {
        map_id: mapId,
        pin_id: editOf(marker).target,
        clear_heading: true,
      }),
    );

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
  const isPickup = (marker: MapMarker) =>
    marker.layer === "pickup_picks" || marker.layer === "pickup_candidates";
  const editable = (marker: MapMarker) => marker.edit !== null;
  const turnable = (marker: MapMarker) => marker.edit?.turn === true;
  const family = (marker: MapMarker) =>
    typeof marker.data.family === "string" ? `fam-${marker.data.family}` : "";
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
    class:placing={placing || pinMode !== null || houseMode}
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
        {#each listed as marker (marker.id)}
          {@const h = turnable(marker) ? headingOf(marker) : null}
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
      {#each listed as marker (marker.id)}
        {@const [x, y] = position(marker)}
        {@const [sx, sy] = toScreen(x, y)}
        {#if isHouse(marker)}
          <span
            class="house-tag"
            class:starter={marker.kind === "starter_house"}
            style:left="{sx + 12}px"
            style:top="{sy - 8}px">{houseTag(marker)}</span
          >
        {/if}
        <button
          class="marker {marker.layer} {family(marker)} kind-{marker.kind} state-{marker.state}"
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
      {#if pendingPin}
        {@const [px, py] = toScreen(pendingPin.x, pendingPin.y)}
        <span class="marker pinned_places pending" style:left="{px}px" style:top="{py}px"></span>
      {/if}
      {#if selected && turnable(selected) && selected.movable && visible[selected.layer]}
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
          title="Turn: drag (snaps to 15 degrees and to the street; Shift turns freely)"
          aria-label="Turn"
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
    {#if error}<ErrorBox {error} onDismiss={() => (error = null)} />{/if}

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
          {#if turnable(selected) && selected.movable}
            <dt>{isService(selected) ? "Door faces" : "Faces"}</dt>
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
                  aria-label="Heading in degrees"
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
          {#if isHouse(selected)}
            {@const h = houseOf(selected)}
            {#if typeof h.price === "number" && !h.starter}
              <dt>Price</dt>
              <dd>${h.price.toLocaleString("en-US")}</dd>
            {/if}
            {#if h.place_words}
              <dt>Room</dt>
              <dd>
                {h.place_words}{#if h.place_reason}<span class="hint small">
                    ({h.place_reason})</span
                  >{/if}
              </dd>
            {/if}
            <dt>Garage</dt>
            <dd>
              {h.garage?.words ?? ""}
              {#if h.garage?.reason && h.garage?.kind !== "tagged" && h.garage?.kind !== "outbuilding"}
                <span class="hint small">{h.garage.reason}</span>
              {/if}
            </dd>
          {:else if isService(selected)}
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
          {:else if isPickup(selected)}
            <dt>Pickup</dt>
            <dd>
              {text(selected.data.kind_label)}
              {#if selected.data.variant}({text(selected.data.variant)}){/if}
            </dd>
            {#if selected.data.site_type}
              <dt>Site</dt>
              <dd>{text(selected.data.site_type).replaceAll("_", " ")}</dd>
              <dt>Difficulty</dt>
              <dd>{text(selected.data.difficulty)} of 5</dd>
              <dt>Reached</dt>
              <dd>{text(selected.data.access).replaceAll("_", " ")}</dd>
              <dt>Height</dt>
              <dd>{text(selected.data.surface).replaceAll("_", " ")}</dd>
              <dt>Score</dt>
              <dd>{text(selected.data.score)}</dd>
              {#if selected.data.district_name}
                <dt>Zone</dt>
                <dd>{text(selected.data.district_name)}</dd>
              {/if}
            {/if}
            <dt>Picked by</dt>
            <dd>{text(selected.data.origin)}</dd>
          {:else if selected.layer === PIN_LAYER}
            <dt>From</dt>
            <dd>
              {selected.data.origin === "recipe"
                ? "the map's recipe file (changes go to the override log)"
                : "pinned on this map"}
            </dd>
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
        {#if (isService(selected) || isPickup(selected)) && reasons(selected).length}
          <ul class="reasons">
            {#each reasons(selected) as reason, i (i)}<li>{reason}</li>{/each}
          </ul>
        {/if}
        {#if selected.layer === "findings" && selected.data.statement}
          <p class="statement">{text(selected.data.statement)}</p>
        {/if}
        <p class="mono small id">{selected.id}</p>
        {#if selected.layer === PIN_LAYER && selected.edit}
          {@const pin = selected}
          <form class="pin-form" onsubmit={(e) => renamePin(e, pin)}>
            <label>
              Name
              <input
                bind:value={renameInput}
                maxlength="60"
                aria-label="Pin name"
                disabled={busy}
                oninput={async () =>
                  (renameCheck = await checkName(renameInput, pin.edit?.target ?? null))}
              />
            </label>
            <button
              type="submit"
              disabled={busy ||
                !renameInput.trim() ||
                renameInput.trim() === pin.data.name ||
                renameCheck?.ok === false}
            >
              Rename
            </button>
          </form>
          {#if renameCheck && !renameCheck.ok && renameInput.trim() !== pin.data.name}
            <p class="hint small problem">
              {renameCheck.problem}
              <button
                class="linkish"
                onclick={async () => {
                  renameInput = renameCheck?.suggestion ?? "";
                  renameCheck = await checkName(renameInput, pin.edit?.target ?? null);
                }}
              >
                Use "{renameCheck.suggestion}"
              </button>
            </p>
          {/if}
          <div class="actions">
            <button
              disabled={busy}
              onclick={() => {
                pinMode = pinMode === "move" ? null : "move";
                if (pinMode) viewport?.scrollIntoView({ block: "nearest" });
              }}
            >
              {pinMode === "move" ? "Cancel move" : "Move by click"}
            </button>
            {#if pin.heading_deg !== null}
              <button disabled={busy} onclick={() => clearFacing(pin)}>No facing</button>
            {/if}
            <button disabled={busy} onclick={() => reset(pin)}>Remove pin</button>
          </div>
          <p class="hint small">
            Drag the marker to move it. Drag the round handle to set the way the player faces on
            arriving (optional; snaps to 15 degrees, Shift turns freely). In game the teleport keys
            (F7 next, F6 previous) reach it after the next build.
          </p>
        {:else if isHouse(selected) && selected.edit}
          {@const house = selected}
          {@const h = houseOf(selected)}
          {#if h.garage?.pad_warning}
            <p class="hint small problem">{h.garage.pad_warning}</p>
          {/if}
          <div class="actions">
            {#if h.in_next_build}
              {#if house.kind !== "starter_house"}
                <button class="primary" disabled={busy} onclick={() => makeStarter(house)}>
                  Make this the starter
                </button>
              {:else if h.starter_wanted}
                <button disabled={busy} onclick={() => toolStarter(house)}>
                  Let the tool choose the starter
                </button>
              {/if}
              <label class="garage-choice">
                Garage
                <select
                  value={h.garage?.choice ?? "auto"}
                  disabled={busy}
                  aria-label="Garage of this house"
                  onchange={(e) => setGarage(house, (e.currentTarget as HTMLSelectElement).value)}
                >
                  {#each GARAGE_CHOICES as [value, words] (value)}
                    <option {value}>{words}</option>
                  {/each}
                </select>
              </label>
              <button disabled={busy} onclick={() => removeHouse(house)}>
                {h.user_added ? "Remove this house" : "Not a safe house"}
              </button>
            {:else if !h.user_added}
              <button disabled={busy} onclick={() => restoreHouse(house)}>Bring it back</button>
            {/if}
          </div>
          <p class="hint small">
            The starter is the house you own and wake up at in a new game. Drag the marker
            onto another building to move the house. "Best the lot allows" means a mapped
            garage or shed, else a garage built onto or beside a detached house, else the
            open pad. {NEXT_BUILD}
          </p>
        {:else if editable(selected)}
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
              Drag the marker to move this spot{#if turnable(selected)}; drag the round
                handle to turn it (snaps to 15 degrees and to the street; hold Shift to turn
                freely){/if}. {NEXT_BUILD}
            </p>
          {/if}
        {/if}
      </section>
    {/if}

    <section class="houses">
      <h3>Safe houses</h3>
      <p class="hint small">
        Houses the player can buy, save in and keep cars at. The starter (green) is owned
        from the start.
      </p>
      <button class:primary={!houseMode} disabled={busy} onclick={startHouse}>
        {houseMode ? "Cancel" : "Add a safe house"}
      </button>
      {#if houseMode}
        <p class="hint small">Click the building that should be a safe house.</p>
      {/if}
      {#if houseMarkers.length > 0}
        <ul class="pin-list">
          {#each houseMarkers as house (house.id)}
            <li>
              <button
                class="row"
                class:selected={house.id === selectedId}
                onclick={() => focus(house)}
              >
                <span class="swatch safe_houses kind-{house.kind}"></span>
                <span class="row-label">{house.label}</span>
              </button>
            </li>
          {/each}
        </ul>
      {:else}
        <p class="hint small">
          {layers.find((l) => l.id === HOUSE_LAYER)?.note || "No safe houses yet."}
        </p>
      {/if}
      <p class="hint small">{NEXT_BUILD}</p>
    </section>

    <section class="pins">
      <h3>Pinned places</h3>
      <p class="hint small">Your own teleport spots on this map.</p>
      <button class:primary={pinMode !== "pick"} disabled={busy} onclick={startPin}>
        {pinMode === "pick" ? "Cancel" : "Pin this spot"}
      </button>
      {#if pinMode === "pick"}
        <p class="hint small">Click the map where the pin goes.</p>
      {:else if pinMode === "move"}
        <p class="hint small">Click the map where the selected pin goes.</p>
      {/if}
      {#if pendingPin}
        <form class="pin-form" onsubmit={savePin}>
          <label>
            Name the pin
            <input
              bind:this={pinInput}
              bind:value={pinName}
              maxlength="60"
              placeholder="for example old_mill"
              aria-label="New pin name"
              oninput={async () => (pinCheck = await checkName(pinName, null))}
            />
          </label>
          <div class="actions">
            <button
              class="primary"
              type="submit"
              disabled={busy || !pinName.trim() || pinCheck?.ok === false}
            >
              Pin
            </button>
            <button type="button" onclick={() => (pendingPin = null)}>Cancel</button>
          </div>
        </form>
        {#if pinCheck && !pinCheck.ok}
          <p class="hint small problem">
            {pinCheck.problem}
            <button
              class="linkish"
              onclick={async () => {
                pinName = pinCheck?.suggestion ?? "";
                pinCheck = await checkName(pinName, null);
              }}
            >
              Use "{pinCheck.suggestion}"
            </button>
          </p>
        {/if}
        <p class="hint small">
          At x {metres(pendingPin.x)}, y {metres(pendingPin.y)}. Small letters a to z, digits and _
          (the game's teleport list reads it as one word). A facing can be set after.
        </p>
      {/if}
      {#if pinMarkers.length > 0}
        <ul class="pin-list">
          {#each pinMarkers as pin (pin.id)}
            <li>
              <button class="row" class:selected={pin.id === selectedId} onclick={() => focus(pin)}>
                <span class="swatch pinned_places"></span>
                <span class="row-label">{pin.data.name}</span>
                <span class="row-state">
                  {pin.heading_deg === null ? "" : `${Math.round(pin.heading_deg)} deg`}
                </span>
              </button>
              <button class="small-btn" disabled={busy} onclick={() => focus(pin)}>Rename</button>
              <button
                class="small-btn"
                title="Remove the pin"
                disabled={busy}
                onclick={() => reset(pin)}
              >
                Delete
              </button>
            </li>
          {/each}
        </ul>
      {/if}
    </section>

    <section class="add">
      <h3>Add spot</h3>
      <div class="add-row">
        <select bind:value={addLayer} onchange={onAddLayer} aria-label="Layer to add to">
          <option value="pickup">Pickup</option>
          <option value="service">Service</option>
        </select>
        <select bind:value={addKind} aria-label="Kind to add">
          {#each addKinds[addLayer] as k (k.id)}
            <option value={k.id}>{k.label}</option>
          {/each}
        </select>
      </div>
      <button
        class:primary={!placing}
        disabled={busy || !addKind}
        onclick={() => (placing = !placing)}
      >
        {placing ? "Cancel" : "Place on the map"}
      </button>
      {#if placing}<p class="hint small">Click the map where the spot goes.</p>{/if}
    </section>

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
              <span class="swatch {marker.layer} {family(marker)} state-{marker.state}"></span>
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
  .door.service_candidates,
  .door.pickup_candidates {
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
  .viewport.placing {
    cursor: crosshair;
  }
  /* While placing, a click anywhere places, also on top of another marker. */
  .viewport.placing .marker,
  .viewport.placing .handle {
    pointer-events: none;
  }
  .add-row {
    display: flex;
    gap: 6px;
    margin-bottom: 6px;
  }
  .add-row select {
    min-width: 0;
    flex: 1;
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
  /* Pickups: colour by family; candidates small and pale like service candidates. */
  .pickup_picks,
  .fam-pickup {
    background: #4fc3e8;
  }
  .fam-collectible {
    background: #f5d547;
  }
  .fam-stunt_jump {
    background: #ff7a45;
  }
  .fam-vehicle {
    background: #b58cff;
  }
  .pickup_candidates {
    background: #c9ced6;
  }
  .marker.pickup_picks {
    width: 12px;
    height: 12px;
    margin: -6px 0 0 -6px;
    border-width: 2px;
    border-radius: 3px;
  }
  .marker.pickup_candidates {
    width: 9px;
    height: 9px;
    margin: -4.5px 0 0 -4.5px;
    border-width: 1.5px;
    border-radius: 2px;
    box-shadow: none;
    opacity: 0.8;
  }
  /* Picked spots and places draw above the many candidates and findings. */
  .marker.pickup_picks,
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
  .pinned_places {
    background: #7ee081;
  }
  /* Safe houses: a house shape in gold, the starter in green, above other markers. */
  .safe_houses {
    background: #ffb020;
  }
  .safe_houses.kind-starter_house {
    background: #3fd27a;
  }
  .marker.safe_houses {
    z-index: 2;
    width: 18px;
    height: 18px;
    margin: -9px 0 0 -9px;
    border-radius: 3px 3px 2px 2px;
    clip-path: polygon(50% 0, 100% 45%, 100% 100%, 0 100%, 0 45%);
  }
  .marker.safe_houses.selected {
    width: 26px;
    height: 26px;
    margin: -13px 0 0 -13px;
  }
  .house-tag {
    position: absolute;
    z-index: 2;
    padding: 0 4px;
    border-radius: 3px;
    background: rgb(0 0 0 / 0.65);
    color: #ffd27a;
    font-size: 11px;
    white-space: nowrap;
    pointer-events: none;
  }
  .house-tag.starter {
    color: #8ff0b4;
  }
  .garage-choice {
    display: flex;
    flex: 1 1 100%;
    flex-direction: column;
    gap: 2px;
    font-size: 12px;
    color: var(--muted);
  }
  .marker.pinned_places {
    z-index: 1;
    border-radius: 50% 50% 50% 0;
  }
  .marker.pinned_places.pending {
    z-index: 4;
    width: 22px;
    height: 22px;
    margin: -11px 0 0 -11px;
    pointer-events: none;
    outline: 2px dashed #fff;
    outline-offset: 2px;
  }
  .pin-form {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 6px;
  }
  .pin-form label {
    display: flex;
    flex: 1 1 160px;
    flex-direction: column;
    gap: 2px;
    font-size: 12px;
    color: var(--muted);
  }
  .pin-list {
    display: flex;
    flex-direction: column;
    gap: 4px;
    margin: 8px 0 0;
    padding: 0;
    list-style: none;
  }
  .pin-list li {
    display: flex;
    gap: 4px;
    align-items: center;
  }
  .pin-list .row {
    flex: 1;
    min-width: 0;
  }
  .pin-list .row-state {
    white-space: nowrap;
  }
  .small-btn {
    padding: 2px 8px;
    font-size: 12px;
  }
  .problem {
    color: var(--accent);
  }
  .linkish {
    padding: 0 4px;
    border: 0;
    background: none;
    color: var(--ring);
    text-decoration: underline;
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
