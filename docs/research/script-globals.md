# Global variables: ours and the stock scripts'

Date: 2026-12-26. Read only. Nothing was built or installed, and the game was not started.
Nothing here was tested in game.

The table in code is `engine/src/saearth/scm/layout.py`:

- `BASE_RESERVATIONS` and each module's `reservations()` hold our blocks.
- `STOCK_SCRIPTS` holds every global offset of each stock streamed script we start or plan to
  start.

`engine/tests/test_script_globals.py` fails when one of our blocks lands on another block or on a
stock script's globals. It also walks a compiled script and fails if any global operand falls
outside our blocks, or if the script touches the mod-shop gate 9328 or CARMOD1's 40328..41948.
Offsets are byte offsets into the 43,800-byte global space that a save keeps whole.

## How the stock side was read

- **Files.** The user's own `data/script/main.scm` (for the streamed-script table) and
  `data/script/script.img`, read from `SAEARTH_SA_INSTALL`.
- **Walk.** The streamed-script table has 79 entries. The last, `AAA`, is 8 bytes and holds no
  code. Every instruction of the other 78 was walked, and every global operand
  was collected: plain, 8-byte and 16-byte text globals, global array spans, and global array
  indexes.
- **Command lengths.** These came from the local research disassembler (`local/tools/scm`,
  untracked), because `saearth.scm.walk` did not then know every stock command. All 78
  walked to their table size. Since then the walker knows every stock command
  (`saearth.scm.opcodes`), and `engine/tests/test_stock_walk.py` recomputes the table from
  the user's files through `saearth.scm.reader`: it matched for all 35 scripts (33, then
  PLAYER_PARACHUTE and CAMERA, 2026-12-26).
- **Agreement with the earlier read.** The results match
  `gap-audits-2026-12-15/stock-features-verification.md` sections 1.4 and 2: CARMOD1's
  40328..41948 and its gate 9328, and the gym brains' 16, 24, 28 and 36.
- **What the repo keeps.** Offsets only (interop facts). No script bytes are kept.

## Our blocks

| Range | Owner | Shared with stock on purpose |
|---|---|---|
| 8..16 | player, player's ped | yes (every stock script) |
| 16..20, 24..32, 36..40 | left free: the stock gym brains write them | yes (GYMBIKE, GYMTREAD) |
| 20..24, 32..36, 40..44 | handles: car generator, blip, pickup | no |
| 44..48 | player group (`minimal.PLAYER_GROUP`), where stock keeps it | yes |
| 616 | the game's current language, written by our main thread as stock main does (`shops.G_LANGUAGE`, 2026-12-26) | yes (shop scripts, CARMOD1, gym machines) |
| 1560, 2832 | betting: busy flags, request | yes (OTB_SCRIPT, ARCADE, POOL_SCRIPT) |
| 1636..1640 | mission flag | yes |
| 2388, 5032 | stock settings the shop table sets | yes (AMMU tier, CLOTHES) |
| 2688, 2696, 21140, 40180 | the fast-food meal count, cleared by the shop watcher as stock main does (`shops.FOOD_RESET_GLOBALS`, 2026-12-26) | yes (JUNKFUD) |
| 2824..2832 | loaded shop text | yes (shop scripts) |
| 4996..5048 | shop watcher state, mostly stock offsets | yes (shop and ambience scripts) |
| 9648, 21380..21400 | gym state: "a gym mission runs", the last workout's date and the day's total (`layout.GYM_SHARED`) | yes (gym brains and the lifted gym missions) |
| 24000..27204 | missions: state block, job slots, own missions (`missions.LAYOUT_VERSION` 4) | no |
| **28000..28552** | **economy: income pickups, the job board** (`economy.G_BLOCK`) | no |
| 29000..29008 | mod garages: 1 while the carried CARMOD1 copy runs (set by our thread, cleared by the copy before it ends; stock keeps a streamed count in 2852), the player's area for the heading fix (`modshops.G_INSTANCES`, 2026-12-26) | no |
| 29008..29012 | the parachute and camera scripts' instance count (`carried.G_INSTANCES`, 2026-12-26) | no |
| 29012..29020 | the gym guard's copy of today's day and month, on maps with gym machines (`layout.GYM_GUARD_DATE`, 2026-12-27) | no |
| 6000, 6004, 6012..6028 | the parachute tuning, set at a new game from the user's own start-up (`carried.TUNING`, 2026-12-26) | yes (PLAYER_PARACHUTE) |
| 60, 6044, 6048, 7608 | held back, never ours: words that switch part of CAMERA or PLAYER_PARACHUTE off (`layout.ITEM_SCRIPT_SWITCHES`) | read by those scripts |
| 42000..43184 | safe houses, save points, save gate | no |

