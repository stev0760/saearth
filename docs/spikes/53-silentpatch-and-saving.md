# Spike 53: SilentPatch and saving, the half-out garage car, benchmarks with SilentPatch

Date: 2026-11-27, night (owner away). Map: Rural Test (`f2ebbab2807d3c88`,
installed, the owner's active map), Lock Haven for the benchmark. SilentPatchSA 1.1
build 34.1 (`SilentPatchSA.asi` md5 `3a8695bb...`, `GetBuildNumber` 0x2201) in the work
copy root since 20:38.

Words used:

- **seen**: in the runtime log or a picture of a game run;
- **measured**: bytes read from the exe file or from the running game's memory;
- **read**: SilentPatch's public source (MIT, GitHub, commit `74976544`, read as
  documentation, nothing copied) or gta-reversed (documentation);
- **inferred**: my reading, not checked.

Every launch ran muted through `tools/spikes/run_unattended.py` (or `benchmark.py`, which
calls it), with no `gta_sa.exe` running before it. The plugin's `report` and `ahead`
commands were not used.

## Result in short

1. **The plugin's own shadow workaround is gone** (`SkipObjectStencilShadows`, its
   empty `NoObjectStencilShadow` and the call, committed in fe100d4, plus tonight's
   uncommitted late variant). SilentPatch fixes the car-explosion crash at its cause.
   The test-only menu driver stays.
