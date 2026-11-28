# Stock tunnels: how San Andreas builds them, and what a generator needs

Research note, 2026-11-26 (night). Topic: how the stock map makes tunnels and
underpasses (road and rail), what data goes with them, and what a generator that builds
the ground as one continuous height surface per tile has to do to get a real railway or
road tunnel (the second test town, Cochem, has a railway in a tunnel; the tool tried to
dig a 236 m cutting).

Nothing here was run in the game (another agent had it). Every claim carries a mark:

- **[M] measured**: parsed from the user's install (read only) with throwaway scripts in
  the scratch folder `scratchpad/research-night2/` (not in the repo): all text IPLs under
  `data/maps` and all binary IPL streams in `gta3.img` (9,315 text and 36,569 binary
  placements), `cull.ipl` and `tunnels.ipl`, the model catalogue
  (`local/library/catalog/index.json.gz`), the collision and model files of the tunnels
  (through `rwfury`), the 64 path files (68,237 nodes) and `tracks*.dat`.
- **[R] read**: documentation or reverse-engineered source, file named. The reverse-
  engineered project is `local/reference/gta-reversed` (behaviour described in my own
  words, no code copied); GTAMods wiki page CULL.
- **[I] inferred**: my reasoning from [M] and [R]. Needs a game test.

No asset bytes are copied here. Model names, counts and sizes are given because they
are interop facts about the user's install.

---

## Part A. Plain-language summary

### How the stock game makes a tunnel

The stock map does **not** dig tunnels into its ground. A tunnel is a separate model (a
tube with its own road or rail surface, walls, a roof and the two portal faces), placed
under a ground that goes on over the top of it. The hill above is the ordinary landscape
model of that block and stays whole. Only where the bore comes out of the hillside does
the landscape have an opening, a few metres at each mouth. Measured on seven
representative bores (the road tunnels of San Fierro and the south-west, the country
road tunnels, three kinds of railway tunnel): the ground is 4 to 79 m above the bore
floor along the whole bore except the last 12 or so metres at each end, where there is
no ground triangle over the floor at all. So the "hole in the landscape" is only the
portal mouth; the hill is one piece of ground over a separate tube.

The bore is split into pieces: usually the bore in one model (60 to 230 m long, 100 to
2,500 vertices, 70 to 600 collision faces), sometimes a second piece without collision
(a visual shell), plus a low-detail stand-in (a LOD model of 5 to 15 percent of the
vertices, drawn out to 600 to 1,500 m) that is placed at the same spot.

### What goes with it

- **Roads and rails run through it as ordinary nodes**, at the bore floor height, deep
  under the ground above. Road path nodes in the tunnels have no special flags, nor do
  the pedestrian nodes inside the road tunnels (sidewalk nodes) nor the train track
  nodes. Nothing marks a node as "in a tunnel".
- **A "no rain" cull zone covers every stock tunnel**, except the four Las Venturas
  train tunnels, which have no zone and no flag at all and still work (this is the key
  fact for a minimal version).
- **Optional tunnel rendering flags**: used only by the Los Santos railway trenches, the
  airport car park of San Fierro and a few underground buildings. They hide the outside
  world while the camera is inside and need flagged placements plus zones. Our text
  placement files can carry the flags.
- **Darkness is baked in**: the bore's collision faces carry a lighting value that cars
  and people take (a low value inside), and the tunnel model has both day and night vertex
  colours.

### What it means for a generator

- Keep the terrain. Do not dig. Put a tube under it and open the terrain only at the two
  mouths.
- **A tunnel needs three things**: the tube (model plus collision), the path nodes or
  track nodes at the tube's floor, and a cut in the terrain at each portal. Zones, flags
  and lights are extras.
- **Rail minimal version looks viable** (trains need no collision, nodes can lie under the
  ground): leave the terrain alone, end the visible track where the terrain closes over
  it, and let the track continue underground unseen. **Road minimal version is not
  viable for through traffic**: a car on a node under the ground has no collision to stand
  on (the stock bores carry their own).

### Ranked plan

1. **Test first** (Part G): a train track under a hill with no model (rail minimal), and
   a car on path nodes under the ground with no model (to see what the game does).
2. **Rail, minimal**: nodes under the hill, line visibly ends where the surface rises
   over it. No zone, no flag.
3. **Rail and road, bore**: tube model with collision, portal cuts in the terrain, nodes
   at the floor, "no rain" zone, dark collision lighting.
