# Spike 19: hillside roads (cross-fall, bumps, verges, a ride detector)

Date: 2026-11-25. Lock Haven test map, stock 1.0 US exe, runtime plugin from
`plugin/src/main.cpp`.

Result: hillside roads are now level across and smooth along. The cause was the drape
rule of spike 10: the road surface followed the 12.5 m terrain grid down to 1 m below
its smoothed profile. Where the grid cannot hold the road's bed (another road close by
at a different height, the rail regrade, the settle of the lower road), each cross-section
took the tilt of the terrain triangle under it. The surface tilted, stepped and twisted
every 12.5 m.

Draped roads now keep their smoothed profile, level across. The ground goes under them,
and raised edges get a grass verge sloping 1 in 2 down to the ground. A new detector
measures cross-fall, grade, grade change, twist and edge drop on the built surface and
puts the worst roads on the "needs a look" list.

At the three reported spots the measured surface went from 17 to 31% cross-fall and 13
to 29% grade change per metre to under 1% for both. In game, a car driven along the
reported stretch of Renovo Road (report 5) rolled up to 2.3 degrees instead of 17.9. It
kept all four wheels on the road, where before it had one or more wheels off it in 35%
of the samples.

## Question

The owner reported bumpy hillside roads, especially curves, in reports 5, 6 and 26 of
the second play session (`local/reports/2/`):

- reports 5 and 6: Renovo Road, Allison Township, (-1929, 2223) and (-1970, 2295);
- report 26: Farrandsville Road above the river, (548, 416).

Spike 13 measured them (0.2 to 0.5 m steps, up to 0.9 m tilt across the carriageway)
but did not fix them.

Pass mark: a car drives these roads without being tipped or bounced. The rules are
general, with no special cases by place. Traffic still drives the roads. No regression
at bridges, level crossings or junctions.

## Cause (measured offline on the build, before any change)

Measurements were made on the pickled pipeline state just before the road meshes
(`local/spikes/road-measure/capture.py`, `stages.py`, `spot.py`, `attrib.py`).

- The smoothed centreline profile P is smooth:
  - grade change p99 0.6% per metre;
  - 0.15% of stations over 1% per metre.
- The draped surface was not:
  - grade change p99 2.8% per metre;
  - 5.2% of stations over 1% per metre;
  - cross-fall p99 11%.

  All the roughness came from the drape rule `max(T, P - 1 m)`.
- Cross-sections at the three spots show the same pattern:
  - the downhill half of the carriageway lies 0.4 to 2 m under P, in a sawtooth with
    the 12.5 m period of the grid;
  - the surface hits the 1 m hold floor.
  - Another road runs 21 to 27 m away and 7 to 11 m lower: Renovo Road over residential
    way 11868777; Farrandsville Road over a service road.
- Which stage left the ground under the carriageway more than 0.2 m below P (samples at
  the centre and both wheel tracks, whole map):

  | Stage | Samples |
  |---|---|
  | Grading itself (grid nodes owned by the nearer, lower road; blends) | 13,629 |
  | The rail regrade after the roads | 3,340 |
  | The settle of the lower road | 2,038 |
  | The airfield | 201 |
  | Rail settle | 79 |

  At reports 5 and 6 the settle of the lower road and the rail regrade dominate. At
  report 26 it is grading.

The 12.5 m grid cannot hold two road beds a cell or two apart. Spike 10 already said
so for the retaining faces. The new finding is that the drape turned that conflict into
tilt and twist across the carriageway, not only into faces beside it.

## What was built

### 1. Level cross-sections (`saearth.generate._roaddrape`, `_roadmesh._build_level`)

`build_road_meshes(..., drape=True, section="level")` is the new default.

- Every road piece keeps its own heights: the smoothed profile plus the 5 cm lift,
  level across each cross-section.
- Road pieces are no longer clipped at the terrain triangles, except near level
  crossings (section 9). Surface triangles went from 432k to 130k.
- `settle_ground_under_roads(..., section="level")` sinks the ground under every road
  triangle to at most the profile (`LEVEL_RISE_M = 0`; the follow rule allowed 1 m).
- Path heights: `centre_heights(..., level=True)` returns the profile, so the path nodes
  lie on the drawn surface by construction (tested).
- `section="follow"` keeps the spike 10 rule. The spike build has
  `--road-section follow|level`.

### 2. Verges instead of vertical faces (`_roaddrape.verge_feet`)

Each outer edge vertex more than 3 cm above the ground gets a verge:

