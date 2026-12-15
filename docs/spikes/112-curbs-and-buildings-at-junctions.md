# Spike 112: sidewalk curbs jutting into junctions, and buildings in the street

Date: 2026-12-15. Engine: `main` at a83d290 (generator 39). Nothing in the engine was
changed; this note finds and measures. Asked for by the owner after his first play of
the generator 39 Bellefonte map: "sidewalk curbs sometimes generating partially into
streets where streets connect ... the sidewalk thing appears everywhere. It's just mostly
apparent on more dense cities", and "buildings sometimes crossing over into the street,
and when we have a lot of tight one way alleys and things like that, traffic can
struggle". On the buildings he added the same day: "The problem is that traffic spawns
through these buildings or gets stopped up. I have been letting it go since the solution
proposed so far has been to delete buildings which I don't want to do", "There must be a
middle ground somewhere", and named the Castanea fire hall on the Lock Haven test map as
a mild, isolated case.

Below, **measured** means computed offline from a stored build, **seen** means looked at
in game pictures by the assistant, **inferred** means neither.

## What was run

- **Offline**, read only, from the stored streets cut of four generator 39 builds
  (`<map>/build/stages/streets`: the road graph, the drawn road surface, the streetscape
  triangles, the kept buildings): Bellefonte, Lock Haven and Cochem in the dev library,
  and the largest test map in its private library `local/rust/night-lib-cork`. The
  scripts are untracked, in `local/junctions/` (`analyze2.py` curbs per junction,
  `shortedge.py` what makes the short edges, `buildings.py` buildings on roads,
  `swbuild.py` buildings on sidewalks, `carlog.py` the logged traffic, `common.py` a plan
  drawing of any spot, `shots.py` the shot lists). No map was built and no library was
  changed.
