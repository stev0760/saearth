# Spike 56: mission groundwork in our script, and the firefighter lifted from the user's own script

Follow-up the same night: `58-side-jobs-survey-and-story-design.md` (vigilante, paramedic,
taxi, the survey, missions as data). It moved the layout to version 2: shared scratch at
24072, the launcher scratch at 26144, our own missions' passed flags at 26176 to 26432.
Every offset in the tables below is unchanged. The build `q56c` writes version 1.

Date: 2026-11-27. Map: Lock Haven. Lane: `engine/src/saearth/scm/` and the script glue.
Nothing in this spike was run in the game. Another agent had the game lane and the
work copy; I did not start the game or touch `local/work-copy`. Words used:

- **measured**: read from the user's own install (read only) or from built files;
- **read**: gta-reversed (as documentation only) or other written sources;
- **inferred**: my reasoning, to be checked in game.

The plan is `docs/research/gameplay-loop-plan.md`; the side-job research is
`docs/research/stock-side-jobs.md` (its numbers were measured again here and all hold).

## Result in short

- **Groundwork built** (`saearth.scm.missions`, `saearth.scm.layout`, the mission
  segment in `saearth.scm.minimal`): our script declares the mission flag at the stock
  offset, writes a mission table and appends mission blocks after the main part, runs a
  job launcher in the stock trigger's shape, keeps all mission state in a documented
  global block with a layout mark and version the plugin can check, has a registry of
  jobs with stable numbers, our own text entries, and helpers for our own future
  missions in the stock shape (opening, cleanup, passed and failed, timer, counters,
  blips).
- **Firefighter lifted** (`saearth.scm.lift`): found in the user's main.scm by its
  script name and structure, verified (file size and hash, header, block size and
  hash, a full walk), copied at build time, its 177 global references moved into our
  block, its one jump into the main part pointed at our own copy of the small stock
  "stats update" thread, and launched by our launcher in a fire truck (model 407). No
  coordinate patch was needed (see "Where fires come from").
- **Switch**: `side_jobs` (`--side-jobs firefighter`), a map setting, default off.
- **Tests**: 19 new, all offline on synthetic fragments except one that reads the
  user's script when `SAEARTH_SA_INSTALL` is set and asserts structure only.
- **Build**: `local/spikes/q56/q56c` (Lock Haven, spike 41 flags plus the switch). Shot list:
  `local/spikes/q56/firefighter.shots.txt`. Ready for the game lane.

## What the stock script does (measured from the user's main.scm, in my words)

**Mission flag.** The stock main declares one global as the mission flag early in its
start-up (`DECLARE_MISSION_FLAG`, at global 1636). gta-reversed shows what the game
does with it (`TheScripts.cpp` `IsPlayerOnAMission`: the flag offset is non-zero and
the global holds exactly 1). The game's own "on a mission" checks hang off it: pickups
for sale and two-player pickups refuse (`Pickup.cpp`), contact-point blips hide
(`Radar.cpp`), gang wars and pedestrian groups change (`GangWars.cpp`,
`PedGroups.cpp`), population (`PopCycle.cpp`), the busted audio (`GameLogic.cpp`).
Until our script declared it, our maps had no flag at all, so the game never saw a
mission. This settles open point 7 of `stock-side-jobs.md`: the declaration is needed,
not for `CAN_PLAYER_START_MISSION` (that command does not read the flag) but for
everything above and for the death and arrest handling below.

**Stock streamed scripts read the flag too.** A walk of every script in the user's
`script.img` (with the local research disassembler, nothing kept) finds global 1636 in
24 of them, among them the gym machines, the barber, the parachute and the impound.
So the flag must stay at 1636; our script declares it there.

**Mission blocks and launch.** A mission is a block listed in the mission table (file
offsets) and started by `LOAD_AND_LAUNCH_MISSION_INTERNAL n`: the game reopens
`data\script\main.scm`, reads up to 69,000 bytes from the block's offset into its
mission buffer and starts them as a thread marked "uses mission cleanup" and "the only
mission" (gta-reversed `MissionCommands.cpp`). Jumps inside a block are negative
(relative to its start).

