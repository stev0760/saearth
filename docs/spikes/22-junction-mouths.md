# Spike 22: junction mouths, and the other faults of the evening play-test

Date: 2026-11-25 (late evening, unattended, muted harness). Lock Haven test map, stock
1.0 US exe, runtime plugin as built for spike 21 (not changed here).

Result: where a side street, service road or driveway meets a main road the surface is
now one continuous drivable surface in nearly every case. Map-wide, junction mouths with
a lip of more than 0.1 m went from 429 to 62 of 4,233, lips over 0.5 m from 13 to 1.
The cause was in grading, not in the mesh alone: a side street's height correction to
the junction landed on its first edge, however short (a 5 m edge carried a 0.8 m rise),
the main road was bent towards every side street, and the extra smoothing of steep
profiles left the first sample of a stroke metres away from the second. The level pieces
of spike 19 then overlapped at different heights and the verges of the higher one stood
over the lower one. Fixes, all general rules: one height per junction taken from the
through road, side streets get a level landing across the main carriageway and a
vertical curve into their climb, the correction is eased along the whole street, and
near a junction every road piece takes the through road's surface. The wall in the lane
(report 67) was the same smoothing fault on a hillside service road. Guardrails now
stop short of every road surface that meets the edge (report 73). Porches, their posts
and stoops collide (report 66). The flickering plant (reports 68, 69) was a tile model
drawing far outside its own collision box, which is what the game streams by; collision
boxes now cover everything a tile draws. The Pay 'n' Spray with no building (report 70)
now gets the stock building on open ground.

Evidence words as in the other write-ups: **seen** (a picture or the plugin log of a
run named here), **measured** (offline on the build, the same triangles that ship),
**inferred** (read, not watched).

## The owner's words and reports

"We do still have some issues with roads and intersections where side streets meet
main streets, especially where it is hilly." Reports 59 to 76 (`local/reports/3/`), 77 to
79 (`local/reports/4/`). Every picture was looked at.

| Report | What the picture shows | Matched to |
|---|---|---|
| 59, 60, 61, 62, 63, 64, 65, 72, 76, 79 | Steps, lips and grass wedges where a side street, service road or driveway meets a main road; cars spinning their wheels on them; in 76 two traffic cars hung on a lip; in 79 a pile-up of traffic cars at a crossing of narrow residential streets | Junction mouths, section 1 |
| 67 | A rock-textured wall standing in the right-hand lane of a two-lane road beside a cut slope | A junction fill stretched up to a hillside service road 6.6 m higher, section 2 |
| 73 | A guardrail ending at the mouth of a service road; a car wedged between the rail end and the mouth | Guardrails, section 3 |
| 74, 75 | A bike in a ditch between a verge and the ground beside Renovo Road; sky seen under the verge | Open, section 7 |
| 66 | The player waist-deep in a porch floor | Porches had no collision, section 4 |
| 68, 69 | The large industrial building (the plant) missing in 68, there in 69 from 13 m away | Streaming by collision box, section 5 |
| 70 | Player on a bike on grass in front of brick buildings, a spray icon on the radar | The Pay 'n' Spray pick that had no building: the doorless garage box, section 6 |
| 71 | Player under water near the west map edge | A water body cut by the core edge, section 7 |
| 77, 78 | A shop door cone on an empty grass lot beside a signalled junction | A 7-Eleven pick with no footprint in the data, section 6 |

## 1. Junction mouths

### Cause (measured offline on the build the owner played)

Capture of the pipeline state: `local/spikes/junction-measure/capture22.py` (the full
build, with the road graph, grading, road meshes, structures and paved lots pickled).
Probe scripts in the same folder: `probe.py`, `nodes.py`, `walk.py`, `tmap.py` (a height
and look map of a junction at 1 to 1.5 m).

At every reported mouth the side branch's first edge was short and steep:

| Report | Side edge at the junction | Length | Height change over it |
|---|---|---|---|
| 59 | residential 11870850#9 | 4.5 m | 0.77 m (17 %) |
| 60 | service 638323070#0 | 5 m | 0.84 m (17 %) |
| 72 | residential 11871756#9 | 7 m | 1.92 m (27 %) |
| 73 | service 549377413#5 | 7 m | 1.69 m (24 %) |

Three faults in grading made this, and the mesh turned them into lips:

