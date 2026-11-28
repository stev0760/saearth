# Stock model effects: the "2d effects" San Andreas stores as data on a model

Date: 2026-11-26. Scope: everything the stock game attaches to a model as data instead of geometry
(lights, particles, ped spots, road sign text and so on), how the stock map uses it, what our tool does
today, and what a generated map could gain.

Evidence labels used on every claim:

- **measured**: parsed by a throwaway script from the developer's own SA 1.0 US install (read-only). Scripts
  were kept outside the repo. Only counts and names are reported here, no asset bytes.
- **read**: from documentation or the reverse-engineered source. The checkout is `local/reference/gta-reversed`
  (files named inline); the web page is the GTAMods wiki "2d Effect (RW Section)". Behaviour is described in
  our own words.
- **inferred**: reasoning from the above, not seen in game.

Nothing here was tested in game. Section 7 lists what must be.

## 1. Plain-language summary

The game keeps a small list of "effects" inside each model file. Each effect is a point in the model's own
space with a type and a few numbers. When the model is loaded the game reads the list and acts on it: it
draws a glowing dot at night (a street lamp), lets pedestrians sit on a bench, starts smoke from a chimney,
draws four lines of text on a road sign, registers a door you can walk into, and so on. None of this is
geometry, so it costs almost nothing in file size or triangles. The effect list is a normal section of the
DFF model file, so a generated model can carry it too. Our writer does not write it yet (section 5).

What the install showed:

