# Notices

SAndbox Earth's own code is MIT licensed (`LICENSE`). This file lists what else is in
the repository, what the tool downloads on the user's computer, and what it never
contains. The exact credit lines the app shows come from the engine function
`data_credits`; the licence reviews are the decision notes named below.

## Not included

- No game files: no models, textures, scripts, text, executables or archives of the
  game. Maps are built from the user's own install at build time and are not to be
  redistributed.
- No brand marks or logos. Business names on signs are text taken from open map data at
  build time.

## Bundled in the repository

| What | Licence | Where |
|---|---|---|
| Noto Sans fonts (Latin, Arabic, Devanagari, Hebrew, Thai), used to draw name signs | SIL Open Font License 1.1 | `data/fonts/`, with `OFL.txt` and sources in its README |
| Koeppen-Geiger climate classification grid and legend (Beck et al. 2023), used to pick a place's default weather and biome | CC BY 4.0 | `data/weather/`, decision 0012 |

## Downloaded on the user's computer at build time

Nothing here is redistributed by this project. Each source is fetched by the app, with
the user's consent, and cached in the user's library.

| Source | Used for | Licence | Review |
|---|---|---|---|
| OpenStreetMap, through the public Overpass service | Roads, water, land use, places, street furniture | Open Database License (ODbL) 1.0; (c) OpenStreetMap contributors | decisions 0008, 0013 |
| Overture Maps | For maps made since version 0.7: roads, railways, water, land use and place names (converted back to their OpenStreetMap form and ids), and for every map building footprints and business places | Per theme: ODbL for the OpenStreetMap-derived themes, CDLA Permissive 2.0 and others for places and buildings | decision 0014, docs/spikes/71 |
| Copernicus DEM GLO-30, read from the provider's public bucket on AWS Open Data | Terrain elevation | The provider's readme (read 2026-11-29) says: "GLO-30 Public and GLO-90 are available on a free basis for the general public under the terms and conditions of the Licence" it links to. The app shows the credit that licence asks for: Copernicus DEM, (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved | The full licence text was not re-read for this release and has no decision note yet |
| ESA WorldCover 10 m 2021 | Woods and farmland where the map data has no area | CC BY 4.0; (c) ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium | decision 0015 |

## In the Windows application (the release zip)

Built by `tools/package.py`; `docs/release.md` describes the folder.

| What | Licence | Where |
|---|---|---|
| The Python runtime and the Python packages the engine uses (NumPy, PyArrow, pyproj, rasterio with the GDAL and PROJ libraries inside its package, pydantic, the MCP SDK, websockets, rwfury, uharfbuzz, anyascii and what they depend on) | Each its own: MIT, BSD, Apache 2.0, PSF, MPL 2.0; none is GPL | `engine/_internal/`; every licence text is in `THIRD-PARTY-LICENSES.txt`, written from the build environment |
| `saearth_native`, the engine's compiled texture encoder (`engine/native`, MIT), and the Rust crates it links: pyo3, pyo3-ffi, rayon, rayon-core, crossbeam-deque, crossbeam-epoch, crossbeam-utils, either, libc, once_cell, portable-atomic, target-lexicon | MIT or Apache 2.0 (portable-atomic: Apache 2.0 or MIT; target-lexicon: Apache 2.0 with the LLVM exception); the exact list is `engine/native/Cargo.lock`, and `THIRD-PARTY-LICENSES.txt` names each crate and its licence | `engine/_internal/saearth_native` |
| The PyInstaller bootloader that starts the engine | GPL 2.0 or later with an exception that allows distributing it with any program | `engine/saearth.exe` |
| The app shell: Tauri 2 and the Rust crates it is built from | MIT or Apache 2.0, a few others of the same kind; the exact list is `app/src-tauri/Cargo.lock` | `SAndbox Earth.exe` |
| The app's screens: Svelte and SvelteKit (MIT), MapLibre GL JS (BSD 3-Clause), the Tauri JavaScript API (MIT or Apache 2.0) | as named | inside `SAndbox Earth.exe` |
| plugin-sdk, the library the runtime plugin is built against | zlib licence | linked into `engine/saearth.asi` |
| The fonts and the climate grid listed above | as above | `data/` |

The Microsoft Edge WebView2 Runtime the app needs is part of Windows or installed by
the user from Microsoft; it is not in the zip.

## Add-ons the app can download into the user's game copy

Each comes from its own author's release, is checked against a recorded checksum, and
is installed only into the separate game copy, never into the original game folder.
This project does not redistribute them. See decisions 0011 and 0016 and the Setup
screen for the list, which includes ModLoader and SilentPatch (MIT).

## Reference material

The gta-reversed project was read as documentation of the game's behaviour. No code
from it, or from any GPL project, is included.