- **The correction to the node height sat on one edge.** Grading smooths each street as
  a stroke (spike 10), then gives every node one height (a class-weighted mean of the
  ends meeting there) and corrected each edge linearly between its two node heights. A
  side street whose smoothed height at the junction was a metre above the main road
  took that whole metre on its first edge, often a few metres long because a crossing
  or a driveway node splits the way there.
- **Main roads were bent at every side street.** The weighted mean pulled the main
  road's node towards each side street by its share.
- **The extra smoothing of steep profiles (spike 19, `limit_grade_change`) kept each
  stroke's end sample fixed and moved the rest.** On a steep hillside the sample next to
  the end moved by metres; the profile of service road 1123027151#0 at report 67 went
  174.9, 181.6, 182.0 m: a 6.6 m step in 1.9 m. The junction fill stretched from the
  main road's node up to that height (section 2).
- **In the mesh** each piece is level across on its own profile (spike 19). The short
  side edge's set-back is capped at 45 % of its length (619 capped set-backs map-wide),
  so its ribbon lay over the main carriageway, 0.3 to 1 m above it; its verge, sloping
  outward from the raised edge, stood over the main road's kerb as the grass wedge of
  reports 60 and 63, and its retaining face as the stretched-texture lip of report 64.
  Where the main road climbs, even a well-graded side street's level ribbon disagrees
  with it by the main grade times the side street's half width.

### What was built

**Grading (`_roadgrade`):**

- `junction_heights`: where a stroke passes through a node, the strongest such stroke
  (class sigma, then width) keeps its own smoothed height there; side streets take it.
  Nodes where every road ends keep the class-weighted mean.
- `correct_strokes`: the correction is set at the nodes where a stroke meets other
  roads or ends, and spread along the stroke between them, eased in on a smoothstep
  over `ease_length` (at least 12 m, long enough to add at most 4 % grade and to bend
  the profile by at most half the grade-change limit). Nodes inside a stroke where
  nothing else meets take the corrected height.
- **Landing**: a stroke that meets a stronger through road keeps the junction height
  across that road's half width plus 1 m, then turns into its climb on a parabolic
  vertical curve (`_landing_curve`, at most 5 % grade change per metre, at most 10 m).
- `limit_grade_change` now smooths with the profile continued past its ends by point
  reflection (`_gaussian_odd`), so each end keeps its height and its neighbours follow.

**Mesh (`_roadjunction`, used by `_roadmesh.surface_pieces`):** at a junction with a
through road (two branches within 45 degrees of continuing each other, the strongest
pair), the through road's own surface (its profile height at the nearest centreline
point, level across it) is the junction surface. Every vertex of the pieces meeting
there (the fill, and the ribbons of edges ending at nodes connected to the junction) on
the fill or on the through carriageway takes that height; beyond them it eases back to
its own height over 6 m. Acute forks (a fill reaching beyond the widest road plus 2 m)
are left to grading's overlap alignment. The fill's reach is capped so fill and ease stay within the
widest road plus 2 m of the node (the ride detector's junction area). The new height is
a function of position and own height, so pieces that share a vertex keep sharing it.
Ribbons keep every profile station inside a zone. Settling the ground and the path node
heights use the same surface. Junctions with a bridge or tunnel among their pieces keep
their heights.

**Detector (`roadride.measure_mouths`, finding `junction_step`):** every branch of every
junction (three or more vehicle edges) is walked from the node to 8 m past the fill,
along the centreline and both outer wheel tracks, every 0.25 m, on the surface a car
meets: the carriageway and fills, else the verge or the ground. A lip is a jump between
two samples both on the road, or a rise from the road onto what is beside it (a verge or
wall over the carriageway); a drop off the edge onto a lower verge is the ride
detector's edge step. Limit 0.1 m (own choice; a kerb is 0.1 to 0.15 m). It also
reports the mouth ramp: the steepest grade over 1.5 m along the centreline. The spike
build prints it in the ride note and `road-ride.json`, and lists one `junction_step`
finding per junction over the limit.

### Numbers, whole map (measured, `mouths2.py`, `ride.py`, `gb.py`)

"Before" is the build the owner played (code at `HEAD`, rebuilt to
`local/spikes/jm-before`); "after" is the build left installed.

| Measure | Before | After |
|---|---|---|
| Junction mouths measured | 4,233 | 4,233 |
| Mouths with a lip over 0.1 m | 429 | 62 |
| ... over 0.2 m | 99 | 12 |
| ... over 0.5 m | 13 | 1 |
| Lip p99 | 0.30 m | 0.12 m |
| Mouth ramp over 15 % / over 25 % | 106 / 24 | 158 / 44 |
| Mouth ramp p99 | 21 % | 25 % |
| `junction_step` findings (one per junction) | (not listed) | 42 (10 medium) |
| Ride: cross-fall over 5 % | 0.05 % of stations | 0.05 % |
| Ride: grade change over 1 %/m | 0.32 % | 0.53 % |
| Ride: twist over 1 %/m | 0.29 % | 0.33 % |
| Ride: edge drop over 0.3 m | 0.30 % | 0.36 % |
| Edges over a ride limit somewhere | 336 | 420 |
| `rough_road` findings | 93 | 106 |
| `grade_break` findings (path heights) | 18 | 37 |
| Road surface / verge / skirt triangles | 130k / 167k / 1.8k | 148k / 198k / 1.8k |

Largest lip within 30 m of each reported spot (measured):

| Report | 59 | 60 | 61 | 62 | 63 | 64 | 65 | 67 | 72 | 73 | 76 | 79 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Before (m) | 0.33 | 0.23 | 0.20 | 0.20 | 0.58 | 0.74 | 0.38 | 1.13 | 0.23 | 0.12 | 0.21 | 0.22 |
| After (m) | 0.02 | 0.00 | 0.01 | 0.01 | 0.07 | 0.03 | 0.16 | 0.09 | 0.02 | 0.01 | 0.22 | 0.06 |

The lips are gone at ten of the twelve spots. At 65 a tangle of short service roads on a
steep slope keeps a 0.16 m lip (ramp 55 %); at 76 a residential
street and the primary leave the junction together at a narrow angle and stay a metre
apart in height for 20 m, so the junction surface does not reach the lip there (0.22 m).

This is not the near-zero the brief asked for: 62 mouths keep a lip over 0.1 m.

Spike 19's own spots (measured, largest within 40 m; cross-fall, grade change per
metre, edge drop):