The economy block was at 41000..41552 until this change (gap register TD-3), on top of CARMOD1.
Every economy offset is now `G_BLOCK` plus a fixed step, so the move is one number. The order
within the block is unchanged.

## Stock scripts we start or plan to start

Low shared values come first. Then each script's own state:

| Script (table number) | Status | Own state |
|---|---|---|
| OTB_SCRIPT (6), ARCADE (7) | runs / planned | none beyond 1560, 1636, 2832, scratch 292..304 |
| SLOT_MACHINE (4), ROULETTE (5) | planned (casino) | 13584..15716, 33592..34848 |
| VENDING_MACHINE (8), FOOD_VENDOR (9), HOTDOG (77) | planned | 1664, 13580..13628, scratch 64, 288..304 |
| GYMBIKE, GYMBENCH, GYMTREAD, GYMDUMB (11..14) | planned | **16, 24, 28, 36** (bike, treadmill), 1628, 7252..7364, 9648, 21380..21400, 34848..35128 |
| BASKETB (15) | planned | 7612..7716, 35128..35304 |
| VIDPOK, BLACKJ, WHEELO (16..18) | planned (casino) | 35304..37804, 37880..37884 |
| POOL_SCRIPT (21) | planned | 37828..37884 |
| FOODBRAINS, OTB_AMBIENCE, SHOPKEEPER, CUSTOMER_PANIC, OTB_STAFF, OTBWTCH, OTBSLP, OTBTILL | runs | 2708, 4996..5040, 11524 |
| BAR_STAFF (38), BOUNCER (39) | in the shop table's expect line | 37880..37896, 38152..38156 |
| AMMU, TATTOO, BARBER, WARDROBE, CLOTHES, JUNKFUD (60..65) | runs | 9660..11032 (shared menus), 38160..40328 |
| CARMOD1 (66) | planned (mod garages) | **gate 9328**, 9676..10184 and 11016..11036 (shared menus), **40328..41948** |
| PLAYER_PARACHUTE (0) | runs (maps with a parachute pickup) | 5988..5996, 6000..6056, 7608, 33072..33084; scratch 276..288, 292..304 |
| CAMERA (75) | runs (maps with a camera pickup) | none of its own; reads 44, 60, 1560, 1636, 5000, 6052 |

The other stock scripts are not started and not planned. Their state:

- the cranes: 41948..42064;
- IMPOUND: 42064..42984;
- VALET: 42984..43792;
- BCESAR, dance, strip club, girlfriends, planes and trains: elsewhere above 33072 or below
  21412.

**No stock streamed script uses 21412..33072.** Our mission and economy blocks sit there.

## The lifted gym missions (gap register TD-4)

Stock missions 114 to 116 (`GYMLS`, `GYMSF`, `GYMLV`), lifted by `saearth.scm.gyms`, and the
stock `GYM` thread (main@75338, 495 bytes) they are started by. Read from the user's own
`main.scm` by walking every instruction (2026-12-26; not tested in game):

- **Kept at stock offsets:** 8, 12, 1636, and 9648, 21380..21396, which the gym brains share.
- **Moved into the mission block** (slot of registry number 6, which all three share):
  172 (area scratch), 32608 (cleared by `GYMLS` only), 32612, 32616, 32632 (progress given, one
  each), 32620, 32624, 32628 (which style was learned last, read by all three). Our copy of the
  thread reads the player's area into the word after them (the stock thread uses 2880).
- **Shared scratch:** 292..300 (`GYMLV` only), mapped as for the side jobs.
- 32608..32632 is used by nothing else in the stock script (32636 belongs to mission 117, the
  trucking job). It does not touch the missions, economy or houses blocks.

## The fast-food meal count

Read from the user's own `main.scm` and `script.img` (2026-12-26; not tested in game).
`engine/tests/test_food_reset.py` checks these facts against the install.

