# San Andreas path files (`nodes0.dat` to `nodes63.dat`): format and invariants

Date: 2026-11-24. Every statement below is measured on the 64 stock files of the
owner's PC 1.0 install, read from `models/gta3.img` (the 64 loose copies under
`data/Paths` are byte-identical, 64 / 64). The install was only read. No game bytes
are copied into the repo; the numbers are counts and distributions.

Where the gtamods wiki (mirrored at https://open.mp/docs/scripting/resources/path-nodes),
the earlier research (`prior-art-and-limits.md`) or rwfury disagree with the files,
the files win. Each disagreement is marked **Correction**.

Code: `engine/src/saearth/generate/` holds `_pathformat.py` (codec), `_pathcheck.py`
(the invariants below, run on stock and generated files), `pathnodes.py` (the compiler),
`_pathdecompile.py` and `_pathcompare.py` (stock round trip). Tests:
`engine/tests/test_pathnodes_compile.py`, `test_pathnodes_stock.py`.

Totals over the 64 files: 68237 nodes (30587 vehicle, 37650 ped), 31466 navi nodes,
143622 directed links (31468 undirected vehicle links, 40343 ped links).

## 1. File layout

Little endian. N nodes, V navi nodes, L links (directed link slots).

| Section | Size | Content |
|---|---|---|
| header | 20 | u32 N, vehicle nodes, ped nodes, V, L |
| nodes | 28 N | vehicle nodes first, then ped nodes |
| navi nodes | 14 V | |
| links | 4 (L + 192) | L used entries, then 192 spare entries `FF FF 00 00` (area 0xFFFF, node 0) |
| navi links | 2 L | |
| link lengths | L + 192 | L used bytes, then 192 zero bytes |
| intersection flags | L + 192 | L used bytes, then 192 zero bytes |

File size = 20 + 28 N + 14 V + 8 L + 1152, which fits all 64 files exactly. The spare
link entries hold the stock filler in 64 / 64 files and both 192-byte tails are zero
in 64 / 64. They are room for links the game adds at run time (inference, consistent
with their size being a fixed 192 in every file). Our writer emits exactly this
filler; our reader and writer round-trip all 64 stock files byte for byte.

**Correction (rwfury, and the rwfury audit).** rwfury reads the intersection flags
directly after the L length bytes, so its `intersection_flags` are the 192 zero
bytes followed by the first L - 192 real flags, and its 384 "trailing" bytes are the
last 192 real flags plus the final tail. The audit's "21 files with non-zero trailing
bytes" are those flags: in all 63 files with L >= 192 the non-zero count of rwfury's
trailing bytes equals the non-zero count of the last 192 real flags. rwfury's
lengths are aligned correctly. So we do not use rwfury to write; we use it only to
check that our output parses. The wiki's layout also lists only one 192-byte block;
the earlier research (Q6) had it right.

## 2. Node record (28 bytes)

| Offset | Type | Field | Measured |
|---|---|---|---|
| 0 | u32 | memory address | non-zero in 66601 / 68237 nodes: a leftover run-time pointer. We write 0 (as rwfury does) |
| 4 | u32 | always zero | 0 in 68237 / 68237 |
| 8 | 3 x i16 | x, y, z in 1/8 m | |
| 14 | i16 | heuristic cost | 0x7FFE in 68237 / 68237 |
| 16 | u16 | first link index | equals the running sum of earlier nodes' link counts in 64 / 64 files; the sum equals L |
| 18 | u16 | area id | equals the file number in 68237 / 68237 |
| 20 | u16 | node id | equals the record index in 68237 / 68237 |
| 22 | u8 | path width, 1/8 m | see below |
| 23 | u8 | flood fill | see section 7 |
| 24 | u32 | flags | see below |

Position: 68220 / 68237 nodes lie inside their own cell. The other 17 lie exactly on a
cell line (y = -1500, y = 0, x = 1500 and so on) and are stored in the cell below or
left of the line, the opposite of `saearth.model.coords.path_cell_index`, which gives
the line to the upper cell. So the game accepts a node on the line in either file.
(x, y, z) is unique per kind (21 node pairs share x and y and differ only in z).

Path width: vehicle nodes 29367 / 30587 have 0; the non-zero values are mostly 40
(5 m, 648 nodes), 80 and 88. Ped nodes: 16 (2 m) in 29994 / 37650, then 8 (3696) and 4
(1257), with values up to 64. **Correction (wiki):** the wiki calls it signed; it is
one byte and stock never uses a value above 127, so signedness cannot be told.

### Flags word, bit by bit

| Bits | Meaning (source) | Vehicle nodes | Ped nodes |
|---|---|---|---|
| 0-3 | link count | 1: 376, 2: 28410, 3: 1464, 4: 337 | 1: 702, 2: 31362, 3: 5112, 4: 450, 5: 20, 6: 4 |
| 4-5 | traffic level 0 full .. 3 low (wiki) | 0: 22044, 1: 874, 2: 5949, 3: 1720 | 0: 31631, 2: 6019 |
| 6 | roadblocks (wiki) | 391 | 0 |
| 7 | boats (wiki) | 1596 | 0 |
| 8 | "emergency vehicles only" (wiki) | 7669 | 6019 |
| 9, 11, 14, 15, 22, 24-31 | unused | 0 | 0 |
| 10 | unknown (wiki: Grove Street house) | 0 | 17 |
| 12 | not highway | 27936 | 0 |
| 13 | highway | 2539 | 0 |
| 16-19 | spawn probability | 15: 30046, 1: 446, 7: 90, 2: 5 | 15: 36607, 1: 970, 7: 69, 0: 4 |
| 20 | unknown (wiki: road block) | 8 | 0 |
| 21 | parking | 215 | 0 |
| 23 | unknown (wiki: road block) | 16 | 0 |

- **Correction (bit 8).** Bit 8 is set exactly when the traffic level is 2 or 3, on
  68237 / 68237 nodes of both kinds. It is common on country roads (area 8: 314 of 397
  vehicle nodes) that carry ordinary traffic in the stock game, so the wiki's
  "emergency vehicles only" cannot be its plain meaning. Its real effect is unknown;
  the compiler keeps the stock coupling and the checker tests it.
- **Correction (highway bits).** The wiki says vehicle nodes never have both or
  neither of bits 12 and 13. None has both; 112 have neither, all in small separate
  networks (flood fill above 2, for example area 24 nodes 433 to 436). Ped nodes
  never have either.
- Parking: all 215 parking nodes are dead ends (link count 1).
- Boats: 1507 of the 1596 boat nodes form flood-fill group 2; the other 89 sit in
  smaller groups. Boat nodes always have bit 12 and never bit 13.
- Flags along a road: on degree-2 vehicle nodes, 26265 of 28410 have the same flags
  and width as both neighbours, 1652 differ from one and 493 from both. The
  decompiler therefore gives graph nodes their own raw flags.

## 3. Links

- A link is (u16 area, u16 node). A link to a node in another file simply names that
  file's area and node id; nothing else differs. 2424 of 143622 directed links cross
  a file boundary.
- Symmetric: every link has its reverse, 143622 / 143622.
- Vehicle nodes link only to vehicle nodes and ped nodes only to ped nodes (62936 and
  80686 directed links, no mixed ones). No node links to itself. No node has 0 links.
- Four ped nodes (area 15 nodes 1457 and 1468, area 46 nodes 2464 and 2468) list the
  same neighbour twice. No vehicle node does.
- The order of a node's links is free: sorted by (area, node) for 55035 of 67159
  nodes with two or more links, and not angular (cyclic angle order holds for only
  3380 of 7387 nodes with three or more). We sort by (area, node).

### Link length

One byte, whole metres: `max(1, floor(3-D distance))` on the stored (quantised)
positions matches 142946 / 143622 (99.53%); every other one is one less, which is what
a floor on the unquantised design positions gives when the quantised distance sits
just above an integer. Links shorter than 1 m (shortest 0.2 m) store 1. No length is
0. The longest stock link is 165.5 m.

## 4. Navi nodes (14 bytes)

| Offset | Type | Field |
|---|---|---|
| 0 | 2 x i16 | x, y in 1/8 m (no z) |
| 4 | u16, u16 | area and node id of the owner path node |
| 8 | 2 x i8 | direction x, y, times 100 |
| 10 | u32 | flags |

What the files show:

- **One navi node per vehicle link**, shared by its two directions: 31464 navi nodes
  are named by exactly the two directed slots of one link. Two stock navi nodes
  (area 6 navi 18, area 14 navi 331) are each named by two different links, which
  look like authoring mistakes. Ped links name navi link 0 (80686 / 80686).
- **Owner** = the lower (area, node) end of the link, 31464 / 31464. This is the
  "links run from the higher id to the lower" rule of the wiki and the APE tutorial.
- **Direction** points from the other end toward the owner: the 2-D unit vector of
  (owner - other), times 100 and truncated toward zero. Exact for 31324 / 31466 and
  within one unit for all; length 99 or 100.
- **Position**: the link's chord midpoint within 1/8 m per axis for 25000 / 31466 (79%), as if
  computed from the unquantised node positions. The other 21% sit off the chord,
  more often on long links (8% of links under 10 m, 64% of links of 50 m or more),
  as if placed on the design curve. The direction is still the chord direction for those.
- **File**: the navi node is stored in the cell that contains its own position
  (31462 / 31466; the other 4 are on a cell line), not necessarily the owner's cell:
  335 navi nodes live in a different file from their owner: 331 in the other end's
  file and 3 (area 17, 27 and 34) in a third file that holds neither end, because the
  link cuts a cell corner diagonally (the fourth is a shared navi node). Navi links
  therefore carry their own area (6 bits) beside the navi id (10 bits). The compiler
  follows the same midpoint rule, corner cuts included
  (`test_link_cutting_a_cell_corner_stores_its_navi_in_the_third_cell`).
- **Order** inside a file: sorted by (owner area, owner node) in 64 / 64 files, and for
  owners with several navi nodes, by the owner's link slot (4586 / 4586).

**Correction (wiki):** "usually placed between adjacent vehicle nodes on a curve"
undersells it: there is exactly one per vehicle link. The wiki's advice that
cross-area navi nodes are unreliable could not be tested without the game.

### Navi flags

| Bits | Meaning | Measured |
|---|---|---|
| 0-7 | path width | equals min(owner width, other width) for 31341 / 31466; equals one of them for 31444 |
| 8-10 | left lanes | |
| 11-13 | right lanes | |
| 14 | traffic light direction | see below |
| 15 | unused | 0 |
| 16-17 | traffic light behaviour | 0: 29777, 1: 823, 2: 866 |
| 18 | train crossing | 0 in all |
| 19-31 | unused | 0 |

Lane combinations (left, right): (1,1) 19189, (0,1) 3572, (0,2) 3248, (2,0) 3107,
(1,0) 2336, (0,0) 12, (2,1) 2. **No stock two-way link has more than one lane each
way** (two links have 2 + 1); every multi-lane road is a pair of one-way carriageways
with up to two lanes each. Non-zero navi width occurs mostly on (1,1) links (1098 of
1223), so the width field reads as a median between the two directions
(inference).

**Which way the lanes run.** Left lanes carry traffic travelling along the
direction vector, that is toward the owner (the lower id); right lanes carry traffic
away from it. Evidence, from geometry and not from any round trip: take each one-way
navi node and its nearest one-way navi node 6 to 30 m to the side, parallel within
18 degrees and at most 3 m ahead or behind (the other carriageway of a divided road;
3623 pairs). Reading travel as "along the vector for left lanes, against it for right
lanes", the partner lies to the left of the travel direction, as right-hand traffic
requires, in 3144 pairs (the mirrored reading: 479), and in 2840 of those the partner
also travels the opposite way. This
agrees with Brick Island's reading of the Vice City engine (traffic heading to the
lower-numbered node uses the left lanes). Test
`test_one_way_pair_keeps_right` fixes the encoding.

