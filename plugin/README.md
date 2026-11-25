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
- applies per-map train settings from `saearth-map.ini` (freight-only random trains,
  a speed cap; below) and, in test mode, logs every track and train;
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

## Level-crossing arms

The crossing arm (`traincross2`) has no `object.dat` entry, so the game gives it the
default object data, whose uproot limit is 0: the first car that touches the arm while
it swings knocks it loose, and the loose arm drops through the map. The plugin marks
every `traincross1` and `traincross2` object as not moved by collisions (the game's
"disable collision force" flag), so a car meets a fixed arm; the arm still swings, as
the game sets its matrix directly (docs/spikes/19-hillside-roads.md). It logs the
count of arms and poles held fixed when it changes.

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
    zline <name> <x0> <y0> <x1> <y1> <step>
                                    vertical line tests (buildings only, as vscan) every
                                    step metres along the segment; logs the height and
                                    the vertical part of the face normal of every hit
                                    (road cross-sections and profiles as the game's
                                    collision has them). Teleport there first (hold), so
                                    the collision is loaded
    drive <name> <m/s> <x0> <y0> <x1> <y1> ...
                                    steer the player's vehicle through the points at that
                                    speed (the speed vector and the yaw rate are set each
                                    frame; roll and pitch are the physics' own), logging
                                    every 0.25 s the position, ground, roll, pitch,
                                    vertical speed and wheels touching the ground; picture
                                    at the end. Ends on arrival or after twice the time
                                    the route needs plus 8 s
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
    trainwait <name> <x> <y> <z|ground|ground+N> <seconds> <pictures> <every_ms>
                                    teleport there (held still), fixed camera 2.5 m above
                                    the player; wait up to seconds for a train; while a
                                    carriage is within 400 m the camera looks at the
                                    nearest one, and once one is within 160 m a picture
                                    <name>_NN is taken every every_ms, up to pictures
                                    (<name>_none if nothing came)
    trainmake <set> <x> <y> <z> <clockwise 0|1>
                                    load the models of train set <set> (0..15, the
                                    game's table) and create a mission train at the
                                    track node nearest x y z (script 06D8); later train
                                    commands act on it
    trainspeed <speed>              script SET_TRAIN_SPEED and SET_TRAIN_CRUISE_SPEED
                                    (m/s) on the player's train, else the made one, else
                                    the nearest within 300 m
    trainride                       warp the player into that train (script 036A); if
                                    the player is not in it after 1.5 s, stand them on
                                    top of the carriage
    traindrive <name> <m/s> <seconds>
                                    hold the train's speed (every carriage) at that many
                                    metres per second, log the train every 0.5 s; picture
                                    at the end
    xing <name> <x> <y> <z> <lookx> <looky> <lookz> <seconds> <pictures> <stand_m>
                                    fixed camera at x y z looking at a level crossing at
                                    lookx looky; every second log the barrier objects
                                    (1373, 1374) within 40 m with their forward and up z
                                    (the arm turns the object), the nearest train and
                                    every car within 40 m (speed, whether
                                    ShouldCarStopForBridge says stop, within stand_m of
                                    the crossing point); a picture every 2 s while a
                                    carriage is within 150 m, up to pictures

Status lines carry `wanted=`, `zone=`, `zonekey=`, `zonename=`, `hudzone=`, `level=`, `playerstate=` (0 playing, 1 wasted,
2 busted) and the game clock. The per-shot `state` line gained a trailing `wanted=`.

## Trains

In test mode (autostart) the plugin logs, at game init and once in game, each of the
four tracks (`tracks ...: track N nodes .. first (..) last (..) total .. m`, or "not
loaded") and the eight random train sets, and then every train:

    train new: models=537+569+569 front=1 track=0 node=12 rail=170.4 speed=0.2800
      cruise=14 status=.. mission=0 stopped=0 stops=1 derailed=0 clockwise=1
      pos=(x, y, z) heading=.. cam_dist=.. track_z=.. ground_z=.. wheels_minus_track=..
      matrix=ok driver=1
    train t=12 measured=13.9 m/s models=...        once a second per train
    train gone after 61.2 s, last at (..), camera 224 m away (2-D)

`speed` is the game's `m_fTrainSpeed` (metres per 1/50 s step, so x 50 = m/s);
`cruise` is the cruise speed byte (m/s); `measured` is from the first carriage's
movement; `track_z` the node height interpolated under it; `wheels_minus_track` the
bottom of its collision box minus `track_z`; `stopped` the stopped-at-station flag;
`derailed` the not-on-rails flag; `matrix` NAN if the carriage's matrix is not finite;
`driver` 0 none, 1 a ped, 2 the player.

The game's random train generator is logged too, whenever its state changes:

    train generator: status=1 track=0 config=2 node=945 dir=1 disabled=0 camera=(..) t=..

(status 0: drawing a random node about once a second; 1: a node near the camera was
picked and the set's models are being loaded; then the train is made.)

**Generator stall fix (every launch).** On the full Lock Haven map the generator
picked a node, asked for the set's models once and then waited for good: the streamer
kept throwing the models out again, and no train came for 20 minutes
(`docs/spikes/17-railway.md`). When the generator has waited 3 s the plugin asks for
the set's models again as GAME_REQUIRED, so they stay loaded (`train generator: waited
3.0 s for set 2, asked again for 2 models`); the train then comes within seconds.

### Per-map settings: saearth-map.ini

A file `saearth-map.ini` next to `gta_sa.exe` (the build writes one per map; the work
copy tools put it there) sets runtime options for the map. With no file, or a key
missing, the game is stock.

    [trains]
    freight_only=1      the five Brown Streak sets of the random train rotation become
                        freight sets (engine 537 with 2 to 4 flat cars 569); 0 = stock
    boxcars=1           with freight_only: box cars (590) mixed into those sets
    max_speed_mps=12    random trains held at or under this many m/s (cruise speed and
                        current speed); 0 = stock (15 to 44 m/s, drawn per train)

The set table is patched once when the plugin loads (before the game reads it); the
cap applies every frame to random trains only (not mission trains, not the player's).
To turn either off, set it to 0 or delete the file. Seen in game
(`docs/spikes/17-railway.md`): with `freight_only=1 boxcars=1 max_speed_mps=12` every
random train was freight, box cars included, and ran at 12.2 m/s measured.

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