| Spot | Before | After |
|---|---|---|
| Report 5 | 0.09 %, 0.31 %, 0.46 m | 0.08 %, 0.30 %, 0.57 m |
| Report 6 | 0.18 %, 0.44 %, 0.99 m | 0.19 %, 0.45 %, 0.38 m |
| Report 26 | 0.56 %, 0.94 %, 0.28 m | 0.78 %, 0.84 %, 0.64 m |
| curve1 | 0.35 %, 0.52 %, 0.26 m | 0.35 %, 0.53 %, 0.26 m |
| curve2 | 3.2 %, 1.35 %, 1.09 m | 9.0 %, 2.89 %, 3.43 m |
| curve3 | 0.90 %, 1.37 %, 0.63 m | 0.87 %, 1.31 %, 0.51 m |

curve2 got worse: it is the acute fork of spike 19 (Oak Hollow Road leaving secondary
11875283 at 24 degrees). Before, Oak Hollow Road's profile carried a 0.47 m step at its
first sample (the smoothing fault above) that happened to hold it near the secondary's
height; now it descends smoothly at its own grade and lies 0.7 m from the secondary
20 m out, side by side. Not fixed.

Level crossings (measured): the road surface at all 21 crossing points is the same to
the centimetre before and after. Mouth ramps over 50 %: 7 before, 5 after (largest 170 %
to 113 %); two got worse, both in the tangles of short service roads on the slope at
report 65 ((-1238, 154): 37 % to 113 %, lip 0.46 to 0.31 m; (-1051, 162): 22 % to 55 %, lip 0.37 to 0.16 m).
There the surface still rises steeply inside the junction, the class of report 67, and it
is listed as `junction_step`.

**What got worse, honestly:** ramps. Where a side street climbs steeply off a main road,
the climb that used to start at the node and partly hide in a lip now starts at the
main road's kerb, after the landing, so the first metres beyond the kerb are steeper (158
mouths over 15 % against 106). The ride numbers outside junctions moved too, mostly
grade change within a few metres of the junction area (0.32 % to 0.53 % of stations),
from the eased corrections along side streets. Cross-fall is unchanged. Tried and
dropped on the way (each measured on the whole map): pulling the side street's whole
fill area to the main surface with a 10 m ease (304 steep ramps, grade change 2.7 %);
excluding surfaces by height difference (sharp transitions); smoothing every corrected
stretch again with the grade-change limit (it erased the landings: 102 lips); a turn-in
that multiplied the climb by a smoothstep (33 % grades after it).