4. **LOD stand-in** for bores over about 100 m (distance drawing).
5. **Tunnel rendering flags and zones** (only if the outside world must be hidden, for
   example for long bores in dense built-up terrain).
6. **Lamps, signs, portal detail**.

---

## Part B. Inventory of stock tunnels and underpasses

### B1. Names

[M] Catalogue models whose names say tunnel, underpass, subway or train entrance (by
name pattern), with the stock placements. Counts are of the main (collision) model;
each has a LOD stand-in with the same position unless stated.

| Region | Models | Where |
|---|---|---|
| San Fierro, road | `tunnel_sfe`, `tunnel_sfw` | the long hill tunnel on the east/west road through the hills (z 55 to 66) |
| | `parktunnel_SFS` | the park tunnel under the south-west hills (z about 5 to 36) |
| | `golftunnel1..4_SFS` | four short bores under the golf course road |
| | `southtunnel_01`, `_03`, `_03A`, `_04`, `Stunnel_1A_SFSe` | the south side tunnels (Doherty area) |
| San Fierro, rail | `newtunnelrail_SFS` | rail tunnel (no matching track nodes in the files) |
| Country, road | `cuntytunnel`, `cuntytunnel2` (west), `cuntetunnel1` and `cuntetunnel1A` (east), `con_tunll_sup03`, `cn_tunlbarrier` (north) | Flint, Palomino and Angel Pine area hill tunnels |
| Country, rail | `des_ltraintunnel2` (desert), `laetraintunn01..03` (east of Los Santos) | |
| Las Venturas, rail | `vgsNtraintunnel01..04` (+ `lodNtraintunnel01..04`) | four short bores along the north line |
| Los Santos, rail (trenches) | `RailTunn01..05_LAw`, `RailTunn01..04_LAw2`, `RailTunn01_LAwN`, `lastranentun1_LAS`, `lastranentun4_LAS`, `MsCpTunn2_LAe2` (a road) | the railway dips below the streets in trenches with a roof |
| Underground car parks and other | `ugcarpark_SFe`, `vgnpolicecparkug`, `aircarpark_*_SFSe`, the aircraft carrier and warehouse sets | tunnel-flagged ones: see C3 |
| Interiors (not tunnels) | `otunnel` | a tunnel inside the stadium interior |

### B2. Representative bores, measured

[M] from the catalogue (`dff` vertex and triangle counts, `col` faces and boxes) and the
placements. Outer envelope (bounding box) of the model in its own frame.

| Model | Kind | Length x width x height, m (envelope) | Vertices | Triangles | Collision faces | Surfaces in collision | LOD stand-in (vertices, draw distance) |
|---|---|---|---|---|---|---|---|
| `tunnel_sfe` | road, hill | 229 x 58 x 11 | 2,347 | 1,392 | 518 (+6 boxes) | tarmac 260, default 232, stairs 32 | `LODnel_sfe` 354 v, 800 m |
| `tunnel_sfw` | road, hill | 46 x 62 x 11 | 1,121 | 614 | 240 | | |
| `parktunnel_SFS` | road | 166 x 32 x 31 | 1,026 | 504 | 221 | | `LODparktunnel_SFS` 131 v, 600 m |
| `southtunnel_03A_SFS` | road, straight | 205 x 12 x 6 | | | | | |
| `southtunnel_04_SFS` | road | 311 x 46 x 15 | 1,138 | 576 | 576 | | |
| `cuntytunnel` | road, hill | 224 x 30 x 22 | 647 | 352 | 352 | | `lodtytunnel` 137 v, 800 m |
| `cuntetunnel1` / `1A` | road, hill | 194 x 44 x 31 | 3,340 / 248 | 1,913 / 248 | 605 / **0** | | `LODcuntetunnel1` 1,500 m |
| `des_ltraintunnel2` | rail, hill | 109 x 103 x 10 (curved) | 1,220 | 616 | 400 | | `lod_des_tunnel2` 320 v, 1,200 m |
| `laetraintunn03` | rail, hill | 221 x 17 x 10 | 2,522 | 1,730 | 198 | | `LODlaetraintunn03` 104 v, 1,500 m |
| `vgsNtraintunnel01` | rail, short underpass | 118 x 54 x 9 | 518 | 380 | 296 (all rail-track surface) | | `lodNtraintunnel01` 800 m |
| `RailTunn02_LAw` | rail trench with roof | 126 x 11 x 6 | 363 | 288 | 144 (rail 60, default 84) | | `LODRalTun2LAw` 69 v (48 tri), 800 m |
| `RailTunn01_LAw2` | rail, with ramp | 177 x 27 x 8 | 605 | 310 | 182 | | `LODlTunn01_LAw2` 800 m |

