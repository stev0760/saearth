# Spike 23: the ground level of the streetscape

Date: 2026-11-26 (unattended, muted harness). Lock Haven test map, stock 1.0 US exe,
runtime plugin rebuilt with a `walk` shot command (nothing else changed in it).

Result: the town now has walks, steps, sidewalks with kerbs, door walks and paved
downtown ground, and the levee is back, all by rule from the map data and the regional
preset, nothing placed by hand. Mapped footways, paths and cycleways are drawn as paved
strips on the ground (65 km); the 64 mapped staircases are stairs on the real slope with
handrails, which the player walked up in game (the campus stair: 16.7 m in 99 risers);
residential, downtown and campus streets have kerbed sidewalks (193 km) whose kerb
stands 0.15 m over the road (stock kerbs measure 0.148 m) and collides; 34 buildings
take their mapped entrance as the door and every drawn door has its door piece where
the door markers are; 2,991 doors have a walk to the street, most with steps down from
the porch or stoop; 19 mapped dykes (11.8 km) are raised as banks. The town sweep lost
about 4 to 5 % of its frame rate (81.9 to 77.8 and 78.3 fps over two runs of the
final builds); the other sweeps did not move.

Evidence words as in the other write-ups: **seen** (a picture or the plugin log of a
run named here), **measured** (offline on the build, the same triangles that ship),
**inferred** (read, not watched).

## The owner's words

"Side streets, parking lots, and pavement areas... downtown to look like downtown.
University campus to look like a campus. Parks to look like parks. Neighborhoods to
look like neighborhoods. All done procedurally for arbitrary locations." After playing:
"it mostly just feels unfinished... sidewalks, concrete between buildings etc." And:
"I'd like to see the doors on structures fixed, add porches, walkways, staircases,
etc." And: "We ARE in fact missing the levee and the trail entirely."

This pass is the ground layer: walks, steps, sidewalks, doors and walks, banks. The
lived-in kit (fences, hedges, driveways, bins, mailboxes), recognisable service
buildings and forests are later passes.

## What the data holds (measured, Lock Haven caches)

| Feature | Count | Notes |
|---|---|---|
| `highway=footway` | 944 ways (2,236 edges after the graph is built) | 976 edges `footway=sidewalk`, 672 `footway=crossing` |
| `highway=path`, `cycleway`, `pedestrian` | 19, 9, 2 | the two pedestrian areas are dropped as plazas by the road clean-up |
| `highway=steps` | 61 ways (65 edges) | 22 climb more than 0.5 m; no `step_count`, `incline` or `handrail` on the tallest |
| `entrance=*` nodes | 179 counted over four caches, **92 distinct nodes** | in the building and road responses |
| `man_made=dyke` | 19 ways, 11.8 km | none has a `height` tag (new fetch, below) |
| `sidewalk=*` on roads | 30 `no`, nothing else | the town maps its sidewalks as separate ways |
| `surface` on walks | 400 concrete, 30 asphalt, 23 paving stones, 2 gravel, 1,893 none | |

## What was built

All new engine code writes world-model layers; the spike script only wires it in.

- `saearth.fetch.banks`: `man_made=dyke|embankment` lines from Overpass, own cache folder
  (`osm/overpass-banks`), the fetch conventions of `fetch.lines` (query text is the
  cache key, one replaceable network function, retry, offline mode). Registered in the
  new-map data plan (`fetch.mapdata.SOURCES`, id `banks`, "Flood banks"), so the app's
  download list shows and fetches it (the app reads the list from the engine; no app
  file changed). Tests: `test_banks_fetch.py`, `test_map_data.py`.
- `saearth.generate.street_style`: the `street` lines of the regional preset (looks,
  walk widths, kinds of street, sidewalk rules per kind and road group, kerb heights,
  join gap, downtown paving, stair sizes and default handrails, door walks, bank
  defaults). The building preset now skips `street` lines as it skips `bridge` lines.