1. **Your guess about road signs is half right.** The text of stock highway signs is data, not texture
   painted on the board. But the blank board models (`gen_roadsign1`, `gen_roadsign2`, `vgs_roadsign*`,
   texture `roadsignbackground128`) carry no effects at all (measured). The text sits on a *different*
   model, one of 207 road-section models (names like `cunte_roads14`, `laeroad03`, `gsfreeway4_lan`), and
   its position is stored in **world coordinates**, not relative to that model (measured: all 489 sign
   positions are thousands of units from the model's own origin and within 400 m of where it is placed). So
   the text is an overlay that finds the board by its world position. Every one of the 207 models is placed
   exactly once in the stock map (measured), so one distinct text means one model.
2. **Lights are the biggest free win and we already get them.** 327 stock models carry 2203 lights
   (lamp posts, traffic lights, billboards, bollards). Our maps place stock lamp and traffic light models,
   so they glow at night already (the effect travels with the model). Generated geometry has no lights.
3. **Ped attractors make a map feel alive.** 916 attractors on 266 models. The ones that matter for a
   generated town: park benches (616 stock placements, people sit), shop fronts (602 "look at" spots: a ped
   stops, looks in the window, leaves), steps and porches (people sit on them), lounge chairs (sunbathers).
4. **The sign font is a fixed single-byte Latin bitmap font** (8 x 16 pixel cells, one texture in
   `particle.txd`). No accents, no Cyrillic, Greek, Arabic or CJK. Our name boards already solve non-Latin
   names with generated textures, which stays the right route for those. Effects text suits ASCII names only.
5. **The effect list inside a DFF has no 100-slot cap**, unlike effects declared in IDE files (a 100-slot
   table, 97 used by the stock game). So we must put effects in DFFs, never in IDE.

## 2. How an effect is stored in a DFF

Layout (measured on all 1851 stock DFFs that have one; read from
`Plugins/TwoDEffectPlugin/2dEffect.cpp` and the wiki; the three agree).

- Location (measured): inside the **geometry's Extension** chunk, as a chunk with id `0x253F2F8`. In every
  stock model the geometry extension holds, in this order: bin mesh `0x50E`, breakable `0x253F2FD`, night
  vertex colours `0x253F2F9`, then 2dfx `0x253F2F8`. All 18795 measured effect lists were at path
  Clump > GeometryList > Geometry > Extension.
- Body (measured, no leftover bytes in any model): `uint32 count`, then per entry:
  `float x, y, z` (12 bytes), `uint32 type`, `uint32 data_size`, then `data_size` bytes of type-specific data.
- Reader behaviour (read): an entry of a known type whose size is not one of the accepted sizes is skipped
  and dropped from the count. An unknown type is not skipped correctly (the reader keeps going), so never emit
  an unknown type. Types 2 (unused), 4 (sun glare) and 5 (interior) never appear in a DFF (measured); the
  reader treats sun glare as unreachable.
- The effect store is per model: all instances of the model share one effect list (read).
- For clump models the game finds the first atomic whose geometry has effects (read: `BaseModelInfo.cpp`),
  so one atomic with effects is enough.

Common header is 20 bytes. Sizes below are the data size field. All multi-byte values little endian.

### Type table (counts measured on gta3.img + gta_int.img)

| Type | Name | Data size | Effects | Models | Kind of model that carries it |
|---|---|---|---|---|---|
| 0 | Light | 80 (76 also accepted) | 2203 | 327 | lamp posts, traffic lights, billboards, bollards, signs, interior lamps, 32 aircraft/boat models |
| 1 | Particle | 24 | 64 | 43 | chimneys, vents, fountains, fire torches, waterfalls, ashtrays, bin bags |
| 3 | Ped attractor | 56 | 916 | 266 | shop buildings, benches, casino tables, steps |
| 6 | Entry/exit (enex) | 44 | 78 | 71 | house exteriors (all "building" kind) |
| 7 | Road sign text | 88 | 489 | 207 | road-section models (139 road, 59 land, rest props) |
| 8 | Trigger point | 4 | 33 | 7 | basketball hoops/nets, auto gates, bandit slot machine |
| 9 | Cover point | 12 | 15007 | 1210 | buildings (857), walls, trees, props |
| 10 | Escalator | 40 | 5 | 4 | casino and mall escalators |
| 2, 4, 5 | unused / sun glare / interior | none in DFF | 0 | 0 | see IDE section below |

1851 distinct model names carry at least one effect (1681 in gta3.img, 170 in gta_int.img). No models in
`models/generic`, `player.img` or `cutscene.img` were scanned (generic holds only 5 helper models).

### Type 0: light (80 bytes)

Offsets measured on 2203 entries (corona and shadow names decode cleanly at these offsets).

| Offset | Size | Field | Notes |
|---|---|---|---|
| 0 | 4 | colour RGBA | alpha 200 on most (measured) |
| 4 | 4 | float corona far clip | mostly 100 (measured) |
| 8 | 4 | float point light range | 0 means none; lamps use 12, traffic lights 18 |
| 12 | 4 | float corona size | lamps 1 to 4 |
| 16 | 4 | float shadow size | |
| 20 | 1 | flash type | table below |
| 21 | 1 | corona reflection on/off | 110 of 2203 set |
| 22 | 1 | flare type | always 0 (measured) |
| 23 | 1 | shadow colour multiplier | 40 on 1701, 60 on 253 |
| 24 | 1 | flags1 | bits below |
| 25 | 24 | corona texture name | always `coronastar` (measured) |
| 49 | 24 | shadow texture name | always `shad_exp` (measured) |
| 73 | 1 | shadow Z distance | |
| 74 | 1 | flags2 | bits below |
| 75 | 3 | signed bytes: light direction x, y, z | (0,0,100) means up; 2012 of 2203 |
| 78 | 2 | padding | holds stray bytes in stock files (measured); write zero |

Both textures come from `particle.txd` (read: the loader switches to the "particle" texture dictionary;
measured: `coronastar` 128x128, `shad_exp` 32x32 are in it). A 76-byte entry (no direction) is also accepted
(read); direction then defaults to up. Stock uses only 80 (measured).

flags1 bits (read: wiki + `Entity.cpp`): 1 check obstacles; 2 and 4 fog type; 8 no corona; 16 only at long
distance; 32 active by day; 64 active by night; 128 blinking 1. Measured values: 64 (night only) 938, 96 (day
and night) 686, 32 (day only) 207, plus small groups with 1, 2, 4, 6 added. flags2 bits: 1 only seen from
below; 2 blinking 2; 4 update height above ground; 8 check direction (corona hidden when seen from behind);
16 blinking 3. Measured: 0 on 1906.

Flash type (read, wiki and `Entity.cpp`; counts measured): 0 steady (1648); 1 random flicker (189); 3, 4, 5
animated at 4x, 2x, 1x speed (260, 14, 2); 6 flicker variant (4); 7 traffic light, colour follows the signal
phase (45); 8 train crossing, needs the crossing object (8); 10 only in rain (1); 11 to 13 on/off cycles of
5/5, 6/4, 4/6 (32 with 11). 2 is random-when-wet and 9 a bridge-light flash (none measured).

How the game uses a light (read, `Entity.cpp` `ProcessLightsForEntity`): per frame, for each visible entity
with lights, a corona (the glowing sprite) is registered with the colour scaled by the time-of-day sprite
brightness; day/night flags fade it with a day-night balance; if point light range is non-zero a real
dynamic light is added; if shadow size is non-zero a light pool shadow is cast on the ground. Entities
tilted more than about 16 degrees from upright (up vector z below 0.96) skip all lights. Runtime caps
(read): 64 coronas and 32 point lights at once in the whole game (`Coronas.h`, `PointLights.cpp`).

### Type 1: particle (24 bytes)

A name, zero padded to 24, of a particle system defined in `models/effects.fxp`. The game starts it when the
entity is created and ties it to the entity (read). Measured names and counts: `insects` 11 (bin bags, fly
killer), `waterfall_end` 9, `fire` 9 (torches, dragon), `vent` 6 and `vent2` 4 (roof vents), `smoke30m` 5
(`refthinchim1`, plant stacks), `water_fountain` 5, `smoke30lit` 4 (`refchimny01`), `flame` 3,
`cigarette_smoke` 2, `water_fnt_tme` 1, `WS_factorysmoke` 1, `smoke50lit` 1, plus a few others. The names
must exist in the install's `effects.fxp`; we cannot add systems (it is a game file) but can use any stock name.

### Type 3: ped attractor (56 bytes)

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | attractor type (below) |
| 4 | 12 | queue direction |
| 16 | 12 | use direction (the way the ped faces while using it) |
| 28 | 12 | forward direction (the offset from the point where the ped stands) |
| 40 | 8 | external script name, `none` when unused |
| 48 | 4 | probability a ped is present, percent (stock 75 on 638, 25 on 218, 100 on 42, 79 on 18) |
| 52 | 1 | unknown (35 on 18, else 0) |
| 53 | 1 | unused |
| 54 | 1 | flags: bit 0 disables the attractor (set on 5 stock effects) |
| 55 | 1 | unused |

Types (read: wiki table, `ePedAttractorType`; counts measured): 0 ATM 2; 1 seat 90; 2 stop 8; 3 pizza 16;
4 shelter 39; 5 trigger script 137; 6 look at 602; 7 scripted (invalid); 8 park (lie down) 15; 9 step (sit on
steps) 7.

Behaviour (read: `Population.cpp`): while generating pedestrians, the game picks entities near the player,
asks each for a random free attractor, and spawns a ped standing on it with the "use attractor" task. Types
0, 1, 2 appear only between 09:00 and 20:00; types 3 to 9 at any time. Peds of some types never spawn at
attractors (dealers, medics, firemen, criminals, bums, prostitutes). Script names (`COPLOOK`, `BROWSE`,
`COPSIT`, `DANCER`, `SHOPPER`, `BARGUY`, `PRISONR`, `PHOTO`, `STRIPM`, `OTBWTCH`...) restrict which ped kind
may use the spot (cops for the cop ones, strippers for `DANCER` and so on). Measured scripts: `none` 780,
`SHOPPER` 25, `BARGUY` 23, `COPLOOK` 18, `PRISONR` 11, `BROWSE` 10, `PHOTO` 9, `DANCER` 8, `STRIPM` 7, `OTBWTCH` 4.
Type 5 launches a script brain by name, so it needs a stock mission script to exist (`none` at 137 effects
means plain use; these are casino tables and chairs, which only work inside the casino interiors).

Who carries them (measured, with stock placements): seat: `parkbench1` 616, `stonebench1` 102, `lounger` 54,
house and office models (`sw_woodhaus03` and similar); look at: 183 shop-front building models, 602 effects
(`laejeffers02`, `vgnshopnmall02`, `figfree4_lan`, `cornerstore_01`, `casinoblock2`...); step: house models
(`compmedhos1_lae` 22, `ganghous01_lax` 12); park: `laemacpark01`, `laemacpark02`, `venlaw_grnd`; pizza and
shelter: San Fierro and country town blocks (`sw_block*`, `sw_shopflat05`); stop: Las Venturas road pieces;
ATM: `kb_chr_tbl_test`, `vgndwntwnshop1` (only two models, no stock ATM prop carries one).

### Type 6: entry/exit (44 bytes)

Fields (read: wiki, `2dEffectStream.h`): float enter angle; float enter radius x, y; float exit position
(offset from the effect); float exit angle; int16 interior id; flags1 (byte); sky colour (byte);
interior name 8 bytes; time on (byte); time off (byte); flags2 (byte; bit 2 means the door is timed); padding.
When the entity is created the game registers an entry/exit marker at the effect's world position (read:
`Entity.cpp`). All 78 measured use interior id 0, flags 6, names of generated "house shell" interiors
(`LAHS1B`, `SFHSM2`, `VGHSB3`...), time on 23 to off 6, flags2 20. The wiki warns this type can crash the
game if misused. Our project already makes doors through the IPL `enex` route (`spikes/20`); this type would
only matter for doors tied to a model.

