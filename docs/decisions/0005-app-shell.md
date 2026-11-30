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
2. **Basemap.** Settled by decision 0008 (2026-11-24): the shipped app draws it from
   our own fetched data, never the public OpenStreetMap tile server. Not built yet:
   the app still uses those raster tiles, which are acceptable for light dev use but
   not for a shipped app (`docs/PLAN.md`). `VITE_BASEMAP_STYLE_URL` swaps in any
   MapLibre style; `VITE_BASEMAP=none` turns the basemap off.
3. **Library layout.** The design doc describes the Library as a grid of map cards
   (thumbnail, rating, last build) and a New Map wizard with place search and a
   draggable box. The current screen is a plain list with a form; it is a stand-in
   until thumbnails and site analysis exist.
4. The content security policy is still the template default (`null`). Tighten it
   once the basemap source is fixed.

## Ring shape (confirmed against the design doc, 2026-11-24)

The overlay draws the ring's outer edge as a square reaching `ring_km` from the
centre. The design doc's example confirms the ring is square: 2 km tiles from 3 to
9 km and 6 km tiles from 9 to 27 km give 72 tiles per band, which is exactly a square
annulus ((18^2 - 6^2) / 4 and (54^2 - 18^2) / 36). Note for the ring stage: those
bands only tile evenly when the reach is 9 or 27 km, so a recipe's `ring_km` (15, 25,
30 in the golden recipes) will need a rule for how it maps onto tile bands.

## Verified (2026-11-24, Windows, Rust 1.100)

- The Rust shell compiles without warnings and `python tools/dev.py app dev` opens
  the app window.
- The shell started the engine as a child process, and the UI held an open WebSocket
  connection to it, which means the per-launch token was accepted.
- Killing the app process made the engine exit on its own within a few seconds.

Not checked yet: a release build (`tauri build`), which waits on the PyInstaller
sidecar, and anything on Linux.
