# Project status

Last updated: 2026-11-24. This is the page to read first. It says what works, what
does not, and where the details are. `docs/HANDOFF.md` is the original plan; where the
two differ, this page and the linked write-ups reflect what was actually found.

## Where things stand

The project is in a viability study. The test case is Lock Haven, PA. The goal of the
study is a finished recreation of that town that proves the tool works, then other
places. Nothing has been announced or released.

Lock Haven currently runs in the stock San Andreas 1.0 US executable, with no limit
adjuster and no Sanny Builder, as:

- real terrain for the 6 x 6 km core from Copernicus elevation data, with collision;
- a scenic ring of real terrain out to 20 km;
- no stock map: the stock exterior is removed and a story-free script written by the
  engine boots the game;
- roads from map data, graded into the terrain, with bridge decks;
- traffic and pedestrians following generated path files;
- the Susquehanna and other water at measured levels, with carved beds;
- 1287 buildings as extruded footprints with pitched roofs where they fit;
- about 7000 stock trees, street lamps, traffic lights and other street furniture;
  traffic stops at the lights on red.
- ground surface types on the terrain collision, so the game scatters grass
  (`--surfaces`, needs the runtime plugin), and tree crowns in the long-range
  stand-ins (`--tree-lods`).

All of it was built and checked through an unattended, muted test harness that starts
the game, takes pictures and reports crashes.

## What exists in the repo

| Area | State |
|---|---|
| Engine core (`saearth`): recipe, library, stable IDs, override log, coordinates | Done, tested |
| Front doors: CLI, JSON-RPC, MCP (library tools only) | Done, tested |
| Desktop app shell with Library screen | Runs; a stand-in for the designed UI |
| Writers: DFF, COL, IMG, TXD, IDE, IPL, gta.dat, water.dat, minimal main.scm, path files | Done, tested; several proven in game |
| Fetch stages: elevation (Copernicus), roads, water, buildings (OpenStreetMap) | Done; the OpenStreetMap ones are for development only |
| Generate stages: height grid, roads and grading, path nodes, water, buildings, props | Done, tested, proven in game |
| Stock model catalogue | Built and tested; trees and street furniture are placed from it |
| Runtime plugin: crash logging, unattended test mode, pool and frame-rate logging | Works on the dev machine |
| Map assembly | **Still in spike scripts** (`tools/spikes/`), not in the engine's build stage |

## Not built yet

- Moving map assembly out of `tools/spikes/realterrain.py` into the engine, with the
  override log replayed, preflight checks and proper errors.
- Facade and ground textures; everything is vertex colour today.
- Zones, place names, population types, radar tiles, timecyc presets.
- Shops and interiors (spike 3 has not been run), missions, gang territory.
- Editor, previews, suitability report.
- The switch from Overpass to Overture and our own tag files (decision 0008).
- Linux has not been tried at all. CI has never run (nothing is pushed).

## Findings that changed the plan

Details and evidence are in the linked documents.

- **Scenery outside the world box renders without a limit adjuster** when an object's
  bounds touch the box. Practical reach is about 20 km. (`spikes/01-scenic-ring.md`)
- **A mod's gta.dat and water.dat replace the stock files** under ModLoader; they are
  not merged. (`spikes/01`, `spikes/05-water.md`)
- **The stock game's store of object definitions is already full.** A map needs a slim
  replacement gta3.img without the stock exterior, built locally from the user's own
  archive. (`spikes/02-empty-world.md`, `spikes/03-real-terrain.md`)
- **Long-range objects must not carry collision**, ordinary tiles keep a draw distance
  of 299, and every placed object needs a collision entry. (`spikes/03`)
- **Path files can be generated from a road graph**; nobody appears to have done this
  before. The third-party library reads one field of these files from the wrong
  place, so the engine uses its own codec. (`spikes/04-generated-paths.md`,
  `research/path-nodes-format.md`)
- **Stock buildings are mostly one-off pieces.** Generated buildings are the main
  route for houses and downtown; stock models suit props, outbuildings and industry.
  (`research/stock-catalog-survey.md`)
- **pydelatin now ships Windows wheels**, so the fallback the handoff asked about is
  not needed. (`decisions/0003`)