**Traffic lights.** Bits 16-17 name the phase the link's cars obey: 1 is the game's
"north-south" timer (`LightForCars1`), 2 "west-east" (`LightForCars2`); 0 is no light;
3 never occurs. Bit 14 is set when the light controls traffic arriving at the owner
end: of lit navi nodes whose link touches a junction (degree 3 or more) at exactly one
end, bit 14 = 1 in 1047 / 1048 cases where the junction is the owner and bit 14 = 0 in
423 / 423 cases where it is the other end. Bit 14 never appears without a phase (1213
of 1689 lit navi nodes have it, 0 unlit ones). 196 lit navi nodes touch no junction
(lights placed one node before a junction). Stock does not light every approach: of
829 nodes that some light points at, 538 also have an unlit link carrying traffic
toward them, and degree-2 nodes on dual carriageways are lit too.

Which phase (measured, `test_stock_light_phase_follows_the_game_orientation_rule`):
the phase is the game's light-object rule applied to the link direction. That rule
(gta-reversed `CTrafficLights::FindTrafficLightTypeFromOrientation`, read only) gives
1 when the angle from +x lies strictly inside 60..150 or 240..330 degrees and 2
otherwise. It matches 1685 / 1689 lit navi nodes; the plain |dy| > |dx| test matches
only 1619. The four exceptions sit within 3 degrees of a window edge. At junctions
whose lit ends have degree 3 or more, 427 use both phases and 205 one phase (mostly
dual-carriageway junctions where each carriageway's approach ends at its own node).

The light objects agree. 1606 stock traffic light placements (`CJ_TRAFFIC_LIGHT3/4/5`,
`MTraffic1/2`, `trafficlight1`, `GAY_TRAFFIC_LIGHT`, from the text IPLs and the
binary stream IPLs): their +y axis (heading from the conjugate quaternion,
`writers.ipl.heading_from_quaternion`) runs along the traffic beside them, and the
game shows on an object the phase of that rule on its +y axis
(`CTrafficLights::DisplayActualLight`). For 1604 of 1605 lights with a parallel lit
navi node within 40 m, the nearest one has the same phase (one exception, one light
with none). The light stands a median 5.6 m from that navi node (5% to 95%: 2.4 to
8.2 m).

Where cars stop (gta-reversed `CTrafficLights::ShouldCarStopForLight`, read only):
the game checks the car's current, next and previous links. For a lit one whose
direction bit matches the car's route, on red (or amber) it stops the car while the
car is within 12 m before the navi node along the navi direction (6 m for the
previous link). So the stop line is the navi node, the midpoint of the lit link, not
the junction. Stock lit links have a median length of 16.8 m (5% to 95%: 7.3 to
31.6 m) and their navi nodes sit a median 8.0 m from the lit end (3.6 to 12.5 m).
The light object appears to play no part: nothing in the reversed path loader or
the stop test looks for one. This is read in gta-reversed, which is incomplete, and
not tested in game (spike 8 ran only with a light model on every approach it
photographed; the game's own stop test returned true for cars waiting on red). The cycle is global and runs on game time: with
t = (ms / 2) mod 16384, phase 1 is green below 5000, amber to 6000, red after;
phase 2 is red below 6000, green to 11000, amber to 12000, red after. A full cycle
is 32.8 s, with both phases red for about 8.8 s of it (t from 12000; the pedestrian phase).

## 5. Navi links (2 bytes per link slot)

`navi id | area << 10`: 10 bits of navi id, 6 bits of area. This is the source of the
1024 navi nodes per file and the 64 areas. 0 for ped links.

## 6. Intersection flags (1 byte per link slot)

Bit 0 road crossing, bit 1 ped traffic light. Values over the 143622 directed link
slots: 0 in 141810, 3 in 1346, 1 in 466; 2 never occurs (a ped light always comes
with a crossing). Only ped links carry them (1812 / 1812 slots) and both directions
agree (1812 / 1812). 1710 of the 1812 flagged slots belong to ped links that properly
cross a vehicle link in plan; 2030 ped slots cross one without a flag (overpasses
and similar, not examined further).

## 7. Flood fill

The flood-fill byte is the connected component, numbered separately for vehicle and
ped nodes, starting at 1, in the order of each component's first node in (area,
node id) order across all 64 files. This holds for every node (33 vehicle
components, ids 1 to 33; 179 ped components, ids 1 to 179). Components span files
(the main road network covers all 64 areas).

**Correction (wiki):** "1 is normal traffic, 2 is boats, higher values disconnected"
is a by-product of that order: the main road network contains node (0, 0), and the
boat network's first node (area 3) comes before any other road component. Ped ids are
independent of vehicle ids. The byte allows at most 255 components of each kind.

## 8. Counts and spacing

Per-file maxima: 948 vehicle nodes and 985 navi nodes (area 22), 2262 ped nodes,
2889 nodes and 6328 links (area 41). The earlier research's densest-area figures are
confirmed. Every stock file has nodes; none is empty (so an empty generated file is
untested in game).

Link lengths (m) at percentiles 5, 25, 50, 75, 90, 95, 99, max:

| | 5% | 25% | 50% | 75% | 90% | 95% | 99% | max |
|---|---|---|---|---|---|---|---|---|
| vehicle (31468) | 3.6 | 7.5 | 11.7 | 18.1 | 26.6 | 34.6 | 59.7 | 165.5 |
| highway (2621) | 8.1 | 13.8 | 18.9 | 27.2 | 39.6 | 49.3 | 77.6 | 105.4 |
| ped (40343) | 1.9 | 4.6 | 8.0 | 12.3 | 16.6 | 20.0 | 28.1 | 81.8 |

Stock node order is authoring order: 66% of consecutive vehicle nodes and 64% of
consecutive ped nodes are linked to each other (chains), and no file is sorted by x
or y.

## 9. Invariants the checker enforces

`check_areas(areas)` (all 64 stock files pass):

1. area and node id fields match the file and index; heuristic 0x7FFE; zero field 0;
   link bases contiguous and summing to L; every node has a link.
2. Links exist, are symmetric, never self links, never mix kinds; lengths are
   `max(1, floor(d))` or one less; intersection flags in {0, 1, 3}, ped links only,
   equal both ways; both directions name the same navi node; ped links name navi 0.
3. Navi: the owner is an end of its link and the lower one; direction within one
   unit of the truncated chord direction; every navi node is used; navi nodes are
   ordered by (owner, owner link slot); at most 1024 per file; position in its cell
   (0.25 m slack for the cell lines).
4. Bit 8 set exactly when the traffic level is 2 or 3; no vehicle node with both
   highway bits; no ped node with either. Navi: no light phase 3, no light direction
   bit without a phase, bit 15 clear.
5. Flood fill numbered as in section 7.
6. Nodes inside their cell (0.25 m slack).

`strict=True`, which every generated file in the tests passes, adds: exactly one
highway bit on vehicle nodes (stock: 112 exceptions); no duplicate links (4);
navi owner always an end (2 shared navi nodes); length exactly `max(1, floor(d))`;
navi within 1/8 m of the chord midpoint (21% of stock off it); navi width =
min(end widths) (125 exceptions); no navi with 0 + 0 lanes (12); no cell slack; no
train crossing bit (never in stock).

## 10. The compiler

`saearth.generate.pathnodes.compile_paths(graph, options) -> CompiledPaths`.

Input: `PathGraph(vehicle=RoadGraph(nodes, edges), ped=PedGraph(nodes, edges))` with
`GraphNode(x, y, z, traffic_signals, parking)`, `VehicleEdge(a, b, points,
lanes_forward, lanes_backward, width, median, road_class, traffic_level, highway,
spawn_probability, bridge, boats, roadblocks, light_a, light_b, phase_a, phase_b)` and `PedEdge(a, b,
points, width, traffic_level, spawn_probability, crossing)`. Plain dataclasses in
local metres; `raw_flags` / `raw_width` exist so the decompiler can reproduce stock
values exactly.

What it does, in order:

1. Resamples each edge polyline: Douglas-Peucker (vehicle 1.0 m, ped 0.5 m), drop
   vertices closer than 1 m to a kept one, then split segments longer than the
   spacing (vehicle 40 m, highway 60 m, ped 25 m; never more than 250 m because of
   the length byte). Positions are quantised to 1/8 m.
2. Builds links (duplicates dropped with a note), node flags (traffic level from the
   class or the edge, bit 8 coupled, highway or not-highway, spawn, boats,
   roadblocks; junctions take the busiest level and the highway bit of any edge;
   parking on dead ends), widths (median for vehicles, path width for peds).
3. Drops the smallest components if a kind has more than 255 (noted), or refuses.
4. Assigns cells from quantised positions; orders each file vehicle nodes first, then
   ped nodes, each in emission order (edges sorted by a full key, chain order inside
   an edge), which reproduces stock-like chains and makes the output independent of
   the input edge order.
5. Links sorted by (area, node); flood fill as in section 7; one navi node per
   vehicle link, owned by the lower end, at the floor midpoint, in the midpoint's
   cell, ordered by (owner, slot), with lanes, width = min(end widths) and lights on
   the links that carry traffic into a signalised node (bit 14 when the owner is the
   lit end). With resampling, each lit approach gets a stop node `signal_link`
   (16 m) before the junction, so its navi node, where cars stop, is 8 m out (on an
   edge lit at both ends and shorter than 32 m, a node in the middle). The phase is
   `phase_a` / `phase_b` of the edge when given (the props stage passes the phase
   its light model shows), else `signals.assign_phases` over the lit links into
   that node: approaches are grouped by axis, each group takes the game's rule on its
   mean axis, and if both groups land in one window the group nearer a window edge
   takes the other phase, so crossing roads always alternate.
6. Intersection flags: given per ped edge, or detected where a ped link crosses a
   vehicle link in plan within 2.5 m of height (bridges excluded); 3 when that
   vehicle link has a light.
7. Limits (below). Output is deterministic: the tests compile twice and with the
   edge list reversed and compare bytes.

### Limits enforced per file

| Limit | Value | Source | On overflow |
|---|---|---|---|
| navi nodes per file | 1024 | 10-bit navi id | thin, then refuse |
| links per node | 15 | 4-bit count | refuse |
| nodes per file, links per file | 65535 | u16 ids and link base | thin, then refuse |
| components per kind | 255 | u8 flood fill | drop smallest (default) or refuse |
| link length | 255 m | u8 | spacing capped at 250 m |
| lanes per direction | 7 (3 bits); clamped by default to 2 on one-way links and 1 + 1 on two-way links (the stock maxima; options `max_lanes_per_direction`, `max_lanes_two_way`) | | clamp, counted in the report |
| stock peaks: 985 navi, 2889 nodes, 6328 links per file | | | reported as notes, not enforced |

Thinning multiplies spacing and tolerance by 1.5 for every edge with a node in an
offending cell and recompiles, up to a factor of 64. `PathLimitError.problems`
names the file, the limit, the value and the maximum, for example
`nodes0.dat: navi nodes is 1200, the maximum is 1024`.

## 11. Stock round trip

Decompile the 64 stock files into the input graph (2925 vehicle graph nodes and 3806
edges, 7482 ped graph nodes and 10173 edges), compile with `resample=False` (keep
every stock node), compare per field, matching nodes by quantised position. Output
of `test_regenerated_tables_match_stock`:

| Field | Match |
|---|---|
| vehicle / ped nodes present | 30587 / 30587, 37650 / 37650 |
| vehicle / ped links present (graph isomorphism on positions) | 62936 / 62936, 80682 / 80682 |
| vehicle node flags | 30587 / 30587 |
| ped node flags | 37646 / 37650 |
| vehicle / ped node width | 100%, 100% |
| link count per node | 100% (vehicle), 100% (ped) |
| intersection flags | 100% (vehicle and ped) |
| flood-fill partition | 212 / 212 components map one to one, both ways |
| flood-fill id value | 99.10% vehicle, 96.18% ped |
| navi lanes, both directions | 31468 / 31468 |
| navi traffic light end | 31468 / 31468 |
| navi traffic light behaviour | 31468 / 31468 |
| navi direction (within one unit) | 31468 / 31468 |
| navi width | 31343 / 31468 (99.60%) |
| navi position within 1/8 m / 1 m | 78.57% / 84.75% |
| navi owner at the same end | 61.78% |
| link length | 99.47% vehicle, 99.58% ped |
| nodes in the same file | 30581 / 30587, 37639 / 37650 |
| files with equal vehicle / ped / navi / link counts | 56, 54, 40, 47 of 64 |

Every remaining difference is explained:

- Ped node flags (4): the four stock nodes with a duplicate link; we drop the
  duplicate, so their link count is one lower. Same cause for some link counts.
- Nodes in another file (6 + 11): the 17 stock nodes on cell lines (section 2). With
  the 25 navi nodes whose off-chord stock position falls in another cell than our
  midpoint, these explain every per-file count difference.
- Flood-fill ids and navi owners: both follow node numbering, and our numbering is
  ours (emission order), not Rockstar's authoring order. The partition and the
  owner rule itself match exactly.
- Link lengths: stock floors the unquantised distance (section 3).
- Navi width: stock is not always min(end widths) (section 4).
- Light behaviour: exact because the decompiler passes the stock phase on. Derived
  from geometry instead, the game's orientation rule misses 4 of 1689 (section 4).
- Navi position: 21% of stock navi nodes sit off the chord (section 4); we always use
  the midpoint.

With resampling on (default options), the stock graph compiles to 45104 nodes
(stock 68237; 43552 before the stop nodes at lit approaches), every file passes the
invariants and stays under 1024 navi nodes.

## 12. Not settled without running the game

Each needs a short in-game test with a generated file in a ModLoader folder:

1. **Bit 8.** Put bit 8 on a traffic-level-0 road (breaking the stock coupling) and on
   none of a level-2 road; watch whether ordinary traffic still spawns on each.
2. **Empty files.** Stock has no empty cell. Load a map whose outer cells have zero
   nodes; walk and drive into them.
3. **Memory address 0.** All our nodes have 0 where stock has stale pointers; load and
   drive through several areas.
4. **More than two lanes each way, and 2 + 2 two-way links.** Neither occurs in stock,
   so the compiler clamps them to 2 and 1 + 1 by default. Compile a 3 + 3 and a
   2 + 2 road with the clamps raised and watch lane use and junction behaviour. If
   cars misbehave, multi-lane roads should become one-way carriageway pairs (as in
   stock) before they reach the compiler.
5. **Counts above the stock peaks** (2889 nodes, 6328 links, 985 navi per file, up to
   1024 navi): fill one cell, stream it in and out repeatedly.
6. **Navi node in the other cell.** A road crossing a cell line with the navi node in
   the non-owner file (the wiki calls cross-area navi nodes unreliable): drive across
   repeatedly, with the line at the edge of the streamed area.
7. **Median (path width).** Set a 5 m median on a two-way road and see whether lanes
   move apart.
8. **Traffic lights.** A four-way junction with `traffic_signals`: lights cycle, cars
   stop on red on both phases, peds use the crossing flag 3. See
   `docs/spikes/08-traffic-lights.md` for the first run on Lock Haven.
9. **Spacing.** At 40 m spacing and 1 m tolerance, check that cars do not cut corners
   at junctions and bends; tighten if they do.
10. **Flood-fill numbering.** Whether anything (GPS route finding, emergency services)
    assumes the main network is 1 and boats 2.
11. **Parking, roadblocks, spawn probability and traffic level.** Densities and parked
    cars on a test street per setting.
12. **Zero-lane links** (12 in stock): whether cars avoid or use them.