- **In game**, muted and unattended (`tools/spikes/run_unattended.py`), only in the
  throwaway copy `local/spikes/night/work-copy`. Bellefonte was installed there from the
  dev library first (the copy held an older build; after the install `installed` shows
  the library's hash `6317e9c27b...`), later Lock Haven (`f358fcd487...`, the library's). Four runs,
  every log with `audio muted`, `game state 9`, `shots done` and no FAULT:
  - 93 pictures of 33 junctions on Bellefonte: 26 the script ranks worst or typical, 3
    of a second measure that turned out to be wrong (below), 4 the script calls clean.
    Each from above and from street level along two of its streets.
  - 96 pictures of traffic: 8 places on Bellefonte watched for about 2.5 minutes each
    (12 pictures 10 s of game time apart from a raised corner, and after each the
    plugin's `cars` log of every vehicle within 45 m: place, speed, driver).
  - 9 pictures of three buildings in a street on Bellefonte.
  - The fire hall on Lock Haven: 3 pictures and a 9-picture traffic watch.
- Pictures: `local/shots/junctions-bellefonte/` (the junctions, with `_sheets/`;
  `traffic/`, `buildings/` and `firehall/` hold the other three runs, `plans/` the
  drawn plans, `views.txt` what each picture is of).

## 1. The curb fault

### What it is (seen)

At the corner where two streets meet, the raised sidewalk does not stop at the corner.
A wedge of it, with its curb, carries on into the mouth of the side street or across
the lane of the main street. On a plain T of two streets it is two pointed corners that
narrow the side street's mouth by about a metre each. Where the junction is staggered or
a street comes in at an angle, it is a curbed tongue several metres long lying across
the lane. The street-name sign often stands on the tip.

It is unmistakable in `c06_low1.png` and `c06_top.png` (a plain T), `c04_low1.png` and
`c03_top.png` (a tongue across the street), `c16_low1.png` (a cross, both near corners
over the white edge line) and `c08_low1.png` (the town center). The junctions the
script calls clean look right (`k01_*`, `k02_*`), with one reservation (below).

### How it is made (read in the code, replayed offline)

1. **A short piece of street beside the junction.** Where a mapped crosswalk or
   sidewalk line meets the street a few metres from the corner, the road graph has a
   node there, so the street's first edge is only 3 to 9 m long. On Bellefonte 59 of the
   65 faulty junctions with a short edge have it for that reason, on Lock Haven 71 of
   79 (`shortedge.py`). That is why it "appears everywhere" a town has its crosswalks
   mapped, and more so in dense places.
2. **The road ribbon of that short edge ends inside the junction.**
   `_roadmesh._junction` works out how far back from the node each street's ribbon must
   end so that it does not end inside its neighbour's carriageway, and then caps that at
   `SETBACK_EDGE_FRACTION` (0.45) of the edge's length. A 6.8 m edge is cut back 3.1 m
   where 4.8 m was needed. The junction's fill polygon is drawn from the ribbon ends, so
   its outline gets a spike that runs into the junction and back.
3. **The outline keeps the spike.** `_roadmesh._boundary_edges` takes every triangle
   edge that no second triangle shares as the road's outline. Pieces that overlap are
   not merged, so an edge that lies inside another piece's surface is still "outline".
4. **The sidewalk is laid along that outline.** `streetscape._sidewalk_chain` checks
   each outline segment only by probing outward from its midpoint, gives a whole run one
   width (the median of its segments), and places the strip's corners with mitred
   offsets (`bridges.offsets`, up to twice the width at a sharp turn). At the spike the
   strip's corners land on the carriageway.

A second, rarer cause needs no short edge: **where two streets leave at an acute
angle**, the sidewalk in the wedge between them keeps its full width to the tip, and
the tip lies on the other street (same function, the single run width). It is most of
what Cochem shows (`plans/cochem_1046_-1146.png`).

The build reports the cap as a count (`setbacks_capped`, 448 ribbon ends on
Bellefonte) and nothing else: no finding names a curb on a road. The findings that
exist at junctions (`junction_step`, `rough_road`) are about heights.

### How often (measured)

A junction is a node where three or more vehicle roads meet. Counted as faulty: raised
sidewalk, curb or steps lying on the drawn carriageway, 0.3 m or more from its edge,
over 0.2 m2 or more (0.2 m grid, 16 m around the node).

| | Bellefonte | Lock Haven | Cochem | Largest test map |
|---|---:|---:|---:|---:|
| Junctions | 1,030 | 1,269 | 996 | 5,262 |
| Faulty | 72 (7 %) | 101 (8 %) | 53 (5 %) | 1,113 (21 %) |
| ... reaching 1 m or more into the road | 24 | 41 | 35 | 462 |
| ... reaching 2 m or more | 8 | 11 | 11 | 139 |
| ... lying where a car on its lane passes | 61 | 69 | 34 | 781 |
| T | 40 of 753 (5 %) | 38 of 807 (5 %) | 28 of 693 (4 %) | 798 of 4,103 (19 %) |
| Cross | 21 of 136 (15 %) | 42 of 290 (14 %) | 3 of 55 (5 %) | 89 of 303 (29 %) |
| Acute fork (a gap under 60 degrees) | 4 of 120 (3 %) | 17 of 143 (12 %) | 19 of 216 (9 %) | 133 of 619 (21 %) |
| Acute cross | 7 of 21 (33 %) | 4 of 28 (14 %) | 3 of 32 (9 %) | 93 of 234 (40 %) |
| Streets only (no alley or service road) | 49 of 225 (22 %) | 62 of 420 (15 %) | 40 of 251 (16 %) | 696 of 2,447 (28 %) |
| An alley or service road meets a street | 19 of 416 (5 %) | 34 of 449 (8 %) | 12 of 243 (5 %) | 381 of 1,372 (28 %) |
| Service roads only | 4 of 389 (1 %) | 5 of 400 (1 %) | 1 of 502 (0 %) | 36 of 1,443 (2 %) |
| A one-way branch | 14 of 157 (9 %) | 28 of 213 (13 %) | 29 of 164 (18 %) | 205 of 1,274 (16 %) |
| A branch edge under 9 m | 65 of 266 (24 %) | 78 of 338 (23 %) | 24 of 143 (17 %) | 867 of 2,261 (38 %) |
| No branch edge under 9 m | 7 of 764 (1 %) | 23 of 931 (2 %) | 29 of 853 (3 %) | 246 of 3,001 (8 %) |
| Capped set-back (the rule of step 2 replayed) | 65 of 279 (23 %) | 82 of 355 (23 %) | 28 of 142 (20 %) | 966 of 2,580 (37 %) |
| No capped set-back | 7 of 751 (1 %) | 19 of 914 (2 %) | 25 of 854 (3 %) | 147 of 2,682 (5 %) |

The median faulty junction has about 0.9 m2 of sidewalk on the road reaching 0.8 m in;
the worst reach 4 to 6 m. The shape of the junction matters less than the short edge:
with one, a quarter to a third of junctions are faulty, without one 1 to 8 %. Alleys
are not the cause; junctions of two real streets are the worst class, since those are
the ones with crosswalks.

**The counts are a floor.** The control the script called clean but which has a capped
set-back (`k03_top.png`, `k03_low1.png`) still shows small spikes and a pointed corner
at the curb line: the road outline is malformed there too, only by less than the
0.3 m this count asks for. The honest upper bound for "something odd at the corner" is
the capped set-backs, about a quarter of all junctions on the two Pennsylvania towns.

A second measure (sidewalk that is off the drawn road but inside a road's nominal
width) gave false alarms at T heads where a wide street ends on a narrow one
(`n01_*`), so it is not used.

### What traffic does there (seen, with the car log)

- **A plain T with the two corners** (East Bishop Street and Hughes Street,
  `traffic/w01_t00.png` to `w01_t11.png`): car after car turning right out of the main
  street runs onto the jutting corner and into the street-name sign on it and stays
  there with its wheels spinning; four different cars in 2.5 minutes, each for 20 to
  40 s, others waiting behind. The log has six cars standing 30 s or longer.
- **A staggered T with a tongue** (Blanchard Street and East Logan Street, `w02_*`):
  cars mostly pass; one collision in the mouth, two pedestrians run over at the corner.
  No car stood for 30 s.
- **A plain T with smaller corners** (East Bishop Street and Hamilton Street, `w03_*`):
  nothing stuck in 2.5 minutes.
- **An acute junction with a one-way street** (Pine Street, South Spring Street,
  `w04_*`): a queue of six to seven cars builds on the one-way street and a car spins
  in the mouth; seven cars stood 30 s or longer. Whether the curb or the angle does
  it cannot be told from the pictures.
- **The town center's five-way** (High Street and Allegheny Street, `w05_*`): one
  car in view on average; nothing to see.

So the fault is not only a look: at the worst plain junction it stops traffic over and
over. The sign on the tip is part of the obstacle.

### Candidate fixes (none tried)

All are general rules; none needs a map's name.

1. **Do not let a crosswalk node shorten the set-back.** Work out the junction's
   ribbon ends along the street as a whole (through nodes where only two vehicle edges
   meet and the width does not change) instead of per edge, so the cap of step 2 only
   bites where the next real junction is close. It removes the cause for about nine in
   ten cases on the US towns. Risks: it changes the road surface of every map (a
   generator step), the junction-height zones and traffic-light spots read the same
   set-backs, and two real junctions a few metres apart (the 3 to 12 "next junction"
   cases a map) still need the cap or a merged junction.
2. **Take the road's outline from the merged surface.** Build the curb line from the
   union of the drawn pieces instead of from unshared triangle edges, so nothing inside
   another piece counts as outline. It also cures the small spikes of the control
   junction and helps verges and skirts, which read the same outline. Risks: a robust
   polygon union on every map's road surface (time, edge cases at overlapping
   carriageways), heights for the new corner points, and again every map's bytes.