## Known problems

- A long-range stand-in on the north-west corner tile crashes the game; cause unknown.
  The build leaves that one out. (`spikes/03`)
- Fixed cameras above about 600 m photograph only sky. Unexplained.
- Thin bright slivers show at some tile seams.
- Two main roads cross water as causeways because the map data lacks a bridge tag;
  43 buildings overlap a carriageway. These belong on a "needs a look" list that does
  not exist yet.
- The game has no stop-sign model. (`spikes/07-props.md`)
- Ground surfaces scatter grass, but no procedural trees appear in woods; long-range
  tree crowns are stylised pyramids and end with the tile stand-ins at 1500 m.
  (`spikes/09-surfaces-and-tree-lods.md`)
- Cars queue at red lights about 15 m back from the junction centre: the stop node
  sits 16 m out (stock-like) and the game stops cars in the 12 m before the link's
  midpoint. A shorter stop link is untried. (`spikes/08-traffic-lights.md`)
- Fifteen small water pieces were dropped to stay inside the stock water limit.
- Coverage of buildings in OpenStreetMap is thin for Lock Haven, and no building has a
  mapped height.

### Reported by the owner after the first play session (2026-11-24)

- Roads stand above the ground with vertical edges and are hard to drive on and off;
  measured: every edge is at least 9 cm proud, 11% over 30 cm, 5% over 50 cm, worst
  on downhill side-slopes and where two roads at different heights run close together.
- Roads are narrower than the game's lanes, so traffic hangs off the edge
  (`research/road-width-and-markings.md`).
- No respawn point and a 4-star wanted level when heading west past the university
  (stock locked-city rule). Script changes for both are written, not yet run in game.
- Stock restricted zones (Area 69 footprint north of town) not yet tested.
- Floating flat pieces in the university courtyard and near the Jay Street bridge,
  probably bridge decks on short footpath bridges; not yet confirmed.
- Hills turn transparent for a moment where nearby terrain and its distant stand-in
  hand over. Distant tree crowns are plainly triangles.
- Each respawn moves the clock on 12 hours (stock behaviour).

## Decisions made

`docs/decisions/` holds one short file per decision. The ones that shape everything:

- 0006: stock executable; ASI plugins, limit adjusters, CLEO and our own reverse
  engineering are all allowed; the exe is never modified or shipped.
- 0007: users can add their own models and textures.
- 0008: data sources for production; Overpass is a development tool only.

Open questions from the handoff that are now settled: whether a limit adjuster may be
used (yes, when needed); whether Sanny Builder is required for a basic map (no).
Still open: which limit adjuster and when; how shops get their scripts; the final
name; a legal read on the map-data licence before any release.

## Next steps, in order

1. Facade textures and regional roof styles on generated buildings.
2. Zones, place names and population types; radar.
3. Move map assembly into the engine's build stage.
4. A second, different place.

## Deferred ideas

- Make the 6 x 6 km core recommended but optional. The size is the stock game's own
  boundary (path grid, collision streaming, water, radar, zones). Larger worlds need a
  limit adjuster that extends the world bounds; not investigated. Keep the engine's
  own model free of the 6 km assumption so this stays possible.
- Left-hand traffic and narrow streets matter for most places outside North America,
  not only for Cork. A suitability report should warn about them before a build. See
  `research/road-width-and-markings.md`.
- A dense big-city district as a stress test of object, path and draw-distance limits.

## Where to find things

| You want | Read |
|---|---|
| The original plan and rules | `docs/HANDOFF.md`, `CLAUDE.md` |
| How to set up and run | `README.md`, `docs/dev-setup.md`, `plugin/README.md` |
| What each experiment found | `docs/spikes/` |
| Engine limits and prior art | `docs/research/prior-art-and-limits.md` |
| How other projects do roads and buildings | `docs/research/beamng-earth-notes.md`, `docs/research/brick-island-notes.md` |
| Path file format | `docs/research/path-nodes-format.md` |
| What the stock game's models can offer | `docs/research/stock-catalog-survey.md` |
| Data providers, terms and costs | `docs/research/data-sources-for-production.md` |
