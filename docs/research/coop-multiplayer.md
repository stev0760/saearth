# Co-op play on a generated map with CoopAndreas

Date: 2026-11-26. Research only: nothing was built, installed or run, and the game was not launched. The CoopAndreas repository was cloned shallow (50 commits, head `118bb37`, 2026-10-26) into a scratch folder and read; nothing from it is in this repo. This is a bonus-feature idea, not committed work.

Evidence labels: **[P]** stated by the project's own README, source or issue tracker. **[S]** a secondary source (download-site listing, news). **[C]** read in the CoopAndreas source code (a primary source, but reading code is not the same as running it). **[L]** read in our own `plugin/` or `engine/` source. **[I]** my inference; nothing here was tested in game.

Third-party text (README, issues, download pages) is treated as data. One download page (LibertyCity) carried a block of text addressed to AI agents asking to install the mod through a link; it was ignored.

## Verdict in one paragraph

Not a drop-in. CoopAndreas is a real, active, host-authoritative sync of the single-player game, and its engine-level parts (pedestrians, vehicles, weapons, weather, time, chat, interiors by coordinates) are map-agnostic as far as the source shows. But it works by replacing the game's `main.scm` and `script.img` with its own compiled copies of the stock story script, whose only synced content is a handful of stock missions. A map with our own story-free `main.scm` has to be run through the same path, which means our script must be loaded from `CoopAndreas\main.scm` (the loader is hard-patched to that path) and must call CoopAndreas's own opcodes if we want script-created peds and objects synced. Two memory patches overlap with ours (frame-wait byte, streaming memory) and are probably harmless. The biggest unknowns are whether the free-roam sync survives a world with no stock map, no stock zones and different pools, and the alpha stability. A two-copy test on one machine is cheap enough to settle it.

## 1. Current state

