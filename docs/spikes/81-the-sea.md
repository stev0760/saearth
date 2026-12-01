# 81: the sea (coasts and tidal estuaries), first stage

Date: 2026-12-01. Owner's request after the Astoria tour (spike 80): "Work on that fix
now then. We may as well get started on this now."

## What was wrong

No map had a sea. The build drew only OpenStreetMap's water areas (rivers, lakes,
ponds); OpenStreetMap draws the sea as the land's outline (`natural=coastline`), which the
build never read. Every map also took the datum "lowest terrain minus 20 m", which lifts
the ground clear of the game's own ocean: inside the +/-3000 box the game draws only the
map's `water.dat`, but outside it always draws its own ocean at Z 0 (research note A.4).
Astoria's Columbia estuary was flat field at about game Z 20, the long bridge crossed
grass, and field was 65 % of the map's ground.

## What was built

- **The sea's outline.** Overture's water theme already holds ocean polygons, closed
  from OpenStreetMap's coastline and cut into tiles (`base/water`, subtype `ocean`).
  They also cover tidal estuaries as far up a river as the coastline runs. A new data
  source `sea` (`fetch/sea.py`, listed in the app's data panel: Overture, ODbL, about
  20 MB for a 25 km ring) reads them for the scenic ring's box, or the core's when there
  is no ring. The build reads them only from the cache (`build/cached.sea_data`). A map
  fetched before this change has no sea data; its build says so and draws the sea as
  land, as before.
  - Measured on Astoria: 9.3 s, 22,556 water rows in the ring's box, 7 of them ocean;
    327 rings, 34,071 points.
- **The datum.** The design's rule, until now unused (`heightgrid.datum_offset`):
  - datum 0 when the sea is in view (any node of the ring's grid, else the core's, is
    sea): real sea level is the game's Z 0, and the game's ocean outside the box is the
    real sea;
  - otherwise the old rule, unchanged.
- **The sea as water.** One water body of kind `sea` at level 0 (`generate/water.py`):
  - every mapped water area that overlaps it joins it;
  - a river or lake that touches it and comes out within 1.5 m of sea level is at sea
    level (no step at a mouth);
  - its bed is carved 8 m deep over 80 m from the shore;
  - its bed keeps its depth to the box edge (the sea goes on past it);
  - its water rectangles reach the border, where the game forces corners to Z 0 (the
    sea's level).
- **The scenic ring.** Ring ground under the sea is lowered to -12 m, so the game's
  ocean shows there and does not fight the ground for the same height (the elevation
  data reads the open sea as exactly 0). Ring land below 0.5 m outside the sea is lifted
  to 0.5 m, or the game's ocean would flood it (`generate/sea.py`).
- **The map edge.** The edge planner already opened a side whose edge water lies at Z 0
  (spike 34). With a side open, the fall-through floor is -80, below the outside
  ocean's seabed at -70, which a swimmer past the edge can reach.

## Found on the way, and fixed

1. **The build stalled for good** on the first try (one process at 100 % for 30 minutes
   in the flood-bank stage).
   - **Cause:** the way-out check (spike 34) walks every water cell in Python, and the
     beach planner runs that check again for every site it tries. A river is a few
     thousand cells; Astoria's sea is about 5 million.
   - **For now:** water at the sea's level is left out of the way-out check (the before
     and the final check). Maps without a sea are checked exactly as before. The
     build's note says the sea's shores are not checked yet.
2. **A band of the sea was missing in game, about 500 m wide**, from the west edge
   across the estuary under the bridge. A boat put there sank to the seabed.
   - **Cause:** the game keeps one entry per 500 m water block. A block with one plane
     holds it there; a block with more points into a shared list of 700 entries
     (`m_PolyCombos`, gta-reversed read as documentation) that holds its planes and an
     end marker.
   - The build's budget counted the planes each block holds (699 of 701) and missed
     the end markers. By the game's count the water needed 747 (half-open block edges)
     or 755 (touching edges), so the planes past the list's end were never there.
   - The stock `water.dat` costs 633 or 644 by the same count, under 700 both ways,
     which supports the rule.
   - **Fix:** the budget now also checks the game's count (`block_list_cost`, at most
     700). The sea is covered block by block, so a block of open sea is one plane and
     costs nothing. The sea's smallest plane is 2,500 m2 with sides of at least 20 m
     (a smaller sliver is filled to just above the water).
   - Astoria now costs 312 (half-open) or 553 (touching), under 700 both ways. It uses
     289 quads and 928 corners, and no water is dropped.

## The two blocks by the bridge

