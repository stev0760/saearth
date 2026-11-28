# Stock side jobs: where they live in the user's main.scm and what lifting them takes

Research note, 2026-11-26. Topic: the classic side jobs (taxi, paramedic, firefighter,
vigilante; also pimping, freight, burglary, trucking, quarry, valet and the others) and
whether they can be lifted at build time from the user's own stock `main.scm` into the
script our engine generates (`engine/src/saearth/scm/`). Owner's preference: lift, do not
rewrite, unless that proves unworkable.

Nothing here was run in the game. Marks:

- **[M] measured**: read from the user's v1.0 US install (read only) with throwaway
  scripts in the scratch folder (not in the repo): a header and mission-table parser, the
  local research disassembler `local/tools/scm/scmdis.py` (command table
  `local/tools/sblib/sa.json`), a GXT key checker. The whole `main.scm` (3,079,599 bytes)
  disassembled cleanly, main part and all 135 mission blocks.
- **[R] read**: documentation or reverse-engineered source, named. `local/reference/gta-reversed`
  was read as documentation only; no code is copied.
- **[I] inferred**: my reasoning. Needs a game test.

No script text, coordinate table or asset is copied here. Opcode names, offsets, global
variable numbers, stat ids and counts are interop facts. Zone labels and GXT key names
are given where they decide behaviour. Third-party text (script strings, zone names) is
treated as data.

## 0. Short answer

- All seven vehicle-based jobs (taxi, paramedic, firefighter, vigilante, burglary, freight,
  pimp) are started by **one 4,151-byte main-segment thread named `R3`**. It is nearly
  self-contained: about 20 global variables, no subroutine in the main segment. The
  mission blocks themselves are position independent and need only three kinds of patch
  (section 5). [M]
- **Firefighter and vigilante are world-free** (no hardcoded coordinates; they pick
  places from the road network around the player). Lift them as they are. [M]
- **Paramedic** needs the nine stock hospital positions replaced (inline float constants).
  **Taxi** needs 118 stock destination positions, their text keys and the stock region
  zone labels replaced. [M]
- Burglary, freight, pimping, trucking and quarry are tied to stock world data
  (burglary houses, rails, stock zone names, depot and quarry positions). Do not lift
  them now. [M]
- Recommendation in section 8: lift fire, vigilante, paramedic, taxi; write our own trigger
  loop (not a copy of `R3`); first proof is the firefighter.

## 1. Where they live

### 1.1 Header and table [M]

`main.scm` starts with six jump-chained header segments, as `engine/src/saearth/scm/minimal.py`
documents and writes. The mission segment (tag byte 1, file offset 53156) holds:

| Field | Stock value | Our writer writes |
|---|---|---|
| main size (bytes) | 194,146 | the real main size |
| largest mission size | 68,439 | 0 |
| mission count (u16) | 135 | 0 |
| exclusive mission count (u16) | 0 | 0 |
| largest local-variable count (u32) | 964 | 0 |
| then one u32 offset per mission | 135 entries | none |

Offsets are **absolute file offsets** and the first mission begins exactly at the main
size (mission 0 at 194,146). The blocks run back to back to the end of the file. Global
space is 43,800 bytes; the model-name table has 389 entries; the streamed-script table has
79 entries (matches `saearth.scm.stock.parse_header`, which already reads the model and
streamed tables). The stock main part is 194,146 bytes against the game's 200,000-byte
main limit (`MAIN_SCRIPT_SIZE`) [R, gta-reversed `TheScripts.h`].

### 1.2 How a mission is loaded [R]

`LOAD_AND_LAUNCH_MISSION_INTERNAL n` (0417) reopens `data\script\main.scm`, seeks to the
offset stored for index `n` and reads a fixed 69,000 bytes (`MISSION_SCRIPT_SIZE`) into the
mission buffer behind the main script (gta-reversed `Scripts/Commands/MissionCommands.cpp`,
`LoadAndLaunchMissionInternal`). Consequences:

- Mission blocks need not be inside the 200,000-byte main part; they can follow it in the
  file at any offset. A block must be 69,000 bytes or less (largest stock block 68,439).
- With a non-zero "exclusive mission count" the opcode treats ids differently; we keep 0.
- Mission scripts are exclusive: one at a time.

### 1.3 Mission table entries [M]

Index, script name (the first `SCRIPT_NAME` in the block) and block size (next offset
minus this offset).