- All of them have both day and night vertex colours (`night`, `prelit` true in the
  catalogue). Only one (`RailTunn01_LAwN`) carries 2D effects (lights); the others take
  their light from baked colours and from separate lamp placements. [M]
- Draw distance of the bore itself is 100 to 300 m; of its stand-in 400 to 1,500 m. [M]
- One bore is one model; a long tunnel is several (`golftunnel1..4`, `RailTunn01..05`,
  `southtunnel_01/03/03A/04`). Lengths per model are about 60 to 230 m. [M]
- A bore sometimes has a second, visual-only piece (`cuntetunnel1A`: 248 vertices, no
  collision) and small helper pieces (`cn_tunlbarrier`, 32 vertices; `con_tunll_sup03`
  a support). [M]

### B3. The hill above and the hole in the landscape

[M] by casting vertical rays at the floor of each bore against the collision of every
other model within 220 m:

| Bore | Floor samples | With ground above | Cover above the floor (min / median / max, m) | What the ground above is |
|---|---|---|---|---|
| `tunnel_sfe` | 19 | 17 | 7.5 / 16.9 / 37.9 | city blocks and road models (the "hill" is built over) |
| `laetraintunn03` | 19 | 19 | 12.1 / 36.5 / 79.4 | a landscape block (`cuntEground23`) |
| `cuntytunnel` | 87 | 81 | 3.7 / 24.8 / 33.7 | landscape blocks (`cuntwland21b`, `cuntwland22b`) |
| `des_ltraintunnel2` | 48 | 44 | 6.8 / 11.4 / 18.3 | landscape pieces (`ne_bit_*`) |
| `RailTunn02_LAw` | 12 | 12 | 12.5 / 13.0 / 27.9 | plaza and street models (a trench under a city block) |
| `vgsNtraintunnel01` | 35 | 15 | 3.6 / 4.1 / 5.5 | a road deck over a land-block trench |

- **The hill above is a separate model** (landscape block or built-over city models),
  not part of the bore. [M]
- **The hole is only at the mouths**: the floor cells with no ground above are the
  ends (2 of 19, 6 of 87, 4 of 48 cells; with a 4 m cell size, about 8 to 24 m). The
  landscape block has an opening where the bore comes out; elsewhere the ground is
  continuous. [M, I for "the block is cut"]
- At the mouths there are also other ground models at floor level (`bigvicgrnd_sfe`,
  `vegasn_nland`): approach ground. [M]
- Shallow cover also exists: 3.6 to 5 m over the Las Venturas underpass and 3.7 m at one
  point of a country tunnel; there the roof is just under the surface. [M]

### B4. Stand-ins at distance

[M] Every bore has a LOD model at the same position with the draw distance above
(600 to 1,500 m), 5 to 15 percent of the vertices, no collision. In Los Santos the LOD
carries the same tunnel flag as the bore (so it is hidden with it). The LOD placement is
linked to the bore through the placement file's LOD index. [M, partly: the index column
exists in every placement line; I did not check each link]

---

## Part C. What data accompanies a tunnel

### C1. Cull zones: the flag mapping, settled

[M] `cull.ipl` holds 1,230 zone lines: 1,165 of 11 fields (attribute zones) and 65 of 14
fields (mirror zones). `tunnels.ipl` holds 36 zones of 11 fields. The engine reads the
line as: centre, a first half-vector (x, y), the bottom z, a second half-vector (x, y),
the top z, then the word; the box is the centre plus and minus both vectors, between the
two heights. [R] `FileLoader.cpp`, `CullZones.h`

Words found (cull.ipl: 8 for 1,109 zones, 1 for 64, 16384 for 29, 33792 for 15, 4096 for
6, 0 for 4, one each of 2, 9, 1024; tunnels.ipl: 10240 for 19, 128 for 14, 2048 for 3):