- **JUNKFUD** (Burger Shot, Cluckin' Bell, Well Stacked Pizza):
  - On the first meal of a run it takes the game timer into 21140 and sets 2688 to 1
    (JUNKFUD@6256..6275).
  - Each meal adds 1 to 2696 (@6296).
  - At 11 or more the player throws up (@7318, `EAT_VOMIT_P`).
  - From then on every buy fails its `11 > 2696` test (@1591, @6188). The shop shows `FOOD1`
    once per visit, using its own flag 40180.
  - JUNKFUD never clears 2688 or 2696.
- **The stock main loop** clears them (main@60102..60183):
  - It runs every frame while the player is playing.
  - When 2688 is 1 and the game timer minus 21140 is 180,000 ms or more, it sets 2688, 2696,
    40180 and its scratch 21132 to 0.
  - Nothing else in the stock script clears them. No mission block touches 2688 or 2696; the
    new-game start-up sets both to 0 once.
- **Our main.scm** had no such code, so one overeat locked the food shops for good, and the
  save kept the lock.
  - The shop watcher (`minimal._emit_shop_watcher`) now does the same check every frame,
    with two of its own locals in place of stock's main-only scratch 21136 and 21132.
- **Vending machines, food carts, hot dog vans and bar staff** (VENDING_MACHINE,
  FOOD_VENDOR, HOTDOG, BAR_STAFF) never touch these globals and have no meal limit.

## Gym machines after a death, an arrest or leaving the room

Read from the user's own `main.scm`, `script.img` and `gta_sa.exe`, and from the
gta-reversed checkout as documentation (2026-12-26). **Nothing here was tested in game.**
`engine/tests/test_gym_guard.py` checks the script facts against the install. Validation
defect G1 (`local/val2/validation-notes.md`, run val2-run5) is the case seen in game.

**Loops that never end after a death [read].** These wait for an animation's time to pass
a mark. They skip the time read while CJ is dead, and they never pass back through the
script's top, where it ends itself when out of range or when its object is gone:

| Script | Loop | Waits for |
|---|---|---|
| GYMBENCH | @2343..@2406 | get-on, `GYM_BP_GETON` time > 0.75 (7296) |
| GYMBENCH | @7056..@7120 | get-off after more than four reps, `GYM_BP_GETOFF` > 0.26 (7300) |
| GYMBENCH | @7683..@7747 | get-off after four reps or fewer, `GYM_BP_GETOFF` > 0.26 (7300) |
| GYMDUMB | @2663..@2729 | pick-up, `GYM_FREE_PICKUP` > 0.7789 (7304) |
| GYMDUMB | @7154..@7221 | put-down, `GYM_FREE_PUTDOWN` > 0.3 (7308) |

- **After a death the animation is gone.** GET_CHAR_ANIM_CURRENT_TIME then returns 0.0
  (gta-reversed `GetCharAnimCurrentTime`), so the time never passes the mark.
- **val2-run5 hit the third loop.** It quit the set with 0 reps, so it was in
  @7683..@7747; the notes named its twin at @7056.
- **GYMBIKE and GYMTREAD have no such loop.** Their other waits end on their own: asset
  loads, the menu loop (which leaves on a death), and "button released".
- **VENDING_MACHINE and FOOD_VENDOR cannot hang.** Each has one WAIT, at the top of its
  loop, behind the object and range checks.

**Even without a hang, the shared state stays set [read].**
- A death in the rep stage or in the weight menu sends the brain back to its top. There it
  ends itself by range, but it leaves 7320 (the shared stage, which every machine's prompt
  waits for) and its counters as they were.
- GYMDUMB clears its counters only when CJ is alive (@7618).
- A death in the weight menu leaves that menu on screen.
- Only GYMTREAD's start clears 7320 (@161). That explains val1's case: 7320 was left at 5.

**What ends a brain [read].**
- Only the script itself does: TERMINATE_THIS_SCRIPT at its top when out of range or when
  its object is gone.
- `~CObject` only takes the object off the brain waiting list. It never ends the object's
  script.
- TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME goes through the same `ShutdownThisScript` as
  TERMINATE_THIS_SCRIPT (gta-reversed `ScriptCommands.cpp`, `BasicCommands.cpp`). Ending a
  brain from outside is therefore the same as the brain ending itself by range, which
  stock relies on at every gym exit.

**What stock does [read, not tested in stock].**
- Stock main.scm (main part and every mission block) never names 7252, 7256, 7316, 7320,
  7324, 7360, the counters or the menus.
- Its only TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME calls are for INT, AUDIOL, APGATE, A_CONT,
  A_ALAP and MOB_VEG.
- So stock has nothing that recovers a stuck or interrupted machine. The stock game
  behaves the same, which is why our script adds its own guard.

**Which check blocks the other rooms' prompts: not found.**
- Every prompt gate was listed:
  - GYMBENCH @698..@822: 7320, CJ alive, its locals 23 and 27, no jetpack, the use point.
  - GYMTREAD @611..@735: 7320, 7324, 7360, its local 27.
  - GYMDUMB @759..@972: 7320, its locals 17 and 21.
  - GYMBIKE @1026..@1127: only its locals 20, 28 and 29, no global.
- In val2-run5, 7316, 7320, 7324 and 7360 all read 0 in GYM2, yet the bench and the
  treadmill gave no prompt.
- So the blocker is outside these gates (HUD or engine side) and was not pinned. The help
  box state is the likeliest suspect: the stuck bench died with its own permanent help
  text possibly up (GYM1_25, cleared only 9 s into a set).
- The guard clears what the machines' own end-of-use blocks clear, CLEAR_HELP included.
  Whether that brings the prompts back is the one thing the in-game check must confirm.

**Our guard (`saearth.scm.brains.GYM_MACHINES`, thread `SAEMACH` in `scm/minimal.py`).**
It runs only when the map registers a gym machine, and names only the globals of the
machines registered.
- **After a death or an arrest.** IS_PLAYER_PLAYING turns false, then true again. CJ is
  then at a restart point outdoors in area 0. The guard ends every instance of GYMBIKE,
  GYMBENC, GYMTREA and GYMDUMB by its SCRIPT_NAME. The next visit's objects start fresh
  ones.
- **Leaving the room mid-workout.** This is the area going from non-zero to 0 while 7320
  or 7324 is set, for example a teleport. The guard ends nothing here, because a brain
  still near the player must not lose its script.
- **Then, on either trigger:**
  - It clears every machine's counters (bike 34868/34872/34876, bench 34952/7272,
    treadmill 35000/35004/35012, dumbbells 35052/7272).
  - When 7320 or 7324 was set, it also deletes the machines' menus (34848, 34936, 34992,
    35036), clears the help box, and gives back control, collision and the camera.
  - It sets the stage flags back to 0, as the machines' own end-of-use blocks do: 7320,
    7324, 7316, 7252, 7256.
