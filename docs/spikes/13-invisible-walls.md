# 13: Invisible walls, the map edge and bumpy roads (second play session)

Date: 2026-11-24/25. Lock Haven test map, stock 1.0 US exe, runtime plugin from
`plugin/src/main.cpp`. The owner played the installed build (build of 21:03) for 40
minutes and pressed the report key 58 times (`local/reports/2/`). His words: invisible
walls with no visible reason, most of them probably invisible buildings; some reports
for bumpy roads, the map edge, a fall through the ground, and one view that was fine.

Everything below in "seen in game" was run unattended and muted through
`tools/spikes/run_unattended.py`; nobody pressed a key. Shot lists:
`local/spikes/walls-before.shots.txt`, `walls-after.shots.txt`, `walls-after2.shots.txt`;
logs and pictures in `local/shots/walls-before/`, `walls-after/`, `walls-after2/`.

## Result

**The invisible walls were zero-area collision faces in the draped road surface.** Each
one turned into an endless north-south wall across its whole 250 m terrain tile. 42 of
the 58 reports were these walls. The collision writer now leaves zero-area faces out
(1513 in this build). In game, after the fix, no line test at any of the 54 report
spots or 41 control spots hits a wall plane any more (905 of 1863 hits before, 0 of 1000
after).

The fall "through the ground" is the map edge: past x or y = +-3000 there is no
collision; a vehicle drops into an invisible sea at z 0 (air meter shown). Nothing was
changed there (the owner decides how the edge is guarded).

A vertical line exactly on a tile seam found no ground (the spike 11 puzzle). It is the
tiles' collision boxes: lines on shared edges inside a tile hit, lines 1 cm off a seam
hit, lines exactly on the box face miss both tiles. The writer now pads every collision
box by 5 cm. The player's own physics never fell through a seam (spheres, not lines),
and the motorway has no holes.

## How the walls work

A COL3 face stores three vertex indices. When a model loads, the game computes each
face's plane. For a face whose corners lie on one line the cross product is zero; the
game's normalisation then gives the unit x axis (seen in game: every one of these hits
has normal (1.00, 0.00, 0.00)), so the plane is x = the first corner's x. The game's
inside test projects onto the plane of the two other axes (y, z). If the three corners
share y and z, they project onto one point and the test passes everywhere: the face
blocks every line, sphere and box that crosses x = const anywhere inside the model's
collision box. Our tiles have no face groups (the per-group boxes that would otherwise
limit where a face is tested), so the wall spans the whole tile, 250 m north-south,
from the tile's lowest to its highest collision point.

This is why runs of reports share x but never y: the cars slid along a north-south
plane. On foot (reports 41 to 44) the player stood 0.38 m from the plane, one ped
radius; in vehicles 0.5 to 2.8 m.

The mechanism (normal and projection) is read from re3 and gta-reversed, not from the
1.0 exe; the in-game line tests below confirm its consequences: hits with normal
(1, 0, 0) at exactly the x of a zero-area face, 90 to 140 m away from the face in y.

### Where the faces came from

Read from the built `terrain.col` (the 21:03 build): 925,657 faces, 1513 of zero area
(after quantisation to 1/128 m), all of them road surface (1448 TARMAC, 65 DIRTTRACK).
252 have all corners at the same y and z (the walls), in 130 of the 576 tiles; 151 of
those lie on a 12.5 m grid line. The draped road is clipped at terrain grid lines and
tile lines (`generate/_roaddrape.py`, `_roadmesh.py`); that clipping leaving slivers whose
corners coincide after quantisation is **inferred** from where the faces lie, not traced
through that code. The other 1261 zero-area faces are collinear in
other directions; in the game's sphere test such a face acts as a thin line segment.

The stock game has them too, but rarely and harmlessly: 17 zero-area faces in
1,035,652 faces of 5049 stock collision models (3 of them with corners sharing y and
z), and every stock model that has one also has face groups.

## The fix

`engine/src/saearth/writers/col.py`:

- `build_col_model(mesh, *, model_name, materials=None, light=15) -> ColModel` leaves out
  every face of zero area after quantisation, with its material; the model may now hold
  fewer faces than the mesh has triangles, and it raises if none is left.
- `degenerate_faces(mesh: TriMesh) -> list[int]` (new): the indices it leaves out.
- `BOUNDS_PAD_M = 0.05` (new): the collision box and sphere are written 5 cm larger than
  the vertices on every side.