| Idx | Name | Job | Size |
|---|---|---|---|
| 117 | TRUCK | trucking | 16,878 |
| 118 | QUARRY | quarry | 28,334 |
| 119 | BOAT | boat school | 38,543 |
| 120 | BSKOOL | bike school | 24,086 |
| 121 | TAXIODD | **taxi** | 19,257 |
| 122 | AMBULAN | **paramedic** | 15,080 |
| 123 | FIRETRU | **firefighter** | 11,394 |
| 124 | COPCAR | **vigilante** | 19,361 |
| 125 | BURGJB | burglary | 8,566 |
| 126 | FREIGHT | freight train | 3,537 |
| 127 | PIMP | pimping | 38,076 |
| 128 | BLOOD | Blood Ring | 17,679 |
| 129 | KICKSTA | Kickstart | 8,441 |
| 130 | TRIA | triathlon | 23,119 |
| 131 | BCOUR | bike courier | 16,463 |
| 132 | MTBIKER | mountain bike race | 14,957 |
| 133 | STUNT | stunt school | 3,452 |
| 134 | BUYPRO1 | buy-property helper | 4,327 |

Offsets for the four main jobs: taxi 2,875,890; paramedic 2,895,147; firefighter
2,910,227; vigilante 2,921,621. Valet parking has no entry in this table; a main-segment
thread `VALET_L` (at 84,314) launches something else and was not followed up. "Courier"
exists only as the bike courier (131). [M for the table, I for valet]

### 1.4 Trigger threads [M]

The main thread starts `R3` (76,402), `GYM`, `SHOOT`, `BLOODR`, `HOTR`, `KICKS`, `TRI`,
`ODDVEH` and others in one block at 59,560 to 59,704. `TRUCKS`, `QUARRYS`, `BSCHOO` and
`BIKES` are started from other start-up code. Each trigger loops on a wait (70 ms in `R3`;
global 56, value 250 set by the INITIAL mission, in the others).

`R3`, 76,402 to 80,553 (4,151 bytes), watches the player's vehicle and the pad:

| Job | Condition (numbers are vehicle model ids) | Extra |
|---|---|---|
| Taxi 121 | in a taxi (`IS_CHAR_IN_TAXI`), not water, not a "shortcut taxi" | sets g:728 |
| Paramedic 122 | in 416 (ambulance) | none |
| Firefighter 123 | in 407 (fire truck) | none |
| Vigilante 124 | in any police vehicle, or 425 (Hunter) | picks title COP_M, COP_M2 (model 415) or COP_M3 (425) |
| Burglary 125 | in 609, time of day 20:00 to 06:00 | sets g:660 |
| Freight 126 | in 537 or 538 (freight, Streak), stat 181 above 1 | sets g:640 |
| Pimp 127 | in 575 | sets g:636 |

All of them also need: mission flag g:1636 equal to 0, not in a minigame, bit 1 of g:1560
clear (a date or similar is running when set), player playing, and a press of button 19
or 14 (the code is duplicated, chosen by the controller mode in g:52, which the missions
write and `R3` only tests). A one-time help text (TTUTOR, ATUTOR, FTUTOR, CTUTOR, BTUTOR2,
FTUTORA, PTUTORA) is guarded by g:724, then `PRINT_BIG` of the title key and the launch.
`FRTEXT` (80,553) is a four-instruction thread: wait 5 s, clear help, print one help text.

## 2. What each job depends on outside its own block

### 2.1 Common to all [M]

- Player globals g:8 (player) and g:12 (player ped). Our writer already uses the same
  offsets (`PLAYER_CHAR = 8`, `PLAYER_ACTOR = 12`).
- g:1636 is the **mission flag** declared in the stock main by `DECLARE_MISSION_FLAG`
  (0180) at 56,548. 133 other places set and clear it. Every job sets it to 1 at start and
  0 at the end. Our script does not declare one today. [I that the game needs the
  declaration for `CAN_PLAYER_START_MISSION` and the "on a mission" checks]
- g:100 holds stat 181 (cities unlocked), read by the main thread at start (60,076) and by
  the `TRI` thread. `R3` tests it for freight. Our script already sets stat 181 to 4
  (`ALL_CITIES_UNLOCKED`) but would have to copy it into g:100.
