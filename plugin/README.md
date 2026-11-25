# Runtime plugin

A C++ ASI plugin loaded into the game. It will later read a map's runtime JSON
(backdrop, boundary rules, mission deck). Today it:

- writes `saearth-runtime.log` next to the game executable, with the faulting address
  and a rough call trail when the game crashes;
- sets the "plant friendly" flag on our terrain models so the game scatters grass;
- raises the streaming memory and keeps the long-range stand-ins loaded (below);
- provides the play-testing aids below (teleport and report keys);
- sets the "ignore the parked-car population limit" flag on every car generator (a
  guard for generators made by the map's script);
- runs the unattended test mode when the marker file `saearth-autostart` is present.

Windows only: the game is a 32-bit Windows program, so the plugin is built with MSVC
for x86. On Linux the build task reports that it was skipped.

## Requirements

- Visual Studio 2022 or 2026 (Community or Build Tools) with the "Desktop development
  with C++" workload, which includes the x86 compiler and a Windows SDK.
- plugin-sdk (zlib licence), checked out to `local/tools/plugin-sdk`:

      git clone https://github.com/DK22Pac/plugin-sdk.git local/tools/plugin-sdk

  To use a checkout elsewhere, set `PLUGIN_SDK_DIR`.

## Build

    python tools/dev.py plugin              # -> plugin/build/saearth.asi
    python tools/dev.py plugin --install    # build and copy into the work copy
    python tools/dev.py plugin --clean

The first build also builds plugin-sdk's own static library (`output/lib/Plugin.lib`
inside the SDK folder) using the premake5 that ships with the SDK and MSBuild. That
takes a few minutes and is skipped afterwards.

`build.py` then compiles `src/*.cpp` with `cl` directly: C++ latest, static runtime
(`/MT`, as the SDK library uses), x86. `src/sdk_defines.h` is force-included and holds
the definitions the SDK expects for a San Andreas 1.0 US plugin.

## Play-testing aids (attended launches)

Off unless you use them: with no places file and no key pressed, a normal launch
behaves as before (and still unmutes the game).

| Key (default) | Does |
|---|---|
| F7 | next place in `saearth-places.txt` |
| F6 | previous place |
| F8 | report: a line in `saearth-reports.txt` and a picture `saearth-reports/report-NNNN.bmp` |
| F9 | what is ahead: a report (as F8) plus the game's own collision line test straight ahead |

As far as known F6 to F8 are not bound by the default PC controls, and stock cheats
are typed letters; this was not checked against the game's control settings. Numpad
keys are avoided on purpose: Num 2/4/6/8 are the stock "special control" keys in
vehicles. If your own bindings use one of these keys, change it in either place below
(the ini wins). The keys have so far only been exercised through the unattended test
commands, which call the same functions; nobody has pressed them yet.

    keys previous=F6 next=F7 report=F8 ahead=F9     a line in saearth-places.txt

    [keys]                                 saearth-keys.ini next to gta_sa.exe
    previous=F6
    next=F7
    report=F8
    ahead=F9

Key names: `F1`..`F24`, `NUMPAD0`..`NUMPAD9`, a letter or digit, `HOME`, `END`,
`INSERT`, `DELETE`, `PAGEUP`, `PAGEDOWN`, a hex virtual-key code such as `0x75`, or
`none` to switch a key off. The keys only act in game, with the game window in front
and the menu closed.

**Places file.** `saearth-places.txt` next to `gta_sa.exe`, one place per line:

    name x y z [heading]

`z` is a number (game metres) or `ground` / `ground+N`: the plugin looks for the
ground there and puts the player N metres above it (0.3 m for plain `ground`).
`heading` is in degrees, 0 facing north, 90 facing west. Lines starting with `#` are
comments. A teleport holds the player (or the vehicle the player is in, which comes
along) still at the target, requests the area's collision and loads the scene, waits
until a surface is found below (up to 120 frames), then puts the player just above it
and the camera behind. The place name shows near the bottom of the screen for 3 s
(names are reduced to plain characters). A numeric `z` below the surface found there
is raised onto it. If no surface is found the player is put at 300 m and the name
shows "(no ground found)".

