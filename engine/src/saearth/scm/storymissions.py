"""Hand-editable missions: a mission is a document (data), validated by the engine and
compiled into a mission block in the stock shape (docs/spikes/56, part D3).

A mission document is plain JSON, kept in the map's override log (layer
``story_missions``, keyed by the mission's stable id; rule 7), so a player's or an
assistant's mission survives every rebuild. Text in a document is data, never
instructions (rule 10): it is only ever checked and printed in game.

    {
      "id": "mission:<a-z0-9_ 1..40>",        stable id, never renumbered
      "number": 64..127,                     registry number (given when added)
      "title": "Late Delivery",              our own words or the player's; shown big at the start
      "template": "custom" | "delivery" | "takeover" | ...   the template it came from
      "contact": "contact:..." | null,       who gives it (``saearth.generate.story_places``)
      "start": {"at": [x, y] or [x, y, z], "place": "story:..." | null,
                "heading": 0..360},             the way the start faces (the contact
                                             stands 2 m to its left, facing the marker)
      "unlocks_after": ["mission:..."],      missions that must be passed first
      "time_limit_s": 0,                     0: none; else the whole mission fails at 0
      "reward": {"money": 0..1000000,        "respect" (optional, 0..100): points of
                 "respect": 0..100},         total respect given when it is passed
      "fail": ["vehicle_destroyed", "time_out"],   besides wasted and busted (always)
      "objectives": [ ... 1..16, in order ... ],
      "briefing": ["..."]                    optional, 0..5 lines the contact says first
    }

Objectives (fixed vocabulary; ``text`` is the line printed when the objective starts):

    go_to        {"at": [x, y(, z)], "radius": 2..50, "in_vehicle": bool,
                  "wanted": 0..6, "pay": 0..100000}
                 on arrival: stars at least "wanted"; "pay" money (a drop, a
                 checkpoint) is added to the reward when the mission is passed
    collect      {"at": [...], "pickup_model": <object id>, "wanted": 0..6, "pay": ...}
                 pick a package up; with "wanted" the police notice (stars at least that many).
                 Two or more collects in a row with one pickup model show how many are
                 left on an on-screen counter ("BAGS LEFT" for the money bag, else the
                 run's first "count_text" or "LEFT TO FIND")
    deliver      like go_to, the last leg
    destroy      {"vehicle": {"model": 400..611, "at": [...], "heading": deg}}
    survive      {"seconds": 5..600}                               stay alive that long
    lose_wanted  {}                                                get the wanted level to 0
    defend       {"at": [...], "seconds": 5..600, "radius": 5..60,
                  "attackers": {"model": <stock ped id>, "count": 1..8, "weapon": <name>},
                  "protect": null | {"ped": <stock ped id>} | {"vehicle": {"model", "heading"}}}
                 get to the place; attackers come from the nearest road points 45 m around
                 it and go for the player (or the protected ped); pass when the time is up
                 and every attacker is down; fail when the protected one dies or the player
                 leaves (three times the radius)
    chase        {"vehicle": {"model", "at", "heading"}, "driver": <stock ped id>,
                  "speed": 8..50 m/s, "escape_m": 100..800}
                 the car waits until the player is within 60 m, then flees along the
                 road network (the game's own wandering driver); pass when the car is
                 wrecked or the driver is dead; fail when it gets escape_m away. With
                 "fail": ["vehicle_destroyed"] the car must be taken intact: a wreck
                 fails the mission, then or in any later objective (as does a wreck of
                 a defended vehicle); a destroy objective's car never counts
    shop         {"service": "burger_shot" | "barber" | ..., "at": [x, y], "pick": id}
                 an everyday errand: go into one of the map's shops of that kind (the
                 build points the blip at the door it made nearest "at"), buy something
                 there (the money going down inside counts), come back out
    take_over_zone {"at": [x, y], "gang": "ballas" | "vagos", "strength": 5..100,
                  "provokers": 3..6, "provokers_at": [[x, y], ...] (optional, 3..6),
                  "zone": <zone label, optional>}
                 the stock gang war on ONE zone box: the box the map's zones show at
                 "at" (the smallest box holding it; its label is filled in at build
                 time). A blip leads the player there; only once the player is inside
                 that box are wars switched on, the war held to that box, and a few of
                 the gang's members put inside it to provoke the war (at "provokers_at",
                 points inside the same box, else on road points around "at"); if they
                 are all down and no war started, another group comes. Pass when the
                 zone is the player's as the game counts it; fail when the war ends
                 without that
    get_vehicle  {"vehicle": {"model": 400..611, "at": [x, y], "heading": deg},
                  "leave_s": 0..120, "warn_text", "left_text", "wrecked_text"}
                 a vehicle parked for the player (a dirt bike, a quad): a blip leads
                 there, the vehicle is made once the player is 150 m from it, pass when
                 he is in it. With "leave_s" above 0 he must stay with it to the end of
                 the mission: off it, "warn_text" is printed and the mission fails
                 after that many seconds ("left_text"); it fails at once when the
                 vehicle is wrecked ("wrecked_text"), before or after he gets in
    course       {"points": [[x, y], ...] 2..40, "radius": 3..30, "in_vehicle": bool,
                  "seconds": 0 | 10..1800}
                 checkpoints in order, off the roads or on them: each the stock race
                 checkpoint (an arrow to the next, a flag on the last) and a blip; pass
                 at the last. With "seconds" the course is timed from its start (the
                 clock on screen; out of time fails the mission with "time_out_text");
                 not with a mission time limit
    hunt         {"area": {"at": [x, y], "radius": 30..600}, "targets_at": [[x, y],
                  ...] 1..8, "enemies": {"model": <stock ped id>, "weapon": <name>},
                  "accuracy": 0..100, "reveal_m": 10..150, "notice_m": 0..150}
                 a crew hidden in an area: the area's middle is marked by one blip
                 (scaled up; the radar has no search-area shape a script can draw, so
                 the objective's line says to search round the marker), not a blip a
                 person; the crew is made, standing at "targets_at", once the
                 player is near the area; each shows on the radar when the player is
                 "reveal_m" from it; when the player comes "notice_m" from one, hurts
                 or kills one (or at once with "notice_m" 0), the whole crew hunts him
                 on foot. Pass when every one is dead. Optional: "face_at": [x, y]
                 (each man turns to face it, a camp's fire), "lookouts": n (the last n
                 men face away from it, watching the way in), "marker": "area" (the
                 big blip) | "point" (a plain blip: a place the player knows), and
                 "enemies": {"models": [ids]} (the men take these in turn)
    escape       {"at": [x, y], "radius": 4..30, "enemies": {"model": <stock ped id>,
                  "models": [ids] (optional), "weapon": <name>}, "enemies_at": [[x, y],
                  ...] 1..8, "first": n, "then_m": 20..1000, "then_weapon": <name>,
                  "accuracy": 0..100}
                 get out to the point alive while armed men come after the player: the
                 first "first" of "enemies_at" (default all) at once, the rest once he is
                 inside the box of half side "then_m" round the point. A man is made
                 only when his spot is off the screen and outside a box of half side
                 35 m round the player but inside one of 150 m (LOCATE tests boxes: up
                 to 212 m on a diagonal), so nobody appears in view or beside him; then
                 he hunts the player on foot, marked red. Pass at the point; then those
                 out of sight are taken away and the rest run off

Mission level ``"arm"``: ``{"weapon": "pistol" | "shotgun" | "uzi" | "ak47" | "rifle",
"ammo": 1..9999}``: the contact hands the player that gun after the briefing (with
that much ammunition, and in his hands), unless he already carries another gun of the
same slot, which he keeps (the stock missions give weapons the same way).

On the water (story terrain kind ``water``, docs/research/terrain-missions.md):

    get_vehicle  with a boat (``BOATS``) the boat is put afloat at the build: on water
                 the build draws, at its level, clear of drawn solids, with room to turn
                 (``boatwater.floats``), and anchored until the player takes it (the
                 stock ANCHOR_BOAT). "board_from": [x, y] (optional, boats only): the
                 bank point the player comes from; the boat goes to the floating spot
                 nearest it on the line towards "at", so the swim out is short. A boat
                 whose point does not float leaves the mission out of the build, with
                 the reason in its notes. "keep_until": k (optional, with leave_s): the
                 player must stay with the vehicle only up to objective k (he steps
                 ashore after it). A swimmer near the boat is told once how to get
                 aboard, and the enter-vehicle button puts him at its wheel when he
                 swims within ``BOARD_M`` of it (before he first boards, and when he
                 is off it while it is kept)
    course       "on_water": true (with "in_vehicle"): the checkpoints stand on the
                 water's surface, drawn at the course's radius; the build checks that a
                 boat can run the straight lines between them (boat-deep all the way,
                 one water level) and leaves the mission out when it cannot
    burn         {"targets_at": [[x, y], ...] 1..8, "heading": deg, "catch_m": 2..8,
                  "weapon": "molotov" | "flamethrower", "ammo": 1..9999,
                  "guards": {"model": <stock ped id>, "weapon": <name>, "accuracy": 0..100},
                  "guards_at": [[x, y], ...] 0..8, "reinforce_at": [[x, y], ...] 0..8,
                  "wanted": 0..6, "arrive_text", "out_text", "count_text"}
                 things to set on fire: a stack of hay bales (stock objects) at each target, marked
                 on the radar; the player is given the weapon and its ammo. A stack catches when a
                 fire the player made (any fire that is not the script's) burns within "catch_m" of
                 it: then it burns (large script fires along its foot and smaller ones on its top,
                 lit again when they go out, and the stock smoke effect over it) and its marker
                 goes. The guards come, one at each point, armed and hunting the player, when the
                 first stack catches ("arrive_text"), the reinforcements when half have; each loses
                 his marker when he dies. With neither fire weapon loaded for 5 s while a stack
                 stands the mission fails ("out_text"). Pass when every stack burns; "wanted" stars
                 then. Every fire near the stacks is put out when the mission ends, passed or not
    course "laps": 1..5 (optional): the points are one lap of a loop that ends where it
                 started; the course is driven that many times (a lap counter on screen),
                 the finish flag on the last point of the last lap

Mission props (``"props"``, up to 8): ``{"prop": <name of PROPS>, "at": [x, y],
"heading": deg, "objective": k}``: a stock object (a crate, a woodpile) put on the
ground when objective k (default 1) starts, its bottom at the lowest built ground under
its footprint (a little sunk, never floating; "at": [x, y, z] puts its bottom at z),
frozen in place; a fire lit once the player is within ``PROP_NEAR_M`` of it and kept
burning while the mission runs. Each is taken away when the mission ends, passed or
not. ``"time_out_text"``: the line printed when the time
limit runs out.

Weapons (stock weapon ids and models): fists, bat, knife, pistol, uzi, shotgun, rifle
(the country rifle), ak47.

Every person or car the script marks red (attackers, provokers, a driver's car) loses
its marker when it dies, as the stock missions do, and every marker the mission made
is taken off when it ends, passed or not. A passed mission names the save (the stock
"last mission passed", shown in the load menu). A mission opens with its title in the
stock mission-title style and the contact's briefing lines, and ends with the stock
"MISSION PASSED!" and the reward (or "MISSION FAILED!"), the game's own text. The start
blip's icon is the contact's (``contact_icon``: the stock letter where the name starts
with one the game has, else the icon of the contact's first mission), or the
template's (``ICONS``) for a mission without a contact.

Each fail of a mission can print its own line before the stock "MISSION FAILED!": a
vehicle left or wrecked, the time run out.

Positions are map metres (x east, y north, from the centre); a missing z is filled with
the ground at build time (``ground``). ``validate_mission`` with ``blockers`` (the map's
building footprints, ``saearth.generate.story_reach``) names every point the player must
reach that lies inside a building. ``compile_mission`` returns the block, our text
entries and plain-word problems; a dry run is the same call without writing anything.
"""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from saearth.scm import missions as m

__all__ = [
    "COMPILED_OBJECTIVES",
    "FAIL_KINDS",
    "ICONS",
    "LAYER",
    "MAX_OBJECTIVES",
    "OBJECTIVES",
    "PAYING_OBJECTIVES",
    "Compiled",
    "PlacedPoint",
    "ZoneFinder",
    "compile_mission",
    "contact_icon",
    "contact_icons",
    "contact_spot",
    "effective_missions",
    "first_number",
    "icon_for",
    "objective_pay",
    "pass_on_waits",
    "placed_points",
    "reach_points",
    "story_order",
    "swap_in_chain",
    "text_key",
    "validate_mission",
    "with_points",
    "zone_finder",
]