### Type 7: road sign text (88 bytes)

| Offset | Size | Field |
|---|---|---|
| 0 | 8 | board size: width, height (floats, world units) |
| 8 | 12 | rotation: x, y, z in degrees |
| 20 | 2 | flags (below) |
| 22 | 64 | text: four lines of 16 bytes, zero or `_` padded |
| 86 | 2 | padding |

The position in the entry header is where the board centre is. Flags (read: wiki and `2dEffect.cpp`;
distributions measured on 489): bits 0-1 line count (1 = 1 line, 2 = 2, 3 = 3, 0 = 4); bits 2-3 characters per
line (0 = 16, 1 = 2, 2 = 4, 3 = 8); bits 4-5 text colour (0 white, 1 black, 2 grey, 3 red). Measured: 4 lines
122, 3 lines 200, 2 lines 159, 1 line 8; 16 characters per line 474, 8 characters 13, 4 characters 2; white 476,
red 10, black 3. Board sizes seen: 2.2 x 1.1 (97), 5.0 x 2.5 (48), 5.6 x 2.7 (40), 2.38 x 1.4 (32), up to
12 x 4. About 600 distinct line texts occur across the 489 signs (many are repeated on several signs).

How the game draws it (read: `CustomRoadsignMgr.cpp`, `Entity.cpp`):