- Scratch globals shared with other stock threads: g:52 (controller mode), g:64, g:136,
  g:140, g:192, g:224 (saved and restored by the taxi), g:252, g:276 to 300, g:736. Our own
  code must not reuse these.
- Each job keeps private state in globals the main segment never writes (listed in 2.2),
  many in the 32,792 to 32,908 range. They must keep their offsets or be remapped (5.1).
- Text: each job loads its own GXT table with `LOAD_MISSION_TEXT` (TAXI1, AMBULAE, FIRETRK,
  COPCAR, BURGLAR, FTRAIN, PIMP, TRUCK, QUARRY, BLOOD, KICKSTT, RACETOR, BCOU, STUNT, BOAT,
  BS) and prints from it and from MAIN. The trigger texts (TAXI_M, AMBUL_M, FIRE_M, COP_M,
  COP_M2, COP_M3, BURGLAR, BURGHEL, PIMP, TRUCK, QUARRY and the tutorials) are in MAIN. A
  checker run on the user's `american.gxt` (CRC-32 key hash as in
  `docs/research/zones-and-names.md`) resolved every key printed by blocks 117 to 134 except
  those listed at the end of section 4; all the table names exist. A shipped GXT must keep
  these stock tables and MAIN keys.
- Models: negative numbers in `REQUEST_MODEL` and `CREATE_*` are entries of the main
  script's model-name table. Block 121 uses entry 135 (a roof-sign object); 125 uses 190;
  118, 119, 120, 128 and 131 use others. Our builder already carries the stock model table
  verbatim (`StockTables.model_names`), so these resolve.
- Streamed scripts: only burglary (`BURG_BRAINS`, table index 23). Our builder already
  carries the streamed-script table.
- Audio: mission audio events, `SET_CHAR_SAY_CONTEXT`, one-off sounds and the
  mission-passed tune use stock banks; no script dependency.
- Start-up: no main job needs the INITIAL mission beyond g:56 and the contact-point globals
  of the other jobs (g:9400 to 9500 floats for quarry, trucking and the schools).

### 2.2 Per job [M]

**Taxi (121).** g:720 (fares this run), g:728 (started), g:732, g:1644, g:5964 (completed),
g:32792 to 32836. 2,118 instructions. `SET_TAXI_LIGHTS`, `IS_PLAYER_IN_SHORTCUT_TAXI`,
`SET_ALL_TAXIS_HAVE_NITRO`, animation block `MISC`, model -135. Passengers come from
`GET_RANDOM_CHAR_IN_ZONE` on the whole-map zone `SAN_AND`, which the game always creates,
so that works on our map [R: gta-reversed matches by zone label].

**Paramedic (122).** g:592 (started), g:1648, g:5948 (completed, 1 then 2), g:32840 to
32848. Uses `GET_INT_STAT 181`, `GET_CITY_FROM_COORDS`, `GET_CLOSEST_CHAR_NODE`, a decision
maker, and `START_NEW_SCRIPT` of `BACKON` (main offset 98,073: wait 5 s, `SHOW_UPDATE_STATS
1`, end). 1,942 instructions.

**Firefighter (123).** g:596 (started), g:600, g:5956 (completed, 1 then 2), g:32852 to
32884. `START_CAR_FIRE`, `START_CHAR_FIRE`, `GET_CLOSEST_STRAIGHT_ROAD`, `GET_NAME_OF_ZONE`
(writes a zone label into two global text variables), stat 181, `BACKON`. 1,605
instructions.

**Vigilante (124).** g:444 to 472, g:1664 (task status scratch), g:5952 (completed),
g:13584 to 13620, g:32888 to 32908; also g:192, 276 to 288 scratch. Groups, decision makers,
`GET_CLOSEST_CAR_NODE_WITH_HEADING`, `GET_CLOSEST_STRAIGHT_ROAD`, `GET_NAME_OF_ZONE`, weapon
models 336, 346, 349, 352, 355. 2,635 instructions.

**Burglary (125).** g:660, a garage handle array from g:32916, `CHANGE_GARAGE_TYPE`,
open and close garage, `ENABLE_BURGLARY_HOUSES`, `GET_CITY_FROM_COORDS`, streamed script
`BURG_BRAINS`, `IS_PROCEDURAL_INTERIOR_ACTIVE`, clothes, wanted level.

