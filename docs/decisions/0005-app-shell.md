# 0005: App shell, engine start-up and the dev basemap

Date: 2026-11-23. Status: accepted for development; two items below are placeholders.

## Decision

- `app/` is the stock Tauri 2 + SvelteKit (static adapter, SPA mode) + TypeScript
  template, with Svelte 5 and MapLibre GL JS 6.
- The Rust shell does three things only: start the engine, hand the UI its WebSocket
  address (command `engine_endpoint`, polled until ready), and stop it on exit. It uses
  `std::process` directly, so no shell plugin and no extra capability is needed.
- The shell generates a random token per launch and passes it to the engine in
  `SAEARTH_RPC_TOKEN`; the UI receives it inside the WebSocket URL.
- **Dev mode:** the shell runs `<SAEARTH_PYTHON> -m saearth serve --exit-with-parent`.
  `tools/dev.py app dev` sets `SAEARTH_PYTHON` to the project virtual environment.
- **Browser mode** (`tools/dev.py app web`): no shell. The task runner starts the
  engine on port 8765 without a token and passes `VITE_ENGINE_URL` to Vite. This is for
  UI work and automated browser checks only.
- The outline drawn on the map (box, 750 m grid, ring) is computed by the engine
  function `area_overlay`, so the UI has no coordinate maths of its own.

## Placeholders, not decisions

1. **Release sidecar.** A release build expects the PyInstaller-built engine as
   `saearth` next to the app executable (Tauri `externalBin`). The PyInstaller build and
   the `externalBin` entry are not set up yet: adding the entry before the binary
   exists breaks `tauri dev`. To do before the first packaged build.
2. **Basemap.** The provider for the released app is open question 4 in the handoff.
   Development uses the public OpenStreetMap raster tiles, which are acceptable for
   light dev use but not for a shipped app. `VITE_BASEMAP_STYLE_URL` swaps in any
   MapLibre style; `VITE_BASEMAP=none` turns the basemap off.
3. **Ring shape.** The overlay draws the ring's outer edge as a square reaching
   `ring_km` from the centre, matching square ring tiles. Confirm against the design
   doc when the ring stage is written.
4. The content security policy is still the template default (`null`). Tighten it
   once the basemap source is fixed.

## Not verified yet

The Rust shell has not been compiled: Rust was not installed on the dev machine when
this was written. The UI, the engine and their connection were verified in browser
mode.