| Bit | Name | Evidence | Confidence |
|---|---|---|---|
| 1 | camera close in; in the 14-field lines it is the **mirror** bit | the 64 zones with word 1 are all 14-field lines at interior heights (z about 1000); the lone word 9 is a small zone in the open | mirror: measured; camera close in: read |
| 2 | camera outside; in 14-field lines, "screens" | one zone, 14 fields, interior | read |
| 8 | **no rain** (rain-free, police-helicopter-free) | **32 of 38 stock tunnel placements (every San Fierro, country and Los Santos rail tunnel, plus the underground car parks) lie inside a word-8 zone**; the six that do not are the four Las Venturas train tunnels, `tunnel_sfw` (inside a fewer-cars-and-peds zone instead) and `MsCpTunn2_LAe2`; 1,109 zones is the umbrella set for every covered or underground place | measured, strong |
| 128 (0x80) | **tunnel transition** | engine code: a zone with this bit goes to the separate tunnel list and the bit is removed from the normal word; the zones are the big boxes around the portal approaches (150 to 325 m half sizes in Los Santos) | read, plus measured sizes |
| 2048 (0x800) | **tunnel** | engine code as above; the long thin boxes that enclose exactly one bore and its LOD (17 to 30 m half width, 57 to 155 m half length) | read, plus measured |
| 8192 (0x2000) | **unknown** | always together with 0x800 (19 zones: 13 in Los Santos, 6 at the San Francisco airport); the bit stays in the normal list after the tunnel bits are removed, but I found nothing in the reversed code that reads it | unknown; not needed |
| 1024 (0x400) | **fewer peds** | one zone alone, covering `parktunnel_SFS`; 15 zones combine it with 0x8000, all big city boxes over Los Santos and Las Venturas; the header's comment above this entry is the Vice City meaning (ocean water effects), which fits none of these zones | probable |
| 4096 (0x1000) | **military zone** (five stars) | the six zones are at the two military sites: the Area 51 base (x 190 to 333, y 1861 to 2011) and the San Francisco naval base (x -1357 to -1482, y 308 to 504) | measured, strong |
| 16384 (0x4000) | extra air resistance | 29 long boxes along the main roads of Los Santos and the Las Venturas strip, 30 m tall | probable (fits "cars cannot reach top speed") |
| 32768 (0x8000) | fewer cars | the 15 city boxes above | probable |