`tools/spikes/realterrain.py` writes a places file into the built spike folder and
`workcopy spike` puts it next to the exe (installing a spike replaces the file, so
keep your own places in a copy).

**Reports.** Each press appends one line, numbered on from the last report in the
file:

    report 3 game=14:05 last_place=downtown player=(x, y, z) heading=.. health=..
    pedstate=.. playerstate=.. logic=.. vehicle=<model or -1> wanted=<stars> zone=<info
    zone> level=<0 country, 1 LS, 2 SF, 3 LV> stat181=.. clock=.. timer=<game ms>
    camera=(x, y, z) look=(dx, dy, dz) picture=saearth-reports
eport-0003.bmp
    wall=<local date and time>

(one line in the file). The picture is the last frame shown before the key press, so
the on-screen confirmation is not in it. Collect them with

**What is ahead (F9).** Use it when you hit something you cannot see. It writes the
same report as F8, then casts the game's collision line test from the player's (or the
vehicle's) position over the ground, straight ahead and 15 degrees either side, at
0.4, 1 and 2 m up, 30 m long, ignoring the player's own vehicle. The first steep hit
(steeper than 45 degrees) straight ahead at 1 m goes into the reports file on the line
after the report:

    ahead 12 heading=-90 first steep hit at 0.72 m point=(x, y, z) normal=(1.00, 0.00, 0.00)
    surface=0 building model=18998 key=153D9EFD pos=(..) drawn=1 visible=1 collides=1 area=0
    ipl=0 lod=19574 draw=299 big=0 colbox=(..) spheres=0 boxes=0 faces=1993

and the screen shows for example "Report 12: building model 18998 0.7 m ahead" (or
"nothing ahead"). Every hit of every line is in `saearth-runtime.log`. The game keeps
only a hash of model names (`key`), so the line names the model id: ids 18631 and up
are the map's own (`data/maps/saearth/terrain.ide` in the map folder; `sae_tNNN` is
terrain tile NNN), lower ids are stock models. `drawn` says whether the entity has a
model loaded for drawing now; `area` 0 is the outside world.

    python tools/dev.py workcopy reports            copy to local/reports/<n>/, print them
    python tools/dev.py workcopy reports --clear    the same, then remove them from the work copy

## Unattended test mode

With `saearth-autostart` next to the exe the plugin accepts the device dialog, starts
a new game with no input and mutes the game. With `saearth-shots.txt` it then works
through the list, one line at a time (`tools/spikes/run_unattended.py` writes both
files and collects pictures and the log in `local/shots/<label>/`):

    name x y z lookx looky lookz [wait_ms]   fixed camera at x y z looking at the point; picture
    probe name x y z                         drop the player there, log where they ended up

