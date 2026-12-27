# Spike 117: unattended test runs on a small remote desktop

Date: 2026-12-27. The test machine is used through a remote desktop session. With a
phone connected to the session the desktop was 1080x528, and from then on every
unattended run (`run_unattended.py`) ended at once: `RESULT: exited with code 0`, the
runtime log stopping at `game state 0`, the DXVK log `gta_sa_d3d9.log` stopping at
`Process set as DPI aware` (no device created). An hour earlier, on a 1920x1080
desktop, the same build ran.

**Status: fixed in the plugin's test mode, tested in game** on the smoke work copy
(Durango, the 1080x528 desktop, the remote desktop client in the background).

## What stopped the game: two things

### 1. No video mode the game accepts

The display offered one mode only. Read with `EnumDisplaySettings` (what DXVK's mode
list is built from): `0 : 1080x528x32`, nothing else.

`psSelectDevice` (0x746190, disassembled from the 1.0 US exe, gta-reversed as
documentation) chooses the mode like this:

- If the menu's mode list (`GetVideoModeList`, 0x745AF0) has an entry at the index
  remembered in `gta_sa.set` (`m_nDisplayVideoMode`, 0xBA6820), that mode is set
  (0x7462A1 to 0x7462BF). The list is as long as the display's mode count and holds
  only modes of at least 640x480 with a 4:3 or wide ratio. The test copy's
  `saearth-user\gta_sa.set` remembers index 46, from the 1920x1080 desktop: past the
  end of a list with a handful of entries.
- Otherwise it searches the modes for 800x600x32 exclusive (the loop at 0x746362;
  800, 600 and 32 are immediates moved into ebp, ebx and esi) and, finding none, calls
  MessageBoxA with "Cannot find 800x600x32 video mode" (0x7463C0) and returns 0, and the
  game quits.

Evidence, one run each, all muted through `run_unattended.py`:

| Run | Plugin change | Result |
|---|---|---|
| `night-desk-0` | none | exited with code 0 after 12 s, log ends at `game state 0` |
| `night-desk-diag` | the search looks for 1080x528 instead of 800x600; the remembered-index test left as it is | still exited with code 0 at once, no new DXVK lines |
| `night-desk-1` | both: the remembered-index test always goes to the search | DXVK created the device; the game reached the front end (state 7) |

What the two runs prove: the game failed in the remembered-index branch, not in the
800x600 search (with the search fixed alone nothing changed; with the branch skipped the
game started). How it failed there is inferred from the code and was not observed: the
read past the list's end found a non-zero word, the game tried to set mode 46, that
failed, and `psSelectDevice` returned 0 without a message box, which fits the run ending
at once instead of waiting on a dialog. With that branch skipped, the stock 800x600
search would have failed next (read from the code: the display has no such mode). So
the 800x600 minimum is real, but it was the second wall; the first was the stale
remembered index.

### 2. The start-up movies never end

`night-desk-1` then waited at game state 4 (the intro movie) until the timeout. A
`stall:` line added to the test mode showed why (`night-desk-3`): frame counter 0, the
game's window found and shown at 1080x528, not minimised, **foreground: none**. With the
remote desktop client in the background no window is in the foreground and the screen
cannot be read at all (`CopyFromScreen` fails with "The handle is invalid" even with the
game closed; the session itself is `Active`, not locked). The DirectShow movie never
plays to its end, and the state only moves on when it ends or a key is pressed.

## The fix (test mode only)

All in `plugin/src/main.cpp`, done only when `saearth-autostart` is next to the exe
(the runner's test mode), each after checking the exe's bytes:

- `FitTestRunToSmallDesktop`: only when the display offers no 800x600x32 mode and the
  desktop's current mode is at least 640x480x32: `je 0x746362` at 0x7462AB becomes
  `jmp 0x746362` (`E9 B2 00 00 00 90`), and the search's immediates at 0x746363 and
  0x746368 become the desktop's own width and height. The game runs full screen in the
  mode the desktop already has, so the display mode does not change. On a desktop with
  an 800x600 mode, nothing is written (the log says "stock mode choice").
- `SkipStartMovies`: the exe's flag at 0xC920CC (gta-reversed's `Windowed`) is set to 1.
  It has exactly three references in the 1.0 US exe: LOGO skips `Logo.mpg` while it is
  set (0x748AF2), PLAYING_LOGO/PLAYING_INTRO leave at once while it is set (0x748B1C),
  and the exe sets it itself when it loses focus during start-up full screen (0x748178).
  So it skips the two movies and nothing else.
- `LogStall`: while not in game, a `stall:` line every 20 s with the game state,
  frame counter, window state, foreground and menu flag.