So the earlier worry (the header's comments looked shifted) comes down to **one wrong
comment, the one above 0x400**; the rest of the header matches the data.

Limits: 1,300 normal zones, **40 tunnel zones** (stock uses 36), 72 mirror zones. [R]
`CullZones.h`. A map that does not load the stock `tunnels.ipl` has all 40.

### C2. Tunnel rendering rules

[R] `Renderer.cpp`, `CullZones.cpp`, `FileLoader.cpp`:

- A placement can carry a **tunnel** flag and a **tunnel transition** flag. The text
  placement line's third column ("interior") is read as one 32-bit word: the area code in
  the low byte, bit 9 (512) "don't stream", bit 10 (1024) underwater, **bit 11 (2048)
  tunnel**, **bit 12 (4096) tunnel transition**. [R] the loader reads it into the
  instance-type word; [M] the stock text IPLs carry such values on 34 placements (2048:
  20, 4096: 10, both: 4) and the binary streams on 402 more (tunnel 394, of which 132 also
  carry the redundant-stream bit; transition 8). So **a text placement file can set the flags** (the third column is
  2048 and so on).
- Each frame the camera position is looked up in the tunnel zone list. If the camera is
  in a tunnel zone (and not in a transition zone), only tunnel-flagged and transition-
  flagged placements are drawn; everything else (the whole outside) is skipped. In a
  transition zone both worlds are drawn. Outside any such zone the tunnel-flagged
  placements are not drawn. Vehicles take the flag of the placement whose collision they
  stand on, so they are drawn or hidden with the bore. [R]
- Stock use [M]: only the Los Santos railway trenches and tunnel entrances (19 long zones
  plus transition boxes), the San Francisco airport car park and a handful of underground
  sets (an arms factory, a crack factory, a car showroom, the aircraft carrier). **The
  road tunnels of San Fierro and the country, and the Las Venturas train tunnels, use no
  render flag at all.** [M]

### C3. Lighting and darkening

- **Vertex colours**: every stock bore has day and night colour sets (catalogue
  `night`, `prelit`). [M] The darkening seen inside is these baked colours.
- **Collision lighting**: each collision face carries a light byte (day in the low
  nibble, night in the high nibble; 15 is full). The game reads it for the face a car or
  ped stands on and uses it as the brightness of that car or ped (it is what makes a car
  go dark in a tunnel). [R] `Object.cpp`, `CarGenerator.cpp` (collision lighting is set
  from the contact point), `ColBox.cpp`. [M] stock values: road tunnels at 4 to 7 of 15
  for day and night alike (`tunnel_sfe` 0x55, 0x44, 0x66; `southtunnel_04` 0x22, 0x44,
  0x33); `RailTunn02_LAw` day 4, night 0; ordinary roads day 15, night 3 (0x3F); the Las
  Venturas rail underpass 0xFF (not darkened: it is a trench). [I] the nibble order.
- **Lamps**: no 2D light effects on the bores except one; lamps are separate placements.
  [M]
- No game-wide "in a tunnel" darkening was found in the reversed code (only the
  placement flags above and the per-face brightness). [R, absence of evidence]

### C4. Audio

[R] The audio enums list two scripted location slots named after tunnels (Bayside tunnel,
Easter tunnel), but the stock main script has no reference to them by number [M], and no
stock cull word carries the "room for audio" bit (0x200) [M]. How the tunnel sound (echo,
loud engine) is chosen is **not resolved**; treat tunnel audio as stock-automatic. [I]

---

## Part D. How roads, pedestrians and trains pass through

### D1. Vehicle and pedestrian path nodes

[M] 16 bores checked against all 68,237 nodes (nodes within 9 m of the bore collision and
within its height range plus 4 m):

- Road tunnels have **vehicle nodes at the bore floor**: `tunnel_sfe` 23 nodes, `cuntytunnel` 21,
  `cuntytunnel2` 18, `cuntetunnel1` 31, `parktunnel_SFS` 16, `newtunnelrail_SFS` 18 (a rail tunnel with a road beside or over it), `tunnel_sfw` 5, `golftunnel1` 5, `southtunnel_03` 9,
  `Stunnel_1A` 6. `southtunnel_04` shows none (the nodes may be farther than the 9 m).
- Road tunnels also have **pedestrian nodes** inside (sidewalk nodes: 29 in `tunnel_sfe`,
  35 in `tunnel_sfw`, 36 in `parktunnel`).
- **The nodes carry no special flags.** Their flag words are ordinary: traffic level 0 or
  1 (full or normal), highway or "not highway" bit as for any road of that area, spawn
  probability 15, width 0, no roadblock, no emergency-only. Nothing in the 28-byte record
  says "tunnel" or "underground". [M]
- The nodes sit at the bore floor height, **deep under the ground above** (cover 7 to 38
  m in the road tunnels above). The game accepts that. [M]
- Rail tunnels have no vehicle nodes (rail traffic is not on the path files). The Las
  Venturas rail underpass has 2 vehicle and 9 pedestrian nodes: the road over it. [M]

### D2. Train tracks

[M] `tracks.dat` and `tracks4.dat` have nodes **inside the bores at the bore floor**:
`laetraintunn03` 28 nodes at z 25.3 to 27.6 (the bore floor spans 25.3 to 35.7, and the
hill above it is 12 to 79 m higher), `vgsNtraintunnel01` 12, `des_ltraintunnel2` 11,
`RailTunn02_LAw` 11 (z -5.5 to -5.0), the Los Santos entrances 8 to 16. The fourth
column (station flag) is 0 inside every bore. So a tunnel on the track file is just nodes
at the right height, nothing else.

Already known from `docs/research/trains.md` [R]: a random train needs no collision
under it; a node in a tunnel zone is skipped as a spawn place while the player is more
than 6 m above it and outside such a zone; a player-driven train derails on a sharp turn
unless a vertical line upward from a carriage hits something within 100 m (so a hill
above counts as "in a tunnel"). With a hill over the line, the derail rule is already
relaxed by the ground.

### D3. What the game needs so that cars and trains do not pop to the surface

[M] and [I]:

- **Trains**: nothing beyond the nodes. They are placed kinematically along the track
  at the node height; a train below the terrain is simply hidden by the opaque terrain
  surface. [I] from `trains.md` (placed between nodes, no collision needed).
- **Cars and pedestrians**: they need **collision under them at the node's height** (the
  bore's own collision). Every stock tunnel carries it (518 faces in `tunnel_sfe`), the
  one without collision (`cuntetunnel1A`) is a visual shell. How the game places a newly
  made car whose node lies under the ground when the ground collision is above and none
  is below, is not shown by the code I read (the car generator routine is not in the
  reference); **untested**. Code that does exist shows other car and pedestrian routines
  asking for "ground z at x y" (which would return the terrain above), so this is a real
  risk for a bore without its own collision. [R]/[I]
- The stock tunnels give the vehicle's flag from its collision placement for rendering
  (C2), only for tunnel-flagged ones.

---

## Part E. Rules for a generator

### E1. Where the map data says "tunnel"

[I] (OpenStreetMap conventions; the current pipeline already keeps `tunnel`, `layer` and
`bridge` tags, `docs/spikes/14`):

| Tag | Treatment |
|---|---|
| `tunnel=yes`, `tunnel=building_passage`, `covered=yes` on a road or rail way | tunnel candidate; split by length |
| `tunnel=culvert` | not a vehicle or rail tunnel: ignore for this feature (water) |
| `location=underground` or `layer` of -1 or lower together with `tunnel` | tunnel, fixes the stacking order against crossings; a negative layer without `tunnel` and no road above is **not** a tunnel (tag error): keep the current handling |
| `railway=subway`, `railway=light_rail`+`tunnel` in a city | deep metro: skip (no stock model; far below the ground) |
| `tunnel=building_passage` shorter than about 25 m | a passage through a building footprint, not a bore: an opening in the building |
| any tunnel shorter than about 40 m under a road or rail crossing | an underpass like the Las Venturas trench: lower the line under the deck with the existing bridge logic (the crossing road is the "roof") |
| tunnel segment 40 m or longer | bore |

### E2. Leaving the hill intact and cutting only the portals

1. Keep the tile's ground as it is (no digging along the line).
2. Take the line's floor profile (the existing graded profile through the tunnel, level
   or on the design grade) and add the clear height (road 4.5 m, rail 5.5 m [stock envelope
   6 m]) plus a roof slab of 0.8 m: the **roof level**.