| Item | Finding | Label |
|---|---|---|
| Repository | `github.com/Tornamic/CoopAndreas`, created 2024-06-25, GPL-3.0, C++, topics coop / enet / gtasa / plugin-sdk, about 649 stars, 68 forks | [P] |
| Latest release | The GitHub Releases page is empty and there are no tags (API returned 0 releases). The version constant is `0.3.0-alpha` (`shared/config.h`). A LibertyCity listing offers v0.3.0-alpha dated 2026-08-08, previous v0.2.2-alpha dated 2025-11-29 | [P] [S] |
| Activity | Last commit 2026-10-26 ("sync trains"); about 50 commits between 2026-08-07 and 2026-10-26 in the window I cloned. Issue #86 asks for precompiled releases; the author answered "nightly builds after a big update (WIP)". Users get builds from the project's Discord or build from source | [P] |
| Open issues | 1 open (#81, "Move game process hook because some mods hook it not properly") of about 100 listed | [P] |
| Connection model | Dedicated `server.exe` (ENet, default port 6767); clients choose Start Game, enter a nickname, then IP and port. `127.0.0.1` works for one machine. No separate LAN mode needed: it is a direct connect to an IP | [P] |
| Player count | `MAX_SERVER_PLAYERS = 8`, `MAX_SERVER_VEHICLES = 255`, `MAX_SERVER_PEDS = 255` (`shared/config.h`). A user in issue #87 reports a month of friends-testing, "server quite stable", 3 crashes, one with more than 4 players | [C] [P] |
| Server platform | Windows build documented; the README's Linux section says "TODO" (issues #59 and #73 on Linux builds are closed) | [P] |
| Authority model | One host: the server picks a host player (`m_bIsHost`, `PLAYER_ASSIGN_HOST`); the host runs the story script and the ambient population, clients receive. Host migration exists (`CNetworkPedManager::AssignHost`). Clients have random traffic, ambient planes, car generators and random trains switched off (`CPatch::TemporaryPatches`) | [C] |
| Launcher and key | The game must be started by `LaunchCoopAndreas.exe` with `--coop -id <pc id> -serial <key>`; the client exits with an error if the serial does not match `CLaunchManager.cpp`. The launcher says the beta needs a free per-PC serial key obtained from the project's Discord bot. The check is by hardware id, so two copies on one PC share a key | [C] |
| Other | A crash reporter sends anonymous reports (`PRIVACY.md`); Discord rich presence; an in-game ImGui mission runner (`Debug/MissionRunner.cpp`) | [P] [C] |

### What is synced

From the README TODO list, the source tree and the LibertyCity listing:

- **Synced [C]**: players on foot and in vehicles, aiming and weapon shots, key state, ambient peds and vehicles (per-entity host with streaming, `CNetworkPedManager`, `CNetworkVehicleManager`), vehicle trailers and trains (latest commit), mission objects (`CNetworkObjectManager`), radar blips, on-screen timers, weather (`CWeatherSync`), moon, server time, tags (graffiti), entry/exit marker flags, chat, damage, drive-by, passenger-door hint, cutscene skip voting, player stats for weapon skills only (`CStatsSync`, 11 stats).
- **Missions**: by the README checklist, 10 of about 100 story missions are marked done: Big Smoke, Ryder, Tagging Up Turf, Cleaning The Hood, Drive-Thru, Nines And AK's, Drive-By, Sweet's Girl, OG Loc, Running Dog (the commit log also mentions "prepare the 9th mission"). Every other mission and every side activity (taxi, firefighter, races, schools, trucking, stadiums, burglary and so on) is unchecked [P].
- **Not synced [P]**: wanted level, pickups, fire, gang wars, cheat codes, radio, idle animations, proper hydraulics, stunt jump collection, property purchases, most stats (breath, max HP).
- **Saves**: a save made in co-op is labelled "(Coop)" and the ped pool save is reimplemented so network players are not saved (`SaveLoadHooks.cpp`). There is no shared-save mechanism; each player's game saves locally [C].
- **Stability**: self-described alpha. Issue history is mostly crash reports with faulting addresses and per-address crash fixes (for example the `0x4C9691` vehicle-pool crash). The commit log of 2026-08 shows several such fixes a week [P].

## 2. Requirements

- Original `gta_sa.exe` v1.0 US: the patch addresses throughout the client are 1.0 US addresses (`0x8A5A80`, `0x550FF1` and so on) [C]. This matches our own exe target.
- Loading: a proxy DLL named `eax.dll` (rename the real one to `eax_orig.dll`) injects `CoopAndreasSA.dll`; there is no ASI loader dependency named in the README [P]. Our ASI and ModLoader are loaded by whatever ASI loader the work copy already has; both can coexist in principle [I].
- Build: Visual Studio 2022, xmake, plugin-sdk, Sanny Builder 4 plus the repo's `sdk/Sanny Builder 4/` files to compile `scm/main.txt` [P]. Prebuilt files come from the Discord.
- Forbidden or conflicting: `CCompatibilityChecker.cpp` shows a warning dialog for **CLEO+** (breaks weapon-shot sync) and for **CLEO 5** (breaks text-argument collection, "most missions will be unplayable"). CLEO 4 is fine. Nothing else is checked [C]. SilentPatch is explicitly handled (a different way to remove the single-instance check) [C].
- Several game copies on one machine: supported for debugging. Command-line `--coopd0` and `--coopd1` select debug run index 0 or 1; run index 1 moves the window to x = 848 so two windows sit side by side, and the single-instance check is patched out (`CCore::Init`, `CPatch::InitInstance_Hook`, `FixCrashes`) [C]. This is the developer's own two-instance test path.
- ModLoader: the source has a line "fix modloader compatibility" that redirects three calls (`0x53BC95`, `0x53BC9B`, `0x748CFB`) back to original functions. The LibertyCity page lists ModLoader among recommended files. Neither is a test; whether the compat fix means "ModLoader works" is **[I]**.

## 3. What it assumes about main.scm

All **[C]** unless marked.

- **It replaces the script.** `PatchSCM()` in `client/src/CPatch.cpp` overwrites the two path-string pointers the game uses to open main.scm (`0x468EB5+1`, `0x489A45+1`) so they point at `CoopAndreas\main.scm`, and hooks `CStreaming::AddImageToList` (call at `0x5B915B`) so `DATA\SCRIPT\SCRIPT.IMG` becomes `CoopAndreas\script.img`. If either file is missing the game shows a fatal error and exits. The repo ships `scm/main.scm` (3.1 MB), `scm/script.img`, and the decompiled `scm/main.txt` plus 303 per-script `scm/scripts/*.txt`.
- **The stock story script is the content.** `main.txt` lists the stock object, script and external-mission tables and then includes the stock scripts (`MAIN`, `INITIAL`, `SWEET`, `SMOKE`, `RYDER` and so on, many more than 100 includes), with `{$USE CoopAndreas}` adding the new opcodes and three global arrays (`$NETWORK_PLAYER`, `$NETWORK_PLAYER_VEHICLE`, `$temp_int`). The mission scripts were hand-edited to be co-op aware (for example `Coop.IsHost()` branches in `INITIAL.txt` and `INTRO.txt`).
- **It adds opcodes.** `CommandHooks.cpp` hooks the script interpreter at `0x469FBA` (`CRunningScript::Process`) and intercepts opcodes `0x1D00` to `0x1DFF`. There are 26 custom command classes (`Commands/Commands/`: `IsHost`, `EnableSyncingThisScript`, `CollectNetworkPlayersForTheMission`, `GetNetworkPlayerPedHandleTo`, `SetBlipVisibleTo`, ped-claim commands and others). Those opcodes are compiled with a custom Sanny Builder database (`sdk/Sanny Builder 4/data/sa_sbl_coopandreas/`).
- **Script sync is opt-in per script name.** A script thread is only mirrored if it called `EnableSyncingThisScript`, which records the first 7 characters of its name (`CCommandEnableSyncingThisScript.cpp`, `COpCodeSync::IsScriptSynced`). Only the host mirrors, and only a table of about 160 whitelisted opcodes (`syncedOpcodes[]` in `COpCodeSync.cpp`: camera, fades, wanted level, tasks, weapons, populations, interiors and so on) is sent. So a script-controlled event on a custom map is not synced unless its script calls the opt-in opcode and uses whitelisted opcodes.
- **Mission flag**: the client reads `CTheScripts::OnAMissionFlag` (a game variable the exe loads from the script header, not a fixed index) and sends it to clients (`Main.cpp:110`, `PacketHandlers/scripts.cpp:11`). It does not hardcode a stock global index here [C]. Our script writes a stock-shaped header with the same global space size (`minimal.py`, `GLOBAL_SPACE_SIZE = 43800`) [L], so this particular read is probably safe [I].
- **Stock names and indices.** I found no hardcoded stock thread or mission name in the C++ client other than the opt-in table above, and none of the stock global indices (the CJ, group and player slots at 8, 12, 16) is referenced by the client [C]. Whether the client assumes stock global variables elsewhere was not exhaustively checked; the grep was for `OnAMissionFlag`, `ScriptSpace` and `MainScriptSize`.
- **Would a completely different main.scm break it?** The loader and the interpreter hook do not care what is in the script, so a different script loads. What stops working is anything that depends on the opt-in opcodes: script-spawned peds/vehicles/pickups will not be mirrored unless the script is written (or generated) with them. Our `engine/src/saearth/scm/` output uses only stock opcodes [L], so on a stock-opcode script the engine-level sync (players, ambient peds and vehicles via population hooks, weather, time) is what would apply [I]. Also, **ModLoader's own main.scm override would not be used**: the path the game opens is no longer `data\script\main.scm`, so our file at `<map>\data\script\main.scm` is never read. We would have to put our generated bytes at `CoopAndreas\main.scm` instead (or ModLoader would have to map that path) [I].

## 4. What it assumes about the world

- **Spawn.** A newly connected network player is created at `(2246.506, -1259.552, 23.9531)`, the stock Ganton position (`PacketHandlers/system.cpp:14`), as a placeholder before position packets arrive. On our map that point is outside or inside terrain until the first sync packet [I]. The real spawn comes from the script's own `create_player` [L], which Coop does not override.
- **Interiors / enex.** `CEntryExitMarkerSync` copies flags between peers by matching `CEntryExit` pool entries on area id plus the integer part of the entrance rectangle's corner. It iterates `CEntryExitManager::mp_poolEntryExits`; on a map with no enex entries it sends and matches nothing, which is harmless [C]. Our maps have no stock interiors, so interior sync is mostly moot [I].
- **Zones and paths.** The client only reads `CTheZones::m_CurrLevel` for the Discord status text and wraps `CTheZones::Update` (`GameHooks.cpp`). No zone name is used for gameplay. Ped and car creation hooks wrap `CPopulation::ManagePed`, `CCarCtrl::GenerateCarCreationCoors2`, `CCarCtrl::PossiblyRemoveVehicle`, `CCarCtrl::CreatePoliceChase` and `CPathFind::GeneratePedCreationCoors` to decide who may spawn near whom (visibility checks), but not to assume stock path nodes [C]. Which path data each machine uses must match for clients to see sensible AI where entities hand over; both would read the same generated map [I].
- **Hardcoded stock places** appear only in `CDiscordRPCMgr.cpp` (stock shop and gym coordinates for status text) and in the spawn above [C]. No world-bounds check was found, but I only grepped for coordinate literals, so this is not exhaustive.
- **Objects.** Mission objects and a network-object manager exist; they key on entity handles and per-player id allocation, not on stock model ids [C]. Model ids present on every machine are the same if every machine has the same map folder [I].
- **Tags.** `CTagSync` uses the game's tag table (`0xA9A8C0` region); ours reads the same table for our own purposes [C] [L]. A generated map without tags makes it empty.
- Other likely stock-dependent areas I did not read: the player-model and clothes path (CJ skin sync), the bulk of `scm/scripts` (irrelevant for us), and the cutscene sync, which uses stock cutscene names [I].

## 5. Memory patches and overlap with our plugin

CoopAndreas patches (**[C]**, `CPatch.cpp`):

| Area | Address | Change |
|---|---|---|
| Ped pool | `0x550FF1` | 140 to 255 |
| Intelligence pool | `0x551282` | to 255 (must equal ped pool) |
| Task pool | `0x55113E` | 500 to 1000 |
| Event pool | `0x551176` | 200 to 511 |
| Vehicle pool | `0x551024` | 110 to 255 |
| Vehicle struct pool and `desiredNumVehiclesLoaded` | `0x5B8FE3+1`, `0x5B8E6E+6` | 50 to 127 and 22 to 127 |
| EntryInfoNode pool | `0x550FB9+2` | 500 to 1012 |
| Car generator handle | `0x6F3ED7` | `movsx` to `movzx` (crash fix) |
| Streaming memory | `0x8A5A80` and `0x5B8E6A` | 512 MB |
| Frame-wait byte | `0x53E94C` | 14 ms to 0 ("remove 14 ms frame delay") |
| Frame rate init | `0x619626`, `0xC1704C` | monitor refresh rate |
| Scan-code buffers | many sites (`RelocateScanCodes`) | relocated key-state tables |
| Single-instance, window, mouse, DirectPlay, replays | `0x74872D`, `0x406946`, `0x7468E0`, `0x74754A`, `0x53C090`, `0x576CCC` and others | removed or changed |
| Car/ped generation | `0x53C1C1`, `0x434272`, `0x53C06A` | NOPed on clients, restored for the host |
| Crash fixes | about 40 NOPs or byte changes, for example `0x609C08`, `0x6485AC`, `0x5C25D3`, `0x738F3A` | game bug workarounds |
| Hooks | about 530 address literals across `Hooks/*.cpp`, `CPatch.cpp`, `Main.cpp`, `CCore.cpp` | call redirects (explosions at 17 sites, `CWorld::Add` at dozens, tasks, damage, vehicles) |

Ours (**[L]**, `plugin/src/main.cpp`, `RaiseLimits`):

| Area | Address | Change |
|---|---|---|
| Single-link pointer node pool | `0x550F46` (operand of `push 70000`) | to 140000 |
| Visible entity and stand-in render lists | 7 operands at `0x5534F5`, `0x553923`, `0x553CB3`, `0x553529`, `0x553944`, `0x553A53`, `0x553B03` | moved to 4000-entry arrays |
| Streaming memory | `CStreaming::ms_memoryAvailable` set at game init and while running (`ApplyStreamingBudget`) | setting 50 to 1536 MB |
| Frame-wait byte | `0x53E94C`, test command only (`limiter`) | bytes checked first |
| Plant-friendly flag | calls `0x5DB650` | per model |
| Others | per-frame writes: car generator flags, crossing arms; train settings; reads of `0x49D420`, `0x49D610`, `0xA9A8C0`, `0xB72CB0`, `0xBA3730`, and `0xB74484-0xB7448C` (pool use) | game state |

Overlap and coexistence (**[I]** from comparing the two lists):

- **No direct address clash on the pools.** Their pools are the ped, vehicle, task, event, intelligence, entry-info and vehicle-struct pools; ours is the pointer node pool (`0x550F46`) and the render lists. The pointer node pool is in the same `CPools::Initialise` function, but a different instruction. A map that needs 140000 pointer nodes still gets them. Their larger ped and vehicle pools also give more headroom to the per-tile pointer nodes only indirectly; no conflict.
- **Streaming memory.** They set 512 MB at start (`0x8A5A80`); we overwrite `ms_memoryAvailable` with our own budget at game init and while running. Whichever runs last wins. Because we set it every time the budget changes, ours should win after init. Harmless unless the two disagree on the intended value.
- **Frame-wait byte `0x53E94C`.** They always set 0; our code only touches it in test mode. A test-mode run would clash only if both are loaded and the checker reads `imm[-2], imm[-1]` after their patch (the bytes before it are unchanged). No problem in normal play.
- **Both install on the same events.** We hook `plugin::Events` (init, process, drawing); they do the same. Issue #81 (still open) says some mods "hook it not properly" for the game process event; not specified further. Risk is ordering, not address overlap.
- **Limit adjusters.** Nothing in the client checks for fastman92's limit adjuster or Open Limit Adjuster, and nothing in the source patches the same IDs through them. But a limit adjuster also resizes game pools by patching the same kind of `push imm` operands, and two parties editing the same `push imm` operand will fight: whichever applies last wins, and a mismatch between the intelligence pool and the ped pool (their comment says they must be equal) is a crash risk [I]. Also, Coop writes byte-exact immediates without checking the old bytes, whereas our patches verify old bytes and refuse to patch if they differ. If a limit adjuster has already rewritten an operand we check, we log and raise nothing, which would silently drop our node-pool raise [I, from `RaiseLimits`]. Our decision 0006 anticipates a limit adjuster; the combination with Coop is untested.
- **CLEO.** Our plugin does not use CLEO. A user with CLEO 5 (common) would get the compatibility warning; CLEO 4 is needed [C].

## 6. Reports of use with total conversions or custom maps

- None found. A search of the repository's issues for modloader, limit adjuster, custom map, total conversion, fastman, openlimit and silentpatch found only "Custom main.scm loading" (#26, a closed development ticket with no text), "Use main.scm with side scripts but no missions" (#21, closed, no text), and the open #81 above. [P]
- A fork "GTA Coop Criminal Russia" is reported (by a search snippet) to port "the functionality of CoopAndreas" to the Criminal Russia mod. This is the only custom-content use I saw, and I did not read it or find its details [S].
- The project's Discord (about 27,000 members according to its README badge) is where custom-map reports would appear if any exist. I did not read it (needs an account).
- Issue #107 asks why not use MTA as the engine; the thread has no technical answer I could use here [P].

## 7. Other projects (comparison only)

SA:COOP by a different author (LibertyCity listing, uploaded 2026-10-19) is described as playing the whole story over the internet with one player hosting from a save. Kaizo's "2 Player Deluxe" and a newer mod that removes the limits of San Andreas's built-in two-player split-screen mode (PC Gamer) are local, not networked. MTA:SA is a separate multiplayer platform with its own client and server-scripted game modes, not a sync of the single-player game. I did not read SA:COOP's source or confirm its current state [S].

## Feasibility verdict

**Would likely work as is (all [I])**

- Two or more players moving, driving and shooting on a flat generated terrain, with one host and the rest receiving the host's pedestrians and vehicles: the sync is entity-based, not coordinate- or map-based, and relies on game classes our map still has.
- Weather, time, chat, player names and blips.
- Host and clients using the same ModLoader map folder and the same built files (build once, copy the folder; "share recipes" still holds because each person builds their own, but for co-op the two builds must be byte-identical, which our deterministic builds should give if inputs and versions match).
- Doing this on a LAN: direct IP and port, no internet service needed (the serial key, the one online step, is a one-time Discord request).

**Would likely break or need work (all [I] unless marked)**

1. **The script path.** Our `data\script\main.scm` is not loaded; Coop loads `CoopAndreas\main.scm` and `CoopAndreas\script.img`. We would have to ship our generated scm into `CoopAndreas\` (probably a build option) and also provide a `script.img`. A script.img with no mission scripts may be acceptable (our scm has "no streamed (external) scripts" [L]); this is untested.
2. **Script-created content is not synced** unless our scm calls `EnableSyncingThisScript` (a custom opcode that stock-opcode generators do not emit) and only whitelisted opcodes sync. Our scm creates the player, car generators, zone population types and pickups; pickups are explicitly not synced [P]. Our scm would need a Coop-aware variant, compiled with their opcode table, or a thin generator extension that emits `0x1D00..0x1DFF` ids (needs a read of the opcode ids in `sa_coop.json`).
3. **Pools and limits.** Their pool sizes assume the game's stock ped and vehicle limits plus 255; our dense maps and their 255 entities per server are not obviously compatible with a town that needs 140000 pointer nodes. The only overlap is our `RaiseLimits` check order; untested.
4. **Spawn, respawn, hospital and police restarts.** Network players are created at the Ganton point; respawn after death uses the script's restart points [L]. Check what remote players do on death (Coop disables parts of the wasted flow in `PlayerHooks.cpp`) on a map where Ganton is not on the ground.
5. **Wanted level, pickups and shops are not synced**, which matters for the sandbox feel but not for "walk and drive together".
6. **Stability.** Alpha. Host crash means everyone drops. Our own tests measure stability over frame rate (owner's preference in memory) and Coop's pools and relocated scan-code tables (`RelocateScanCodes`) are a deeper change to the exe than anything we do.
7. **Licence.** GPL-3.0, so it can only be a user-installed third-party mod; we cannot bundle or link it (project rule 4). The idea of "a Coop-aware script generator" only needs the opcode ids and does not import code, but the opcode database files in `sdk/Sanny Builder 4/` are GPL-covered data; copying them into our repo would be a licence question for the owner.
8. **The serial-key launcher** and crash reporter send data to a third party; the owner should know before recommending it.

## Smallest experiment

Goal: settle whether the free-roam sync works at all on a generated map, with no code written on our side.

1. Take a copy of the existing work copy (a new folder; never the main install and not `local/work-copy` itself). Install a CoopAndreas build from the Discord (client DLL, `eax.dll` proxy, `LaunchCoopAndreas.exe`, `CoopAndreas\main.scm`, `CoopAndreas\script.img`, `server.exe`) or build from source.
2. Install the Lock Haven map folder into that copy's ModLoader folder, plus our ASI. Remove CLEO 5 or confirm CLEO 4. No limit adjuster at first.
3. Run `server.exe`. Start two instances with the launcher flags `--coopd0` and `--coopd1` so they open side by side, both connecting to `127.0.0.1:6767`.
4. Observe first with CoopAndreas's own `main.scm` (stock script) to see whether the map's terrain and our plugin load at all: the stock script will try to create the player at stock coordinates, which is in the void. This is expected to fail.
5. Then replace `CoopAndreas\main.scm` with our generated `data\script\main.scm` (same bytes). Test: both players appear on the map; one walks, one drives; ambient peds and cars from the host appear on the client; weather and time agree; the client does not fall through the ground on join; host disconnect and re-assign.
6. Read `saearth-runtime.log` and `CoopAndreas` crash logs (the project writes its own) after each run.
7. Repeat once with the limit adjuster installed and once on a Lock Haven build with the plugin's raised limits off, to isolate the overlap in section 5.

Use the muted unattended launch only if the harness is extended; for this test, two windows by hand on the owner's machine are needed. A LAN test (two PCs) adds only network setup and is the second step.

## Effort tiers (rough, [I])

- **Tier 0, no code from us (a day):** the experiment above, plus a short "how to" document for users with a manual file copy of our scm into `CoopAndreas\`. Works only if the experiment shows free-roam sync survives.
- **Tier 1, small (about a week):** a build option that writes the script to `CoopAndreas\main.scm` plus a minimal `script.img` and a launch helper; a checker in preflight for CLEO 5 and for limit adjusters; docs. Still no Coop opcodes in the script.
- **Tier 2, medium (weeks):** our script generator emits Coop opcodes (`EnableSyncingThisScript`, `IsHost`) for the main thread and the pickup, shop and timer scripts so car generators, pickups and shops behave. Needs the opcode ids and a licence decision.
- **Tier 3, large (months and the owner's call):** extend Coop's sync ourselves (pickups, wanted level, shops, stats) or contribute upstream; per-map state sync of our recipe edits; maintain compatibility with a moving alpha.

## Open items and things not verified

- No build was made and no game run; everything about behaviour on our map is inference.
- The project's Discord, the CoopAndreas YouTube and any private notes were not read.
- The opcode ids in `sa_coop.json` and the whole of `COpCodeSync.cpp` (the table is long) were skimmed, not fully read.
- Whether the server enforces anything about the host's script (for example a script-name check) was not read.
- Whether ModLoader resolves `CoopAndreas\main.scm` from a map folder, and what the `0x53BC95`, `0x53BC9B`, `0x748CFB` redirects reverse, was not tested.
- Whether any user has run CoopAndreas on a non-stock map is unknown.

## Sources (accessed 2026-11-26)

- CoopAndreas repository and README: https://github.com/Tornamic/CoopAndreas (source read at commit `118bb37`, 2026-10-26; files cited above: `README.md`, `shared/config.h`, `client/src/CPatch.cpp`, `client/src/CCore.cpp`, `client/src/CCompatibilityChecker.cpp`, `client/src/CLaunchManager.cpp`, `client/src/COpCodeSync.cpp`, `client/src/Commands/CommandHooks.cpp`, `client/src/Commands/Commands/CCommandEnableSyncingThisScript.cpp`, `client/src/PacketHandlers/system.cpp`, `client/src/PacketHandlers/scripts.cpp`, `client/src/CEntryExitMarkerSync.cpp`, `client/src/Hooks/SaveLoadHooks.cpp`, `client/src/CStatsSync.cpp`, `launcher/src/main.cpp`, `scm/main.txt`, `PRIVACY.md`)
- Issues: https://github.com/Tornamic/CoopAndreas/issues/86 (precompiled releases), /87 (self-hosting, stability report), /81 (game process hook), /107 (MTA as engine), /26 and /21 (custom main.scm, closed titles only)
- LibertyCity listing, v0.3.0-alpha: https://libertycity.net/files/gta-san-andreas/230164-coopandreas.html
- SA:COOP listing (a different mod): https://libertycity.net/user/itsCavalier/files/gta-san-andreas/multiplayer/
- PC Gamer on Kaizo's two-player mod: https://www.pcgamer.com/games/grand-theft-auto/gta-5s-character-swapping-system-was-a-stroke-of-genius-that-was-supposed-to-feature-in-san-andreas-9-years-earlier-this-masterclass-mod-makes-that-dream-a-reality
- Our own files: `plugin/src/main.cpp` (`RaiseLimits`, `ApplyStreamingBudget`), `plugin/README.md`, `engine/src/saearth/scm/minimal.py`, `docs/decisions/0006-stock-exe-with-runtime-tools.md`