A player's game (no autostart file) runs none of this.

## Result

`night-desk-4` (`durango-boot.shots.txt`): `RESULT: shots done`; states 0, 3, 5, 7, 8, 9;
`audio muted`; the picture `boot.png` shows CJ on the street in Durango with the HUD,
59 fps in the scripts line. Pictures were half the back buffer then: **540x264** at
1080x528 (since the disconnected-session work, full size under 1280 wide). The runner
killed the game after `shots done`, as it always does, and put the settings file back.

The shot list's third line, `over_n 0 -400 ground+120 0 300 ground 1500`, gives no
picture: the same happened in the run on the 1920x1080 desktop (`night-durango0`), so it
is the shot line (camera lines take numbers, not `ground+N`), not this change.

## Later the same night: the session disconnected

At about 01:30 the remote desktop session went from `Active` to `Disc` (the phone left).
The desktop of a disconnected session is 640x480 with the usual list of modes, 800x600
among them, so the mode patch rightly wrote nothing. But the session then has no audio
device: the plugin logged `could not set the audio mute state`, and the game stopped at
game state 0 behind the stock message box "Grand Theft Auto SA cannot find Audio card
installed" (runs `night-desk-5` and `night-desk-6`; the `stall:` line now gives the
window's title and a message box's text, which is how this was read). In the exe,
psInitialize shows that box when `CheckDirectSound` (0x745840) fails and returns FALSE,
and the game quits once it is closed; past that check `CAudioEngine::Initialise` would
fail too and `CGame::InitialiseEssentialsAfterRW` would quit the game (gta-reversed).
That is the first of three walls in a disconnected session; the section below takes
all three down.

## A disconnected session: three walls, all in test mode

**Status: fixed in the plugin's test mode, tested in game** in the disconnected session
(no audio device, no monitor on the GPU, a 640x480 desktop), on Durango and Lock Haven.

### 1. No audio device

The exe creates DirectSound twice, both through imports (addresses read from the 1.0 US
exe, names from gta-reversed):

- `CheckDirectSound` (0x745840) calls `DirectSoundCreate8`, dsound.dll ordinal 11, a
  delay-loaded import: `call 0x81803B` at 0x74585A, the thunk `jmp [0x8E3ECC]`, the
  slot holding the delay-load stub 0x818020 until the first call. On failure psInitialize
  shows "cannot find Audio card installed" and quits.
- `CAEAudioHardware::Initialise` (0x4D9930) calls `EAXDirectSoundCreate8` from eax.dll
  (`call [0x85801C]` at 0x4D99F0, eax.dll export ordinal 6). On failure
  `CAudioEngine::Initialise` and `CGame::InitialiseEssentialsAfterRW` fail and the game
  quits.

The fix (`plugin/src/nullsound.cpp`): in test mode the two slots point at the plugin's
own functions, after checking the call sites, the thunk and the slot values. Each calls
the real function first and returns its device whenever there is one, so on a machine
with sound nothing changes. Only when the real call fails does it return a silent
DirectSound device written for this: buffers keep their data; a playing buffer's play
cursor moves with real time at the buffer's frequency, wrapping when looped and stopping
at the end when not; status, volume, pan, frequency and the 3D settings read back what
was set; the listener on the primary buffer is a no-op; effects (`SetFX`, the bass EQ)
and EAX property sets are reported missing, and no hardware 3D buffers are offered (the
game then takes its software path, 48 channels). Skipping the audio engine instead was
rejected on reading the code: almost every game system calls into it, and its channels
and stream thread call the device directly.

### 2. No Direct3D adapter

With sound past, the game still quit at once at state 0. A log line at process exit
showed `GnumSubSystems` (0xC920F0) = 0: RenderWare found no subsystem, so
`psSelectDevice` returned at its first test (je at 0x7461B6). DXVK's d3d9 makes one
adapter per display attached to the GPU by default; in a disconnected session the only
display belongs to the remote display driver (Windows still counts one monitor), so
DXVK reported none. DXVK reads extra settings from the `DXVK_CONFIG` environment
variable when Direct3D is created (a delay-loaded import, long after the plugin loads):
in test mode, and only when the session is disconnected (`WTSQuerySessionInformation`,
`WTSConnectState`), the plugin sets `d3d9.enumerateByDisplays = False` for the game's
process: one adapter per GPU. A connected session keeps DXVK's default. Tried first with
the setting only when Windows counts no monitor: it counts one here, so that test was
replaced by the session state.

### 3. The remembered video mode, again