- **Left out on purpose.**
  - REMOVE_ANIMATION and CLEAR_MISSION_AUDIO 4. A stale animation reference only costs
    memory. Removing one could unload a block another script holds (the lessons load
    GYMNASIUM).
- **Found, not fixed: the barbell leak.** The stuck bench's barbell (model 2913, its local
  30) is left behind. It is seen falling at GYM1 in the val2-run5 log, and no handle to it
  is reachable from outside. Stock leaks it the same way.
- **The lessons.** GYMLS, GYMSF and GYMLV start with the HAS_DEATHARREST_BEEN_EXECUTED
  branch. Its clean-up sets 9648 and 1636 back to 0 (GYMSF @5449). A death or an arrest
  during a lesson ends it the stock way [read].

**The workout dates (open question O1).**
- **What the command returns [read, exe].** In the 1.0 US exe, GET_CURRENT_DATE (0835) is
  case 1 of the 2100..2199 switch (jump at 0x470AC7, table 0x472178, case at 0x470B03). It
  writes the zero-extended bytes at 0xB70154 (day of the month) and 0xB70155 (month) to
  its two outputs. gta-reversed `CClock` names those bytes and starts them at day 1,
  month 1.
- **What each machine does with the dates [read, 2026-12-27].** Walked from the user's
  script.img through `saearth.scm.reader`; `engine/tests/test_gym_guard.py`
  (`test_the_stock_workout_cap_as_the_guard_assumes`) pins it. Every machine has the same
  shape:
  - **The daily check** (GYMBIKE @1187..@1215, GYMBENCH @882..@910, GYMTREAD
    @795..@823, GYMDUMB @1032..@1060). It runs at the use prompt, when no mission runs
    or a gym lesson does (1636 = 0 or 9648 = 1). `0835 21380 21384` puts today's day and
    month into 21380 and 21384. Then `IF 21` (either of two) `001C 21380 21388`,
    `001C 21384 21392`: CJ may train when "today's day > cap day or today's month > cap
    month". If not, the machine refuses.
  - **The cap** (GYMBIKE @6150..@6167, GYMBENCH @5902..@5919, GYMTREAD @5247..@5264,
    GYMDUMB @6023..@6040). After each rep's stat gain, when 21396 > 200.0,
    `0835 21388 21392` stores today as the cap day and month, and `GYM1_1B` is shown.
  - **The day's total.** The machine itself sets 21396 back to 0.0, only behind its own
    "21396 > 200.0" test on the stop path (GYMBIKE @5301, GYMBENCH @6939, GYMTREAD
    @5368, GYMDUMB @7036). So after a capped session ends the total is 0.0 again; only
    the cap date keeps the machines shut.
  - Nothing else in the four scripts names 21380..21392.
  - The stock main loop's beach-gym check (main@61708) and the lessons (GYMLS @2751974,
    GYMSF @2758050, GYMLV @2763583) use the same comparison, to set 21396 to 0.0.