**Death and arrest.** Every stock mission block opens the same way: a call to the
body, a call to the cleanup, end of thread. The body sets the flag to 1; the cleanup
removes what the mission made, sets the flag to 0 and calls `MISSION_HAS_FINISHED`.
When the player is wasted or busted while the flag is 1, the game clears the flag and
unwinds the mission thread's call stack to its bottom (`RunningScript.cpp`
`DoDeathArrestCheck`, `ResetIP`), so the thread carries on into the cleanup call. This
only happens for threads launched as missions, which is why our own future missions
must be blocks in that shape launched the same way (helpers `mission_shell`,
`mission_cleanup`), not plain new threads.

**The trigger.** A stock main-part thread checks every 70 ms: flag 0, player
playing, in a car, no minigame, a "date running" bit clear; then per job the vehicle
model (407 for the fire truck) and the job's own "running" flag; shows a one-time help
text per ride; waits for the sub-mission button (19, or 14 in controller mode 3, the
mode read from a global the missions write) to be pressed and released, re-checking
the conditions meanwhile; then prints the job's title big (6 s) and launches the
block. On leaving the car it takes the help text down.

**The firefighter block** (stock mission 123, 11,394 bytes, 1,605 instructions, 166
locals). It sets the flag and its own "running" flag, loads its text table, sets a
lower wanted multiplier, and runs levels: each level puts that many burning things
(cars with burning occupants, or people on fire) at a spot found from the player's
position plus a random offset that grows with the level, snapped to the game's road
nodes; a countdown timer and level and "fires out" counters on screen, a blip per
fire, the zone name of the spot in the start text. Leaving the truck or pressing the
sub-mission button again cancels. A cleared level pays a reward that grows with the
level and starts the next; at level 12 a big bonus and the fire-proof reward, the
completed flag, `PLAYER_MADE_PROGRESS`, the odd-job stats. Stats 153 (fires out) and
159 (highest level) are kept. It ends by setting the flags to 0, clearing script fire
flags, `MISSION_HAS_FINISHED`, and starting the small main-part thread that waits 5 s
and shows the stats update. Four keyboard checks (debug level skips) are commands the
PC game treats as no-ops.

Globals it uses (measured, exact set): 8, 12 (player), 1636 (flag), 52 (controller
mode), 64 (timer scratch), 100 (stat 181 copy), 292 to 300 (only in a branch that never
runs: it is guarded by "flag is 0" right after the flag is set to 1), 596 (running),
600 (help stage), 736 (time the last job ended), 5956 (completed), 32852 to 32887
(level, fires out, the timer, two 8-byte zone-name text variables, two counters). One
jump into the main part: the stats-update thread. No world coordinates apart from the
stock city outlines below.

## Where fires come from

The spot is the player's position plus a random offset, then
`GET_CLOSEST_STRAIGHT_ROAD`, which answers from the game's loaded road nodes: on our
maps our own path nodes. So the fires are already "from our map's road nodes", with no
patch. The only stock coordinates in the block are city outlines it tests when stat 181
(cities unlocked) is below 2; our script sets it to 4 and the block reads the stat
itself, so those tests are skipped. The switch therefore refuses a map without
`unlock_cities`. I did not invent a coordinate patch.

The in-game risk (inferred): if `GET_CLOSEST_STRAIGHT_ROAD` finds no straight road
piece in our nodes near the random point, the block tries again for ever and no fire
appears. The shot list checks this first.

## What was built

| Piece | File | What it does |
|---|---|---|
| Walker | `scm/walk.py`, `scm/opcodes.py` | Reads script bytes instruction by instruction with a parameter-count table (376 commands: the four stock jobs, their trigger and everything our writer emits; counts are interop facts). Refuses an unknown command, an unknown type byte, the debug string, a walk that does not end at the block end, a jump into the middle of an instruction |
| Mission table | `scm/stock.py` `parse_missions` | Reads segment 2 (main size, largest block, counts, offsets) of any main.scm, checked for order and bounds |
| Global registry | `scm/layout.py` | Who owns which globals (player, handles, mission flag, shops, houses, the mission block); refuses overlaps |
| Groundwork | `scm/missions.py` | The state block, the registry numbers, the launcher `SAEJOBS`, our `SAEBKON`, our text, helpers for our own missions |
| Writer | `scm/minimal.py` | `missions=`: the flag declared and cleared at start, the state block set, the launcher started, the mission table with offsets, the blocks after the main part with their main-part jumps resolved (checked against the old value first); `Assembler.assemble_mission` for block-relative jumps; the 200,000-byte check now covers the main part only, plus 69,000 per block. Save points refuse during a mission (help text "No saving in the middle of a job.") on maps with missions. Without `missions` every byte is as before |
| Lifter | `scm/lift.py` | Verifies and lifts the firefighter (checks listed below) |
| Glue | `build/glue/sidejobs.py` (new), `build/options.py` (one field), `build/pipeline.py` (11 lines before the script is written), `tools/spikes/realterrain.py` (one flag) | Lifts at build time, notes in the build log, writes `text/saearth_script.fxt` after checking none of our keys is a key of the user's GXT |