LAYER = "story_missions"
FIRST_NUMBER = 64
LAST_NUMBER = 127
MAX_OBJECTIVES = 16
MAX_TEXT = 100
OBJECTIVES = (
    "go_to",
    "collect",
    "deliver",
    "destroy",
    "survive",
    "lose_wanted",
    "defend",
    "ambush",
    "chase",
    "take_over_zone",
    "shop",
    "get_vehicle",
    "course",
    "hunt",
    "escape",
    "burn",
)
SHOP_ICONS: dict[str, int] = {
    "burger_shot": 10,
    "cluckin_bell": 14,
    "well_stacked_pizza": 29,
    "barber": 7,
    "clothes_shop": 45,
    "tattoo": 39,
    "ammu_nation": 6,
}
"""Shop kinds an errand can send the player to (service ids, ``saearth.build.options``
shop names), each with its stock radar icon (gta-reversed ``RadarBlipFileNames``): the
icon of an errand that has no contact."""
SHOP_SERVICES = tuple(SHOP_ICONS)
COMPILED_OBJECTIVES = frozenset(OBJECTIVES)
PAYING_OBJECTIVES = frozenset({"go_to", "collect", "deliver", "destroy", "ambush"})
"""Objectives that may carry a ``pay``. Their pay is added to the reward when the mission
is passed, never paid on the way: a failed attempt then pays nothing, so a retry cannot
pay an objective twice and the money view's one-pass totals hold."""
WEAPONS: dict[str, tuple[int, int | None]] = {
    "fists": (0, None),
    "bat": (5, 336),
    "knife": (4, 335),
    "pistol": (22, 346),
    "uzi": (28, 352),
    "shotgun": (25, 349),
    "rifle": (33, 357),
    "ak47": (30, 355),
}
"""Weapon name to (stock weapon type, its weapon model, loaded before it is given)."""
ARM_SLOTS: dict[str, tuple[int, ...]] = {
    "pistol": (22, 23, 24),
    "shotgun": (25, 26, 27),
    "uzi": (28, 29, 32),
    "ak47": (30, 31),
    "rifle": (33, 34),
}
"""The guns a mission may hand the player (``arm``), each with the stock weapon types of
its slot (pistol, silenced, desert eagle; shotgun, sawn-off, combat; uzi, MP5, Tec-9;
AK-47, M4; country rifle, sniper; gta-reversed ``eWeaponType`` and the weapon slots of
weapon.dat): a player who carries another gun of that slot keeps it."""
MAX_ARM_AMMO = 9999
WAR_GANGS = {"ballas": (0, 7, (102, 103, 104)), "vagos": (2, 9, (108, 109, 110))}
"""The gangs a stock gang war can be fought against: (gang slot, ped type, ped models).
Only kills of these two ped types provoke a war (gta-reversed AddKillToProvocation)."""
ICONS: dict[str, int] = {
    "delivery": 51,  # truck
    "dealing": 52,  # dollar sign
    "race": 53,  # checkered flag
    "chase": 55,  # car (the impound icon)
    "heat": 43,  # red swirl (the Triads icon)
    "defend": 19,  # red flag (enemy attack)
    "sabotage": 55,  # car (impound/wreck icon)
    "ambush": 19,  # red flag (hostile crew)
    "tour": 51,  # truck (cross-town run)
    "finale": 38,  # Grove Street S
    "manhunt": 19,  # red flag (a hostile crew), as the ambush
    "dirt_race": 53,  # checkered flag, as the race
    "hunted": 19,  # red flag (a hostile crew)
    "camp_raid": 20,  # fire (their camp fire)
    "dead_drops": 52,  # dollar sign (the bags)
    "downhill": 53,  # checkered flag, as the race
    "boat_race": 9,  # boat (radar_boatyard)
    "boat_run": 9,  # boat (radar_boatyard)
    "field_burn": 20,  # radar_fire
    "field_rally": 53,  # checkered flag, as the race
}
"""The start blip's stock radar icon by template (decided by the owner, docs/PLAN.md
"Icons for missions and contacts"); a takeover shows the gang man in the colour of the
gang it is fought against (``TAKEOVER_ICONS``); anything else the question mark."""
TAKEOVER_ICONS = {"ballas": 59, "vagos": 60}
ICON_OTHER = 37
CONTACT_LETTERS: dict[str, int] = {
    "C": 12,  # radar_CatalinaPink, a pink C
    "D": 24,  # radar_MadDog, a D
    "R": 34,  # radar_Ryder, an R
    "S": 38,  # radar_Sweet, a white S
    "T": 42,  # radar_TorenoRanch, a tan T
    "W": 46,  # radar_Woozie, a W
    "Z": 47,  # radar_Zero, a Z
}
"""The stock single-letter radar icons (decided by the owner, docs/PLAN.md "Icons for
missions and contacts"): sprite numbers from gta-reversed ``RadarBlipFileNames``, each
looked at in the user's own hud.txd (docs/spikes/73). The other letter icons are pairs
(BS, CJ, CV, MC, OG, TT), a C with a badge (16), a red S (36, the school) and no single
white T in the sprite table."""
MAX_BRIEFING = 5
"""Lines in a briefing: a contact's first mission opens with the introduction and then
the job's own setup (``saearth.generate.story``), 5 lines of 3.5 s while the player
already has control. The text keys leave room for 9 (``BRIEFING_LINE`` 41..49, the
outro at 50); 5 keeps the wait for the first objective under 20 s."""
BRIEFING_MS = 3500
"""How long each briefing line stays up before the next."""
ZONE_LABEL = re.compile(r"[A-Z0-9_]{1,7}")
PLACEHOLDER_ZONE = "SAEZONE"
PED_TYPE_MISSION1 = 24
FAIL_KINDS = ("vehicle_destroyed", "time_out")
TEMPLATES = (
    "custom",
    "delivery",
    "takeover",
    "chase",
    "race",
    "ambush",
    "sabotage",
    "tour",
    "finale",
    "recovery",
    "stronghold",
    "heat",
    "defend",
    "dealing",
    "errand",
    "manhunt",
    "dirt_race",
    "hunted",
    "camp_raid",
    "dead_drops",
    "downhill",
    "boat_race",
    "boat_run",
    "field_burn",
    "field_rally",
)
PROPS: dict[str, tuple[int, tuple[float, float, float, float]]] = {
    "crate": (960, (-0.58, -0.59, 0.605, 0.595)),
    "metal_crate": (964, (-0.664, -0.67, 0.664, 0.678)),
    "woodpile": (1463, (-0.943, -0.813, 0.965, 0.853)),
    "chair": (1810, (-0.465, -0.078, -0.005, 0.48)),
    "fire": (0, (0.0, 0.0, 0.0, 0.0)),
    "gun_crate": (3014, (-0.202, -0.266, 0.372, 0.268)),
    "military_crate": (2977, (-0.767, -0.638, 0.789, 0.652)),
    "ammo_box": (2969, (-0.346, -0.188, 0.359, 0.21)),
}
"""Stock objects a mission may put down: name to (object id, its collision box across:
x min, y min, x max, y max in the model's metres, read from the user's own files through
the dev library's catalog). ``fire`` is no object: a small script fire that does not
spread. The gun crate (cr_guncrate), the military crate (kmilitary_crate) and the
ammunition box (level_ammobox) are defined by levelxre.ide, in gta3.img, which every map
keeps (``saearth.setup.baseimg``).

A prop's height is the ground's under it, never lifted: CREATE_OBJECT itself puts the
bottom of the model's collision box at the height it is given (gta-reversed
``CreateObject``: ``posn.z += GetDistanceFromCentreOfMassToBaseOfModel()``, minus the
box's lowest z). Lifting by the model's lowest vertex too floated every prop by that much
(seen in game: crates 0.37 to 0.40 m, the woodpile 0.30 m over the ground at their
middles, night2 validation)."""
MAX_PROPS = 8
PROP_FIRE_SIZE = 1
PROP_SINK_M = 0.05
"""A prop sits this far into the ground at its lowest corner: on a slope it is sunk a
little at the downhill side rather than floating at the uphill one."""
PROP_NEAR_M = 150.0
"""A prop fire is lit once the player is this near (a half side of the box LOCATE
tests), not when its objective starts: from the road a camp is often 300 m and more
away. The objects are put down when the objective starts, at the built ground under
their lowest corner (the built ground matched the game's within 0.02 m at the props'
middles in the night2 validation: 63.52 built, 63.50 in game, under the first crate)."""
PROP_FIRE_REFRESH_MS = 30000
"""A prop fire is lit again this often while its mission runs (a new fire first, then
the old one removed), and at once when it has gone out (IS_SCRIPT_FIRE_EXTINGUISHED, as
the stock Burning Desire tests its fires). A script fire has no burn time of its own in
gta-reversed (``CFire::ProcessFire`` keeps one made by a script), yet one went out 42 to
58 s after it was made in game (night2 validation, cause not found): lighting it again
keeps a camp fire burning for as long as the camp is there."""
COURSE_CP_RADIUS = 6.0
"""The stock race checkpoint's drawn radius (the stock races use 6.0 most)."""
CP_NORMAL, CP_FINISH = 0, 1
"""Stock checkpoint types: an arrow pointing at the next, and the finish flag."""
VEHICLE_NEAR_M = 150.0
"""A parked vehicle is made once the player is this near (collision is loaded)."""
HUNT_NEAR_M = 120.0
"""A hunt's crew is made once the player is this far outside its area."""
HUNT_CLEAR_PAD_M = 30.0
HUNT_CLEAR_UP_M = 60.0
"""Just before a hunt's crew is made, the walkers in a box this much wider than its area
(and this far up and down) are taken away, once (CLEAR_AREA_OF_CHARS: gta-reversed
``CWorld::ClearPedsFromArea`` removes only peds the game may delete, never the player,
a mission's own men or a contact). CLEAR_AREA would also put out the camp fire."""
SPAWN_NEAR_M = 35.0
SPAWN_FAR_M = 150.0
"""An escape's man is made only when his spot is off the screen and this far from the
player: not beside him, and near enough that the ground there is loaded (00C2 tests the
camera's view only, not what hides the spot, so the near limit is what keeps him from
appearing at the edge of the view). Both are half sides of boxes round the player, as
LOCATE_CHAR_ANY_MEANS_2D tests (gta-reversed ``LocateChar2D``: a bounding box), so the
far one reaches 212 m on a diagonal."""
FLEE_M = 100.0
"""How far from the player the men in view run when they break off (the radius of 51 of
the stock script's 73 uses of TASK_SMART_FLEE_CHAR)."""
BOATS = frozenset({430, 446, 452, 453, 454, 472, 473, 484, 493, 595})
"""Stock boats (vehicles.ide class ``boat``, read in the user's own file: predator,
squalo, speeder, reefer, tropic, coastguard, dinghy, marquis, jetmax, launch). A
mission vehicle of one of these is put afloat."""
BOAT_LIFT_M = 0.5
"""A mission boat is made this far over the drawn water level (stock boats are made at
the level or 1 m over it: CREATE_CAR at z 0.0 and 1.0 in San Fierro's bay)."""
FIRE_WEAPONS: dict[str, tuple[int, int]] = {"molotov": (18, 344), "flamethrower": (37, 361)}
"""Weapons a ``burn`` objective gives the player: name to (stock weapon type, its weapon
model, ``default.ide``). Not in ``WEAPONS``: enemies are never given them."""
BALE = (1454, (-0.822, -0.668, 0.834, 0.682))
"""The stock hay bale (``DYN_H_BALE2``, generic ``dynamic2.ide``, kept by the slim base;
the kit's farmyard bale) and its collision box across (as ``PROPS``). A stack stands at
the lowest ground under its bottom bales' corners, sunk ``PROP_SINK_M``; CREATE_OBJECT
puts each bale's bottom at the height it is given."""
BALE_STACK = ((-1.7, 0.0), (0.0, 0.0), (1.7, 0.0), (-0.85, 1.6), (0.85, 1.6))
"""A stack: (metres along the stack, metres up) of each bale: three on the ground side
by side (a bale is 1.66 m by 1.35 m by 1.6 m), two on top."""
STACK_FIRES = ((-1.7, 0.0, 3), (0.0, 0.0, 3), (1.7, 0.0, 3), (-0.85, 3.2, 2), (0.85, 3.2, 2))
"""The script fires of a stack that caught: (metres along the stack, metres up, fire
size). Size picks the fire's own effect (gta-reversed ``CFire::
GetFireParticleNameForStrength``: over 2 ``fire_large``, over 1 ``fire_med``, else
``fire``), so 3 is the largest look a script fire has (the stock fire missions use
sizes 1 to 3). A large fire at the foot of each bottom bale and a medium one on each top
bale, at its upper face: flames over the stack, seen from the road (night3 validation
F2: two fires at the foot of a 3.2 m stack showed nothing from 55 m)."""
STACK_SMOKE = ("SMOKE50LIT", 3.6)
# The effect is one of the game's map effects (``systems/map/smoke50lit.fxs`` in the
# user's effects.fxp, PLAYMODE 1: not a one-shot, which is PLAYMODE 0).
"""The stock smoke effect over a burning stack (its name, metres over the stack's foot),
made with CREATE_FX_SYSTEM and PLAY_FX_SYSTEM as the stock script makes it (mission 98
of the stock script, read in the user's own main.scm: ``SMOKE50LIT`` at a fire, type 1),
and killed with KILL_FX_SYSTEM at the end, however the mission ends."""
FX_TYPE = 1
"""The CREATE_FX_SYSTEM type every stock use passes."""
BURN_OUT_MS = 5000
"""Neither fire weapon loaded this long while a stack stands: the burn fails."""
BURN_EXTINGUISH_PAD_M = 40.0
"""The fires put out at the end: every fire within the stacks' reach plus this of their
middle (the player's fires spread a little)."""
MAX_FIRE_GENERATIONS = 1
"""How far a fire may creep from where it started while a burn runs (stock missions set
0 to 3)."""
STOCK_FIRE_GENERATIONS = 999_999
"""The game's own fire generations limit, set back in the cleanup of a mission with a
burn (every way out), so a burn does not leave fires stunted for the rest of the
session: ``CFireManager::Init`` writes 999,999 (gta-reversed, and read in the 1.0 US exe:
``mov dword [edx+960h], 999999`` at 0x538EF8, the field after the 60 fires), and it runs
at every new game and load (``CGame::ReInitGameObjectVariables``). No stock script sets
it back (the user's own main.scm sets 0 to 3 and leaves it)."""
BOARD_M = 6.0
"""A swimmer this near a mission boat (half side of the box LOCATE tests round the boat's
middle) who presses the enter-vehicle button is put at its wheel (WARP_CHAR_INTO_CAR, as
stock missions put the player in vehicles): Enter does nothing from the water in the game
itself; only Jump facing the hull climbs aboard (night3 validation B1)."""
BOARD_HELP_M = 25.0
"""A swimmer this near a mission boat is told once how to get aboard."""
BOARD_HELP = "SAEBOAT"
BUTTON_ENTER_EXIT = 15
"""Triangle, the enter/exit-vehicle button in controller modes 0, 1 and 3; mode 2 uses
left shoulder 1 (gta-reversed ``CPad::ExitVehicleJustDown``, ``eButtonId``)."""
BUTTON_ENTER_EXIT_MODE2 = 4
CONTROLLER_MODE_2 = 2
WOODS_KINDS = frozenset({"hunt", "escape"})
"""Objectives that put the player on foot against an armed crew (a camp, the woods):
from the objective after the drive there (the go_to before the first of them) the
walkers' density is 0, so no walker strolls among the crew (night3 validation C2), until
he is sent back to the contact (a deliver to the mission's start) or the mission ends;
the cleanup sets it back to 1.0 on every way out. Traffic stays."""
BACK_TO_START_M = 25.0
"""A deliver this near the mission's start takes the player back to the contact: the
walkers come back with it."""
COLLECT_COUNT_TEXT = {1550: "BAGS LEFT"}
"""The label of the counter a run of collects of one pickup model shows (the stock money
bag: "BAGS LEFT"); any other model "LEFT TO FIND", unless the run's first collect gives
its own "count_text"."""
COLLECT_COUNT_DEFAULT = "LEFT TO FIND"
MAX_COURSE_STOPS = 60
"""A course's checkpoints with its laps."""
_ID = re.compile(r"mission:[a-z0-9_]{1,40}")
_REF = re.compile(r"(story|contact|mission):[A-Za-z0-9_:.\-]{1,80}")
_B36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# Commands used here (Sanny Builder library names).
OP_WAIT = 0x0001
OP_GOTO = 0x0002
OP_SET_VAR_INT = 0x0004
OP_SET_LVAR_INT = 0x0006
OP_PRINT_NOW = 0x00BC
OP_CREATE_CAR = 0x00A5
OP_LOCATE_CHAR_ANY_MEANS_3D = 0x00FE
OP_LOCATE_CHAR_ON_FOOT_3D = 0x00FF
OP_LOCATE_CHAR_IN_CAR_3D = 0x0100
OP_IS_WANTED_LEVEL_GREATER = 0x010F
OP_GET_GAME_TIMER = 0x01BD
OP_SUB_INT_LVAR_FROM_INT_LVAR = 0x0062
OP_SET_VAR_INT_TO_LVAR_INT = 0x008A
OP_IS_INT_LVAR_GREATER_THAN_NUMBER_ = 0x0019
OP_ALTER_WANTED_LEVEL_NO_DROP = 0x010E
OP_IS_CAR_DEAD = 0x0119
OP_IS_CHAR_DEAD = 0x0118
OP_SET_CAR_HEADING = 0x0175
OP_ADD_BLIP_FOR_CAR = 0x0186
OP_ADD_BLIP_FOR_COORD = 0x018A
OP_REMOVE_BLIP = 0x0164
OP_MARK_CAR_AS_NO_LONGER_NEEDED = 0x01C3
OP_CREATE_PICKUP = 0x0213
OP_HAS_PICKUP_BEEN_COLLECTED = 0x0214
OP_REMOVE_PICKUP = 0x0215
OP_REQUEST_MODEL = 0x0247
OP_HAS_MODEL_LOADED = 0x0248
OP_MARK_MODEL_AS_NO_LONGER_NEEDED = 0x0249
OP_LOAD_ALL_MODELS_NOW = 0x038B
OP_IS_INT_VAR_GREATER_THAN_NUMBER = 0x0018
OP_PLAYER_MADE_PROGRESS = 0x030C
OP_REGISTER_MISSION_GIVEN = 0x0317
OP_GET_CLOSEST_CAR_NODE = 0x02C1
OP_CREATE_CHAR = 0x009A
OP_CREATE_CHAR_INSIDE_CAR = 0x0129
OP_GIVE_WEAPON_TO_CHAR = 0x01B2
OP_ADD_BLIP_FOR_CHAR = 0x0187
OP_CHANGE_BLIP_COLOUR = 0x0165
OP_TASK_KILL_CHAR_ON_FOOT = 0x05E2
OP_LOCATE_CHAR_ANY_MEANS_2D = 0x00EC
OP_LOCATE_CHAR_ANY_MEANS_CAR_2D = 0x0202
OP_SET_CAR_CRUISE_SPEED = 0x00AD
OP_SET_CAR_DRIVING_STYLE = 0x00AE
OP_CAR_WANDER_RANDOMLY = 0x00A8
OP_MARK_CHAR_AS_NO_LONGER_NEEDED = 0x01C2
OP_CLEAR_ONSCREEN_TIMER = 0x014F
OP_ADD_SCORE = 0x0109
OP_IS_INT_LVAR_EQUAL_TO_NUMBER = 0x0039
OP_IS_INT_VAR_EQUAL_TO_NUMBER = 0x0038
OP_IS_INT_LVAR_GREATER_OR_EQUAL_TO_INT_LVAR = 0x002D
OP_ADD_INT_LVAR_TO_INT_LVAR = 0x005A
OP_SET_ZONE_GANG_STRENGTH = 0x076C
OP_GET_ZONE_GANG_STRENGTH = 0x076D
OP_SET_GANG_WARS_ACTIVE = 0x0879
OP_IS_GANG_WAR_GOING_ON = 0x087A
OP_CAN_TRIGGER_GANG_WAR_WHEN_ON_A_MISSION = 0x08A3
OP_SET_GANG_WARS_TRAINING_MISSION = 0x08AC
OP_SET_ZONE_FOR_GANG_WARS_TRAINING = 0x08B3
OP_SET_SPECIFIC_ZONE_TO_TRIGGER_GANG_WAR = 0x090C
OP_CLEAR_SPECIFIC_ZONES_TO_TRIGGER_GANG_WAR = 0x090D
OP_REGISTER_MISSION_PASSED = 0x0318
OP_IS_CHAR_IN_CAR = 0x00DB
OP_CREATE_OBJECT = 0x0107
OP_DELETE_OBJECT = 0x0108
OP_SET_OBJECT_HEADING = 0x0177
OP_FREEZE_OBJECT_POSITION = 0x0550
OP_START_SCRIPT_FIRE = 0x02CF
OP_REMOVE_SCRIPT_FIRE = 0x02D1
OP_CREATE_FX_SYSTEM = 0x064B
OP_PLAY_FX_SYSTEM = 0x064C
OP_KILL_FX_SYSTEM = 0x0650
OP_IS_SCRIPT_FIRE_EXTINGUISHED = 0x02D0
OP_SET_LVAR_INT_TO_LVAR_INT = 0x0085
OP_CREATE_CHECKPOINT = 0x06D5
OP_DELETE_CHECKPOINT = 0x06D6
OP_CHANGE_BLIP_SCALE = 0x0168
OP_SET_CHAR_ACCURACY = 0x02E2
OP_TASK_STAND_STILL = 0x05BA
OP_HAS_CHAR_BEEN_DAMAGED_BY_CHAR = 0x051A
OP_REQUEST_COLLISION = 0x04E4
OP_CLEAR_AREA_OF_CHARS = 0x042B
OP_IS_POINT_ON_SCREEN = 0x00C2
OP_IS_CHAR_ON_SCREEN = 0x02CB
OP_DELETE_CHAR = 0x009B
OP_TASK_SMART_FLEE_CHAR = 0x05DD
OP_SET_CHAR_HEADING = 0x0173
OP_HAS_CHAR_GOT_WEAPON = 0x0491
OP_SET_CURRENT_CHAR_WEAPON = 0x01B9
OP_ANCHOR_BOAT = 0x0323
OP_GET_AMMO_IN_CHAR_WEAPON = 0x041A
OP_SET_MAX_FIRE_GENERATIONS = 0x0828
OP_GET_NUMBER_OF_FIRES_IN_RANGE = 0x06C3
OP_EXTINGUISH_FIRE_AT_POINT = 0x0980
OP_ADD_VAL_TO_INT_LVAR = 0x000A
OP_ADD_VAL_TO_INT_VAR = 0x0008
OP_CLEAR_ONSCREEN_COUNTER = 0x0151
OP_SET_PED_DENSITY_MULTIPLIER = 0x03DE
OP_SET_CAR_DENSITY_MULTIPLIER = 0x01EB
OP_IS_CHAR_SWIMMING = 0x0965
OP_WARP_CHAR_INTO_CAR = 0x036A
OP_IS_BUTTON_PRESSED = 0x00E1
OP_SUB_VAL_FROM_INT_VAR = 0x000C
"""One float each (the stock script's 222 and 245 uses, read 2026-12-27): stock missions
set 0.0 for a stretch and 1.0 again after it and in their cleanup (the street races set
the cars' to 0.0 at the start, m35)."""
MAX_RESPECT = 100
"""The most respect one mission may give: points of total respect out of 1,000
(``missions.MISSION_RESPECT_TOTAL``); stock missions award 3 to 60 of their 1,339."""
OP_RETURN = 0x0051
OP_GET_AREA_VISIBLE = 0x077E
OP_STORE_SCORE = 0x010B
OP_IS_INT_LVAR_GREATER_THAN_INT_LVAR = 0x001D
BRIEFING_LINE = 40
"""Text lines of a mission: 0 the title, 1..16 the objectives, 41..45 the briefing,
50 the completion quip (outro), 60 the new-contact help."""
OUTRO_LINE = 50
INTRO_LINE = 60
TIME_OUT_LINE = 61
EXTRA_LINE = 100
"""An objective's own further lines (a warning, a fail line): 100 + 4 k + i."""
DRIVING_AVOID_CARS = 2
BLIP_FRIEND = 2  # BLIP_COLOUR_BLUE, the stock friend colour (gta-reversed eBlipColour)
NOT = 0x8000
PICKUP_ONCE = 3
PICKUP_LIFT_M = 0.6
"""A package's centre above the surface it lies on, as the map's other pickups
(``saearth.generate.pickup_writer.LIFT_M``); a height given by hand stays as written."""
WAIT_MS = 0
REGROUP_MS = 8000
"""A takeover's provokers all down and no war: another group after this long."""
PRINT_MS = 6000


def first_number(taken: Sequence[int]) -> int:
    """The registry number for a new mission: the next one after the highest taken."""
    top = max((n for n in taken if FIRST_NUMBER <= n <= LAST_NUMBER), default=FIRST_NUMBER - 1)
    if top >= LAST_NUMBER:
        raise ValueError(f"a map holds at most {LAST_NUMBER - FIRST_NUMBER + 1} missions")
    return top + 1


def text_key(number: int, line: int) -> str:
    """Our text key for line ``line`` of mission ``number``: SAE + 2 + 2 base-36 digits."""

    def b36(n: int) -> str:
        return _B36[n // 36] + _B36[n % 36]

    if not 0 <= number < 36 * 36 or not 0 <= line < 36 * 36:
        raise ValueError("mission number or text line out of range")
    return f"SAE{b36(number)}{b36(line)}"


# ---- validation ---------------------------------------------------------------------


def _point(value: object, where: str, half: float, problems: list[str]) -> bool:
    if not isinstance(value, list | tuple) or len(value) not in (2, 3):
        problems.append(f"{where}: give a position as [x, y] or [x, y, z] in map metres.")
        return False
    if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in value):
        problems.append(f"{where}: the position must be numbers.")
        return False
    if not all(math.isfinite(float(v)) for v in value):
        problems.append(f"{where}: the position must be finite numbers.")
        return False
    if abs(float(value[0])) > half or abs(float(value[1])) > half:
        problems.append(f"{where}: the position is outside the playable map (within {half:g} m).")
        return False
    return True


def _text(value: object, where: str, problems: list[str], *, required: bool = True) -> None:
    if value is None and not required:
        return
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_TEXT:
        problems.append(f"{where}: write 1 to {MAX_TEXT} characters of text.")
        return
    if value != value.strip() or any(not 0x20 <= ord(c) < 0x7F or c in "#~" for c in value):
        problems.append(
            f"{where}: the game text can only hold plain letters, digits and punctuation "
            "(no # or ~, no other alphabets yet), without spaces at either end."
        )


def _number(value: object, lo: float, hi: float, where: str, problems: list[str]) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not lo <= value <= hi:
        problems.append(f"{where}: give a number from {lo:g} to {hi:g}.")


def _models(e: Mapping[str, Any], where: str, problems: list[str]) -> None:
    """An enemies' optional ``models``: 1 to 4 stock ped ids the men take in turn."""
    models = e.get("models")
    if models is None:
        return
    if not isinstance(models, list) or not 1 <= len(models) <= 4:
        problems.append(f"{where} enemies models: a list of 1 to 4 ped ids (or leave it out).")
        return
    for md in models:
        _number(md, 7, 299, f"{where} enemies models", problems)


def _men_models(e: Mapping[str, Any]) -> list[int]:
    """The ped models of a group of enemies, in the order the men take them."""
    return [int(md) for md in e.get("models") or [e["model"]]]