- **The harness's -1: narrowed, not explained.**
  - The 1.0 US exe's case for 0835 (0x470B03) is `movzx edx, byte [0xB70154]`,
    `movzx eax, byte [0xB70155]`, stored to the two outputs (read again 2026-12-27). So
    read statically, the month output cannot be -1.
  - Yet run val3-gymdiag5 (`local/shots/val3-gymdiag5/saearth-runtime.log`) set
    21380..21392 to 0, and after one workout read 21380 = 1 and 21384 = -1. Only 0835
    writes 21380.
  - Every stock streamed script, stock main and its mission blocks, and a minimal
    main.scm of ours with gym machines and a gym room were walked, array spans included.
    Nothing writes 21384 but 0835 and the new-game -1. The plugin writes script space
    only for `setglobal` and the save gate.
  - So the -1 comes from the 0835 that ran in game. The static read and the game do not
    agree. The likeliest cause is that the running game does not use the code at
    0x470B03. That is not checked.
  - **What it means.** If the month output really is -1, the month never changes, and
    the stock check rests on the day alone. A cap on day d then shuts the machines on
    days 1..d of every later month, not only after a cap on a month's last day.
- **New-game values.** Stock INITIAL (mission 1 @274876..274904) sets 21380..21392 to -1
  and 21396 to 0.0. Our start-up now does the same when the map has a gym machine or a
  gym room. Before, they started at 0. That made no difference to the check while the day
  is at least 1.
- **Can the machines lock for good? Yes [seen in game, 2026-12-27 night2].**
  - **What the machines store.** In game every machine-written date has month -1: on
    engaging the GYM1 bike the machine wrote 21380 = 1, 21384 = -1 while our guard's own
    `0835` into 29012/29016 read 1/1 at the same moment; a workout to the cap wrote
    21388 = 1, 21392 = -1 (`local/night/val/notes.md` item 1, runs night2-gym5..7). Why
    the machines' month is -1 while ours is real is still not known (see above).
  - **So only the day decides.** The machines' check "21380 > 21388 or 21384 > 21392"
    compares -1 with -1 for the month. A cap on day d refuses CJ on every day up to d of
    every later month, and a cap on day 31 refuses him for good. Seen: cap 31/-1, the
    GYM1 bike refused on game day 1 ("You have worked out enough for today"); with the
    cap cleared by hand it engaged at once.
  - **The stock year wrap** (a cap on 31 December with a real month) would lock them as
    well; with the month at -1 it is the same case as any day 31.
  - The cap needs more than 200 in 21396, about 50 stamina points of work in one day.