- One outward normal per boundary vertex (the mean of its outer edges).
- From that vertex, a slope falls 1 in 2 (`VERGE_RUN`) along the normal until it meets
  the ground. The search runs in 0.5 m steps and interpolates where the slope crosses
  the ground.
- The foot runs 0.3 m further, under the terrain, so no seam shows.
- The search stops 0.5 m short of any other road surface. It reads a sampler of all
  road and deck triangles, so a verge never covers another carriageway.
- The search also stops at 8 m of verge (`VERGE_MAX_M`). Beyond either stop, the
  remaining drop is a vertical retaining face hung from the verge's foot. The face is
  as before, but shorter.
- Verges are drawn with the stock `bank` ground look (`roadlook.VERGE_LOOK`) and
  collide as grass: they are green in the vertex colours, and
  `surfaces.road_face_surfaces` gives green faces `BANK`.

Lock Haven:

- 165k verge triangles;
- 1,934 edge points whose verge could not reach the ground;
- skirt triangles 4.8k (3.8k before);
- zero-area collision faces left out: 968 (1,511 before).

### 3. Ribbons densified where the grade turns (`_roadmesh.MESH_GRADE_TOL`)

The ribbon station list now also keeps a station where the profile grade has changed by
more than 0.5% since the last kept station.

- Before, with only the 6 m station step, a vertical curve of 1% per metre was drawn as
  6% kinks every 6 m.
- Curves in plan were already densified by heading (2 degrees).

### 4. Grade change limited (`_roadgrade.limit_grade_change`)

- After the Gaussian along each stroke, any sample whose grade changes by more than
  0.8% per metre (`GRADE_CHANGE_MAX`) gets a further 10 m Gaussian.
- The extra smoothing is blended in with a weight that fades over one sigma.
- It repeats up to 30 times, and the ends stay fixed.
- It acts mostly on service roads and tracks with the short default sigma on steep
  ground.

No grade limit was added. Capping grade would mean deep cuts and fills; the profile
p99 grade is 19% and the maximum 46%. This is the owner's call.

### 5. Overlapping carriageways aligned (`_roadgrade.align_overlaps`)

With each road level on its own profile, a slip road overlapping its main road at
another height left a step where they overlap. Before, both followed the same
terrain. The new rule:

- A graded road whose carriageway overlaps, or comes within 3 m of, a stronger road's
  carriageway takes the stronger road's height there. The road must run within 30
  degrees of it and be within 2 m in height.
- Strength order: class (by sigma), then main road over link, then width, then ID.
- The correction is smoothed (8 m) and fades out over 10 m at the road's ends, so
  junction heights stay shared.
- Roads are done strongest first.
- A sample beyond the other road's end (a continuation through a joint) does not count.

Effect: cross-fall over 5% fell from 0.26% to 0.06% of stations; edge drops over
0.3 m fell from 0.54% to 0.30%. These numbers come from the slip roads at the Paul Mack
and US 220 interchanges.

### 6. The ride detector (`saearth.generate.roadride`) and findings

- `surface_sampler(triangles)`: the highest non-vertical triangle above a point, like a
  downward line test. It is binned, and can be capped below a height so a deck over the
  road is skipped.
- `measure_ride(graph, profiles, top, ground)` samples every vehicle edge every 1 m.
  At each station it reads the drawn surface at the centre and at the outer wheel
  tracks (half width minus 0.5 m, at most 3.5 m). It gives:
  - cross-fall;
  - grade;
  - grade change per metre;
  - twist per metre (change of cross-fall);
  - edge drop: surface 0.5 m inside the edge minus the higher of the surface and the
    ground 0.5 m outside.

  Stations within the widest road plus 2 m of a junction node (3 or more edges) are
  left out, and so are surfaces more than 1.5 m above the road's own profile.
- Limits (own choices):
  - cross-fall 5%;
  - grade change 1% per metre;
  - twist 1% per metre;
  - edge drop 0.3 m.

  `RideReport.summary()` gives percentiles and the share of stations over each limit.
- `analysis.detect_rough_roads` writes one `rough_road` finding per edge that is over a
  limit for at least 8 m in all, or 4 times over a limit anywhere. Each finding is at
  the edge's worst station, has a stable ID from the edge ID only, and states the
  numbers in a fixed template (names only in `data`).
- The spike build prints a `ride:` summary in the road line and writes
  `road-ride.json`: summary plus the 40 worst edges. The findings go to
  `findings.json` with the others.
- `detect_retaining_walls` now measures against what lies beside the road: the verge
  where there is one, else the ground.

### 7. Plugin: `zline` and `drive` (`plugin/README.md`)