- When the entity is created, for each sign effect the game builds a small mesh at run time: one quad per
  line, stacked and centred on the effect, each quad textured with a tiny texture made by copying glyph cells
  from the font. Each character is 8 x 16 pixels; a line is `characters x 8` pixels wide. Line height is the
  board height divided by the line count, drawn at 95 percent, width is the full board width. So glyphs are
  stretched to fill the board; keep width : height near (chars x 8) : (lines x 16) for undistorted letters
  (inferred from the quad maths).
- The quad lies in the local x-y plane facing +z, then is turned by the rotation (z first, then x, then y,
  read) and moved to the effect position. Colour is a material tint over a white glyph (white, black, grey,
  red).
- Text is drawn each frame when the carrying entity is rendered, so it appears and vanishes with that model's
  draw distance. Within 40 units it is fully opaque; from 40 to 500 units it fades to nothing (read).
- Signs are one-sided (backface culled) unless the engine says otherwise: **inferred**; check in game.
- **World space (important).** The reverse-engineered code applies the effect position as given and never
  multiplies by the entity matrix, unlike lights, particles and attractors. The data agrees: stock sign
  positions are world coordinates. For a model placed once, bake world coordinates into the effect. If a
  model carrying text is moved or rotated, the text does not follow (inferred from read plus measured).
  The one-sign-model-many-placements case corrupts: the game keeps one text atomic per effect, not per
  instance (read), so only one instance would be right. Use one model per text.
- Orientation convention: of 28 stock signs near a blank board with a clear facing, the composition z, then x, then y
  put the text on the same side as the board's front for 27 (one opposite); the rest were ambiguous because
  blank boards are double sided (measured, weak). Example stock rotations:
  (90, 0, 0) facing -y; (-90, 0, 180); (0, -90, -90). Copy the stock convention and verify in game.

### Sign font (read, measured)

- Texture `roadsignfont` in `particle.txd`: 32 x 512 pixels, 32-bit with alpha, white glyphs (measured).
  Cells are 8 x 16 pixels, 4 columns by 32 rows; rows 0 to 25 hold glyphs (104 cells with ink, measured),
  rows 26 to 31 are empty. Row 26 column 0 is the blank cell used for any unmapped character.
- Characters are single bytes. The cell for each byte comes from a fixed table in the exe. The reverse-
  engineered table lists 86 characters: `A-Z a-z 0-9 ! # $ % & ( ) * + - . : ; < > ? @ [ ] ^ { | } ~`. Any other
  byte draws the blank cell, including all bytes above 127.