## 2. The wall in the lane (report 67)

Measured: at (751, 318) the tertiary 11870629 meets service road 1123027151#0, which
climbs a hillside of up to 60 %. The service road's profile jumped 6.6 m between its
first two samples (the `limit_grade_change` end fault above). Its ribbon started 6 to
9 m above the tertiary, and the junction fill, a fan from the node on the tertiary to
the ribbon's end, stood almost vertical in the tertiary's lane, drawn with the junction
look and the verge's ground look on its sides. Fixed by the smoothing rule of section 1;
the profile now climbs from 173.5 m at the node at the slope's own steepness. Lip at the
spot 1.13 m before, 0.09 m after; the service road's first metres are steep (ramp 36 %),
as the ground is. No generated face stands inside a road surface any more at that spot
(seen: `compare-22/rep67.png`).

## 3. Guardrails at mouths (report 73)

Cause (measured): the guardrail rules check for another carriageway just outside each
road edge segment, straight out from its middle. At a junction the main road's outline
runs up to the corner where the side road's surface begins, so the last segment before
the corner looked clear, and short gaps between rail runs are filled (`gap_fill_m`).

Rule (`bridges._at_mouths`, `MOUTH_CLEAR_M` 4 m): a segment is in a mouth when any
ground road surface (decks left out) within 4 m in height lies just outside the edge
anywhere from 4 m before to 4 m after it along the edge. No drop or median rail stands
there, and a filled gap never closes a mouth. Approach rails (spike 21) are exempt: a
first version without that exemption cut 128 m of approach rail, 50 rail faces of them
within 5 m of a deck end, because on a tight ramp the probe along the edge's tangent
lands on the road's own surface (measured, `checks.py`). The rail at report 73 was a
`drop` rail 1.3 km from any deck. Guardrail lengths: approach 2,457 to 2,478 m (the approach tests now see the ground road only), drop 1,151 to 1,139 m, median 10,057 to 10,053 m. Test:
`test_bridges.test_guardrail_mouth_probe_finds_a_side_street` (the probe on a synthetic
edge; a whole-road test with a drop rail could not be set up on the synthetic grid,
where grading levels the ground beside the road for a cell and a half).

## 4. Porches (report 66)

Cause (read in `_facademesh`): porches, chimneys and eaves were drawn only; collision had
only the building, docks and steeples. The porch deck stands up to a metre over the
ground on a slope, so the player stood in it. Rule: the porch deck, its posts and the
stoop go into the building's collision as boxes. Building collision went from 74k to
130k triangles; the largest tile's collision went from 4,168 to 6,217 faces (114 kB as
a COL entry; the format allows 65,535). Test:
`test_facades.test_porch_deck_and_stoop_are_in_collision`.

## 5. The flickering plant (reports 68, 69)

Cause (measured on the built files and the game's line test, mechanism read in
gta-reversed as documentation): the plant's footprint is about 100 m long. A building
is drawn whole by the tile holding its centroid (tile 235, placed at (1875, -625)), but
a collision too big for one tile is cut at the tile lines and shared out
(`buildings._split_by_tiles`). The game's line test at report 68's spot hit the plant's
wall in tile 258's collision; the wall's triangles were drawn by tile 235. The game files
a placed object into its world sectors by its collision box (`CEntity::GetBoundRect`) and
requests models only for objects in sectors within 80 m of the camera
(`CStreaming::AddModelsToRequestList`). Tile 235's collision box ended at its own tile,
77 m from report 68's camera, so the model holding the plant was requested or not as the
player moved there, and drawn only while it stayed loaded: the flicker. Seen before the
fix: fixed cameras along y = -452 (`flicker.shots.txt`) show grass where the plant stands
at x = 1648 and 1688.

Rule (`writers.col.build_col_model(cover=...)`, used for every tile): a tile's collision
box and sphere enclose everything the tile draws, not only its collision faces. No faces
are added. Test: `test_writers_col.test_bounds_cover_what_the_model_draws`.

## 6. Service picks with no visible building (reports 70, 77, 78)

- **Report 70** is the Pay 'n' Spray pick `pay_n_spray/gers:b9229347-...` at
  (-906, -980): the build log said "the stock garage does not fit (no building with a
  street front at the pick); a doorless box instead". The pick has no footprint; the
  game's garage works on the box, so a car driven onto that spot is resprayed with no
  building. Rule (`spray_garages.place_garage_sets`): a pick with no footprint where the
  door finder placed a door facing the street takes the stock Pay 'n' Spray set on open
  ground there, under the same clearances, replacing nothing. This build places all 5
  (4 before). Test: `test_spray_garages.test_pick_with_no_footprint_takes_the_set_on_open_ground`.