- **Fixed in our script, a departure from stock on purpose (owner: "fix that",
  2026-12-27) [tested on the compiled script; the first version, which compared months,
  failed in game and was replaced; the new rule is not yet tested in game].**
  - The `SAEMACH` guard (`minimal._emit_gym_guard`) runs the rule every 100 ms tick
    while the player plays, right after its "player playing" test.
  - It reads today into its own scratch 29012 and 29016 (`layout.GYM_GUARD_DATE`).
  - If 21388 is not -1 and today's day (29012, read by the guard) is not 21388, it sets
    21388 and 21392 back to -1, their new-game value. The machines' check then passes at
    the next use (any day is greater than -1).
  - The month is not used at all: it cannot be trusted either way (the guard reads a
    real month, the machines store -1). The first version of the rule released only
    when "today's month > the cap month" failed; with the guard's month 1 against the
    machines' -1 that test always passed, so a machine-written cap was never released
    (seen in game, night2-gym7).
  - On the cap day itself it writes nothing and CJ is refused, as in stock. The same
    day number a month later is refused too, for that one day (the guard cannot tell
    the months apart); the next day releases it.
  - It never writes 21380, 21384 or 21396.
  - Commands, in order:
    - `0835 29012 29016`
    - `00D6 1` with `8038 21388 -1`, `803A 29012 21388`, then `004D` to the area logic
    - `0004 21388 -1`, `0004 21392 -1`
  - `engine/tests/test_gym_guard.py` runs it on a small interpreter: caps as the
    machines write them (month -1) and set by hand (a real month), the cap day, the same
    day a month later, no cap stored, and every cap day 1..31 against every day of three
    months, checking that the machines accept CJ on every day but the cap day.

## The language, and the rest of the stock main loop

Read from the user's own `main.scm` and `script.img` (2026-12-26; not tested in game).
`engine/tests/test_language_global.py` checks the language facts against the install.

- **The stock main loop** (main@60051..61784, `WAIT 0` at the top) runs its body only while
  the player is playing (main@60055). It writes the current language into 616 every frame
  (main@60089, `GET_CURRENT_LANGUAGE`).
- **The shop scripts and the mod-shop script** (AMMU, TATTOO, BARBER, WARDROBE, CLOTHES,
  JUNKFUD, CARMOD1) read 616 to lay out their menus for the five languages. Each writes it
  itself only after `HAS_LANGUAGE_CHANGED` (a change made while it runs; AMMU@698..757,
  TATTOO@573..632, BARBER@711..746, WARDROBE@649..732, CLOTHES@881..940, JUNKFUD@632..667,
  CARMOD1@1466..1537).
- **The gym machines** (GYMBIKE, GYMBENCH, GYMTREAD, GYMDUMB) read 616 for their menu
  (German 2 and Spanish 4 get a wider one, e.g. GYMBIKE@1697..1722) and never write it.
- **Our main.scm** never wrote 616, so it stayed 0 (English) and the menus of a German,
  French, Italian or Spanish game used the English layout. The main thread now writes it
  in its own loop (every 250 ms, before its first wait) whenever the map runs a script that
  reads it: shops, mod garages, or gym machines (`minimal._reads_language`). The lifted gym
  missions (stock blocks 114..116) do not use 616; the lifted betting block keeps its copy in
  a slot of its own, which the economy thread fills before each launch.

