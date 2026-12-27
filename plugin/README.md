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
- writes the map's own weather sequence (`[weather] list=` in `saearth-map.ini`, 64
  weather types) into all five of the game's weather lists, after checking they hold
  the stock bytes; a forced weather (the test mode's sunny shots) still wins
  (`src/mapgame.cpp`, `docs/spikes/32-weather-and-safe-houses.md`);
- with a map active, points the game's save files at
  `saearth-saves/<map>/<build>/GTASAsf<n>.b` beside the exe (`[saves]` in
  `saearth-map.ini`), so saves of our maps never touch or show the owner's own saves
  and a rebuilt map never loads an older build's saves; while that holds it marks a
  script global so the map's script may offer its save points, and it says once per
  build (a marker file in the build's save folder) when older builds of the map left
  saves behind. `SetSaveDirectory` is replaced too, so the start-up menu's Load Game
  lists the build's saves;
- with a map active, makes `saearth-user` beside the exe the game's whole user-files
  folder (settings `gta_sa.set`, gallery, user tracks) by answering the exe's
  `InitUserDirectories` (0x744FB0) itself: its three callers (0x538860, 0x619075,
  0x747470) are pointed at the plugin's function and its entry gets a jump there,
  after checking that each caller is the exe's own call and the entry is the 1.0 US
  one or SilentPatch's jump (taken back once every ASI has loaded), so the owner's
  `Documents\GTA San Andreas User Files` is neither read nor written; if any of it is
  not in place the save marker is never written
  (`docs/spikes/37-user-folder-and-saving.md`, `docs/spikes/53-silentpatch-and-saving.md`);
- with a map active, leaves a car that sticks out of a hide-out garage parked when the
  hide-out closes, instead of the stock rule that deletes it (`[garages]` below);
- guards the map edge (`[edge]` in `saearth-map.ini`, `src/mapedge.cpp`,
  `docs/spikes/34-map-edges-and-water-exits.md`): outside the playable box plus a
  margin (or a wider one past a side left open to the stock ocean), or below the
  map's floor, the player goes back to the last place they stood safely inside, in the
  same vehicle, with a short help message; an aircraft is turned round inside the box
  instead, keeping its height and speed. Not in interiors, trains, cutscenes, while
  wasted or busted, or while the test harness moves the player; a file
  `saearth-noedge` beside the exe turns it off (edge tests of the harness);
- with a map active, keeps the stock enemy attack on a held zone from crashing the
  game: the defending group's routine (0x4453D0, called at 0x446CA1) reads three car
  nodes near the attack point without checking them, and the stock point is the
  zone box's centre at height 10, which on our maps can be far above or below the
  ground or away from roads (the fault at 0x004458C4). The call is pointed at a guard
  (after checking it is the exe's own) that puts the point on the ground, else on
  the nearest car node, and lets the stock routine run only once the three nodes are
  there (`src/gangwars.cpp`, `docs/spikes/69-missions-that-cannot-break.md`);
- with a map whose `saearth-map.ini` says `[traffic] mirror_lanes=1` (prototype, PLAN
  BL-9b), keeps traffic on the left of each path line (`src/lanes.cpp`,
  `docs/research/left-hand-traffic.md`): the 26 reads of the lane width (0x858C50) in
  the car-control code and the 6 reads of the BMX nudge (0x859010) are pointed at
  negated copies, the one call of `FindPathDirection` (0x42E0C9) goes through a
  wrapper that swaps the two turn codes, and cars make way for a siren to the left
  (`CCarAI::MakeWayForCarWithSiren` turns "swerve right, then stop" into a wait and
  lets "swerve left, then stop" through: one operand at 0x41D9A3;
  `docs/spikes/95-lane-mirror-remaining-tests.md`); every instruction is checked first
  and nothing changes unless all are the stock ones, re-checked at game init (the test
  command `lanes <name>` logs the state);
- runs the unattended test mode when the marker file `saearth-autostart` is present.
  In that mode it also lets a run start on a small or disconnected remote desktop
  (start-up movies skipped, a remembered video mode the display lacks dropped, the
  desktop's own mode when there is no 800x600, one DXVK adapter per GPU in a
  disconnected session, and a silent stand-in DirectSound device, `src/nullsound.cpp`,
  when the system has none;
  `docs/spikes/117-remote-desktop-test-runs.md`).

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
    carat <name> <x> <y> <z> <heading>
                                    test only: put the vehicle the player is in at that
                                    point, facing heading, at rest (garage tests)
    tofire <name> <dist>            test only: log every active fire; put the vehicle the
                                    player is in dist m from the nearest script fire,
                                    facing it (firefighter tests, docs/spikes/53 and 56)
    blips <name> <r>                test only: log every radar blip within r m (index,
                                    type 1 car / 2 char / 4 coord / 5 contact, sprite,
                                    colour, place; a dead ped says so)
    toblip <name> <dist> [any|car|char|coord]
                                    test only: put the player's vehicle dist m from the
                                    nearest car, char or plain coord blip (sprite 0: a
                                    job's target, not a map icon), facing it, on the
                                    ground found 3 m above the target; dist 0 puts it on
                                    the blip (drop-offs) (docs/spikes/61)
    killblip <name> <r>             test only: a pistol hit from the player (a damage
                                    event, so the kill is the player's) on every blipped
                                    ped and everyone in a blipped car within r m
    killblip <name> <r> red         the same, only red-blipped peds and cars (enemies)
    setglobal <offset> <int>        test only: write a script global (byte offset)
    peds <name> <x> <y> <r>         log every ped within r m of the point: model, ped
                                    type, created by, health, attack-wave flag
    killgang <name> <r>             test only: a pistol hit from the player on every gang
                                    member (ped types 7 to 16) and attack-wave ped
    gwstate <name> [x y]            log the gang war state, the zone (at the point or the
                                    player) with its gang strengths, the guard's counts
                                    and the last mission passed (the next save's name)
    gwnodes <name> <x> <y>          the three car nodes an enemy attack's defending group
                                    asks for there, at height 10 and on the ground
    gwforce <name> <x> <y>          test only: an enemy attack on the zone at the point,
                                    as the stock attack sets it up (docs/spikes/69)
    gwattack <name>                 test only: wars on, the next enemy attack now
    gwguard <0|1>                   test only: the gang-war guard acts or not
    holdattack <name> <dist> <s>    as hold, dist m east of the attack point
    lanes <name>                    whether the lanes are mirrored (BL-9b) and the turn
                                    choices seen and swapped so far; then what the
                                    test mode counted since the start, reading only:
                                    each turn a cruising traffic car was given at a
                                    junction, by the lanes of its road, its lane, the
                                    exits open and the exit taken (the game's turn codes:
                                    4 is a left turn on the map, 2 a right turn), and
                                    each swerve for a siren (actions 20 and 21) with the
                                    side of the siren car it began on and how far the
                                    car moved to the side
    siren <0|1>                     test only: the siren of the vehicle the player is in
    traffic <multiplier>            test only: the game's car density (script 01EB; 0:
                                    no new traffic)
    racer <name> <0|1> <heading> <speed> <x> <y> <z> <seconds>
                                    test only: a car (model 560) with a driver at the
                                    player, the player beside the driver; the driver is
                                    sent to x y z along the roads (0: script 00A7, the
                                    plain kind; 1: script 0704, the racing kind) at
                                    that cruise speed; logs the car every 0.5 s (place,
                                    heading, speed, lane, mission, metres to go) until
                                    it is within 20 m or the seconds are up
    loadblip <name> <r>             test only: the nearest blipped ped on foot within r m
                                    gets into the player's vehicle as a passenger
    extinguish <name> <r>           test only: log the fires and put out every fire
                                    within r m of the player
    release                         the vehicle the player is in stops being a mission car
                                    (MARK_CAR_AS_NO_LONGER_NEEDED): streamed out and stored
                                    in garages like any car
    stat <id> <value>               set an integer stat (for example 181)
    wanted <level>                  set the wanted level
    report                          what the report key does
    wait <ms>                       let game time pass
    hud <0|1>                       radar and HUD (area names) off or on
    clock <hour>                    the hour of day camera shots force from now on
                                    (default 12; 22 for night views)
    cars <name> <radius> [x y]      log the vehicles near the player (or x y) and the generators
                                    (per vehicle: model/created by/distance/heading/
                                    height above the point@x,y/speed in km/h/#pool
                                    slot/L lane of its autopilot, 0 next to the path
                                    line; within half a link of a node this is already
                                    the lane on the next link/A temporary action (1
                                    wait, 19 head-on collision, 20 and 21 the siren
                                    swerves)/M mission (1 cruise)/S entity status/D
                                    1 with a driver)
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
                                    the route needs plus 8 s. A collision cannot slow the
                                    car, so keep the route in its lane and clear of walls:
                                    driven into oncoming traffic or a parapet it is
                                    crushed and blows up (docs/spikes/81)
    ahead <name> <x> <y> <z|ground|ground+N> <heading>
                                    teleport there facing heading (in the vehicle, if the
                                    player is in one), then do what the ahead key (F9) does
    push <name> <heading> <m/s> <seconds>
                                    drive (in a vehicle) or walk the player along a heading
                                    at that speed; logs position and ground every 0.5 s and
                                    player-state changes (map edge tests). Works for
                                    vehicles; a player on foot does not move (the walk
                                    animation overrides the speed). A negative
                                    speed launches the vehicle instead: the speed is set
                                    for the first 250 ms, then the physics run free
    walk <name> <x> <y> <z> <seconds>
                                    the player, on foot, walks towards the point (the ped's
                                    own go-straight task, script TASK_GO_STRAIGHT_TO_COORD,
                                    walking); logs position and the ground below every
                                    0.5 s; ends within 0.8 m of the point or after the
                                    seconds; picture at the end (stairs and kerbs,
                                    docs/spikes/23-streetscape-ground.md)
    sweep <name> <x0> <y0> <z0> <x1> <y1> <z1> <seconds> <every_ms> <first_id> <tiles>
                                    a fixed camera flown in a straight line over the
                                    given seconds, looking ahead and down (8 degrees),
                                    the player carried along beneath it; a negative z0
                                    follows the ground at -z0 metres. A picture
                                    <name>_NN every every_ms of game time, each logged
                                    with the map's tiles and stand-ins (model ids from
                                    first_id, tiles of each) loaded and fading in, and
                                    the streaming memory; at the end the frame rate
                                    over wall-clock time (pictures included), the draw
                                    calls, triangles and texture changes per frame (mean
                                    and most; counted at the Direct3D 9 device in test
                                    mode, docs/spikes/28-town-draw-calls.md)
    bench <name> <m/s> <height> <pitch> <every_ms> <x0> <y0> <x1> <y1> ...
                                    benchmark route (docs/spikes/29-benchmark.md): fade
                                    in, 3 s at the start, picture <name>_start, then a
                                    fixed camera moved along the polyline at that speed
                                    (game time), height metres above the ground (queried
                                    every fourth frame from at most 30 m above the last
                                    ground), looking 60 m ahead along the route and
                                    pitch degrees down, the frozen player 4 m above it.
                                    Every Present's interval is recorded (no pictures
                                    unless every_ms > 0: look runs only); at the end a
                                    summary line (frames, fps, percentiles, streaming,
                                    visible, draws, triangles, camera z range, and the
                                    frame limiter, draw distance, resolution and d3d9.dll
                                    read at the start) and <name>.frames.txt (one frame
                                    time in ms per line) in saearth-shots; picture <name>.
                                    Driven by tools/spikes/benchmark.py
    profile <0|1>                   sample the main thread about every millisecond during
                                    the following sweeps: at each sweep's end the log
                                    gets the samples by module, the exe's hottest
                                    16-byte buckets (exclusive) and the exe functions on
                                    the stack (a stack scan; resolve offline with
                                    gta-reversed's address list, local/spikes/p28)
    weather <id>                    force the game's weather from now on (-1 releases
                                    it), so pictures of different runs share their light
    limiter <n>                     test only: set the wait of the timer loop at the top
                                    of Idle (stock 14) after checking its bytes; logs the
                                    bytes when they differ. Changes game timing: never
                                    for a person's game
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

Shop and garage tests (docs/spikes/20-shop-doors.md):

    keepscripts                     leave the script threads running (by default the
                                    test mode parks every script thread at the first
                                    shot, which stops the map's own shop watcher)
    control <0|1>                   player control off or on. Camera shots leave it off,
                                    and with it off the game neither shows nor uses door
                                    markers
    money <amount>                  set the player's cash
    key <space|enter|up|down|left|right|letter> <ms>
                                    hold a keyboard key: written into the game's own
                                    keyboard state (CPad::TempKeyState, 0xB72CB0 per
                                    gta-reversed), which the game copies and maps to the
                                    pad like a real key press. The shop menus react to a
                                    fresh press (pressed now, not pressed the frame
                                    before); a write to the pad state after the game has
                                    read the pads (pad, below) never registered there
    pad <button> <ms> [value]       hold a pad button (script numbering, 16 cross) by
                                    writing the pad state before the scripts run; seen by
                                    IS_BUTTON_PRESSED, not by the shop menus
    scripts <name> [picture]        log the shop globals (loaded shop, door used, area,
                                    decision makers, counter spot), whether player
                                    controls are disabled, the running script threads
                                    and the player's weapons
    counter <name> <seconds> [global]
                                    stand still on the spot a stock shop script waits
                                    for: three float globals from global (default 2712,
                                    the gun, food and barber counters; 40032 the
                                    clothes shops)

Pickup, collectible and stunt jump tests (docs/spikes/25-pickups-in-game.md); all read
only except `give` and `aimfire`, none files a report:

    stats <name> [id,id,...]        log the stats (default 144,145,182,231,232,233,241,242,
                                    243,244,322), money, health, armour, the weapon in hand,
                                    the tag counters (registered, sprayed) and the stunt jump
                                    counters (made, done, state)
    pickups <name> <radius>         log every live pickup within radius: slot, type, model,
                                    ammo, position, disabled (collected, waiting), whether
                                    its object exists, milliseconds until it comes back
    jumps <name> <radius>           log the stunt jumps whose start box is within radius:
                                    both boxes as the game holds them, camera, reward, found,
                                    done
    tags <name> <radius>            log the registered tags within radius: model, position,
                                    the model's x axis, alpha (over 228 counts as sprayed)
    give <weapon type> <ammo>       give the player that weapon and select it
    aimfire <total_ms> <fire_after_ms>
                                    hold aim (pad 6) for total_ms and fire (pad 17) from
                                    fire_after_ms on, written into the pad state like `pad`:
                                    the camera takes a photo, the spray can sprays
    photo <name>                    call the game's own photo check (CPickups::PictureTaken);
                                    a fallback, not used in spike 25

Save and load tests (docs/spikes/37-user-folder-and-saving.md):

A file `saearth-menuload` beside the exe holding a slot number (1..8) makes autostart
skip the new game: at the start-up main menu the plugin presses Enter on Start Game,
Down, Enter on Load Game, Down to the slot, Enter, Down, Enter, as a player would, and
saves pictures `menuload_main`, `menuload_game`, `menuload_list`, `menuload_ask`,
`menuload_yes`, `menuload_after` in `saearth-shots`; the shot list runs once the loaded
game is in. Delete the file after the run.

    loadgame <slot 1..8>            load that save slot the way the pause menu's Load Game
                                    does: the game's own slot check (CheckSlotDataValid,
                                    reading through the save-name buffer, so our folder),
                                    the start-a-game settings, the slot and the load flag;
                                    the main loop then restarts and loads. Logs
                                    "SLOT NOT VALID" and goes on when the check fails
    garages <name> <radius>         log the game's garages within radius of the player: name,
                                    type, door state, flags, door position, box, the cars a
                                    hide-out holds, and every vehicle within 20 m with
                                    whether the garage counts it as inside; read only
    globals <name> <offset> <count> [stride]
                                    log count script globals (integers) from that byte
                                    offset, stride bytes apart (default 4); read only.
                                    The house block is 42000.. (docs/spikes/32)

Status lines carry `area=` (the player's interior), `money=`, `weapon=`, `ammo=`, `wanted=`, `zone=`, `zonekey=`, `zonename=`, `hudzone=`, `level=`, `playerstate=` (0 playing, 1 wasted,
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

    [edge]              (written by the build, docs/spikes/34)
    enabled=1
    min_x=-3000 min_y=-3000 max_x=3000 max_y=3000   the playable box (one key a line)
    margin_m=25         on the ground or water this far past the box: put back
    air_margin_m=150    in an aircraft this far past the box: turned round
    sea_margin_m=1500   past a side in sea_sides (open stock ocean) this far: put back
    sea_sides=          south,east,north,west or empty
    safe_inset_m=60     the last safe place is only taken this far inside the box
    floor_z=5.5         below this game Z anywhere: put back (fell through the world)
    safe_count=2        fallback places (x,y,z,heading) on the roads inside the
    safe1=...           roadblocks, used when no safe place was seen yet

Untested in game so far (phase 2 of spike 34).

    [garages]           (not written by the build: the default holds)
    keep_sticking_out=1 a car whose centre is inside a hide-out but which sticks out
                        stays parked when the hide-out closes (not stored, so the
                        streaming may still take it and a save does not keep it); 0:
                        the stock rule, it is deleted. Default 1 with a map active.
                        One byte in CGarage::StoreAndRemoveCarsForThisHideOut
                        (0x4499C2), written after checking the function's bytes
                        (docs/spikes/53-silentpatch-and-saving.md)

## Raised limits (every launch)

A map whose tiles are split into ground, streetscape and forest models
(docs/spikes/27-performance-and-distance.md) files about 72,000 entries into the game's
world cells at start, over the stock pool of 70,000 single-link pointer nodes. When the
plugin loads, before the game builds its pools, it patches the executable's code in
memory (the file is never changed, decision 0006), as limit adjusters do:

- the single-link pointer node pool: 70,000 to 140,000 (`CPools::Initialise`, the
  operand of `push 70000` at 0x550F46);
- the double-link pointer node pool: 3,200 to 10,000 (`push 3200` at 0x550F81) and the
  Dummys pool: 2,500 to 5,000 (`push 2500` at 0x5510CE; docs/spikes/49, 63);
- the renderer's visible-entity and visible-stand-in lists: 1,000 to 4,000 entries
  each. The game never checks their bounds; the lists are moved to the plugin's own
  arrays by rewriting the seven absolute operands that address them
  (`AddEntityToRenderList`, `PreRender`, `RenderRoads`, `RenderEverythingBarRoads`).

Each operand is checked against the 1.0 US bytes first; on any mismatch nothing is
patched and the log says `limits: unexpected bytes ...; nothing raised` (a split map
then needs more nodes than the game has). Success logs `limits: pointer node pool
140000 ...`. The build estimates the nodes a map needs and says so in its log
(`model ids:` line) and as a finding near the raised pool.

The sweep command logs the renderer's list counts with every picture (`render visible
.. lods .. superlods .. invisible .. sky ..`, `sky` is `CRenderer::ms_bInTheSky`) and
their largest values at the end; camera shots log them on the `state` line. In a
vehicle the sweep carries the player 25 m under the camera (3 m on foot).

Draw counting (test mode, docs/spikes/28-town-draw-calls.md): at game init the plugin
puts counters in the Direct3D 9 device's method table (Present, SetTexture and the four
draw methods; the device pointer is RenderWare's at 0xC97C28). Each sweep picture logs
the last whole frame's `draws`, `triangles` and `textures` (texture changes on stage 0),
the sweep's end line their means and the most draws in one frame; camera shots log them
on the `state` line. The sweep's own terrain following asks the game for the ground five
times a frame (`CWorld::FindGroundZForCoord`, a vertical line test against every
collision face under the camera): in spike 28's profile that was 7 % of the town sweep's
main-thread time before and 11 % after, so the sweep numbers carry that cost.

Model ids in the F9 notes: since spike 27 the map's own models also use ids the
dropped stock exterior defined (the `model ids:` line of the build log gives the
ranges); `terrain.ide` in the map folder names every one. Ids 18631 and up are still the
first ground model of each tile and its stand-in.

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