- `zline <name> x0 y0 x1 y1 step`: the game's vertical line test every `step` metres,
  logging each hit height and the vertical part of the face normal.
- `drive <name> m/s x0 y0 x1 y1 ...`: steers the player's vehicle through the points.
  Each frame it sets the speed vector and the yaw rate only, so roll and pitch are the
  physics' own. Every 0.25 s it logs:
  - position;
  - ground;
  - roll and pitch;
  - vertical speed;
  - wheels touching the ground (`CAutomobile::m_nNumContactWheels`).
- `run_unattended.py` budgets time for both.

### 8. Level-crossing barriers

The barrier pairs stood on the terrain height at the crossing. With level sections the
ground there is sunk about 0.3 m under the road. In the first after-run, one arm at each
of crossings 2 and 3 dropped through the world when it lowered for a train (logged
z -2,600 and -9,400). Barriers now stand on the road surface less the lift, as before
(`realterrain.rail_ground`).

The barrier fix was not enough: arms still dropped (section 9 and "Still wrong").

### 9. Level crossings follow the rail bed (`_roaddrape.crossing_weight`)

The rails cross the road on their own grade, so a level cross-section left one rail
standing proud of the road and buried the other. This was seen in game:
`compare-19/crossing_3_level_vs_follow.png`, left picture.

- `GradeResult.crossings` keeps each level-crossing pin as (x, y, flat length +
  `CROSSING_REACH_M` 6 m).
- Within that radius the road follows the graded ground (the `"follow"` rule, clipped
  at the terrain), easing back to level over `CROSSING_RAMP_M` (15 m).
  `_roadmesh._follow_at_crossings` does this for the surface, `centre_heights` for the
  path nodes, and `settle_ground_under_roads` for the allowed rise.
- After the change the rails sit flush in the road on both sides (crossing pictures).

## Numbers, whole map (offline, on the built triangles)

Lock Haven, 3,136 measured edges, 211k stations 1 m apart. "Before" is the build of
this morning, the same as `HEAD`. Script: `local/spikes/road-measure/ridemesh.py`,
results in `ride_before.json` and `ride_final.json`.

| Measure | Before | After |
|---|---|---|
| Cross-fall over 5% | 2.99% of stations | 0.063% |
| Cross-fall p99 / max | 11.2% / 42% | 0.77% / 35% |
| Grade change over 1%/m | 5.17% | 0.36% |
| Grade change p99 / max | 2.95 / 36 %/m | 0.68 / 24 %/m |
| Twist over 1%/m | 2.22% | 0.31% |
| Twist p99 | 1.66 %/m | 0.45 %/m |
| Edge drop over 0.3 m | 1.47% | 0.30% |
| Edge drop p99 / max | 0.73 / 6.6 m | 0.26 / 5.2 m |
| Grade p99 / max | 20.5% / 62% | 19.4% / 46% |
| Edges over a limit somewhere | 1,437 | 375 |
| `rough_road` findings (8 m or 4 times rule) | 494 | 98 |
| `grade_break` findings | 62 | 14 |
| `retaining_wall` findings | 13 | 10 |
| All findings | 211 | 266 (98 of them the new `rough_road`) |
| Road surface + skirt + verge triangles | 432k + 3.8k + 0 | 130k + 4.8k + 165k |
| Zero-area collision faces left out | 1,511 | 968 |

The edge drop median rose from 5 to 13 cm, and its p90 from 7 to 25 cm. That is the
verge: 0.5 m out on a 1 in 2 slope is 25 cm down. It is a slope, not a step.

## Numbers at the reported spots and three detector-chosen curves (offline)

Largest value within 40 m. The three curves are the routed hillside curves (at least 20
degrees of turn over 30 m) with the worst cross-fall before, 400 m or more from the
report spots and from each other (`pick.py`):

- curve1: Armenta Drive, (-1361, 1341);
- curve2: Oak Hollow Road, (2205, 2748);
- curve3: Shirk Hollow Road, (1499, 1421).

Each cell gives before / after.

| Spot | Cross-fall | Grade change (%/m) | Twist (%/m) | Edge drop (m) |
|---|---|---|---|---|
| Report 5 | 17.3% / 0.09% | 29.1 / 0.31 | 6.8 / 0.08 | 3.69 / 0.46 |
| Report 6 | 23.4% / 0.18% | 20.3 / 0.44 | 6.4 / 0.15 | 3.42 / 0.99 |
| Report 26 | 31.4% / 0.55% | 13.5 / 0.94 | 15.3 / 0.40 | 2.15 / 0.96 |
| curve1 | 14.2% / 0.35% | 16.8 / 0.52 | 2.6 / 0.27 | 2.19 / 0.27 |
| curve2 | 15.9% / 7.9% | 11.5 / 4.9 | 2.7 / 2.5 | 1.21 / 1.15 |
| curve3 | 12.8% / 1.9% | 4.9 / 3.2 | 2.0 / 0.94 | 0.28 / 0.30 |