What else the stock main loop does every frame, and where our main stands (offsets in the
user's main.scm):

| Stock main | What | Used by a script we run? | Ours |
|---|---|---|---|
| main@60071 | `GET_AREA_VISIBLE` into 172 | the lifted gym missions use 172 | not needed: each writes it itself just before it reads it (`GET_CHAR_AREA_VISIBLE`), and the lift moves it into their own state |
| main@60076 | stat 181 (cities unlocked) into 100 | no | not needed |
| main@60084 | day of the week into 160 | no (only the date scripts below) | not needed |
| main@60089 | language into 616 | shops, CARMOD1, gym machines | **done (this change)** |
| main@60094 | `GET_CITY_PLAYER_IS_IN` into 7464 | no (only the beach gym check below) | not needed |
| main@60102..60183 | the fast-food meal count reset | JUNKFUD | done (shop watcher) |
| main@60190..60312 | stream and start CARMOD1 while a mod garage is open (instances in 2852) | CARMOD1 | done in `scm.modshops` (own instance count 29000) |
| main@60316..60390 | stream and start `PLAYER_PARACHUTE` (script 0) while the player has a parachute (weapon 46) | PLAYER_PARACHUTE | **done (2026-12-26)** in `scm.carried`, on maps with a parachute pickup; see below |
| main@60394..60475 | stream and start `CAMERA` (script 75) while the player has a camera (weapon 43) and no mission runs | CAMERA | **done (2026-12-26)** in `scm.carried`, on maps with a camera pickup; see below |
| main@60479..60941 | the two dates scripts BCESAR2 and BCESAR3 (scripts 2, 3) by day and hour; 1668, 1672, 356 | no | not needed (story content; both jump into the stock main part) |
| main@60948..61162 | `LOWR_CONT` (script 22) near the Unity Station lowrider meet (780, 776) | no | not needed (stock place; jumps into the stock main part) |
| main@61169..61464 | the 2832 request: launch mission blocks 3..10 (arcade games, pool, betting) | betting (2832 = 4) | done for betting (economy thread); the other cases are for scripts we do not start |
| main@61471..61503 | while a mission runs: 2832 back to -1 (and 356) | betting | done: the economy thread sets 2832 to -1 after each request |
| main@61510..61620 | `CARPARK1` (script 70) in one Las Venturas box | no | not needed (stock place) |
| main@61624..61777 | in Los Santos near the beach gym (658, -1866): the day's workout total 21396 back to 0.0 once the date moved on (edge flag 628) | gym machines read 21396 | not done: stock does it only at that one outdoor spot; indoor gym machines reset the total themselves once it passes 200 (GYMBIKE@5284..5301), so stock indoor gyms behave as ours. Owner's call whether a map's gyms should start each day fresh |

The lifted side jobs were checked the same way: every global the stock main loop or its
start-up writes was looked for in each lifted block (betting 7, the gyms 114..116, taxi
121, paramedic 122, firefighter 123, vigilante 124). Betting reads 616 (handled: its own
slot, filled by the economy thread before each launch); the gyms set 21396 and write 172
themselves before reading it; paramedic, firefighter and vigilante write 100 themselves
(`GET_INT_STAT` 181) before reading it; taxi uses none. Nothing else is missing for them.

The new-game start-up just before the loop also sets 10196 to 1 (main@59962, "the Binco
shop was visited"): WARDROBE lists Binco's clothes only while it is 1 (WARDROBE@9711),
and CLOTHES sets it on a visit to Binco (CLOTHES@10358). Our start-up does not set it, so
the wardrobe does not offer the Binco clothes the player starts in until he visits a
Binco. Not changed: the shop table's stock settings are off unless asked for
(`--shop-globals`), and this is the owner's call. The other start-up values there
(2708, 2768..2820, 2836, 2848) are read by no script we run.

## The parachute and the camera

Read from the user's own `main.scm` and `script.img` (2026-12-26). Nothing was built, installed
or tested in game. `engine/tests/test_carried_items.py` checks these facts against the install.

**The stock start** (main@60316..60475, inside the main loop's "player playing" body):

- Parachute: `HAS_CHAR_GOT_WEAPON $12 46`. If no instance of script 0 runs (count into the
  shared scratch 2852), `STREAM_SCRIPT 0`, and once `HAS_STREAMED_SCRIPT_LOADED 0`,
  `START_NEW_STREAMED_SCRIPT 0`. Without the parachute, `MARK_STREAMED_SCRIPT_AS_NO_LONGER_NEEDED 0`.
  No mission check.
- Camera: the same for script 75, with the condition `HAS_CHAR_GOT_WEAPON $12 43` and
  `$1636 == 0` (no mission).
- Neither script jumps into the stock main part (`main_jumps` empty), so both can run under our
  main.scm.

**PLAYER_PARACHUTE** (script 0, thread `PLCHUTE`, 5,631 bytes):

- What it does: requests the parachute pack model (371) and, once the player has the
  parachute, the canopy model `-307` (main.scm model table entry 307, `PARACHUTE`), which it
  attaches to the player hidden (@255..370). When the player is in the air, falling faster than
  10 m/s and more than 20 m above ground (@434..555), it starts freefall: `FALL_SKYDIVE`
  animations, steering with the stick, `PARA_01` help between 100 and 60 m. The fire button
  (17, @2203..2379) opens the canopy (`PARA_OPEN`); under the canopy it steers, slows and
  checks for the canopy hitting something through an invisible object `-336`
  (`PARA_COLLISION`, @3085..3129, @4253..4311); it lands on ground (`PARA_LAND`) or water,
  removes the parachute (`REMOVE_WEAPON_FROM_CHAR 46`, @5553) and ends. Hitting the ground in
  freefall at more than 20 m/s, unopened, plays the death animation (@1231..1301, @2386..2497). Animations: the `PARACHUTE` block and `PED`.
- **Its tuning is set only by the stock start-up.** It reads 6000, 6004, 6012, 6016, 6020 and
  6024 and never writes them. Mission 0 (the new-game start-up) sets them once each
  (main@194175..194235: 5, -5, -1.5, -30, 32, 0; also 6008 = 8.5, which script 0 does not use).
  Story missions 83, 98 and 101 change some of them for their own jumps. With every value 0, as
  on our maps until now, 6016 would cap the freefall speed at 0 (@1154..1169) and hold the
  player still in the air (read, not tested). Our start-up now sets the six values, read at build
  time from the user's own mission 0 (`carried.read_tuning`); a map whose start-up does not set
  each once gets no parachute script and a note.
- Its own state: 5988, 5992, 6028..6036, 6052 and 33072..33084. Scratch it shares with the shop
  scripts as in stock: 276..288 (landing position), 292..300. 1636 is read only (the help text).
- Words it only reads, which switch part of it off when not 0: 6044 (steering locked), 6048
  (canopy opens by itself), 7608 (canopy kept shut). Only stock missions write them. Held back
  (`layout.ITEM_SCRIPT_SWITCHES`): nothing of ours may write them.
- Models: `PARACHUTE` (3131) and `para_collision` (3060) are defined by `levelxre.ide`, which
  every map keeps; the build checks the IDE and the model table entries before it starts the
  script.

**CAMERA** (script 75, 3,792 bytes) is the group photo:

- While the player has the camera, it checks (@3382..3554) that no mission runs (1636), 60 is 0
  (a stock main thread sets it), the parachute is not in use (6052), bit 20 of 1560 is clear, no
  minigame, the player on foot, no gang war, no fade, the player outside (5000, the area the shop
  watcher keeps), and no cutscene.
- Standing still with the camera in hand and members in the player's group (44), aiming
  (button 6) makes up to three members walk to places in front of him, stand still, and wave
  (girlfriend models 190..195, `GFWAVE2` if `KISSING` happens to be loaded) or gesture
  (@833..1961).
- Not aiming, with a member within 1.5 m (bit 1 of 1560 clear): help `CAM_001`; button 4 hands
  the camera over: the member is hidden, a fixed camera at his place points at the player
  with the photo effect, help `CAM_002`; button 4 takes the picture (`TAKE_PHOTO`), 15 cancels;
  the camera and its film come back (@1963..3380).
- Without it the player loses only that: aiming and taking photos with the camera and the
  snapshots are the exe's own (not touched by the script).
- Globals: only reads, none of its own (8, 12, 44, 60, 1560, 1636, 5000, 6052). On our maps 60
  and 1560 stay 0; 5000 is the shop watcher's area, as stock's interior manager keeps it.
- When it ends (the camera gone), it marks the group's first three members as no longer needed,
  as in stock. Nothing of ours adds peds to the player's group.

**Ours** (`scm/carried.py`, wired in `scm/minimal.py`, glue `build/glue/carried.py`): a thread
`SAEITEM` does the stock start every frame while the player plays, with the instance count in
29008. Only for an item the map's pickups give (pickup models 371 and 367, from
`data/pickups/stock-items.txt`). Before starting a script the build checks its number, that its
globals are the ones in `layout.STOCK_SCRIPTS`, and that it makes no jump into the stock main
part. A map without either pickup builds byte for byte as before.

## Known overlaps (not fixed here)

- **Gym brains.** GYMBIKE writes 16 and 24, and GYMTREAD writes 28 and 36. Our player group,
  blip handle and pickup handle sat there; they moved to 44, 32 and 40 with TD-5 (2026-12-26),
  and `test_the_gym_brains_globals_are_free` holds it.
- **Safe-house block.** 42000..43184 lies on the cranes', IMPOUND's and VALET's state.
  - None of those scripts is started or planned.
  - Lifting valet or impound (TD-19) needs that block moved first. The save gate moves with it,
    and progress transfer finds a map's save by the gate.

## Saves

A save holds the whole global space.

- **Save folders.** A build whose `main.scm` changed gets its own save folder, because the
  fingerprint in `build/glue/houses.py` covers `.scm` files. An old save is never loaded
  against the moved economy block.
- **Progress transfer.** `build/continuity.py` reads cash, the save gate (42000), the mission
  block's mark, version and passed flags, the safe-house owned flags and the zone block. It reads
  nothing from the economy block. The move therefore needs no change to the mission block's
  `LAYOUT_VERSION`.