**Freight (126).** g:640, g:644; trains 537, 538, 569, 570, 590; `DELETE_ALL_TRAINS`,
`SWITCH_RANDOM_TRAINS`, `FIND_TRAIN_DIRECTION`; starts `FRTEXT`.

**Pimp (127).** g:636, g:648; 149 `IS_CHAR_IN_ZONE` tests against about 80 stock zone
labels; 25 ped models; mission audio.

**Trucking (117), quarry (118).** Contact positions are global floats set by the INITIAL
mission (g:9408 to 9416 quarry, g:9492 to 9500 trucking); the rest is inline (section 3).

## 3. World assumptions [M unless marked]

| Job | Hardcoded world data in the block | Other assumptions |
|---|---|---|
| Fire 123 | none | Places come from `GET_CLOSEST_STRAIGHT_ROAD` around the player: our path nodes need straight road pieces [I]. Zone names from `GET_NAME_OF_ZONE`: our zone labels need GXT names (the project writes them). With stat 181 below 2 the spots are limited to a stock coordinate box; at 4 the test is skipped. |
| Vigilante 124 | none | Nodes via `GET_CLOSEST_CAR_NODE_WITH_HEADING` and the straight-road call. Same stat 181 boxes. Needs a police vehicle to start (our parked-vehicle rules). |
| Paramedic 122 | nine hospital positions, 32 distance-test uses of them (three floats each); which hospitals count depends on stat 181 (0: three, 1: more, 2 and up: all) | Patients appear at random points in a box around the player, snapped by `GET_CLOSEST_CHAR_NODE` (ped nodes). `GET_CITY_FROM_COORDS` returns the map zone level; city 0 gives a time bonus. |
| Taxi 121 | **118 destinations** (35 LS, 46 LV, 28 SF, 6 countryside, 3 Tierra Robada), each a GXT key `TX_*` plus three inline floats; nine sprite-63 blips at stock positions; 16 zone tests (`LA`, `VE`, `SF`, `RED`, `FLINTC`, `WHET`, `ROBAD`, `BONE`) choose the pool | Stock `info.zon` has boxes with exactly those labels that together cover -3000..3000 (read from the install). A generated `info.zon` normally has none, so no pool would be chosen and no destination set. Taxi models 420 and 438 need a source (car generators). |
| Burglary 125 | 2 stock positions, house flags, garage names | `ENABLE_BURGLARY_HOUSES` turns on enex entries flagged as burglary houses in stock IPLs [I]; a generated map has none. Night only. |
| Freight 126 | 10 world floats | Needs `tracks.dat` rails and stations (`generate/rail.py`, `docs/research/trains.md`). |
| Pimp 127 | 199 world floats, 149 zone tests with stock labels | Stock labels and prostitute spots. |
| Trucking 117 | 185 `SET_LVAR_FLOAT` of world range | Stock depots. |
| Quarry 118 | 84 `CREATE_OBJECT`, 24 `CREATE_CAR`, 22 `SWITCH_ROADS_OFF` and back, checkpoints | The quarry itself. Not liftable. |
| Schools, races, Blood Ring, Kickstart, triathlon, courier | hundreds of world floats each | Stock tracks and arenas. |

Level handling: our map level is 1 everywhere. Fire and vigilante do not read the level.
Paramedic's `GET_CITY_FROM_COORDS` gives 1, so the city-0 bonus never applies [I]. Per
`zones-and-names.md`, in level 0 the game does not stream ambulances or fire engines for
accidents; level 1 does.

Vehicle supply: the trigger needs the player in a taxi, ambulance, fire truck or police
car. Stock gets them from parked generators and traffic. Ours come from the parked-vehicle
rules. That is outside the lift.

## 4. Rewards and completion flags [M]