Command lines (they skip the camera set-up: no fixed camera, no forced 12:00, the
player is not frozen):

    place <name|number|all>         teleport as the keys do (all: every place); picture place_<name>
    hold <name> <x> <y> <z> <s> [freeze]
                                    teleport there (z may be ground / ground+N), log the
                                    status every second for s seconds; freeze holds the
                                    player or vehicle still; picture at the end
    kill <name> <s>                 health 0, log every second (and each player-state change)
    arrest <name> <s>               put the player in the arrested ped state, log the same
    vehicle <model>                 create that vehicle at the player and put them in it
    leave                           take the player out of the vehicle
    stat <id> <value>               set an integer stat (for example 181)
    wanted <level>                  set the wanted level
    report                          what the report key does
    wait <ms>                       let game time pass
    hud <0|1>                       radar and HUD (area names) off or on
    cars <name> <radius> [x y]      log the vehicles near the player (or x y) and the generators
    gens                            every car generator in range spawns now (as after a respawn)
    newgame                         a second new game, as the menu starts one; then log generators
    zonescan <step>                 the zone and name the game reports every step metres
    rays <name> <x> <y> <z|ground|ground+N> <heading> <length> [spread step]
                                    teleport there (held still), wait 1.5 s, then cast the
                                    game's line test (buildings, vehicles, objects, dummies;
                                    not peds) from z (or the ground) + 0.4, 1 and 2 m at
                                    headings heading-spread..heading+spread every step
                                    degrees (default 60 and 15) and the four axis
                                    directions; logs every hit along each line (model,
                                    normal, drawn, LOD, draw distance, collision box);
                                    picture <name>.bmp
    near <name> <x> <y> <z|ground|ground+N> <radius>
                                    teleport there, then log every entity whose collision
                                    box meets the cube of that radius around the point
    vscan <name> <x0> <y0> <x1> <y1> <step>
                                    vertical line tests (buildings only, z 1500 down to
                                    -100) every step metres along the segment; logs each
                                    miss and a summary line with the count
    ahead <name> <x> <y> <z|ground|ground+N> <heading>
                                    teleport there facing heading (in the vehicle, if the
                                    player is in one), then do what the ahead key (F9) does
    push <name> <heading> <m/s> <seconds>
                                    drive (in a vehicle) or walk the player along a heading
                                    at that speed; logs position and ground every 0.5 s and
                                    player-state changes (map edge tests). Works for
                                    vehicles; a player on foot does not move (the walk
                                    animation overrides the speed)
    sweep <name> <x0> <y0> <z0> <x1> <y1> <z1> <seconds> <every_ms> <first_id> <tiles>
                                    a fixed camera flown in a straight line over the
                                    given seconds, looking ahead and down (8 degrees),
                                    the player carried along beneath it; a negative z0
                                    follows the ground at -z0 metres. A picture
                                    <name>_NN every every_ms of game time, each logged
                                    with the map's tiles and stand-ins (model ids from
                                    first_id, tiles of each) loaded and fading in, and
                                    the streaming memory; at the end the frame rate
                                    over wall-clock time (pictures included)
    pausemap <name> [reveal]        open the pause menu on the map page and save a
                                    picture of it, then close the menu (gives up after
                                    20 s wall clock; the menu did not always open in
                                    unattended runs); reveal marks every map area
                                    explored first

Status lines carry `wanted=`, `zone=`, `zonekey=`, `zonename=`, `hudzone=`, `level=`, `playerstate=` (0 playing, 1 wasted,
2 busted) and the game clock. The per-shot `state` line gained a trailing `wanted=`.

## Streaming memory and stand-ins

At game init the plugin raises the streaming memory from the stock 50 MB to 256 MB
(as limit adjusters do), and from 30 frames into a game, then every 300 frames, asks
for every long-range model (an atomic with draw distance above 300 whose file is in an
archive) that is not yet marked GAME_REQUIRED, so the streamer loads it once and never
throws it out (a restart clears the mark without passing game init; the periodic check
puts it back). Without this, a textured map fills
the 50 MB, the streamer removes stand-ins, and each one that is needed again streams
back in and fades in from transparent: hills see-through for a moment
(`docs/spikes/16-textures-and-radar.md`). A file `saearth-stock-streaming` next to the
exe switches both off for comparisons. The pool log line `txd ... streaming memory`
shows the texture dictionary store and streaming use.

## Try it

    python tools/dev.py plugin --install
    python tools/dev.py workcopy launch

Then read `saearth-runtime.log` in the work copy. The work copy needs an ASI loader
(see `docs/dev-setup.md`). `workcopy launch` plays sound: for unattended runs use
`tools/spikes/run_unattended.py` or `tools/spikes/shoot.sh`.

## Notes

- The plugin targets the 1.0 US executable only, like the rest of the project.
- CLEO 5 SDK integration (custom script commands) comes later.
- The arrest fallback calls `CPlayerInfo::ArrestPlayer` at 0x56E5D0, an address taken
  from gta-reversed, not from plugin-sdk.
- Never copy the built `.asi` into the main game install; only into the work copy.