Asked by the owner whether the bridge is a suspension bridge and the blocks its towers.
It is a steel truss bridge (a high cantilever truss over the shipping channel at the
Astoria end, then a long low deck on piers). In the map data the two blocks are the
only buildings near it: both Overture class `bridge_structure` (OpenStreetMap
`building=bridge`), 61 m tall, at (-1449, 458) and (-1574, 812), most likely the truss
mapped as a building with its height. The build extruded them as solid blocks.

Rule (generator 20, `building_clean.drop_bridge_structures`): a building mapped as a
bridge with a vehicle road bridge through its outline is left out and listed among the
dropped buildings with its reason; the bridge is drawn from the road. A bridge building
with no road bridge through it (a skyway with a footway inside) is kept. Of the eleven
maps in the dev library, only Astoria has buildings mapped as bridges. Rail bridges
through such a building are not tested for yet.

OpenStreetMap tags the two outlines only `building=yes` and `height=61`; the class
`bridge_structure` is Overture's, and the build used to take OpenStreetMap's own tags in
its place. Where Overture says `bridge_structure` and OpenStreetMap says only `yes`, the
build now keeps Overture's class (`building_sources.overture_raw`); no other class is
changed. Rebuilt and seen in game (`local/shots/bridge-081b`): both blocks gone (95
buildings dropped, 2 more than before, both with this reason), the bridge clear across
the water, the view from its deck open to the town.

### Is the bridge still usable?