- `saearth.generate._stairs`: stairs on the real ground (profile, flights, collision).
- `saearth.generate.streetscape`: walks, steps, sidewalks, door walks, paving rings and
  the kinds of street; output in the shape of the bridge structures, so the map writer
  draws and collides it the same way.
- `saearth.generate.entrances`: entrance nodes read from the cached road and building
  responses (nothing more fetched), matched to outlines.
- `saearth.generate._doorpoint`: one door rule for the facade's door piece, the door
  markers (`poi_doors`, shops and restart points) and the door walks.
- `saearth.generate.banks`: banks graded into the ground; an override-log hook per bank.
- `Building.entrance`, `RoadEdge.step_count`, `RoadEdge.handrail` (the road parse now
  keeps `step_count` and `handrail*`; the cache is unchanged), `Surface.STAIRS` (stock
  `STAIRSSTONE`, id 161), surfaces: `walk_lines` (no grass under drawn walks).
- Looks (names only, `data/textures/stock-looks.txt`): `walk_concrete` (pavea256),
  `walk_slabs` (pavegrey128), `walk_bricks` (sl_blokpave1), `kerb` (curb_64H), chosen
  from a contact sheet of the user's gta3.img.
- Spike glue `tools/spikes/streetglue.py`; `realterrain.py` flags `--no-streetscape`,
  `--no-banks` (both on by default).