3. The bore stretches where the terrain surface is at least about 1.5 m above the roof
   level. The first and last metres, where the terrain falls below that, are the
   **portal approach**: the portal is where the ground surface crosses the roof level
   (the hillside slope face).
4. At each portal cut the terrain mesh: remove the terrain cells over the bore's footprint
   from the portal face back to where the cover reaches the roof level plus 1.5 m, so the
   mouth is open to the sky; put a headwall (retaining wall faces) on the cut. This is
   the stock arrangement (the opening is 8 to 24 m long, measured). Where the cover is
   already below the roof, the line is **in a cutting** with sloped sides, not a bore.
5. Cutting before the portal: from the line's grade down to the portal face, graded as
   the current road bed (open-cut section) with retaining walls if the slope is steeper
   than 1:1.5.

### E3. The bore and its collision

- **Cross-section** [M outer envelopes, I clear sizes]: road, two lanes: outer about 14 m
  wide by 6.3 m high (stock `southtunnel_03`, `southtunnel_03A`: 11.8 to 14 m by 6.1 to
  6.3 m); rail, two tracks: outer about 11.4 m wide by 5.8 m high (`RailTunn02_LAw`);
  single-track rail: scale down to about 8 m wide by 5.5 m high. Clear opening of road
  tunnels at least 4.5 m high (trucks) and the lane width plus 0.6 m each side.
- **Pieces**: split the bore in pieces of at most about 120 to 200 m (stock 60 to 230 m);
  each piece is one model: floor with the road or rail surface, side walls, a roof; the
  portal pieces (headwall and wing walls) as separate small models so one portal can be
  reused.
- **Collision**: floor faces with the carriageway's surface (the road surface id for
  roads, the rail-track surface for rails), walls and roof as default surface; 150 to 600
  faces per 60 to 230 m; boxes only for kerbs. The light byte on the faces: day and night
  both 4 to 7 of 15 inside the bore, full at the portal mouths. [M] values; [I] mapping.
- **Vertex colours**: both colour sets (day and night), dark inside (about 0.25 to 0.4
  of the outside value), blend over the first 10 m at each mouth.
- **Stand-in**: for a bore model over about 100 m a LOD at 5 to 15 percent of the
  vertices (a plain tube with the portals), draw distance 600 to 1,500 m, no collision,
  linked through the placement LOD index. The hill's own LOD stays.
- **Depth**: no rule beyond cover: roof level at least 1.5 m under the surface for the
  whole bore (the stock minimum is 3.6 m at the Las Venturas underpass, 7.5 m inside
  hills).

