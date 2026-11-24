<script lang="ts">
  // 2D view of one map area: the 6 x 6 km box, the 750 m path grid and the scenic
  // ring. The geometry comes from the engine (area_overlay); this only draws it.
  import "maplibre-gl/dist/maplibre-gl.css";
  import {
    AttributionControl,
    LngLatBounds,
    Map as MapLibreMap,
    NavigationControl,
    ScaleControl,
    setWorkerUrl,
    type FilterSpecification,
    type GeoJSONSource,
  } from "maplibre-gl";
  import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
  import { onMount } from "svelte";
  import { basemapStyle } from "./basemap";
  import type { AreaOverlay } from "./types";

  type Fit = "box" | "ring";

  interface Props {
    overlay: AreaOverlay | null;
    // Called with the clicked point when picking is on.
    onPick?: ((lat: number, lon: number) => void) | null;
  }

  let { overlay, onPick = null }: Props = $props();

  const EMPTY: AreaOverlay = { type: "FeatureCollection", features: [] };
  const ACCENT = "#f2a33a";
  const RING = "#6fb3d9";

  let container: HTMLDivElement;
  let map: MapLibreMap | null = null;
  let ready = $state(false);
  let fit = $state<Fit>("box");
  let hasRing = $derived(overlay?.features.some((f) => f.properties?.kind === "ring") ?? false);

  function bounds(kind: string): LngLatBounds | null {
    const feature = overlay?.features.find((f) => f.properties?.kind === kind);
    if (!feature || feature.geometry.type !== "Polygon") return null;
    const result = new LngLatBounds();
    for (const [lon, lat] of feature.geometry.coordinates[0]) result.extend([lon, lat]);
    return result;
  }

  function applyFit(animate: boolean) {
    const target = (fit === "ring" ? bounds("ring") : null) ?? bounds("limit");
    if (map && target) map.fitBounds(target, { padding: 48, animate, duration: 500 });
  }

  onMount(() => {
    setWorkerUrl(workerUrl);
    const created = new MapLibreMap({
      container,
      style: basemapStyle(),
      center: [-98, 39],
      zoom: 3,
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
    });
    created.touchZoomRotate.disableRotation();
    created.addControl(new NavigationControl({ showCompass: false }), "top-right");
    created.addControl(new ScaleControl({ unit: "metric" }), "bottom-left");
    created.addControl(new AttributionControl({ compact: true }), "bottom-right");
    created.on("load", () => {
      created.addSource("area", { type: "geojson", data: EMPTY });
      const kind = (name: string): FilterSpecification => ["==", ["get", "kind"], name];
      created.addLayer({
        id: "ring-fill",
        type: "fill",
        source: "area",
        filter: kind("ring"),
        paint: { "fill-color": RING, "fill-opacity": 0.06 },
      });
      created.addLayer({
        id: "ring-line",
        type: "line",
        source: "area",
        filter: kind("ring"),
        paint: { "line-color": RING, "line-width": 1.5, "line-dasharray": [4, 3] },
      });
      created.addLayer({
        id: "grid",
        type: "line",
        source: "area",
        filter: kind("grid"),
        paint: { "line-color": ACCENT, "line-width": 1, "line-opacity": 0.55 },
      });
      created.addLayer({
        id: "limit",
        type: "line",
        source: "area",
        filter: kind("limit"),
        paint: { "line-color": ACCENT, "line-width": 1, "line-dasharray": [2, 2] },
      });
      created.addLayer({
        id: "core-fill",
        type: "fill",
        source: "area",
        filter: kind("core"),
        paint: { "fill-color": ACCENT, "fill-opacity": 0.08 },
      });
      created.addLayer({
        id: "core-line",
        type: "line",
        source: "area",
        filter: kind("core"),
        paint: { "line-color": ACCENT, "line-width": 2.5 },
      });
      ready = true;
    });
    created.on("click", (event) => onPick?.(event.lngLat.lat, event.lngLat.lng));
    map = created;
    return () => {
      map = null;
      created.remove();
    };
  });

  let fittedOnce = false;
  $effect(() => {
    const data = overlay ?? EMPTY;
    if (!ready || !map) return;
    (map.getSource("area") as GeoJSONSource).setData(data);
    applyFit(fittedOnce);
    fittedOnce = fittedOnce || data.features.length > 0;
  });

  $effect(() => {
    if (map) map.getCanvas().style.cursor = onPick ? "crosshair" : "";
  });

  function setFit(next: Fit) {
    fit = next;
    applyFit(true);
  }
</script>

<div class="frame">
  <div class="map" bind:this={container}></div>
  <div class="fit" role="group" aria-label="Zoom to">
    <button class:active={fit === "box"} onclick={() => setFit("box")}>Box</button>
    <button class:active={fit === "ring"} disabled={!hasRing} onclick={() => setFit("ring")}>
      Ring
    </button>
  </div>
  <ul class="legend">
    <li><span class="swatch core"></span>Playable box</li>
    <li><span class="swatch grid"></span>750 m path cells</li>
    <li><span class="swatch ring"></span>Scenic ring</li>
  </ul>
</div>

<style>
  .frame {
    position: relative;
    height: 100%;
    min-height: 0;
  }
  .map {
    position: absolute;
    inset: 0;
  }
  .fit {
    position: absolute;
    top: 10px;
    left: 10px;
    display: flex;
    border: 1px solid var(--line);
    border-radius: 6px;
    overflow: hidden;
  }
  .fit button {
    border: 0;
    border-radius: 0;
    padding: 5px 12px;
    background: var(--panel);
    color: var(--muted);
  }
  .fit button.active {
    background: var(--accent);
    color: #1b1f24;
  }
  .legend {
    position: absolute;
    left: 10px;
    bottom: 40px;
    margin: 0;
    padding: 8px 10px;
    list-style: none;
    background: color-mix(in srgb, var(--panel) 88%, transparent);
    border: 1px solid var(--line);
    border-radius: 6px;
    font-size: 12px;
    color: var(--muted);
  }
  .legend li {
    display: flex;
    align-items: center;
    gap: 8px;
    line-height: 1.7;
  }
  .swatch {
    width: 18px;
    height: 0;
    border-top: 2px solid var(--accent);
  }
  .swatch.grid {
    border-top-width: 1px;
    opacity: 0.6;
  }
  .swatch.ring {
    border-top: 2px dashed var(--ring);
  }
</style>