- Caveat (measured): stock text also uses `"`, `'`, `/` and `_` (`Back_O'_Beyond`, `B/Berry_Acres`), and the
  font has 18 occupied cells the 86-entry table never reaches (they show a quote mark, apostrophe, comma, a
  slash and symbols/icons in rows 20 to 25). So either the real table is larger than the port, or the port
  dropped cases. `_` serves as the space character in stock text. Treat the safe set as the 86 above plus
  `_` for a blank, and test `' " / ,` in game.
- Icons: `^ < > # % ~ } { | @` draw arrows and shield style symbols in stock text (stock lines such as
  `^_Dillimore`, `Airport_}_#`, `Julius_T_W_East`). Their exact pictures were not viewed.
- Limits (read): no per-sign limit is visible in the code. Each sign allocates one small texture per line when
  its model is created, so many nearby signs cost memory and creation time (inferred). Stock maximum on one
  model is 8 signs.

### Type 8: trigger point (4 bytes)

An int index. Entities can look up the position of their trigger point by index (read: `FindTriggerPointCoors`;
used by scripts for basketball hoops, gates and slot machines). Measured: 33 effects, indexes 0 to 7, on
`bskball_lax`, `bskballhub_lax01`, `gate_autol`, `gate_autor`, `kb_bandit_u`, `vgsxrefbballnet` and `...net2`.
No use for generated maps unless we write scripts that query them.

### Type 9: cover point (12 bytes)

Two floats (the direction the cover faces, x and y) and an int usage: 0 low cover, 1 wall to the left, 2 wall
to the right (read: `CoverPoint.h`, `Cover.cpp`). When a *building* entity is created, each effect becomes a
cover point on the map that combat peds (including police) can use (read). Measured: 15007 effects, usage 1
and 2 about 7000 each, 0 on 1011, on 1210 models, 857 of them buildings. This is the biggest count in the
game, which shows the artists put cover on building corners.

### Type 10: escalator (40 bytes)

Three positions (bottom, top, end) and a direction byte (0 down, 1 up), 5 effects on 4 models (measured). The
game turns it into a moving escalator that carries peds and the player (read). Only for interiors.

### IDE `2dfx` section (read, measured)

Effects can also be declared in an IDE file under a `2dfx` section: `model id, x, y, z, type, fields...`.
Measured: 54 IDE files have the section, 97 lines in total, and every line is type 5, "interior", on the
`gen_int*`, `int_veg` and similar interior shells (about 40 distinct ids). The section feeds a table of
**100 entries** for the whole game (`ModelInfo.h`: `NUM_2DFX_INFOS = 100`, read), so only 3 are free. Do not
use IDE `2dfx`. The type 5 effect describes a room for the random-furniture system (size, door, windows,
no-go zones, seed), only for interior shells. The IDE loader for it is not reimplemented in the reference
checkout, so its full field order is not documented here.

### IDE item flags (not effects, but data on a model)

Per-model bit flags in IDE lines (read: `Enums/eItemDefinitionFlags.h`): 1 road (wet effect), 4 draw last,
8 additive, 32 animated, 64 no z-buffer write, 128 do not receive shadows, 512 glass type 1, 1024 glass type 2,
2048 garage door, 4096 damageable, 8192 tree, 16384 palm, 32768 does not collide with flyer, 2^20 tag,
2^21 no backface culling, 2^22 breakable statue. These do not change effects.

## 3. How the stock map uses them (measured)

Stock IPL placements were counted from `gta.dat` text files plus binary streams in both archives:
50935 placements of 12839 models, the same totals as the catalogue. "Placements x effects" below means the
sum over placements of effects on the placed model.

| Type | Models with it (placed) | Stock placements x effects | Notes |
|---|---|---|---|
| Light | 327 (276) | 18782 exterior, 3584 interior | top models below |
| Particle | 43 (36) | 878 | chimneys, vents, fountains, torches |
| Attractor | 266 (266) | 2021 | benches 616+102, tables, shops |
| Enex | 71 (68) | 580 | house exteriors |
| Road sign | 207 (207) | 489 | each model placed once |
| Trigger | 7 (7) | 224 | hoops, gates |
| Cover | 1210 (1191) | 60653 | buildings |
| Escalator | 4 (4) | 12 | interiors |