### E4. Marking the zone

- **"No rain"** (word 8): one box per bore (or per chain of pieces) that covers the bore
  with 2 m of margin to each side and from the floor minus 1 m to the roof plus 2 m. This
  is what every stock hill tunnel has. [M] Normal zone file (`cull` section), 1,300 max.
- **Tunnel flag and tunnel zone** (words 2048 and 128, flag 2048 / 4096 on the placements):
  only if the outside world must be hidden (a long bore under a dense town). It needs the
  bore and its LOD flagged 2048 in the placement's third column, a tunnel zone (2048)
  around the bore, a transition zone (128) around each mouth big enough to see the
  approach (stock: 150 to 325 m half size), and at most 40 such zones. Skip in version 1.
- **Fewer peds** (1024) over a road tunnel: optional, as the park tunnel.

### E5. Paths

- **Road**: vehicle nodes along the bore at the floor height (plus the generator's usual
  node height over the surface), ordinary flags; pedestrian nodes only if there is a
  sidewalk in the bore (stock has them). The links through the tunnel are ordinary.
  The nodes must not be thinned out: the stock tunnels have a node every 8 to 10 m.
  [I] spacing from the counts above (23 nodes on 229 m).
- **Rail**: track nodes at the floor, the station flag 0.

---

## Part F. A minimal first version, and the full version

### Minimal first version: leave the terrain alone, end the visible line at a portal

**Rail**: viable on stock behaviour [I].

- The track nodes run under the hill at the line's profile (no digging). The ground
  surface covers them. A train under the ground is hidden by the terrain (opaque), and
  needs no collision [trains.md, R].
- The visible line ends where the terrain surface rises above the track: the rail bed
  mesh, ballast and rails are not drawn through the hill (cut the generated rail bed
  where cover over it is more than about 1 m).
- Trains going into the hill: the train body is hidden gradually as it passes under the
  surface; at a steep hillside it looks like the train drives into the slope (a few metres
  of clipping at the mouth). A tidy mouth needs the full version.
- Spawning: trains appear 170 to 220 m from the camera; a node under the hill is a valid
  place, the train is just not seen. No zone needed (stock Las Venturas works without).
- Derail check for a player-driven train: the hill above counts as a tunnel. OK.
- Risk: a player standing on the hill hears the train under him; acceptable.

**Road**: not viable for through traffic [I].

- A car on a node under the terrain has no collision to stand on. Either it falls out of
  the world, or the game puts it on the terrain above (the "pop"), neither acceptable.
- The honest minimal version for a road: **end the road and its nodes at the portal** (the
  visible road runs into the hillside, the player meets the hill face as a wall;
  vehicle and pedestrian nodes stop at the portal so traffic turns round), mark the
  hidden stretch as "not drivable". This hides the gap but is a dead end. A pass-through
  needs the bore model.

### Full version

The tube with collision, the nodes at its floor, the terrain cut at each mouth and the
no-rain zone (E2 to E5). Optional: LOD, lamps, tunnel flags.

---

## Part G. What must be tested in game first

In this order (each can be done on a small hand map with the existing harness):

1. **Rail minimal**: a short track dipping under a hill with no model, a train passing
   in and out; check the train is hidden under the surface, nothing pops, no derail, and
   how the mouth looks.
2. **Road under the ground, no collision**: three path nodes under a hill, a few traffic
   cars; look at what the game does (fall, pop to the surface, never spawn).
3. **Bore with collision, no portal cut, ground intact**: a tube model under the hill,
   drive a car through from an open end that sticks out of the hillside; check cars
   stay on the floor, traffic runs, streaming holds as the player enters, nothing falls.
4. **Portal cut**: terrain opening, headwall; seen from outside, no sky-gap, no
   z-fighting; the collision of the cut face.
5. **Lighting**: the face light byte (4 to 7) darkens a car in the bore; the nibble order
   (day or night in the low half).
6. **Zone**: a word-8 zone makes rain stop inside (a rain weather test); nothing else
   changes.
7. **Tunnel flags** (optional): a flagged placement, a tunnel zone and a transition zone
   hide the outside world while inside and show it at the portals.
8. **LOD**: the stand-in at distance without pop at the switch.
9. **Spawn**: ten minutes of traffic around a bore: cars use it, none appear on the
   hill; trains spawn and are not seen; the player's own train through the bore does not
   derail.