This is a writer rule, so it holds for any source of faces (roads, buildings, airfield,
future meshes). `realterrain.py` prints the count ("collision: 1513 zero-area faces
left out"). Tests: `test_zero_area_faces_dropped`, `test_only_zero_area_faces_raises`
(new), the round trip and the stock comparison updated for the drop and the padding.

The draped road meshes themselves are unchanged (another agent owns that code tonight).
The render mesh still carries the slivers; they draw nothing.

The padding puts the edge tiles' boxes at +-3000.05. The `walls-after2` run loaded all
576 tiles at init with no fault; no corner was visited in that run.

Which build is installed: the second rebuild (`local/spikes/walls-build2.txt`) also
picked up the bridges agent's in-progress road work (30 bridge decks instead of 28, 5
bridge chains built as road instead of 7, 2 more vehicle path nodes, a findings list).
The full after run (`walls-after`) was on the first rebuild, which differed from the
owner's build only in the collision faces; `walls-after2` (seams, and the rays at
reports 3, 4, 8, 41 to 44) on the second.

## What was run and seen in game

New plugin commands (`plugin/README.md`): `rays` (the game's own
`CWorld::ProcessLineOfSight` along a fan of headings at 0.4, 1 and 2 m, every hit along
each line logged with entity type, model id, normal, drawn/visible flags, LOD, draw
distance, IPL index and collision box), `near` (`CWorld::FindObjectsIntersectingCube`),
`vscan` (`CWorld::ProcessVerticalLine` along a segment, misses logged), `push` (drive a
vehicle along a heading at a set speed) and `ahead` (what the new F9 key does).

### Before the fix (installed 21:03 build)

- `rays` at all 54 report spots inside the core, facing the reported heading, 30 m: 42
  spots hit a plane with normal (1.00, 0.00, 0.00) on a terrain tile model
  (`sae_tNNN`, `drawn=1`), 40 of them within 8 m and two at 8.0 and 8.9 m (cars that
  bounced off). The x of each plane is exactly the x of a zero-area face found in the
  file. Example, report 4 at (-1174.5, 989.1): hit at x -1175.22, model 18998
  (`sae_t367`); the face is at y 850.0, 139 m away.
- Controls, one per wall plane matched to a report (20 planes in 14 tiles): from 4 m
  west of the plane and 90 m along y from the face, the line east hits at exactly 4.00 m
  in every case; from 5 m east of the plane it is clear (except where a tile has a
  second plane in reach). Log: `local/shots/walls-before/controls.txt`.
- `near` at report 41 (on foot, open field): only the terrain tile and the player. The
  kept stock interiors are not involved: the hotel at (1720, -1656) is area 18, its
  collision is not loaded (faces -1) and it lies under the ground. The only other kept
  stock placements inside the core below z 400 are the truck-stop diner of
  `int_cont.ipl` at (681, -456), z -24, area 1, also under the ground (read from the
  files, not probed). The stand-ins
  (`--lod-col` gives them a bounds-only entry, no faces) never appeared in any hit.
  Props, parked cars and procedural objects appeared only as visible objects.

### After the fix (rebuild with the same options, installed)

- The same 54 report fans and 41 control fans: no hit with an x-axis normal at all
  (0 of 1000 hits). What is left within 8 m is visible: traffic and parked cars, a
  hydrant, building walls, the motorway's raised edges at reports 28 and 29, the 54
  degree slope at report 56.
- The F9 code through the `ahead` command: on foot facing a building wall, "first steep
  hit at 4.14 m ... building model 18911"; in a car (the car itself ignored) 6.14 m; in
  the open field at report 41, "nothing steep within 30 m".

### Tile seams and the motorway

`vscan` every 2.5 m over the full length of a line (2400 vertical lines each):

| Line | Before | After the face fix | After the padding |
|---|---|---|---|
| exactly on a tile seam (x or y = k * 250); 46, 10 and 16 lines | 1500 to 2400 missed per line | the same | 0 missed |
| 1 cm off a seam, 10 lines | | 5 missed in all | the same 5 |
| inside a tile on a 12.5 m grid line, a 6.25 m line and a tile centre line, 15 lines | | 0 missed | 0 missed |
| motorway centre lines, every 1 m, 280 segments | 0 missed except points exactly on the +-3000 edge | the same | |

The 5 misses 1 cm off a seam are on 55 to 62 degree terrain faces (checked in the file:
a face covers each point); not followed up, nobody drives there.