Light carriers by exterior placements x effects: `cj_traffic_light4` 5040 (720 placements, 7 lights each),
`mtraffic1` 3060, `lamppost2` 1455 (485 placements, 3 lights), `lamppost3` 1303, `lamppost1` 845, `mlamppost`
844, `trafficlight1` 816, `streetlamp2` 578, `sub_floodlite` 360, `billbd2` 360, `vegaslampost` 351,
`bollardlight` 330, `streetlamp1` 319. Lamp posts: one light, night only (flags 64), steady, point light range
12, corona size 1 to 2.5, warm orange (255,148,52) or white. Traffic lights: day and night flags (96), flash
type 7, range 18, red, amber, green entries on one model. Billboards: 6 to 12 night-only white coronas. Airport
lights: 45 effects on one model with corona size 800 far clip (`airport_11_sfse`).

Road signs: 139 of the 207 text carriers are road models, 59 terrain, 5 street-furniture. They are all in the
country (111), Los Santos (59), Las Venturas (29) and San Fierro (8) road sets. The blank boards they label are
separate stock models near the effect position: within 6 m of a text effect the stock map places
`ce_roadsign*` (109 hits), `cxrf_desertsig*` (65), `gen_roadsign*` (37), `lamotsig*` (64), `sf_frwaysig*` (16),
`vegasmotsign*` (12). `gen_roadsign1` (15 placements), `gen_roadsign2` (11) and `vgs_roadsign1` (15) are only
a few of these boards. Typical text: place names with an arrow glyph (`Bluffs_^`), route notices
(`NO_SPEEDING`, `PATROL_CARS`), and a joke sign (`Lances and Spiky Balls!`, 12 x 4 red).

Effects also sit on 32 vehicle models in gta3.img (aircraft and boats: navigation and landing lights, all
type 0). Cars use separate light dummy frames instead (read: not parsed here, no car has 2dfx in the scan).

## 4. What our tool does today (measured and read from our repo)

- `engine/src/saearth/writers/dff.py` does **not** write a 2dfx section. Its docstring lists 2dfx as "not
  written, assumed not required". The geometry extension holds only the bin mesh. Models are one frame, one
  geometry, one atomic.
- The catalogue reader (`catalog/dffread.py`) only records that a 2dfx chunk exists (`has_2dfx`), not what is
  in it. It never reads effect contents.
- `writers/ide.py` skips `2dfx` sections when parsing and never writes them.
- Our generated streetscape places **stock** models (lamp posts, traffic lights, bins, benches; see
  `generate/props.py` and `docs/spikes/07-props.md`). Those carry their own effects, so stock lamps glow at
  night and stock benches already have sitting spots. Worth confirming in game: every placement orientation
  we use keeps the lamps within the 16 degree tilt limit.
- Generated buildings, roads, bridges, name boards, parapets and terrain tiles carry no effects. In
  particular generated bridge lamps are stock lamp models (lit), while building windows, entrances and shop
  fronts have no lights, attractors or enex effects. Our shop doors are IPL enex lines (`spikes/20`), not
  model effects.
- Name signs (`spikes/26`) are generated textures drawn from bundled fonts, so they already support Latin,
  Cyrillic, Greek and several others (eight scripts seen in game, CJK needs a font file).

What the writer would need: (1) accept a list of effects per model; (2) append chunk `0x253F2F8` after the
night colours chunk in the geometry extension with count, then entries as in section 2; (3) fixed-size
payload builders for types 0, 1, 3, 7 (sizes 80, 24, 56, 88); (4) validation: type known, size exact, names
at most 23 characters plus zero, `_` for blanks in sign text and ASCII only; (5) a round trip test using the
reader in `dffread.py` extended to parse entries, plus a comparison against our own measured stock layouts
(never against copied stock bytes). Cost is small: about one function per type and the chunk wrapper. It is
the same geometry-extension place where `rwfury` writes the bin mesh, so the writer needs to emit raw chunk
bytes there (the current `encode_dff` already builds the extension by hand).

Also required for light effects to look right: the corona and shadow textures `coronastar` and `shad_exp`
exist in the stock `particle.txd`, so we only reference them by name; no texture of ours is needed.

## 5. Ranked opportunities for a generated map

Benefit: how much the player notices. Cost: engineering. Risk: chance it does not work or harms the build.