| Job | Reward and where applied | Flag and stats |
|---|---|---|
| Taxi | At 50 fares: `SET_ALL_TAXIS_HAVE_NITRO 1` (0572), a 7000 bonus line, `PLAYER_MADE_PROGRESS 1`, `REGISTER_ODDJOB_MISSION_PASSED`. No hydraulics opcode appears in the block; any hop effect would be exe-side [I] | g:5964 = 1. Stats 149 (cash as taxi), 150 (passengers). |
| Paramedic | Level 12: 5000 (`ADD_SCORE`), max-health stat 24 raised by half (`GET_FLOAT_STAT`, `INCREMENT_FLOAT_STAT_NO_MESSAGE`), `PLAYER_MADE_PROGRESS 1` | g:5948 = 1 then 2. Stats 151, 158 (highest level via `REGISTER_INT_STAT`). |
| Firefighter | Level 12: `MAKE_PLAYER_FIRE_PROOF 1` (055D), `PLAYER_MADE_PROGRESS 1` | g:5956 = 1 then 2. Stats 153, 159. |
| Vigilante | Level 12: `INCREASE_PLAYER_MAX_ARMOUR 50` (055F), armour, `PLAYER_MADE_PROGRESS 1` | g:5952 = 1. Stats 152, 157. |
| Burglary | `SET_PLAYER_NEVER_GETS_TIRED 1` (0330, infinite sprint) in the last tier | Stats 191 to 194, floats 40, 41. No progress call. |
| Freight | `INCREASE_PLAYER_MAX_HEALTH 100` (055E), armour | two `REGISTER_ODDJOB_MISSION_PASSED`, one progress. |
| Pimp | `PLAYER_MADE_PROGRESS 1`, `REGISTER_ODDJOB_MISSION_PASSED` | Stat 171. |

Stat names from gta-reversed `Enums/eStats.h`: 149 cash made in a taxi, 150 passengers,
151 people saved in an ambulance, 152 criminals killed on vigilante, 153 fires extinguished,
157, 158, 159 highest vigilante, paramedic, firefighter level, 24 max health, 171 girls
pimped, 181 city unlocked, 191 to 194 burglary stats.

`PLAYER_MADE_PROGRESS` and `REGISTER_ODDJOB_MISSION_PASSED` are exe counters; the first
feeds the progress total our main sets with `SET_PROGRESS_TOTAL` (0 today). The reward
effects (nitro, fire proof, max armour, never tired) live in exe player and vehicle data,
not in script globals. Only the blocks call them (grep over main and all blocks). Whether
the exe saves them or the script must reapply them after a load was not checked [I,
untested].

For our totals: count a job once when its completion global is non-zero (taxi g:5964,
paramedic g:5948, firefighter g:5956, vigilante g:5952), or read stats 157 to 159 for
levels. Each of the four adds 1 to the stock progress total, so lifting all four raises our
total by 4.

Keys not found by the checker in MAIN plus the job's own table (so not proven to exist):
LD_DRV (119, 120), BRGSFSE, BURG_LK, VGELOCK (125), GETBIK2, GETBIKE (129), BCOU_1, BCOU_2
(131), RACES_3, RACE_52, RACE_53 (132). None is in the four main jobs. They may live in a
table loaded elsewhere or be dead strings; not followed up.

## 5. Relocating a block into a different main.scm

### 5.1 What needs patching and what does not [M]

- **Label offsets inside a mission**: jumps, gosubs and switch tables inside a block are
  negative numbers relative to the block start (for example `GOSUB -54` in the taxi block).
  They stay valid wherever the block sits. No patching.
- **Positive jump targets in a block** are addresses in the main part. Over blocks 117 to
  134 only these exist: `START_NEW_SCRIPT 98073` (BACKON) in 122 and 123, `START_NEW_SCRIPT
  80553` (FRTEXT) in 126, and two in 134 (`STEAL` and `PSCH` thread starts). The four main
  jobs need only BACKON, two instructions: write it as our own thread and patch the 32-bit
  target operand.
- **Global variable references** are absolute byte offsets into the 43,800-byte space (tag
  02 operands, text variables 0A and 10, array operands). Stock offsets used by the four
  jobs and `R3` are 8, 12, 52, 64, 100, 136, 140, 192, 224, 252, 276 to 300, 444 to 472,
  592 to 600, 636 to 660, 720 to 736, 1560, 1636 to 1664, 5948 to 5964, 13584 to 13620,
  32792 to 32908. **Our script uses 20, 24, 28, 2824 and 4996 to 5044** (`minimal.py`,
  `shops.py`, `pickups.py`). No overlap, so a verbatim copy keeps stock offsets with no
  remapping; we need a registry that reserves these offsets.
- **Model table**: negative model numbers refer to the stock table we already carry.
  Fire, vigilante and paramedic use none; taxi uses entry 135.