- **Reports 77, 78** are the 7-Eleven pick `twenty_four_seven/gers:d32cbe17-...` at
  (-934, -752): an Overture place with no building under it (the candidate list says
  `"building": null`), so the door finder put a door on open ground. The fuel station next to
  it (`fuel_station`, building `gers:7b610951-...`, a 9 x 15 m Microsoft footprint at
  (-910, -739)) is in the build; the store's own building is missing from both
  OpenStreetMap and the Microsoft footprints at that point. Not a code fault.

These are one class: a service pick whose site has no visible structure. What a general
rule would need (not built here): when a pick has no footprint, a small generated
building per service kind (a convenience store, a fuel kiosk with its canopy, a garage)
sized from the service's preset, placed with the same clearances as the garage set, its
door where the door finder put it; or, where a footprint of the same site lies within a
few tens of metres (the fuel station here), moving the door to that building. Which of
the two is right per service is the owner's call.

## 7. Not chased, or still open

- **Report 71** (seen in the picture and measured in `water.dat`): a water body cut by
  the core's west edge leaves a strip 22 x 60 m inside the map at (-2998..-2976,
  -2586..-2526), level 42.7 m game height, 13 m above the river. The player stood in it
  at z 42.0. West of x = -3000 there is no collision (spike 13), so the way out is east
  only. A rule could drop water pieces that the core edge cuts to a sliver; not done.
- **Reports 74, 75** (the ditch beside Renovo Road): not fixed. Edge points whose verge
  could not reach the ground went from 767 to 763. A verge is one-sided and ends 0.3 m
  under the ground; where the terrain under it is lower than its foot (a cell the
  12.5 m grid cannot follow), a gap opens under it that a bike can fall into. Detecting
  it means sampling under each verge foot; not done.
- The 62 remaining mouth lips are listed as `junction_step` findings: mostly tangles of
  short service roads on slopes and narrow forks of two streets at different heights.
- Ramps into steep side streets (above).

## What was run in game

Every run was unattended and muted through `tools/spikes/run_unattended.py`; `tasklist`
showed no `gta_sa.exe` before each. Shot lists in `local/spikes/junction-measure/`
(`shots.py` makes them from a capture: for each report a camera at the reported camera
position and a higher one looking down at the player's spot; for eleven reported mouths a
drive of a Primo at 8 m/s from 35 m out on the main road through the junction into the
side road, route points every 2 m along the centrelines, and a `zline` along it).

- `j22-before`, `j22-before-79`, `j22-flicker-before`, `j22-porch-before`,
  `j22-std-before`: the build the owner played, as installed (not rebuilt).
- `j22-after`, `j22-after2`, `j22-t68`, `j22-std-after`: the final build, installed with
  `workcopy spike realterrain` and left installed. The first after run stalled at the
  report 68 camera (the game ran on, no picture was taken for ten minutes; it was our
  own run and was closed); a short run of the same cameras (`j22-t68`) took every
  picture, and the rest of the list ran as `j22-after2`. The cause of the stall was not
  found.
- `std`: the four standard camera sweeps of the `looks` group and the `bridgedrive`
  group (spike 21), before and after.

Pictures side by side: `local/shots/compare-22/` (`rep<N>.png`, `rep<N>_high.png` for
reports 59 to 79, `plant_*.png`, `porch66.png`, `drive_*.png`).

## Seen in game