Lifter checks, in order; the first that fails names itself in the build log and the
map builds without the job:

1. file: exactly 3,079,599 bytes with the SHA-256 of the owner's San Andreas PC 1.0 US
   main.scm; anything else is refused (`file check`);
2. header: six segments, 43,800 bytes of globals, a consistent mission table, no
   exclusive missions (`header check`);
3. block: exactly one block holds the script name `FIRETRU`, it is table entry 123, its
   size and SHA-256 prefix are the measured ones (`block check`);
4. walk: the whole block reads as instructions, inner jumps on instruction starts, the
   only main-part jump the expected one (`walk check`, `jump check`);
5. globals: exactly the expected set besides the player and the flag, each mapped, each
   patched place holding the old value (`global check`, `patch check`).

The rest of the stock behaviour is untouched: levels, rewards (including level 12),
stats, text (the job's own table and keys in the user's GXT, the zone names from our
FXT), timers, blips and audio are the block's own.

Not done, on purpose: the stock "date running" bit (the girlfriend system does not
exist on our maps); `SET_PROGRESS_TOTAL` stays 0 (see owner questions).

## The state block (globals the plugin can read)

Byte offsets in script space, 32-bit unless marked. The region 24,000 to 26,144 is
inside a 11,664-byte stretch (21,408 to 33,072) that no script in the user's
`script.img` uses (measured), and inside our layout registry.

| Offset | Meaning |
|---|---|
| 24000 | layout mark `SAEM` (0x4D454153) |
| 24004 | layout version (1) |
| 24008 | registry number of the running mission or job, -1 none |
| 24012 | registry number of the last one started, -1 none |
| 24016 | missions and jobs started in this game |
| 24020 | controller mode (the launcher writes it; the lifted job reads it; stock 52) |
| 24024 | stat 181 copy (stock 100) |
| 24028 | game-timer scratch (stock 64) |
| 24032 | x, y, z scratch, 3 floats (stock 292 to 300) |
| 24044 | game time the last job ended (stock 736) |
| 24048 | help shown during this ride (launcher) |
| 24052 | our own missions' on-screen timer |
| 24056 | our own missions' on-screen counters, 4 |
| 24096 | job slots, 128 bytes each, slot = registry number - 1 |
| 1636 | the mission flag (stock offset, declared) |

Job slot: +0 registry number, +4 times started, +8 to +15 reserved, +16 the job's own
state. Firefighter (registry 1, slot at 24096):

| Offset | Stock | Meaning |
|---|---|---|
| 24112 | 596 | running |
| 24116 | 600 | help stage (first-level hints shown) |
| 24120 | 5956 | completed: 0, 1 at level 12, 2 once the reward text showed |
| 24124 | 32852 | level |
| 24128 | 32856 | fires out this level |
| 24132 | 32860 | timer (ms) |
| 24136 | 32864 | zone name of the spot (8-byte text) |
| 24144 | 32872 | zone name scratch (8-byte text) |
| 24152 | 32880 | counter |
| 24156 | 32884 | counter |

Registry numbers (stable, never reused): firefighter 1, vigilante 2, paramedic 3, taxi 4;
our own generated missions will take numbers from 64 up by stable mission id. The build
log lists each lifted job with its id (`job.firefighter`), number and source.