- **Header**: mission count = highest index kept plus one (we can keep stock indices and
  leave the other table entries 0, or renumber and rewrite our trigger); largest mission
  size = largest included block (19,361 for the four); largest local count = highest local
  index plus one (taxi 149, paramedic 241, fire 166, vigilante 277; so 277 + 1; the stock
  964 comes from the triathlon). gta-reversed stores these fields and ignores them on
  load [R]; what the game does with a too-small local count at run time was not checked,
  so set it large enough [I].
- **Saves**: a save stores each running non-external script's instruction pointer as an
  offset from script space [R, `TheScripts.cpp`]. Saves from one build do not carry to a
  differently laid-out main.scm. Already true for every rebuilt map
  (`stock-safe-houses.md`).

### 5.2 In-place patches (same size, no relocation) [I, from M]

These are 32-bit float operands (tag 06, 5 bytes) and can be overwritten without changing
sizes:

- paramedic: the nine hospital triples, 32 occurrences;
- taxi: 118 destination triples (`SET_LVAR_FLOAT` into locals 121, 122, 123) and nine
  blip triples. Their texts (`TX_LS1` and so on) are GXT keys: replace the entries in the
  GXT we ship with generated names. Pool sizes (35, 46, 28, 6, 3) and the switch tables
  that choose within them are fixed; fill each pool from our map and repeat entries when
  we have fewer. The eight zone labels in `IS_CHAR_IN_ZONE` are 8-byte strings (tag 09) and
  can be rewritten to labels of our own zones. Alternatively our `info.zon` could carry
  boxes with the stock labels; they use eight of the 379 zone slots, and they must not
  change the shown name (a whole-map box ties with `SAN_AND`, and the earlier one wins per
  `zones-and-names.md`).

### 5.3 Which route [I]

- **(a) Copy bytes and patch**: recommended for blocks. Blocks are position independent,
  the patch list is short and finite (a few positive targets, float constants, text
  labels), and behaviour is exactly stock. Cost: an operand walker. The research
  disassembler uses Sanny Builder's `sa.json`; its licence needs checking before it goes in
  the repo, otherwise hand-write the table for the few hundred opcodes these blocks use.
  Scanning for byte patterns without a table is possible but fragile.
- **(b) Disassemble to an intermediate form and reassemble**: our `Assembler` encodes a
  16-bit opcode plus tagged operands and absolute labels. It has no mission-relative
  (negative) targets, no 0871/0872 switch tables, no array operands (tags 07, 08, 0C, 0D,
  12, 13) and no 05B6 debug string. Adding them is real work for no benefit while the bytes
  can be copied.
- **(c) Keep a stock donor core**: the needed main pieces are `R3`, `BACKON`, `FRTEXT` and
  some globals. Keeping the stock main would drag in the whole story, gangs, girlfriends and
  the stock world's coordinates. No.
- **Triggers**: write the `R3` logic in our own `Assembler` (about 12 checks per job)
  instead of copying 4 kB with 60+ absolute jump targets. It also lets us drop jobs and add
  per-map settings.

Our writer today: `build_minimal_scm` writes the mission segment as
`struct.pack("<IIHHI", main_size, 0, 0, 0, 0)` and has no offset table, no blocks and no
relocation. It does have `Global`, `Label`, `Local`, `GlobalText8/16`, `Text`, `End`, the
stock header tables via `StockTables`, global space 43,800 as stock, and a 200,000 limit
check. The mission table, trailing blocks, `DECLARE_MISSION_FLAG` and a patch step are new
code.

## 6. A robust build-time lifter [I]

Detect and refuse:

1. File: size and SHA-256. The owner's v1.0 US file is 3,079,599 bytes, SHA-256
   `601def3baae766ce6a23e2f0b9b48f6b33c9a64e2fc32eb4f22ddea8b868b0fa` (a fact about the
   owner's install; other copies and versions are untested).
2. Structure: `parse_header` succeeds (six segments, tags `s 0 1 2 3 4`), global space
   43,800, mission count 135, main size 194,146, and the last block ends at the file end.
3. Find missions by name, not by index: the first `SCRIPT_NAME` of the block must be
   `TAXIODD`, `AMBULAN`, `FIRETRU`, `COPCAR`.
4. Per-block fingerprint (SHA-256 prefixes, measured): taxi 166c70a38304613d, paramedic
   9807a964eb23aae0, firefighter 4e656b875d4758df, vigilante 855756c2877a512c; `R3` bytes
   2fd6e5cf8950aee9. Match all or fall back; a partial match is not safe to patch.
5. Every patch location must hold the exact expected old bytes (opcode, tag, old value)
   before it is overwritten.
6. Every block at most 69,000 bytes; main plus tables under 200,000.

Fail cleanly: write no half-built script. Build the map without the jobs (today's minimal
script), warn naming what differed, and mark the jobs unavailable in the wizard with the
reason. Record the stock hash in the map's build record so a rebuild is reproducible
(rule 8). Fingerprints and patch lists may live in the repo; stock bytes may not (rule 1).

## 7. Open points to test or decide

- Whether `DECLARE_MISSION_FLAG` is required for `CAN_PLAYER_START_MISSION` on our map.
- Whether fire and vigilante work on our path files (straight-road lookup;
  `docs/research/path-nodes-format.md`).
- Whether the exe keeps nitro, fire proof, max armour and infinite sprint in saves.
- Taxi destination names: generated from POI or street names into the 7-character keys
  `TX_*` (names themselves are free text).
- Owner decisions: stock rewards by default (STATUS says stock tone by default); whether
  side jobs count toward progress totals (stock: yes, one each).

## 8. Recommendation

| Job | Decision | Why | Rough effort |
|---|---|---|---|
| Firefighter 123 | **Lift**, one patch (BACKON target) | World-free, 11 kB | 1 day once the block plumbing exists |
| Vigilante 124 | **Lift**, no patches | World-free, 19 kB | 0.5 day on top |
| Paramedic 122 | **Lift**, nine hospital triples replaced | 15 kB, 32 float patches | 1 day; hospitals from our service-spot selection |
| Taxi 121 | **Lift**, 118 destinations, texts and zone labels replaced | Rewriting fare logic (timers, tips, passenger tasks, 136 text keys) costs more than patching | 2 to 3 days with generated destinations and GXT |
| Burglary, freight, pimp | Not now. Freight can follow the rail stage; burglary needs generated burglary houses; pimp is zone-label and spot heavy. Small own versions later if wanted | stock world data | rewrite 2 to 5 days each |
| Trucking, quarry, schools, races, Blood Ring, Kickstart | No. Use our own template deliveries (STATUS gameplay outline) | hundreds of world constants | not estimated |
| Valet, courier | No block to lift | | |

Shared plumbing, once: the mission segment writer (offset table, header fields),
`DECLARE_MISSION_FLAG` and global initialisation (g:100 from stat 181, g:56 = 250), our own
trigger thread and `BACKON`, a global-offset reservation registry, the verifier of
section 6, and a GXT that keeps the stock mission tables. About 3 to 4 days.

**Smallest proof, build first: the firefighter.** One block, no coordinates. Build a map
with stat 181 = 4, g:100 copied, the mission flag declared, a trigger thread for model 407
that launches our table's only mission, `BACKON` as our own thread, a fire truck car
generator, and the block copied from the user's file with the single positive target
patched. Pass if: the title shows when pressing the horn in the truck, fires and burning
cars appear on nearby streets (proves the straight-road lookup on our nodes), the timer and
counters run, level 1 completes and the mission flag returns to 0. Then vigilante (same
trigger shape), paramedic, taxi.

## Sources

Read locally (documentation only, nothing copied):

- `local/reference/gta-reversed/source/game_sa/Scripts/Commands/MissionCommands.cpp` (mission load)
- `.../Scripts/TheScripts.cpp`, `.../Scripts/TheScripts.h` (header fields, sizes, saves)
- `.../Scripts/Commands/CharacterCommands.cpp` (zone commands match navigation zones by label)
- `.../Enums/eStats.h` (stat ids)

Web, search results only, accessed 2026-11-26 (a direct fetch of a gtamods SCM header page
returned 404; the header layout above comes from the install and gta-reversed, not from
these pages):

- https://www.grandtheftwiki.com/SA_SCM
- https://www.grandtheftwiki.com/Mission_Scripting_(Overview)
- https://docs.sannybuilder.com/scm-documentation/gta-limits
- https://www.grandtheftwiki.com/Saves_(GTA_SA)

Project: `docs/research/zones-and-names.md`, `docs/research/trains.md`,
`docs/research/parked-vehicles.md`, `docs/research/stock-safe-houses.md`,
`docs/research/path-nodes-format.md`, `engine/src/saearth/scm/minimal.py`,
`engine/src/saearth/scm/stock.py`.