| Rank | Opportunity | Benefit | Cost | Risk | Notes |
|---|---|---|---|---|---|
| 1 | **Lights on generated lamp posts, bridge lamps, building entrances, shop signs** (type 0). Night only, steady, corona size 1 to 2.5, range 12 for lamps, 0 for facade lights | High: night is the biggest visible difference from a flat grey map; works with no textures | Low: one type, one payload, put on small generated props or on the tile model at world-local positions | Low to medium: 64 corona and 32 point light caps; tilted models are skipped; a lamp pole mesh we draw ourselves is not needed because stock lamp props already carry it | Use stock presets from the measured table (`lamppost1` colour 249,145,34; range 12; flags 64). Try facade lights first on generated shop fronts and doors |
| 2 | **Ped attractors on benches, shop fronts, steps** (type 3) | High: people sit and stare into windows | Low to medium | Medium: needs peds, the 09:00 to 20:00 rule for sit and stand, direction vectors (queue, use, forward) must be right or peds face walls; `none` script only | Benches already work through stock `parkbench1`. Shop fronts: type 6 look-at, probability 75, script `none`. Steps and porches: type 9 sit. Needs in-game test of direction vectors |
| 3 | **Road and highway sign text on generated sign boards** (type 7) | Medium to high for motorways and junctions: exit names that match the real map | Medium: one carrier model per text, world coordinates, ASCII only | Medium: world-space positioning; unclear which characters really render; text is lost if the model is moved; sign count memory | Place the board with our own geometry or a stock blank board, then put the text on a small tool-made carrier model at the same spot. Stock does the same |
| 4 | **Smoke on chimneys, vents** (type 1, `smoke30m`, `smoke30lit`, `vent`) | Medium: cheap life on roofs | Low | Low: only needs a stock particle name; check `effects.fxp` has it (it is stock, so yes) | Our generated chimneys (`spikes/18`) could carry it only on cold-weather presets; keep optional (stock GTA tone does not need it everywhere) |
| 5 | Fountain, waterfall particles (types 1) on parks | Low to medium | Low | Low | `water_fountain` is stock; works where we place a fountain prop |
| 6 | Cover points on generated building corners (type 9) | Low to medium in gunfights; invisible otherwise | Low (12 bytes each) | Medium: only buildings; wrong directions make peds stand in the open | Skip until combat is a goal |
| 7 | Entry/exit markers in model (type 6) | Low | Medium | High (can crash, per wiki) | Keep using IPL enex |
| 8 | Escalators, trigger points, sun glare | None for exteriors | | | Skip |
| - | Interior effects in IDE | None | | High (100-slot cap) | Never |

Non-Latin place names:

- **Cannot** use road sign text (type 7): the font is single-byte, 86 mapped characters plus `_`, one language of
  glyphs. Names must be transliterated to ASCII (for example `Zhukovskiy`) or use our generated textures
  (`spikes/26`, which already render eight scripts).
- **Possible with work**: replacing the stock `roadsignfont` glyph images in a work-copy `particle.txd` so that
  mapped Latin cells draw another alphabet (Cyrillic or Greek fits 52 to 66 letters in the 86 mapped cells).
  That changes every stock sign in the work copy, so it is only sensible for a map that replaces all stock
  signs. CJK does not fit (104 cells in total).
- **Not affected**: lights, particles, attractors (no text).

## 6. Not measured or not read

- The exact exe table for sign characters beyond the 86 in the port, and the pictures of the 18 unmapped cells.
- The text layout of the IDE interior type 5 line and how furniture uses it.
- How the exe orients a sign atomic relative to the board (the port's code never shows entity-matrix use).
- `effects.fxp` contents (names beyond those seen in model files).
- No in-game evidence for anything in this document.

## 7. What must be tested in game before relying on it

1. A tool-made model with one type 7 effect at a world position near a blank board: does the text appear,
   at which rotation values, on which face, and does it appear for a model placed with a non-zero heading?
2. The characters `' " / , =` and `_` as a space.
3. A light effect on a generated model: night only versus day and night flags, tilt, corona and point light
   limits near many lamps.
4. A bench-like generated model with a seat attractor: direction vector conventions (use, forward, queue) and
   the 09:00 to 20:00 rule.
5. The same model placed twice with a sign effect (expect only one correct).
6. A DFF whose effect section has an invalid size (the game's skip path) so the writer's validation matches.
7. Whether adding effects to a model that also has no night colours chunk (as our DFFs today) loads, since
   stock puts 2dfx after it.