curve2 is not fixed: its worst stretch is the acute fork where Oak Hollow Road leaves
secondary way 11875283 at node 106423115. The two ribbons overlap there at different
heights and the overlap rule does not catch it. It is listed as a `rough_road` finding.

## What was run in game

Every run was unattended and muted through `tools/spikes/run_unattended.py`. `tasklist`
showed no `gta_sa.exe` before each.

- `ride-before`: the build of this morning (installed at 06:28, `HEAD` code) with the
  new plugin. Shot list: `local/spikes/road-measure/ride.shots.txt`, generated by
  `rideshots.py`. For each of the 6 spots:
  - `hold` there;
  - a `zline` across the road and along the right lane (60 m);
  - four fixed cameras (along, ahead, both sides);
  - then a `drive` of 140 m in the right lane at 12 m/s in a Primo (547).

  An earlier copy (`ride-before-v1`) had the drives between the pictures, and a parked
  test car blocked one view. It was rerun with the drives last.
- `ride-after-groups`: an intermediate build (overlap rule ranked links by ID only),
  with shot groups `roads,drape,rail`. No fault. It showed the falling barrier arms
  (section 8).
- `ride-after-v2`: level code before section 9, with the first barrier fix. No fault.
  The barriers were missing: the fix had put them 134 m up, because it mixed sea-level
  heights with datum heights.
- `ride-after-rail-v1`: the same with the datum fixed, groups `rail` plus three crossing
  cameras. No fault. One rail stood proud of the road at crossing 3, which led to
  section 9. Arms dropped at crossings 1 and 3.
- `ride-after`: the final build, the one left installed in the work copy:
  - shot groups `roads,drape,rail`;
  - three crossing cameras;
  - the same ride list as `ride-before`.

  37 minutes, no fault. Trains passed all three crossings, the barriers were present
  (4 at each) and lowered. One arm at crossing 3 dropped through the world after a car
  waiting 4.8 m from the crossing point drove on into it as it came down.

Pictures before and after side by side: `local/shots/compare-19/`.

- Road pictures: `ride-before` and `ride-after`.
- `crossing_N`: `rail5` (spike 17) beside the final camera.
- `crossing_3_level_vs_follow`: the rail standing proud in `ride-after-rail-v1` beside
  the final build.

## Seen in game

In-game numbers from the drives and line tests. Script: `gamelog.py`; results in
`game_before.json` and `game_after.json`. The first 2 s of each drive (turning onto the
route) are left out. Each cell gives before / after.

| Spot | Roll max (deg) | Roll p90 (deg) | Largest pitch change in 0.25 s (deg) | Largest vertical speed change in 0.25 s (m/s) | Samples not on 4 wheels | Cross-slope at the spot (line test) |
|---|---|---|---|---|---|---|
| Report 5 | 17.9 / 2.3 | 15.5 / 1.7 | 19.6 / 0.4 | 4.9 / 0.05 | 35% / 0% | 0.1% / 0.0% |
| Report 6 | 28.7 / 3.5 | 19.1 / 2.4 | 23.4 / 2.6 | 4.8 / 1.3 | 49% / 5% | 2.2% / 0.0% |
| Report 26 | 9.1 / 2.2 | 4.6 / 2.0 | 16.8 / 1.0 | 1.8 / 0.2 | 3% / 0% | 10.3% / 0.0% |
| curve1 | 11.3 / 2.4 | 9.0 / 2.2 | 8.8 / 3.7 | 1.7 / 0.4 | 11% / 5% | 17.3% / 0.0% |
| curve2 | 6.6 / 8.8 | 4.5 / 5.1 | 7.2 / 7.9 | 1.2 / 1.0 | 0% / 3% | 15.2% / 0.1% |
| curve3 | 3.1 / 6.6 | 2.7 / 3.1 | 3.2 / 3.9 | 0.5 / 0.7 | 0% / 0% | 8.2% / 0.9% |

Along-lane line tests (grade change per metre, largest within 30 m of the spot):

| Spot | Before | After |
|---|---|---|
| Report 5 | 24% | 0.35% |
| Report 6 | 24% | 0.21% |
| Report 26 | 19% | 1.3% |