Next: "the remembered mode 46 is not among the display's 37 modes". This confirms the
read past the list's end inferred above (here the list had 37 entries). The fix for the
small desktop only applied when no 800x600 mode exists; this desktop has one. Now, in
test mode, the call to `GetVideoModeList` at 0x74629C goes through the plugin, which
asks the game for its mode count (`RwEngineGetNumVideoModes`, 0x7F2CC0, the function
the stock search calls) and, if the remembered index is not below it, sets it to 0. The
stock code reads 0 as "none remembered" (`test ecx,ecx` at 0x7462B1) and chooses as on
a first start. The game came up at 640x480, the desktop's size.

Test-mode pictures are now saved full size when the screen is under 1280 wide (they
were always half size): 640x480 here, 1080x528 on the phone-sized desktop. The report
key's pictures in a player's game stay half size.

### Runs (all muted by having no device, through `run_unattended.py`)

| Run | Map | What | Result |
|---|---|---|---|
| `night-desk-7`, `-8` | Durango | sound stand-in, slot check | the delay-load stub is 0x818020, not 0x818041 (that one belongs to the DirectDraw import); the check refused, nothing written |
| `night-desk-9` to `-12` | Durango | sound stand-in on | past the audio box; quit at state 0 with no subsystem |
| `night-desk-13` | Durango | DXVK setting only with no monitor | Windows counts one monitor; not applied; same quit |
| `night-desk-14` | Durango | DXVK setting on | `shots done`, state 9, picture |
| `night-nosound-2` | Durango | `nosound-durango.shots.txt` | state 9; boot picture; 46 s as a passenger in a car driven along the roads to the target (about 40 km/h, ARRIVED); a Landstalker of our own pushed 5 s; walked into the safe house: `area=11`, hud zone "Safe House", picture of the bedroom; `shots done`, no FAULT |
| `night-nosound-lh1` | Lock Haven (rebuilt, new story) | `nosound-lockhaven.shots.txt` | the same: state 9, 75 s in the car (595 m short of the target when the time was up), own car, safe house `area=11`; `shots done`, no FAULT |

| `night-nosound-3` | Durango | the final build (DXVK setting by session state, pictures gated); `nosound-durango.shots.txt` rewritten: `traffic 0`, `vehicle 400`, `drive` at 7 m/s along the road the AI car took in `night-nosound-2` | `display (test mode): disconnected session`; state 9; 66 s at the wheel, 451 m to `arrived` in Downtown Durango; the safe house `area=11`; pictures of the car on the street and the bedroom, 640x480; `shots done`, no FAULT |

All runs logged `0 real device(s), 2 silent stand-in device(s)` (the check and the
game's own device) and `could not set the audio mute state` instead of `audio muted`:
with no device there is nothing to mute, and nothing can be heard. In Lock Haven the AI
car stood about 30 s at the start (its bumper shows it hit something) before driving
about 45 s. The runner kills the game after `shots done`, as always, so the silent
device's teardown (`CAEAudioHardware::Terminate`, the buffers' release) never runs.
Not yet run since this work: a test in a connected session. There the DXVK setting is
not applied, and the video-mode check and the sound wrapper act as stock when nothing
is wrong; one connected run should confirm it.

What runs with the silent device but cannot be checked in this mode: anything heard.
Engine, radio, speech, cutscene and mission audio play their course in silence. Read
from the code, not tested: mission audio loads through the game's MP3 bank loader (files
on disk), so `LOAD_MISSION_AUDIO` and `HAS_MISSION_AUDIO_LOADED` do not depend on the
device; a loaded line "finishes" when its buffer's play cursor reaches the end, which the
stand-in reproduces in real time. Not run: a scripted mission with dialogue, a cutscene,
user tracks (no device: the user track player is not used here). The bass EQ is never on
with this device.

## Not covered

- A normal desktop was not available to test on tonight. There the mode patch writes
  nothing (an 800x600 mode is offered), but the movie skip applies to every test run,
  so the states go 0, 3, 5, 7 instead of 0 to 7. One run on a 1920x1080 desktop should
  confirm it.
- A desktop under 640x480 (a phone in portrait): the plugin writes nothing there and
  logs that the game will likely not start; untested. A windowed run would be the route
  there; not tried.
- The menu's own mode list (`GetVideoModeList`) leaves out modes whose height/width is
  not 4:3, 5:4, 5:3, 16:10 or 16:9 (gta-reversed, `IsFullScreenRatio`,
  `IsWideScreenRatio`); 1080x528 is 0.49, so on this desktop the list is empty. Opening
  the Display Setup page (a `menukeys` test) would then walk or read an empty list and
  likely hang or crash. No shot list of tonight's uses `menukeys`; not tried.
- The test copy's `gta_sa.set` still remembers mode 46. On a desktop whose list is long
  enough it is used as before; the check only drops an index past the list's end.