def validate_mission(
    doc: Mapping[str, Any],
    *,
    half: float = 2950.0,
    places: frozenset[str] = frozenset(),
    contacts: frozenset[str] = frozenset(),
    missions_known: frozenset[str] = frozenset(),
    check_refs: bool = True,
    blockers: Any = None,
) -> list[str]:
    """Problems with a mission document, in plain words (empty: valid). ``blockers``
    (``saearth.generate.story_reach.Blockers``, or anything with ``inside(x, y)``) adds a
    problem for every point the player must reach that is inside a building."""
    problems: list[str] = []
    if not isinstance(doc, Mapping):
        return ["A mission is a JSON object."]
    known = {
        "id",
        "number",
        "title",
        "template",
        "contact",
        "start",
        "unlocks_after",
        "time_limit_s",
        "reward",
        "fail",
        "objectives",
        "briefing",
        "outro",
        "props",
        "time_out_text",
        "arm",
    }
    for key in sorted(set(doc) - known):
        problems.append(f"{key}: not a field of a mission (fields: {', '.join(sorted(known))}).")
    mid = doc.get("id")
    if not isinstance(mid, str) or not _ID.fullmatch(mid):
        problems.append(
            "id: write mission: and 1 to 40 of a-z, 0-9 and _ (for example mission:late_delivery)."
        )
    number = doc.get("number")
    if (
        isinstance(number, bool)
        or not isinstance(number, int)
        or not FIRST_NUMBER <= number <= LAST_NUMBER
    ):
        problems.append(
            f"number: a whole number {FIRST_NUMBER} to {LAST_NUMBER} "
            "(the engine gives one when the mission is added)."
        )
    _text(doc.get("title"), "title", problems)
    if doc.get("template", "custom") not in TEMPLATES:
        problems.append(f"template: one of {', '.join(TEMPLATES)}.")
    contact = doc.get("contact")
    if contact is not None:
        if not isinstance(contact, str) or not contact.startswith("contact:"):
            problems.append("contact: a contact id (contact:...) or null.")
        elif check_refs and contact not in contacts:
            problems.append(f"contact: this map has no contact {contact}.")
    start = doc.get("start")
    if not isinstance(start, Mapping) or "at" not in start:
        problems.append('start: give the start as {"at": [x, y]} (and optionally a place id).')
    else:
        _point(start.get("at"), "start.at", half, problems)
        if "heading" in start:
            _number(start["heading"], 0, 360, "start.heading", problems)
        place = start.get("place")
        if place is not None and check_refs and place not in places:
            problems.append(f"start.place: this map has no story place {place}.")
    after = doc.get("unlocks_after", [])
    if not isinstance(after, list) or not all(
        isinstance(a, str) and _ID.fullmatch(a) for a in after
    ):
        problems.append("unlocks_after: a list of mission ids.")
    elif check_refs:
        for a in after:
            if a == mid:
                problems.append("unlocks_after: a mission cannot wait for itself.")
            elif a not in missions_known:
                problems.append(f"unlocks_after: this map has no mission {a}.")
    briefing = doc.get("briefing", [])
    if not isinstance(briefing, list) or len(briefing) > MAX_BRIEFING:
        problems.append(f"briefing: a list of 0 to {MAX_BRIEFING} lines.")
    else:
        for j, line in enumerate(briefing, start=1):
            _text(line, f"briefing line {j}", problems)
    _text(doc.get("outro"), "outro", problems, required=False)
    _text(doc.get("time_out_text"), "time_out_text", problems, required=False)
    props = doc.get("props", [])
    if not isinstance(props, list) or len(props) > MAX_PROPS:
        problems.append(f"props: a list of 0 to {MAX_PROPS} props.")
    else:
        for j, pr in enumerate(props, start=1):
            w = f"prop {j}"
            if not isinstance(pr, Mapping) or pr.get("prop") not in PROPS:
                problems.append(f"{w}: give the prop as one of {', '.join(PROPS)}.")
                continue
            _point(pr.get("at"), f"{w} at", half, problems)
            _number(pr.get("heading", 0), -360, 360, f"{w} heading", problems)
            n_obs = (
                len(doc.get("objectives") or ()) if isinstance(doc.get("objectives"), list) else 1
            )
            _number(pr.get("objective", 1), 1, max(1, n_obs), f"{w} objective", problems)
    arm = doc.get("arm")
    if arm is not None:
        if not isinstance(arm, Mapping) or arm.get("weapon") not in ARM_SLOTS:
            problems.append(
                f'arm: {{"weapon": one of {", ".join(ARM_SLOTS)}, "ammo": rounds}} '
                "(or leave it out)."
            )
        else:
            _number(arm.get("ammo"), 1, MAX_ARM_AMMO, "arm ammo", problems)
    _number(doc.get("time_limit_s", 0), 0, 3600, "time_limit_s", problems)
    reward = doc.get("reward", {})
    if not isinstance(reward, Mapping) or set(reward) - {"money", "respect"}:
        problems.append('reward: {"money": amount, "respect": points (optional)}.')
    else:
        _number(reward.get("money", 0), 0, 1_000_000, "reward.money", problems)
        _number(reward.get("respect", 0), 0, MAX_RESPECT, "reward.respect", problems)
    fail = doc.get("fail", [])
    if not isinstance(fail, list) or not all(f in FAIL_KINDS for f in fail):
        problems.append(f"fail: a list of {', '.join(FAIL_KINDS)} (wasted and busted always fail).")
    elif "time_out" in fail and not doc.get("time_limit_s"):
        problems.append("fail: time_out needs time_limit_s above 0.")
    objectives = doc.get("objectives")
    if not isinstance(objectives, list) or not 1 <= len(objectives) <= MAX_OBJECTIVES:
        problems.append(f"objectives: a list of 1 to {MAX_OBJECTIVES} objectives.")
        return problems
    has_vehicle = False
    for k, ob in enumerate(objectives, start=1):
        w = f"objective {k}"
        if not isinstance(ob, Mapping) or ob.get("type") not in OBJECTIVES:
            problems.append(f"{w}: give a type, one of {', '.join(OBJECTIVES)}.")
            continue
        kind = ob["type"]
        _text(ob.get("text"), f"{w} text", problems)
        if kind in ("go_to", "collect", "deliver", "defend", "ambush", "shop"):
            _point(ob.get("at"), f"{w} at", half, problems)
        if kind == "shop":
            if ob.get("service") not in SHOP_SERVICES:
                problems.append(f"{w} service: one of {', '.join(SHOP_SERVICES)}.")
            if ob.get("pick") is not None and not isinstance(ob.get("pick"), str):
                problems.append(f"{w} pick: the id of the shop's spot, or leave it out.")
        if kind in ("go_to", "deliver"):
            _number(ob.get("radius", 4), 2, 50, f"{w} radius", problems)
            _number(ob.get("wanted", 0), 0, 6, f"{w} wanted", problems)
        if kind in ("go_to", "deliver", "collect", "destroy", "ambush"):
            _number(ob.get("pay", 0), 0, 100_000, f"{w} pay", problems)
        if kind in ("destroy", "ambush"):
            _number(ob.get("wanted", 0), 0, 6, f"{w} wanted", problems)
        if kind == "ambush":
            _number(ob.get("radius", 40), 15, 60, f"{w} radius", problems)
            e = ob.get("enemies")
            if not isinstance(e, Mapping):
                problems.append(
                    f'{w}: give the enemies as {{"model": ped id, "count": n, "weapon": name}}.'
                )
            else:
                _number(e.get("model"), 7, 299, f"{w} enemies model", problems)
                _number(e.get("count", 4), 1, 8, f"{w} enemies count", problems)
                if e.get("weapon", "pistol") not in WEAPONS:
                    problems.append(f"{w} enemies weapon: one of {', '.join(WEAPONS)}.")
            ea = ob.get("enemies_at")
            if ea is not None:
                if not isinstance(ea, list) or not 1 <= len(ea) <= 8:
                    problems.append(f"{w} enemies_at: a list of 1 to 8 points (or leave it out).")
                else:
                    for j, q in enumerate(ea, start=1):
                        _point(q, f"{w} enemies_at {j}", half, problems)
        if kind == "defend":
            _number(ob.get("radius", 20), 5, 60, f"{w} radius", problems)
            a = ob.get("attackers")
            if not isinstance(a, Mapping):
                problems.append(
                    f'{w}: give the attackers as {{"model": ped id, "count": n, "weapon": name}}.'
                )
            else:
                _number(a.get("model"), 7, 299, f"{w} attackers model", problems)
                _number(a.get("count", 3), 1, 8, f"{w} attackers count", problems)
                if a.get("weapon", "pistol") not in WEAPONS:
                    problems.append(f"{w} attackers weapon: one of {', '.join(WEAPONS)}.")
            pr = ob.get("protect")
            if pr is not None:
                if not isinstance(pr, Mapping) or len(pr) != 1 or not set(pr) <= {"ped", "vehicle"}:
                    problems.append(
                        f'{w} protect: {{"ped": id}} or {{"vehicle": {{"model": id}}}}.'
                    )
                elif "ped" in pr:
                    _number(pr["ped"], 7, 299, f"{w} protect ped", problems)
                elif not isinstance(pr["vehicle"], Mapping):
                    problems.append(f'{w} protect: {{"vehicle": {{"model": id}}}}.')
                else:
                    _number(pr["vehicle"].get("model"), 400, 611, f"{w} protect vehicle", problems)
                    has_vehicle = True
        if kind == "chase":
            _number(ob.get("driver", 7), 7, 299, f"{w} driver", problems)
            _number(ob.get("speed", 25), 8, 50, f"{w} speed", problems)
            _number(ob.get("escape_m", 300), 100, 800, f"{w} escape_m", problems)
        if kind == "collect":
            _number(ob.get("pickup_model", 1210), 300, 19999, f"{w} pickup_model", problems)
            _number(ob.get("wanted", 0), 0, 6, f"{w} wanted", problems)
            if ob.get("count_text") is not None:
                _text(ob["count_text"], f"{w} count_text", problems)
        if kind in ("destroy", "chase"):
            v = ob.get("vehicle")
            if not isinstance(v, Mapping):
                problems.append(f'{w}: give the vehicle as {{"model": id, "at": [x, y]}}.')
            else:
                _number(v.get("model"), 400, 611, f"{w} vehicle model", problems)
                _point(v.get("at"), f"{w} vehicle at", half, problems)
                _number(v.get("heading", 0), -360, 360, f"{w} vehicle heading", problems)
                has_vehicle = True
        if kind in ("survive", "defend"):
            _number(ob.get("seconds"), 5, 600, f"{w} seconds", problems)
        if kind == "get_vehicle":
            v = ob.get("vehicle")
            if not isinstance(v, Mapping):
                problems.append(f'{w}: give the vehicle as {{"model": id, "at": [x, y]}}.')
            else:
                _number(v.get("model"), 400, 611, f"{w} vehicle model", problems)
                _point(v.get("at"), f"{w} vehicle at", half, problems)
                _number(v.get("heading", 0), -360, 360, f"{w} vehicle heading", problems)
            _number(ob.get("leave_s", 0), 0, 120, f"{w} leave_s", problems)
            for t_key in ("warn_text", "left_text", "wrecked_text"):
                _text(ob.get(t_key), f"{w} {t_key}", problems, required=False)
            if isinstance(v, Mapping) and "board_from" in v:
                if v.get("model") not in BOATS:
                    problems.append(f"{w} vehicle board_from: only a boat is boarded from a bank.")
                else:
                    _point(v.get("board_from"), f"{w} vehicle board_from", half, problems)
            if "keep_until" in ob:
                if not ob.get("leave_s"):
                    problems.append(f"{w} keep_until: needs leave_s above 0.")
                _number(ob["keep_until"], k + 1, len(objectives), f"{w} keep_until", problems)
        if kind in ("chase", "defend"):
            pr = ob.get("protect")
            v = (
                ob.get("vehicle")
                if kind == "chase"
                else (pr.get("vehicle") if isinstance(pr, Mapping) else None)
            )
            if isinstance(v, Mapping) and v.get("model") in BOATS:
                problems.append(f"{w}: a boat cannot be chased or defended (only a car).")
        if kind == "course":
            pts = ob.get("points")
            if not isinstance(pts, list) or not 2 <= len(pts) <= 40:
                problems.append(f"{w} points: a list of 2 to 40 checkpoints.")
            else:
                for j, q in enumerate(pts, start=1):
                    _point(q, f"{w} point {j}", half, problems)
                laps = ob.get("laps", 1)
                _number(laps, 1, 5, f"{w} laps", problems)
                if (
                    isinstance(laps, int)
                    and not isinstance(laps, bool)
                    and len(pts) * laps > MAX_COURSE_STOPS
                ):
                    problems.append(
                        f"{w} laps: {len(pts)} checkpoints times {laps} laps is over "
                        f"{MAX_COURSE_STOPS}; give fewer checkpoints or laps."
                    )
            _number(ob.get("radius", 8), 3, 30, f"{w} radius", problems)
            if ob.get("on_water") not in (None, True, False):
                problems.append(f"{w} on_water: true or false.")
            elif ob.get("on_water") and not ob.get("in_vehicle"):
                problems.append(
                    f"{w} on_water: a course on the water is run in a boat (in_vehicle)."
                )
            secs = ob.get("seconds", 0)
            if secs:
                _number(secs, 10, 1800, f"{w} seconds", problems)
                if doc.get("time_limit_s"):
                    problems.append(
                        f"{w} seconds: a timed course and a mission time limit cannot both run."
                    )
        if kind == "hunt":
            area = ob.get("area")
            if not isinstance(area, Mapping):
                problems.append(f'{w}: give the area as {{"at": [x, y], "radius": metres}}.')
            else:
                _point(area.get("at"), f"{w} area at", half, problems)
                _number(area.get("radius"), 30, 600, f"{w} area radius", problems)
            ta = ob.get("targets_at")
            if not isinstance(ta, list) or not 1 <= len(ta) <= 8:
                problems.append(f"{w} targets_at: a list of 1 to 8 points.")
            else:
                for j, q in enumerate(ta, start=1):
                    _point(q, f"{w} targets_at {j}", half, problems)
            e = ob.get("enemies")
            if not isinstance(e, Mapping):
                problems.append(f'{w}: give the enemies as {{"model": ped id, "weapon": name}}.')
            else:
                _number(e.get("model"), 7, 299, f"{w} enemies model", problems)
                if e.get("weapon", "pistol") not in WEAPONS:
                    problems.append(f"{w} enemies weapon: one of {', '.join(WEAPONS)}.")
            _number(ob.get("accuracy", 50), 0, 100, f"{w} accuracy", problems)
            _number(ob.get("reveal_m", 40), 10, 150, f"{w} reveal_m", problems)
            _number(ob.get("notice_m", 30), 0, 150, f"{w} notice_m", problems)
            if ob.get("face_at") is not None:
                _point(ob["face_at"], f"{w} face_at", half, problems)
            n_men = len(ta) if isinstance(ta, list) else 1
            _number(ob.get("lookouts", 0), 0, max(0, n_men - 1), f"{w} lookouts", problems)
            if ob.get("lookouts") and ob.get("face_at") is None:
                problems.append(f"{w} lookouts: give face_at, the point they turn away from.")
            if ob.get("marker", "area") not in ("area", "point"):
                problems.append(f"{w} marker: area (a big blip) or point (a plain blip).")
            if isinstance(e, Mapping):
                _models(e, w, problems)
        if kind == "escape":
            _point(ob.get("at"), f"{w} at", half, problems)
            _number(ob.get("radius", 8), 4, 30, f"{w} radius", problems)
            e = ob.get("enemies")
            if not isinstance(e, Mapping):
                problems.append(f'{w}: give the enemies as {{"model": ped id, "weapon": name}}.')
            else:
                _number(e.get("model"), 7, 299, f"{w} enemies model", problems)
                if e.get("weapon", "pistol") not in WEAPONS:
                    problems.append(f"{w} enemies weapon: one of {', '.join(WEAPONS)}.")
                _models(e, w, problems)
            if ob.get("then_weapon", "pistol") not in WEAPONS:
                problems.append(f"{w} then_weapon: one of {', '.join(WEAPONS)}.")
            ea = ob.get("enemies_at")
            if not isinstance(ea, list) or not 1 <= len(ea) <= 8:
                problems.append(f"{w} enemies_at: a list of 1 to 8 points.")
            else:
                for j, q in enumerate(ea, start=1):
                    _point(q, f"{w} enemies_at {j}", half, problems)
                first = ob.get("first", len(ea))
                _number(first, 1, len(ea), f"{w} first", problems)
                if isinstance(first, int) and first < len(ea):
                    _number(ob.get("then_m"), 20, 1000, f"{w} then_m", problems)
            _number(ob.get("accuracy", 30), 0, 100, f"{w} accuracy", problems)
        if kind == "burn":
            ta = ob.get("targets_at")
            if not isinstance(ta, list) or not 1 <= len(ta) <= 8:
                problems.append(f"{w} targets_at: a list of 1 to 8 points.")
            else:
                for j, q in enumerate(ta, start=1):
                    _point(q, f"{w} targets_at {j}", half, problems)
            _number(ob.get("heading", 0), -360, 360, f"{w} heading", problems)
            _number(ob.get("catch_m", 4), 2, 8, f"{w} catch_m", problems)
            if ob.get("weapon", "molotov") not in FIRE_WEAPONS:
                problems.append(f"{w} weapon: one of {', '.join(FIRE_WEAPONS)}.")
            _number(ob.get("ammo", 10), 1, 9999, f"{w} ammo", problems)
            _number(ob.get("wanted", 0), 0, 6, f"{w} wanted", problems)
            for t_key in ("arrive_text", "out_text", "count_text"):
                _text(ob.get(t_key), f"{w} {t_key}", problems, required=False)
            guards = ob.get("guards")
            spawn = list(ob.get("guards_at") or []) + list(ob.get("reinforce_at") or [])
            for key in ("guards_at", "reinforce_at"):
                pts = ob.get(key)
                if pts is None:
                    continue
                if not isinstance(pts, list) or len(pts) > 8:
                    problems.append(f"{w} {key}: a list of 0 to 8 points (or leave it out).")
                else:
                    for j, q in enumerate(pts, start=1):
                        _point(q, f"{w} {key} {j}", half, problems)
            if guards is not None:
                if not isinstance(guards, Mapping):
                    problems.append(
                        f'{w} guards: {{"model": ped id, "weapon": name, "accuracy": 0..100}}.'
                    )
                else:
                    _number(guards.get("model"), 7, 299, f"{w} guards model", problems)
                    if guards.get("weapon", "pistol") not in WEAPONS:
                        problems.append(f"{w} guards weapon: one of {', '.join(WEAPONS)}.")
                    _number(guards.get("accuracy", 30), 0, 100, f"{w} guards accuracy", problems)
            elif spawn:
                problems.append(f"{w} guards: give the guards (model, weapon) for their points.")
        if kind == "take_over_zone":
            _point(ob.get("at"), f"{w} at", half, problems)
            if ob.get("gang", "ballas") not in WAR_GANGS:
                problems.append(
                    f"{w} gang: ballas or vagos (the only gangs a stock war is fought against)."
                )
            _number(ob.get("strength", 25), 5, 100, f"{w} strength", problems)
            _number(ob.get("provokers", 4), 3, 6, f"{w} provokers", problems)
            z = ob.get("zone")
            if z is not None and (not isinstance(z, str) or not ZONE_LABEL.fullmatch(z)):
                problems.append(f"{w} zone: a zone label of 1 to 7 of A-Z, 0-9 and _.")
            pa = ob.get("provokers_at")
            if pa is not None:
                if not isinstance(pa, list) or not 3 <= len(pa) <= 6:
                    problems.append(f"{w} provokers_at: a list of 3 to 6 points (or leave it out).")
                else:
                    for j, q in enumerate(pa, start=1):
                        _point(q, f"{w} provokers_at {j}", half, problems)
    if isinstance(fail, list) and "vehicle_destroyed" in fail and not has_vehicle:
        problems.append(
            "fail: vehicle_destroyed needs a chase objective's car or a defended vehicle."
        )
    if blockers is not None and not problems:
        for where, (x, y) in reach_points(doc):
            if blockers.inside(x, y) is not None:
                problems.append(
                    f"{where}: the point ({x:.1f}, {y:.1f}) is inside a building, where the "
                    "player cannot reach it; move it outside, for example to the side of "
                    "the building that faces the street."
                )
    return problems


def objective_pay(doc: Mapping[str, Any]) -> int:
    """The money a document's objectives add to its reward when it is passed (the
    compiled script pays exactly this plus ``reward.money``, once per pass)."""
    total = 0
    for ob in doc.get("objectives") or ():
        if isinstance(ob, Mapping) and ob.get("type") in PAYING_OBJECTIVES:
            total += int(ob.get("pay", 0) or 0)
    return total