Co-op constraints (plan): all job state is in this block or the flag; ids and numbers
are stable; the lifted logic is the stock logic, deterministic given the game's own
random numbers (the block uses the game's random commands as stock does).

## Tested offline

`engine/tests/test_scm_missions.py`, 19 tests:

- the walker on every parameter type our assembler writes, negated conditions, arrays
  with a global index, and refusals (unknown command, unknown type, truncated, debug
  string, list end in a fixed parameter);
- mission blocks: block-relative jumps, the stock opening shape, a jump to offset 0
  refused, a jump into an instruction refused;
- relocation on a synthetic job block: globals moved and kept, only patched bytes
  change, an unmapped global and an unexpected main-part jump refused;
- the lifter on a synthetic "stock" script (made by our own writer): lifted, and each
  check refusing (file, fingerprint, table index, script name, globals); the glue falls
  back with a note on a non-stock main.scm;
- the writer: a script with a job round-trips through our reader (header, mission
  table, block offsets and sizes, the whole main part walks, the flag declared at 1636,
  the launch of table entry 0, the 407 check, the thread names, the block's jump landing
  on our BACKON thread, the state block set at start, the stat 181 copy taken after the
  stat is set); no missions writes no mission
  code; missions refuse `unlock_cities` off, a block over 69,000 bytes and a stray
  global; save points refuse during a mission only on maps with missions; the global
  layout has no overlap and every job's state is inside the block; our text is valid FXT;
- with `SAEARTH_SA_INSTALL`: the firefighter lifts from the user's script, its size,
  one main-part jump, every relocated global allowed, the built script walks, the glue
  lifts it and writes our text. Asserts structure only.

## The build

Script: `local/spikes/q56/build.sh <label>` (the spike 41 command through
`tools/spikes/realterrain.py`, plus `--side-jobs firefighter`). Shot list made by
`local/spikes/q56/make_shots.py` from the built map.

| Build | Result |
|---|---|
| `q56a`, `q56b` | failed after 17 to 19 minutes in another lane's code (`generate/kit_style.py` and `data` were changed mid-build: "unknown kit budget keys"); nothing from this lane |
| `q56c` | exit 0, 1,737 s. Build log: `side jobs: job.firefighter (registry 1) lifted FIRETRU (stock mission 123, 11394 bytes, 177 globals moved, 1 main jump) from the user's San Andreas PC 1.0 US main.scm`. The source tree hash changed during the build (other lanes editing), so it is not a determinism pair |

Measured on `q56c`'s `main.scm` (111,099 bytes): main part 99,705 bytes (2,848
instructions, all walk), one mission at offset 99,705, largest mission 11,394, locals
166; the block walks (1,605 instructions) and its one main-part jump points at our
`SAEBKON` thread (offset 99,184). `text/saearth_script.fxt` holds our four entries; none
of the keys is in the user's GXT (checked at build time).

## What needs the game

Shot list `local/spikes/q56/firefighter.shots.txt`, with its own notes.

Correction from the game lane (2026-11-28): the harness command `pad 19` written in that
list does not reach the launcher's `IS_BUTTON_PRESSED`; `key 2 600` (the keyboard's
sub-mission key) does. Later lists use `key 2 600`.

Result from the game lane on q56c: the firefighter is proven in game.
- The mission loads from our main.scm.
- A fire appears on a road with its blip.
- Putting it out gives level 2, stat 153 +1 and $200.
- Leaving the truck ends the job, and the button cancels it.
- A death ends it through the cleanup.
- Shops and the save point work afterwards, with 0 faults.

Risk list as written before the run:

1. **The mission loads from our file** (inferred, the first risk). The game reopens
   `data\script\main.scm` by path for every launch. ModLoader serves our map's main.scm
   for the first load; if it does not for the mission load too, the game reads the
   stock file at our offset and crashes at the first launch. The first check of the
   list. Read `saearth-runtime.log` and `modloader/modloader.log` on a crash.
2. **Fires appear on our roads** (`GET_CLOSEST_STRAIGHT_ROAD` on our nodes).
3. Extinguishing counts and pays, level 2 starts. The fire spot is random and only in
   mission locals, so a static shot list cannot drive to it; it needs a person or two
   plugin commands (in the shot list notes).
4. Leaving the truck ends the job cleanly: flag back to 0, our "running" global 0,
   "current" -1.
5. Shops, the save point and a purchase still work afterwards.
6. A death or an arrest during the job ends it through the cleanup (the flag clears).

## Owner questions (not decided here)

- `PLAYER_MADE_PROGRESS` at level 12 against our progress total of 0 (stock counts each
  side job once). Whether side jobs count toward our own totals.
- Whether the level-12 fire-proof reward survives a save and load (exe player data;
  not checked).
- Title text: the launcher prints the job's own stock title key from the user's GXT, as
  stock does; the help text is ours.