- **Reports 5, 6 and 26** are fixed by every measure. Before, the car on Renovo Road
  rocked between 1 and 18 degrees of roll with a 12.5 m rhythm, pitched up to 20 degrees
  in a quarter second and lost wheel contact in a third to a half of the samples. After,
  it holds about 2 degrees of roll, which is the steering on the curve. On report 6's
  stretch two samples with 3 wheels down and a 3.5 degree roll remain. In the previous
  run of the same map (`ride-after-v2`) there was a single 6.6 degree spike there.
  Whether these are a surface kink or contact with traffic was not established:
  traffic was driving the same lane.
- **curve1** is fixed.
- **curve2 and curve3** are roughly as before in the drive: single roll spikes of 6 to
  8.5 degrees, while their cross-slope at the spot went from 15 and 8% to 0.1 and 0.9%.
  curve2 is the fork described above. On curve3 the steady pitch of up to 7.8 degrees
  over 3 s is the real 13% climb, which before was broken into steps. Its 6.6 degree
  roll spike is single and unexplained.
- **Pictures** (`compare-19/r5_*`, `r6_*`, `r26_*`, `curve1_*`): before, the kerb lines
  and centre lines visibly kink every cell on the hillside curves (r26_along, r6_along).
  After, they run smoothly. The downhill edge has a grass verge where before the road
  hung over a face or followed the ground down.
- **Traffic** drives all six stretches in the after pictures; cars in lane on r5_side,
  r6_along and r26_along. Path node heights are the profile (tested offline).
- **Bridges and grade separations** (`ride-after/abutment_*`, `jay_bridge_side`,
  `p_worst_paulmack`, `p_worst_mwaylink`):
  - the approaches meet the decks with no step seen;
  - all probes landed the player standing on a surface.
- **Junctions and flat streets** (`flat_*`, `onroad*`, `above*`): flush, no z-fighting
  seen, traffic in lane.
- **Level crossings** (`crossing_1` to `crossing_3`): track flush in the road, barriers
  standing. Cars waited at the barriers (the `stop` flag set for cars 14 to 30 m out)
  as in spike 17.

## Inferred, not seen in game

- That traffic follows the new heights well everywhere: path heights equal the drawn
  profile by construction and in a test. Only the six stretches and the standard road
  shots were looked at.
- The verge's collision surface (grass) is from the vertex colour rule (tested
  offline). No line test reported its surface id.
- Whether the remaining roll spikes on report 6, curve2 and curve3 are road kinks or
  traffic.
- That nothing else in the 98 `rough_road` findings is worse in game than it was. They
  are listed, not checked one by one.

## Still wrong or open

- **Verge look.** The `bank` texture is brighter and browner than the tinted lawn and
  field around it, so verges read as a strip, most visibly in town (compare-19/curve1_along).
  A verge that takes the ground look and vertex tint of the cells under it is the fix.
- **Retaining faces** are still there where two roads are stacked closer than the verge
  needs (1,853 edge points; Renovo Road and Upperhill Drive among them). Each face is
  now below a verge, so it is shorter.
- **Acute forks** (curve2), a few service roads overlapping others (way 1123472225 at
  (-1894, -511), 24% cross-fall over 25 m), and primary links at two interchanges still
  show cross-fall or drops. All are `rough_road` findings.
- **Grade is not limited.** The steepest graded road is 46%, p99 19%. Deciding a cap is
  the owner's call.
- **Barrier arms dropping through the world.**
  - After the change: one arm fell in each of the three after runs that had trains at
    the crossings (`ride-after-groups`: crossings 2 and 3; `ride-after-rail-v1`:
    crossings 1 and 3; `ride-after`: crossing 3).
  - Before: no arm fell in either before run (`rail1`, which had no train near a
    crossing, and `rail5`, which had 22 train samples within 20 m).
  - Each logged fall followed a car standing within about 5 m of the crossing point as
    the arm came down. In the final run the car pulled forward into it.
  - Barrier heights and the ground around the barriers are the same as before (checked
    offline). Cars stood on or next to the crossing more often in the after runs:
    12 of 32 train samples in `ride-after-rail-v1`, against 1 of 32 in `rail5`. The
    surface at the crossings did change: the rail stood proud until section 9, and
    the road follows the bed after it.
  - Whether this is a regression or chance in traffic was not established.
- **Vehicle path nodes** went from 5,238 to 5,221 (pedestrian nodes from 5,278 to
  5,288). The cause was not looked into.
