# Spikes

| File | Question | Answer |
|---|---|---|
| `01-scenic-ring.md` | Does scenery outside the world box render? | Yes, when its bounds touch the box; about 20 km reach |
| `02-empty-world.md` | Can the stock map be removed and replaced? | Yes; recipe recorded |
| `03-real-terrain.md` | Does real terrain run in game? | Yes; needs a slim base archive; one corner tile unexplained |
| `04-generated-paths.md` | Do generated path files make traffic drive? | Yes |
| `05-water.md` | Can rivers and lakes be real water? | Yes, inside the stock water limits |
| `06-buildings.md` | Extruded buildings on terrain | Works; data coverage and looks are the limits |
| `07-props.md` | Stock trees and street furniture placed by rule | Works; trees vanish at 150 m |
| `08-traffic-lights.md` | Traffic lights in the path files, phases matched to the light models | Works; cars queue on red, go on green |
| `09-surfaces-and-tree-lods.md` | Ground surface ids for grass scatter; trees seen from far away | Works with a plugin fix; grass yes, procedural trees not seen; crowns in stand-ins |
| `10-drivable-roads.md` | Roads you can drive on and off; close roads; lanes the game's width; floating pieces | Roads draped on the terrain (edges > 30 cm proud 11.4% to 0.3%); lanes are 5.4 m apart in the exe, roads widened to 8.2 m; floating pieces were canopies, now on posts |
| `11-play-testing-aids.md` | Teleport and report keys; locked-city stars, respawn, stock restricted zones | Keys work through test commands; no stars with stat 181 = 4; wasted and busted respawn (+12 h); no stars or SAMs in the stock military zones |
| `12-zones-parked-airfield.md` | Zones and place names; parked vehicles; the airfield as ground; lights without a lamp | Names show, whole map is the town, no stock name left; parked vehicles everywhere, made by the script (a text IPL loses them on a second new game); runway flat and drivable; every lit approach has a light |
| `13-invisible-walls.md` | The owner's 58 reports: invisible walls, the map edge, bumpy roads, seams | Walls were zero-area road collision faces, each an endless north-south plane across its tile; the writer drops them (none left in game); the edge drops you into an invisible sea; seam lines fixed by padding collision boxes |
| `14-bridges-and-findings.md` | The highway "bridge" that was a jank intersection; every bridge; a "needs a look" list (no game) | Decks were straight lines between graded ends, 0.3 to 2.8 m over the roads beneath (-0.24 m at the owner's spot); now raised on ramps to 5 m headroom (36 crossings), railways loaded and counted as beneath; 189 findings with stable ids, review and fixes through the override log, over CLI and MCP |
| `15-overture-buildings.md` | Overture buildings for a box: cost, coverage, cleaning, budget (no game) | 6.7 MB for the Lock Haven core with pyarrow range reads; 5558 buildings instead of 1287 (the missing neighbourhoods are Microsoft footprints); no mapped heights, Microsoft heights low; every tile far inside the limits |
| `16-textures-and-radar.md` | Ground and road textures from the user's install; distant stand-ins and see-through hills; radar and pause map | Ground split by look with tinted vertex colours, roads with US markings composed at build time, car parks draped; see-through hills were stand-ins thrown out of a full 50 MB streaming memory (plugin now 256 MB and keeps them); HUD radar and pause map drawn from our layers |
| `17-railway.md` | Trains on a generated railway: track files, open ends, train types and speed, the drawn track, level crossings, player-driven trains | Random trains run on our track with no script (ModLoader takes `data/paths/tracks*.dat`); every track is a loop, so open lines are written there-and-back; freight-only and a speed cap work through the plugin; the track drawn from stock textures, barriers lower and traffic waits; the game's generator stalled on the full map until the plugin kept the train models loaded |
| `18-facades.md` | Textured buildings from stock pieces; classes from land use; porches, chimneys, parapets, steeples; stock models as stand-ins | Walls in whole bays and storeys from stock sheets and composed windows, doors and shopfronts, roofs by shape and class, all from a regional preset (names only); untyped footprints follow the land use around them; two churches are a stock country church; 3.5 times the building triangles, frame rate the same within run-to-run noise (downtown sweep 78-80 fps) |
| `19-hillside-roads.md` | Why are hillside roads bumpy and tilted, and how to make them drivable; a detector for it | The drape followed the 12.5 m grid where it could not hold the road's bed (roads stacked on hillsides, rail regrade, settle); roads now level on their smoothed profile with grass verges, ribbons densified where the grade turns, grade change limited, overlapping carriageways aligned; ride detector and `rough_road` findings; cross-fall over 5% from 3.0% to 0.06% of stations, in-game roll at report 5 from 17.9 to 2.3 degrees; follow-up: crossing arms freed by any car touch (no object.dat entry, uproot 0), held fixed by the plugin; banks between side-by-side roads; verges in the ground's look |
| `rwfury-audit.md` | What does the rwfury library really read and write? | See file; path files now use our own codec |
| `research-ring-and-shops.md` | Early research for spikes 1 and 3 | Partly superseded by the spikes above |

Not run yet from the handoff's list: spike 3 (stock shop scripts behind new doors) and
the kit-bashed building half of spike 5.

One write-up per phase 0 spike, with what was tried, what was seen in game, and what it means for the design. See `docs/HANDOFF.md` section 7 for the list.

## Harness check (2026-11-23)

Not a spike, just proof that the tooling for spikes works on the first dev machine:

- Work copy created from the install with `workcopy create`; ModLoader v0.3.10 added.
  ModLoader's log reports `Game version: GTA SA 1.0 US`.
- An empty spike folder installed with `workcopy spike hello` was picked up by
  ModLoader and the game launched from the work copy.
- The plugin stub (`saearth.asi`, built against plugin-sdk 15f15b6 with MSVC 14.50,
  x86) was loaded by the ASI loader and wrote `plugin loaded, version 0.0.1` to
  `saearth-runtime.log`. The second line, written when a game is started, has not
  been checked yet: that needs someone to start a new game from the menu.