- **Junction mouths.** Report 64: the stretched-texture lip between the primary and the
  service road is gone; the surfaces meet flush (`compare-22/rep64.png`). Report 63: the
  grass wedge standing over the crossing's corner is gone. Report 59: the light grey
  service road meets the primary with no dark strip or face. Reports 72, 73, 76, 79:
  no lip or wedge seen. Drives through the mouths (`drives.py`, the first second left
  out; "through" is arrived at the route's end with four wheels on the ground within
  15 m of the node):

  | Mouth | Before: not on 4 wheels near the node | After |
  |---|---|---|
  | r59 | 0 % | 0 % |
  | r60 | 7 % | 0 % |
  | r61 | 0 % | 0 % |
  | r62 | 15 % | 0 % |
  | r63 | 0 % | 0 % |
  | r64 | 8 % | 0 % |
  | r65 | 20 % | 10 % |
  | r72 | 21 % | 0 % |
  | r73 | 23 % | 0 % |
  | r76 | 0 % | 0 % |
  | r79 | 0 % | 0 % |
  | Through with four wheels down | 5 of 11 | 10 of 11 |

  The r76 and r59 routes follow the centrelines and did not cross the measured lips (at
  the wheel track and the corner), so their rows are not evidence about those lips.
  Largest vertical speed change in 0.25 s: 1.0 to 3.0 m/s at r60, r62, r64, r65, r72,
  r73 before (the car hopping the lip); 0.0 everywhere after except r65 (1.0). The
  drive command sets the speed each frame, so a car never stays stuck; wheel contact
  and hops are the measure.
- **Report 67**: the wall is gone; the service road leaves the road up the slope
  (`compare-22/rep67.png`).
- **Report 73**: the guardrail now ends before the service road's mouth
  (`compare-22/rep73_high.png`); at report 76 the rail that ran past the driveway
  mouth is gone.
- **Report 66**: before, the player put on the porch stood at z 39.85 on the ground
  (38.8) inside the deck; after, the line test from above finds the deck at 40.0 and the
  player stands on it at 41.0 (`compare-22/porch66.png`).
- **Reports 68, 69**: before, fixed cameras along y = -452 at x = 1648 and 1688 showed
  grass where the plant stands; after, the plant's wall at both
  (`compare-22/plant_*.png`, `j22-t68`). One run each; the flicker itself (on, off, on
  while driving) was not filmed.
- **Report 70**: the stock Pay 'n' Spray shed now stands at the pick (the camera of
  report 70 is inside its forecourt, `compare-22/rep70.png`). A respray there was not
  tried.
- **Bridges** (`bridgedrive`, spike 21; one run before, three after): before, all ten
  drives arrived, samples not on four wheels 0 to 6 %, largest roll 2.6 to 7.1 degrees.
  On the build of the junction rules (`j22-std-after`) all ten arrived with four wheels
  down throughout, roll 2.5 to 6.2 degrees. On the final build, two runs: in
  `j22-std-after3` the river drive hopped once 120 to 300 m past the bridge's north end
  (vertical speed 9 m/s, 11 % of samples off four wheels) and `bd_under0` ended early; in
  `j22-bd-after4` those two were clean and `bd_over3` hopped once at (1296, -1048) (12 %).
  Neither event repeated in the other run of the same build, and the surface there did not
  change between the two runs; that they were contact with traffic is inferred, not
  established. The bridge pictures were not compared.
- **Traffic** drives through the junctions in the after pictures (cars in lane at
  reports 59, 63, 64, 73, 79).

Frame rate over the standard sweeps (pictures included, one run each; "after" is the
run on the build of the junction rules, `j22-std-after`; the final build, which differs
only in the guardrail exemption and the acute-fork skip, gave 87.2, 133.1, 121.3 and
118.9 fps in `j22-std-after3`, but the test suite was running on the same machine
during part of that run):

| Sweep | Before (fps) | After (fps) |
|---|---|---|
| town | 89.9 | 83.8 |
| west to east | 131.6 | 130.7 |
| south to north | 119.1 | 116.8 |
| low | 120.4 | 122.6 |

The town sweep is 3 to 7 % slower; the road surface has 14 % more triangles (stations
kept at every profile sample near junctions) and the verges 19 % more.

## Inferred, not seen in game

- Level crossings: the crossing rule of spike 19 is unchanged and pins are applied
  after the new correction; no crossing was driven or filmed in this spike.
- Path node heights near junctions follow the junction surface (tested offline); only
  the pictured junctions were looked at.
- That the flicker came from streaming: the mechanism is read in gta-reversed
  (documentation only, no code copied); what was seen is the plant missing before and
  present after at the same cameras.
- The remaining 62 mouth lips were not looked at in game.

## Questions for the owner

- Steep side streets: a level landing across the main road makes the first metres
  beyond the kerb steeper (mouths with a ramp over 25 %: 24 before, 44 after). A grade
  cap for roads is still undecided (spike 19); a cap would also cap these.
- Service picks with no building (section 6): a small generated building per service
  kind, or moving the door to a nearby footprint of the same site.
- The water sliver at the west map edge (report 71): drop such slivers by rule, or leave
  them to the map-edge decision of spike 13.