def _heading_to(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Game heading (degrees, 0 north, 90 west) from a towards b."""
    return round(math.degrees(math.atan2(-(b[0] - a[0]), b[1] - a[1])) % 360.0, 1)


def contact_spot(x: float, y: float, heading: float) -> tuple[float, float]:
    """Where a mission's contact stands: ``CONTACT_STEP_M`` to the left of the way the
    start faces."""
    a = math.radians(float(heading) + 90.0)
    return x - CONTACT_STEP_M * math.sin(a), y + CONTACT_STEP_M * math.cos(a)


def reach_points(doc: Mapping[str, Any]) -> list[tuple[str, tuple[float, float]]]:
    """Every point of a (valid) mission the player must reach or that the script puts a
    person or car on: (where, (x, y)), in document order."""
    out: list[tuple[str, tuple[float, float]]] = []

    def xy(v: Sequence[Any]) -> tuple[float, float]:
        return float(v[0]), float(v[1])

    start = doc["start"]
    sx, sy = xy(start["at"])
    out.append(("start.at", (sx, sy)))
    if doc.get("contact"):
        out.append(
            ("the contact beside the start", contact_spot(sx, sy, start.get("heading", 0) or 0))
        )
    for k, ob in enumerate(doc["objectives"], start=1):
        w = f"objective {k}"
        if "at" in ob:
            out.append((f"{w} at", xy(ob["at"])))
        if isinstance(ob.get("vehicle"), Mapping) and "at" in ob["vehicle"]:
            out.append((f"{w} vehicle at", xy(ob["vehicle"]["at"])))
        for j, q in enumerate(ob.get("provokers_at") or (), start=1):
            out.append((f"{w} provokers_at {j}", xy(q)))
        for j, q in enumerate(ob.get("enemies_at") or (), start=1):
            out.append((f"{w} enemies_at {j}", xy(q)))
        for j, q in enumerate(ob.get("targets_at") or (), start=1):
            out.append((f"{w} targets_at {j}", xy(q)))
        for key in ("guards_at", "reinforce_at"):
            for j, q in enumerate(ob.get(key) or (), start=1):
                out.append((f"{w} {key} {j}", xy(q)))
        for j, q in enumerate(ob.get("points") or (), start=1):
            out.append((f"{w} point {j}", xy(q)))
    for j, pr in enumerate(doc.get("props") or (), start=1):
        out.append((f"prop {j} at", xy(pr["at"])))
    return out


PERSON = "person"
VEHICLE = "vehicle"
BOAT = "boat"
"""A boat the script makes: put afloat by the build (``compile_mission``'s ``water``),
never moved as a car is."""
ON_WATER = "on_water"
"""A checkpoint on the water: at the water's surface, checked by the build."""


@dataclass(frozen=True)
class PlacedPoint:
    """A point of a (valid) mission the script puts something on or the player must
    reach: where it is in plain words, its key path in the document, what stands there
    (``PERSON``: a marker, a pickup or a person; ``VEHICLE``: a car the script makes),
    a car's heading (game degrees, 0 north) and whether its height was given by hand."""

    where: str
    path: tuple[str | int, ...]
    x: float
    y: float
    kind: str = PERSON
    heading: float = 0.0
    given_z: bool = False


def placed_points(doc: Mapping[str, Any]) -> list[PlacedPoint]:
    """Every point of a (valid) mission the compiled script uses as given (the start
    marker, objective markers and pickups, cars, gang members and enemies), in document
    order. The contact beside the start is not one: it follows the start
    (``contact_spot``)."""
    out: list[PlacedPoint] = []

    def add(where: str, path: tuple[str | int, ...], v: Sequence[Any], **kw: Any) -> None:
        out.append(PlacedPoint(where, path, float(v[0]), float(v[1]), given_z=len(v) == 3, **kw))

    add("start.at", ("start", "at"), doc["start"]["at"])
    for k, ob in enumerate(doc["objectives"]):
        w = f"objective {k + 1}"
        if "at" in ob:
            protect = ob.get("protect") if ob.get("type") == "defend" else None
            if isinstance(protect, Mapping) and isinstance(protect.get("vehicle"), Mapping):
                heading = float(protect["vehicle"].get("heading", 0.0) or 0.0)
                add(f"{w} at", ("objectives", k, "at"), ob["at"], kind=VEHICLE, heading=heading)
            else:
                add(f"{w} at", ("objectives", k, "at"), ob["at"])
        v = ob.get("vehicle")
        if isinstance(v, Mapping) and "at" in v:
            heading = float(v.get("heading", 0.0) or 0.0)
            path = ("objectives", k, "vehicle", "at")
            what = BOAT if v.get("model") in BOATS else VEHICLE
            add(f"{w} vehicle at", path, v["at"], kind=what, heading=heading)
        for key in ("provokers_at", "enemies_at", "targets_at", "guards_at", "reinforce_at"):
            for j, q in enumerate(ob.get(key) or ()):
                add(f"{w} {key} {j + 1}", ("objectives", k, key, j), q)
        on_water = ob.get("type") == "course" and bool(ob.get("on_water"))
        for j, q in enumerate(ob.get("points") or ()):
            where = ("objectives", k, "points", j)
            add(f"{w} point {j + 1}", where, q, kind=ON_WATER if on_water else PERSON)
    for j, pr in enumerate(doc.get("props") or ()):
        add(f"prop {j + 1} at", ("props", j, "at"), pr["at"])
    return out


def with_points(
    doc: Mapping[str, Any], moved: Mapping[tuple[str | int, ...], Sequence[float]]
) -> dict[str, Any]:
    """A copy of the document with the points at the given key paths (``placed_points``)
    set to new values; the document itself is left as it is."""
    out: dict[str, Any] = copy.deepcopy(dict(doc))
    for path, value in moved.items():
        node: Any = out
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = [float(v) for v in value]
    return out


# ---- compiling ----------------------------------------------------------------------


@dataclass(frozen=True)
class Compiled:
    entry: m.MissionEntry | None
    text: dict[str, str] = field(default_factory=dict)
    problems: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


def _xyz(
    at: Sequence[float], ground: Callable[[float, float], float] | None
) -> tuple[float, float, float]:
    x, y = float(at[0]), float(at[1])
    if len(at) == 3:
        return x, y, float(at[2])
    return x, y, (float(ground(x, y)) if ground is not None else 0.0)


def _footprint(
    x: float, y: float, heading: float, box: tuple[float, float, float, float]
) -> list[tuple[float, float]]:
    """The middle and the four corners of a model's collision box across, turned by
    the game heading (degrees, counter-clockwise from north) and put at (x, y)."""
    a = math.radians(heading)
    ca, sa = math.cos(a), math.sin(a)
    x0, y0, x1, y1 = box
    pts = [(0.0, 0.0), (x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [(x + px * ca - py * sa, y + px * sa + py * ca) for px, py in pts]


def _prop_z(
    points: Sequence[tuple[float, float]], ground: Callable[[float, float], float] | None
) -> float:
    """The height a prop's bottom goes to: the lowest built ground under its footprint,
    sunk ``PROP_SINK_M`` (0.0 without a ground, a dry run)."""
    if ground is None:
        return 0.0
    return round(min(float(ground(px, py)) for px, py in points) - PROP_SINK_M, 2)


CONTACT_STEP_M = 2.0
"""The contact stands this far beside the start marker, to the left of the way the start
faces (``start.heading``, game degrees, 0 north: out of the door), turned towards it."""


def _start_trigger(
    doc: Mapping[str, Any],
    number: int,
    title: str,
    ground: Callable[[float, float], float] | None,
    contacts: Mapping[str, int] | None = None,
    contact_icons: Mapping[str, int] | None = None,
    intro_key: str | None = None,
) -> m.PlaceTrigger:
    x, y, z = _xyz(doc["start"]["at"], ground)
    after = tuple(sorted(doc.get("unlocks_after", ())))
    cid = str(doc.get("contact") or "")
    model = (contacts or {}).get(cid)
    sprite = (contact_icons or {}).get(cid) or icon_for(doc)
    if model is None:
        return m.PlaceTrigger(
            title_key=title, x=x, y=y, z=z, after=after, sprite=sprite, intro_key=intro_key
        )
    heading = float(doc["start"].get("heading", 0.0) or 0.0)
    px, py = contact_spot(x, y, heading)
    pz = float(ground(px, py)) if ground is not None and len(doc["start"]["at"]) < 3 else z
    ped = (round(px, 2), round(py, 2), round(pz, 2), (heading + 270.0) % 360.0)
    return m.PlaceTrigger(
        title_key=title,
        x=x,
        y=y,
        z=z,
        after=after,
        ped_model=int(model),
        ped=ped,
        sprite=sprite,
        intro_key=intro_key,
    )


def contact_icon(name: object, first: Mapping[str, Any] | None) -> int:
    """A contact's radar icon: the stock letter where the name starts with one the game
    has (``CONTACT_LETTERS``), else the icon of the contact's first mission
    (``icon_for``); the question mark without either."""
    letter = str(name or "").strip()[:1].upper()
    if letter in CONTACT_LETTERS:
        return CONTACT_LETTERS[letter]
    return icon_for(first) if first is not None else ICON_OTHER


def story_order(docs: Mapping[str, Mapping[str, Any]], first: Sequence[str] = ()) -> list[str]:
    """The missions in the order they can be played: a mission after every mission it
    waits for; among those ready at the same time, the order of ``first`` (the
    generated chain), then by number and id. Missions caught in a loop of waits come
    last, by number."""
    rank = {k: j for j, k in enumerate(first)}

    def key(k: str) -> tuple[int, int, str]:
        return (rank.get(k, len(rank)), int(docs[k].get("number", 0) or 0), k)

    waits = {
        k: {str(a) for a in d.get("unlocks_after", ()) if str(a) in docs and str(a) != k}
        for k, d in docs.items()
    }
    done: list[str] = []
    seen: set[str] = set()
    while len(done) < len(docs):
        ready = [k for k in docs if k not in seen and waits[k] <= seen]
        if not ready:
            done += sorted((k for k in docs if k not in seen), key=key)
            break
        nxt = min(ready, key=key)
        done.append(nxt)
        seen.add(nxt)
    return done


def contact_icons(
    docs: Mapping[str, Mapping[str, Any]],
    names: Mapping[str, object],
    first: Sequence[str] = (),
) -> dict[str, int]:
    """Each contact's radar icon (``contact_icon``), the first mission being the
    contact's earliest in ``story_order``."""
    out: dict[str, int] = {}
    for mid in story_order(docs, first):
        cid = docs[mid].get("contact")
        if cid and str(cid) not in out:
            out[str(cid)] = contact_icon(names.get(str(cid)), docs[mid])
    return out


def icon_for(doc: Mapping[str, Any]) -> int:
    """The stock radar icon of a mission by its kind (``ICONS``); an errand shows the
    icon of its shop."""
    template = str(doc.get("template", "custom"))
    if template == "errand":
        services = [
            str(ob.get("service"))
            for ob in doc.get("objectives", ())
            if isinstance(ob, Mapping) and ob.get("type") == "shop"
        ]
        return SHOP_ICONS.get(services[0], ICON_OTHER) if services else ICON_OTHER
    if template == "takeover":
        gangs = [
            str(ob.get("gang", "ballas"))
            for ob in doc.get("objectives", ())
            if isinstance(ob, Mapping) and ob.get("type") == "take_over_zone"
        ]
        if gangs and gangs[0] in TAKEOVER_ICONS:
            return TAKEOVER_ICONS[gangs[0]]
        return ICON_OTHER
    return ICONS.get(template, ICON_OTHER)


def effective_missions(
    base: Mapping[str, Mapping[str, Any]], edits: Sequence[Any]
) -> dict[str, dict[str, Any]]:
    """The map's mission documents by id, in id order: the generated story (``base``,
    ``saearth.generate.story``) with the override log's ``story_missions`` edits replayed
    over it, so hand edits and removals of generated missions survive regeneration and
    hand-added missions are never touched (rule 7). A mission that waits for a removed
    generated mission waits for what that one waited for instead."""
    import copy

    from saearth.edits.log import replay

    mine = [e for e in edits if getattr(e, "layer", None) == LAYER]
    start = {k: copy.deepcopy(dict(v)) for k, v in base.items()}
    found = replay({LAYER: start}, mine).features.get(LAYER, {})
    out = {k: {**copy.deepcopy(v), "id": k} for k, v in sorted(found.items())}

    def through(mid: str, seen: frozenset[str]) -> list[str]:
        # A generated mission removed by hand passes its own wait on, so the chain
        # after it stays whole.
        if mid in out or mid not in base or mid in seen:
            return [mid] if mid in out or mid not in base else []
        return [w for a in base[mid].get("unlocks_after", ()) for w in through(a, seen | {mid})]

    for doc in out.values():
        after = doc.get("unlocks_after")
        if isinstance(after, list) and any(a in base and a not in out for a in after):
            doc["unlocks_after"] = sorted({w for a in after for w in through(str(a), frozenset())})
    return out


def pass_on_waits(
    original: Mapping[str, Mapping[str, Any]], kept: set[str] | frozenset[str]
) -> dict[str, list[str]]:
    """What each kept mission waits for when some of ``original`` are left out: a
    mission left out passes its own wait on (to what it waited for), so the chain after
    it stays whole. Only kept missions whose waits change are returned."""

    def through(mid: str, seen: frozenset[str]) -> list[str]:
        if mid in kept or mid not in original:
            return [mid]
        if mid in seen:
            return []
        after = original[mid].get("unlocks_after", ())
        return [w for a in after for w in through(str(a), seen | {mid})]

    out: dict[str, list[str]] = {}
    for mid in sorted(kept):
        if mid not in original:
            continue
        after = [str(a) for a in original[mid].get("unlocks_after", ())]
        if any(a in original and a not in kept for a in after):
            out[mid] = sorted({w for a in after for w in through(a, frozenset({mid}))})
    return out


def swap_in_chain(docs: Mapping[str, Mapping[str, Any]], a: str, b: str) -> dict[str, list[str]]:
    """Missions ``a`` and ``b`` trade places in the chain: each takes what the other
    waited for, and whatever waited for one now waits for the other. Returns the new
    ``unlocks_after`` of every mission whose waits change."""

    def swap(k: str) -> str:
        return b if k == a else a if k == b else k

    out: dict[str, list[str]] = {}
    for mid, doc in docs.items():
        source = docs[b] if mid == a else docs[a] if mid == b else doc
        after = sorted({swap(str(x)) for x in source.get("unlocks_after", ())} - {mid})
        if after != sorted(str(x) for x in doc.get("unlocks_after", ())):
            out[mid] = after
    return out


class ZoneFinder:
    """The zone label at a point: the smallest zone box holding it (then by id), or
    None, as the game shows zones. ``zones`` are zone-plan boxes (``x1``, ``y1``,
    ``x2``, ``y2``, ``label``). ``box`` gives the label with that box's corners."""

    def __init__(self, zones: Sequence[Any]) -> None:
        self.boxes = sorted(
            zones, key=lambda z: ((z.x2 - z.x1) * (z.y2 - z.y1), str(getattr(z, "id", z.label)))
        )

    def box(self, x: float, y: float) -> tuple[str, tuple[float, float, float, float]] | None:
        for z in self.boxes:
            if z.x1 <= x <= z.x2 and z.y1 <= y <= z.y2:
                return str(z.label), (float(z.x1), float(z.y1), float(z.x2), float(z.y2))
        return None

    def __call__(self, x: float, y: float) -> str | None:
        found = self.box(x, y)
        return found[0] if found else None


def zone_finder(zones: Sequence[Any]) -> ZoneFinder:
    """``ZoneFinder`` over the map's zone-plan boxes."""
    return ZoneFinder(zones)


def _afloat(doc: Mapping[str, Any], water: Any) -> tuple[Mapping[str, Any], list[str], list[str]]:
    """(the document with its boats afloat and its checkpoints on the water at the
    heights ``water`` gives (``compile_mission``), notes, problems): the problems leave
    the mission out (a boat that does not float, a course no boat can run). A document
    with nothing on the water comes back as it is."""
    boats: list[int] = []
    courses: list[int] = []
    for k, ob in enumerate(doc["objectives"]):
        v = ob.get("vehicle")
        if isinstance(v, Mapping) and v.get("model") in BOATS and len(v["at"]) < 3:
            boats.append(k)
        on_water = ob.get("type") == "course" and ob.get("on_water")
        if on_water and any(len(q) < 3 for q in ob["points"]):
            courses.append(k)
    if not boats and not courses:
        return doc, [], []
    if water is None:
        return doc, ["boats and checkpoints on the water stand at the ground's height in a "
                     "dry run; the build puts them on the water"], []  # fmt: skip
    out: dict[str, Any] = copy.deepcopy(dict(doc))
    problems: list[str] = []
    notes: list[str] = []
    for k in boats:
        v = out["objectives"][k]["vehicle"]
        x, y = float(v["at"][0]), float(v["at"][1])
        # The first checkpoint of the course it is taken on, if one follows.
        toward = next((out["objectives"][j]["points"][0] for j in courses if j > k), None)
        got = water.place_boat(
            int(v["model"]), x, y, float(v.get("heading", 0.0) or 0.0), v.get("board_from"),
            toward,
        )  # fmt: skip
        if isinstance(got, str):
            problems.append(f"objective {k + 1}: {got}.")
            continue
        if math.hypot(got[0] - x, got[1] - y) > 0.5:
            notes.append(
                f"objective {k + 1}: the boat moved {math.hypot(got[0] - x, got[1] - y):.0f} m "
                f"to ({got[0]:.0f}, {got[1]:.0f}) to float"
            )
        v["at"] = [float(got[0]), float(got[1]), float(got[2])]
    for k in courses:
        ob = out["objectives"][k]
        # The boat the course starts from: the last one put afloat before it.
        start = next(
            (out["objectives"][j]["vehicle"]["at"] for j in sorted(boats, reverse=True) if j < k),
            None,
        )
        got_pts = water.course(ob["points"], start)
        if isinstance(got_pts, str):
            problems.append(f"objective {k + 1}: {got_pts}.")
            continue
        if len(got_pts) != len(ob["points"]):
            notes.append(
                f"objective {k + 1}: {len(got_pts) - len(ob['points'])} checkpoint(s) put in "
                "to keep the course off the shallows"
            )
        ob["points"] = [[float(c) for c in p] for p in got_pts]
    return out, notes, problems


def _woods_span(doc: Mapping[str, Any]) -> frozenset[int]:
    """The objectives (numbered from 1) through which no walkers are made
    (``WOODS_KINDS``): from the one after the go_to that leads to the first hunt or
    escape (the drive out; that objective itself when no go_to comes first) up to a
    deliver back to the mission's start, else to the end. Empty without a hunt or
    escape."""
    obs = list(doc.get("objectives") or ())
    crew = next((k for k, ob in enumerate(obs, start=1) if ob["type"] in WOODS_KINDS), None)
    if crew is None:
        return frozenset()
    drives = [k for k, ob in enumerate(obs[: crew - 1], start=1) if ob["type"] == "go_to"]
    first = drives[-1] + 1 if drives else crew
    start: Sequence[Any] = (doc.get("start") or {}).get("at") or ()
    last = len(obs)
    for k in range(crew + 1, len(obs) + 1):
        ob = obs[k - 1]
        if ob["type"] == "deliver" and len(start) >= 2:
            d = math.hypot(
                float(ob["at"][0]) - float(start[0]), float(ob["at"][1]) - float(start[1])
            )
            if d <= BACK_TO_START_M:
                last = k - 1
                break
    return frozenset(range(first, last + 1))


def _collect_runs(doc: Mapping[str, Any]) -> dict[int, int]:
    """Runs of two or more collect objectives in a row with the same pickup model (dead
    drops' bags): first objective number -> last."""
    obs = list(doc.get("objectives") or ())
    out: dict[int, int] = {}
    k = 1
    while k <= len(obs):
        ob = obs[k - 1]
        if ob["type"] != "collect":
            k += 1
            continue
        model = int(ob.get("pickup_model", 1210))
        last = k
        while (
            last < len(obs)
            and obs[last]["type"] == "collect"
            and int(obs[last].get("pickup_model", 1210)) == model
        ):
            last += 1
        if last > k:
            out[k] = last
        k = last + 1
    return out


def compile_mission(
    doc: Mapping[str, Any],
    *,
    ground: Callable[[float, float], float] | None = None,
    half: float = 2950.0,
    check_refs: bool = False,
    numbers: Mapping[str, int] | None = None,
    zone_at: Callable[[float, float], str | None] | None = None,
    war_numbers: Sequence[int] = (),
    contacts: Mapping[str, int] | None = None,
    contact_icons: Mapping[str, int] | None = None,
    shop_at: Callable[[str, Any, float, float], tuple[float, float, float] | None] | None = None,
    intro: str | None = None,
    repeatable: bool = False,
    water: Any = None,
    **refs: Any,
) -> Compiled:
    """The mission block for a document (stock shape: ``missions.mission_shell``), our
    text entries for it, and problems in plain words (then no block). ``numbers`` maps
    the ids in ``unlocks_after`` to their registry numbers (the build passes the map's
    missions). Wasted and busted end it through the game's own cleanup. ``zone_at`` gives
    the zone label at a point (the build passes the map's zone plan); ``war_numbers`` are
    the map's zone-takeover missions: once one of them is passed, gang wars stay on.
    ``contacts`` maps contact ids to stock ped models: the mission's contact then stands
    by the start marker while the mission is available; ``contact_icons`` gives each
    contact's radar icon (``contact_icons``), else the template's. ``shop_at(service,
    pick, x, y)`` gives the outside of the door the build made for an errand's shop
    (None: no such door, then the mission is left out with that problem); without it
    the errand's own point is used. ``intro`` is a help line shown once when the
    mission's start first appears (a new contact). Without ``zone_at`` (a dry run) a
    takeover's zone label is a placeholder; the build always passes it. ``water``
    (``clearglue.MissionWater``) puts the mission's boats afloat and its checkpoints on
    the water's surface; a boat that does not float or a course a boat cannot run leaves
    the mission out with the reason. Without it (a dry run) they stand at ``ground``."""
    from saearth.scm.minimal import Assembler, Global, Label, Local, Text

    problems = validate_mission(doc, half=half, check_refs=check_refs, **refs)
    afloat_notes: list[str] = []
    if not problems:
        doc, afloat_notes, afloat_problems = _afloat(doc, water)
        if afloat_problems:
            return Compiled(None, {}, tuple(afloat_problems))
    objectives = doc.get("objectives") if isinstance(doc, Mapping) else None
    if not problems and isinstance(objectives, list):
        for k, ob in enumerate(objectives, start=1):
            if ob["type"] not in COMPILED_OBJECTIVES:
                problems.append(
                    f"objective {k}: {ob['type']} is in the mission vocabulary but cannot "
                    "be compiled yet; the map builds without this mission."
                )
    # A repeatable job never sets its passed flag, so the war clean-up would read it as
    # "no takeover passed" and switch gang wars off after every run.
    if (
        not problems
        and repeatable
        and isinstance(objectives, list)
        and any(ob["type"] == "take_over_zone" for ob in objectives)
    ):
        problems.append("a repeatable job cannot take over a zone (only a story mission can).")
    if problems:
        return Compiled(None, {}, tuple(problems))
    notes_extra: list[str] = []
    shops: dict[int, tuple[float, float, float]] = {}
    for k, ob in enumerate(doc["objectives"], start=1):
        if ob["type"] != "shop" or shop_at is None:
            continue
        found_door = shop_at(
            str(ob["service"]), ob.get("pick"), float(ob["at"][0]), float(ob["at"][1])
        )
        if found_door is None:
            return Compiled(
                None,
                {},
                (
                    f"objective {k}: this build has no {ob['service']} door near "
                    f"({float(ob['at'][0]):.0f}, {float(ob['at'][1]):.0f}) (shop switched off "
                    "or no door for it).",
                ),
            )
        shops[k] = found_door
    labels: dict[int, str] = {}
    zone_boxes: dict[int, tuple[float, float, float, float] | None] = {}
    provokers: dict[int, list[list[float]]] = {}
    box_at = getattr(zone_at, "box", None)
    for k, ob in enumerate(doc["objectives"], start=1):
        if ob["type"] != "take_over_zone":
            continue
        label = ob.get("zone")
        ax, ay = float(ob["at"][0]), float(ob["at"][1])
        found = box_at(ax, ay) if box_at is not None else None
        zone_boxes[k] = found[1] if found is not None and label in (None, found[0]) else None
        if label is None and zone_at is not None:
            label = zone_at(ax, ay)
            if label is None:
                return Compiled(None, {}, (f"objective {k}: the map has no zone at {ob['at']}.",))
            # The zones are made again at every build and can differ from those the
            # story was generated with: a gang member whose point is no longer in the
            # box of the start of the fight stands beside that start instead, so the
            # gang stays in the one box and the mission is never left out for it.
            kept, moved = [], 0
            for j, q in enumerate(ob.get("provokers_at") or ()):
                if zone_at(float(q[0]), float(q[1])) == label:
                    kept.append([float(q[0]), float(q[1])])
                    continue
                a = 2.0 * math.pi * j / 6.0
                near = [round(ax + 3.0 * math.cos(a), 2), round(ay + 3.0 * math.sin(a), 2)]
                kept.append(near if zone_at(near[0], near[1]) == label else [ax, ay])
                moved += 1
            if moved:
                provokers[k] = kept
                notes_extra.append(
                    f"objective {k}: {moved} gang member(s) outside the zone box {label} "
                    "moved beside the start of the fight"
                )
        if label is None:
            label = PLACEHOLDER_ZONE
            notes_extra.append(f"objective {k}: zone label left to the build")
        labels[k] = str(label)
    number = int(doc["number"])
    title_key = text_key(number, 0)
    text = {title_key: str(doc["title"])}
    if intro:
        text[text_key(number, INTRO_LINE)] = str(intro)
    asm = Assembler()
    m.mission_shell(asm, f"SAEM{number:03d}"[:7], number, "body", "cleanup", "dead")
    asm.op(OP_REGISTER_MISSION_GIVEN)
    player, actor = Global(8), Global(12)
    # The contact's lines first, one after the other, as a stock mission opens with
    # its cutscene; the title is up meanwhile (printed by the launcher).
    for j, line in enumerate(doc.get("briefing") or (), start=1):
        bkey = text_key(number, BRIEFING_LINE + j)
        text[bkey] = str(line)
        asm.op(OP_PRINT_NOW, bkey, BRIEFING_MS, 1)
        asm.op(OP_WAIT, BRIEFING_MS)
    arm = doc.get("arm")
    if arm:
        # The contact's gun, unless the player carries another of the same slot (his
        # own stays); the same one again only tops up its ammunition.
        a_type, a_model = WEAPONS[str(arm["weapon"])]
        others = [t for t in ARM_SLOTS[str(arm["weapon"])] if t != a_type]
        m._if(asm, [(NOT | OP_HAS_CHAR_GOT_WEAPON, (actor, t)) for t in others], "arm_kept")
        if a_model:
            asm.op(OP_REQUEST_MODEL, a_model)
            asm.op(OP_LOAD_ALL_MODELS_NOW)
            asm.label("arm_ld")
            asm.op(OP_WAIT, 0)
            m._if(asm, [(OP_HAS_MODEL_LOADED, (a_model,))], "arm_ld")
        asm.op(OP_GIVE_WEAPON_TO_CHAR, actor, a_type, int(arm["ammo"]))
        asm.op(OP_SET_CURRENT_CHAR_WEAPON, actor, a_type)
        if a_model:
            asm.op(OP_MARK_MODEL_AS_NO_LONGER_NEEDED, a_model)
        asm.label("arm_kept")
    timer = Global(m.G_ONSCREEN_TIMER)
    limit = int(doc.get("time_limit_s", 0) or 0)
    fails = set(doc.get("fail", ()))
    blip, thing = Local(0), Local(1)
    cars: list[Any] = []
    """Cars whose wreck fails the mission under ``fail: vehicle_destroyed``, from the
    moment they are made to the end: a chased car (to be taken intact: stop its driver)
    and a defended one. A destroy objective's car is never here: wrecking it is the
    point."""
    start_ms, left_ms, now_ms = Local(28), Local(29), Local(30)
    # Handles and scratch of the defend, chase and takeover objectives: locals from 40
    # (0..2+ blip, pickup and destroy cars; 28..30 the clock; 32/33 the timers).
    free = [40]
    ticks = [0]
    scratch = [Local(31)]
    """A scratch local of the checks in every wait (31: free between the clock's
    locals and the timers 32/33)."""
    chars: list[Any] = []
    made_cars: list[Any] = []
    guards: list[tuple[int, tuple[Any, ...]]] = []
    marks: list[tuple[Any, Any]] = []
    """(ped, blip) of every red-marked ped: the blip goes when the ped dies (checked in
    every wait) and every one is taken off in the cleanup."""
    every_blip: list[Any] = []
    held_models: list[int] = []
    """Models kept loaded for the whole objective (a group may come again)."""
    """Every blip handle made for a ped or car, taken off in the cleanup."""
    is_war = bool(labels)
    kept_cars: list[tuple[Any, Any, str, str, int]] = []
    """(car, the time the player got off it or 0, warn line, fail label, ms allowed off
    it) of every vehicle the player must stay with (``get_vehicle`` with leave_s)."""
    kept_until: dict[int, int] = {}
    """Index in ``kept_cars`` -> the last objective it is kept through (keep_until)."""
    fail_lines: list[tuple[str, str]] = []
    """(label, text key) of every fail with its own line."""
    guarded_blips: list[tuple[Any, Any]] = []
    """(blip, flag) of blips made only on some runs: removed in the cleanup only when
    the flag is 1."""
    live_cps: list[tuple[Any, Any]] = []
    """(checkpoint, flag): a course's checkpoint deleted in the cleanup when live."""
    objects: list[tuple[Any, Any]] = []
    pursuers: list[tuple[Any, Any, Any]] = []
    """(ped, blip, state) of every man an escape may make: state 0 not made (or taken
    away), 1 after the player, 2 dead or running off (to be let go in the cleanup)."""
    fires: list[tuple[Any, Any]] = []
    """(handle, flag) of the props put down: taken away in the cleanup when the flag is 1
    (a mission that ends before their objective never made them)."""
    smokes: list[tuple[Any, Any]] = []
    """Effect systems (CREATE_FX_SYSTEM) and their "made" flags, killed in the cleanup."""
    late_peds: list[tuple[Any, Any, Any]] = []
    """(ped, blip, flag) of peds made only on some runs (a burn's guards): flag 0 not
    made, 1 alive and marked, 2 dead (marker off). The waits after the objective take a
    dead one's marker off; the cleanup releases only those made."""
    put_out: list[tuple[float, float, float, float]] = []
    """(x, y, z, radius) where every fire is put out in the cleanup (a burn's field)."""
    camp_fires: list[tuple[float, float, float, Any, Any, Any, Any]] = []
    """(x, y, z, handle, made, armed, lit at) of every prop fire: armed when its
    objective starts, lit once the player is near and kept burning (``props_tick``)."""
    stack_fires: list[tuple[float, float, float, int, Any, Any, Any]] = []
    """(x, y, z, size, handle, made, lit at) of every fire of a burning hay stack: lit
    when the stack catches, then kept burning like a camp fire (``props_tick``) until
    the mission ends."""
    has_fires = any(str(pr.get("prop")) == "fire" for pr in doc.get("props") or ()) or any(
        ob["type"] == "burn" for ob in doc["objectives"]
    )

    def props_tick_call() -> None:
        if has_fires:
            asm.op(m.OP_GOSUB, Label("props_tick"))

    quiet_courses: list[int] = []
    """Objectives that set the walkers' and the traffic's density to 0 while they run:
    the cleanup sets both back to 1.0 (a death, an arrest or a fail in the middle)."""
    woods_span = _woods_span(doc)
    """Objectives the walkers stay away through (``WOODS_KINDS``)."""
    collect_runs = _collect_runs(doc)
    """First objective of a run of collects -> its last (``COLLECT_COUNT_TEXT``)."""
    run_ends = {last: first for first, last in collect_runs.items()}
    bags_left = Global(m.G_ONSCREEN_COUNTERS)

    def new_local() -> Any:
        free[0] += 1
        return Local(free[0] - 1)

    boats_helped: dict[Any, tuple[Any, Any]] = {}
    """Mission boat -> (its "told how to board" flag, its "button pressed by it" flag)."""

    def board(car: Any, tag: str) -> None:
        """A swimmer by the mission boat: told once how to get aboard; near it, the
        enter-vehicle button puts him at its wheel (``BOARD_M``) when it is let go, as
        our launcher starts a job on the release: on the press itself the game could
        read the same press as "get out" once he sits in the boat. Only while he swims,
        so never from the bank or the deck (Enter works there in the game itself), and
        never from farther than the box round the boat."""
        helped, armed = boats_helped[car]
        off, end = f"{tag}_bo", f"{tag}_bx"
        m._if(asm, [(OP_IS_CHAR_SWIMMING, (actor,)), (NOT | OP_IS_CAR_DEAD, (car,))], off)
        m._if(
            asm,
            [
                (OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (helped, 0)),
                (OP_LOCATE_CHAR_ANY_MEANS_CAR_2D, (actor, car, BOARD_HELP_M, BOARD_HELP_M, 0)),
            ],
            f"{tag}_bh",
        )
        text[BOARD_HELP] = "Swim up beside the boat and press the enter vehicle key to get aboard."
        asm.op(m.OP_PRINT_HELP, BOARD_HELP)
        asm.op(OP_SET_LVAR_INT, helped, 1)
        asm.label(f"{tag}_bh")
        m._if(asm, [(OP_LOCATE_CHAR_ANY_MEANS_CAR_2D, (actor, car, BOARD_M, BOARD_M, 0))], off)
        m._if(asm, [(OP_IS_BUTTON_PRESSED, (0, BUTTON_ENTER_EXIT))], f"{tag}_b2")
        asm.op(OP_GOTO, Label(f"{tag}_bp"))
        asm.label(f"{tag}_b2")
        m._if(
            asm,
            [
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (Global(m.G_CONTROLLER_MODE), CONTROLLER_MODE_2)),
                (OP_IS_BUTTON_PRESSED, (0, BUTTON_ENTER_EXIT_MODE2)),
            ],
            f"{tag}_br",
        )
        asm.label(f"{tag}_bp")
        # Pressed by the boat: armed until it is let go.
        asm.op(OP_SET_LVAR_INT, armed, 1)
        asm.op(OP_GOTO, Label(end))
        asm.label(f"{tag}_br")
        # Let go (or never pressed): aboard if it was pressed here.
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (armed, 1))], end)
        asm.op(OP_SET_LVAR_INT, armed, 0)
        asm.op(OP_WARP_CHAR_INTO_CAR, actor, car)
        asm.op(OP_GOTO, Label(end))
        asm.label(off)
        asm.op(OP_SET_LVAR_INT, armed, 0)
        asm.label(end)

    def load(models: Sequence[int], tag: str) -> None:
        wanted = sorted({int(md) for md in models})
        for md in wanted:
            asm.op(OP_REQUEST_MODEL, md)
        asm.op(OP_LOAD_ALL_MODELS_NOW)
        asm.label(tag)
        asm.op(OP_WAIT, 0)
        for c in range(0, len(wanted), 8):
            m._if(asm, [(OP_HAS_MODEL_LOADED, (md,)) for md in wanted[c : c + 8]], tag)

    def unload(models: Sequence[int]) -> None:
        for md in sorted({int(md) for md in models}):
            asm.op(OP_MARK_MODEL_AS_NO_LONGER_NEEDED, md)

    def ring_peds(
        x: float,
        y: float,
        z: float,
        count: int,
        ped_type: int,
        models: Sequence[int],
        weapon: str,
        target: Any,
    ) -> list[tuple[Any, Any]]:
        """Peds on the nearest road points 45 m around (x, y), armed, blipped and sent
        at ``target`` with the game's own kill task."""
        out = []
        wtype, _ = WEAPONS[weapon]
        fx, fy, fz = new_local(), new_local(), new_local()
        for j in range(count):
            a = 2.0 * math.pi * j / count
            px, py = x + 45.0 * math.cos(a), y + 45.0 * math.sin(a)
            asm.op(OP_GET_CLOSEST_CAR_NODE, round(px, 2), round(py, 2), z, fx, fy, fz)
            ped = new_local()
            asm.op(OP_CREATE_CHAR, ped_type, int(models[j % len(models)]), fx, fy, fz, ped)
            if wtype:
                asm.op(OP_GIVE_WEAPON_TO_CHAR, ped, wtype, 9999)
            hb = new_local()
            asm.op(OP_ADD_BLIP_FOR_CHAR, ped, hb)
            asm.op(OP_TASK_KILL_CHAR_ON_FOOT, ped, target)
            chars.append(ped)
            out.append((ped, hb))
            marks.append((ped, hb))
            every_blip.append(hb)
        return out

    def unmark(peds: Sequence[tuple[Any, Any]]) -> None:
        """Take the markers of these peds off now (an objective is over)."""
        for ped, hb in peds:
            asm.op(OP_REMOVE_BLIP, hb)
            if (ped, hb) in marks:
                marks.remove((ped, hb))

    def peds_at(
        points: Sequence[Sequence[float]],
        ped_type: int,
        models: Sequence[int],
        weapon: str,
        target: Any,
    ) -> list[tuple[Any, Any]]:
        """Peds at the given points (on the ground), armed, blipped and sent at
        ``target`` with the game's own kill task."""
        out = []
        wtype, _ = WEAPONS[weapon]
        for j, q in enumerate(points):
            px, py, pz = _xyz(q, ground)
            ped = new_local()
            asm.op(OP_CREATE_CHAR, ped_type, int(models[j % len(models)]), px, py, pz, ped)
            if wtype:
                asm.op(OP_GIVE_WEAPON_TO_CHAR, ped, wtype, 9999)
            hb = new_local()
            asm.op(OP_ADD_BLIP_FOR_CHAR, ped, hb)
            asm.op(OP_TASK_KILL_CHAR_ON_FOOT, ped, target)
            chars.append(ped)
            out.append((ped, hb))
            marks.append((ped, hb))
            every_blip.append(hb)
        return out

    if limit:
        # The clock runs from the mission's start. The game's own on-screen timer
        # counts its variable down by the frame time cut to whole milliseconds
        # (gta-reversed COnscreenTimerEntry::Process), so it runs slow, more so at a high
        # frame rate (spike 61: 300 s took 315 to 345 s). The time left is worked out
        # from the game timer every frame instead and written into the shown variable,
        # so the clock on screen and the fail are the same number.
        asm.op(OP_GET_GAME_TIMER, start_ms)
        asm.op(OP_SET_VAR_INT, timer, limit * 1000)
        m.show_timer(asm)

    def time_check() -> None:
        asm.op(OP_GET_GAME_TIMER, now_ms)
        asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, now_ms, start_ms)
        asm.op(OP_SET_LVAR_INT, left_ms, limit * 1000)
        asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, left_ms, now_ms)
        asm.op(OP_SET_VAR_INT_TO_LVAR_INT, timer, left_ms)
        m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (left_ms, 0))], "timed_out")

    def tick(k: int) -> None:
        """One wait of the objective loops, with the mission-wide fail checks; a dead
        marked ped loses its marker (a stale blip handle is ignored by the game:
        handles carry a reuse counter, gta-reversed ``CRadar::GetActualBlipArrayIndex``)."""
        asm.op(OP_WAIT, WAIT_MS)
        ticks[0] += 1
        props_tick_call()
        for j, (ped, hb) in enumerate(marks):
            alive = f"o{k}_m{ticks[0]}_{j}"
            m._if(asm, [(OP_IS_CHAR_DEAD, (ped,))], alive)
            asm.op(OP_REMOVE_BLIP, hb)
            asm.label(alive)
        if limit:
            time_check()
        if "vehicle_destroyed" in fails:
            for car in cars:
                m._if(asm, [(NOT | OP_IS_CAR_DEAD, (car,))], "failed")
        for g in guards:
            m._if(asm, [g], "failed")
        for j, (ped, hb, made) in enumerate(late_peds):
            still = f"o{k}_l{ticks[0]}_{j}"
            m._if(
                asm,
                [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (made, 1)), (OP_IS_CHAR_DEAD, (ped,))],
                still,
            )
            asm.op(OP_REMOVE_BLIP, hb)
            asm.op(OP_SET_LVAR_INT, made, 2)
            asm.label(still)
        for i, (car, out, warn, fail, leave_ms) in enumerate(kept_cars):
            if k > kept_until.get(i, MAX_OBJECTIVES + 1):
                continue  # kept only up to its keep_until objective
            t = f"{ticks[0]}_{i}"
            m._if(asm, [(NOT | OP_IS_CAR_DEAD, (car,))], f"{fail}_wreck")
            m._if(asm, [(OP_IS_CHAR_IN_CAR, (actor, car))], f"o{k}_off{t}")
            asm.op(OP_SET_LVAR_INT, out, 0)
            asm.op(OP_GOTO, Label(f"o{k}_on{t}"))
            asm.label(f"o{k}_off{t}")
            if car in boats_helped:
                # Thrown into the water off the mission boat: back aboard the same way.
                board(car, f"o{k}_k{t}")
            m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (out, 0))], f"o{k}_away{t}")
            asm.op(OP_GET_GAME_TIMER, out)
            asm.op(OP_PRINT_NOW, warn, PRINT_MS, 1)
            asm.op(OP_GOTO, Label(f"o{k}_on{t}"))
            asm.label(f"o{k}_away{t}")
            asm.op(OP_GET_GAME_TIMER, scratch[0])
            asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, scratch[0], out)
            m._if(
                asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (scratch[0], leave_ms))], f"o{k}_on{t}"
            )
            asm.op(OP_GOTO, Label(f"{fail}_left"))
            asm.label(f"o{k}_on{t}")

    def _defend(k: int, ob: Mapping[str, Any], key: str, loop: str) -> None:
        x, y, z = _xyz(ob["at"], ground)
        r = float(ob.get("radius", 20))
        a = ob["attackers"]
        count, weapon = int(a.get("count", 3)), str(a.get("weapon", "pistol"))
        attacker = int(a["model"])
        wmodel = WEAPONS[weapon][1]
        protect = ob.get("protect") or {}
        car_model = int(protect["vehicle"]["model"]) if "vehicle" in protect else None
        models = [attacker]
        if "ped" in protect:
            models.append(int(protect["ped"]))
        if wmodel:
            models.append(wmodel)
        if car_model is not None:
            models.append(car_model)
        m.blip_for_coord(asm, x, y, z, blip)
        asm.label(f"o{k}_go")
        tick(k)
        m._if(asm, [(OP_LOCATE_CHAR_ANY_MEANS_3D, (actor, x, y, z, r, r, 4.0, 1))], f"o{k}_go")
        m.remove_blip(asm, blip)
        load(models, f"o{k}_ld")
        target = actor
        own: list[tuple[int, tuple[Any, ...]]] = []
        if "ped" in protect:
            ped = new_local()
            asm.op(OP_CREATE_CHAR, PED_TYPE_MISSION1, int(protect["ped"]), x, y, z, ped)
            chars.append(ped)
            hb = new_local()
            asm.op(OP_ADD_BLIP_FOR_CHAR, ped, hb)
            asm.op(OP_CHANGE_BLIP_COLOUR, hb, BLIP_FRIEND)
            every_blip.append(hb)
            own.append((NOT | OP_IS_CHAR_DEAD, (ped,)))
            target = ped
        if car_model is not None:
            car = new_local()
            asm.op(OP_CREATE_CAR, car_model, x, y, z, car)
            asm.op(OP_SET_CAR_HEADING, car, float(protect["vehicle"].get("heading", 0.0)))
            made_cars.append(car)
            cars.append(car)
            own.append((NOT | OP_IS_CAR_DEAD, (car,)))
        peds = ring_peds(x, y, z, count, PED_TYPE_MISSION1, [attacker], weapon, target)
        unload(models)
        own.append((OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, x, y, 3.0 * r, 3.0 * r, 0)))
        guards.extend(own)
        ms = int(ob["seconds"]) * 1000
        held0, held, left = new_local(), new_local(), new_local()
        asm.op(OP_GET_GAME_TIMER, held0)
        if not limit:
            asm.op(OP_SET_VAR_INT, timer, ms)
            m.show_timer(asm)
        asm.label(loop)
        tick(k)
        asm.op(OP_GET_GAME_TIMER, held)
        asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, held, held0)
        if not limit:
            # The hold's clock on screen, from the game timer as the mission clock.
            asm.op(OP_SET_LVAR_INT, left, ms)
            asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, left, held)
            m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (left, 0))], f"o{k}_zero")
            asm.op(OP_SET_VAR_INT_TO_LVAR_INT, timer, left)
            asm.op(OP_GOTO, Label(f"o{k}_tk"))
            asm.label(f"o{k}_zero")
            asm.op(OP_SET_VAR_INT, timer, 0)
            asm.label(f"o{k}_tk")
        m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (held, ms))], loop)
        for c in range(0, len(peds), 8):
            m._if(asm, [(OP_IS_CHAR_DEAD, (p,)) for p, _ in peds[c : c + 8]], loop)
        for g in own:
            guards.remove(g)
        unmark(peds)
        if not limit:
            asm.op(OP_CLEAR_ONSCREEN_TIMER, timer)

    def _chase(k: int, ob: Mapping[str, Any], key: str, loop: str) -> None:
        v = ob["vehicle"]
        x, y, z = _xyz(v["at"], ground)
        model, driver_model = int(v["model"]), int(ob.get("driver", 7))
        load([model, driver_model], f"o{k}_ld")
        car, driver, hb = new_local(), new_local(), new_local()
        asm.op(OP_CREATE_CAR, model, x, y, z, car)
        asm.op(OP_SET_CAR_HEADING, car, float(v.get("heading", 0.0)))
        asm.op(OP_CREATE_CHAR_INSIDE_CAR, car, PED_TYPE_MISSION1, driver_model, driver)
        made_cars.append(car)
        cars.append(car)
        chars.append(driver)
        unload([model, driver_model])
        asm.op(OP_ADD_BLIP_FOR_CAR, car, hb)
        every_blip.append(hb)
        asm.op(OP_PRINT_NOW, key, PRINT_MS, 1)
        # Parked until the player is close, then off along the roads: the game's own
        # wandering driver keeps to the path nodes.
        asm.label(f"o{k}_near")
        tick(k)
        m._if(asm, [(NOT | OP_IS_CAR_DEAD, (car,))], f"o{k}_got")
        m._if(asm, [(OP_LOCATE_CHAR_ANY_MEANS_CAR_2D, (actor, car, 60.0, 60.0, 0))], f"o{k}_near")
        asm.op(OP_SET_CAR_CRUISE_SPEED, car, float(ob.get("speed", 25)))
        asm.op(OP_SET_CAR_DRIVING_STYLE, car, DRIVING_AVOID_CARS)
        asm.op(OP_CAR_WANDER_RANDOMLY, car)
        esc = float(ob.get("escape_m", 300))
        asm.label(loop)
        tick(k)
        m._if(
            asm, [(NOT | OP_IS_CAR_DEAD, (car,)), (NOT | OP_IS_CHAR_DEAD, (driver,))], f"o{k}_got"
        )
        m._if(asm, [(OP_LOCATE_CHAR_ANY_MEANS_CAR_2D, (actor, car, esc, esc, 0))], "failed")
        asm.op(OP_GOTO, Label(loop))
        asm.label(f"o{k}_got")
        asm.op(OP_REMOVE_BLIP, hb)

    def _take_over(
        k: int,
        ob: Mapping[str, Any],
        label: str,
        box: tuple[float, float, float, float] | None,
        loop: str,
    ) -> None:
        x, y, z = _xyz(ob["at"], ground)
        slot, ped_type, models = WAR_GANGS[str(ob.get("gang", "ballas"))]
        pistol = WEAPONS["pistol"][1] or 346
        have, g, b, v = new_local(), new_local(), new_local(), new_local()
        quiet, now, since = new_local(), new_local(), new_local()
        # One zone box: the blip leads there, and nothing of the war starts until the
        # player is inside that box (the stock game only ever starts a war in the zone
        # the player stands in; started from afar its waves had nothing to stand on).
        m.blip_for_coord(asm, x, y, z, blip)
        asm.label(f"o{k}_go")
        tick(k)
        if box is not None:
            x1, y1, x2, y2 = box
            cx, cy = round((x1 + x2) / 2.0, 2), round((y1 + y2) / 2.0, 2)
            hx, hy = round((x2 - x1) / 2.0, 2), round((y2 - y1) / 2.0, 2)
            m._if(asm, [(OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, cx, cy, hx, hy, 0))], f"o{k}_go")
        else:
            m._if(asm, [(OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, x, y, 40.0, 40.0, 0))], f"o{k}_go")
        m.remove_blip(asm, blip)
        # A free-roam victory already counts. Skip before spawning rivals or changing turf.
        asm.op(OP_GET_ZONE_GANG_STRENGTH, label, 1, g)
        asm.op(OP_GET_ZONE_GANG_STRENGTH, label, 0, b)
        asm.op(OP_GET_ZONE_GANG_STRENGTH, label, 2, v)
        asm.op(OP_ADD_INT_LVAR_TO_INT_LVAR, b, v)
        m._if(
            asm,
            [
                (OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (g, 0)),
                (OP_IS_INT_LVAR_GREATER_OR_EQUAL_TO_INT_LVAR, (g, b)),
            ],
            f"o{k}_contest",
        )
        asm.op(OP_GOTO, Label(f"o{k}_done"))
        asm.label(f"o{k}_contest")
        # The gang holds the zone (the map's territory; else from now on: they moved in).
        asm.op(OP_GET_ZONE_GANG_STRENGTH, label, slot, have)
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (have, 0))], f"o{k}_held")
        asm.op(OP_SET_ZONE_GANG_STRENGTH, label, slot, int(ob.get("strength", 25)))
        asm.label(f"o{k}_held")
        # The stock war, held to this zone while the mission runs (gta-reversed
        # CGangWars: the training zone limits where a war may start, the specific zone
        # keeps a war going on a mission, and kills on a mission count only with 08A3).
        asm.op(OP_SET_GANG_WARS_TRAINING_MISSION, 1)
        asm.op(OP_SET_ZONE_FOR_GANG_WARS_TRAINING, label)
        asm.op(OP_CAN_TRIGGER_GANG_WAR_WHEN_ON_A_MISSION, 1)
        asm.op(OP_SET_SPECIFIC_ZONE_TO_TRIGGER_GANG_WAR, label)
        asm.op(OP_SET_GANG_WARS_ACTIVE, 1)
        load([*models, pistol], f"o{k}_ld")
        held_models.extend([*models, pistol])
        asm.label(f"o{k}_group")
        points = provokers.get(k) or ob.get("provokers_at")
        if points:
            peds = peds_at(points, ped_type, models, "pistol", actor)
        else:
            peds = ring_peds(
                x, y, z, int(ob.get("provokers", 4)), ped_type, models, "pistol", actor
            )
        started = new_local()
        asm.op(OP_SET_LVAR_INT, started, 0)
        asm.op(OP_SET_LVAR_INT, quiet, 0)
        asm.label(loop)
        tick(k)
        m._if(asm, [(OP_IS_GANG_WAR_GOING_ON, ())], f"o{k}_quiet")
        asm.op(OP_SET_LVAR_INT, started, 1)
        asm.label(f"o{k}_quiet")
        # The zone is the player's as the game counts it (DoesPlayerControlThisZone):
        # Grove above 0 and at least Ballas plus Vagos.
        asm.op(OP_GET_ZONE_GANG_STRENGTH, label, 1, g)
        asm.op(OP_GET_ZONE_GANG_STRENGTH, label, 0, b)
        asm.op(OP_GET_ZONE_GANG_STRENGTH, label, 2, v)
        asm.op(OP_ADD_INT_LVAR_TO_INT_LVAR, b, v)
        m._if(
            asm,
            [
                (OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (g, 0)),
                (OP_IS_INT_LVAR_GREATER_OR_EQUAL_TO_INT_LVAR, (g, b)),
            ],
            f"o{k}_not_yet",
        )
        asm.op(OP_GOTO, Label(f"o{k}_won"))
        asm.label(f"o{k}_not_yet")
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (started, 1))], f"o{k}_no_war")
        m._if(asm, [(NOT | OP_IS_GANG_WAR_GOING_ON, ())], loop)
        asm.op(OP_GOTO, Label("failed"))
        # No war yet: when the whole group is down (killed outside the box, say, so
        # the provocation went nowhere), another group comes after a pause, inside
        # the box, while the player is there.
        asm.label(f"o{k}_no_war")
        for c in range(0, len(peds), 8):
            m._if(asm, [(OP_IS_CHAR_DEAD, (p_,)) for p_, _ in peds[c : c + 8]], loop)
        asm.op(OP_GET_GAME_TIMER, now)
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (quiet, 0))], f"o{k}_waiting")
        asm.op(OP_SET_LVAR_INT, quiet, 1)
        asm.op(OP_SET_LVAR_INT, since, 0)
        asm.op(OP_ADD_INT_LVAR_TO_INT_LVAR, since, now)
        asm.op(OP_GOTO, Label(loop))
        asm.label(f"o{k}_waiting")
        asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, now, since)
        m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (now, REGROUP_MS))], loop)
        if box is not None:
            m._if(asm, [(OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, cx, cy, hx, hy, 0))], loop)
        for p_, _ in peds:
            asm.op(OP_MARK_CHAR_AS_NO_LONGER_NEEDED, p_)
        asm.op(OP_GOTO, Label(f"o{k}_group"))
        asm.label(f"o{k}_won")
        unmark(peds)
        unload(held_models)

    def _ambush(k: int, ob: Mapping[str, Any], loop: str) -> None:
        """Go to the spot (passes immediately if already there, e.g. right after a
        pickup); a hostile crew spawns and rushes the player; pass when every enemy is
        down."""
        x, y, z = _xyz(ob["at"], ground)
        r = float(ob.get("radius", 40))
        e = ob["enemies"]
        count, weapon = int(e.get("count", 4)), str(e.get("weapon", "pistol"))
        enemy = int(e["model"])
        wmodel = WEAPONS[weapon][1]
        models = [enemy] + ([wmodel] if wmodel else [])
        m.blip_for_coord(asm, x, y, z, blip)
        asm.label(f"o{k}_go")
        tick(k)
        m._if(asm, [(OP_LOCATE_CHAR_ANY_MEANS_3D, (actor, x, y, z, r, r, 6.0, 1))], f"o{k}_go")
        m.remove_blip(asm, blip)
        load(models, f"o{k}_ld")
        points = ob.get("enemies_at")
        if points:
            peds = peds_at(points, PED_TYPE_MISSION1, [enemy], weapon, actor)
        else:
            peds = ring_peds(x, y, z, count, PED_TYPE_MISSION1, [enemy], weapon, actor)
        unload(models)
        asm.label(loop)
        tick(k)
        for c in range(0, len(peds), 8):
            m._if(asm, [(OP_IS_CHAR_DEAD, (p,)) for p, _ in peds[c : c + 8]], loop)
        unmark(peds)
        if int(ob.get("wanted", 0) or 0):
            asm.op(OP_ALTER_WANTED_LEVEL_NO_DROP, player, int(ob["wanted"]))

    def _shop(k: int, ob: Mapping[str, Any], loop: str) -> None:
        """Into a shop (any interior), money spent there, back out. Leaving without
        buying starts the objective over; the blip stays until it is done (the radar
        hides it indoors)."""
        x, y, z = shops.get(k) or _xyz(ob["at"], ground)
        area, money_in, money_now = new_local(), new_local(), new_local()
        m.blip_for_coord(asm, x, y, z, blip)
        asm.label(loop)
        tick(k)
        asm.op(OP_GET_AREA_VISIBLE, area)
        m._if(asm, [(NOT | OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (area, 0))], loop)
        asm.op(OP_STORE_SCORE, player, money_in)
        asm.op(OP_PRINT_NOW, m.TEXT_SHOP_BUY, PRINT_MS, 1)
        asm.label(f"o{k}_in")
        tick(k)
        asm.op(OP_GET_AREA_VISIBLE, area)
        m._if(asm, [(NOT | OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (area, 0))], loop)
        asm.op(OP_STORE_SCORE, player, money_now)
        m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_INT_LVAR, (money_in, money_now))], f"o{k}_in")
        asm.op(OP_PRINT_NOW, m.TEXT_SHOP_OUT, PRINT_MS, 1)
        asm.label(f"o{k}_out")
        tick(k)
        asm.op(OP_GET_AREA_VISIBLE, area)
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (area, 0))], f"o{k}_out")
        m.remove_blip(asm, blip)

    def extra(k: int, i: int, line: object) -> str | None:
        """Text key of an objective's further line ``i``, the line kept, or None."""
        if not line:
            return None
        tkey = text_key(number, EXTRA_LINE + 4 * k + i)
        text[tkey] = str(line)
        return tkey

    def _get_vehicle(k: int, ob: Mapping[str, Any], loop: str) -> None:
        """A vehicle parked for the player: made once he is near (its collision is
        loaded then), blipped in the friend colour; pass when he is in it. With
        leave_s it is kept: wrecked or left too long fails the mission."""
        v = ob["vehicle"]
        x, y, z = _xyz(v["at"], ground)
        model = int(v["model"])
        car, hb, out = new_local(), new_local(), new_local()
        fail = f"o{k}_veh"
        wrecked = extra(k, 0, ob.get("wrecked_text"))
        fail_lines.append((f"{fail}_wreck", wrecked or ""))
        m.blip_for_coord(asm, x, y, z, blip)
        asm.label(f"o{k}_go")
        tick(k)
        m._if(
            asm,
            [(OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, x, y, VEHICLE_NEAR_M, VEHICLE_NEAR_M, 0))],
            f"o{k}_go",
        )
        m.remove_blip(asm, blip)
        asm.op(OP_REQUEST_COLLISION, x, y)
        load([model], f"o{k}_ld")
        asm.op(OP_CREATE_CAR, model, x, y, z, car)
        asm.op(OP_SET_CAR_HEADING, car, float(v.get("heading", 0.0)))
        boat = model in BOATS
        if boat:
            # Held where it was put until the player drives it, as the stock missions
            # moor theirs (the game frees it when a player drives it: gta-reversed
            # CBoat::ProcessControl, STATUS_PLAYER clears bLockedToXY).
            asm.op(OP_ANCHOR_BOAT, car, 1)
            boats_helped[car] = (new_local(), new_local())
            for flag in boats_helped[car]:
                asm.op(OP_SET_LVAR_INT, flag, 0)
        unload([model])
        made_cars.append(car)
        asm.op(OP_ADD_BLIP_FOR_CAR, car, hb)
        asm.op(OP_CHANGE_BLIP_COLOUR, hb, BLIP_FRIEND)
        every_blip.append(hb)
        asm.label(loop)
        tick(k)
        m._if(asm, [(NOT | OP_IS_CAR_DEAD, (car,))], f"{fail}_wreck")
        if boat:
            board(car, f"o{k}_g")
        m._if(asm, [(OP_IS_CHAR_IN_CAR, (actor, car))], loop)
        asm.op(OP_REMOVE_BLIP, hb)
        leave = int(ob.get("leave_s", 0) or 0)
        if leave:
            asm.op(OP_SET_LVAR_INT, out, 0)
            warn = extra(k, 1, ob.get("warn_text")) or key_of(k)
            left = extra(k, 2, ob.get("left_text"))
            fail_lines.append((f"{fail}_left", left or ""))
            kept_cars.append((car, out, warn, fail, leave * 1000))
            until = int(ob.get("keep_until", 0) or 0)
            if until:
                kept_until[len(kept_cars) - 1] = until

    def key_of(k: int) -> str:
        return text_key(number, k)

    def _course(k: int, ob: Mapping[str, Any], loop: str) -> None:
        """Checkpoints in order: the stock race checkpoint (an arrow at the next one, a
        flag on the last) and a blip at each; pass at the last."""
        lap = [_xyz(q, ground) for q in ob["points"]]
        laps = int(ob.get("laps", 1) or 1)
        pts = lap * laps
        r = float(ob.get("radius", 8))
        # On the water the checkpoint is drawn as big as it counts, sized for a boat.
        drawn = r if ob.get("on_water") else COURSE_CP_RADIUS
        cp, live = new_local(), new_local()
        live_cps.append((cp, live))
        op = OP_LOCATE_CHAR_IN_CAR_3D if ob.get("in_vehicle") else OP_LOCATE_CHAR_ANY_MEANS_3D
        secs = int(ob.get("seconds", 0) or 0)
        t0, left = new_local(), new_local()
        quiet = bool(ob.get("in_vehicle"))
        if quiet:
            # A vehicle course runs on empty ground: no new walkers or traffic while it
            # runs (a dirt trail or a park's walks carry walkers; running one down gives
            # stars mid-race). Back to normal at its end and in the cleanup.
            asm.op(OP_SET_PED_DENSITY_MULTIPLIER, 0.0)
            asm.op(OP_SET_CAR_DENSITY_MULTIPLIER, 0.0)
            quiet_courses.append(k)
        if secs:
            # The course's own clock, from the game timer as the mission clock.
            asm.op(OP_GET_GAME_TIMER, t0)
            asm.op(OP_SET_VAR_INT, timer, secs * 1000)
            m.show_timer(asm)
        lap_counter = Global(m.G_ONSCREEN_COUNTERS)
        lap_total = Global(m.G_ONSCREEN_COUNTERS + 4)
        if laps > 1:
            # The lap on the first counter line, the number of laps on the second: the
            # game's counters show one number each (its two-number counter commands do
            # nothing in the 1.0 exe: gta-reversed registers 07B5..07B8 as no-ops, and
            # the user's own script never uses them), and the clock is a timer of its
            # own above both (03C3, labelled ``missions.STOCK_TIME``).
            asm.op(OP_SET_VAR_INT, lap_counter, 1)
            m.show_counter(asm, 0, str(extra(k, 3, "LAP")))
            asm.op(OP_SET_VAR_INT, lap_total, laps)
            m.show_counter(asm, 1, str(extra(k, 2, "TOTAL LAPS")))
        for j, (x, y, z) in enumerate(pts):
            last = j == len(pts) - 1
            nx, ny, nz = (0.0, 0.0, 0.0) if last else pts[j + 1]
            asm.op(
                OP_CREATE_CHECKPOINT,
                CP_FINISH if last else CP_NORMAL,
                x,
                y,
                z,
                nx,
                ny,
                nz,
                drawn,
                cp,
            )
            asm.op(OP_SET_LVAR_INT, live, 1)
            m.blip_for_coord(asm, x, y, z, blip)
            asm.label(f"{loop}_{j}")
            tick(k)
            if secs:
                asm.op(OP_GET_GAME_TIMER, left)
                asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, left, t0)
                asm.op(OP_SET_LVAR_INT, scratch[0], secs * 1000)
                asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, scratch[0], left)
                asm.op(OP_SET_VAR_INT_TO_LVAR_INT, timer, scratch[0])
                m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (scratch[0], 0))], "timed_out")
            m._if(asm, [(op, (actor, x, y, z, r, r, 6.0, 0))], f"{loop}_{j}")
            asm.op(OP_DELETE_CHECKPOINT, cp)
            asm.op(OP_SET_LVAR_INT, live, 0)
            m.remove_blip(asm, blip)
            if laps > 1 and (j + 1) % len(lap) == 0 and not last:
                asm.op(OP_ADD_VAL_TO_INT_VAR, lap_counter, 1)
        if secs:
            asm.op(OP_CLEAR_ONSCREEN_TIMER, timer)
        if laps > 1:
            asm.op(OP_CLEAR_ONSCREEN_COUNTER, lap_counter)
            asm.op(OP_CLEAR_ONSCREEN_COUNTER, lap_total)
        if quiet:
            if k not in woods_span:  # in the woods the walkers stay away until it ends
                asm.op(OP_SET_PED_DENSITY_MULTIPLIER, 1.0)
            asm.op(OP_SET_CAR_DENSITY_MULTIPLIER, 1.0)

    def _hunt(k: int, ob: Mapping[str, Any], loop: str) -> None:
        """A crew hidden in an area: one big blip on the area; the crew made, standing,
        once the player is near; each blipped when he is reveal_m from it; all hunt him
        once one notices him, is hurt or dies; pass when every one is dead."""
        area = ob["area"]
        cx, cy, cz = _xyz(area["at"], ground)
        radius = float(area["radius"])
        e = ob["enemies"]
        weapon = str(e.get("weapon", "pistol"))
        men_models = _men_models(e)
        wmodel = WEAPONS[weapon][1]
        models = [*men_models] + ([wmodel] if wmodel else [])
        reveal = float(ob.get("reveal_m", 40))
        notice = float(ob.get("notice_m", 30))
        face = ob.get("face_at")
        lookouts = int(ob.get("lookouts", 0) or 0)
        asm.op(OP_ADD_BLIP_FOR_COORD, cx, cy, cz, blip)
        if ob.get("marker", "area") == "area":
            asm.op(OP_CHANGE_BLIP_SCALE, blip, 3)
        near = radius + HUNT_NEAR_M
        asm.label(f"o{k}_go")
        tick(k)
        m._if(asm, [(OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, cx, cy, near, near, 0))], f"o{k}_go")
        asm.op(OP_REQUEST_COLLISION, cx, cy)
        # Walkers already in the area go before the crew comes (no new ones come while
        # the woods part runs: ``_woods_span``); the crew and the contacts are mission
        # peds, which this leaves (validation night3 and night4 C2).
        clear = radius + HUNT_CLEAR_PAD_M
        asm.op(
            OP_CLEAR_AREA_OF_CHARS,
            round(cx - clear, 1), round(cy - clear, 1), round(cz - HUNT_CLEAR_UP_M, 1),
            round(cx + clear, 1), round(cy + clear, 1), round(cz + HUNT_CLEAR_UP_M, 1),
        )  # fmt: skip
        load(models, f"o{k}_ld")
        wtype, _ = WEAPONS[weapon]
        crew: list[tuple[Any, Any, Any, tuple[float, float]]] = []
        n_men = len(ob["targets_at"])
        for j, q in enumerate(ob["targets_at"]):
            px, py, pz = _xyz(q, ground)
            ped, hb, shown = new_local(), new_local(), new_local()
            enemy = men_models[j % len(men_models)]
            asm.op(OP_CREATE_CHAR, PED_TYPE_MISSION1, enemy, px, py, pz, ped)
            if face is not None:
                # Round the fire, facing it; the lookouts face away, watching the way in.
                turn = _heading_to((px, py), (float(face[0]), float(face[1])))
                if j >= n_men - lookouts:
                    turn = (turn + 180.0) % 360.0
                asm.op(OP_SET_CHAR_HEADING, ped, turn)
            if wtype:
                asm.op(OP_GIVE_WEAPON_TO_CHAR, ped, wtype, 9999)
            asm.op(OP_SET_CHAR_ACCURACY, ped, int(ob.get("accuracy", 50)))
            asm.op(OP_TASK_STAND_STILL, ped, -1)
            asm.op(OP_SET_LVAR_INT, shown, 0)
            chars.append(ped)
            guarded_blips.append((hb, shown))
            crew.append((ped, hb, shown, (px, py)))
        unload(models)
        alert = new_local()
        asm.op(OP_SET_LVAR_INT, alert, 0)
        asm.label(loop)
        tick(k)
        for j, (ped, hb, shown, (px, py)) in enumerate(crew):
            # A dead one loses his marker.
            m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (shown, 1))], f"{loop}_d{j}")
            m._if(asm, [(OP_IS_CHAR_DEAD, (ped,))], f"{loop}_d{j}")
            asm.op(OP_REMOVE_BLIP, hb)
            asm.op(OP_SET_LVAR_INT, shown, 2)
            asm.label(f"{loop}_d{j}")
            # Seen: marked on the radar (all of them once the crew hunts).
            m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (shown, 0))], f"{loop}_s{j}")
            m._if(asm, [(NOT | OP_IS_CHAR_DEAD, (ped,))], f"{loop}_s{j}")
            m._if(
                asm,
                [
                    (OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, px, py, reveal, reveal, 0)),
                    (OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (alert, 1)),
                ],
                f"{loop}_s{j}",
                any_of=True,
            )
            asm.op(OP_ADD_BLIP_FOR_CHAR, ped, hb)
            asm.op(OP_SET_LVAR_INT, shown, 1)
            asm.label(f"{loop}_s{j}")
        # The crew notices him: near one, one hurt or one dead.
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (alert, 0))], f"{loop}_count")
        conds: list[tuple[int, tuple[Any, ...]]] = []
        for ped, _, _, (px, py) in crew:
            conds.append((OP_IS_CHAR_DEAD, (ped,)))
            conds.append((OP_HAS_CHAR_BEEN_DAMAGED_BY_CHAR, (ped, actor)))
            if notice > 0:
                conds.append((OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, px, py, notice, notice, 0)))
        if notice > 0:
            for c in range(0, len(conds), 8):
                m._if(asm, conds[c : c + 8], f"{loop}_q{c}", any_of=True)
                asm.op(OP_GOTO, Label(f"{loop}_alert"))
                asm.label(f"{loop}_q{c}")
            asm.op(OP_GOTO, Label(f"{loop}_count"))
        asm.label(f"{loop}_alert")
        asm.op(OP_SET_LVAR_INT, alert, 1)
        asm.op(OP_REMOVE_BLIP, blip)
        for j, (ped, _, _, _) in enumerate(crew):
            m._if(asm, [(NOT | OP_IS_CHAR_DEAD, (ped,))], f"{loop}_a{j}")
            asm.op(OP_TASK_KILL_CHAR_ON_FOOT, ped, actor)
            asm.label(f"{loop}_a{j}")
        asm.label(f"{loop}_count")
        for c in range(0, len(crew), 8):
            m._if(asm, [(OP_IS_CHAR_DEAD, (p_,)) for p_, _, _, _ in crew[c : c + 8]], loop)
        m.remove_blip(asm, blip)

    def _break_off(ped: Any, hb: Any, state: Any, tag: str) -> None:
        """A man still after the player stops: his marker goes; out of sight he is taken
        away, in view he runs off (state 2: let go in the cleanup)."""
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (state, 1))], f"{tag}_x")
        asm.op(OP_REMOVE_BLIP, hb)
        m._if(asm, [(NOT | OP_IS_CHAR_DEAD, (ped,))], f"{tag}_d")
        m._if(asm, [(NOT | OP_IS_CHAR_ON_SCREEN, (ped,))], f"{tag}_v")
        asm.op(OP_DELETE_CHAR, ped)
        asm.op(OP_SET_LVAR_INT, state, 0)
        asm.op(OP_GOTO, Label(f"{tag}_x"))
        asm.label(f"{tag}_v")
        asm.op(OP_TASK_SMART_FLEE_CHAR, ped, actor, FLEE_M, -1)
        asm.label(f"{tag}_d")
        asm.op(OP_SET_LVAR_INT, state, 2)
        asm.label(f"{tag}_x")

    def _escape(k: int, ob: Mapping[str, Any], loop: str) -> None:
        """Get to the point alive while armed men come after the player: each made when
        his spot is out of view and 35 to 150 m away (the later ones once the player is
        then_m from the point), then sent at him; at the point they break off."""
        x, y, z = _xyz(ob["at"], ground)
        r = float(ob.get("radius", 8))
        e = ob["enemies"]
        men_models = _men_models(e)
        w1 = str(e.get("weapon", "pistol"))
        w2 = str(ob.get("then_weapon") or w1)
        pts = ob["enemies_at"]
        first = int(ob.get("first", len(pts)))
        need = [*men_models, *(md for w in (w1, w2) if (md := WEAPONS[w][1]))]
        load(need, f"o{k}_ld")
        held_models.extend(need)
        m.blip_for_coord(asm, x, y, z, blip)
        later = new_local()
        asm.op(OP_SET_LVAR_INT, later, 0 if first < len(pts) else 1)
        men = []
        for j, q in enumerate(pts):
            ped, hb, state = new_local(), new_local(), new_local()
            asm.op(OP_SET_LVAR_INT, state, 0)
            pursuers.append((ped, hb, state))
            men.append((ped, hb, state, _xyz(q, ground), w1 if j < first else w2))
        asm.label(loop)
        tick(k)
        if first < len(pts):
            near = float(ob["then_m"])
            m._if(
                asm,
                [
                    (OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (later, 0)),
                    (OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, x, y, near, near, 0)),
                ],
                f"{loop}_w",
            )
            asm.op(OP_SET_LVAR_INT, later, 1)
            asm.label(f"{loop}_w")
        for j, (ped, hb, state, (px, py, pz), weapon) in enumerate(men):
            nxt = f"{loop}_n{j}"
            # A dead man loses his marker.
            m._if(
                asm,
                [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (state, 1)), (OP_IS_CHAR_DEAD, (ped,))],
                f"{loop}_a{j}",
            )
            asm.op(OP_REMOVE_BLIP, hb)
            asm.op(OP_SET_LVAR_INT, state, 2)
            asm.label(f"{loop}_a{j}")
            # Not made yet: made when his turn has come and his spot is out of view.
            m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (state, 0))], nxt)
            if j >= first:
                m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (later, 1))], nxt)
            m._if(
                asm,
                [
                    (NOT | OP_IS_POINT_ON_SCREEN, (px, py, pz + 1.0, 2.0)),
                    (OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, px, py, SPAWN_FAR_M, SPAWN_FAR_M, 0)),
                    (
                        NOT | OP_LOCATE_CHAR_ANY_MEANS_2D,
                        (actor, px, py, SPAWN_NEAR_M, SPAWN_NEAR_M, 0),
                    ),
                ],
                nxt,
            )
            model = men_models[j % len(men_models)]
            asm.op(OP_CREATE_CHAR, PED_TYPE_MISSION1, model, px, py, pz, ped)
            wtype = WEAPONS[weapon][0]
            if wtype:
                asm.op(OP_GIVE_WEAPON_TO_CHAR, ped, wtype, 9999)
            asm.op(OP_SET_CHAR_ACCURACY, ped, int(ob.get("accuracy", 30)))
            asm.op(OP_ADD_BLIP_FOR_CHAR, ped, hb)
            asm.op(OP_TASK_KILL_CHAR_ON_FOOT, ped, actor)
            asm.op(OP_SET_LVAR_INT, state, 1)
            asm.label(nxt)
        m._if(asm, [(OP_LOCATE_CHAR_ANY_MEANS_3D, (actor, x, y, z, r, r, 4.0, 1))], loop)
        m.remove_blip(asm, blip)
        for j, (ped, hb, state, _, _) in enumerate(men):
            _break_off(ped, hb, state, f"o{k}_b{j}")

    def _burn(k: int, ob: Mapping[str, Any], loop: str) -> None:
        """Stacks of bales to set on fire (see ``burn`` in the module docstring)."""
        targets = [_xyz(q, ground) for q in ob["targets_at"]]
        n = len(targets)
        heading = float(ob.get("heading", 0.0)) % 360.0
        a = math.radians(heading)
        ax, ay = math.cos(a), math.sin(a)
        """The stack's long side: the bale's own x axis turned by the heading."""
        catch = float(ob.get("catch_m", 4))
        weapon = str(ob.get("weapon", "molotov"))
        wtype, wmodel = FIRE_WEAPONS[weapon]
        other_type = next(v[0] for kk, v in FIRE_WEAPONS.items() if kk != weapon)
        guard = ob.get("guards") or {}
        waves = [
            [_xyz(q, ground) for q in ob.get("guards_at") or ()],
            [_xyz(q, ground) for q in ob.get("reinforce_at") or ()],
        ]
        bale, box = BALE
        load([bale], f"o{k}_bl")
        for j, (x, y, z) in enumerate(targets):
            # The stack level at the lowest ground under its bottom bales (a 3D point
            # given in the document is taken as the stack's bottom).
            if len(ob["targets_at"][j]) != 3:
                under = [
                    q
                    for along, up in BALE_STACK
                    if up == 0.0
                    for q in _footprint(x + along * ax, y + along * ay, heading, box)
                ]
                z = _prop_z(under, ground) if ground is not None else z
            for along, up in BALE_STACK:
                h, made = new_local(), new_local()
                bx, by = round(x + along * ax, 2), round(y + along * ay, 2)
                asm.op(OP_CREATE_OBJECT, bale, bx, by, round(z + up, 2), h)
                asm.op(OP_SET_OBJECT_HEADING, h, heading)
                asm.op(OP_FREEZE_OBJECT_POSITION, h, 1)
                asm.op(OP_SET_LVAR_INT, made, 1)
                objects.append((h, made))
        unload([bale])
        asm.op(OP_SET_MAX_FIRE_GENERATIONS, MAX_FIRE_GENERATIONS)
        load([wmodel], f"o{k}_wl")
        asm.op(OP_GIVE_WEAPON_TO_CHAR, actor, wtype, int(ob.get("ammo", 10)))
        unload([wmodel])
        if any(waves):
            gw = WEAPONS[str(guard.get("weapon", "pistol"))]
            gmodels = [int(guard["model"])] + ([gw[1]] if gw[1] else [])
            load(gmodels, f"o{k}_gl")
            held_models.extend(gmodels)
        cx = sum(p[0] for p in targets) / n
        cy = sum(p[1] for p in targets) / n
        cz = sum(p[2] for p in targets) / n
        reach = max(math.hypot(p[0] - cx, p[1] - cy) for p in targets)
        put_out.append(
            (round(cx, 2), round(cy, 2), round(cz, 2), round(reach + BURN_EXTINGUISH_PAD_M, 1))
        )
        stacks = []
        for x, y, z in targets:
            hb, shown, lit = new_local(), new_local(), new_local()
            asm.op(OP_ADD_BLIP_FOR_COORD, x, y, z, hb)
            asm.op(OP_SET_LVAR_INT, shown, 1)
            asm.op(OP_SET_LVAR_INT, lit, 0)
            guarded_blips.append((hb, shown))
            stacks.append((x, y, z, hb, shown, lit))
        burned, count, out_since = new_local(), new_local(), new_local()
        asm.op(OP_SET_LVAR_INT, burned, 0)
        asm.op(OP_SET_LVAR_INT, out_since, 0)
        counter = Global(m.G_ONSCREEN_COUNTERS)
        asm.op(OP_SET_VAR_INT, counter, 0)
        m.show_counter(asm, 0, str(extra(k, 2, ob.get("count_text") or "BURNED")))
        sent = [new_local() if w else None for w in waves]
        for s_ in sent:
            if s_ is not None:
                asm.op(OP_SET_LVAR_INT, s_, 0)
        arrive = extra(k, 0, ob.get("arrive_text"))
        out_key = extra(k, 1, ob.get("out_text"))
        fail_lines.append((f"o{k}_out", out_key or ""))
        made_guards: list[tuple[Any, Any, Any]] = []
        for wave in waves:
            for _ in wave:
                made_guards.append((new_local(), new_local(), new_local()))
        for _, _, flag in made_guards:
            asm.op(OP_SET_LVAR_INT, flag, 0)
        asm.label(loop)
        tick(k)
        for j, (x, y, z, hb, shown, lit) in enumerate(stacks):
            nxt = f"{loop}_s{j}"
            m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (lit, 0))], nxt)
            asm.op(OP_GET_NUMBER_OF_FIRES_IN_RANGE, x, y, z, catch, count)
            m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (count, 0))], nxt)
            asm.op(OP_SET_LVAR_INT, lit, 1)
            asm.op(OP_REMOVE_BLIP, hb)
            asm.op(OP_SET_LVAR_INT, shown, 0)
            for along, up, size in STACK_FIRES:
                fh, fmade, flit = new_local(), new_local(), new_local()
                fx, fy, fz = round(x + along * ax, 2), round(y + along * ay, 2), round(z + up, 2)
                asm.op(OP_START_SCRIPT_FIRE, fx, fy, fz, 0, size, fh)
                asm.op(OP_SET_LVAR_INT, fmade, 1)
                asm.op(OP_GET_GAME_TIMER, flit)
                fires.append((fh, fmade))
                stack_fires.append((fx, fy, fz, size, fh, fmade, flit))
            sh, smade = new_local(), new_local()
            name, high = STACK_SMOKE
            asm.op(OP_CREATE_FX_SYSTEM, Text(name), x, y, round(z + high, 2), FX_TYPE, sh)
            asm.op(OP_PLAY_FX_SYSTEM, sh)
            asm.op(OP_SET_LVAR_INT, smade, 1)
            smokes.append((sh, smade))
            asm.op(OP_ADD_VAL_TO_INT_LVAR, burned, 1)
            asm.op(OP_ADD_VAL_TO_INT_VAR, counter, 1)
            asm.label(nxt)
        # The guards: dead ones lose their markers here (the waits after this
        # objective do it from now on).
        for j, (ped, hb, flag) in enumerate(made_guards):
            still = f"{loop}_g{j}"
            m._if(
                asm,
                [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (flag, 1)), (OP_IS_CHAR_DEAD, (ped,))],
                still,
            )
            asm.op(OP_REMOVE_BLIP, hb)
            asm.op(OP_SET_LVAR_INT, flag, 2)
            asm.label(still)
        first = 0
        for w, (wave, s_) in enumerate(zip(waves, sent, strict=True)):
            if s_ is None:
                continue
            need = 1 if w == 0 else max(1, n // 2)
            skip = f"{loop}_w{w}"
            m._if(
                asm,
                [
                    (OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (s_, 0)),
                    (OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (burned, need - 1)),
                ],
                skip,
            )
            asm.op(OP_SET_LVAR_INT, s_, 1)
            gtype = WEAPONS[str(guard.get("weapon", "pistol"))][0]
            for j, (gx, gy, gz) in enumerate(wave):
                ped, hb, flag = made_guards[first + j]
                asm.op(OP_CREATE_CHAR, PED_TYPE_MISSION1, int(guard["model"]), gx, gy, gz, ped)
                if gtype:
                    asm.op(OP_GIVE_WEAPON_TO_CHAR, ped, gtype, 9999)
                asm.op(OP_SET_CHAR_ACCURACY, ped, int(guard.get("accuracy", 30)))
                asm.op(OP_ADD_BLIP_FOR_CHAR, ped, hb)
                asm.op(OP_TASK_KILL_CHAR_ON_FOOT, ped, actor)
                asm.op(OP_SET_LVAR_INT, flag, 1)
            if w == 0 and arrive:
                asm.op(OP_PRINT_NOW, arrive, PRINT_MS, 1)
            asm.label(skip)
            first += len(wave)
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (burned, n))], f"{loop}_ammo")
        asm.op(OP_GOTO, Label(f"{loop}_all"))
        # Out of fire: neither fire weapon loaded for a while (a last throw may still
        # be landing) while a stack stands.
        asm.label(f"{loop}_ammo")
        have, have2 = new_local(), new_local()
        asm.op(OP_GET_AMMO_IN_CHAR_WEAPON, actor, wtype, have)
        asm.op(OP_GET_AMMO_IN_CHAR_WEAPON, actor, other_type, have2)
        asm.op(OP_ADD_INT_LVAR_TO_INT_LVAR, have, have2)
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (have, 0))], f"{loop}_armed")
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (out_since, 0))], f"{loop}_waiting")
        asm.op(OP_GET_GAME_TIMER, out_since)
        asm.op(OP_GOTO, Label(loop))
        asm.label(f"{loop}_waiting")
        asm.op(OP_GET_GAME_TIMER, scratch[0])
        asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, scratch[0], out_since)
        m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (scratch[0], BURN_OUT_MS))], loop)
        asm.op(OP_GOTO, Label(f"o{k}_out"))
        asm.label(f"{loop}_armed")
        asm.op(OP_SET_LVAR_INT, out_since, 0)
        asm.op(OP_GOTO, Label(loop))
        asm.label(f"{loop}_all")
        asm.op(OP_CLEAR_ONSCREEN_COUNTER, counter)
        late_peds.extend(made_guards)
        if int(ob.get("wanted", 0) or 0):
            asm.op(OP_ALTER_WANTED_LEVEL_NO_DROP, player, int(ob["wanted"]))

    def _props(k: int) -> None:
        """The mission's props of objective k: the objects put down (frozen) at the
        ground under their lowest corner; a fire armed, to be lit once the player is
        near (``props_tick``)."""
        for j, pr in enumerate(doc.get("props") or ()):
            if int(pr.get("objective", 1)) != k:
                continue
            model, box = PROPS[str(pr["prop"])]
            heading = float(pr.get("heading", 0.0)) % 360.0
            x, y, z = _xyz(pr["at"], ground)
            if model and len(pr["at"]) != 3 and ground is not None:
                z = _prop_z(_footprint(x, y, heading, box), ground)
            handle, made = new_local(), new_local()
            if not model:
                armed, lit_at = new_local(), new_local()
                asm.op(OP_SET_LVAR_INT, armed, 1)
                fires.append((handle, made))
                camp_fires.append((x, y, z, handle, made, armed, lit_at))
                continue
            load([model], f"p{k}_{j}_ld")
            asm.op(OP_CREATE_OBJECT, model, x, y, z, handle)
            asm.op(OP_SET_OBJECT_HEADING, handle, heading)
            asm.op(OP_FREEZE_OBJECT_POSITION, handle, 1)
            asm.op(OP_SET_LVAR_INT, made, 1)
            unload([model])
            objects.append((handle, made))
        if any(int(pr.get("objective", 1)) == k for pr in doc.get("props") or ()):
            props_tick_call()

    for k, ob in enumerate(doc["objectives"], start=1):
        key = text_key(number, k)
        text[key] = str(ob["text"])
        if woods_span and k == min(woods_span):
            # Into the woods on foot: no new walkers among the crew from here.
            asm.op(OP_SET_PED_DENSITY_MULTIPLIER, 0.0)
        elif woods_span and k == max(woods_span) + 1:
            # Back to the contact: the town's walkers again.
            asm.op(OP_SET_PED_DENSITY_MULTIPLIER, 1.0)
        _props(k)
        if ob["type"] != "chase":  # the chase prints its line once the car is there
            asm.op(OP_PRINT_NOW, key, PRINT_MS, 1)
        kind = ob["type"]
        loop, done = f"o{k}_loop", f"o{k}_done"
        if kind in ("go_to", "deliver"):
            x, y, z = _xyz(ob["at"], ground)
            r = float(ob.get("radius", 4))
            m.blip_for_coord(asm, x, y, z, blip)
            asm.label(loop)
            tick(k)
            op = OP_LOCATE_CHAR_IN_CAR_3D if ob.get("in_vehicle") else OP_LOCATE_CHAR_ANY_MEANS_3D
            m._if(asm, [(op, (actor, x, y, z, r, r, 3.0, 1))], loop)
            m.remove_blip(asm, blip)
            if int(ob.get("wanted", 0) or 0):
                asm.op(OP_ALTER_WANTED_LEVEL_NO_DROP, player, int(ob["wanted"]))
        elif kind == "collect":
            x, y, z = _xyz(ob["at"], ground)
            if len(ob["at"]) != 3:
                z += PICKUP_LIFT_M
            if k in collect_runs:
                # A run of pickups: how many are left, on the first counter line.
                pm = int(ob.get("pickup_model", 1210))
                label = ob.get("count_text") or COLLECT_COUNT_TEXT.get(pm, COLLECT_COUNT_DEFAULT)
                asm.op(OP_SET_VAR_INT, bags_left, collect_runs[k] - k + 1)
                m.show_counter(asm, 0, str(extra(k, 0, label)))
            asm.op(OP_CREATE_PICKUP, int(ob.get("pickup_model", 1210)), PICKUP_ONCE, x, y, z, thing)
            m.blip_for_coord(asm, x, y, z, blip)
            asm.label(loop)
            tick(k)
            m._if(asm, [(OP_HAS_PICKUP_BEEN_COLLECTED, (thing,))], loop)
            m.remove_blip(asm, blip)
            if any(f <= k <= last for f, last in collect_runs.items()):
                asm.op(OP_SUB_VAL_FROM_INT_VAR, bags_left, 1)
            if k in run_ends:
                asm.op(OP_CLEAR_ONSCREEN_COUNTER, bags_left)
            if int(ob.get("wanted", 0) or 0):
                asm.op(OP_ALTER_WANTED_LEVEL_NO_DROP, player, int(ob["wanted"]))
        elif kind == "defend":
            _defend(k, ob, key, loop)
        elif kind == "ambush":
            _ambush(k, ob, loop)
        elif kind == "chase":
            _chase(k, ob, key, loop)
        elif kind == "take_over_zone":
            _take_over(k, ob, labels[k], zone_boxes.get(k), loop)
        elif kind == "destroy":
            v = ob["vehicle"]
            x, y, z = _xyz(v["at"], ground)
            car = new_local()
            made_cars.append(car)
            model = int(v["model"])
            load([model], f"o{k}_load")
            asm.op(OP_CREATE_CAR, model, x, y, z, car)
            asm.op(OP_SET_CAR_HEADING, car, float(v.get("heading", 0.0)))
            if model in BOATS:
                asm.op(OP_ANCHOR_BOAT, car, 1)  # moored where it was put
            unload([model])
            hb = new_local()
            asm.op(OP_ADD_BLIP_FOR_CAR, car, hb)
            every_blip.append(hb)
            asm.label(loop)
            tick(k)
            m._if(asm, [(OP_IS_CAR_DEAD, (car,))], loop)
            asm.op(OP_REMOVE_BLIP, hb)
            if int(ob.get("wanted", 0) or 0):
                asm.op(OP_ALTER_WANTED_LEVEL_NO_DROP, player, int(ob["wanted"]))
        elif kind == "survive":
            # Our own counter in the second on-screen timer slot would clash with the
            # mission timer; count in a local instead (timers 32/33 are locals).
            ms = int(ob["seconds"]) * 1000
            asm.op(OP_SET_LVAR_INT, Local(32), 0)
            asm.label(loop)
            tick(k)
            from saearth.scm.minimal import OP_IS_INT_LVAR_GREATER_THAN_NUMBER

            m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER, (Local(32), ms))], loop)
        elif kind == "lose_wanted":
            asm.label(loop)
            tick(k)
            m._if(asm, [(NOT | OP_IS_WANTED_LEVEL_GREATER, (player, 0))], loop)
        elif kind == "shop":
            _shop(k, ob, loop)
        elif kind == "get_vehicle":
            _get_vehicle(k, ob, loop)
        elif kind == "course":
            _course(k, ob, loop)
        elif kind == "hunt":
            _hunt(k, ob, loop)
        elif kind == "escape":
            _escape(k, ob, loop)
        elif kind == "burn":
            _burn(k, ob, loop)
        asm.label(done)
    outro = doc.get("outro")
    if outro:
        okey = text_key(number, OUTRO_LINE)
        text[okey] = str(outro)
        asm.op(OP_PRINT_NOW, okey, PRINT_MS, 1)
    # Objective pay comes with the reward (``PAYING_OBJECTIVES``), once per pass.
    money = int(doc.get("reward", {}).get("money", 0) or 0) + objective_pay(doc)
    respect = int(doc.get("reward", {}).get("respect", 0) or 0)
    if repeatable:
        respect = 0
    m.story_passed(asm, money, respect)
    if respect >= 10:
        text["SAERECR"] = (
            "Target a Grove Street member and press Group Control Forward to recruit them."
        )
        asm.op(m.OP_PRINT_HELP, "SAERECR")
    # The save is named after the last mission passed, as stock (the load menu shows
    # the title; gta-reversed CSimpleVariablesSaveStructure::Construct).
    asm.op(OP_REGISTER_MISSION_PASSED, title_key)
    if not repeatable:
        asm.op(OP_PLAYER_MADE_PROGRESS, 1)
        asm.op(OP_SET_VAR_INT, Global(m.passed_global(number)), 1)
    else:
        # The board's count of jobs finished in this game (kept in the save).
        from saearth.scm import economy as se

        asm.op(m.OP_ADD_VAL_TO_INT_VAR, Global(se.G_WORK_DONE), 1)
    asm.op(OP_GOTO, Label("body_end"))
    for label_, tkey in fail_lines:
        asm.label(label_)
        if tkey:
            asm.op(OP_PRINT_NOW, tkey, PRINT_MS, 1)
        asm.op(OP_GOTO, Label("failed"))
    asm.label("timed_out")
    asm.op(OP_SET_VAR_INT, timer, 0)
    if doc.get("time_out_text"):
        tkey = text_key(number, TIME_OUT_LINE)
        text[tkey] = str(doc["time_out_text"])
        asm.op(OP_PRINT_NOW, tkey, PRINT_MS, 1)
    asm.label("failed")
    m.story_failed(asm)
    asm.label("body_end")
    m.mission_body_end(asm)
    # Wasted or busted: the stock red "MISSION FAILED!" too (``mission_shell``).
    asm.label("dead")
    m.story_failed(asm)
    asm.op(OP_RETURN)
    if has_fires:
        # The camp fires: each lit once the player is near (the place loaded), then lit
        # again when it has gone out or every PROP_FIRE_REFRESH_MS (a new fire first,
        # then the old one removed, so it never shows a gap).
        asm.label("props_tick")
        for j, (x, y, z, handle, made, armed, lit_at) in enumerate(camp_fires):
            lit, nxt = f"pf{j}_lit", f"pf{j}_end"
            m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (armed, 1))], nxt)
            m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (made, 0))], lit)
            m._if(
                asm,
                [(OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, x, y, PROP_NEAR_M, PROP_NEAR_M, 0))],
                nxt,
            )
            asm.op(OP_START_SCRIPT_FIRE, x, y, z, 0, PROP_FIRE_SIZE, handle)
            asm.op(OP_SET_LVAR_INT, made, 1)
            asm.op(OP_GET_GAME_TIMER, lit_at)
            asm.op(OP_GOTO, Label(nxt))
            asm.label(lit)
            asm.op(OP_GET_GAME_TIMER, scratch[0])
            asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, scratch[0], lit_at)
            m._if(
                asm,
                [
                    (OP_IS_SCRIPT_FIRE_EXTINGUISHED, (handle,)),
                    (OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (scratch[0], PROP_FIRE_REFRESH_MS)),
                ],
                nxt,
                any_of=True,
            )
            asm.op(OP_START_SCRIPT_FIRE, x, y, z, 0, PROP_FIRE_SIZE, scratch[0])
            asm.op(OP_REMOVE_SCRIPT_FIRE, handle)
            asm.op(OP_SET_LVAR_INT_TO_LVAR_INT, handle, scratch[0])
            asm.op(OP_GET_GAME_TIMER, lit_at)
            asm.label(nxt)
        for j, (x, y, z, size, handle, made, lit_at) in enumerate(stack_fires):
            # A burning stack's fires: lit again the same way (they are made only when
            # the stack catches, so ``made`` alone says they burn).
            nxt = f"sf{j}_end"
            m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (made, 1))], nxt)
            asm.op(OP_GET_GAME_TIMER, scratch[0])
            asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, scratch[0], lit_at)
            m._if(
                asm,
                [
                    (OP_IS_SCRIPT_FIRE_EXTINGUISHED, (handle,)),
                    (OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (scratch[0], PROP_FIRE_REFRESH_MS)),
                ],
                nxt,
                any_of=True,
            )
            asm.op(OP_START_SCRIPT_FIRE, x, y, z, 0, size, scratch[0])
            asm.op(OP_REMOVE_SCRIPT_FIRE, handle)
            asm.op(OP_SET_LVAR_INT_TO_LVAR_INT, handle, scratch[0])
            asm.op(OP_GET_GAME_TIMER, lit_at)
            asm.label(nxt)
        asm.op(OP_RETURN)
    asm.label("cleanup")
    asm.op(OP_REMOVE_BLIP, blip)
    asm.op(OP_REMOVE_PICKUP, thing)
    for car in made_cars:
        asm.op(OP_MARK_CAR_AS_NO_LONGER_NEEDED, car)
    for hb in every_blip:
        asm.op(OP_REMOVE_BLIP, hb)
    for ped in chars:
        asm.op(OP_MARK_CHAR_AS_NO_LONGER_NEEDED, ped)
    for j, (hb, flag) in enumerate(guarded_blips):
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (flag, 1))], f"cl_b{j}")
        asm.op(OP_REMOVE_BLIP, hb)
        asm.label(f"cl_b{j}")
    for j, (cp, live) in enumerate(live_cps):
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (live, 1))], f"cl_c{j}")
        asm.op(OP_DELETE_CHECKPOINT, cp)
        asm.label(f"cl_c{j}")
    for j, (ped, hb, state) in enumerate(pursuers):
        # Wasted, busted or failed while they were after him: they break off too, and
        # every one left is let go.
        _break_off(ped, hb, state, f"cl_e{j}")
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (state, 2))], f"cl_e{j}_k")
        asm.op(OP_MARK_CHAR_AS_NO_LONGER_NEEDED, ped)
        asm.label(f"cl_e{j}_k")
    for j, (handle, made) in enumerate(objects + fires):
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (made, 1))], f"cl_p{j}")
        asm.op(OP_DELETE_OBJECT if j < len(objects) else OP_REMOVE_SCRIPT_FIRE, handle)
        asm.label(f"cl_p{j}")
    for j, (handle, made) in enumerate(smokes):
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (made, 1))], f"cl_fx{j}")
        asm.op(OP_KILL_FX_SYSTEM, handle)
        asm.label(f"cl_fx{j}")
    for x, y, z, radius in put_out:
        # Every fire there, the player's too (the script's own were removed above).
        asm.op(OP_EXTINGUISH_FIRE_AT_POINT, x, y, z, radius)
    for j, (ped, hb, made) in enumerate(late_peds):
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (made, 1))], f"cl_g{j}")
        asm.op(OP_REMOVE_BLIP, hb)
        asm.label(f"cl_g{j}")
        m._if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (made, 0))], f"cl_gm{j}", any_of=False)
        asm.op(OP_GOTO, Label(f"cl_gx{j}"))
        asm.label(f"cl_gm{j}")
        asm.op(OP_MARK_CHAR_AS_NO_LONGER_NEEDED, ped)
        asm.label(f"cl_gx{j}")
    unload(held_models)
    if quiet_courses or woods_span:
        asm.op(OP_SET_PED_DENSITY_MULTIPLIER, 1.0)
    if quiet_courses:
        asm.op(OP_SET_CAR_DENSITY_MULTIPLIER, 1.0)
    if any(ob["type"] == "burn" for ob in doc["objectives"]):
        asm.op(OP_SET_MAX_FIRE_GENERATIONS, STOCK_FIRE_GENERATIONS)
    if is_war:
        asm.op(OP_SET_GANG_WARS_TRAINING_MISSION, 0)
        asm.op(OP_CAN_TRIGGER_GANG_WAR_WHEN_ON_A_MISSION, 0)
        asm.op(OP_CLEAR_SPECIFIC_ZONES_TO_TRIGGER_GANG_WAR)
        # Wars stay on once a takeover is passed, as stock after its first war mission;
        # off and on again repaints the turf colours without the training limit.
        asm.op(OP_SET_GANG_WARS_ACTIVE, 0)
        wars = sorted({number, *war_numbers})
        for c in range(0, len(wars), 8):
            m._if(
                asm,
                [
                    (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (Global(m.passed_global(n)), 0))
                    for n in wars[c : c + 8]
                ],
                "wars_on",
            )
        asm.op(OP_GOTO, Label("wars_done"))
        asm.label("wars_on")
        asm.op(OP_SET_GANG_WARS_ACTIVE, 1)
        asm.label("wars_done")
    m.mission_cleanup(asm)
    block = asm.assemble_mission()
    trigger = _start_trigger(
        doc,
        number,
        title_key,
        ground,
        contacts,
        contact_icons,
        text_key(number, INTRO_LINE) if intro else None,
    )
    after_numbers = tuple(sorted((numbers or {}).get(a, -1) for a in trigger.after))
    if any(n < 0 for n in after_numbers):
        return Compiled(None, {}, ("unlocks_after: a mission it waits for is not on the map.",))
    from dataclasses import replace

    trigger = replace(trigger, after_numbers=after_numbers)
    entry = m.MissionEntry(
        id=str(doc["id"]),
        number=number,
        block=block,
        locals_used=max(34, free[0]),
        place_trigger=trigger,
        source=f"compiled from the mission document {doc['id']}",
        globals_used=(),
        progress=0 if repeatable else 1,
        respect=respect,
        war=is_war,
        text=tuple(sorted(text.items())),
    )
    notes = (
        f"{doc['id']}: {len(doc['objectives'])} objectives, {len(block)} bytes",
        *(f"{doc['id']}: {n}" for n in notes_extra),
        *(f"{doc['id']}: {n}" for n in afloat_notes),
        *(f"{doc['id']}: takeover of zone {lbl}" for lbl in labels.values()),
    )
    return Compiled(entry, text, (), notes)