3. **Guard the sidewalk itself.** In `_sidewalk_chain`: a width per vertex instead of
   one per run, the strip's corners tested against the carriageway (not only the
   midpoint probe), the mitre held to the width at re-entrant turns, and a run ended
   before a spike. The smallest change, and the only one that also covers the acute
   wedge. Risks: it hides the symptom and leaves the malformed road mouth; corners may
   lose a short piece of sidewalk; the sign and the lamp that stand on the corner are
   placed from the same strips and must follow.
4. **Round the corner.** A real corner radius between the two curbs would also give
   turning cars room. The largest change (junction fill, sidewalk, crosswalk, signs);
   named for completeness.

Order suggested by the counts: 3 is cheap and stops cars hitting curbs on every map;
1 removes most causes; 2 is the thorough one. Which to do, and whether as one generator
step, is the owner's call.

## 2. Buildings in the street

### What was already known

- The lane spacing of the stock game is 5.4 m, read from the executable (spike 10;
  `docs/research/road-width-and-markings.md`): a two-way street's lanes run 2.7 m
  either side of the path line. Since spike 10 every street that carries traffic is
  drawn at least 8.2 m wide (`roads.widen_for_game_lanes`), called there a stopgap, "a
  per-map lane spacing set from the plugin is the planned fix". The research page
  already says the widening "makes dense old street grids eat into the building plots
  beside them".