Collision streaming is not a factor: our tiles get their collision from a COLFILE line
at game init and keep it. Each seam `vscan` covered the full -3000 to 3000 length in
one frame from one player position, and every line 1 cm off a seam and every grid line
found the ground, so all tile collision was resident across the whole map. The
teleport holds a vehicle still on every held frame (`Move()` zeroes its move and turn
speed and freezes it; read from the code, teleports at speed were not tried).

So the miss is not a gap between tiles (the seam vertices of neighbouring tiles are the
same in the file, and lines 1 cm either side hit) and not shared triangle edges in
general (grid lines hit). It is the model's box: the line lies exactly on the face of
both tiles' boxes and is rejected by both. Padding the box (above) is the fix; the
third column is after the second rebuild with it (`walls-after2`). The teleport finds
the ground at (0, 0), (2900, 0) and (0, 2900) (its log does not say whether its side
nudge from spike 11 was used; the vscan lines show it is no longer needed). The same rebuild repeated the line tests at reports
3, 4, 8, 41 to 44 and two control planes: no wall.

### Map edge

`push` at 14 m/s across the edge in a vehicle, at the spots of reports 11, 25 and 31:
ground is found up to the edge; past it nothing; the vehicle falls (z 52 to -2 in 2.5 s
at report 11's spot, 38 to -2.5 at report 31's) and then hangs at about z -1 to -10,
sinking slowly, health unchanged after 12 s. A vehicle dropped from 300 m at (273, 3010)
(report 27's spot) did the same: down to z -0.3 within 6 s, then sinking. Pictures
(`walls-before/e31.png`, `walls-after/e27foot.png`) show grey fog all round and the
air meter: the game treats everything outside its water grid as sea at level 0, which
our water.dat does not cover with anything visible. The owner's reports 11, 25, 27 and
31 match this (pictures 25 and 31 grey fog, 27 under water). The motorway runs off the
map: its centre lines end exactly on the edge at (3000, -697) and at several points on
y = -3000; report 31 is a fire engine heading east at (3065, -699), just past the
motorway's east end, so driving normally along the highway takes you off the map. That
fits the owner's "probably driving normally on the highway". No respawn or wasted state
happened within the 12 s watched; drowning was not waited for. A player on foot was not
moved by `push` (the walk animation overrides the speed), so on foot was not tested.

Options seen (not decided, not built): a collision wall or kerb at the edge; a steep
ramp of terrain past the edge so the player cannot drive off; an invisible slope back;
the plugin teleporting the player back inside or respawning; visible sea or water
quads outside the edge so the fall lands in water you can see; an extended world with a
limit adjuster. The scenic ring has bounds-only collision by design (spike 03:
long-range objects must not carry collision), so terrain collision outside would need
separate objects.

## Bumpy roads

Measured on the collision mesh of the build (top surface along the reported heading,
every 0.5 m, and 3 m either side):

| Report | Place | Largest 0.5 m step | Grade change | Cross-fall |
|---|---|---|---|---|
| 5 | Allison Township hillside road | 0.27 m (a 1 m drop over 2 m, then a 0.25 m rise) | 51 points | flat |
| 6 | same road, 80 m on | 0.46 m | 114 points | 0.9 m over 4 m |
| 26 | hillside road above the river | 0.19 m | 22 points | 0.83 m over 6 m |
| 7 | junction, Allison Township | 0.07 m | 17 points | 0.29 m over 6 m |

Single road layer in all four (no second bed under or over). The draped surface follows
the graded ground, and on these hillside curves the ground across the carriageway is not
levelled: the surface tilts and steps from one 12.5 m cell to the next. Not fixed here:
the cheap general fix (level the ground across the carriageway to the centre-line
profile before draping, then smooth grade breaks above a threshold) belongs in the road
grading and drape code that the bridges agent is changing tonight; a parallel change
there would collide. Report 7 is too mild to explain a complaint; it is listed as
unclear.

## All 58 reports

Class "invisible wall": a plane with normal (1, 0, 0) on that terrain tile hit by the
game's line test in the before run; distance from the reported player position. All of
them are gone after the fix.

| # | Player x, y | Vehicle | Class | Cause / note |
|---|---|---|---|---|
| 1 | 177.9, -717.4 | 551 | invisible wall | x = 176.59 in sae_t228 (1.31 m; face at y -510.9) |
| 2 | 175.8, -606.7 | 533 | invisible wall | x = 176.59 in sae_t228 (0.79 m; face at y -510.9) |
| 3 | -1173.2, 938.6 | 547 | invisible wall | x = -1175.22 in sae_t367 (2.02 m; face at y 850.0) |
| 4 | -1174.5, 989.1 | 547 | invisible wall | x = -1175.22 in sae_t367 (0.72 m; face at y 850.0) |
| 5 | -1928.9, 2222.6 | 547 | bumpy road | road surface steps: 1 m drop over 2 m then +0.25 m in 0.5 m (draped road on a hillside curve) |
| 6 | -1969.8, 2295.2 | 547 | bumpy road | road surface steps of 0.46 m in 0.5 m; 0.9 m across 4 m of carriageway |
| 7 | -2058.3, 2605.8 | 547 | unclear | junction; surface smooth here (largest 0.5 m step 0.07 m); no wall found |
| 8 | -2108.3, 2805.8 | 547 | invisible wall | x = -2109.04 in sae_t555 (0.74 m; face at y 2775.0) |
| 9 | -2108.3, 2866.9 | 547 | invisible wall | x = -2109.04 in sae_t555 (0.74 m; face at y 2775.0) |
| 10 | -2105.6, 2928.9 | 547 | invisible wall | x = -2109.04 in sae_t555 (3.44 m; face at y 2775.0) |
| 11 | -2108.2, 3011.4 | 547 | map edge | beyond y = 3000: no collision, fell into the invisible sea at z 0 |
| 12 | -570.5, -145.6 | 401 | invisible wall | x = -562.49 in sae_t273, 8.0 m east; the car bounced back off it (probable) |
| 13 | -688.9, -4.4 | 401 | unclear (42 deg slope) | car on a 42 degree hillside; no wall found |
| 14 | -563.3, -184.7 | 401 | invisible wall | x = -562.49 in sae_t273 (0.81 m; face at y -175.6) |
| 15 | -563.4, -218.3 | 401 | invisible wall | x = -562.49 in sae_t273 (0.91 m; face at y -175.6) |
| 16 | -880.8, -481.0 | 401 | invisible wall | x = -883.91 in sae_t248 (3.11 m; face at y -471.4) |
| 17 | -880.9, -493.3 | 401 | invisible wall | x = -883.91 in sae_t248 (3.01 m; face at y -471.4) |
| 18 | -906.4, -558.6 | 401 | unclear | open field; nothing found within 25 m (probe); maybe another vehicle |
| 19 | -929.2, -574.2 | 401 | unclear | same place as 18, seconds later |
| 20 | -2155.9, -2393.6 | 405 | invisible wall | x = -2158.70 in sae_t051 (2.80 m; face at y -2308.7) |
| 21 | -2157.1, -2444.4 | 405 | invisible wall | x = -2158.70 in sae_t051 (1.60 m; face at y -2308.7) |
| 22 | -2537.0, -2584.6 | 405 | invisible wall | x = -2537.50 in sae_t025 (0.50 m; face at y -2575.0) |
| 23 | -2535.9, -2570.8 | 477 | invisible wall | x = -2537.50 in sae_t025 (1.60 m; face at y -2575.0) |
| 24 | -2538.3, -2519.2 | 477 | invisible wall | x = -2537.50 in sae_t025 (0.80 m; face at y -2575.0) |
| 25 | -3027.0, -2738.2 | 477 | map edge | beyond x = -3000 |
| 26 | 547.8, 416.0 | 477 | bumpy road (cross-fall) | hillside road: 0.83 m cross-fall over 6 m, grade breaks up to 22 points |
| 27 | 273.3, 3066.8 | 477 | map edge | beyond y = 3000 (picture under water) |
| 28 | 1297.7, -1044.2 | 477 | bridge/junction fault | motorway raised on walls where a road meets it (bridge agent) |
| 29 | 1311.7, -1028.7 | 477 | bridge/junction fault | same junction (bridge agent); its walls are drawn and solid |
| 30 | 1955.8, -788.5 | 477 | invisible wall | x = 1959.91 in sae_t211 (4.11 m; face at y -775.0) |
| 31 | 3064.8, -699.2 | 407 | map edge | beyond x = 3000 |
| 32 | -2565.0, -1708.3 | 422 | unclear | lake shore; nothing found |
| 33 | -2634.7, -1066.2 | 422 | invisible wall | x = -2637.50 in sae_t169 (2.80 m; face at y -1225.0) |
| 34 | -2636.8, -1039.9 | 422 | invisible wall | x = -2637.50 in sae_t169 (0.70 m; face at y -1225.0) |
| 35 | 1030.4, -2.3 | 526 | invisible wall | x = 1033.05 in sae_t280 (2.65 m; face at y -87.5) |
| 36 | 1032.5, -25.5 | 526 | invisible wall | x = 1033.05 in sae_t280 (0.55 m; face at y -87.5) |
| 37 | 1031.6, -57.5 | 526 | invisible wall | x = 1033.05 in sae_t280 (1.45 m; face at y -87.5) |
| 38 | 1033.7, -82.2 | 526 | invisible wall | x = 1033.06 in sae_t280 (0.64 m; face at y -87.5) |
| 39 | 1817.4, -24.7 | 421 | invisible wall | x = 1821.98 in sae_t283 (4.58 m; face at y -212.5) |
| 40 | 1818.9, -44.0 | 421 | invisible wall | x = 1821.98 in sae_t283 (3.08 m; face at y -212.5) |
| 41 | 1821.6, -103.5 | foot | invisible wall | x = 1821.98 in sae_t283 (0.38 m; face at y -212.5) |
| 42 | 1821.6, -133.5 | foot | invisible wall | x = 1821.98 in sae_t283 (0.38 m; face at y -212.5) |
| 43 | 1821.6, -156.1 | foot | invisible wall | x = 1821.98 in sae_t283 (0.38 m; face at y -212.5) |
| 44 | 1821.6, -188.5 | foot | invisible wall | x = 1821.98 in sae_t283 (0.38 m; face at y -212.5) |
| 45 | 1173.0, 2272.9 | 492 | invisible wall | x = 1173.78 in sae_t520 (0.78 m; face at y 2400.0) |
| 46 | 1172.2, 2352.8 | 492 | invisible wall | x = 1173.78 in sae_t520 (1.58 m; face at y 2400.0) |
| 47 | 1172.2, 2492.9 | 492 | invisible wall | x = 1173.78 in sae_t520 (1.58 m; face at y 2400.0) |
| 48 | 1541.1, 2266.8 | 492 | invisible wall | x = 1549.99 in sae_t522, 8.9 m east; rear damage (probable) |
| 49 | 2746.5, 1689.7 | 492 | invisible wall | x = 2747.20 in sae_t454 (0.70 m; face at y 1650.0) |
| 50 | 2744.7, 1534.5 | 492 | invisible wall | x = 2747.20 in sae_t454 (2.50 m; face at y 1650.0) |
| 51 | 2510.3, 331.6 | 422 | invisible wall | x = 2508.97 in sae_t334 (1.33 m; face at y 496.5) |
| 52 | 2510.7, 379.6 | 422 | invisible wall | x = 2508.97 in sae_t334 (1.73 m; face at y 496.5) |
| 53 | 2510.3, 405.9 | 422 | invisible wall | x = 2508.97 in sae_t334 (1.33 m; face at y 496.5) |
| 54 | 2509.7, 427.0 | 422 | invisible wall | x = 2508.97 in sae_t334 (0.73 m; face at y 496.5) |
| 55 | 2509.7, 500.5 | 422 | invisible wall | x = 2512.51 in sae_t358 (2.81 m; face at y 628.2) |
| 56 | 689.5, 360.2 | 422 | unclear (retaining face, 54 deg slope) | climbing a 54 degree slope beside a retaining face (known placeholder) |
| 57 | 445.6, 553.9 | 422 | invisible wall | x = 450.00 in sae_t349 (4.40 m; face at y 558.9) |
| 58 | 840.8, 773.3 | 422 | looked fine | mountain top view; owner: nothing wrong |

Summary: 42 invisible walls (all the same cause), 3 bumpy roads, 4 map edge, 2 the
motorway junction the bridges agent owns, 1 fine, 6 unclear.

## Other things noticed

- Picture 39 shows a dark vertical sliver standing out of the river bank: a render-mesh
  artefact, not followed up.
- Reports 28 and 29: the motorway stands on vertical walls where a side road meets it;
  in game these walls are drawn and solid (model 18816, normal (0.45, -0.89, 0)).
  Owned by the bridges agent.
- Writing face groups for our collision models (stock models over 80 faces always have
  them) would also confine any future bad face to a small box and speed up collision.
  Not done.

## Open

- Bumpy hillside roads (above).
- The map edge behaviour, for the owner to choose.
- The F9 key needs one attended press.
