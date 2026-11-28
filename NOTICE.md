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
| Overture Maps | Building footprints and places; more themes read but not yet the main source | Per theme: ODbL for OpenStreetMap-derived themes, CDLA Permissive 2.0 and others for places | decision 0014 |
| Copernicus DEM GLO-30 | Terrain elevation | The provider's licence for the Copernicus DEM; not yet reviewed in a decision note | open, to do before a public release |
| ESA WorldCover 10 m 2021 | Woods and farmland where the map data has no area | CC BY 4.0; (c) ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium | decision 0015 |

## Add-ons the app can download into the user's game copy

Each comes from its own author's release, is checked against a recorded checksum, and
is installed only into the separate game copy, never into the original game folder.
This project does not redistribute them. See decisions 0011 and 0016 and the Setup
screen for the list, which includes ModLoader and SilentPatch (MIT).

## Reference material

The gta-reversed project was read as documentation of the game's behaviour. No code
from it, or from any GPL project, is included.