2. **Why the save gate was shut with SilentPatch** (seen and measured): SilentPatch
   writes its own jump over the entry of `InitUserDirectories` (0x744FB0) in its
   DllMain. The ASI loader loads it after `saearth.asi`, so it overwrote **our** jump
   (our load-time check had seen the stock bytes and passed). From then on every call
   went to SilentPatch's routine, which returns `Documents\GTA San Andreas User Files`.
   The plugin's per-frame check saw its jump gone and kept the gate shut (`gate shut:
   the user-files folder is not ours (InitUserDirectories not replaced)`), so no save
   could be made, but **the owner's settings went to Documents in his evening session**:
   `Documents\...\gta_sa.set` is dated 21:16:33 tonight (md5 `8f5c788a...`), while
   `saearth-user\gta_sa.set` is still the 20:28 one (md5 `13837889...`). Neither file
   was changed by this spike; the owner should know his latest options are in the
   Documents copy.
3. **Fix:** the plugin now answers `InitUserDirectories` at its three callers (0x538860,
   0x619075, 0x747470: `call` rewritten after checking each is the exe's own call to
   0x744FB0) and at its entry. The entry may be the 1.0 US bytes or SilentPatch's jump
   (recognised by the module it jumps into exporting SilentPatch's `GetBuildNumber`,
   with the stock bytes after the jump untouched); SilentPatch's jump is taken back the
   first time the game asks for its folder (psInitialize), when every ASI has loaded.
   Anything else: nothing written, gate shut. Proven in game with and without
   SilentPatch (section 2).
4. **A second saving bug, found on the way, not caused by SilentPatch:** a Rural Test
   save showed **"SAVE GAME CORRUPTED"** in the load menu. The exe's open-for-reading
   (0x5D0D20) copies and formats the save's path into two 104-byte buffers; Rural
   Test's path is 105 characters, so the second write runs into the first buffer and
   the file cannot be opened. Every load (start-up menu and pause menu) of a map whose
   save path is 104 characters or more failed this way. Fix: the plugin points the
   three operands that address those buffers at two buffers of its own (2 x MAX_PATH),
   after checking the instructions; if that is refused, a path that does not fit keeps
   saving off. Proven: the same save then listed and loaded.
5. **Garage:** a car left sticking out of a hide-out is now left parked when the
   hide-out closes, instead of deleted (one byte in `StoreAndRemoveCarsForThisHideOut`,
   `[garages] keep_sticking_out`, default on, fail-closed). Proven with a control run
   (section 4) for a car whose **centre is inside** the box. **Not covered:** a car whose
   centre is just outside but which blocks the door is still deleted when the player goes
   over 70 m away (a different stock function, `RemoveCarsBlockingDoorNotInside`; seen in
   r8). Left for the owner to decide.
6. **SilentPatch against our other patched sites** (measured in the running game with and
   without SilentPatch): **none refuses now.** Every site we write holds our value at
   game init with SilentPatch loaded. SilentPatch does change the timing path (it skips
   the stock wait loop in `Idle`), which makes the harness's `limiter` test command
   ineffective (section 5).
7. **Benchmarks with SilentPatch:** Lock Haven 277 to 420 fps average per route, the stock
   world 334 to 559 (before, without SilentPatch: 82 to 111 and 110 to 123). Section 6.

## 1. The shadow workaround removed

`plugin/src/main.cpp`: `NoObjectStencilShadow`, `SkipObjectStencilShadows` and the call
beside `RaiseLimits` (committed fe100d4) are deleted; the uncommitted variant that called
it at game init (patch kept in `local/hold-51/`) was dropped with them (`git checkout`
of the file, then the deletion). `WriteCode` stays (other patches use it). Nothing at
0x711E41 is written any more: the dumps in section 5 show the stock `call 0x710310`
there in both runs (section 3). The menu driver (`saearth-menukeys`, `menu` command) is unchanged.

## 2. The user folder and saving with SilentPatch

### What SilentPatch does there (read and measured)

- Source (`SilentPatchSA/SilentPatchSA.cpp`): `Patch_SA_10` runs from `DllMain` and,
  under "SHGetFolderPath on User Files", writes `InjectHook(0x744FB0,
  GetMyDocumentsPathSA, HookType::Jump)`. `GetMyDocumentsPathSA` fills, **once** (a
  function-static), the buffer whose address it reads from the exe's own `push
  0xC92368` at 0x744FE4, with `SHGetFolderPathA(CSIDL_MYDOCUMENTS)` +
  `\GTA San Andreas User Files`, makes the Gallery and User Tracks folders and returns
  the buffer on every later call. Its new device dialog also calls 0x744FB0 to read and
  write `device_remembered.set` in the user folder.
- Running game (r2, `local/hold-53/dump-sp`): the jump SilentPatch had written was
  `E9 1B 7D 25 68`, to `SilentPatchSA.asi+0xCCD0`. The code there (disassembled from the
  module image read out of the process): a guard bit, `mov esi,[0x744FE5]` (0xC92368),
  `SHGetFolderPathA(0, 5, 0, 0, esi)`, two string appends and `CreateDirectoryA`, the
  `"data"` fallback, the Gallery and User Tracks folders, return `esi`; the cached
  pointer on later calls. That matches the source.
- Load order (seen): `saearth.asi` logs the stock entry at load; SilentPatch loads after
  it. Tonight's owner log: `InitUserDirectories replaced` at load, then `gate shut ...
  (InitUserDirectories not replaced)` and `the game asked for its user folder 0 times`:
  every call had gone to SilentPatch's routine.

### The fix (`plugin/src/mapgame.cpp`)

- All three callers are checked (`E8` to 0x744FB0) and the entry is classified (1.0 US,
  ours, SilentPatch's jump, other) before anything is written; any unknown form: nothing
  written, the log says which, saving stays off.
- Callers: `call` rewritten to our function. Entry: our jump.
- `KeepEntry()`: whenever the game asks for its folder, and in the per-frame gate check,
  a SilentPatch jump found over ours is replaced by ours (counted, its bytes and target
  logged once). Nothing else is ever overwritten.
- Gate check (`UserFolderFault`): the three callers call ours, our jump is at the entry,
  the buffer holds our folder. A shut gate now says which of the three failed.
- New log line at game init: `user files: entry at load was ...; now ...; SilentPatch
  seen (build 0x2201), its jump (E9 1B 7D 25 68 -> 0x6899CCD0 =
  SilentPatchSA.asi+0xCCD0) replaced by ours 1 times`.

### The load path buffers (measured and seen)

- r3 (SilentPatch in, plugin before this fix): start-up menu, Load Game: slot 2 **"SAVE
  GAME CORRUPTED"** (`local/shots/s53-r3/menuload_list.png`), although the file is whole
  (its checksum, the sum of all bytes but the last four, matches the last four).
- `CGenericGameStorage::CheckDataNotCorrupt` (0x5D1170) opens the file through 0x5D0D20,
  which `strcpy`s the path into 0xC15FC8 and then `sprintf`s `"%s%i%s"` of the save
  name buffer into 0xC15F60, 104 bytes below; the next variable after 0xC15FC8 is at
  0xC16030 (104 bytes). With 105 characters the sprintf's last character and its 0 land
  on 0xC15FC8, so the file opened is `"b"`: open fails, error 4, "corrupted". Nothing
  else in the exe refers to either buffer (scan of `.text` for every address from
  0xC15E00 to 0xC16200).
- Rural Test's save path is 105 characters
  (`E:\Games\SA-mods\Project\local\work-copy\saearth-saves\rural-test\f2ebbab2807d3c88\GTASAsf2.b`);
  Lock Haven's and Bellefonte's are 96, Kiruna's and Cochem's 89, which is why spikes 37
  and 49 never met it. On another machine the work copy's own path decides; a longer
  install folder breaks every map.
- Fix (`WidenLoadPathBuffers`, `mapgame.cpp`): `mov edx,0xC15FC8` at 0x5D0D28, `push
  0xC15F60` at 0x5D0D4F and `push 0xC15FC8` at 0x5D0D61 point at two plugin buffers of
  2 x MAX_PATH, after checking opcode and operand of all three. If refused and the path
  is longer than 103 characters, saving stays off. Log: `load path 105 characters,
  load buffers widened`.

### Proof in game

Plugins: r1 and r2 ran `0342fe54` (the user-folder fix, before the load-buffer fix);
r3 `0342fe54`; r3b to r7 `df79f102` (both fixes, the one installed now). The load-buffer
change touches only the load side; a save with SilentPatch on `df79f102` itself was not
made (the r2 save was made on `0342fe54`, loaded on `df79f102`).

| Run | Set-up | Seen |
|---|---|---|
| r1 | SilentPatch in, new plugin | `gate open`; callers `0x747475 x1, 0x538865 x4, SilentPatchSA.asi x1`; entry note as above; starter garage active (`flags=0x48`, closed) |
| r2 | SilentPatch in; garage test, then save at the starter's room (SVLASM, area 11), money set to 98,765 | "Save Successful" (`s53-r2/save_done.png`); `0x61907A gta_sa.exe x1` (SaveSlot) reached our function; `saearth-saves/rural-test/f2ebbab2807d3c88/GTASAsf2.b` 21:53:55, 202,752 bytes |
| r3 | SilentPatch in, start-up menu load of slot 2, plugin without the buffer fix | slot 2 "SAVE GAME CORRUPTED" (above) |
| r3b | the same with the buffer fix (plugin `df79f102`) | the list shows "IN THE BEGINNING 27 NOV 2026 21:53:55" (`s53-r3b/menuload_list.png`); loaded: money 98,765, player (2281.5, -1139.4, 1050.9) in the room, gate global 42000 = the magic value, the stored Hotring back in the starter's garage |
| r6 | SilentPatch moved aside; save | the save list menu stopped at the overwrite question (my key list pressed Down once too often: it saved nothing); `SilentPatch not seen`, `gate open` |
| r6b | SilentPatch moved aside; save into slot 2 again, money 54,321 | `0x61907A gta_sa.exe x1`; `GTASAsf2.b` rewritten 22:15:24 |
| r7 | SilentPatch moved aside; start-up menu load of slot 2 | loaded: money 54,321, the same room position |

SilentPatch was moved to `local/hold-53/sp-aside/` for r6, r6b and r7 and put back
(md5 of `SilentPatchSA.asi` and `.ini` checked against the copies taken before).

**Documents** (`E:\Users\...\Documents\GTA San Andreas User Files`): names, sizes, times
and md5 of every file before the first launch (`local/hold-53/docs-before.txt`) and after
r2, r3b, r6b, r7 and at the end ("State at the end"): **identical every time**, `gta_sa.set` (21:16:33,
`8f5c788a...`) included.

## 3. Other sites the plugin writes, with SilentPatch (measured)

`local/hold-53/dump-sp2` (SilentPatch in) and `dump-nosp` (moved aside), read from the
running game 5 s after game init with the same plugin (`df79f102`); compared with the exe
file (`cmpdump.py` in the session scratchpad):

| Site | With SilentPatch | Without |
|---|---|---|
| pointer node pool operand 0x550F46 | 140,000 (ours) | the same |
| double-link nodes 0x550F82 | 8,000 | the same |
| dummy pool 0x5510CF | 4,000 | the same |
| render lists (7 operands) | the plugin's arrays | the same |
| `SetSaveDirectory` 0x619040 | our jump | the same |
| `InitUserDirectories` entry and 3 callers | ours | the same |
| load path operands 0x5D0D28 / 0x5D0D4F / 0x5D0D61 | the plugin's buffers | the same |
| garage byte 0x4499C2 | 0x40 (ours) | the same |
| weather lists 0x8D5EB0 | the map's list | the same |
| `Idle` wait loop 0x53E923 | `EB 43` (SilentPatch jumps over it) | stock |

- The two images differ in 629 places of `.text`; none of them falls in the pools, the
  render-list functions, `SetSaveDirectory`, `InitUserDirectories` or its callers, the
  load-open function, `StoreAndRemoveCarsForThisHideOut`, or the weather code.
  SilentPatch's other garage-area changes are at 0x44ACDC (the Pay 'n' Spray "free
  respray" fix) and 0x4480D1 (`TrainsInGarages`, the car constructor call inside
  `CStoredCar::RestoreCar`); neither is on the hide-out store path.
- The map edge guard writes no code (script commands only); nothing to compare.
- **So no site refuses with SilentPatch**; the user folder was the only one it beat, and
  it did so after our check, not by failing it. The checks still run before SilentPatch
  loads, so a SilentPatch change at one of these sites would not be caught by the
  load-time check; the dump comparison is the evidence that none exists in build 34.1.
- **Harness only:** with SilentPatch the `limiter` test command still finds `cmp eax,14`
  at 0x53E94A and logs a change, but the loop is never entered. Not used by the
  benchmark (it logs the menu's frame limiter flag instead).

## 4. A car left half out of a hide-out garage

**Stock rule** (measured, the 1.0 exe; gta-reversed as documentation):
`CGarage::StoreAndRemoveCarsForThisHideOut` (0x449900) stores a car only when no part
sticks out (`EntityHasASphereWayOutsideGarage(car, 1.0)` at 0x449050), then removes and
deletes every non-mission car whose centre is inside, stored or not. It runs when the
hide-out's door has closed (0x44BE44, `CGarage::Update`) and from
`CloseHideOutGaragesBeforeSave` (0x44A1EA) before every save. In `CGarage::Update` an
open hide-out closes when the player is out of the box and no car blocks the door, or
**whenever the player is over 70 m away** (squared distance against 4,900 at 0x44BDC8).

**Change** (`KeepCarsStickingOutOfGarages`, `main.cpp`): the `jne` taken when the sphere
test says "sticks out" (0x4499C1, `75 16`, to the store step's end) now jumps to the
loop's next vehicle (`75 40`, 0x449A03, where the "not inside" and "mission car" tests
already go, same stack). That car is neither stored nor deleted. Equivalent to doc 46
follow-up E's replacement, done as one byte. Checked first: the function's entry, the
60 bytes from 0x449991 (both tests, the slot limit, the sphere call, the store call) and
the 6 bytes at 0x449A03. With a map active; `[garages] keep_sticking_out=0` keeps the
stock rule. Past four stored cars the rest are still deleted (stock). The byte-identical
twin at 0x449A50 (called from 0x44C465; by its place in the class
`StoreAndRemoveCarsForThisImpoundingGarage`, inferred) is not changed: impound garages
keep the stock rule.

**Proof** (starter house's garage `sa40755`, type 26, at (362.1, -143.4); box 5.0 x 6.5 m;
test command `carat` puts the player's car at a point and heading; a released Hotring 494
parked fully inside, a released Hotring A 502 with its centre 1 m inside the street edge,
1.5 m out):

| Run | Set-up | Seen |
|---|---|---|
| r2 | patch on; 494 alone, player 17 m away 15 s | door closed, `stored=494`; back at the edge: door open, 494 back at (362.4, -144.7) |
| r2 | patch on; both cars, player 17 m away 15 s | door stays open (`door=1`): the half-out car blocks it, nothing happens (stock) |
| r2 | patch on; the save closes the hide-out | after the save: `stored=494`, `502/1 inside=1 sticks_out=1` still there |
| r4 | patch on; both cars, player 90 m away 25 s | `door=0 stored=494`, 502 still at (359.6, -142.6); back at the edge: 494 restored, 502 still there |
| r8 | patch on; 502 alone with its centre 0.5 m **outside** the street edge, nose 2 m in (`inside=0`), player 90 m away 25 s | door closed, **no 502** anywhere near, and not back on return: deleted by the stock force-close path (below) |
| r5 | **control**, `keep_sticking_out=0`, otherwise r4 | `door=0 stored=494`, **no 502 anywhere near** (`vehicles within 15 m: 0`); back: only 494 (`s53-r5-control/garage_view.png`) |

`saearth-map.ini` was edited for r5 only and put back (md5 checked).

**What r8 shows:** when the player goes over 70 m away, `CGarage::Update` sets the
hide-out closing and calls `RemoveCarsBlockingDoorNotInside` (0x449690, called at
0x44BDDF), which removes a car that blocks the door with its centre outside the box. The
byte above does not touch that path. So "a car left half out survives" holds only when
the car's centre is inside the box. Keeping that case too would mean skipping that call
(the door's closing step then meets the blocking car and reopens; not tried, the
consequences for doors and the per-frame state are untested). Not done tonight.

Other limits (inferred from the stock code, not tested): the kept car is an ordinary parked
car: not in a save, and the streaming may still remove it when the player is far away
and it is out of view. The half-out car in r4 stayed through 25 s at 90 m.

## 5. Load order note

The ASI loader loads `saearth.asi` before `SilentPatchSA.asi`. Every load-time check of
ours therefore runs on bytes SilentPatch has not yet touched. Section 3 shows the final
state at game init; that is what to recheck when SilentPatch updates.

## 6. Benchmarks with SilentPatch

`benchmark.py run`, 3 counted runs, 22 m/s, camera 5 m up, 12:00, weather 1, DXVK
`d3d9.dll`, 2560x1440, **frame limiter 0** (logged at the start of every route),
draw distance 1.8, streaming budget 384 MB; SilentPatch 1.1 build 34.1, plugin
`912e4943`. Both in `local/work-copy`.

**Load (measured by the tool):** at 22:2x the machine ran about 25 build and test
processes (five map builds, a q56 build, pytest) at 50 to 80 % CPU; the benchmark waited
until it was quiet. Lock Haven ran from 23:18 (finished before 01:40), stock 01:45 to 02:35. Each
world's first run was disturbed (other tools at 25.8 % and 17.1 % during the timed part)
and was run again; the counted runs saw at most 4.4 / 4.3 / 0.0 % (Lock Haven) and
4.4 / 8.8 / 8.7 % (stock). No fault in any run. A `--busy` option was added to
`benchmark.py` for a machine that never goes quiet (not needed in the end).

**Stock world without touching Documents:** spike 29 ran the stock world in a temp copy
with no map, which leaves the game on its own user folder (Documents). Tonight instead,
in `local/work-copy`: the active map switched off (engine `deactivate`), the slim base
`modloader/saearth-base` moved aside, and a minimal `saearth-map.ini` holding only
`[saves] map=stock-bench` and `[garages] keep_sticking_out=0`. With that file the
plugin redirects the user folder (logged: entry and callers ours, SilentPatch's jump
taken back) and changes nothing stock-side that a map file would (no weather list, no
edge, no train sets, stock garage rule). Afterwards the file and the empty
`saearth-saves/stock-bench` were moved to `local/hold-53/`, the base put back (md5 of
its `gta3.img` the same) and Rural Test switched on again; Documents identical.
**Not comparable to spike 29 in one respect:** tonight's plugin also keeps every
long-range model resident (`RequestStandIns`) and sets the parked-car generators'
population flag in every launch; spike 29's plugin did neither. Stock against Lock
Haven tonight is like for like (same plugin, same SilentPatch).

| Route | Lock Haven before (spike 29 `lh-dxvk`, an older Lock Haven build, no SilentPatch) | Lock Haven now | Stock before (spike 29) | Stock now |
|---|---|---|---|---|
| downtown | 81.6 | 277.2 (1% low 110.0) | 121.2 | 465.5 (161.4) |
| residential | 92.3 | 301.5 (116.5) | 120.9 | 452.6 (140.7) |
| country_town | 104.8 | 377.3 (134.3) | 116.7 | 413.8 (135.1) |
| forest_road | 110.8 | 419.7 (138.6) | 122.7 | 559.1 (138.1) |
| motorway | 104.8 | 371.9 (126.8) | 114.6 | 370.7 (118.2) |
| densest | 83.9 | 299.9 (105.3) | 110.0 | 333.5 (108.5) |
| densest_sf | - | - | (in spike 29) | 387.5 (106.1) |

Average fps (1% low in brackets). Worst frames now: Lock Haven 24 to 31 ms, no frame
over 33 ms; stock 20 to 38 ms, 7 frames over 33 ms in all, none over 50 ms. Full tables:
`local/bench/s53-lh-sp/results.md`, `local/bench/s53-stock-sp/results.md`.

- **Inferred:** the earlier ceiling near 110 to 123 fps was the stock frame wait in
  `Idle`, which SilentPatch jumps over (section 3, 0x53E923) and replaces with its own
  limiter, off here. So the old numbers measured pacing as much as the world; tonight's
  show the world's own cost.
- Lock Haven is now within 0 to 40 % of the stock world on the same machine: equal on the
  motorway, about 10 % lower on the densest route, 40 % lower downtown (fewer visible
  entities but about 5 times the triangles of stock: 0.52 million against 0.10).
- The `results.md` header says "4 counted runs"; the per-run columns hold 3 (the disturbed
  run is kept in the file, marked, not averaged). A cosmetic fault of the summary.
- The stock world's disturbed first run ended as "timeout" after all seven routes had
  finished (the harness's time allowance for seven routes is tight); its rerun and the
  counted runs ended "shots done".

## 7. In-game proof of spike 56 (mission groundwork, the lifted firefighter)

Asked for during the night. Build `local/spikes/q56/q56c` (Lock Haven with
`--side-jobs firefighter`, fingerprint `4208d0f21ff8f618`) installed by hand as spike
folder `saearth-spike-q56c` (the `workcopy spike` command only takes folders directly under
`local/spikes/`; the same steps: the active map switched off, the folder copied, its
`saearth-map.ini` and `saearth-places.txt` beside the exe), SilentPatch in, plugin
`912e4943` (this spike's plugin plus two test-only commands, below). Shot lists
`local/hold-53/runs/f1`..`f5.shots.txt` (f1 is the mission agent's list with step 4
uncommented). Afterwards the spike was removed by switching Lock Haven on again.

**New test-only plugin commands** (`main.cpp`, README):
- `tofire <name> <dist>`: lists every active fire (index, script or not, position,
  distance, target kind) and puts the player's vehicle `dist` m from the nearest script
  fire on the line towards the player, on the ground, facing it.
- `extinguish <name> <r>`: lists the fires and puts out (`CFire::Extinguish`) every fire
  within `r` m of the player.

**Harness finding:** `pad 19 300` (the mission agent's list) never started the job: the
launcher saw the truck (`24048` help-shown = 1, controller mode `24020` = 0) but the
press written into the pad state before the scripts ran did not reach its
`IS_BUTTON_PRESSED 0 19` (f1, f2; `pad 14` neither). The keyboard key **2** (`key 2 600`,
written into the game's keyboard state, mapped by the game) started it at once (f3).
Why the pad write is not seen by that command was not looked into; lists should use
`key 2`. Not a fault of the job.

| Check | Run | Result |
|---|---|---|
| (1) the mission load | f3, f4, f5 | **pass**: no crash when the job launched. After `key 2`: flag 1636 = 1, current (24008) = 1, last = 1, launches = 1, slot launches = 1, running (24112) = 1, level (24124) = 1: the block ran from our `main.scm`. ModLoader's log lists `data\script\main.scm` with handler `gta3.std.scm`, installed from the spike folder; no FAULT in any run |
| (2) fires on our roads with a blip | f4 | **pass**: one script fire on a car (`target=vehicle`) at (266.1, -45.4, 39.5), 145 m from the start on a downtown street; a blue target blip on the pause map (`q56-fire2/fire_map.png`); "TIME LEFT 00:32 / LEVEL 1" on screen (`fire_later.png`); the timer (24132) counting down (49,901 then 32,300) |
| (3) extinguish, pay, level 2 | f4 | **pass**: `tofire` put the truck 18 m from it, `extinguish` put out 1 fire; 8 s later level 24124 = 2, fires out 24128 = 1, stat 153 = 1, stat 159 = 1, money 1,000 to 1,200 |
| (4a) leaving the truck ends the job | f4 | **pass**: flag 0, current -1, running 0, last 1 |
| (4b) the button cancels | f4 | **pass** (with `key 2`): started again (flag 1), pressed again: flag 0, slot launches 2 |
| (4c) a death during the job | f4 | **pass**: started (flag 1), `kill`: flag 0, running 0 after the respawn (money 1,200 to 1,100, hospital fee) |
| (4d) shops and the save point afterwards | f5 | **pass** (after a job started and ended by leaving the truck): Ammu-Nation entered (`AMMUN1`, area 1, its script running), Burger Shot entered (`FDBURG`, area 10, running), the starter house (`SVSFSM`, area 6), its save point saved: `0x61907A` (SaveSlot) reached our user-folder function, `GTASAsf2.b` in `saearth-saves/lock-haven-pa/4208d0f21ff8f618/` (moved to `local/hold-53/test-saves/`) |
| 0 FAULT | f1 to f5 | **pass** |

f4's step 7 did not reach the shops: the list held the player on the door spots, which does
not use the doors (spike 37: walk from the exit spot to the door); f5 does that.
Pictures: `local/shots/q56-fire2/` (`in_truck`, `started`, `fire_map`, `fire_later`,
`fire_go`, `fire_out`, `left`, `job_death`) and `local/shots/q56-fire3/` (shops, house,
`save_done`).

## Files

- `plugin/src/main.cpp`: shadow workaround removed; `KeepCarsStickingOutOfGarages`;
  test commands `carat`, `tofire`, `extinguish`; the user-folder entry note logged at game init.
- `plugin/src/mapgame.cpp`: `InitUserDirectories` answered at its callers and entry,
  SilentPatch's jump recognised and taken back, gate check says what failed;
  `WidenLoadPathBuffers`.
- `plugin/README.md`: the user-folder paragraph, `[garages]`, `carat`.
- `tools/spikes/benchmark.py`: `--busy` (launch without waiting for a quiet machine, no
  reruns, recorded in `results.json`).
- This note. No engine code changed.
- Evidence: `local/hold-53/` (shot lists `runs/`, Documents listings, dumps,
  `sp-vs-nosp.txt`, the owner's runtime and ModLoader logs of 21:12), pictures and logs
  `local/shots/s53-*`.

## State at the end (02:40, 2026-11-28)

- No `gta_sa.exe` running. Which plugin backs which proof: `0342fe54` r1 to r3;
  `df79f102` r3b to r7 (both start-up menu loads, the runs with SilentPatch aside, the
  dumps); `912e4943` f1 to f5 (one save with SilentPatch) and both benchmarks.
  `912e4943` differs from `df79f102` only by `tofire` and `extinguish`; no start-up menu
  load was run on it.
- Plugin `912e4943` (this note's source: everything above plus
  `tofire` and `extinguish`) in the work copy root and in `plugin/build`; it ran f1 to f5
  and both benchmarks without a fault. The one before tonight (`01912632`) is kept in
  `local/hold-53/`.
- Active map: **Rural Test** (`saearth-map.ini` md5 as before); the other four
  installed and switched off; no spike folder; `saearth-base` back (md5 checked).
- SilentPatch `.asi` and `.ini` in place, md5 as before.
- No harness files: the four `saearth-shots` folders the runs left were moved to
  `local/hold-53/harness-shots-leftover-*`; `saearth-menuload` used and moved out; no
  `saearth-autostart`, `saearth-menukeys` or `saearth-noedge`.
- Owner's files unchanged: `saearth-reports.txt` (140 lines, md5 `5ed710c0...`) and the
  140 files in `saearth-reports/`; every save under `saearth-saves/` (md5 listing as
  before; tonight's test saves and markers moved to `local/hold-53/test-saves/`);
  `saearth-user/gta_sa.set` put back from the copy taken first (md5 `13837889...`, time
  20:28); Documents identical to the listing taken before the first launch.
- The owner's `saearth-runtime.log` and `modloader.log` of his 21:12 session were
  replaced by the runs; copies are in `local/hold-53/owner-*.log`.
- `local/bench-running.flag` (left by spike 49 at 17:59) is gone: the benchmark tool
  writes and removes it per run.