- Spike 46 counted the buildings on a carriageway on Bellefonte (69) and Lock Haven
  (43), sorted them by cause and left them as findings with no rule ("trimming roads or
  nudging mapped buildings would hide real mapping faults").
- The build lists each as a `building_on_road` finding whose two offered fixes are
  "Remove the building" and "Remove the road piece" (`analysis.detect_buildings_on_roads`).
  That is the "delete buildings" answer the owner does not want.
- `KNOWN_ISSUES.md` tells users that the streets "will not be made narrower".

### The fire hall (measured; seen)

The building of the story place "Castanea Fire Hall" on Lock Haven
(`gers:2a79b336-...`, 470 m2) beside Lower Creek Road, an unclassified two-way road.

- Its east corner reaches **0.8 m into the drawn carriageway along 6.5 m** of road,
  across the line of the sidewalk.
- The road is drawn **8.2 m** wide; its mapped width is **5.5 m** (the class default;
  no width tag). At the mapped width the corner stands 0.5 m **outside** the road. So
  the overlap comes from drawing the road wider than it is, not from the centerline or
  the footprint.
- The far side is free: no building within 15 m of the far curb.
- The wall is 3.3 m from the path line. A car on the near lane has its center at
  2.7 m and its body to about 3.75 m, so traffic brushes the corner by up to 0.5 m; the
  lane's center line is not inside the wall.
- The place's door (1168.8, -748.4) is on another face, 10 m from the corner.
- In game (`firehall/firehall_low1.png`, `firehall_low2.png`, `firehall_top.png`, and
  `firehall_t00.png` to `t08.png`): the brick corner stands on the roadway with no
  sidewalk left in front of it, and the place's red marker lies on the carriageway beside
  the wall, in the near lane. In about 2 minutes, 40 car sightings: every car passes,
  most by holding toward the middle; one taxi is nose-on to the corner in one picture and
  gone in the next. No car stood for 30 s. A mild case, as the owner said.

### The distribution (measured)

A site is one building against one road piece, counted when the footprint reaches more
than 0.5 m into the drawn carriageway (the finding's own tolerance; the build's count
is per building, so a little lower).

| | Bellefonte | Lock Haven | Cochem | Largest test map |
|---|---:|---:|---:|---:|
| Buildings kept | 7,475 | 5,563 | 5,145 | 48,265 |
| Sites (buildings) | 79 (63) | 51 (42) | 1,147 (864) | 3,512 (2,693) |
| On a street with traffic / on a service road or track | 25 / 54 | 3 / 48 | 1,099 / 48 | 2,850 / 662 |
| Cause: only the drawn width is too wide (clear at the mapped width) | 21 (27 %) | 2 (4 %) | 553 (48 %) | 2,068 (59 %) |
| Cause: overlaps at the mapped width too | 37 (47 %) | 37 (73 %) | 550 (48 %) | 1,130 (32 %) |
| Cause: the road runs through or under the footprint | 21 (27 %) | 11 (22 %) | 29 (3 %) | 224 (6 %) |
| A canopy over the road (meant) | 0 | 1 | 15 | 90 |
| Depth into the road, median / 90 % / most (m) | 0.9 / 1.6 / 2.6 | 0.8 / 1.4 / 2.1 | 1.6 / 2.8 / 3.8 | 1.2 / 2.5 / 3.8 |
| Length along the road, median (m) | 10 | 13.5 | 11.5 | 10.5 |
| Wall to wall under 8.2 m / under 6.8 m / under 5 m | 19 / 11 / 6 | 15 / 13 / 8 | 842 / 515 / 71 | 1,872 / 977 / 195 |
| Traffic streets: the wall is inside a lane car's body | 25 | 3 | 1,066 | 2,807 |
| Traffic streets: the lane's center line is inside the wall | 6 | 1 | 627 | 1,291 |

"Overlaps at the mapped width too" cannot be split further offline. All but five of
those roads have no width tag, so "mapped width" is the class default (6 m for a
residential street); in an old town the real street is narrower than the default, which
is a third cause beside a centerline that is off and a footprint that is off. The
wall-to-wall row shows it: on Cochem three quarters of the sites have less than 8.2 m
between the two rows of houses, and half less than 6.8 m. No sideways shift helps
there.

### What each rule would clear (measured; "clear" means no longer over 0.5 m)

Share of all sites, and in brackets of the sites on streets with traffic.

| Rule | Bellefonte | Lock Haven | Cochem | Largest test map |
|---|---:|---:|---:|---:|
| (a) Narrow that stretch to the least width with stock lanes (street 8.2 m, one-way 2.8 m, service road 3.0 m) | 28 % (0 of 25) | 51 % (0 of 3) | 3 % (18 of 1,099) | 8 % (12 of 2,850) |
| (a) The same with the lanes 4.0 m apart: two-way street 6.8 m | 49 % (17) | 55 % (2) | 32 % (353) | 43 % (1,260) |
| (a) A one-lane pinch: street 2.8 m | 59 % (25) | 57 % (3) | 90 % (1,021) | 87 % (2,774) |
| (b) Shift the road up to 1 m where the far side is free | 61 % (20) | 73 % (2) | 19 % (201) | 33 % (915) |
| (b) Shift up to 2 m | 68 % (23) | 75 % (3) | 26 % (277) | 43 % (1,233) |
| (a) with stock lanes, then (b) up to 1 m | 66 % (20) | 75 % (2) | 20 % (210) | 36 % (918) |
| (c) Drop the sidewalk on that side | 0 | 0 | 0 | 0 |
| (d) Clip the footprint, at most 1.5 m deep and 15 % of the building | 66 % (21) | 73 % (2) | 46 % (500) | 54 % (1,528) |
| (d) Clip the footprint, any depth | 73 % (25) | 76 % (3) | 96 % (1,079) | 91 % (2,813) |

What is left after the best rule in every column is the roads that run through or
under a building (drive-throughs, passages, garages) and the canopies; they need their
own answer (a passage, or no traffic).

Notes on the rules:

- **(a) Narrowing with stock lanes does nothing for streets with traffic**: they are
  already at the 8.2 m the stock lanes need. It only helps service roads, which carry
  no traffic, down to a width the player's car still fits. Narrowing a street needs the
  lanes closer together first (rule e2) or one lane (e4).
- **(b) Shifting** fits the towns with room (it clears the fire hall) and fails in the
  old towns, where the far side is another wall. It moves the road off its mapped line,
  so everything keyed to the line (sidewalks, crosswalks, signs, the junction at each
  end) moves with it; a shift must fade out before the next junction.
- **(c) The sidewalk** never clears a carriageway site. It is its own, larger fault:
  132 buildings on Bellefonte, 112 on Lock Haven, 1,238 on Cochem and 5,167 on the
  largest map have 2 m or more of their outline under a drawn sidewalk. Dropping or
  narrowing the sidewalk where a wall stands on it would fix that look and costs
  nothing in traffic.
- **(d) Clipping** keeps every building and is the only rule that clears nearly
  everything, at the price of a slice: within 1.5 m and 15 % of the building for half
  to two thirds of the sites, more on Cochem. The clipped face is the street front, so
  the door, the shopfront and the name board on it move back with the wall if the clip
  happens before fronts are found (inferred from the order of the stages: fronts and
  doors are made from the kept outline; not tried). A mission marker or shop door that
  was placed from the old front would stand in the road if the clip came later. The
  roof of a pitched house is drawn on its rectangle, so a clipped corner needs the
  rectangle refitted. Clips over about 2 m (a quarter of Cochem's sites) leave odd
  buildings.

### Traffic at overlap sites (seen, with the car log)

- **South Water Street** (primary; a block reaches 2.6 m in along 9.5 m;
  `buildings/b01_low1.png`, `traffic/v01_t00.png` to `v01_t11.png`): three cars stand
  nose-first in the wall, half inside it, for the whole 2.5 minutes, with a queue
  behind them back to the signal. The log has a car whose center is inside the
  footprint in all 12 samples; eleven cars in all stand for 30 s or more, most of them
  for the whole watch. Whether the first car was
  created inside the wall or drove into it is not known: it was there when the
  camera arrived.
- **Railroad Street** (a house 1.8 m in along 6.5 m, on a bend; `v02_*`): cars brake
  and swerve at the pinch, two collisions and a pile-up of four in 2.5 minutes,
  pedestrians run over on the far sidewalk.
- **Lee Street** (a garage and a house 1.4 m in along 13 m; `v03_*`): light traffic;
  two of about ten cars hit the garage corner and spin (smoke), the rest pass.

So the owner's words are confirmed for the "stopped up" half. A car appearing inside a
wall was not caught in the act.

### Traffic-only measures (read in the code; none tried)

How the paths are made today: `build/terrain.py` turns every street edge of the
traffic classes into one path edge on the road's centerline with 1 + 1 lanes (one-way:
its lanes one way), `spawn_probability` 15 and the class's traffic level
(`pathnodes.VehicleEdge`). Service roads and tracks get no car path at all. The game
puts a car (lane offset + lane) x 5.4 m to the right of the path line; the plugin
already redirects all 26 reads of that 5.4 for left-hand maps (`plugin/src/lanes.cpp`).

- **e1. Shift the path line, not the road.** The path line need not be the
  centerline. Moving it away from the wall by the overlap moves both lanes. Costs
  nothing drawn. Room: only 0.35 m before the far lane's car reaches the far curb on an
  8.2 m street, so alone it clears few sites; with the far sidewalk given up, or with
  (b), more. Unknown: how cars take the kink at each end of the shifted stretch.
- **e2. Lanes closer together, per map, from the plugin.** The reads are already
  found and patched as a set; pointing them at 4.0 instead of 5.4 would let a two-way
  street be 6.8 m (row "(a) lanes 4.0 m apart": a third to a half of all sites, and
  streets close to their real width everywhere). It is the fix spike 10 planned.
  Unknown, and all of it needs the game: whether oncoming cars clip each other (stock
  cars are about 2.1 m wide, trucks and buses more), what the same constant does in the
  places that pick a road edge by distance, parked cars, and the siren pull-over. It is
  one number per map, not per street.
- **e3. No new cars on that link.** `spawn_probability` 0 (or a low traffic level) on
  the nodes of the stretch. Cars would not appear in the wall but would still drive
  into it, so it answers "spawns through buildings" and not "stopped up". Unknown:
  whether 0 is honored for cars (the stock files use 15, 7, 2 and 1 on car nodes; test
  11 of the path research was never run).
- **e4. One lane through the pinch.** Written as a one-way link, a car runs on the
  path line and needs 2.8 m, which clears nine in ten sites even on Cochem. The game
  has no two-way single lane, so the stretch is one-way for traffic (the player is
  not bound by it). Cost: routes change, and a one-way stretch on a dead-end street
  traps or starves traffic, so it needs a loop check; the drawn street could then be
  narrowed to its real width. Old towns are full of real one-way lanes, so it fits the
  look.
- **e5. No traffic on that link.** Leave the path edge out, as for service roads: the
  street stays drawn and drivable, traffic never enters. Cost: the car network must
  stay connected without it; missions and the routes of scripted drivers that follow
  car paths lose the link; long runs of it make a town look empty.
- **e6. Set the building face back only where it overlaps**: that is rule (d).

A middle ground the numbers support, as a chain of general rules and with nothing
deleted: (1) drop the sidewalk where a wall stands on it; (2) where the far side is
free, shift up to 1 or 2 m; (3) where it is not, clip up to 1.5 m; (4) where that is
not enough, one lane or no traffic on the stretch; with e2 as the larger step that
shrinks every class at once. Which of these, in what order and with what limits is the
owner's decision; e2 and e4 need game tests before anyone can promise them.

## 3. The curb fault fixed (generator 40)

Date: 2026-12-15, the same day, on the owner's word that sections 1 and 2 "found the
exact issues". Only section 1 (the curbs) is acted on here; the buildings in the street
are untouched. Candidate fixes 1 and 3 of section 1 were made, as general rules.

### What was changed

1. **The road surface: a street is measured as a whole** (`_roadmesh._street`,
   `_set_back`, `_street_outward`). A real node, for the set-back's cap, is any node
   that is not a plain joint: carriageways branch or end there, or the width or the
   heading changes (30 degrees or more). A plain joint (two ribbons of one width that
   continue each other, which is all a mapped crosswalk or a sidewalk crossing leaves
   in the vehicle graph) no longer shortens anything: the cap is 45 % of the street's
   length to its next real node, the branch's direction is taken along the street, and
   the ribbon end may lie beyond the joint, on a later edge. Edges wholly inside the
   set-back get no ribbon; the junction's fill covers them. A ribbon end that would fall
   within a joint's mitre is put on the joint. Two real junctions a few metres apart
   keep the cap, each taking at most 45 % of the block.
2. **The sidewalk: a guard** (`streetscape._off_the_road`). Every 0.5 m along the kerb
   of every run, and along the mitre at every point, the strip is probed across its
   width against the drawn carriageway. Where one is found the strip is narrowed to
   0.3 m short of it (which holds the mitre), and where less than a kerb stone fits
   the run ends. Points are added only where the width changes. This is what covers
   the tip between two streets at an acute angle.
3. **What the first full builds showed**, mended in the same code:
   - With the corners mended, a run of kerb no longer broke at them, and its one
     median width went round the corner: a mapped sidewalk at the kerb of the main
     street lost its width to the side street's, or the reverse. A run now has one
     width per face, between two corners of the kerb line (`_faces`, `_face_widths`).
   - Where a narrow street leaves a wide one nearly straight on, the junction's fill
     runs along the wide street's kerb line for metres, and that edge, nearest the
     narrow street, got no sidewalk. A kerb piece off the kerb line of the road
     nearest to it takes the road of the piece it continues.
   - With the cap out of the way, a long set-back at an acute fork drew the fill's
     straight edge inside a bending street: on the dense map up to 20 m2 of a lane
     was not road at 62 junctions. A set-back longer than the junction's own extent
     now ends where the street has bent 0.3 m off the straight line
     (`_straight_reach`), and a branch goes no further for a neighbour's sake than
     that neighbour can go (one ribbon end far out and the other near left part of
     the far one's carriageway undrawn; this was also true before, with the cap).
   - Street-name signs, stop signs, signals and lamps were placed against the widths
     of the streets, not against the road as drawn: on Bellefonte 13 sign posts stood
     on a junction's asphalt before the change. Props, kit and road signs now also
     keep off the drawn road surface (`kit_space.SurfaceLayer`, `props._check`).

### How often (measured, full builds)

The scan of section 1, unchanged, on full builds of the same four maps before
(generator 39) and after (generator 40, this branch).

| | Bellefonte | Lock Haven | Cochem | Largest test map |
|---|---:|---:|---:|---:|
| Junctions | 1,030 | 1,269 | 996 | 5,262 |
| Faulty, before | 72 | 101 | 53 | 1,113 |
| Faulty, after | 0 | 0 | 0 | 8 |
| T, before / after | 40 / 0 | 38 / 0 | 28 / 0 | 798 / 7 |
| Cross | 21 / 0 | 42 / 0 | 3 / 0 | 89 / 1 |
| Acute fork | 4 / 0 | 17 / 0 | 19 / 0 | 133 / 0 |
| Acute cross | 7 / 0 | 4 / 0 | 3 / 0 | 93 / 0 |
| Reaching 1 m or more into the road | 24 / 0 | 41 / 0 | 35 / 0 | 462 / 3 |
| Lying where a car on its lane passes | 61 / 0 | 69 / 0 | 34 / 0 | 781 / 4 |
| Ribbon ends with a limited set-back (`setbacks_capped`) | 448 / 183 | 613 / 225 | 201 / 295 | 4,207 / 2,298 |

The eight left on the largest map are not this fault. Four are on one street where
mapped steps run along the road's edge and are drawn a metre into it (a stair, not a
sidewalk; the same before). Four are strips 0.3 m deep along a kerb where two road
pieces overlap, at the scan's threshold (0.2 to 0.44 m2; the same before).

`setbacks_capped` now also counts the two new limits. What limits a set-back
(measured, ribbon ends):

| | Bellefonte | Lock Haven | Cochem | Largest test map |
|---|---:|---:|---:|---:|
| The next junction (three or more carriageways) is near | 53 | 64 | 65 | 626 |
| The street bends within the set-back | 51 | 52 | 88 | 408 |
| A sharp turn, a change of width or a dead end is near | 7 | 10 | 20 | 308 |
| The 40 m limit | 4 | 24 | 0 | 45 |
| No further than a neighbour can go | 68 | 75 | 122 | 911 |

None of these has sidewalk on the road: the guard covers them. The road's outline
there is still the old shape (candidate fix 2 of section 1, the merged outline, was not
done).

What else changed (measured; before / after):

| | Bellefonte | Lock Haven | Cochem | Largest test map |
|---|---:|---:|---:|---:|
| Road surface drawn, m2 | 1,208,869 / 1,209,481 | 1,533,900 / 1,534,141 | 1,317,324 / 1,317,430 | 4,283,518 / 4,286,095 |
| Triangles dropped as folded | 301 / 137 | 377 / 139 | 175 / 176 | 3,241 / 1,605 |
| Road missing inside a street's width near junctions, m2 | 860 / 497 | 902 / 644 | 800 / 693 | 6,251 / 3,402 |
| Junctions with 1 m2 or more of it | 117 / 35 | 124 / 28 | 82 / 64 | 956 / 354 |
| Junctions where it shrank / grew by 1 m2 or more | 94 / 0 | 100 / 3 | 30 / 9 | 695 / 34 |
| Junctions with ground enclosed by road (islands) | 18 / 16 | 21 / 19 | 29 / 31 | 297 / 294 |
| Sidewalk, m | 165,846 / 164,272 | 190,308 / 189,716 | 93,121 / 92,543 | 586,342 / 574,107 |
| ... of it from a mapped sidewalk at the kerb | 12,588 / 14,052 | 9,425 / 11,314 | 2,014 / 2,444 | 178,968 / 172,701 |
| Kerb stone only, m | 24,199 / 25,593 | 35,045 / 35,348 | 6,241 / 6,840 | 43,038 / 53,222 |
| Sidewalk top, m2 | 266,172 / 272,992 | 301,679 / 304,105 | 156,632 / 159,244 | 935,706 / 928,829 |
| Road sign posts | 523 / 509 | 853 / 842 | 408 / 403 | 900 / 900 |
| ... of them moved | 30 | 47 | 22 | 39 |
| ... on the drawn road | 13 / 0 | 29 / 0 | 47 / 30 | 25 / 4 |
| Lamps, signals and kit poles on the drawn road | 1 / 0 | 4 / 0 | 1 / 0 | 6 / 0 |
| Findings: `junction_step` | 68 / 62 | 40 / 37 | 171 / 171 | 363 / 339 |
| Findings: `rough_road` | 102 / 100 | 104 / 102 | 225 / 227 | 557 / 562 |
| Findings: `grade_break` | 34 / 34 | 37 / 37 | same | 97 / 101 |
| Findings, all | 929 / 920 | 660 / 655 | 2,264 / 2,266 | 16,570 / 16,552 |

- **Holes and gaps.** The check written for them is in the scan: per junction, the road
  missing inside a street's width (within 12 m of the node), the ground enclosed by
  road, and how much of the road's edge carries sidewalk or kerb. Missing road shrank
  at far more junctions than it grew at (the row above). Where it grew it is by 1 to
  2 m2 on the towns and up to 9 m2 on the dense map, at short blocks and at lanes of
  4 m or less (looked at as plans, not in game). Enclosed ground that grew is islands
  closed round by a fill: a roundabout's splitter island and a car park's on Cochem
  (`plans/cochem_1025_-1097.png`).
- **Sidewalk at the road's edge.** 89 junctions on Bellefonte have 2 m or more less of
  their road edge under sidewalk, 337 m in all, and the edge itself is 300 m shorter
  there: it is the tongues and notches that went. Lock Haven 108 junctions, 388 m, the
  edge 290 m shorter. Cochem 31, 139 m against 55 m; the dense map 683, 2,780 m
  against 2,210 m. The rest is mostly the tips between streets at an acute angle,
  which now end where no kerb stone fits.
- **Signs.** The posts that went (14 on Bellefonte, 11 on Lock Haven, 5 on Cochem) had
  no free spot off the junction's surface. On Bellefonte 149 name signs stand on a
  kerbed sidewalk where 169 did; where the other 20 stand now was not looked at. The
  posts still over the drawn road on Cochem (30) and the dense map (4) are name
  plates on walls that stand in the street (section 2).
- **Widths per face** change sidewalks away from junctions too. On the three towns
  more length is taken from mapped sidewalks at the kerb (12 to 21 % more) and more is
  kerb stone only where the mapped sidewalk runs behind a verge (1 to 10 % more); on
  the dense map 4 % less is joined and 24 % more is kerb stone only. It is the rule
  that was there, applied per face of a block instead of per run.
- **The same bytes twice.** Bellefonte built twice from this code gives one output hash
  (`ccdcd006c156...`). The kerb chains are still worked out per chain from the chain
  and the shared context alone, so the worker count does not enter
  (`test_streetwork`).

### In game (seen)

Bellefonte, built from this branch in the private library `local/rust/lib-curbs`,
installed in the throwaway copy `local/spikes/night/work-copy` (`installed` shows the
build's hash `ccdcd006c156...`), run muted through `tools/spikes/run_unattended.py`.
Both logs have `audio muted`, `game state 9`, `shots done` and no FAULT. Pictures:
`local/shots/junctions-bellefonte-fix/` (the 93 cameras of section 1, same names;
`traffic/` the two watches; `plans/` plans before and after). The cameras were taken
again each time a rule above was added; what is described is the last set.

- **The corners read as street corners.** `c06_low1.png` and `c06_top.png` (the plain
  T): two square corners, the side street's mouth its full width, the name sign on the
  corner's sidewalk. `c04_low1.png`, `c03_top.png` (the staggered T): the tongue across
  the street is gone. `c16_low1.png` (the cross), `c08_low1.png`, `c08_top.png` (the
  town center), `c01_top.png`, `c12_low2.png`, `c09_low1.png` (the acute ones): no curb
  in a lane. The control with a capped set-back that still showed small spikes
  (`k03_low1.png`) is clean; `k02_top.png` is as it was.
- **Not a street corner yet:** where a wide sidewalk meets a narrow one at a corner the
  wide slab ends square and a small patch of grass is left in the angle
  (`c06_top.png`, right corner). At a level crossing a sidewalk still lies over the end
  of the track (`c01_low1.png`; it did before).

### Traffic (seen, with the car log): not cured

The two junctions where cars stuck, watched for 2.5 minutes each (12 pictures and car
logs, as in section 1), once on each of three builds of this branch. Cars standing
30 s or longer, from the log:

| | Before | First watch | Second | Third (the final build) |
|---|---:|---:|---:|---:|
| East Bishop Street and Hughes Street | 6 | 7 | 9 | 0 |
| Pine Street and South Spring Street | 7 | 7 | 12 | 10 |

- **East Bishop and Hughes** (`traffic/w01_t00.png` to `w01_t11.png`): the corner is a
  normal corner now, and cars turning right out of the main street still cut it and
  stop against the street-name sign with their wheels spinning. In the first two
  watches a car stood there for 40 s and more, with others waiting behind; in the third
  three cars stopped within 2 m of the post and each got away inside 20 s
  (`traffic/w01_t03.png`, a taxi against the post). The same crosswalk nodes that
  shortened the set-back also put a path node 4 to 5 m either side of the junction, so
  the turn is tight, the corner has no radius, and the post is solid and stands
  0.85 m behind both curbs. The jutting curb was not the whole cause. Three watches
  are too few to say the third is better than the first two.
- **Pine and South Spring** (`w04_*`): the queue on and around the one-way street is as
  before. The curb in the mouth is gone, so it was not the cause there.

### Not done, and open

- **Cars at corners** (above). Candidates, none tried, the owner's to choose: a corner
  radius or a longer cut at the corner (candidate fix 4 of section 1); name signs
  further back from the corner or as knock-over objects; car paths that run through
  crosswalk nodes as one link, as the road surface now does.
- The merged outline (candidate fix 2) was not made: the road's outline is still the
  unshared triangle edges, and where a set-back is limited it is still malformed; the
  guard only keeps the sidewalk off it.
- Cochem, Lock Haven and the largest map were built and measured, not run in game.
- Curbs shallower than 0.3 m into a carriageway are below what the scan counts and
  what the guard probes.
- Nothing was changed for the buildings in the street.

## Not done

- No car was seen being created inside a wall; only standing in one.
- The traffic watches are 2.5 minutes each at eight places on one map, at noon, from a
  fixed camera with the player parked above it. They show what happens, not how often.
- Cochem and the largest map were measured offline only; no game run, as asked.
- The curb count is of sidewalk on the drawn road. Corners that are only misshapen
  (the control junction) are not counted, and nothing measures how close a sign or lamp
  on a corner stands to the lane.
- The three "notch" junctions photographed (`n01` to `n03`) came from the discarded
  second measure and show no fault.