The owner asked after the blocks were gone. Driven in game on the dev library's build
(generator 20), muted (`local/shots/bridge-drive4`): a car put on the deck just past the
spiral ramp drove the right-hand lane 2.7 km over the water to the map's north edge
at 12 m/s and arrived, four wheels down from 300 m on, health 100. The deck is flat at
about game Z 9.7. The real bridge climbs to its high span over the shipping channel
(about 60 m) inside a steel truss; the map's bridge is flat and has no truss: a gap to
close later (the bridge structure's mapped height is one source for it).

Three first tries ended with the car blown up, all the test tool's doing, not the
map's. The runner's `drive` sets the car's speed every frame, so a collision cannot slow
it:
- a route on the road's centre line met oncoming traffic head on (twice);
- a route offset into the lane rammed the spiral ramp's parapet.

The traffic paths there were checked: no vehicle link steps between the street under the
ramp (Z 5.5) and the ramp (Z 12.5). The plugin's README now warns about this. The spiral
ramp itself is still to be driven, by hand or with a gentler test.

## Tested

- **Unit tests** (`test_sea.py`, synthetic, offline):
  - the sea is one body at sea level, its bed carved and the land kept;
  - its rectangles reach the border and flood nothing; inland water still keeps off
    the border;
  - the datum is 0 only with the sea in view;
  - the ring under the sea is lowered and low land is lifted;
  - ocean rows become local rings, and the sea box is the ring's;
  - the block-list cost, and the sea covered block by block.
- **Astoria, a private copy** (`local/spikes/coast/library`: the owner's recipe and data
  cache, copied; his library untouched): built with the sea in 863 s.
  - Datum 0, game Z -8.0 to 189.2.
  - 6 water bodies; the river joining the sea snapped to 0.
  - The map's north, west and south sides are open to the sea; plugin floor -80.
- **In game, by me** (test copy, muted; pictures in `local/shots/sea-081` and
  `sea-081b`):
  - the estuary is water from the town's shore to the north edge, with the town on its
    shore and the bridge over water;
  - the north and west seams show the map's water joining the game's ocean;
  - a swimmer put in the estuary stays at the surface;
  - a dinghy spawned in it floats, and floats on the game's ocean 300 m past the north
    edge, with no teleport back;
  - after the block-list fix, the dinghy floats at the spot where it sank before and
    at three points along the band that was missing; the band is water in the pictures.
- **Not tested yet:** a boat driven across the seam; the slipway; the sea's ways out;
  the 35 buildings the build now finds in the water (piers and canneries, and two
  tall boxes beside the bridge); a second coast (Lunenburg, after its data check).

## Stage 2: the way-out check covers the sea (CO-3)

The owner's word for the evening: "Do the coast work", unattended.

- **Measured first** (one check over Astoria's sea, cProfile): 24 s. 11 s was the
  distance search, a Python queue step per cell; 10 s was the labelling of connected
  water, a Python flood fill; the rest was sampling the ground. It found only 2 trapped
  stretches (600 m) on the whole sea; the build had stalled because the beach planner
  runs the check again for every site it tries.
- **Same results, as array code** (`waterexit._distances`, `_label`):
  - the distances by one frontier per step on flat indices;
  - the labels from runs along each row, joined to the runs they touch in the row above
    (union-find), numbered as the flood fill numbered them.

  New tests run the old code beside the new on random masks, a snake and a ring with an
  island, and compare every cell. One check now takes 5.3 s.
- **With a sea the beach planner gets 60 tries in all** (`edgeglue.SEA_TRIALS`), each a
  whole check. The stretches left then are listed as "trial budget reached". Maps
  without a sea are planned as before.
- The sea is back in both checks (before the beaches, and on the final collision).
- **Astoria:** 34 km of swimming shore; 1,928 m trapped in 4 stretches before beaches;
  8 beaches cut (into the bank by up to 12.3 m); on the final collision 1,168 m in 6
  stretches left for the "needs a look" list. The build took 21 minutes with two others
  running beside it.
- **Lock Haven, rebuilt:** every file and every finding the same as before the coast
  work. Only `findings.json` changed, and only for its generator number.

## Stage 3: piers, and the buildings on them (CO-4)

- **Data:** the map's mapped piers (`man_made=pier`) come with the car park and airfield
  data the build already reads: Astoria 43 pier areas and 41 pier lines, Lunenburg 15
  and 17, Lock Haven none.
- **Rule** (`generate/piers.py`):
  - a pier over water is a wooden deck, 3 m over the sea or 1.2 m over a river or lake;
  - its cells on the 2 m water lattice are covered with rectangles, each with a top, four
    sides 0.6 m deep and collision a ped walks on;
  - piles go every 8 m along the sides down to the bed; there is no pile on the shore;
  - the water under it stays;
  - a building whose centre stands on a deck has its floor at the deck
    (`build_building_meshes(min_floors=)`). Its doors, entrances and shop fronts all read
    the floor from there.
- **Astoria:** 78 piers over the water, 66,584 m2 of deck in 1,700 rectangles, 14
  buildings on decks.
- **Seen in game** (`local/shots/piers-081`): the Cannery Pier Hotel stands out in the
  river on its deck and piles; the waterfront's breweries and warehouses stand on piers
  along the shore.
- **Lunenburg:** 30 piers, 6,512 m2 of deck. In game the player stands on two of its
  piers at the deck's height (game Z 4.0: the deck at 3.0 plus the player's own height),
  and boats lie moored beside them (`local/shots/lunenburg-tour2`).

## Stage 4: Lunenburg, and the sea's cover on a broken coast (CO-5)

- **Lunenburg built** in a private library (`local/spikes/lunenburg/library`, recipe
  from `docs/test-places.md`). Every data source downloaded, the sea among them. The
  shop and pickup scans ran first, as for any new map.
- **First build: the harbour was a field.** In game the piers stood over grass and a
  swimmer stood on it. The water file had no plane at sea level: the whole sea group
  (13.5 km2, with two lakes at level 0) was the "3 small pieces dropped".
  - It needed 488 quads and 1,596 corners, against the game's 301 and 1,021.
  - Lunenburg's coast is 1,034 rings of islands and coves.
  - The river rule fragmented it: a rectangle may reach only 100 m under the banks, and
    only where the far stand-in terrain also hides it.
- **Rule:** the sea's rectangles may now spread anywhere inside the 500 m blocks the sea
  touches where the near terrain hides them; they still never flood dry land below sea
  level or a road near the water.
  - Lunenburg: 205 quads, 694 corners, block list 257, nothing dropped.
  - Astoria, offline: the sea needs 82 quads instead of 270, and the two lakes the
    budget had squeezed out fit again (108 quads in all).
  - Price: at long range, on the far stand-in terrain, a thin line of water can show
    along the shore (the flood check counts 17,000 to 19,000 m2 there, along tens of
    kilometres of shore; none on the near terrain).
- **Seen in game after the fix** (`local/shots/lunenburg-tour2`):
  - the harbour is water;
  - a swimmer floats at Z -0.6 where they stood on the ground before;
  - a dinghy floats;
  - the decks hold the player;
  - the harbour's 73 km of swimming shore has one 26 m trapped stretch, which got a
    beach.
- Generator 21.

## Still to do

1. **The high span of Astoria's bridge** (about 60 m inside a truss) and a gentle drive
   up its spiral ramp (CO-6, CO-7).
2. **Water the sea crowds out:** with a long shore the sea can still take most of the
   quad budget (CO-8).
3. **Maritime weather** near the open sea (CO-9).
4. **The other coastal test places** of `docs/test-places.md` (Murmansk, Saint-Louis, Hoi
   An) when they are built.
5. **Piers:** roads mapped along a pier are not raised to its deck; a pier's deck has
   no railing; a pier over land keeps its land.