- Plugin: `walk <name> <x> <y> <z> <seconds>` (the player walks to a point with the
  ped's own go-straight task, logging position and ground every 0.5 s).

Tests on synthetic input: `test_streetscape.py` (19), `test_banks.py` (6), the facade
door tests in `test_facades.py`, `test_surfaces.py` (walk lines), `test_banks_fetch.py`.
No writer changed (the new geometry goes through the existing DFF and COL writers and
their round-trip tests). `python tools/dev.py check`: 1140 passed, 10 skipped.

## 1. Walks

Rule: every `footway`, `path`, `cycleway`, `pedestrian` and `bridleway` edge that is not
a bridge or tunnel is a strip of its width (the `width` tag, else the preset:
footway 1.8 m, sidewalk 1.6, path 1.2, cycleway 2.4), sampled every 0.5 m. Samples on a
carriageway (crossings, and mapped sidewalks the game's wider lanes now cover) and in a
generated kerbed sidewalk are left out; a run that stops at a carriageway is carried to
its edge (bisection on the drawn road surface), so walks meet the road edge without a
gap. The strip is clipped at the terrain triangles and laid 6 cm over the ground (the
same draping as car parks), and lifted onto a road verge where one covers the ground.
Look from the `surface` tag (concrete, pavers, asphalt, gravel), else plain concrete.
Where two or more walks meet at a node a round pad fills the corner. Drawn only: the
terrain under it is the collision, as for car parks; the ground cells they touch scatter
no grass (`UNDER_ROAD`, drawn as the ground they lie on).

Measured: 65.0 km drawn on 1,992 edges, 842 pads; 4.3 km left out on carriageways
(crossings, and sidewalks under widened roads), 8.4 km taken over by kerbed sidewalks.
Footway bridges (6) stay with the bridge stage (`spikes/21`). Pedestrian paths still
come from the same edges (5,285 ped nodes, one more than the 5,284 before; why was not
chased).

A player dropped onto a walk (`probe footway_drop`, on the levee trail) stands on the
terrain under it, as designed (walks are drawn only); there it is the new bank, 1.8 m
higher than before.

Seen (`compare-23/footway_*`, `park_*`, `door_flat_*`): walks across the park and along
the river, and the mapped sidewalks of the residential blocks, as paved strips; the
park's asphalt path in asphalt.

## 2. Steps

Rule (`_stairs`): the ground along the line (terrain, or the road surface where a stair
ends on a road) is lifted to its upper envelope of slope riser/tread (0.17/0.30 m): the
lowest profile at or above the ground that is never steeper than a stair. Steeper
ground is bridged, so the stair stands proud of it and the terrain never shows through
a tread; where the envelope still stands above the ground at a mapped end, the stair
runs on along its direction (at most 4 m) until it meets the ground. Stretches steeper
than 8 % are flights with equal risers (each riser where the envelope reaches its
level, so every tread lies at or above the ground); the rest are sloped walks. A mapped
`step_count` sets the riser when it gives 0.10 to 0.22 m. Cheek walls run along each
flight from the nosing line down to the ground, risers face down the stair.

Collision: the stock stairs were read (collision of `vgsSstairs01_lvs`,
`cxref_woodstair`, `lasgrifsteps2`, `stepshop_law`, `bunksteps1_LAn` from the user's
gta3.img, read only): every one collides as one sloped quad per flight, 21 to 36
degrees, with a stairs surface (`STAIRSWOOD`, `STAIRSSTONE`, `STAIRSMETAL`), not as
treads. Ours do the same: a ramp through the nosings, one tread out past the bottom
riser, surface `STAIRSSTONE`. Handrails (drawn only, posts and a square rail 0.9 m over
the ramp): from `handrail`, `handrail:left/right/center` when mapped, else on both
sides of any stair that climbs more than 1.0 m and is at least 1.5 m wide, on its
right side only when narrower (preset `rail_rise`, `rail_both`). Pedestrian path nodes on steps
take the ramp's height instead of the ground's.

Measured: 64 stairs (one way is a bridge), 405 risers in all; the tallest, the campus
stair `osm:way/509075150` (90 m long), climbs 16.7 m in 99 risers with rails both sides.

Seen and walked (`s23-after1`, `compare-23/stair_*`): from below and from the top the
stair runs up the campus hill with its rails. With the new `walk` command the player
walked from the foot to the top along the stair's four legs: z from 65.0 to 82.2 in
70 s, the ground below the player always the stair ramp about 0.2 m over the old
terrain at the same points (before: the same walk on the bare slope, `s23-before-walks`).
A player dropped onto the middle of the stair (`probe stair_mid`) ends at z 75.00,
0.29 m higher than on the bare slope before (74.71): on the stair ramp. Pedestrians on the stair were
not seen in the pictures; that their path nodes now lie on the ramp is measured, that
they use them is inferred.

## 3. Sidewalks and kerbs

Rule: sidewalks are built along the drawn road surface's outer outline (the edges where
verges start), which turns round junction corners and breaks at every mouth, driveways
and service roads included, so no kerb ever crosses a road a car can turn into. Each
stretch of outline belongs to the road whose centre line is nearest just inside it, on
one side of that road. Per stretch, in order:

1. `sidewalk=no|none|separate` on the road: none on that side.
2. A mapped walk running alongside (within 35 degrees, up to 8 m out): if its inner edge
   is within the preset's `join gap` (1.5 m) of the kerb, it becomes the kerbed sidewalk,
   drawn from the kerb out to its outer edge, and is not drawn again. Further out (a
   grass verge between, as on most residential streets here), the kerb gets a 0.3 m kerb
   stone and the mapped sidewalk keeps its own strip.
3. Otherwise the preset decides by the kind of street and the road group
   (`street sidewalk <kind> <groups> width= kerb=`). Ne-us-small-town: commercial
   (main, minor, service) 3.0 m, campus 2.0, residential 1.5, industrial (main) 1.5;
   rural streets, motorways and trunks none; kerb 0.15 m everywhere.

The kind of a street comes from the buildings that front it (the street fronts of the
building stage): the first `street kind` line their class or land-use group meets
(campus: university or school classes, or on a mapped campus; commercial, industrial,
residential by the preset's `group` lines), when at least two buildings front it and half
of them agree; streets with too few take the kind of the streets of the same class they
meet, else `rural`. Land-use areas alone could not have found the downtown here (two
commercial polygons in the whole map). Lock Haven: 165 commercial, 33 campus, 1,243
residential, 9 industrial and 1,688 rural edges.

Geometry: the kerb face stands from the road edge to 0.15 m over it and collides (cars
mount it as a stock kerb); the top runs out over the given width, level along, with a
cross fall of at most 10 % towards the ground beside it, and collides as `PAVEMENT`; an
outer face hangs to lower ground (drawn only); the sidewalk stops 0.3 m short of any
other carriageway in its way. Stretches shorter than 3 m are left out.

Kerb height: measured from the stock street pieces of the user's gta3.img (20 road
models with both `TARMAC` and `PAVEMENT` faces): the pavement stands 0.148 m (19/128 m,
the collision's own unit) over the tarmac beside it in every one. The preset's 0.15 m
matches.

Measured: 193.4 km of kerbed sidewalk (9.2 km of it mapped sidewalks joined at the
kerb), 34.2 km of kerb stone beside mapped sidewalks further out.

Downtown paving ("concrete between buildings"): the ground cells within 10 m round every
building whose kind is in the preset's `paving kinds` (commercial: 290 buildings) take
the paved ground surface and look, so a downtown block reads as paved, not as boxes on
grass. This is per 12.5 m ground cell (the ground's own resolution), so its edges are
stepped; the sidewalks give the crisp edge at the street.

Seen (`compare-23/res_street`, `dt_*`, `door_flat`, `kerb_street`): residential streets
with sidewalks and kerbs both sides; downtown with paved ground between the blocks and
the street. The game's line test across a downtown street (`zline kerb_section`):
lawn 36.00, sidewalk 36.05 rising to 36.18 at the kerb, road 36.05; a kerb of 0.13 m at
the 0.25 m sample spacing (0.15 m designed). Driving (`drive kerb_cross`, a Primo
at 5 m/s from the lane at 30 degrees over the kerb onto the sidewalk): before, no kerb
(vertical speed at most 0.07 m/s); after, two hops of 0.25 and 0.33 m/s as the front and
rear wheels mount it, four wheels down throughout, roll at most 3.2 degrees, arrived.
The same drive on the final build (`s23-after3`) gave the same two hops (0.26 and
0.33 m/s). A player dropped onto the sidewalk 0.5 m behind the kerb
(`s23-after3-kerbprobe`) ends at z 37.12 to 37.13, standing on the sidewalk's
collision (a first drop on the other side, where the street has only a kerb stone
beside a mapped sidewalk further out, landed on the lawn at 37.01, as before). The drive
along the street in its lane is unchanged (four wheels down, no hop). Traffic on a
kerbed residential street and downtown after 30 s (`compare-23/traf_*`, before and
after): cars in their lanes between the kerbs, none seen on a kerb (two snapshots, not
a measure). The
walk across the street (`walk kerbwalk`) did not go where it was sent (the ped turned
along the street), so it is no evidence for or against walking up a kerb.

## 4. Doors and walks

The fault (spike 18 and 20): the facade put the door in the middle bay of the street
wall; the door markers put it where a ray from the centroid towards the street leaves the
outline. Now one rule (`_doorpoint.door_point`) gives the door point and every user
takes it: the facade centres its door bay on it (the bay grid is shifted along that wall;
the part bays left at the corners are plain wall, the upper storeys keep their windows
over the bays), the markers and restart points stand outside it, and the door walk starts
there. Where the map has an `entrance` node on the outline (within 2.5 m; main before
yes/home before staircase and the rest, emergency and garage doors never), that is the
door, facing out of its wall, which may be a side wall; the street wall then keeps its
windows. The vertical fault of spike 20 (the door piece one storey up) was the floor of a
house on a slope standing over the ground; doors now get steps down (below).

Measured: 92 distinct entrance nodes, 34 buildings take one (56 more are second
entrances of buildings that already have one, 2 are emergency or garage doors, none is
far from an outline). Of the 24 shop doors, 23 are unchanged to the centimetre; the gym
door moved 1.1 m to its mapped entrance. 4,397 doors are drawn (1,134 with a porch,
1,147 with a stoop).

Door walks (rule): from the step in front of each door (the porch's front edge, the
stoop's, or the sill) straight out to the first sidewalk, walk or carriageway within
30 m, not through another building; where nothing lies straight out, or a building is
in the way, to the nearest edge of a sidewalk, walk or carriageway within reach instead
(one metre straight out for the steps, then on to it), again not through a building.
The walk is planned by the stair rule with the step
top pinned, so it starts with steps down from a porch or stoop and turns into steps
wherever the ground falls faster than a walk, then runs as a 1.2 m paved walk. Limits:
a walk that would climb more than 1.5 m is left out and the door keeps only its steps
down to the ground; a door whose sill stands more than 1.5 m over the ground on its side
gets nothing (below).

Measured (final build): 3,152 doors get steps or a walk: 2,991 a walk, 161 only their
steps down to the ground; 3,013 of the 3,152 have steps (13,917 risers); walks and
steps together 19.6 km. The fallback to the nearest target gave about 135 doors a walk
that the straight rule left without one (no target 226 to 138, blocked 132 to 85,
first build to final build). Left without: 138 doors with nothing within reach, 85 where
every way out crosses another building, 962 doors too high above the ground on their
side.

Seen (`compare-23/door_flat`, `door_slope`): the door piece over the stoop, steps down,
the walk to the sidewalk; on the slope three steps and a walk down to the sidewalk.

## 5. Flood banks

Rule (`generate.banks`, after the roads are graded and the water carved, before the
ground is settled under the roads and before buildings): along each `man_made=dyke` line
the crest stands `height` over the lower side (the lower ground at the bank's foot
either side, smoothed over 60 m along the line): the `height` tag when mapped, else the
preset's 3.5 m, and an override-log edit per bank (layer `banks`, `set`
`{"height": m}`, keyed by the way's ID) wins over both; no UI. The crest also stands at
least 1.5 m (preset `above_high`) over the higher side: on the first build the river
side was 5 m below the town side in the elevation data (the levee and the bank smeared
into one terrace), so a crest measured from the river side sat below the town and did
not read as a bank from it (seen: `s23-after1` walk from the town side to the crest went
down, not up). The crest is flat over half its width plus half a grid cell either side
(at least one row of grid nodes carries it: on the 12.5 m grid the drawn crest is about
a cell wide, wider than a real crest, as railway beds are); the sides fall at 1:2.5 back
to the ground. Only raised, never cut; river-bed nodes are never raised.
`man_made=embankment` lines are one-sided slopes: fetched, listed, not raised.

Roads that cross a bank cut through it (own choice): within a road's half width plus
2 m the ground keeps its height and the bank falls to the road on its side slope. Why:
the road profiles, junction surfaces and path heights stay exactly as graded, so the
junction and ride measures of spikes 19 and 22 do not move (measured, below), and no road
gains a hump it did not have. Real levees carry roads over on ramps or close them with
flood gates; a ramp means regrading the road profiles and is left for later (or a
per-road override).

A footway along the dyke lies on the bank because walks are draped on the final
ground; how close to the top is measured below.

Measured (final build): 19 lines, 11.8 km, all at the preset height (no `height`
tags); 1,374 grid nodes raised by up to 7.8 m.

Seen (`s23-after2`, `compare-23/dyke_*`): from the river side a grass bank now stands
where the ground ran flat to the water, with the levee trail drawn along its top and the
pedestrians of the trail's path walking on it (before: the same pedestrians walking
over flat grass, no trail drawn). Walking from 40 m inside the town to the dyke line
(`walk dykewalk`): the ground rises from 39.6 to 40.7 m and falls to 39.6 m at the line;
before, it fell steadily from 39.4 to 33.8 m. The crest stands about 13 m town-side of
the mapped line and the river half of the bank is missing at this spot: the nodes on the
line's river side are river bed in our carved water and are never raised (inferred
from the rule). The final build lets the crest band win over the river bed (the
bank's sides still stop at the water).

Seen (`compare-23/dyke_town2_*`, a town-side camera chosen from the data so that no
tree, lamp or building stands in the sight line): before, flat grass runs to the river
and the far bank; after, a grass bank with the trail on it stands in front and hides the
water. A player dropped on the dyke line (`probe dyke_crest_drop`) ends at z 40.31, 6.3 m
higher than before (34.06).

How close to the top the levee trail lies (measured, `local/spikes/street23/crest.py` on
the final build: every 2 m along each walk within 10 m of a dyke line, 2,485 points,
median 1.9 m from the line, against the highest ground within 15 m across the bank):
median 0.26 m below the top, p90 1.05 m, largest 3.6 m; 54 % within 0.3 m. On the
12.5 m grid the crest band is not flat between node rows; the trail runs on the bank,
mostly near but not always on its top. A rule that takes a walk running along the dyke
as the crest line was not built.

## Costs

| | Before (installed, `s23-before`) | After (`s23-after1` / final) |
|---|---|---|
| Town sweep | 81.9 fps | 78.9 / 77.8 / 78.3 fps |
| West to east | 129.9 | 129.1 / 129.8 / 129.5 |
| South to north | 117.8 | 116.9 / 117.1 / 116.7 |
| Low | 120.3 | 120.6 / 121.3 / 119.8 |
| Streaming memory, peak over the sweeps | 95.5 MB | 117.2 / 117.5 / 117.8 MB |
| Largest tile model (vertices, faces) | 18,467, 9,688 (tile 277) | 37,830, 16,245 (tile 277) |
| Largest tile collision (vertices, faces, COL bytes) | 10,689, 6,217, 114 kB (tile 251) | 14,746, 7,672, 150 kB (tile 277) |
| Streetscape triangles | 0 | 423k drawn, 140k collision, in 309 tiles |
| Build time (full build, capture) | 480 s | 691 / 730 s (streetscape 70 s) |

Limits: 65,535 vertices and faces per model; the largest tile is at 57 % of it in
vertices. Thinned by rule on the way (measured on the capture): walks are sampled for
the keep-out tests every 0.5 m but drawn with a point every 5 m and at bends (draped
triangles 106k); kerb runs keep a vertex only where the kerb turns or its height
departs 3 cm from the straight line, at most every 12 m; stair cheek walls are one wall
per flight, not one per tread (steps from 296k to 112k triangles); door walks climbing
more than 1.5 m are cut to their steps (door risers from 33k to 13k). The town sweep is
4 to 5 % slower (one run each, two after-builds); streaming memory peaks 22 MB higher,
far under the 256 MB the plugin sets.

## Not broken (measured and seen)

- Junction mouths (`junction-measure/mouths2.py` on the captures of the installed
  before build and of every after build, the final one included): 62 of 4,233 over
  0.1 m before and after (12 over 0.2 m, 1 over 0.5 m, both); ride numbers the same to the fourth decimal except edge step
  p99 0.2591 to 0.2592 m and one more edge over a ride limit (420 to 421, a verge
  reaching a bank); `rough_road` findings 106 both.
- Shop doors: 23 of 24 markers unchanged, one moved to its mapped entrance. Run
  `s23-final-signals-shops` (the `signals` and `shops` groups on the second build, whose
  doors and shops are the final build's): the
  player walked into Ammu-Nation (interior 1) and Burger Shot (interior 10), bought a
  meal ($4) and came back out to the street (interior 0); the Ammu-Nation purchase keys
  did not buy a weapon, as in spike 20's own runs of the same list (`final1`).
- Restart points (the same door rule): five of six unchanged; the police restart at
  (-992, 224) moved about 1 m, heading 226 to 230 degrees, because that building has a
  mapped entrance. The `respawn` group was not re-run.
- Traffic at the lights (`signals`): cars stop and wait on red (up to 4 held by a light
  at once at the first junction) and go on green, as before.
- Pedestrians: the levee trail's pedestrians walk on the new bank's crest
  (`compare-23/dyke_river_after.png`); peds on the stairs were not caught in a picture.
- Bridges, level crossings and parked cars were not re-driven or re-filmed here; the
  road surfaces, decks and structures are the same triangles as before (the streetscape
  only adds its own meshes), so they are inferred unchanged.

## What was run in game

Every run was unattended and muted through `tools/spikes/run_unattended.py`; `tasklist`
showed no `gta_sa.exe` before each.

- `s23-before`: the installed build (identical `.ipl` and `.col` files to a rebuild of
  the current code), the compare cameras of `local/spikes/street23/shots.py` and the
  four standard sweeps.
- `s23-before-walks`: the walk tests on the same build with the rebuilt plugin.
- `s23-after1`: the first full build of this pass (`local/spikes/s23a1`), same cameras
  and sweeps.
- `s23-after2`: the second build (`local/spikes/realterrain`), same cameras and
  sweeps, with the shorter kerb drive; `s23-final-signals-shops`: that build's own
  `signals` and `shops` shot groups.
- `s23-before-extra`, `s23-before-traffic`: the before build reinstalled
  (`workcopy spike s23before`) for the new town-side dyke camera, the probes and a
  traffic watch.
- `s23-after3` (the final build, installed and left installed: the crest band over the
  river bed, the door walk fallback, rails by width), same cameras, probes and sweeps;
  `s23-after3-kerbprobe`, `s23-after3-traffic` on the same build. Some pictures of
  `s23-after3` (the traffic watch and part of the sweeps) were lost: the next run was
  started while the harness was still converting them; the traffic watch was run again
  (`s23-after3-traffic`), the sweep frame rates are in the log.

The builds were made with the full flag set of the brief through
`local/spikes/street23/capture.py` (which runs `realterrain.py` and keeps its state for
the offline measures), installed with `workcopy spike` and run with `run_unattended.py`;
the cameras come from `local/spikes/street23/shots.py` (positions from the data: the
tallest mapped staircase, the longest dyke, the largest park near the centre, a flat and
a sloping house door nearest the centre, the longest footway, a downtown street).

Pictures in pairs from the same cameras: `local/shots/compare-23/<name>_before.png` and
`<name>_after.png` (`s23-before` or `s23-before-extra` / `-traffic` against `s23-after3`
or its follow-ups), with the after run's log.

## Still wrong, not done

- 962 doors stand more than 1.5 m over the ground on their side: the building's floor is
  set by the highest ground under it, and the door is on the street side whatever the
  slope; such houses need the door on the uphill side or a walk-out entrance (facade
  rule, not changed here).
- Generated sidewalks have no pedestrian paths of their own: peds walk the mapped walks
  and the existing paths only.
- Downtown paving is per ground cell (stepped edges, 12.5 m).
- The kerb stone beside a mapped sidewalk uses the kerb texture on its top (striped).
- Banks are a grid cell wide at the crest; roads cut through them; the levee trail lies
  a median 0.26 m (p90 1.05 m) below the bank's top, not always on it.
- Door walks are straight (out from the door, or to the nearest target); they do not
  follow a path round obstacles.
- Draped walks are shaded per triangle; on slopes a crease shows along terrain
  triangle edges.
- Item 6 (street trees and planting downtown and on campus) was not reached; the prop
  budget (7,000) is already full.

## Questions for the owner

- The bank's crest: the brief asked for a height measured above the lower side; the
  build also keeps the crest 1.5 m over the higher side (`street bank above_high=`),
  because the elevation data smears the levee into a terrace on the town side here.
  `above_high=0` restores the brief's rule alone. Keep it?

- Roads over levees: cut through (built) or ramp over (real levees) or flood gates?
- Sidewalk widths and which kinds of street get them (preset lines above): residential
  1.5 m both sides, downtown 3 m, campus 2 m, rural none. Right for the region?
- Doors high above the ground on hillsides: move the door to the uphill side, or a long
  stair (we left them without steps)?
- Generated sidewalks as pedestrian paths (more peds on the streets) at the cost of path
  nodes?
